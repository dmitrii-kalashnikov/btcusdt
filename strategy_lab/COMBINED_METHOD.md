# One score from three weak signals, trades of 3 to 14 days

Order flow, funding and the order book each showed little on their own. This search adds them up in equal parts and holds longer, so that costs weigh less. All rules below are written before any result of the combined score is seen.

## What the data can and cannot prove

**There is no clean past data for this idea, except December 2026.** Prices, order flow and funding of all these coins and months were used in earlier searches. The three signals and their direction were picked on that data:

| Part | Direction | Where it comes from |
|---|---|---|
| Order flow | buy coins where takers bought most | picked by the coin-against-coin search; made money on four sets of data, never clearly enough |
| Funding | buy coins with the lowest funding | picked by the same search; lost 1.3% on its open coins and 54.4% on its closed coins |
| Order book | trade against a one-sided book | seen in the order book search, too small to pay the costs |

Only the books of the 125 coins kept closed are new. So a pass of the final test makes this **a candidate, not a proven strategy**. The proof would need data after 1 December 2026.

The smallest edge that can be told apart from luck, measured with chance picks through the same program (80% power):

| Limit | Search, 2.4 years, t of 3 | One new year, t of 1.65 | December 2026 alone, t of 1.65 |
|---|---|---|---|
| 72 candles | 0.4% a trade after costs | 0.4% | 1.5% |
| 168 candles | 0.75% | 0.8% | 2.9% |
| 336 candles | 1.3% | 1.3% | 4.8% |

December 2026 is too short to prove anything and stays closed. The search itself will miss a modest edge: it needs a yearly return near 2.5 times its yearly swings to be found in 4 of 5 cases.

## The score

Every day at 00:00 UTC each part ranks the coins from -1 to 1:

- **Order flow:** share of taker buying minus selling in the volume of the last 14 days, high is good.
- **Funding:** funding paid over the last 14 days, low is good.
- **Order book:** imbalance of bids and asks within 2% over the last day, compared with the 14 days before, low is good.

The score is the sum of the three ranks. The weights are equal, the look back is 14 days, and neither is tried in other versions. Only coins among the 60 most traded of the month before with all three parts known take part, and at least 10 of them. Coins with the highest scores are bought, the lowest are shorted.

## The matrix: 144 versions

| Part | Choices |
|---|---|
| Coins | outer fifths or outer tenths |
| Trend | any; only with the coin's own trend; only with bitcoin's trend (price against its 20-day mean) |
| Candle limit | 72, 168 or 336 hourly candles, then the trade closes at the market price |
| Stop | 0.5 or 1 times the usual move over the limit |
| Risk to reward | 1:1, 1:1.5, 1:2, 1:3 |

The order goes in at the open of the next hourly candle. Exits, costs, stress, sizes and the 1x cap are those of `DEPTH_METHOD.md`: about 0.25% a round trip, real funding, 1% of equity at risk at most, 10% in one coin at most.

## Search

204 coins, January 2023 to May 2026. At the start of each half-year from January 2024 the stages of `DEPTH_METHOD.md` pick at most one version from earlier data: at least 100 trades, weekly t after costs of at least 2 to 3 depending on the length of the history, both halves, without the 5 best weeks, stress, 60% of the coins, neighbours.

Go on only if all of these hold:

- the half-year choices made money in base and stress, with **a weekly t of at least 3**. The usual mark here was 2. It is higher because the parts were chosen on data already seen;
- worst drop no deeper than -35%, and a version passes at the end;
- more profit than all 20 searches in which the scores are moved by 9 to 123 weeks against the prices.

The report also shows each part alone, the coin's past 14-day return instead of the score, and all 144 versions in equal parts without any choice. These do not decide anything.

## Final test, once

The version and its size are frozen and pushed first, then the closed books are downloaded. To pass:

- 125 closed coins, January 2023 to November 2026: profit in base and stress, weekly t of at least 2, also for the part above the mean of 20 moved scores;
- all coins, June to November 2026: profit in base and stress, also above the moved scores;
- no worst drop deeper than -35%.
