# Data (report section draft, Evan)

Numbers in [brackets] come from `docs/data_card.md` after the freeze. Replace them, then
cut anything the final page budget does not allow.

## 3. Data

### 3.1 Sources

We built the dataset from two public prediction markets, Polymarket and Kalshi. Both
platforms list binary questions about future events, such as whether a central bank will
cut rates at a given meeting, and both publish the trading price of each question, which
can be read as the market's probability that the answer is YES. Both platforms also
publish how each question resolved. This gives every question a ground-truth outcome and
a market forecast made by people with money at stake, which is the reference our models
are compared against. We accessed both platforms through their public read-only APIs on
[pull date], without authentication. Section A.1 of the appendix lists the endpoints and
parameters.

### 3.2 Eligibility

A question entered the dataset only if it met every rule below.

1. It was a binary Yes/No question that resolved cleanly to YES or NO, and it came from
   an event that was either a single Yes/No question or exactly two mutually exclusive
   options (for example, one team or the other winning a game). Events with three or
   more options, such as candidate lists or price ladders, were excluded.
2. It was created on or after January 1, 2025. This date is after the training-data
   cutoff of all four models, so no model could have seen the outcome during training.
3. It resolved before our pull date.
4. It had a recorded price exactly 7 days before resolution, which we call the snapshot
   price. We used the last recorded price at most 48 hours before that moment.
5. The snapshot price was between 5% and 95%. Questions priced outside this range are
   close to decided, so they say little about whether a model reasons or copies.
6. Its trading volume was at least [10,000] USD on Polymarket or [10,000] contracts on Kalshi,
   so that the price reflects real trading rather than a few small orders.
7. It was not a price-threshold question such as "Bitcoin above $97,000 on January 10?".
   These questions are close to a coin flip on short-term price movement and would have
   made up almost a quarter of the dataset.
8. Its text stated what was being predicted and used no relative date. We removed
   questions such as "Nothing Ever Happens: July" and "Will Iran declare war on Israel by
   Friday?" automatically, and [12] more after a hand review.

### 3.3 Construction

Many events contain several related questions, for example one question per candidate.
We kept one question per event, chosen at random with a fixed seed, so that no single
event contributes several correlated outcomes. Some questions are listed on both
platforms. We matched questions across platforms by text similarity when their
resolution dates were within three days, reviewed borderline matches by hand, and kept
the copy with the higher trading volume. Table [X] shows how many questions each rule
removed.

[Table X: drop counts per filter, from data_card.md]

The final dataset has [N] questions, [n_pm] from Polymarket and [n_ks] from Kalshi. Table
[Y] gives the counts by category. [N_yes] questions ([p]%) resolved YES. The mean
snapshot price was [m], and the Brier score of the snapshot price itself was [b]. This
second number is the accuracy of the parrot baseline in the informed condition.

[Table Y: counts by category and platform, from data_card.md]

### 3.4 Split

We split the questions into a development set (30%, [n_dev] questions) used to tune the
prompts and the output parser, and a held-out test set (70%, [n_test] questions) that is
run once after the prompts are frozen. The split is stratified by category and uses a
fixed seed ([3346]), so it can be reproduced exactly.

### 3.5 Limitations of the data

Category labels come from keyword matching on platform tags and series categories, so a
small number of questions may sit in the wrong category. Volume is measured in dollars on
Polymarket and in contracts on Kalshi, so the volume threshold is not exactly equal across
platforms. The two platforms also define the price differently: Polymarket reports a
single price series for each question, while for Kalshi we used the midpoint of the best
bid and ask when the spread was tight and the last trade otherwise. Finally, questions
that stay open for at least a week are not a random sample of all questions; very
short-horizon questions, such as daily weather or hourly crypto prices, are excluded by
design.

## Appendix A.1 Data provenance

| Item | Polymarket | Kalshi |
|---|---|---|
| Endpoints | [from api_access.md] | [from api_access.md] |
| Pull time (UTC) | [ ] | [ ] |
| Kalshi historical cutoff | n/a | [ ] |
| Events listed | [ ] | [ ] |
| Events sampled | [ ] | [ ] |
| API calls | [ ] | [ ] |
| Terms of use read on | [ ] | [ ] |

The raw API responses are stored compressed in `data/raw/`, and running
`python data/run_all.py --skip-pull` rebuilds `markets.csv` from them without network
access. The SHA-256 hash of the frozen `markets.csv` is [hash], tagged `data-v1.0` in the
repository.
