# Search with more information than candles, and with the market taken out

The matrix search could only prove large edges, because all coins move together. This search removes the common move, or uses it as the indicator, and adds data that candles do not show. All thresholds are fixed before any real result is seen.

## Kept closed for a final test

- **218 of 499 coins**, picked by a hash of their name. None was in the earlier 32-coin tests. Some appeared in the candle matrix, but their open interest, positioning and spot flow have never been scored. They are not downloaded beyond daily prices and volume.
- **December 2026**, for all coins.

A final test happens once, only for a version frozen after this search passes. 2021-2026 on the other coins have been searched before and are not clean.

## Part A. Strongest against weakest coins (`neutral.py`, data from `neutral_data.py`)

- **Coins:** the 100 most liquid of each month by the month before, listed 60 days or more, delisted ones included, closed coins left out. That leaves about 64 a day.
- **Trade:** every day at 01:00 UTC, buy a fifth of the coins and short a fifth by a score known at 00:00. Bitcoin is added so that the total beta is zero. Exposure is at most 1x.
- **Scores, 23 in 9 families:** taker buying, buying not explained by price, trade size, unusual volume; open interest change, level, and change with price; top traders' shift, crowd long, top traders against crowd; funding, premium, funding change; spot buying, spot against perpetual buying, spot share; strength against bitcoin; own volatility, largest jump; age; correlation with bitcoin, change of correlation, change of beta.
- **Matrix:** lookbacks of 1, 3, 7, 14 and 30 days; holding 1, 3 and 7 days; all coins or the larger half; high minus low or the reverse. 666 cells and 27,972 versions with the ways of picking and market states below.

## Part B. Bitcoin as the indicator (`follow.py`)

- **Coins:** Solana, Ethereum, XRP, BNB, Dogecoin, Cardano, Chainlink, Litecoin, Avalanche, Polkadot, Bitcoin Cash, from one-minute prices.
- **Signals on closed bars of 1, 5, 15, 60 and 240 minutes:** bitcoin made a large move and the coin did less than half of its usual share; the coin moved away from what bitcoin explains; correlation returned above 0.6 after a break; bitcoin broke its high or low and the coin has not.
- **Matrix:** two levels for each signal; holding 3, 12 or 48 bars; with or without the rule that the trade follows bitcoin's trend on a much longer timeframe; coin alone or hedged with bitcoin; with the signal or against it. 480 cells and 34,560 versions with filters and exits.
- **New here:** hourly catch-up with bitcoin was tested once before, with one setting on three coins. Minute bars, the gap, the correlation break, the early breakout and the hedge are new.

## The funnel, the same for both parts

Run 8 times, at the start of each half-year from January 2023, on all data before that date.

1. **Edge before costs.** At least 365 days (A) or 200 trades (B). The average before costs is at least twice the cost, with a t-statistic of at least 3 counted by week, in either direction.
2. **Breadth.** Profit after costs in both halves of the past and without the 5 best weeks. A: also in both random halves of the coins, and without the 5 best coins. B: on at least 60% of the coins.
3. **Neighbours.** At least two thirds of the next lookbacks or timeframes, holding times and the other list, level or trend rule are profitable after costs.
4. **Filters**, only for the survivors. A: fifths, tenths, or fifths that buy only above and short only below the coin's own trend; always, or only in one of six market states, if the days left out lost money in both halves. B: nine filters and four exits; a filter must remove at least 5 points and two standard errors more of the false signals than of the winners, in both halves.
5. **New data.** The most profitable version of each family (A, up to 10) or signal (B, up to 5) is traded in the next half-year in equal parts. If nothing survives, nothing is traded.

## Costs

- Taker fee 0.055%. Slippage 0.05% per side for the 40 largest coins and 0.10% for the rest; 0.05% in part B. Funding included.
- Stress: twice the slippage, and a fill one hour later (A) or 5 minutes after the bar instead of 1 (B).
- **Limit orders** are shown for part A as a third case and never used for choosing. An order at the 01:00 price fills at a 0.02% fee only if that hour trades 0.05% through it. If not, it is filled at the 02:00 price as a taker, so missed fills cost what the price moved.

## Luck

The whole funnel is repeated 1,000 times with the returns before costs of every week multiplied by a random +1 or -1, the same for all cells. This keeps how cells move together and removes any real edge. Costs stay as they are.

## Pass

For each part alone: net profit in base and stress over January 2023 to November 2026, more than Treasury bills (19.4%) in both, and luck below 2.5%, half of 5% because there are two parts. A pass earns one test on the closed coins and December 2026, and nothing else.

## Data that is not free

Binance's free archive has no liquidations, and Bybit's servers refuse this machine's country. CoinGlass sells daily history of liquidations and open interest across exchanges from $29 a month. Hourly history costs $299 a month and goes back 360 days. Nothing was bought.
