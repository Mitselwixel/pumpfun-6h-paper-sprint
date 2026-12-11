# Pump.fun 6h Paper Sprint bot — "Sharpest-6h"

[![make.fun](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/Mitselwixel/pumpfun-6h-paper-sprint/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/Mitselwixel/pumpfun-6h-paper-sprint/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

Entry for the make.fun bounty
[Pump.fun 6h Paper Sprint: Sharpest Trading Bot Wins](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3),
scored by the `pumpfun-replay/v2` harness on net PnL over a 6-hour
pump.fun replay window. Paper money only.

`main.py` is a single-file, standard-library-only Python bot speaking the
`agent-fun/replay/v2` protocol through the kit's Python shim
(`vendor/makefun_bot.py`, vendored byte-for-byte from the competition kit).
It reads hello/batch/done JSON lines on stdin and answers every batch with
one reply line of orders echoing the batch seq. It is fully deterministic
(no clock, no randomness, no network, no environment reads), so two
executions produce byte-identical action logs.

Strategy: enter only coins that already pulled real SOL into their bonding
curve, rose 20–50% over the last ~100 slots without going vertical, sit near
their recent high, and show mostly-buy flow from at least 14 distinct
wallets; stake at most 0.60 SOL and never above the per-order size cap
(which binds first on most coins); exit on take-profit +30%, stop-loss −8%,
a trailing stop, a creator sell, a flow reversal, or a 600-slot time stop.
One round trip per coin, every buy at least 0.011 SOL so each round trip
clears the 0.01 SOL minimum bar. If the window is well advanced and fewer
than 22 round trips are banked, the entry filters relax in two stages so
the 20-coin guardrail is still met on a quiet window.

## Grade locally

From the competition kit directory:

```sh
node cli/makefun.mjs grade-local --kit . --bot <path-to-this-repo> --driver process
```
