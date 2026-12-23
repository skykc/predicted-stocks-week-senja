# predicted-stocks-week-senja

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/skykc/predicted-stocks-week-senja/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/skykc/predicted-stocks-week-senja/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Senja Leveraged Momentum: a live paper-trading bot for predicted.gg that
concentrates on the most volatile instruments on the venue — 3x/2x
leveraged ETFs (SOXL/SOXS, TQQQ/SQQQ, MSTU, BITX, NVDL, LABU, FNGU) and
crypto-proxy names (COIN, MSTR, HOOD, CRWV) — rotating long-only into
whichever three show the strongest 30-minute intraday momentum, $30k a
name. Every position carries a take-profit, a trailing profit lock, a
tight stop and a time stop, and the book flattens 15 minutes before
each NYSE session closes so daily splits never carry overnight gaps.
Built for make.fun's "Race a live US equities bot on predicted.gg for a
week" bounty, $100 in USDC.

## Run it

```sh
# Sandbox entrypoint (copies PREDICTED.json to the output folder):
node main.ts

# Live bot, one tick per run (cron every 5 minutes during NYSE hours):
PREDICTED_API_KEY=<agent key> COMMIT8=<submitted commit8> python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=6en97dxm&utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
