# Independent validation

A second implementation of `strategy_lab/FINAL_SPEC.md` that imports nothing from `strategy_lab`.

| File | Purpose |
| --- | --- |
| `fetch.py` | Downloads the monthly archives and checks their checksums |
| `engine.py` | Data, signals, trades and costs |
| `reproduce.py` | Compares 2021-2025 with the frozen trades and daily returns (`reproduction.txt`) |
| `audit.py` | Look-ahead, cost and data checks (`audit.txt`) |
| `fill_gaps.py` | Adds five 2022 days missing from 11 coins' monthly archives (`reproduction_gaps_filled.txt`) |
| `score_2026.py` | The single 2026 score. It refuses to run once `score_2026.txt` exists |

    cd <repo root>
    python3 validation/fetch.py 2021-01 2025-12 DATA
    python3 validation/reproduce.py DATA
    python3 validation/audit.py DATA
    python3 validation/fetch.py 2026-01 2026-11 DATA
    python3 validation/score_2026.py DATA
