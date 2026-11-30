The enrichment layer adds a signal the raw data doesn't have: the mood a
restaurant's reviews express. It runs as part of the data flow: review text →
NLP mood tags → ranking signal.

#### Why the reviews are synthetic

**The synthetic reviews are intentional.** The enrichment layer needs review
text. The TripAdvisor dataset contains only ratings and counts, no text, and
real review data wasn't available. Since the project's focus is the big-data
architecture, not the review corpus, we built a **reproducible process that
generates realistic reviews from a fixed rule set**, using only facts from the
dataset. It's a regular, re-runnable stage of the pipeline
(`pipeline/review_generator.py`, `pipeline/prompt_builder.py`).

This gives the architecture a second data source and a complete enrichment flow,
which proves the data flow works in practice. In a production system, real
reviews would replace **only this generation step**; tagging, storage and
ranking would stay the same.

#### The rule set

| Step | Rule |
|---|---|
| Selection | Only restaurants with a rating; the most-reviewed first, so a partial run covers the most relevant places |
| Tone | From the average rating: below 2.5 **negative**, below 3.5 **neutral**, below 4.5 **positive**, from 4.5 **very positive** |
| Facts in the prompt | Name, main cuisine, price level as words (€ budget-friendly, €€-€€€ mid-range, €€€€ upscale), meals served, overall rating with its tone, food / service / value ratings, dietary options. Missing values are left out; a missing cuisine becomes "International" and a missing price level "mid-range" |
| Writing rules | 10–40 words, first person, past tense, mention the cuisine naturally, match the tone to the rating, no clichés ("hidden gem", "must-visit", "best in Berlin"), no staff names |
| Model and batching | Gemini 3.5 Flash-Lite (free tier). 100 restaurants per request, answered as one JSON array that is validated per restaurant; requests are throttled to the free tier's 10 per minute |
| Operation | Resumable: restaurants that already have a review are skipped, and a run stops cleanly when the daily quota (20 requests) is used up |

**Result.** 4,000 reviews for the 4,000 most-reviewed of the 6,488 rated
restaurants in Berlin, 14 to 31 words long (median 22). Tones: 2,103 positive,
1,713 very positive, 181 neutral, 3 negative.

#### Mood tagging

Every review is tagged with up to two of the seven moods the questionnaire maps
to. The recommender gives restaurants whose reviews carry your mood a bonus and
names it as a reason ("Reviews read as romantic").

The tagger is a zero-shot transformer (`bart-large-mnli`) with the mood names as
hypotheses and a calibrated threshold per mood. **It was chosen by measurement,
not guesswork.** Several models were compared on a labelled evaluation set
(see *Model comparison* below). Of the 4,000 reviews, **2,107 carry a mood**.
The rest are too generic to read a mood from, so they get no mood bonus rather
than a wrong one.

#### Limitations, stated openly

- The tone mirrors the ratings, and TripAdvisor ratings are mostly positive, so
  the reviews are too.
- The reviews, and therefore the mood tags derived from them, reflect what the
  language model associates with a restaurant's attributes, not what real
  guests wrote. They demonstrate the architecture of an enrichment step, not
  real customer sentiment.
- Restaurants without a generated review or mood tag get no mood bonus in the
  ranking.

The app labels every review as synthetic.
