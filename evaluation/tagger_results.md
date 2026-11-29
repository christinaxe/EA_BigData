# Mood tagger comparison

Evaluation set: 200 synthetic reviews labelled with 0–2 moods (`evaluation/mood_eval_set.csv`, silver standard). Thresholds calibrated per mood on the dev half; metrics on the 100 held-out test reviews. Speed on 4 CPU cores (GitHub Codespace). At most 2 tags per review.

| Model | Strategy | Macro F1 | Micro F1 | Precision | Recall | Tags/review | ms/review | Size (MB) |
|---|---|---|---|---|---|---|---|---|
| bart-large-mnli, original setup (fixed thresholds, no limit) | zero-shot | 0.51 | 0.43 | 0.28 | 0.92 | 2.6 | 2,406 | 1,632 |
| bart-large-mnli (mood names) | zero-shot | 0.67 | 0.64 | 0.71 | 0.58 | 0.7 | 2,406 | 1,632 |
| bart-large-mnli | zero-shot | 0.61 | 0.66 | 0.71 | 0.62 | 0.7 | 2,514 | 1,632 |
| deberta-v3-xsmall-zeroshot-v1.1 | zero-shot | 0.58 | 0.61 | 0.59 | 0.65 | 0.9 | 2,363 | 153 |
| deberta-v3-base-zeroshot-v2.0 | zero-shot | 0.49 | 0.57 | 0.50 | 0.65 | 1.0 | 7,354 | 380 |
| roberta-base-zeroshot-v2.0-c | zero-shot | 0.46 | 0.51 | 0.43 | 0.62 | 1.1 | 2,211 | 253 |
| all-MiniLM-L6-v2 | embedding | 0.39 | 0.46 | 0.46 | 0.46 | 0.8 | 6 | 92 |
| bge-small-en-v1.5 | embedding | 0.38 | 0.44 | 0.46 | 0.42 | 0.7 | 10 | 135 |
| ModernBERT-base-zeroshot-v2.0 | zero-shot | 0.31 | 0.33 | 0.26 | 0.44 | 1.4 | 3,614 | 303 |

Per-mood F1 of the best model (bart-large-mnli (mood names)), test half:

| Mood | F1 | Test examples |
|---|---|---|
| romantic | 0.57 | 4 |
| quick_bite | 0.60 | 13 |
| brunch_social | 0.75 | 10 |
| cozy_comfort | 0.53 | 24 |
| adventurous | 0.64 | 7 |
| health_conscious | 0.89 | 5 |
| drinks_and_vibes | 0.72 | 16 |
