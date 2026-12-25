# Experiment Ledger

## btc-price-cycle-baseline-v2 — CONSUMED HOLDOUT

Status: **COMPLETED / HOLDOUT CONSUMED — DO NOT TUNE AGAINST 2024–2025**

- Frozen manifest canonical SHA256: `2cef61955f200a63bb3341a39590275e3d8eae0dd79824fba901e0e8ee341fb1`
- Git commit used for fresh run: `5ba35800f7bbc06e8c0bb7788a513eea010cb53c`
- GitHub Actions run: `33464964317`
- Result artifact ID: `9784547743`
- Result artifact ZIP SHA256: `c38e526033f1ab76139423174a98a5b3afdf293925b760b5746ec20a8a5ddbb8`
- Market-data CSV SHA256: `095928e70c31b5991f5f46fa12a6bd1fb0c331bf8a93174f0baf90e8a7de761e`
- Data source: official Binance Vision spot `BTCUSDT`, interval `1d`
- Data range used: `2017-08-17` through `2026-08-31` UTC
- Rows: `3302`
- Locked holdout: `2024-01-01` through `2025-12-31`
- Holdout was not used to fit/tune this frozen benchmark.
- After this run was inspected, the 2024–2025 holdout became **consumed**. New model choices motivated by these results must not claim 2024–2025 as a pristine final holdout.

### Holdout headline metrics

| Horizon | Best MAE model | MAE log-return | Directional accuracy | 4Y cycle directional accuracy | 4Y cycle MAE |
|---:|---|---:|---:|---:|---:|
| 7d | constant mean | 0.052248 | 50.48% | 50.48% | 0.093883 |
| 30d | constant mean | 0.105911 | 56.19% | 46.67% | 0.229833 |
| 90d | momentum | 0.206697 | 35.24% | 44.76% | 0.404458 |
| 180d | equal-weight ensemble | 0.229995 | 66.67% | 69.52% | 0.496690 |
| 365d | equal-weight ensemble | 0.273060 | 82.76% | 89.66% | 0.695709 |

For 365d, the raw four-year analog had strong sign classification (`89.66%`) and Brier score (`0.103303`) but very poor magnitude calibration (`MAE=0.695709` versus ensemble `0.273060`). This is an observation from the consumed holdout, **not permission to retune and rescore on the same holdout**.

### Non-overlap robustness warning

Forecast origins in the headline table are weekly and therefore overlap for horizons above 7 days. A non-overlapping robustness table is included in the artifact. Its long-horizon sample sizes are small (30d `n=21`, 90d `n=9`, 180d `n=5`, 365d `n=2`), so long-horizon conclusions must be treated as preliminary rather than statistically established.

### Prospective price-only/cycle baseline as of 2026-08-31

Spot close: `$78,581.29`.

Equal-weight frozen ensemble:

| Horizon | Forecast date | Forecast price | Forecast return | Baseline P(up) |
|---:|---|---:|---:|---:|
| 7d | 2026-09-07 | $78,196.64 | -0.49% | 47.92% |
| 30d | 2026-09-30 | $80,490.45 | +2.43% | 54.61% |
| 90d | 2026-11-29 | $80,956.41 | +3.02% | 53.03% |
| 180d | 2027-02-27 | $92,100.43 | +17.20% | 61.69% |
| 365d | 2027-08-31 | $102,591.93 | +30.56% | 63.99% |

`P(up)` is a simple baseline normal-approximation probability, not a fully calibrated posterior probability.

## btc-macro-pit-v1.2 — VALIDATION FAILED / NOT PROMOTED

Status: **COMPLETED / POINT-IN-TIME DATA PASS / MODEL PROMOTION FAIL**

- Frozen manifest canonical SHA256: `6af1b586910fd3b7dc7c9f858b3c412866507a8c7bf4f9c96193c61209a6d4b1`
- GitHub Actions run: `33467402243`
- Checked-out run commit: `1501b56dc24fd2978b27470fe8c6c0291e86debe`
- Result artifact ID: `9785410478`
- Result artifact ZIP SHA256: `adafdcc103a8d9f0082eaa90f6072495c3d8a9e4e9f60e864dcf09cac2ed3b39`
- BTC as-of: `2026-08-31`, close `$78,581.29`
- ALFRED weekly origins: `453`
- Point-in-time series used: `14`
- Macro features: `39`
- Hard invariant: `available_at <= forecast_time`
- Validation window: `2022-01-01` through `2023-12-31`
- 2024–2025 results are secondary only because that period had already been consumed by the earlier price/cycle benchmark.
- Source-only exclusions made before any macro-model metrics were observed: `BAMLH0A0HYM2` and `SP500`.

### Validation comparison — fixed Ridge alpha 50

| Horizon | Price-only MAE | Price+macro MAE | Macro MAE change | Price-only direction | Price+macro direction | Promotion |
|---:|---:|---:|---:|---:|---:|---|
| 7d | 0.055923 | 0.063529 | +13.60% worse | 48.08% | 49.04% | FAIL |
| 30d | 0.127868 | 0.161303 | +26.15% worse | 50.00% | 49.04% | FAIL |
| 90d | 0.291102 | 0.352876 | +21.22% worse | 54.81% | 55.77% | FAIL |
| 180d | 0.502666 | 0.641170 | +27.55% worse | 63.46% | 25.96% | FAIL |
| 365d | 0.543321 | 1.180845 | +117.34% worse | 77.88% | 28.85% | FAIL |

The price+macro Ridge is not promoted because its validation MAE and RMSE are worse at all five horizons and its Brier score is also worse at all five horizons. Small directional improvements at 7d and 90d do not offset the magnitude/probability degradation.

### Unpromoted macro scenario as of 2026-08-31

These numbers are retained for audit only and must **not** be presented as the primary forecast because the macro model failed validation.

| Horizon | Macro forecast price | Macro return | Macro baseline P(up) |
|---:|---:|---:|---:|
| 7d | $77,225.07 | -1.73% | 42.57% |
| 30d | $73,049.57 | -7.04% | 35.45% |
| 90d | $66,177.99 | -15.78% | 31.89% |
| 180d | $89,617.79 | +14.04% | 59.75% |
| 365d | $210,539.67 | +167.93% | 90.92% |

The 365d macro output is a clear extrapolation warning, consistent with the model's failed long-horizon validation. It is not an investable forecast.

### Source availability decisions

- `BAMLH0A0HYM2`: excluded because the live ALFRED history required for 2018+ could not be reconstructed under the current ICE/FRED retention window.
- `SP500`: excluded because the required historical-vintage requests returned HTTP 400 and FRED explicitly limits the S&P series to ten years of daily history. `NASDAQCOM` remains the equity-risk proxy and provided all 453 requested vintage snapshots.
- No revised/current-history substitution was allowed for either excluded series.

### Security and reproducibility

The FRED credential was passed to the successful run through a one-time RSA-OAEP handoff. The workflow destroyed the plaintext credential and ephemeral RSA private key after execution. Repository code, model artifacts, PIT data artifacts, and logs do not contain the plaintext credential.

## leading-signal-diagnostic-v1 — HISTORICAL ANALOG KNN REJECTED

Status: **COMPLETED / DIAGNOSTIC / NOT PROMOTED**

