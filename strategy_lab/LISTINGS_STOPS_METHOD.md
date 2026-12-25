# Shorting new listings with a stop, a target and a candle limit

The first listings search lost its account on one short without a stop. From now on every strategy in this project has a stop, a target set by risk to reward, and a limit on how many candles to wait. If neither is hit in time, the trade closes at the market price.

This idea came from the open listings after their loss was seen, so results on them prove little. They are used to pick one version. The proof is one test on the 219 closed listings. All rules below are written before any result with stops, targets and candle limits is seen.

## Trades (`listings_stops.py`)

- **Entry:** short 4 hours, 1, 3, 7, 14 or 30 days after the first bar, filled 5 minutes after the signal. Always, or only if takers sold more than they bought in the last 24 hours.
- **Stop:** 10%, 15%, 25% or 40% above the entry.
- **Target:** 1, 1.5, 2, 3, 5 or 8 times the stop, at most 80% below the entry.
- **Limit:** 24, 72, 168, 336 or 720 hourly candles.
- That makes 1,080 versions.

One-minute prices decide which level is hit first. If both are hit in the same minute, the stop counts.

## Costs

- Taker fee 0.055% each way. Entry slippage 0.50% in the first 24 hours, 0.30% on the second day, 0.20% later. A close by time pays 0.20%. Funding included.
- **A stop can be jumped over.** It fills halfway between its level (or the minute's open, if that is worse) and the highest price of that minute, or at the next minute's open if that is worse, and then pays 0.50% slippage.
- A target is a resting order. It counts only if the price trades 0.05% beyond it.
- **Stress:** the entry one hour later, the stop at the highest price of the minute, and twice the slippage.

## Size

A trade loses 1% of equity at its stop, costs included. It is at most 5% of equity, and smaller if 1.5 times the most trades open at once in the year before would pass 1x. All trades together never pass 1x.

## Choosing one version on the open listings

A version must have made money after costs with at least 40 trades, in both halves of its trades, without its 5 best trades, and with 5 more trades as bad as the worst one with the same stop in any listing at any age. Among those, the choice is the one with the highest weekly t-statistic averaged over itself and its neighbours in age, stop, target and limit. This prefers a good area over one lucky point.

The same choice is made at the start of each half-year from January 2023, using only earlier data, and traded for the next half-year. This shows what the choosing itself is worth.

## Go or stop

The closed listings are used only if all of these hold on the open listings:

- the half-year choices made money from 2023 on, and more than small coins as a group, in base and stress, with a choice in at least 5 of 8 half-years and at least 60 trades;
- the final version made money in base and stress, in at least 4 of 6 years, with a weekly t of at least 2;
- it made more than small coins as a group, in base and stress;
- its worst drop is no deeper than -35%, and no single trade cost more than 5% of equity, in base.

If one fails, the closed listings stay closed.

## The one test on the closed listings

The version and its size are frozen and pushed first. Then the closed listings are downloaded and the version is applied once, January 2021 to November 2026. To pass: net profit above zero in base and stress, and a weekly t of at least 1.65 in base, both for the profit and for the part above small coins as a group, with the same limits on the worst drop and the worst trade. Before any result is shown, the run checks that every listing, price and funding month is there. December 2026 stays closed.

The closed listings lived through the same years as the open ones. So a pass shows that the effect is not tied to certain coins, but not that it will last.

## Review by the Fable model, before any real result

It found no look-ahead and no fault in exits, funding, costs or bookkeeping.

| Finding | Change |
|---|---|
| In invented prices with rare jumps and no edge, 4 of 12 sets reached the closed test | Worst trade of any listing in the choice, limits on the worst drop and the worst trade, largest trade 5% instead of 10% |
| The closed run could use a wrong version or an old file | Version, size and commit are checked; the file exists only after a go |
| Missing data could drop trades without notice | Data check before the closed run |
| The half-year check could pass on a few trades | At least 5 choices, 60 trades, and above small coins |
| The test did not cover jumps and funding | Cases added |
