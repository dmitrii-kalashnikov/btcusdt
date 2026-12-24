# Frozen version for the 2026 test

Elliott wave 3, long and short, risk-to-reward 1:2, in the direction of bitcoin's trend.
Frozen on 2026-12-24 in commit `08cea26d0e6f6e636c6963aff7662780b99d09fe`. 2026 has not been scored. It may be scored once.
Nothing below may change after that score is seen.

## Data

- Binance USD-M perpetual hourly klines and funding rates, monthly archives: `data/futures/um/monthly/klines/<SYMBOL>/1h/` and `.../fundingRate/<SYMBOL>/`. Check each file against its `.CHECKSUM`.
- 32 coins against USDT: BTC ETH XRP LINK LTC DOGE DOT BCH XLM ADA EOS UNI SUSHI YFI BNB TRX CRV MKR AAVE GRT SXP 1INCH ETC XTZ SOL VET IOST AVAX ZEC ATOM ALPHA XMR. The list was fixed by January 2021 volume. A coin with no data in a month cannot trade in it, and an open trade in a delisted coin closes at its last price.
- History starts 2021-01-01 00:00 UTC and runs without a break into 2026. Do not restart the averages in 2026.
- A bar is labelled by its opening time. Missing hours carry the last close with zero volume. Funding timestamps are floored to the hour.
- 4-hour bars start at 00, 04, 08, 12, 16 and 20 UTC.

## Indicators, on 4-hour bars

- ATR: true range smoothed with alpha 1/14, starting from the first bar's high minus low (`ewm(alpha=1/14, adjust=False)`).
- Bitcoin trend: up if bitcoin's close is above the mean of its last 300 4-hour closes, down if below.

## Swing points

- Follow the highest high and lowest low since the last confirmed swing.
- A high is confirmed by the first close more than 3 ATR below it. A low is confirmed by the first close more than 3 ATR above it. The ATR is that of the confirming bar.
- Highs and lows alternate. After a high is confirmed, the search for the low starts at the bar of that high, and the reverse for lows.
- A swing may be used only from the bar that confirmed it. The exact start-up and tie rules are in `swings()` in `elliott.py`.

## Entry, long (a short is the same on mirrored prices)

Judged at the close of each 4-hour bar, from bar number 330 of the coin's history (counting from 0). Bars 300 to 329 cannot open a trade but do use up the chance in rule 4.

1. The last three confirmed swings are low W0, high W1, low W2.
2. W2 is above W0, and (W1 - W2) / (W1 - W0) is between 0.382 and 0.786, ends included.
3. The close is above W1, above W2, and below W2 + 1.618 x (W1 - W0).
4. Conditions 1 and 2 with a close above W1 count once per confirmed W2. The first such bar is the only chance, even if a later condition or filter then rejects it.
5. Bitcoin's trend is up at that bar (down for shorts).
6. The coin has no open trade. A new trade can be decided from the hour after the last exit was decided.

## Exit

- Risk R = 2 x ATR / close, both from the entry bar. It is a share of the entry bar's close, not of the fill price.
- At every hourly close, starting with the entry bar's own, compare the move since the entry bar's close with the levels. Stop: a loss of R or more. Target: a gain of 2R or more.
- Time limit: 720 hours after the decision.
- Stops and targets are read on hourly closes, not inside the hour, so a loss can be larger than R.

## Size

- Weight of a trade = min(1% / R, 25%) of equity, positive for longs and negative for shorts.
- If the sum of absolute weights at any hour is above 100%, all weights are scaled down to total 100%.
- Weights are held constant as a share of equity. The small trades needed to keep them constant are not charged, which slightly flatters the result.

## Fills and costs

| | Base | Stress |
| --- | --- | --- |
| Fill after a decision at an hourly close | next hourly open | one hour later than that |
| Taker fee per side | 0.055% | 0.055% |
| Slippage per side | 0.03% | 0.05% |

- Fee and slippage apply to every change in weight, scaling included. Funding is charged on the weight held during the hour that ends at the settlement.
- Hourly portfolio return = sum of weight x (open-to-open return - funding) - costs. Hourly returns compound.

## Figures to reproduce before opening 2026

| Year | Base | Stress | Trades decided |
| --- | --- | --- | --- |
| 2021 | +74.04% | +67.72% | 227 |
| 2022 | +63.14% | +48.31% | 302 |
| 2023 | +22.45% | +28.24% | 302 |
| 2024 | +56.31% | +38.12% | 257 |
| 2025 | -22.96% | -29.94% | 277 |
| **2023-2025** | **+47.47%** | **+24.10%** | 836 |

Worst drop 2023-2025, base, hourly: -44.88%. Average exposure 2021-2025: 40.7%.
Every trade is in `frozen_trades.csv` and every daily return in `frozen_daily.csv`.
2021-2022 were used to choose this version, so they are not evidence. 2023-2025 were chosen walk-forward, but the same years had been searched before.

## The 2026 test

- Score hours from 2026-01-01 00:00 to 2026-11-30 23:00 UTC, the last full monthly archive. Trades already open on 1 January are carried in.
- Report first: total net profit on $10,000, base and stress. Then worst drop, number of trades, long and short separately, and holding bitcoin and Treasury bills over the same months.
- Pass, set before the score: net profit in base and stress; more than Treasury bills; more return per unit of worst drop than holding bitcoin; at least 30 trades; and less than a 5% chance that the same 2026 positions slid to other start times earn as much.
- A failure ends this version. No setting may be adjusted and scored on 2026 again.

## Known weak points

- The luck check on 2021-2025 failed: a shuffled search did as well 11% of the time for the nine targets and 37% for all 726 versions.
- It lost 23% in 2025, the most recent year scored.
- Larger targets did worse at every step from 1:2 to 1:7.
