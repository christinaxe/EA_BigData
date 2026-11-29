**The pipeline processes the full dataset.** The Spark job cleans all
1,083,397 raw records into 1,067,607 restaurants with a location, both locally
(about 2.5 minutes on 4 CPU cores) and on Databricks (about 2 minutes,
serverless), with data quality checks on every run.

**The demo serves an extract: Berlin (7,175 restaurants).** For a university
project, a single city is a manageable and testable scope for the user-facing
part: the questionnaire, the ranking and the explanations can be checked
against places one knows, and the synthetic reviews and mood tags only need to
be generated for one city. Berlin is where the project was built. The extract
also keeps the hosted demo within free-tier limits (a 1 GB database and a
daily quota for the language model).

**The design is region-agnostic.** The Berlin extract is a filter in the gold
layer of the pipeline (`region = 'Berlin'` plus the city's bounding box).
Serving another city, or all of Europe, means changing that filter and
generating reviews for the new restaurants, not changing the architecture.
