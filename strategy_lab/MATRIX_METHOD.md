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

The search is run 8 times, at the start of each half-year from January 2023. Each time it sees only the 24 months before (22 for the first).

1. **Edge before costs.** Average return after a fixed time (1 day on 1-hour bars, 2 days on 4-hour bars, 5 days on daily bars) is at least twice the round-trip cost of 0.21%, with a t-statistic of at least 2 counted by day. No stops, targets or filters yet.
2. **Breadth.** At least 100 signals (50 on daily bars) on 15 coins; profit after costs in both halves of the window, on at least 55% of coins with 3 or more signals, and without the 5 best days.
3. **Neighbours.** At least two thirds of the neighbouring cells (next timeframe, other trend rule, any time against one session, half and double the holding time) earn more than the cost.
4. **Filters, stops and targets**, only for the survivors. A filter set must remove a share of false signals at least 5 points larger than the share of winners it loses, keep at least 50 signals (25 on daily bars), earn in both halves, and earn with at least 6 of the 8 stop and target pairs. The most profitable version of each cell is kept.
5. **New data.** Up to 10 versions, the most profitable first, one per timeframe, pattern and side, are traded in the next half-year. If nothing survives, nothing is traded.

## Trading and costs

- A signal is read at the close of its bar and filled at the next hourly open. Stops and targets are read on hourly closes and filled at the next open. Longest trade: 2, 10 or 30 days.
- 1% of equity at risk per trade, at most 25% of equity in one trade, one open trade per coin and version, at most 1x in total.
- Taker fee 0.055% and slippage 0.05% per side, funding included. Stress: slippage 0.10% and a fill one hour later. Keeping weights constant as prices move is charged.

## Luck

The whole funnel is repeated 200 times on scrambled data: every signal keeps its hour, side, filters and liquidity rank, but all are moved together by a random number of weeks, at least 5. The report compares how many versions survive each stage, and the profit on new half-years, with the real data.

## Pass

Net profit in base and stress over January 2023 to November 2026, more than Treasury bills in both, and fewer than 5% of scrambled runs with as much profit on new half-years. A pass would only earn a test on December 2026 and live prices.
