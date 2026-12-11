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
- Local grade results (grade-local, process driver, dev window): PENDING.
