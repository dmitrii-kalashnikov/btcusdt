# Signals in the order book

The order book shows how much money waits to buy just below the price and to sell just above it. This search asks whether that says where a coin goes next. All rules below are written before any result on real books is seen.

## Data

Binance publishes the book of every USDT perpetual free of charge since January 2023: about every 30 seconds, the money resting within 1, 2, 3, 4 and 5% on each side. That is a rough picture. It does not show the best bid and ask, single orders, or cancelled orders. Half of the coins miss fewer than 0.3% of the days. Hours with fewer than 20 snapshots are not used.

For every hour the program takes the mean over minutes 0 to 54 of the money within 1, 2 and 5%. An order is sent after the hour closes and filled at the open of the next candle.

## What stays closed

- **Coins:** 125 of the 329 coins that were among the 60 most traded in any month since 2023 were set aside by a hash of their name. Their books are not even downloaded before the final test. The 12 best-known coins always stay on the search side.
- **Months:** the search ends on 1 June 2026 for every coin. June to November 2026 is only used in the final test. December 2026 stays closed for every signal and result; three of its days (21 to 23) of 16 coins were read earlier, only to measure spreads and the size of the book. The books of the search coins for June to November 2026 are already on disk, but only their completeness was looked at, and the search program drops them.

**The prices of all these coins and months were already used in earlier searches. Only the books are new.** The closed coins also lived through the same market as the search coins, which is why the closed months are there as well.

## The smallest edge this data can prove

Measured on prices alone, with random entries, before any book was read. "Needed" is the edge before costs: a round trip costs about 0.24%, plus what can be told apart from luck.

| Hold | Usual move | Provable edge after costs | Needed before costs | Share of the usual move |
|---|---|---|---|---|
| 1 hour | 0.94% | 0.01% | 0.25% | 27% |
| 4 hours | 1.87% | 0.02 to 0.06% | 0.28% | 15% |
| 12 hours | 3.25% | 0.07 to 0.19% | 0.31 to 0.43% | 10 to 13% |
| 24 hours | 4.6% | 0.15 to 0.40% | 0.39 to 0.64% | 8 to 14% |

So there is enough data. Costs are the barrier. Holding for an hour or less is left out because a signal would have to catch over a quarter of the whole move.

## The matrix: 2,304 versions

| Part | Choices |
|---|---|
| Signal | imbalance of bids and asks within 1%, 2% or 5%; change of the 2% imbalance, last 3 hours against the 24 before; near (1%) against far (5%) imbalance; a thin book after a move of the last 3 hours |
| Strength | 1.5 or 2.5 usual deviations of the coin's own last 7 days |
| Direction | with the signal or against it, long and short |
| Trend | any; only with the coin's own trend; only with bitcoin's trend (price against its 200-hour mean) |
| Candle limit | 4, 12, 24 or 72 hourly candles, then the trade closes at the market price |
| Stop | 1 or 2 times the usual move over the limit |
| Risk to reward | 1:1, 1:1.5, 1:2, 1:3 |

A version holds at most one trade per coin. If one candle touches both levels, the stop counts. If a candle opens beyond the stop, the stop fills at that open.

## Costs and size

- Taker fee 0.055% each way. Slippage each way 0.02% for the 10 most traded coins, 0.05% for the next 30, 0.10% for the rest, and twice that at a stop. Real funding.
- **Stress:** twice the slippage and entry one hour later.
- A trade loses 1% of equity at its stop, is at most 10% of equity, and is made smaller if the year before would have used more than 1x. All trades together never pass 1x.

## Early rejection

At the start of each half-year from January 2024, using only earlier data:

1. at least 200 trades and a weekly t of at least 3 **after costs**;
2. profit in both halves, without the 5 best weeks, in at least 60% of the coins, and under stress;
3. at least two thirds of the neighbouring versions make money;
4. up to 3 versions with the best t averaged over their neighbours, from different kinds of signals (the three plain imbalances count as one kind), traded for the next half-year.

**Luck check:** the same funnel runs 1,000 times with the sign of the whole market's results turned at random week by week. At most 5% of those runs may earn as much as the real one.

## Go or stop

The closed part is opened only if the half-year choices made money in base and stress, with a weekly t of at least 2, a worst drop no deeper than -35%, a luck figure below 0.05, and if a version passes at the end of the search.

## The one final test

The versions and sizes are frozen and pushed first. Then the closed books are downloaded and the versions are applied once. To pass, all of these must hold:

- the closed coins, January 2023 to November 2026: profit in base and stress, weekly t of at least 1.65 in base;
- all coins, June to November 2026: profit in base and stress;
- no worst drop deeper than -35%.
