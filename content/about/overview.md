FoodMood started as a university group project in the course *Enterprise
Architecture for Big Data* at HWR Berlin (Berlin School of Economics and Law),
and is now maintained as a portfolio project.

**The focus is the architecture.** The project designs and builds a complete
big-data pipeline: an immutable raw data layer, distributed batch processing
with Apache Spark, a geospatial serving database, an NLP enrichment step,
an API and a user interface, all reproducible from code. The restaurant
recommender is the use case that makes this architecture tangible: you answer
a few questions about your mood and get ranked restaurants nearby, with the
reasons for each recommendation.

| Stage | Rows |
|---|--:|
| Raw records (TripAdvisor, 24 European countries) | 1,083,397 |
| Restaurants after cleaning (full pipeline run) | 1,067,607 |
| Restaurants served by this demo (Berlin extract) | 7,175 |
| Synthetic reviews (Berlin) | 4,000 |
| … of which carry a mood tag | 2,107 |

The demo runs on free infrastructure: PostgreSQL with PostGIS on Neon, the
API and this interface on Render. The data pipeline runs locally in Docker or
on Databricks. See the other tabs for the data, the scope of the demo, how the
reviews were generated, the architecture and how it would scale.
