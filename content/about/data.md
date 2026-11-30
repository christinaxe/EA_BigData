**Source.** [TripAdvisor European restaurants](https://www.kaggle.com/datasets/stefanoleone992/tripadvisor-european-restaurants)
on Kaggle, scraped from TripAdvisor in May 2021 and published under **CC0
(public domain)**: 1,083,397 restaurants from 24 countries, 42 attributes per
restaurant, 680 MB as a single CSV file.

**Why this dataset**

- **Large enough to justify distributed processing.** A million rows and 680 MB
  of semi-structured CSV is realistic big-data input for a course on big-data
  architecture, without needing a paid cluster.
- **Rich, structured attributes** that a mood-based recommender can work with:
  cuisines, meals served, features (e.g. reservations, outdoor seating), dietary
  flags, price level, an overall rating with four sub-ratings (food, service,
  value, atmosphere), review counts, a rating distribution, opening hours,
  awards and exact coordinates.
- **Openly licensed**, so a cleaned sample can be published with the code.
- **Real data-quality problems** that the pipeline has to handle visibly:
  - 335,442 coordinates (31%) are negative (everything west of Greenwich) and
    were initially lost by a naive numeric cast
  - six records contain line breaks inside quoted fields
  - sub-ratings are sparse: in Berlin, food exists for 54% of restaurants and
    atmosphere for only 23%
  - five restaurants with a Berlin address are geocoded elsewhere in Germany
  - counts are stored as decimals ("12.0")

**Limitations.** The data is a snapshot from 2021; restaurants may have closed
or changed since. It contains no review texts, only counts and ratings (see
*Enrichment*).

#### Scope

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
