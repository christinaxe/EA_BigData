**What the tagger does.** Every review is tagged with up to two of the seven
moods the questionnaire maps to (romantic, quick bite, social brunch, cozy
comfort, adventurous, health-conscious, drinks & vibes). The recommender gives
restaurants whose reviews carry the user's mood a bonus and names it as a
reason ("Reviews read as romantic").

**How the model was chosen: measured, not guessed.** The original tagger
(`facebook/bart-large-mnli`, 1.6 GB) put "quick bite" on 79% of all reviews and
about three moods on each. To fix that, several models were compared:

1. **Evaluation set.** 200 reviews were labelled with the 0–2 moods they
   clearly express, by Gemini 3.5 Flash guided by a one-sentence description of
   each mood. That makes it a *silver standard*: 40 labels were checked by hand,
   none were clearly wrong, about five were debatable.
2. **Calibration.** For each model, a threshold per mood was chosen on one half
   of the set (dev) to maximise that mood's F1 score.
3. **Evaluation.** Precision, recall and F1 were measured on the other half
   (test), together with speed and model size.

**Result.** The original model stays, but used differently:
`bart-large-mnli` with the mood names as hypotheses, a calibrated threshold per
mood and at most two tags per review. Macro F1 rose from 0.51 to 0.67 and the
tags per review dropped from 2.6 to 0.7, so a tag now means something. The
smaller NLI models (150–380 MB) were less accurate and, on CPU, no faster per
review; the sentence embedding models, while 200–400 times faster, reached
only 0.38–0.39. For a
batch job over a few thousand reviews, accuracy matters more than speed; at
millions of reviews the trade-off would be worth revisiting (see *Scaling*).
The chosen model and thresholds live in `config/mood_rules.json`.
Re-tagging all 4,000 reviews with it: 2,107 (53%) carry a mood, 0.71 tags per
review, spread across all seven moods (cozy comfort 802, romantic 573,
adventurous 392, quick bite 326, drinks & vibes 280, social brunch 237,
health-conscious 213). The other reviews are too generic to read a mood from,
and they get no mood bonus rather than a wrong one.

The full comparison (`pipeline/evaluate_tagger.py`):
