**Why synthetic reviews.** The NLP part of the architecture (mood tagging
with a transformer model) needs review text, but access to real review texts
was limited, and the TripAdvisor dataset contains only ratings and counts, no
text. Since the project's focus is the big-data architecture, not the review
corpus itself, we built a **reproducible process that generates realistic
reviews from a fixed rule set**, using only facts from the dataset. The
generation step is a regular, re-runnable stage of the pipeline
(`pipeline/review_generator.py`, `pipeline/prompt_builder.py`).

This is a deliberate design choice. The synthetic reviews give the
architecture a second data source and a complete enrichment flow (review text
→ mood tags → ranking signal), which proves the data flow works in practice. In
a production system, real reviews would replace **only this generation step**;
tagging, storage and ranking would stay the same.

**The rule set**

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

**Limitations, stated openly.**

- The tone mirrors the ratings, and TripAdvisor ratings are mostly positive, so
  the reviews are too.
- The reviews, and therefore the mood tags derived from them, reflect what the
  language model associates with a restaurant's attributes, not what real
  guests wrote. They demonstrate the architecture of an NLP enrichment step,
  not real customer sentiment.
- Restaurants without a generated review get no NLP bonus in the ranking.

The app labels every review as synthetic.
