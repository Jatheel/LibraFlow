# Verification and limits

## V2 checks on Windows

- Baseline suite passed 8 tests. V2 suite passed 19 tests. Regressions cover staff absence past four attempts, expiry without replacement, bidding, the 5-to-9-to-7 bargain, competing acceptances, interval-end checkout guards, lost checkout confirmation, stale awards/completions, duplicate checkout/return, extension conflicts, scenario setup, command deduplication and reset.
- `python -m compileall -q libraflow main.py` and `node --check libraflow/static/app.js` passed. The local HTTP dashboard served live state, incremental events, trace and CSV.
- Edge rendered the live dashboard at 1440x900 and 1280x720 with no horizontal page overflow or console errors. Checks covered all four tabs, filter focus, inspector, command failure, staff disconnection, reset, keyboard stepping and play/pause at 1 and 20 simulated hours per second. Screenshots are in `runs/libraflow-v2-1440x900.png` and `runs/libraflow-v2-1280x720.png`.
- SPADE 4.1.4 on the installed Windows Python 3.13.2 environment used embedded XMPP through the XMPP client. A six-role demo, staff award/failure/join/recovery, reset, precise stepping and received sender/thread/metadata for the 5-to-9-to-7 exchange passed. Evidence is in `runs/spade_v2_check` and `runs/spade_v2_reset_check`. Python 3.12 was unavailable. Pygame was outside the runtime checks.

The final `python -m pytest -q` run passed 19 tests in 34.46 seconds with normal Windows temporary-directory access.

## Paired late-return investigation

Local transport, seed 42, 120 simulated hours. Both runs used the same arrivals. The delayed run added 48 hours to the first reader's return.

| Measurement | On-time | Late return |
|---|---:|---:|
| First AI001 return | H48 | H96 |
| Second AI001 checkout | H66 | H114 |
| Maths checkout | H54 | H54 |
| Fulfilled by horizon | 3/3 | 3/3 |
| Mean service wait | 10.7h | 26.7h |
| Reservation conflicts | 0 | 0 |

The delay propagated to the next reservation on AI001. The independent Maths checkout was unchanged, so this pair gives no evidence of a remote butterfly effect. Run traces and summaries are in `runs/late_pair_v2_final`.

The local 240-hour demo fulfilled 8 of 9 requests with zero conflicts. For the three 240-hour seed pairs, the fixed-policy baseline fulfilled 4, 3 and 3 requests, and MAS fulfilled 9, 8 and 9. All six runs recorded zero conflicts. Evidence is in `runs/demo_v2_final` and `runs/compare_v2_final/comparison.csv`.

## Scope

The fixed-policy baseline is one comparison policy. Seeds pair the external inputs, and independently scheduled agents can vary in event order. SQLite snapshots support observation. Unique sections, the return desk, Directory and the XMPP server can remain bottlenecks. This is a trusted-loopback classroom simulation.
