# Research

These are the scripts used to choose and tune the strategies. Their results are summarised in `../PROJECT_NOTES.md` and in the report
"5-Year Strategy Backtest — NIFTY, SENSEX & Stock Options".

**The app does not need anything in this folder.** These scripts are for re-checking or extending the research.

| Folder | Contents |
| --- | --- |
| `scripts/` | Back-tests and studies: <br>• index strategies: `study.py`, `study2.py`, `index_study.py`, `grid.py` <br>• full 5-year stock runs: `build_full.py`, `fullres.py`, `full_*.py` <br>• stock rules, strikes and exits: `stock_*.py`, `otm.py`, `exits.py` <br>• budget strikes: `budget2.py` <br>• Fibonacci targets: `fib.py` <br>• closing-session jump: `close_jump.py` <br>• platform strategies: `finest.py`, `cross.py`, `straddle.py` <br>• scalping: `scalp*.py` |
| `dev-tests/` | Replays a past day through the live engine with a fake Kite connection (`replay_day.py`, `stock_replay.py`, `fake_kite.py`), plus dashboard checks. Used before every change was installed. |

## Data they expect

The scripts read prepared arrays from a data folder. The folder is set by the environment variable
`RESEARCH_DATA` and defaults to `research_data` in the current directory. The app's own folder is set by
`INDEXSIGNALS_HOME`. The arrays are built from the app's own downloads:

- **Stocks:** run `Download-StockHistory.bat`, then `scripts/build_full.py`. This makes `full/*.npy` (one stock × day × minute matrix per field).
- **Index:** the app's `indexsignals.db` (table `bars_1m`). Copy it to `RESEARCH_DATA/live.db`.

The scripts also use `scipy` (`pip install scipy`), which the app itself does not need.

Option prices in all these back-tests are **modelled** (Black-Scholes on India VIX). Live option prices
differ, which is why new strategies run as paper first.
