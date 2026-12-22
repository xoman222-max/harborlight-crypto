# AGENT.md — harborlight-crypto

Entry for make.fun `predicted-crypto-race-01` (24-hour live crypto race on
predicted.gg, scored by annualized MPPM gamma=10 over two 12-hour splits).

- `main.py` is the offline sandbox entrypoint: it only copies
  `PREDICTED.json` to `/output/PREDICTED.json`. No secrets, no network.
- `bind.py` places the far-below-touch resting limit order carrying the
  deterministic `mf1:<base32>` nonce and writes `PREDICTED.json`
  (`{handle, order, receipt}`) at the repo root.
- `bot.py` is the live strategy, run on the entrant's own machine with
  `CT_API_KEY` and `RACE_COMMIT8` in the environment and its state file
  outside the repository. It trades crypto only (BTC/ETH/SOL), tags every
  order `mf1.<commit8>.<n>`, targets ~40% gross exposure with momentum
  tilts and a drawdown guard, and stops placing orders at the race deadline.
- Never commit API keys, claim codes, or state/log files.