- GitHub Actions run: `33798370429`
- Commit: `a7119db2c5ef052d4a6ab84472186deb5f116ea4`
- Result artifact ID: `9910084336`
- Artifact ZIP SHA256: `00d4418c4f85c5ba654224bd58f5fc9ffcb84c6fef3b33c3181a33e0d686bca2`
- Data source: official Binance public market-data mirror `data-api.binance.vision`, BTCUSDT 1d.
- Model: fixed KNN historical analog, `k=15`, inverse-distance weighting, standardized frozen price/cycle feature set.
- No-leakage rule: at origin index `i` and horizon `h`, training ends at `i-h`, so every fitted forward-return label is fully realized before the forecast origin.
- This is diagnostic only: 2024–2025 is already consumed and 2026 YTD is not pristine prospective evidence for an architecture designed in September 2026.

### Validation 2022–2023 versus existing price-only baseline

| Horizon | KNN MAE | Price-only MAE | KNN change | KNN direction | Promotion |
|---:|---:|---:|---:|---:|---|
| 7d | 0.068434 | 0.055923 | +22.37% worse | 48.57% | FAIL |
| 30d | 0.225868 | 0.127868 | +76.64% worse | 35.24% | FAIL |
| 90d | 0.475915 | 0.291102 | +63.49% worse | 55.24% | FAIL |
| 180d | 0.786472 | 0.502666 | +56.46% worse | 63.81% | FAIL |
| 365d | 0.625045 | 0.543321 | +15.04% worse | 77.14% | FAIL |

The historical-nearest-neighbor concept does not add enough predictive value in this form. Directional accuracy at long horizons is partly a bull-regime/base-rate effect and does not compensate for materially worse magnitude error.

### Additional diagnostics

On already-consumed 2024–2025 the KNN directional accuracy was 55.24%, 47.62%, 48.57%, 39.05%, and 45.45% for 7/30/90/180/365d respectively, with MAE 0.058606, 0.170663, 0.382225, 0.599853, and 0.936283. It therefore failed to generalize even on the consumed secondary period.

2026 YTD diagnostic directional accuracy was 37.14% (7d), 45.16% (30d), 56.52% (90d), and 30.00% (180d); samples are small and this period is not a clean holdout. Non-overlapping samples become extremely small beyond 30d, so no long-horizon claim is accepted from this diagnostic.

Decision: **REJECT this KNN analog formulation. Do not use it in the user-facing forecast or ensemble.**

## btc-derivatives-pit-v1 — VALIDATION DEFECT / NOT PROMOTED

Status: **COMPLETED RUNTIME / FORMAL COMPARATOR INVALID / NOT PROMOTED**

- Model family: fixed Ridge `alpha=50`, price-only versus price + 11 derivatives features.
- Derivatives features: OI 1/7/30d changes; funding 1/7/30d means and 90d z-score; top-trader, global-account and taker-ratio 90d z-scores.
- Horizons attempted: `7/30/90d`.
- Data source: official Binance Vision USD-M `BTCUSDT` futures archives; data range in completed artifact `2022-01-01` through `2026-08-31`, `1704` daily rows.
- No-leakage implementation: expanding fit with training labels fully realized before the origin (`i-h` boundary); all model features backward-looking.
- GitHub Actions rerun after deterministic aggregation fix: run `33913421193`, commit `52eff3e76d525f73b5f4ab4524714e30af51dd31`, conclusion `success`.
- Result artifact ID: `9952310218`; artifact digest `sha256:6919dfddb15e929631c9578d1de3e10be60c4e705c3fb010f61c4b8381cea4ba`.
- Runtime fix only dropped a duplicate retained `time` column before `reset_index`; it did **not** alter model features, alpha, horizon, split, threshold, or source family.

### Formal output defect

The emitted validation `mae_change_pct` compares different forecast-origin sets because price-only and price+derivatives rows are independently dropped for feature availability. Validation sample counts are `65 vs 16` at 7d, `62 vs 12` at 30d, and `53 vs 4` at 90d. Those cross-model MAE deltas therefore are **not valid promotion evidence** and must not be interpreted as an OOS win/loss comparison.

### QA matched-origin diagnostic — same frozen models, diagnostic only

To diagnose the comparator defect without changing the frozen model/features/alpha/splits, both predictions were rescored only on origins available to **both** models. This changes the scoring sample and is therefore QA evidence, not a rewritten frozen result and not a new promotion test.

| Horizon | Common n | Price-only MAE | Price+derivatives MAE | Derivatives MAE change | Price direction | Derivatives direction | Independent n |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 7d | 16 | 0.049226 | 0.053668 | +9.02% worse | 25.00% | 43.75% | 16 |
| 30d | 12 | 0.128519 | 0.237179 | +84.55% worse | 50.00% | 16.67% | 3 |
| 90d | 4 | 0.407084 | 0.637239 | +56.54% worse | 100.00% | 0.00% | 1 |

Matched-origin validation is adverse on MAE at all three horizons and independent long-horizon samples are inadequate. This closes any promotion interpretation for this version.

### Secondary evidence — not pristine

On the already-consumed 2024–2025 diagnostic block, price+derivatives MAE was worse than price-only by `+5.72%`, `+18.29%`, and `+12.66%` for 7/30/90d respectively. On 2026 YTD, which is not pristine prospective evidence for a model designed in September 2026, derivatives were also worse on the weekly-origin MAE comparison by `+1.68%`, `+4.35%`, and `+42.34%`.

A fixed descriptive crowding event study (30d price and OI rising, positive funding crowding, top-trader crowding, weak taker flow) did not establish a robust bearish rule: signal mean returns were positive at 7d/30d/90d; the 90d median was mildly negative but the down-rate was only `52.34%`. It receives zero decision weight.

Decision: **NOT PROMOTED.** Current live OI/funding/L/S/taker/basis data remain descriptive EXPERIMENTAL inputs only. Any corrected comparative design must be preregistered as a separate experiment and earn later pristine prospective evidence; 2024–2025 cannot be reopened or relabeled pristine.

## Governance for next stage

1. Preserve all completed experiments and failures; do not rewrite outcomes.
2. Do not promote the broad 39-feature macro Ridge.
3. Do not promote `leading-signal-diagnostic-v1` KNN historical analog formulation.
4. Do not promote `btc-derivatives-pit-v1`; its formal comparator has unequal origin sets and the matched-origin QA check is adverse.
5. Any new architecture may use development/validation evidence, but it cannot claim 2024–2025 as a pristine final holdout.
6. Freeze the next architecture before scoring it on later data; use post-2026-08-31 observations prospectively for clean evidence.
7. Keep the four-year-cycle signal as a regime/sign input rather than using its raw magnitude as a standalone price forecast.
8. Never store `FRED_API_KEY` or any other plaintext secret in repository contents, artifacts, cache manifests, or logs.

## release-integrity-20260905 — LOCAL REPLAY / NO MODEL PROMOTION

User-authorized release candidate. Original freezes, seed and old forecast rows remain unchanged. This records completed LOCAL evidence, not a deployment or predictive-performance guarantee.

