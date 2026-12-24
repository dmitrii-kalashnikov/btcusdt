# The first 60 days after a listing

Every earlier search skipped a coin's first 60 days, so nothing here has been scored before. Listings are many separate events, which helps to tell an edge from luck. All thresholds are fixed before any real result is seen.

## Data

- **Listings:** every new USDT perpetual on Binance from January 2021 to September 2026, delisted ones included, in `listings.csv`. Contracts on shares, funds and metals are left out by their quiet weekends and by name.
- **Kept closed:** about 40% of the listings, picked by a hash of the coin's name. None of the 32 coins from the first tests is among them. Their hourly prices are not downloaded before the final test. December 2026 stays closed.
- **Prices:** hourly bars and the funding actually charged.

## The matrix (`listings.py`)

- **When:** 4 hours, 1, 3, 7, 14 or 30 days after the first bar. The order is filled one hour later.
- **Hold:** 1, 3, 7, 14 or 30 days.
- **Side:** buy or short. Alone, or hedged with the same dollar amount of bitcoin. A new coin has too little history for a beta.
- **Stop:** none, or when an hour closes 25% or 50% against the entry. It fills at the next hour's open.
- **Condition:** always; up or down since listing; up or down 30%; funding of the last 24 hours below zero or above 0.10%; takers bought or sold more in the last 24 hours; bitcoin above or below its 50-day average; the coin was on Binance spot for 7 days before, or was not.
- 360 shapes with 13 conditions make 4,680 versions.

## Costs

New coins are thin. In a sample of 45 listings since June 2023, the median amount resting within 0.2% of the price was $1,900 to $4,200 a side in the first month. The weakest tenth had about $1,000.

- Taker fee 0.055%. Slippage on the coin 0.30% a side in the first 24 hours and 0.20% later. Bitcoin 0.02%. Funding included.
- Stress: twice the slippage, entries and stops one hour later.
- A trade takes at most 10% of equity with both legs counted, or less if more than ten were open at once in the year before. All trades together never pass 1x. The figures are for an account of about $10,000: a larger one would move these prices more.

## The funnel

Run 8 times, at the start of each half-year from January 2023, on results of the weeks before it.

1. **Edge before costs:** at least 40 trades; total before costs at least twice the cost; t-statistic of at least 3 by calendar week. A trade that is not hedged also needs a t of at least 3 for its hedged twin, or it may only be following the market.
2. **Breadth:** profit after costs in both halves of the trades, in both random halves of the coins, without the 5 best weeks and without the 5 best trades.
3. **Neighbours:** two thirds of the next ages, holding times and stops, and the hedged or unhedged twin, are profitable after costs.
4. **New data:** for up to 3 ages, the version that earned the most is traded in the next half-year in equal parts. If nothing survives, nothing is traded.

## Luck

The funnel is repeated 1,000 times with every calendar week's result before costs multiplied by a random +1 or -1, the same for all cells.

## Pass

January 2023 to November 2026, all of these: net profit in base and stress; more than Treasury bills on the money in use, in both; luck below 5%; weekly t of the net profit of at least 2 in base.

## Final test

Only if the search passes. The picks and trade sizes of every half-year are frozen, the closed listings are downloaded, and the picks are applied once. To pass: net profit above zero in base and stress, and a weekly t of at least 2 in base.

## Check on invented prices

Ten sets of invented listings without an edge gave no pass. A drift of -0.7% a day against bitcoin was found in 2 of 2 sets and -0.4% a day passed in 1 of 2. When the drift was made to stop in June 2023, one of 2 sets still passed by chance. This is why the closed listings decide.
