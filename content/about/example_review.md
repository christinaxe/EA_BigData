**Monsieur Vuong**: Asian, Vietnamese, Healthy, Soups, 4.5 ★ from 3,536 TripAdvisor reviews.

The prompt, built from the restaurant's data. Real requests listed 100 restaurants (#1 … #100) and the model answered with one JSON array:

```text
You are writing realistic, specific Tripadvisor reviews for restaurants in Berlin.
Write exactly one review for each of the 1 restaurants below.
Each review is independent: never compare restaurants or refer to the others.

Rules for every review:
Write one authentic review of 10–40 words.
Match the tone precisely to the rating.
Mention the cuisine type naturally within the review.
Do not use clichéd phrases like "hidden gem", "must-visit", or "best in Berlin".
Do not mention staff names.
Write in the first person, past tense, as if recounting a real visit.

Answer with only a JSON array of objects {"id": <number>, "review": "<text>"},
one object per restaurant, using the restaurant's number as id.

#1
Restaurant: Monsieur Vuong
Cuisine: Asian
Price level: mid-range
Meals served: Lunch, Dinner, Drinks
Overall rating: 4.5/5 — very positive
Food: 4.5/5 | Service: 4.0/5 | Value: 4.5/5
Dietary options: Vegetarian Friendly, Vegan Options, Gluten Free Options
```

Generated review (tone: very positive):

> I ordered a fragrant bowl of Asian noodles for lunch. The broth was rich, aromatic, and deeply comforting.

Mood tags assigned by the NLP tagger: cozy_comfort