- Local suite: 128 passed, Python 3.13.5 / NumPy 2.3.5 / pandas 2.2.3 / scikit-learn 1.8.0. Deployment uses existing pinned Python 3.12 dependencies and performs its own release smoke test.
- Replayed 3,302 BTC daily rows (2017-08-17..2026-08-31), the 14-series PIT seed, and separately reconstructed 2,191 calendar days of corrected derivatives (2020-09-01..2026-08-31). No online download or random split in local replay.
- Paired return/risk/derivative metrics match archived pinned-environment CI to maximum absolute numeric difference 2.45e-15. Regression assertions, calendar checks, source-byte hashes and retained real-source parsing passed.
- Baseline comparison covers all 7/30/90/180/365-day horizons. Compact macro/risk and derivative-family ablations remain the preregistered 7/30-day experiments; NOT expanded post hoc to hunt winners.
- Compact macro return MAE remains +2.01% / +4.49% worse at 7d/30d on selection-safe validation; n=103/100.
- OI/funding validation MAE +3.55% / +0.55% worse, n=101/98 (30d non-overlap n=20).
- Positioning validation MAE +6.61% / +10.02% worse, n=57/54 (30d non-overlap n=11).
- Taker validation MAE +2.35% worse at 7d and -1.25% better at 30d, n=103/100. The small 30d improvement did not retain an edge on consumed 2024-2025 (+0.41% worse); no promotion.
- Risk: 7d macro Brier improved 0.2145 to 0.2026 on validation but worsened 0.2438 to 0.2502 on consumed 2024-2025. Probabilities remain uncalibrated and hidden.
- Full historic CI 33934720401 and live-source candidate CI 33936092468 completed successfully before this local release audit. Earlier UTC-boundary, duplicate-archive, Reader formatting and source-health failures are retained in Actions; no failed outcomes deleted.
- First local normalized-funding replay loader failed on mixed fractional-second ISO strings; the TEST LOADER was corrected to format=ISO8601 and replay passed. No dataset values, horizon, model or threshold changed.
- All 2024-2025 results remain CONSUMED SECONDARY DIAGNOSTICS. Original archive PIT provenance is not claimed solely from retrospective checksums. Non-overlapping outcomes are not automatically independent. Bootstrap intervals remain diagnostic, not multiple-test-adjusted promotion evidence.
- Runtime changes: no heavy history on code pushes; one PR regression suite; historical QA only explicit workflow_dispatch/local execution; hourly main report and weekly prospective scorer use a shared non-cancelling queue. Monday capture fallback starts only after original 22:30 UTC capture time.
- Public report conditional paths and recent macro changes are EXPERIMENTAL, decision weight zero. No algorithms promoted, no trades, no paid provider.


## wide-context-review-20260908 — OBSERVATIONAL EXTENSION / NO PROMOTION

User-authorized review. New FRED context: WRESBAL, SOFR, IORB, NFCI, ANFCI, T10YIE, DCOILWTICO, DEXJPUS, SP500. Original 14-row pre-close packet, six pinned files, model features/weights, old forecasts, sample splits and promotion gates are unchanged. Current-vintage page observations are NOT historical PIT training data. The collection records observation dates, retrieval/source hashes, changes in original units, exact common-date SOFR-minus-IORB, and explicit missingness. Prior-60-observation standardization remains unavailable without 60 actual prior observations. No economic-score weights are invented.

Strategy's SEC disclosure of 2026-09-08 is a manually verified dated context packet, NOT a live automatic filings feed. Its available-at time is conservatively the time observed in this review, never the earlier transaction period. No purchase forecasts are inferred from treasury holdings, equity issuance capacity, or cash balances.

Runtime sequencing correction: re-evaluate issued forecast publication evidence AFTER the original immutable rows are committed/pushed. Reuses the same frozen save_state/load_records implementation. Never reissues forecasts, backdates timestamps, changes targets or rescues late publication. A local Git commit timestamp is the existing proof definition, not independently attested exchange/server publication time. Missing/late evidence remains a failure.

Local new-context suite: 20 unit tests passed before PR creation. Full repository CI and live-source availability must be checked separately; unit tests do not demonstrate predictive accuracy. No new statistical model fitted, no new price target/probability, no PnL optimization, no consumed-holdout tuning. Statistical families and acquisition backlog are documented in research/WIDE_MARKET_RESEARCH.md; none are promoted.

Retrospective calendar-DCA audit: earlier calendar_dca_backtest.py searched 672 schedules over 2018-2026 and selected a ranking using ALL three eras, including consumed 2024-2025 and already-observed 2026. It is exploratory selection, NOT independent OOS proof. Earlier timezone and missing-hour execution changes (including increasing fallback from 6h to 48h) are methodological changes, not evidence of predictive robustness. Preserve all failed workflows. Neither Monday 14:00 nor second-Thursday 05:00 has earned decision weight or an optimal-buy claim. No rerun or retuning was performed in this review.

Clarification of old ledger governance item 7: four-year cycle may be displayed only as unpromoted descriptive/baseline evidence; it cannot influence a decision-grade regime, sign, ensemble, or price target without its own promotion. Historical failures stay intact.


## strategy-lab-pilot-v1 — FIRST PATTERN SCAN / NO PROVEN EDGE

Status: **COMPLETED / NOT PROMOTED** (2026-12-24)

- Code and full results: `strategy_lab/pilot_scan.py`, `strategy_lab/pilot_results.csv`.
- 18 untuned textbook patterns on BTCUSDT USD-M perpetual, 1x, net of 0.05% taker fee + 0.02% slippage per side and actual funding.
- Selection 2020-2023; check 2024-2025. The check period is now consumed for these patterns. 2026 was not scored.
- 8 of 18 were net positive in both periods. None of 18 beat buy and hold in 2024-2025.
- Best on selection was 28-day momentum, long only: +76.4%/year in 2020-2023, then +12.2%/year in 2024-2025 against +32.2%/year for buy and hold.

## strategy-lab-coins-v1 — COIN COMPARISON / NO COIN OR PATTERN PROMOTED

Status: **COMPLETED / NOT PROMOTED** (2026-12-24)

- Same 18 untuned patterns on 32 USDT perpetuals chosen by January 2021 volume. Select 2021-2023, check 2024-2025, 2026 not scored. 0.05% fee + 0.05% slippage per side, plus funding.
- 2 of 576 coin/pattern pairs beat random timing at 5% in both periods; about 1.4 expected by chance.
- Rank correlation of coin predictability between periods: 0.13.
- 50-day trend rule profitable in both periods on 3 of 32 coins. Daily RSI dip buying on 18 of 32, but basket timing was not better than random (p 0.28 and 0.37).
- The random-timing requirement was added after this run because net profit alone passes on rising prices.
- Coins kept for further work, on liquidity only: BTC, ETH, SOL.

## strategy-lab-signals-v1 — REGISTERED BEFORE SCORING

- 12 signals, one fixed setting each, on BTC, ETH and SOL perpetuals (36 combinations): `strategy_lab/signal_scan.py`.
- Select 2021-2023 (P2-P5 from 2022, when positioning data starts); check 2024-2025; 2026 not scored.
- Base costs: 0.055% taker fee (Bybit, the dearer of Bybit and Binance) + 0.03% slippage per side + funding. Stress: 0.05% slippage and a one-hour delay.
- Pass: net profit in both periods on at least 2 of 3 coins in base and in stress, and three-coin timing better than random entry at p < 0.05 in both periods.
- 2024-2025 prices have been used by two earlier scans, so a pass here is a candidate, not proof.

