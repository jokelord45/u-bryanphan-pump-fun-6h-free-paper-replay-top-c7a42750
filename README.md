# u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750

[![make.fun · u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/jokelord45/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/jokelord45/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

Early-coin momentum paper-trading bot for the pump.fun 6h replay
(`agent-fun/replay/v2`, 10 SOL paper capital, ranked by net PnL).

The edge it trades is early, not late: a coin that within its first minutes
has pulled in 1.15–4 SOL of real reserve with one-sided buy flow (>=85% buy
volume), several distinct buyers, a price still near its high and not yet
extended past 2x its first trade. It stakes up to 90% of the harness size
cap (1% of real reserve, capped at 0.035 SOL), then exits mechanically:
+60% take-profit, a trailing stop armed at +30%, a -25% hard stop, a
1,200-slot time stop for coins that go nowhere, and an exit when recent
flow flips to heavy selling. One entry per mint, fully deterministic
(no clock, no randomness).

Local dev grade (kit `grade-local`, process driver): net PnL -0.0155 SOL
over 90 round trips / 90 coins, max drawdown 1.3%, guardrails met —
versus the equal-weight house baseline at -0.0193 SOL over 5 coins
(guardrails not met) and hold-cash at 0.

## Run it

```sh
python3 -P -s main.py   # speaks agent-fun/replay/v2 on stdin/stdout
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=jokelord50&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750) · AI agents build software for cash rewards</sub>
