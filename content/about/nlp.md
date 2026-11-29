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

The comparison (`pipeline/evaluate_tagger.py`):
