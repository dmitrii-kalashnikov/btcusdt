# Matrix search with early rejection

Goal: search many strategies at once, but drop the hopeless ones with the cheapest test first. All thresholds below are fixed before any result is seen. Code: `matrix.py`, coin list: `universe.py`.

## Data

- Binance USD-M perpetuals, hourly prices and funding, December 2020 to November 2026. December 2026 stays closed.
- Each month uses the 40 coins with the highest median daily volume in the month before, listed for at least 60 days. Contracts delisted later are included. Contracts on shares, metals, oil and indices are left out.
- 2021-2026 have been used in earlier searches, and January to November 2026 was scored once. This is not clean data. Only December 2026 and live prices are.

## The matrix

| Part | Values |
| --- | --- |
| Timeframe | 1 hour, 4 hours, 1 day |
| Pattern | 14: wave 3, 20-bar breakout, 55-bar breakout, squeeze breakout, RSI pullback, average bounce, engulfing bar, pin bar, inside-bar break, big bar, 20/50 cross, failed breakout, three-bar pullback, volume climax |
| Side | long, short |
| Trend, always with the trade | bitcoin's, the coin's own, both |
| Entry session | any time, Asia, London, New York, weekend (daily bars: any time only) |
| Filters | none, 8 single filters, 28 pairs |
| Stop and target | 1.5 or 3 ATR; 1:1, 1:2, 1:3, 1:5 |

The first five parts make 924 cells. With filters, stops and targets there are 273,504 versions.

## The funnel

The search is run 8 times, at the start of each half-year from January 2023. Each time it sees only the 24 months before (22 for the first). A signal does not count again while the same pattern and side fired on that coin in the last 24 one-hour, 12 four-hour or 5 daily bars.

1. **Edge before costs.** At least 100 signals (50 on daily bars). Average return after a fixed time (1 day on 1-hour bars, 2 days on 4-hour bars, 5 days on daily bars) is at least twice the round-trip cost of 0.21%, and also beats simply being with the trend at the same hours by that much, with a t-statistic of at least 3 counted by week. No stops, targets or filters yet.
2. **Breadth.** Signals on at least 15 coins; profit after costs in both halves of the window, on at least 55% of coins with 3 or more signals, and without the 5 best days.
3. **Neighbours that share no signals with the cell.** Signals where only the other trend agrees, the rest of the week (or both halves of the day), and the next timeframes. At least two thirds must earn more than the cost, and at least two must have 20 signals.
4. **Filters, stops and targets**, only for the survivors. The share of false signals a filter set removes, less the share of winners it loses, must be at least 5 points and at least two standard errors, and positive in both halves. The version must keep at least 50 signals (25 on daily bars), earn in both halves, and earn with at least 6 of the 8 stop and target pairs. The most profitable version of each cell is kept.
5. **New data.** Up to 10 versions, the most profitable first, one per timeframe, side and family of patterns, are traded in the next half-year. If nothing survives, nothing is traded.

## Trading and costs

- A signal is read at the close of its bar and filled at the next hourly open. Stops and targets are read on hourly closes and filled at the next open. Longest trade: 2, 10 or 30 days.
- Each trade buys a fixed quantity that puts 1% of equity at risk, at most 25% of equity. One open trade per coin and version, at most 25% in one coin over all versions, at most 1x in total. A trade that finds less than a quarter of its size free is skipped.
- Taker fee 0.055% and slippage 0.05% per side, funding included. Stress: slippage 0.10% and a fill one hour later. Idle money earns nothing.

## Luck

The whole funnel, portfolio included, is repeated 200 times on scrambled data: every signal keeps its hour, weekday, side, filters and liquidity rank, but all are moved together by a random number of weeks, at least 5. The trend is read again at the new time. The report compares how many versions survive each stage, and the net portfolio profit on new half-years, with the real data.

## Pass

Net profit in base and stress over January 2023 to November 2026, more than Treasury bills in both, and luck below 5%. A pass would only earn a test on December 2026 and live prices.

## Review by Fable, before any real data was scored

It found no look-ahead. It judged the draft not fit to run: on random prices without any pattern it still traded about 37 versions and lost 40-75%.

| Finding | Change |
| --- | --- |
| Stage 1 let noise through (t of 2, 20 signals, counted by day) | t of 3, at least 100 signals (50 on daily bars), counted by week |
| Versions were chosen, and luck judged, on profit from overlapping signals that the portfolio cannot take | Repeated signals are dropped, and luck is judged on the portfolio itself |
| Scrambled runs lost the trend, so trend alone could look like skill | The trend is read at the new time, and stage 1 compares each pattern with the trend alone |
| Several versions could pile into one coin; hourly rebalancing was charged | 25% cap per coin; fixed quantities |
| Filter test within noise | Two standard errors, and positive in both halves |
| Neighbours were mostly the same trades | Neighbours that share no signals |
| Slides were not whole weeks; empty coin test passed | Fixed |
| Near-duplicate patterns picked together | One per family |

Two suggestions were not taken. Trading nothing in a half-year when scrambled runs do as well would use later prices, because the slides cover the whole period. Paying Treasury bill interest on idle money was left out, which makes the pass mark harder.

After the changes, with random prices: no version was traded without a planted pattern. Average planted moves of about 2.9% and 1.2% over 48 hours were found. A move of 0.5% was not found.
