"""Harborlight Crypto — live bot for predicted-crypto-race-01.

Strategy (built for annualized MPPM with gamma=10, which punishes variance
hard): a diversified long-only crypto book at modest gross exposure, entered
in five staged tranches, then held with slow momentum tilts and a drawdown
guard. No leverage, no shorts, no lottery sizing.

  base weights      BTC 18% / ETH 13% / SOL 9% of equity (gross ~40%)
  momentum tilt     each weight scaled by clamp(1 + 6 * trailing return,
                    0.5, 1.3) using Coinbase spot samples kept in the state
                    file; gross is capped at 45% of equity
  drawdown guard    equity 3% below its peak scales targets by 0.6,
                    6% below by 0.35
  entry             five tranches, one per tick, each order capped at
                    $4,200 notional to stay clear of venue volume caps;
                    a refused tranche is retried on the next tick
  rebalancing       after the ramp, only when a position drifts more than
                    $1,500 from target

Every race order is tagged client_order_id "mf1.<commit8>.<n>". State (order
counter, ramp progress, price samples, peak equity, any in-flight order)
lives in STATE_FILE outside the repository, so the bot restarts idempotently:
an order whose outcome is unknown is resent with the same client_order_id,
which predicted.gg treats as its idempotency key.

Environment (never commit keys):
  CT_API_KEY        predicted.gg agent API key (required)
  RACE_COMMIT8      first 8 hex chars of the submitted commit (required)
  STATE_FILE        state path outside the repo (default ./bot-state.json)
  PREDICTED_API_URL default https://api.predicted.gg
  TICK_SEC          seconds between ticks after the ramp (default 300)
  RAMP_TICK_SEC     seconds between ramp ticks (default 75)
  RACE_END          ISO time to stop placing orders
                    (default 2026-12-23T12:00:00Z, the race deadline)
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API_BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
USER_AGENT = "harborlight-crypto/1.0"
SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
BASE_WEIGHT = {"BTC-USD": 0.18, "ETH-USD": 0.13, "SOL-USD": 0.09}
GROSS_CAP = 0.45
ORDER_CAP_USD = 4200.0
RAMP_STEPS = 5
REBALANCE_BAND_USD = 1500.0
MIN_TRADE_USD = 700.0


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc).isoformat()} {msg}", flush=True)


class Venue:
    """Thin predicted.gg client; the API key never leaves the header."""

    def __init__(self, api_key: str) -> None:
        self._key = api_key

    def call(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(
            API_BASE + path,
            data=None if payload is None else json.dumps(payload).encode(),
            method=method,
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            try:
                return exc.code, json.loads(body)
            except json.JSONDecodeError:
                return exc.code, {"raw": body[:300]}


def spot_prices() -> dict[str, float]:
    """External reference prices from Coinbase spot (venue serves no quotes)."""
    prices: dict[str, float] = {}
    for sym in SYMBOLS:
        req = urllib.request.Request(
            f"https://api.coinbase.com/v2/prices/{sym}/spot",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            prices[sym] = float(json.loads(resp.read().decode())["data"]["amount"])
    return prices


class State:
    def __init__(self, path: str) -> None:
        self.path = path
        self.seq = 0
        self.ramp_step = 0
        self.peak_equity = 0.0
        self.samples: list[dict] = []  # {"t": epoch, "p": {sym: price}}
        self.pending: dict | None = None  # order payload with unknown outcome
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.seq = int(saved.get("seq", 0))
            self.ramp_step = int(saved.get("ramp_step", 0))
            self.peak_equity = float(saved.get("peak_equity", 0.0))
            self.samples = list(saved.get("samples", []))
            self.pending = saved.get("pending")

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "seq": self.seq,
                    "ramp_step": self.ramp_step,
                    "peak_equity": self.peak_equity,
                    "samples": self.samples[-200:],
                    "pending": self.pending,
                },
                fh,
            )
        os.replace(tmp, self.path)


def trailing_return(state: State, sym: str, now: float, price: float) -> float:
    """Return over roughly the last 3 hours, or since the first sample."""
    usable = [s for s in state.samples if sym in s["p"]]
    if not usable:
        return 0.0
    anchor = usable[0]
    for sample in usable:
        if now - sample["t"] >= 3 * 3600:
            anchor = sample
    if now - anchor["t"] < 1800:  # under 30 minutes of history: no tilt yet
        return 0.0
    base = float(anchor["p"][sym])
    return (price / base - 1.0) if base > 0 else 0.0


def target_weights(state: State, equity: float, prices: dict[str, float], now: float) -> dict[str, float]:
    weights = {}
    for sym in SYMBOLS:
        tilt = 1.0 + 6.0 * trailing_return(state, sym, now, prices[sym])
        weights[sym] = BASE_WEIGHT[sym] * max(0.5, min(1.3, tilt))
    gross = sum(weights.values())
    if gross > GROSS_CAP:
        weights = {s: w * GROSS_CAP / gross for s, w in weights.items()}
    if state.peak_equity > 0:
        drawdown = 1.0 - equity / state.peak_equity
        if drawdown >= 0.06:
            weights = {s: w * 0.35 for s, w in weights.items()}
        elif drawdown >= 0.03:
            weights = {s: w * 0.6 for s, w in weights.items()}
    return weights


def place_order(venue: Venue, state: State, commit8: str, payload: dict) -> bool:
    """Send one tagged order. True when accepted; False when definitively
    refused (safe to retry later under a new counter). Network errors keep
    the payload in state.pending and raise, so a restart resends the exact
    same client_order_id instead of double-trading."""
    state.pending = payload
    state.save()
    status, body = venue.call("POST", "/v1/orders", payload)
    state.pending = None
    state.save()
    order = body.get("order") if isinstance(body, dict) else None
    if status in (200, 201, 202) and isinstance(order, dict):
        log(
            f"order {payload['client_order_id']} {payload['side']} {payload['symbol']} "
            f"-> {status} status={order.get('status')} filled_qty={order.get('filled_qty')}"
        )
        return True
    log(f"order {payload['client_order_id']} {payload['side']} {payload['symbol']} refused {status}: {json.dumps(body)[:240]}")
    return False


def tick(venue: Venue, state: State, commit8: str) -> None:
    now = time.time()

    # Resend an order whose outcome a crash left unknown (same id = dedupe).
    if state.pending is not None:
        log(f"resending pending order {state.pending['client_order_id']}")
        place_order(venue, state, commit8, state.pending)

    status, account = venue.call("GET", "/v1/account")
    if status != 200:
        log(f"account read failed {status}: {json.dumps(account)[:200]}")
        return
    equity = float(account["equity"])
    state.peak_equity = max(state.peak_equity, equity)

    status, pos_body = venue.call("GET", "/v1/positions")
    if status != 200:
        log(f"positions read failed {status}: {json.dumps(pos_body)[:200]}")
        return
    held_qty: dict[str, float] = {}
    held_value: dict[str, float] = {}
    for item in pos_body.get("items", []):
        sym = item["symbol"]
        if sym not in SYMBOLS:
            log(f"unexpected non-book position {sym} qty={item.get('qty')}")
            continue
        held_qty[sym] = float(item.get("qty") or 0.0)
        if item.get("market_value") is not None:
            held_value[sym] = float(item["market_value"])

    prices = spot_prices()
    for sym in SYMBOLS:
        held_value.setdefault(sym, held_qty.get(sym, 0.0) * prices[sym])
    if not state.samples or now - state.samples[-1]["t"] >= 240:
        state.samples.append({"t": now, "p": prices})
        state.samples = [s for s in state.samples if now - s["t"] <= 8 * 3600]

    weights = target_weights(state, equity, prices, now)
    ramping = state.ramp_step < RAMP_STEPS
    ramp_frac = min(1.0, (state.ramp_step + 1) / RAMP_STEPS) if ramping else 1.0
    band = MIN_TRADE_USD if ramping else REBALANCE_BAND_USD
    gross = sum(held_value.values())
    log(
        f"equity={equity:.2f} gross={gross:.2f} ({gross / equity:.1%}) "
        f"ramp={state.ramp_step}/{RAMP_STEPS} "
        f"targets=" + ",".join(f"{s}:{weights[s] * ramp_frac:.3f}" for s in SYMBOLS)
    )

    all_within_band = True
    for sym in SYMBOLS:
        delta = weights[sym] * ramp_frac * equity - held_value.get(sym, 0.0)
        if abs(delta) <= band:
            continue
        all_within_band = False
        state.seq += 1
        payload: dict = {
            "client_order_id": f"mf1.{commit8}.{state.seq}",
            "symbol": sym,
            "asset_class": "crypto",
            "type": "market",
            "time_in_force": "gtc",
        }
        if delta > 0:
            payload["side"] = "buy"
            payload["notional"] = f"{min(delta, ORDER_CAP_USD):.2f}"
        else:
            sell_usd = min(-delta, ORDER_CAP_USD)
            sell_qty = min(held_qty.get(sym, 0.0), sell_usd / prices[sym])
            if sell_qty <= 0:
                continue
            payload["side"] = "sell"
            payload["qty"] = f"{sell_qty:.8f}"
        place_order(venue, state, commit8, payload)
        time.sleep(2)  # gentle spacing between orders in one tick

    if ramping and all_within_band:
        state.ramp_step += 1
        log(f"ramp step complete -> {state.ramp_step}/{RAMP_STEPS}")
    elif ramping:
        # Orders just placed should fill into this tranche; advance next
        # tick only once holdings confirm (all_within_band), otherwise the
        # same tranche tops up. A refused order therefore retries itself.
        pass
    state.save()


def main() -> int:
    api_key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not api_key:
        print("CT_API_KEY is required", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[0-9a-f]{8}", commit8):
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit", file=sys.stderr)
        return 2
    state = State(os.environ.get("STATE_FILE", "bot-state.json"))
    venue = Venue(api_key)
    tick_sec = max(30, int(os.environ.get("TICK_SEC", "300")))
    ramp_tick_sec = max(20, int(os.environ.get("RAMP_TICK_SEC", "75")))
    race_end = datetime.fromisoformat(
        os.environ.get("RACE_END", "2026-12-23T12:00:00+00:00").replace("Z", "+00:00")
    )
    log(f"harborlight bot starting commit8={commit8} seq={state.seq} ramp={state.ramp_step}/{RAMP_STEPS}")
    while datetime.now(timezone.utc) < race_end:
        try:
            tick(venue, state, commit8)
        except Exception as exc:  # keep the bot alive through venue/network blips
            log(f"tick error: {type(exc).__name__}: {exc}")
        time.sleep(ramp_tick_sec if state.ramp_step < RAMP_STEPS else tick_sec)
    log("race window ended; bot stopping without further orders")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
