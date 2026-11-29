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
*Synthetic reviews*).
