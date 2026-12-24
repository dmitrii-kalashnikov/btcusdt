# Search with more information than candles, and with the market taken out

The matrix search could only prove large edges, because all coins move together. This search removes the common move, or uses it as the indicator, and adds data that candles do not show. All thresholds are fixed before any real result is seen.

## Kept closed for a final test

- **218 of 499 coins**, picked by a hash of their name. None was in the earlier 32-coin tests. Some appeared in the candle matrix, but their open interest, positioning and spot flow have never been scored. They are not downloaded beyond daily prices and volume.
- **December 2026**, for all coins.

A final test happens once, only for a part that passes this search. 2021-2026 on the other coins have been searched before and are not clean. The rules of that test are fixed now:

- The picks of every half-year are frozen and applied unchanged to the closed coins, January 2023 to November 2026, and then to December 2026.
- Part A: 23 to 41 closed coins are listed in a month, so at least 10 coins are needed instead of 20, and "larger half" means the larger half of the closed list. Part B: the 11 closed coins that were in the monthly top 100 most often.
- To pass: net profit above zero in base and stress, and a weekly t-statistic of at least 2.
- The weekly correlation with the result on the open coins is reported, because both lists lived through the same years. December alone is too short to prove anything.

## Part A. Strongest against weakest coins (`neutral.py`, data from `neutral_data.py`)

- **Coins:** the 100 most liquid of each month by the month before, listed 60 days or more, delisted ones included, closed coins left out. That leaves about 64 a day.
- **Trade:** every day at 01:00 UTC, buy a fifth of the coins and short a fifth by a score known at 00:00. Bitcoin is added so that the total beta is zero. Exposure is at most 1x, and at most 10% in one coin. No trade with fewer than 3 coins on a side. Coins with equal scores enter together; if they are more than twice the fifth, that side is skipped.
- **Scores, 23 in 10 families:** taker buying, buying not explained by price, trade size, unusual volume; open interest change, level, and change with price; top traders' shift, crowd long, top traders against crowd; funding, premium, funding change; spot buying, spot against perpetual buying, spot share; strength against bitcoin; own volatility, largest jump; age; correlation with bitcoin, change of correlation, change of beta.
- **Matrix:** lookbacks of 1, 3, 7, 14 and 30 days; holding 1, 3 and 7 days; all coins or the larger half; high minus low or the reverse. 666 cells and 27,972 versions with the ways of picking and market states below.

## Part B. Bitcoin as the indicator (`follow.py`)

- **Coins:** Solana, Ethereum, XRP, BNB, Dogecoin, Cardano, Chainlink, Litecoin, Avalanche, Polkadot, Bitcoin Cash, from one-minute prices.
- **Signals on closed bars of 1, 5, 15, 60 and 240 minutes:** bitcoin made a large move and the coin did less than half of its usual share; the coin moved away from what bitcoin explains; correlation returned above 0.6 after a break; bitcoin broke its high or low and the coin has not.
- **Matrix:** two levels for each signal; holding 3, 12 or 48 bars; with or without the rule that the trade follows bitcoin's trend on a much longer timeframe; coin alone or hedged with bitcoin by its beta; with the signal or against it. 480 cells and 34,560 versions with filters and exits.
- **New here:** hourly catch-up with bitcoin was tested once before, with one setting on three coins. Minute bars, the gap, the correlation break, the early breakout and the hedge are new.

## The funnel, the same for both parts

Run 8 times, at the start of each half-year from January 2023, on all data before that date.

0. **Worth looking at** (B). A bar length and holding time are dropped if twice the round-trip cost is more than 0.3 of the usual move over that time, measured on prices before 2023.
1. **Edge before costs.** At least 365 days (A) or 200 trades (B). The average before costs is at least twice the cost, with a t-statistic of at least 3 counted by week, in either direction. B: a coin traded alone also needs a t of at least 3 for the same trades hedged with bitcoin, or it may only be following bitcoin's own trend.
2. **Breadth.** Profit after costs in both halves of the past and without the 5 best weeks. A: also in both random halves of the coins, and without the 5 best coins. B: on at least 60% of the coins.
3. **Neighbours.** At least two thirds of the next lookbacks or timeframes, holding times and the other list, level or trend rule are profitable after costs.
4. **Filters**, only for the survivors. A: fifths, tenths, or fifths that buy only above and short only below the coin's own trend; always, or only in one of six market states, if the days left out lost money in both halves. B: nine filters and four exits; a filter must remove at least 5 points and two standard errors more of the false signals than of the winners, in both halves.
5. **New data.** The most profitable version of each family (A, up to 10) or signal (B, up to 5) is traded in the next half-year in equal parts. If nothing survives, nothing is traded.

## Costs

- Taker fee 0.055%. Slippage 0.05% per side for the 40 largest coins and 0.10% for the rest; in part B 0.05% for the coins and 0.02% for bitcoin. Funding included.
- Stress: twice the slippage, and a fill one hour later (A) or 5 minutes after the bar instead of 1 (B).
- **Limit orders** are shown for part A as a third case and never used for choosing. An order at the 01:00 price fills at a 0.02% fee only if that hour trades 0.05% through it. If not, it is filled at the 02:00 price as a taker with 0.05% slippage, so missed fills cost what the price moved.

## Luck

The whole funnel is repeated 1,000 times with the returns before costs of every week multiplied by a random +1 or -1, the same for all cells. This keeps how cells move together and removes any real edge. Costs stay as they are.

## Pass

For each part alone, over January 2023 to November 2026, all of these:

- net profit in base and stress;
- more than Treasury bills earned on the money in use, in both (total net profit is always shown beside it);
- luck below 2.5%, half of 5% because there are two parts;
- a weekly t-statistic of the net profit of at least 2.

A pass earns one test on the closed coins and December 2026, and nothing else.

## Data that is not free

Binance's free archive has no liquidations, and Bybit's servers refuse this machine's country. CoinGlass sells daily history of liquidations and open interest across exchanges from $29 a month. Hourly history costs $299 a month and goes back 360 days. Nothing was bought.

## Review by the Fable model, before any real result

It found no look-ahead in either part. It ran both on invented prices with real, dead and missing edges.

| Finding | Change |
|---|---|
| Part A passed at luck below 5% in the code, not 2.5% | Fixed |
| The luck check can miss an edge that worked in the past and then died: the scrambled runs mostly trade nothing | The weekly t of at least 2 on new data was added to the pass |
| Part B could take bitcoin's own trend for a coin that lags bitcoin | Hedge by beta, and the hedged-twin rule. The review proposed t 2; on invented prices that let 7 versions through, so it is 3. One of 4 invented trend-only runs still passed, so a pass of an unhedged version needs a second look |
| The test on closed coins could not run as written | Rules written above |
| Equal scores were ordered by name | They enter together |
| One coin could hold half of the money | 10% limit, 3 coins a side |
| The 19.4% mark mostly tested how often part B trades | Compared on the money in use |
| Part B wasted most of its work on very short holds | Stage 0 |
| Small cost errors for limit orders, bitcoin slippage and state switches | Fixed |

Not changed: stages 2 to 4 reject little beyond stage 1 but are repeated in the luck check, so they do no harm; part A is quick enough without a stage 0; the worst drop in part B counts a trade on its first day.

**What this search can see:** in part A an edge near 18% a year before costs (Sharpe 1.4) is found, one near 12% (Sharpe 0.9) is not. The method cannot confirm small edges on five years of data.
