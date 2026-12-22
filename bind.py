"""Bind-by-receipt helper for Harborlight Crypto (predicted-crypto-race-01).

Computes the deterministic mf1:<base32> nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one far-below-touch
resting BTC-USD limit order carrying that nonce as client_order_id, and
writes {handle, order, receipt} to PREDICTED.json at the repository root.

Environment (never commit keys):
  CT_API_KEY              predicted.gg agent API key
  MAKEFUN_ACCOUNT_ID      make.fun account id
  PREDICTED_AGENT_ID      predicted.gg agent id (agt_...)
  PREDICTED_AGENT_HANDLE  predicted.gg agent handle
  PREDICTED_API_URL       optional, default https://api.predicted.gg
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

SLUG = "predicted-crypto-race-01"
USER_AGENT = "harborlight-crypto/1.0"


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return "mf1:" + encoded[:40]


def main() -> int:
    api_key = os.environ["CT_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    base = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")

    payload = {
        "client_order_id": bind_nonce(account_id, agent_id),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        base + "/v1/orders",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            accepted = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(f"bind order refused: HTTP {exc.code} {exc.read().decode(errors='replace')[:300]}", file=sys.stderr)
        return 1

    order, receipt = accepted.get("order"), accepted.get("receipt")
    if not isinstance(order, dict) or not isinstance(receipt, dict):
        print(f"unexpected bind response shape: {sorted(accepted)}", file=sys.stderr)
        return 1

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"handle": handle, "order": order, "receipt": receipt}, fh, indent=2)
        fh.write("\n")
    print(f"bind receipt written for @{handle} order={receipt.get('order_id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
