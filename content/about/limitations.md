- **Synthetic reviews.** The reviews and the mood tags derived from them are
  generated, not written by guests (see *Synthetic reviews*).
- **Data from 2021.** Restaurants, prices and opening hours may have changed.
- **Partial review coverage.** 4,000 of the 6,488 rated restaurants in Berlin
  have a review so far; the rest get no NLP bonus.
- **Silver-standard evaluation.** The tagger was evaluated against
  machine-made labels, spot-checked by hand, not against human annotation.
- **Small infrastructure.** Spark runs on a single node locally; the hosted
  demo runs on free tiers, so the first request after a quiet period can take
  up to a minute while the services wake up.
- **One city.** The demo serves Berlin only (see *Scope*).
