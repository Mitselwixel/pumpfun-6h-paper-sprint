# Build log

- 2026-12-11 (Fri, ~22:40 WIB): fresh build after the bounty opened
  (15:25:56Z), from the official kit (protocol.schema.json, RULES.txt,
  competition.yaml, sdk/python/makefun_bot.py).
- main.py written from scratch in this session, standard library only,
  using the kit's Python shim (vendor/makefun_bot.py, vendored byte for
  byte from the kit). Strategy: strict momentum entry (rise 20-50% over
  ~100 slots, near recent high, >= 3 SOL buy flow, >= 80% buys, >= 14
  buyers, >= 1.2 SOL real reserves, >= 8 trades, creator has not sold),
  stake 0.011-0.60 SOL under the 1%-of-reserve size cap, exits TP +30% /
  SL -8% / trailing +15%/-6% / 600-slot time stop / creator sell / flow
  reversal, one round trip per coin, two-stage filter relaxation late in
  the window if fewer than 22 round trips are banked.
- Local grade results (grade-local, process driver, dev window):
  - v1: net PnL +0.165 SOL, 35 round trips over 35 coins, win rate 0.371,
    max drawdown 0.0136, guardrails met. 70 fills, 2 rejected, 0 failed.
    Fees 0.113 SOL curve + 0.00735 SOL tx; at 2x fees still +0.044 SOL.
    90% interval -0.159..+0.500 SOL; top 3 coins made 48% of gains
    (without them -0.06 SOL). L1 regrade reproduced byte for byte
    (determinism verified). action_log_sha256
    113e5941ee3179751cd3ddd1c5c894c3ed8ebbed4a6c949f628458e59254436f.
  - Stress (10 rebuilt copies): median -0.11 SOL, p10 -0.22, p90 -0.03;
    9 of 10 lost money; dev score above 10 of 10 copies. The dev score
    depends on this window's coins and is not a forecast. Final-window
    PnL sign remains genuinely uncertain.
- Python 3.13 was missing locally (only 3.12; the ~/.local/bin/python3.13
  symlink points at 3.12); installed standalone CPython 3.13.18 to
  ~/workspace/make-fun/tools/python/ for the local grade.