Result (2026-12-24): **0 of 12 PASSED / NOT PROMOTED.** Closest was P3, buying after forced selling: net positive on 3 of 3 coins in both periods, 2 of 3 under stress, but timing p 0.20 in both periods. P4 (p 0.008) and L3 (p 0.014) each looked good in one period only. All results: `strategy_lab/signal_results.csv`, `signal_summary.csv`.

## strategy-lab-flush-v1 — REGISTERED BEFORE SCORING

- P3 unchanged, on the 12 next-largest coins by January 2021 volume, none of which P3 has been scored on. 2022-2023 and 2024-2025; 2026 not scored. Same costs.
- Pass: equal-weight basket net positive in both periods in base and stress, and basket timing p < 0.05 in both periods.

Result (2026-12-24): **FAILED / NOT PROMOTED.** Basket -0.5% in 2022-2023 (timing p 0.24) and +93.9% in 2024-2025 (timing p 0.006); stress was similar. The signal worked in the later period only. Kept as a lead, not a candidate. Results: `strategy_lab/flush_replication.csv`.

## strategy-lab-filters-v1 — REGISTERED BEFORE SCORING

- Five entry filters, one fixed setting each, on P3 (buy forced-selling flush, 72h): bitcoin above its 50-day average; coin above its 200-day average; 24h volatility z > 1; 24h volume z > 2; mean of last three funding rates <= 0. No combinations.
- Equal-weight basket of 15 coins (BTC, ETH, SOL and the 12 replication coins). 2022-2023 and 2024-2025; 2026 not scored. Same costs and stress as strategy-lab-signals-v1.
- Pass, in both periods and in base and stress: net profit; at least 100 trades; higher net profit per trade and a smaller worst drop than no filter; timing p below 0.0378. That level is sqrt(0.05/35), which allows for all 35 variants tried so far.
- These prices suggested the P3 lead, so a pass is a candidate for one validation run on 2026, not proof. If none passes, P3 is dropped.

Result (2026-12-24): **0 of 5 PASSED. P3 IS DROPPED.** All five missed the timing level in 2022-2023 (best p 0.069, needed 0.0378). Closest was C, high volatility: +9.5% (p 0.126) then +64.8% (p 0.003). All results: `strategy_lab/filter_results.csv`. 2026 remains unscored; 35 variants tried in total.

## strategy-lab-carry-v1 — REGISTERED BEFORE SCORING

- Long coin, short the same amount of its USDT perpetual, collect funding. BTC, ETH, SOL and an equal mix; `strategy_lab/carry_test.py`.
- K1: 2/3 of capital in coin, 1/3 collateral, always on. K2: 1/2 and 1/2, always on. K3: as K1, but opened when trailing 7-day funding is above 10% a year and closed below 2%; idle cash earns nothing.
- Return on all capital. Per side: spot 0.10%, futures 0.055%, slippage 0.03% (stress 0.05% and a one-hour delay). Rebalance when collateral/short leaves 0.20-0.70 (K1, K3) or 0.50-2.00 (K2). Liquidation at 2%, checked on hourly highs, loses all collateral.
- Compared with 3-month US Treasury bills: 0.04, 2.09, 5.28, 5.18, 4.21% for 2021-2025 (FRED RIFLGFCM03NA).
- Pass, for the equal mix, in 2021-2023 and 2024-2025, base and stress: beats cash; p < 0.036 that it does not (sqrt(0.05/38)); no losing calendar year; worst drop under 10%; no liquidation on any coin.
- Seen beforehand: yearly funding totals per coin for 2021-2025 (gross, on futures size). No net result was seen. 2026 not scored.
- Not modelled: exchange failure, stablecoin losing its peg, forced deleveraging.

Result on Binance data (2026-12-24): **0 of 3 PASSED / NOT PROMOTED.** Equal mix, base, per year in 2021-2023 then 2024-2025, against cash at 2.5% and 4.8%: K1 -1.1% and +5.9%; K2 +4.3% and +4.4%; K3 +7.9% and +4.3%. All three lost money in 2022 and earned less than cash in 2025. K1 was liquidated on SOL three times and on BTC once. The BTC event (2021-07-26) was a last-price spike; exchanges liquidate on mark price, so it is probably overstated and K1 fails without it. Bybit was not tested: its API refuses requests from the country this environment runs in. Results: `strategy_lab/carry_results.csv`, `carry_yearly.csv`.

## strategy-lab-strongweak-v1 — REGISTERED BEFORE SCORING

- Every Monday 00:00 UTC, put half of capital long across the 8 strongest coins and half short across the 8 weakest; `strategy_lab/strong_weak.py`. Three rankings: S1 7-day return, S2 28-day return, S3 28-day return divided by volatility.
- Universe: the 32 coins from strategy-lab-coins-v1, fixed by January 2021 volume, so later losers and delisted coins stay in. Coins listed after January 2021 are missing. A delisted coin is closed at its last price.
- Per side: 0.055% fee + 0.05% slippage, on longs and shorts, plus funding on both. Stress: 0.10% slippage and a one-hour delay.
- Pass, in 2021-2023 and 2024-2025, base and stress: net profit; beats 3-month Treasury bills; higher return per unit of worst drop than holding BTC; chance that random coin picks do as well below 0.0349 (sqrt(0.05/41), counting all 41 variants).
- 2026 not scored. These prices were used by earlier scans, so a pass is a candidate for one validation run.

Result (2026-12-24): **0 of 3 PASSED / NOT PROMOTED.** Base net, 2021-2023 then 2024-2025: S1 -9.5% and +35.5% (random p 0.247, 0.022); S2 -19.9% and +16.2% (0.464, 0.116); S3 -24.3% and +21.6% (0.528, 0.076). The later gain came almost entirely from 2025. 41 variants tried in total, none passed. Results: `strategy_lab/strong_weak_results.csv`, `strong_weak_yearly.csv`.

## strategy-lab-model-v1 — REGISTERED BEFORE SCORING

