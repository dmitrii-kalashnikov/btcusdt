# Strategy lab

Trading research for the bot. It is separate from the frozen forecast models and does not feed the report.

- `pilot_scan.py` scores 18 textbook patterns on BTCUSDT perpetual, net of fees, slippage and funding.
- `pilot_results.csv` holds every result, including the failures.
- `test_pilot_scan.py` checks for look-ahead and checks the cost arithmetic.

Data: official Binance archives (`BTCUSDT-1h` klines and `BTCUSDT-fundingRate`, USD-M futures, monthly zips).

    python strategy_lab/pilot_scan.py DATA_DIR --out strategy_lab/pilot_results.csv

2020-2023 is for selection. 2024-2025 is the check period and has now been seen.
2026 is locked: `pilot_scan.py` skips those files, and it is to be scored once, for the final candidate.

`coin_compare.py` runs the same patterns on 32 coins (`coin_results.csv`). `liquidity.py` measures order book depth and spread.

`signal_scan.py` tests 12 positioning, lead-lag and order-flow signals on BTC, ETH and SOL. `flush_replication.py` repeats the closest one on 12 other coins. Neither passed.

`flush_filters.py` tests five entry filters on that signal across 15 coins. None passed, so the signal is dropped.

`carry_test.py` tests holding the coin and shorting its perpetual to collect funding, on all capital and against Treasury bills. No variant passed.

`strong_weak.py` tests buying the strongest coins and shorting the weakest each week. No variant passed.

`pilot_model.py` trains one small model on all earlier signals, using past data only. It failed. `elliott.py` tests Elliott wave 3 and wave 5 entries with and without a strong-signal filter.

`turtle_rules.py` tests the classic Turtle Trading rules with and without the same filter. No version passed.

`grid.py` tests 720 fixed combinations of entry, direction, stop, target and filter. It picks by profit on earlier years and scores on later ones. Neither portfolio passed.

`rr_sweep.py` tests targets from 1:2 to 1:10 and writes `frozen_trades.csv` and `frozen_daily.csv` for the version in `FINAL_SPEC.md`.

`sessions.py` tests trend trades by exchange session. `session_chance.py` compares the New York result with random parts of the same setups.

`rolling.py` picks a trend pattern and filter on recent months and trades the next month, from March 2022 to November 2026. `rolling_check.py` compares the engine with the independent 2026 score and checks the New York lead.

`matrix.py` runs the matrix search in `MATRIX_METHOD.md` on the coins listed by `universe.py`. `matrix_diagnosis.py` shows why nothing passed its first stage.

`neutral.py` searches for coins that beat or lag the market by order flow, open interest, positioning, funding and spot (`NEUTRAL_METHOD.md`, data from `neutral_data.py`, coins from `neutral_universe.py`). It passed the search. `neutral_closed.py` tested the frozen picks once on 218 coins kept closed, and they failed.

`follow.py` trades 11 coins with bitcoin as the indicator, on 1-minute to 4-hour bars. Nothing passed.

`flow_early.py` tested the order flow lead once on unused days from September 2020 to December 2022. It made money but missed the t-statistic.

`listings.py` searches the first 60 days after a listing (`LISTINGS_METHOD.md`, list from `listings_universe.py`, small-coin index from `listings_basket.py`). It failed because of one short without a stop.

`listings_stops.py` shorts new listings with a stop, a target and a limit on hourly candles (`LISTINGS_STOPS_METHOD.md`). One frozen version met the go rules on the open listings and failed the single test on the closed ones.

`depth.py` searches signals in the order book (`DEPTH_METHOD.md`, data from `depth_data.py`). No version made enough money after costs to pass the first stage, so the closed coins and months were never opened.

`combined.py` adds up order flow, funding and the order book in equal parts and holds for 3 to 14 days (`COMBINED_METHOD.md`). The edge was as large as the costs, and nothing passed the first stage.
