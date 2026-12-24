# The first 60 days after a listing

Every earlier search skipped a coin's first 60 days, so nothing here has been scored before. Listings are many separate events, which helps to tell an edge from luck. All thresholds are fixed before any real result is seen.

## Data

- **Listings:** every new USDT perpetual on Binance from January 2021 to September 2026, delisted ones included, in `listings.csv`. Contracts on shares, funds and metals are left out by their quiet weekends and by name.
- **Kept closed:** about 40% of the listings, picked by a hash of the coin's name. None of the 32 coins from the first tests is among them. Their hourly prices are not downloaded before the final test. December 2026 stays closed.
- Eight old coins under a new name, such as RENDER and POL, are left out.
- **Prices:** hourly bars and the funding actually charged.
- **Small-coin basket (`listings_basket.py`):** equal parts of the coins ranked 31 to 100 by the month before and listed at least 180 days, reset every day. It holds 49 to 70 coins from spring 2021. Before that it is flat.

## The matrix (`listings.py`)

- **When:** 4 hours, 1, 3, 7, 14 or 30 days after the first bar. The order is filled one hour later.
- **Hold:** 1, 3, 7, 14 or 30 days.
- **Side:** buy or short. Alone, or hedged with the same dollar amount of bitcoin or of the small-coin basket. A new coin has too little history for a beta.
- **Stop:** none, or when an hour closes 25% or 50% against the entry. It fills at the next hour's open.
- **Condition:** always; up or down since listing; up or down 30%; funding of the last 24 hours below zero or above 0.10%; takers bought or sold more in the last 24 hours; bitcoin above or below its 50-day average; the coin was on Binance spot for 7 days before, or was not.
- 540 shapes with 13 conditions make 7,020 versions.

## Costs

New coins are thin. In a sample of 45 listings since June 2023, the median amount resting within 0.2% of the price was $1,900 to $4,200 a side in the first month. The weakest tenth had about $1,000.

- Taker fee 0.055%. Slippage on the coin 0.50% a side in the first 24 hours, 0.30% on the second day and 0.20% later. A stop pays 0.50%. Bitcoin 0.02%, basket 0.10%. An exit is charged on the coin's value at that time. Funding included.
- Stress: twice the slippage, entries and stops one hour later.
- A trade takes at most 10% of equity with both legs counted, or less if 1.5 times the most trades open at once in the year before would pass 1x. All trades together never pass 1x; trades above that are skipped. The costs fit an account of about $10,000. The compounded profit is shown beside the profit with a constant trade size (`net_same_size`), because larger trades would move these prices more.

## The funnel

Run 8 times, at the start of each half-year from January 2023, on results of the weeks before it.

1. **Edge before costs:** at least 40 trades; total before costs at least twice the cost; t-statistic of at least 3 by calendar week. The same trades hedged with the small-coin basket must also reach a t of 3, or the result may only be the fall or rise of all small coins.
2. **Breadth:** profit after costs in both halves of the trades, in both random halves of the coins, without the 5 best weeks and without the 5 best trades. It must also survive 5 more trades as bad as the worst one seen with the same shape in any listing. This is aimed at shorts, which win small and often and lose big and rarely.
3. **Neighbours:** two thirds of the next ages and holding times are profitable after costs.
4. **New data:** for up to 3 ages, the version that earned the most at equal trade size is traded in the next half-year in equal parts. If nothing survives, nothing is traded.

## Luck

The funnel is repeated 1,000 times with every calendar week's result before costs multiplied by a random +1 or -1, the same for all cells. Only the net profit on new half-years is compared, using the lower of the search's and the account's figure. The stage counts are not evidence: skewed returns fill the stages without any edge.

## Pass

January 2023 to November 2026, all of these: net profit in base and stress; more than Treasury bills on the money in use, in both; luck below 5%; weekly t of the net profit of at least 2 in base; the same t of at least 2 for the part above the small-coin basket; worst drop no deeper than -35% in base.

## Final test

Only if the search passes. The picks and trade sizes of every half-year are frozen, the closed listings are downloaded, and the picks are applied once. To pass: net profit above zero in base and stress, and a weekly t of at least 1.65 in base, both for the profit and for the part above the small-coin basket. It is one planned test, and there are fewer closed listings.

## Check on invented prices

No false pass in 17 sets without a listing edge: 7 plain, 6 where coins drift down and rarely jump 300% in an hour, and 4 where all small coins fall. A listing effect of -0.7% a day was found when the coins move about 6% a day. When they move 15% a day, which is closer to real new coins, it was found in 1 of 4 sets, or 2 of 4 without the limit on the worst drop. So the method can miss a real edge of that size.

## Review by the Fable model, before any real result

| Finding | Change |
|---|---|
| Skewed returns fool the early stages, mostly in favour of shorts | Five added worst trades in stage 2, a limit on the worst drop, and the stage counts are not used as evidence |
| A fall of all small coins would look like a listing effect, also on the closed listings | Small-coin basket as a hedge, a control in stage 1, the pass and the final test |
| Luck was measured on a book without the 1x limit | Smaller trades when listings crowd together, and the lower of the two figures is compared |
| The ranking favoured conditions only because fewer trades allow a larger size | Ranked at equal size |
| Stops were easy neighbours | Only ages and holding times vote |
| Costs too low for the first two days and for stops | Raised as above |
| The final test at t 2 was too strict for fewer listings | 1.65 |

It found no look-ahead. Before 2023 there are only 57 open listings, so in the first half-year mostly the versions without a condition can qualify.
