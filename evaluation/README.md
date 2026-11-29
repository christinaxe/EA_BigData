# Mood tagger evaluation

| File | What |
|---|---|
| `mood_eval_set.csv` | 200 synthetic reviews sampled from `sample_data/berlin_reviews.csv` (fixed seed) and labelled with the 0–2 moods they clearly express, split into `dev` (threshold calibration) and `test` (reported results) |
| `tagger_results.md` | Comparison of tagging models on the test half |
| `tagger_thresholds.json` | Per-mood thresholds each model was calibrated to on the dev half |

**How the labels were made.** `pipeline/label_eval_set.py` asked Gemini 3.5 Flash to
label all 200 reviews in one request, given each mood's one-sentence description
from `config/mood_rules.json`. That makes this a *silver standard*: machine-made
labels, not human annotation. The first 40 reviews were spot-checked by hand
(`checked = true`). None were clearly wrong; about five were debatable, mostly
café visits labelled only `brunch_social`, and lunches where "quick bite" is a
judgement call. The labels are conservative: 80 of the 200 reviews express no
clear mood and are labelled with none.

Regenerate with `python pipeline/label_eval_set.py` (needs `GOOGLE_API_KEY`) and
`python pipeline/evaluate_tagger.py` (needs the pipeline dependencies).