- One gradient-boosted tree model, one setting, one run: `strategy_lab/pilot_model.py`. If it fails, the search ends (Dmitrii's decision, 2026-12-24).
- 15 coins (BTC, ETH, SOL and the 12 replication coins), one row per coin per day, 20 inputs: returns, distance to averages, volatility, RSI, volume, buying pressure, open interest, account ratios, funding and bitcoin's trend.
- Predicts the 72-hour return after funding. Refit each quarter on all earlier rows whose outcome is already known. First prediction 2022-01-01, so every scored prediction is out of sample.
- Trades long above +0.4% predicted and short below -0.4%, equal capital per coin, each daily call held three days as a third of the position.
- Costs and stress as in strategy-lab-signals-v1. 2022-2023 and 2024-2025; 2026 not scored.
- Pass for the 15-coin basket, both periods, base and stress: net profit; beats Treasury bills; higher return per unit of worst drop than BTC; at least 100 trades; timing p below 0.0345 (sqrt(0.05/42), counting all 42 variants).
- The inputs were chosen after seeing earlier scans of these prices, so a pass is a candidate for one validation run.

Result (2026-12-24): **FAILED / NOT PROMOTED.** 15-coin basket, base: -28.2% in 2022-2023 (timing p 0.53) and +61.5% in 2024-2025 (timing p 0.081). On BTC, ETH and SOL it lost money in both periods. Rank correlation of prediction and outcome: -0.003 and 0.030. Results: `strategy_lab/model_results.csv`, `model_yearly.csv`.

## strategy-lab-elliott-v1 — REGISTERED BEFORE SCORING

- Requested by Dmitrii after the model was registered, so the search was extended. Code: `strategy_lab/elliott.py`. Four versions: wave 3 and wave 5 entries, each with and without a strong-signal filter.
- 4-hour bars, swings confirmed by a close 3 ATR(14) from the extreme and usable only from that bar. Trades only in the direction of the 50-day average. Shorts mirror longs.
- E1 (wave 3): wave 2 retraces 38.2-78.6% of wave 1; buy the first close above the wave 1 high. Stop at the wave 2 low, target 1.618 times wave 1.
- E2 (wave 5): wave 2 holds the start, wave 3 is higher and at least as long as wave 1, wave 4 stays above the wave 1 high and retraces 23.6-50% of wave 3; buy when wave 4 is confirmed. Stop at the wave 4 low, target one length of wave 1.
- Exit on an hourly close beyond stop or target, or after 30 days. Strong signal: volume above 1.5 times its 20-bar average and ADX(14) above 25 on the entry bar.
- 32 coins from strategy-lab-coins-v1, equal capital, 1x. Costs and stress as in strategy-lab-signals-v1. 2021-2023 and 2024-2025; 2026 not scored.
- Pass for the 32-coin basket, both periods, base and stress: net profit; beats Treasury bills; higher return per unit of worst drop than BTC; at least 100 trades; timing p below 0.0330 (sqrt(0.05/46), counting all 46 variants).

Result (2026-12-24): **0 of 4 PASSED / NOT PROMOTED.** Closest of all 46 variants so far was E1 (wave 3, no filter), base: +21.4% in 2021-2023 (754 trades, timing p 0.192) and +31.3% in 2024-2025 (544 trades, p 0.145). It beat Treasury bills in both periods and under stress, but failed the timing level and returned less per unit of drop than BTC in 2024-2025. The strong-signal filter made E1 worse: net per trade fell from +1.1% to -1.6%, and from +2.0% to +0.6%. E2 lost money in both periods. Results: `strategy_lab/elliott_results.csv`.

## strategy-lab-turtle-v1 — REGISTERED BEFORE SCORING

- Dmitrii asked for a "TT strategy". Assumed to mean Turtle Trading; not confirmed. Code: `strategy_lab/turtle_rules.py`.
- T1: enter on a 20-day breakout, exit on a 10-day one; skip the breakout if the last one would have won, but always take a 55-day breakout. T2: enter on 55 days, exit on 20. Long and short.
- N is the 20-day average true range. One unit risks 1% of equity per N. Add a unit every N/2 up to 4 per coin. Stop 2N from the last fill price seen at decision. At most 6 units per side, the classic limit for closely related markets, because crypto coins move together. No leverage: a unit is not opened if it would take exposure above 1x.
- Each system with and without one strict filter on the first entry: daily volume above 1.5 times its 20-day average and ADX(14) above 25, the same thresholds as strategy-lab-elliott-v1.
- Channels and N use completed days. Signals are read on hourly closes and filled at the next hourly open. 32 coins, costs and stress as in strategy-lab-signals-v1. 2021-2023 and 2024-2025; 2026 not scored.
- Pass for 32 coins, both periods, base and stress: net profit; beats Treasury bills; higher return per unit of worst drop than BTC; at least 100 trades; timing p below 0.0316 (sqrt(0.05/50), counting all 50 variants).

Result (2026-12-24): **0 of 4 PASSED / NOT PROMOTED.** 32 coins, base, 2021-2023 then 2024-2025: T1 -5.5% and -55.4%; T1 strong only -25.4% and +606.7%; T2 -59.3% and +14.6%; T2 strong only -49.7% and +376.3%. Worst drops were 52% to 88%. No timing p was below 0.07 on 32 coins. The filter helped in 2024-2025 for both systems, and in 2021-2023 only for T2. The large 2024-2025 gains rest on 73 and 50 trades. One equity curve was rebuilt independently from its positions and matched. Results: `strategy_lab/turtle_results.csv`. 50 variants tried in total, none passed.

## strategy-lab-grid-v1 — REGISTERED BEFORE SCORING

- Dmitrii asked for long and short, several risk-to-reward ratios and filters, ranked by total profit. Code: `strategy_lab/grid.py`. The full grid is 720 versions and is fixed here:
  - 6 entries on 4-hour closes: Elliott wave 3, wave 5, 20-day breakout, 55-day breakout, RSI(14) reversal at 30/70, squeeze breakout.
  - 3 directions: long only, short only, both.
  - Stop at 2 or 5 ATR(14); target at 1, 2, 3 or 5 times the stop. Exit on an hourly close beyond either, or after 30 days.
  - 5 filters: none; coin on the right side of its 50-day average; strong signal (volume and ADX as before); ATR above its 90-day median; bitcoin on the right side of its 50-day average.
- 32 coins. Each trade risks 1% of equity, at most 25% of equity per trade and 1x in total. Costs and stress as in strategy-lab-signals-v1.
- Walk-forward: choose by total net profit on 2021-2022 and score 2023; choose on 2021-2023 and score 2024; choose on 2021-2024 and score 2025. At least 100 trades in the years used to choose. Two portfolios: the single best version, and the five best in equal parts.
- Luck: the whole search, selection included, is repeated 2,000 times with all positions slid to another start time.
- Pass, on 2023-2025, base and stress: net profit; beats Treasury bills; the shuffled search does as well less than 1% of the time (stricter than 5% because of the 50 earlier versions on the same years). Total profit is reported first, with the worst drop and holding BTC beside it.
- 2026 not scored. Wave rules are unchanged, except that the trend condition is now one of the filters.

Result (2026-12-24): **BOTH PORTFOLIOS FAILED / NOT PROMOTED.** Scored on years not used to choose, 2023-2025, base: the single best version +47.5% (+22.5%, +56.3%, -23.0% by year; worst drop -44.9%; +24.1% under stress); the five best +4.9% (-8.1% under stress). Treasury bills made 15.4% and holding BTC 313% (worst drop -35.2%). The shuffled search did at least as well 37% and 68% of the time.

- The best version was the same in all three folds: wave 3, long and short, stop 2 ATR, target 2 times the stop, bitcoin-trend filter.
- 246 of 720 versions made money over 2021-2025: 99 long only, 57 short only, 90 both.
- Correction after the first run: the luck check had picked versions by simple yearly sums, while the reported portfolios are picked by compounded profit, so for the single best it tested a different version (p 0.80). It now tests the reported versions (p 0.37). Picks, profits and the verdict did not change.
- Results: `strategy_lab/grid_results.csv`, `grid_picks.csv`, `grid_walkforward.csv`.

## strategy-lab-rr-v1 — REGISTERED BEFORE SCORING

- Dmitrii asked for risk-to-reward 1:2 to 1:10 and then a test on unseen data. Code: `strategy_lab/rr_sweep.py`.
- Wave 3, long and short, 2 ATR stop, bitcoin-trend filter, everything else as in strategy-lab-grid-v1, including the 30-day limit. Nine targets: 2 to 10 times the stop. 1:2, 1:3 and 1:5 were already in the grid, so six versions are new and 726 have been searched.
- Same walk-forward choice by total net profit and same shuffled-timing check, run for the nine alone and for all 726. 2026 not scored.
- The version frozen for 2026 is the one of the nine with the most total net profit over 2021-2025, whatever the luck check says. Dmitrii has approved scoring it once on 2026.

Result (2026-12-24): **1:2 CHOSEN IN EVERY FOLD, LUCK CHECK FAILED.** Total net profit fell as the target grew: over 2021-2025 1:2 made +318.7%, 1:3 +94.0%, 1:4 +25.7%, and 1:5 to 1:10 lost between 2.0% and 27.6%. Walk-forward 2023-2025 is unchanged at +47.5% base, +24.1% stress. The shuffled search did as well 11% of the time for the nine alone and 37% for all 726. Results: `strategy_lab/rr_results.csv`, `rr_walkforward.csv`.

Frozen for the single 2026 test: `strategy_lab/FINAL_SPEC.md`.

## strategy-lab-sessions-v1 (registered 2026-12-24, before scoring)

Question from the owner: does trading only with the trend and only in certain exchange sessions make more profit? Code: `strategy_lab/sessions.py`. Same 32 coins, costs, sizing and 2021-2025 data. 2026 stays closed.

- Sessions are judged at the hour of the base fill, in local time so that summer time is handled. Asia: Tokyo weekdays 09:00-15:00. London: weekdays 08:00-17:00 (the last hour runs past the 16:30 close). New York: NYSE days 10:00-16:00, or 10:00-13:00 on early closes; it opens at 09:30, but orders fill on the hour. Also the London and New York overlap, weekdays, weekend, and any time. NYSE holidays were checked against `pandas_market_calendars`. UK and Japanese holidays are ignored.
- A session limits entries only. An open trade is still closed whenever its exit comes.
- 175 versions. Seven are the frozen wave 3 version, one per session. The other 168 are faster entries on 1-hour bars: a break of the 24-hour range, RSI(14) crossing back over 40 (under 60 for shorts), and wave 3 on 1-hour bars. Each is tried with stops of 2 and 4 hourly ATR, targets 1:2 and 1:3, the bitcoin or the coin's own 4-hour trend, and seven sessions, for at most 24 hours. All go long and short, with the trend only.
- Choice: most compounded profit on earlier years, scored on 2023, 2024 and 2025 in turn. The luck check slides positions in time and repeats the search, for the session versions and for all 900 versions so far.
- The frozen version is replaced only if the best of the 175, chosen this way, makes more over 2023-2025 in both base (+47.5%) and stress (+24.1%), and the luck figure for all 900 is no worse than 0.3685.
- 2023-2025 have been searched before, so a win here is still weak evidence.

Result (2026-12-24): **SESSIONS DID NOT IMPROVE THE CHOICE. The frozen version stays.** In every fold the search picked the frozen version itself, wave 3 at any time, so the 2023-2025 result is unchanged (+47.5% base, +24.1% stress). The first run printed "REPLACE" because it compared that version with itself and rounding tipped the comparison. The comparison now needs a real difference; no figure changed.

- Faster 1-hour entries: 31 of 168 made money over 2021-2025 in base, and the walk-forward choice lost 58.6% over 2023-2025 (72.0% in stress).
- Luck: 0.016 for the 175 session versions alone, but 0.368 for all 900 versions, which is the honest count.
- Lead, seen afterwards and not chosen by the rule: wave 3 in New York hours only made +48.6% over 2023-2025 (+57.0% stress) with a worst drop of 13.0% instead of 44.9%. Over 2021-2025 it made +128.4% against +318.7%, on 242 trades.
- Follow-up made after seeing that (`session_chance.py`): 400 random, equally small parts of the wave 3 setups made at least as much in 16% of cases for 2023-2025 and 8.5% for 2021-2025. Their return per worst drop was as good in 9% and 2.5%. New York was also the best of six sessions, which these figures do not allow for. On 4-hour bars, New York fills happen only at 16:00 and 20:00 UTC.

Results: `strategy_lab/session_results.csv`, `session_split.csv`, `session_walkforward.csv`, `session_picks.csv`.

## strategy-lab-rolling-v1 (registered 2026-12-24, before scoring)

The frozen version failed its single test on January to November 2026: $10,000 became $8,141 (branch `claude/project-thread-77276a`). The owner asked for a different approach: find a trend pattern and a false-signal filter on fresh data, then trade it on data the system has not seen. Code: `strategy_lab/rolling.py`.

- **2026 is no longer clean.** It was scored once and these rules were written afterwards. December 2026 has not been downloaded and stays closed, with live prices, for a final check.
- Each month from March 2022 to November 2026, the choice uses only the months before it, and the result counts only the month after it. 57 months in all.
- 256 versions, all long and short and with the trend only: eight patterns (wave 3, 20-day breakout, squeeze breakout, RSI pullback, bounce off the 50-bar average, engulfing bar on 4-hour bars; 24-hour breakout and wave 3 on 1-hour bars), two trends (bitcoin's or the coin's own 300-bar average), eight filters (none, volume surge, strong close, ADX over 25, both trends agree, high volatility, funding not crowded, New York hours) and targets of 1:2 and 1:4. Stops are 2 ATR for 4-hour and 4 ATR for 1-hour patterns. Trades last at most 10 days or 2 days. New York hours were already known to look good on 2021-2025.
- A version can be traded only if, in the learning window, it had at least 20 trades, a net profit in both halves, and a t-statistic of daily returns of at least 2. The most profitable is picked. If none qualifies, the month is not traded.
- Main procedure: learn on 6 months, trade up to 3 different patterns in equal parts. Also shown: 3 and 12 months, and one pattern only.
- Pilot model: every month a logistic regression learns on the last 12 months of signals with bitcoin's trend which ones were false, and trades those with an expected result above 0.1 of the stop.
- Same 32 coins, sizing, funding and costs as before. The cost of keeping weights constant as prices move is now charged too.
- Luck: all positions are slid in time 1,000 times and the whole procedure is repeated. The model is compared with random picks from the same months.
- Pass for the main procedure: net profit in base and stress, more than Treasury bills in both, and luck below 5%. A pass would only earn a check on December 2026 and live prices.

Result (2026-12-24): **FAILED.** Main procedure, March 2022 to November 2026: -18.9% base, -33.8% stress, worst drop -56.0%, luck 0.657. Treasury bills made about +21.5% and holding bitcoin +0.3%.

- All six window and pattern-count combinations lost money (-9.6% to -72.5%). Versions that had made the most in the learning window lost on average in the next month in every combination. "No trading" was chosen in 33 of 57 months by the main procedure.
- The pilot model lost 75.7%, 88.1% in stress. It raised the share of winning signals only from 42.5% to 43.3%. Its 0.047 against random picks means it lost less than random picks did, not that it earned.
- Filters: most removed false and good signals in equal shares. New York hours was best on 4-hour bars (win rate 39.5% to 43.4%) but lost in 2025. The filters actually chosen removed 71.3% of false signals and 70.2% of winners on new months, and the average result did not improve.
- Follow-up (`rolling_check.py`): with the frozen version's rules the engine gives -18.56% for 2026, against -18.59% in the independent score, with the same 235 trades.
- The New York lead written down in commit 76c965a, before 2026 was opened for it, made +13.5% in January to November 2026 (+11.7% stress), worst drop -11.3%, on 47 trades. The same positions slid in time earned as much 9.6% of the time, so it is not proven. Across all patterns, New York hours were no better than other hours on the same days in 2026, so there is no clear reason why it should work. These figures charge the cost of keeping weights constant.

Results: `strategy_lab/rolling_results.csv`, `rolling_picks.csv`, `rolling_filters.csv`.

## strategy-lab-matrix-v1 (registered 2026-12-24, before scoring)

A matrix of 273,504 versions on the 40 most liquid coins of each month, delisted contracts included, with early rejection in five stages. The method, thresholds, luck check and pass mark are in `strategy_lab/MATRIX_METHOD.md`. The method and code were reviewed by the Fable model and changed before any real price was scored. 2021-2026 are not clean data; December 2026 stays closed.

Result (2026-12-24): **NOTHING PASSED STAGE 1.** Of 6,985 checks (up to 924 cells at 8 dates, each with enough signals), none reached a t-statistic of 3, so no version was traded and the profit is zero. In the scrambled runs the middle count was also zero.

Diagnosis afterwards, with no threshold changed (`strategy_lab/matrix_diagnosis.py`):

- 1,999 checks had an average return above twice the cost, 1,411 also beat the trend alone by that much, and 45 of those had a t of at least 2. The highest t was 2.55.
- The gate can only see large edges, because the coins move together. A middle cell needed 1.25% per signal on 1-hour bars, 2.5% on 4-hour bars and 5.2% on daily bars. Smaller edges may exist but cannot be told from luck on this history.
- Over all years together, the best of 897 cells had a t of 2.68 (RSI pullback, short, 1 hour, both trends, New York). Scrambled data gave a best cell at least that good 21% of the time.
- 55% of the cells earned less than the round-trip cost.

Results: `strategy_lab/matrix_funnel.csv`, `matrix_results.csv`, `matrix_cells.csv`.

## strategy-lab-neutral-v1 (registered 2026-12-24, before scoring)

Two searches with more information than candles. Part A buys the strongest and shorts the weakest coins by order flow, open interest, positioning, funding and spot, neutral to bitcoin (27,972 versions). Part B trades 11 coins with bitcoin as the indicator on 1-minute to 4-hour bars (34,560 versions). Method, thresholds, luck check, pass mark and the rules of the final test are in `strategy_lab/NEUTRAL_METHOD.md`. The Fable model reviewed method and code, and both were changed before any real result. 218 coins and December 2026 stay closed. 2021-2026 on the other coins are not clean data.

Result of the search (2026-12-24): **part A PASSED the search, part B FAILED.** This is not yet a found strategy: it earns one test on the closed coins.

- Part A, January 2023 to November 2026: +154.1% base, +93.5% stress, worst drop -23.9%, weekly t 2.43, luck 0.006. By year +5.2%, +15.2%, +41.9%, +47.7%. Treasury bills made 19.4%, holding bitcoin 172.5%.
- Checks on the same data, with nothing changed: the gain is uneven. Without its 10 best days it is +29.7%. Order flow alone made +306% and funding alone -1.3%, so the later years carry the result. The gain came from the bought side; the shorts lost a little.
- Part B: three checks passed stage 2, none passed the neighbour stage, nothing was traded.

The picks in `strategy_lab/neutral_picks.csv` are frozen in this commit, before any data of the closed coins beyond daily prices is read. The test is `strategy_lab/neutral_closed.py`, run once.

Final test on the 218 closed coins (2026-12-24, run once): **FAILED.** Frozen picks, January 2023 to November 2026: -12.2% base, -33.8% stress, worst drop -40.1%, weekly t -0.05. By year -15.7%, -8.3%, -0.1%, +13.6%. The same script gives +154.1% on the open coins, as in the search. The weekly correlation of the two is 0.12.

Diagnosis afterwards, with no rule changed:

- If the edge on the open coins were real in full, the closed coins should have shown a t of about 1.6. The result is 1.6 standard errors below that. So the test speaks against the edge but does not exclude a smaller one. Before costs the closed coins made a t of 0.58.
- Funding failed on both lists: -1.3% on open and -54.4% on closed coins.
- Order flow (buy the coins with the most taker buying in the last 7 to 14 days, short the least) made +306% on open and +62.9% on closed coins, t 1.11 on the closed ones. This split was made after seeing the result, so it is a lead and not a finding.
- The closed coins are now used up for January 2023 to November 2026. December 2026 was not opened, because the version did not earn it.

Results: `strategy_lab/neutral_funnel.csv`, `neutral_picks.csv`, `neutral_results.csv`, `neutral_closed_results.csv`, `neutral_closed_daily.csv`, `follow_funnel.csv`, `follow_results.csv`, `follow_cells.csv`.

## strategy-lab-flow-early-v1 (registered 2026-12-25 UTC, before scoring)

One test of the order flow lead on days that no search and no test has used for it: every coin from September 2020 to February 2021 (the search had no tradable coins before March 2021), and the 218 closed coins from March 2021 to December 2022 (their test started in January 2023).

- Rule, unchanged: the four order flow versions that the search picked, in equal parts all the time. Buy the coins with the most taker buying: 7 days, held 1 day, larger half, fifths; 14 days, 1 day, larger half, fifths, calm market only; the same always; 14 days, 7 days, all coins, tenths. Costs, bitcoin hedge and limits as in part A; at least 10 coins, as in the closed test.
- Pass: net profit above zero in base and stress over both parts together, and a weekly t of at least 2 in base.
- Known limits: these days are older than the ones where the versions were picked, and the open coins of 2021-22 lived through the same market. With 2.3 years, an edge the size of the lead would often miss a t of 2, so a fail does not prove there is nothing.
- December 2026 stays closed.

Result (run once): **FAILED on the t-statistic.** Both parts together: +49.6% base, +41.2% stress, worst drop -39.3%, weekly t 1.17 (2 was needed). Every coin September 2020 to February 2021: +17.5%, t 0.95. Closed coins March 2021 to December 2022: +27.4%, t 0.83.

It made money in every period and list tried so far, but never clearly enough to rule out luck. It stays a lead. No unused past data is left for it except December 2026, which stays closed. Results: `strategy_lab/flow_early_results.csv`.

## strategy-lab-listings-v1 (registered 2026-12-25 UTC, before scoring)

A search over the first 60 days of new perpetual listings from January 2021 to September 2026, 7,020 versions, with the small-coin market as a control. Method, thresholds, costs, luck check, pass mark and the final test are in `strategy_lab/LISTINGS_METHOD.md`. The Fable model reviewed method and code, and both were changed before any real result. About 40% of the listings, in `strategy_lab/listings.csv`, and December 2026 stay closed.

Result (2026-12-25 UTC): **FAILED.** January 2023 to November 2026: -73.6% base, -74.1% stress, worst drop -87.2%, weekly t -1.01, luck 0.986. By year -6.5%, +38.9%, -81.0%, +6.8%. All 21 picks were shorts. The closed listings and December 2026 were not opened.

Diagnosis afterwards, with no threshold changed:

- One trade made the loss. A short of COAI without a stop, opened on 2025-09-26, lost 84 times its size when the coin rose from $0.17 to about $17. The price rise is real. In practice the position would have been closed by force on the way, but the account would still have lost most of its money.
- Shorts won 63.6% of 561 trades, yet the average gain is small against such jumps.
- The same search with a stop required on every trade gives +36.5% base, +21.9% stress, worst drop -15.4%, weekly t 1.59 and 1.98 above small coins, luck 0.024. It still misses the pass mark of 2, and the rule was added after seeing the loss. It is a lead, not a finding.

Results: `strategy_lab/listings_funnel.csv`, `listings_picks.csv`, `listings_results.csv`, `listings_trades.csv`.

Correction to strategy-lab-flow-early-v1: order flow made money in all four tests (open and closed coins from 2023, every coin in 2020-21, closed coins in 2021-22), but not in every year. On the open coins it lost 15.1% in 2024.

## strategy-lab-listings-stops-v1 (registered 2026-12-25 UTC, before scoring)

Shorts of new listings where every trade has a stop, a target set by risk to reward and a limit on hourly candles, 1,080 versions. One version is chosen on the 375 open listings. If it meets the go rules, it is frozen and tested once on the 219 closed listings, as Dmitrii agreed on 2026-12-25. Method, costs, go rules and pass mark are in `strategy_lab/LISTINGS_STOPS_METHOD.md`. The Fable model reviewed method and code, and both were changed before any real result. The idea came from the open listings after their loss was seen, so only the closed listings can confirm it. December 2026 stays closed.

Result on the open listings (2026-12-25 UTC): **all go rules met.** The half-year choices made +25.4% base and +24.3% stress from January 2023 to November 2026, worst drop -10.8%, weekly t 1.66, 256 trades. The final version made +51.3% base and +39.2% stress from January 2021, worst drop -3.9%, weekly t 3.42, 5 of 6 years positive. It was picked as the best of 1,080 versions on these same listings, so its figures are flattered.

**Frozen in this commit, before the closed listings are downloaded** (`strategy_lab/listings_stops_frozen.json`): short 30 days after the first bar if takers sold more than they bought in the last 24 hours; stop 15%; target 1.5 times the stop (22.5%); close after 72 hourly candles; 5% of equity a trade.

Data check before the closed test, no result computed: Binance's archive has no funding for TLM (July to September 2021) and BNX (April to June 2022). Their funding was estimated from the hourly premium index with Binance's formula, so that all 219 listings stay in the test. All other prices and funding months are complete.

Final test on the 219 closed listings (2026-12-25 UTC, run once): **FAILED.** January 2021 to November 2026: +9.8% base, +1.9% stress, worst drop -7.3%, weekly t 1.04 (1.65 was needed). Above small coins as a group +5.9% base with t 0.80, and -2.6% in stress. By year +3.1%, -0.9%, +3.2%, -3.8%, +12.4%, -3.7%. 185 trades, 55.7% won, worst trade -1.1% of equity.

- The stop did its job: no trade cost more than 1.1% of equity, where the version without a stop had lost the account.
- Target hit in 12% of trades (median 33 candles), stop in 19% (median 42 candles), closed by the 72-candle limit in 69%. Those last trades earned 2.3% each on average, against 4.7% on the open listings. That is where most of the edge went.
- The idea is closed. The closed listings are used up. December 2026 was not opened.

Results: `strategy_lab/listings_stops_grid.csv`, `listings_stops_picks.csv`, `listings_stops_results.csv`, `listings_stops_trades.csv`, `listings_stops_closed_results.csv`, `listings_stops_closed_trades.csv`.

## strategy-lab-depth-v1 (registered 2026-12-25 UTC, before scoring)

Signals from the order book (money waiting within 1, 2 and 5% of the price) on hourly candles, 2,304 versions, every trade with a stop, a target set by risk to reward and a candle limit. Search on 204 coins, January 2023 to May 2026. 125 coins, and June to November 2026 on every coin, are kept closed for one final test; their prices were used in earlier searches, only their books are new. Method, costs, go rules and pass mark are in `strategy_lab/DEPTH_METHOD.md`. The Fable model reviewed method and code, and both were changed before any real result. December 2026 stays closed.

Result on the 204 search coins (2026-12-25 UTC): **FAILED at the first stage.** None of the 2,304 versions was chosen in any of the five half-years, so nothing was traded, frozen or tested on the closed part. The books of the 125 closed coins were never downloaded. June to November 2026 was not scored and December 2026 was not opened for this search.

- Before costs 810 versions made money, after costs one, and that one only broke even: +0.4% in total over January 2023 to May 2026, -118% of equity at constant size under stress.
- Even before costs no version reached a weekly t of 3 (best 2.94). 108 versions were below -3, which is a real but small effect in the other direction: trading against a one-sided book earned a little, trading with it lost.
- That small edge covers about 3 to 20% of the costs when closed after 4 to 24 candles, and 7 to 30% after 72 candles, averaged over each kind of signal. A trade costs about 0.25%.
- The data was sufficient. The method said beforehand that it could prove 0.02 to 0.40% after costs for 4 to 24 hours.

Results: `strategy_lab/depth_versions.csv`, `depth_funnel.csv`, `depth_results.csv`.

## strategy-lab-combined-v1 (registered 2026-12-25 UTC, before scoring)

One score from order flow, funding and the order book in equal parts, weights and look back set beforehand, trades of 72 to 336 hourly candles with a stop, a target set by risk to reward and a candle limit, 144 versions. Same coins and months as strategy-lab-depth-v1. There is no clean past data for this idea except December 2026, which is too short to prove anything and stays closed: prices, order flow and funding were used before, only the books of the 125 closed coins are new. A pass would be a candidate, not a proof. The mark for the search is a weekly t of 3 instead of 2, because the parts were picked on seen data. Method in `strategy_lab/COMBINED_METHOD.md`, reviewed by the Fable model and changed before any real result.

Result on the 204 search coins (2026-12-25 UTC): **FAILED at the first stage.** No version was chosen in any of the five half-years, so nothing was traded, frozen or tested on the closed part. The books of the 125 closed coins were not downloaded and December 2026 was not opened.

- Before costs 140 of 144 versions made money, after costs 75. The median weekly t after costs was 0.01, the best 2.12.
- All versions in equal parts without a choice, January 2024 to May 2026: -5.3% base, -22.4% stress, worst drop -20.2%.
- On average the edge was about 0.25% a trade before costs, the same as the costs. With a limit of 336 candles it was about 0.5% before and 0.25% after costs; the best case the data can prove is 1.3%.
- Diagnosis afterwards, with no rule changed: each part through the same 144 versions, mean profit before costs against mean costs at constant size: order flow 0.59 against 0.56, funding 0.40 against 0.50, order book 0.05 against 0.83, all three 0.72 against 0.73. Adding the parts up did not beat order flow alone.
- As the method says, a stop is not proof that there is no edge. It shows that any edge is too small to be told apart from luck here.

Results: `strategy_lab/combined_versions.csv`, `combined_results.csv`.

## Search stopped (2026-12-25 UTC)

Dmitrii decided to stop the search for a profitable strategy. No strategy passed a test on unseen data. December 2026 was never opened for a signal or a result, and the order books of the 125 closed coins were never downloaded.
