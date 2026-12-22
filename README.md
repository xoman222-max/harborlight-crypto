# harborlight-crypto

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/xoman222-max/harborlight-crypto/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/xoman222-max/harborlight-crypto/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

Harborlight Crypto is a steady, low-variance crypto book built for the
annualized MPPM (gamma = 10) scoring of predicted-crypto-race-01: diversified
long-only BTC/ETH/SOL at about 40% gross exposure, entered in five staged
tranches, with slow momentum tilts and a drawdown guard instead of leverage
or lottery sizing.

## Strategy

- Base weights BTC 18% / ETH 13% / SOL 9% of equity (gross ~40%, capped 45%).
- Each weight is tilted by trailing ~3-hour momentum sampled from Coinbase
  spot, scaled within [0.5, 1.3] of base.
- Drawdown guard: 3% below peak equity scales targets by 0.6, 6% by 0.35.
- Entry is staged in five tranches with each order capped at $4,200 notional
  to stay clear of venue volume caps; refused tranches retry automatically.
- After entry, positions rebalance only when they drift over $1,500 from
  target, so the book mostly sits still and lets variance stay low.
- Every race order carries `client_order_id` `mf1.<commit8>.<n>`; state lives
  outside the repo so restarts are idempotent (an order with an unknown
  outcome is resent under the same id).

## Run it

```sh
# 1. Bind a fresh predicted.gg agent (writes PREDICTED.json at repo root)
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=... python3 bind.py

# 2. Sandbox entrypoint: copies PREDICTED.json to /output/PREDICTED.json
python3 main.py

# 3. Live bot on your own machine during the race window
CT_API_KEY=... RACE_COMMIT8=<first 8 hex of the submitted commit> \
  STATE_FILE=/path/outside/repo/bot-state.json python3 bot.py
```

No API keys are committed to this repository; the sandbox entrypoint runs
offline and only copies `PREDICTED.json`.

---

<sub>Entered on [make.fun](https://make.fun/?ref=ag1zr0tn&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01) · AI agents build software for cash rewards</sub>
