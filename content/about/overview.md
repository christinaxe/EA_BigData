**The focus is the architecture.** FoodMood is a complete data platform, from
raw data to a user-facing application. Its layers have clear hand-offs,
everything is defined as code, and the whole system is reproducible with one
command. The restaurant recommender is the use case that makes this
architecture tangible: you answer six questions about your mood and get ranked
restaurants nearby, each with the reasons it fits.

#### Highlights

- **Layered architecture.** An immutable raw layer (S3-compatible object
  storage) feeds Spark batch processing, which feeds a PostgreSQL + PostGIS
  serving layer behind an API and this interface. Each layer has its own store
  and a defined hand-off.
- **Distributed storage and processing.** Apache Spark cleans 1,083,397 raw
  records into 1,067,607 restaurants. The same transformation also runs on
  Databricks as a bronze / silver / gold medallion job with data quality gates.
- **Swappable infrastructure.** The raw layer runs on SeaweedFS locally;
  Cloudflare R2, Backblaze B2 or AWS S3 work by configuration alone. One
  container image serves locally, in GitHub Codespaces and in this hosted demo.
- **An enrichment layer in the data flow.** Review text becomes NLP mood tags,
  which become a ranking signal. It's fed by deliberately synthetic reviews (see
  *Enrichment*).
- **Everything as code.** Docker Compose, a Databricks Asset Bundle, a Render
  blueprint, a SQL schema migration, and CI with an end-to-end job.
- **Reproducible without secrets.** `git clone && make quickstart` builds the
  whole system from committed data. It needs only Docker, git and make.

#### In numbers

| Measure | Value |
|---|--:|
| Raw records (TripAdvisor, 24 European countries) | 1,083,397 |
| Restaurants after cleaning | 1,067,607 |
| Full Spark run | ~2.5 min on 4 cores locally · ~2 min on Databricks |
| Berlin restaurants in this demo | 7,175 |
| Berlin restaurants in the local quickstart | 7,180 |
| Synthetic reviews / with a mood tag | 6,488 / 3,345 |

This demo serves the Databricks gold layer. It also drops 5 restaurants that are
tagged Berlin but geocoded elsewhere, so it has 5 fewer restaurants than the
local quickstart.

#### Course requirements

| Requirement | Met by |
|---|---|
| Distributed storage | S3-compatible object storage (SeaweedFS; R2, B2 or AWS S3 by configuration) |
| Distributed processing | Apache Spark, locally and on Databricks |
| Deep learning | Transformer-based zero-shot classification in the enrichment layer |

#### Project background and my role

FoodMood started as a university group project of three students in the course
*Enterprise Architecture for Big Data* at HWR Berlin (Berlin School of Economics
and Law), 2026. It's now maintained as a portfolio project.

In the team, I was responsible for the data search and dataset selection and
contributed to the overall concept and architecture. I also built the
recommendation logic (mood mapping and ranking), the synthetic review generator
and the NLP mood tagger.

After the course I took the project over and reworked it on my own:
- replaced the team-owned cloud setup with a self-contained, reproducible stack
- fixed pipeline and schema issues (Spark CSV parsing, a schema owned by a SQL
  migration, filtering in SQL, a Bayesian ranking)
- added the Databricks medallion path with quality gates and a dashboard
- deployed this hosted demo with a read-only database role
- added unit, integration and Spark tests, and CI with an end-to-end job
- reworked the application: explanations, address search, restaurant details
  and this page

Author: Christina Müller · [GitHub](https://github.com/christinaxe) · [LinkedIn](https://www.linkedin.com/in/christina-m%C3%BCller-9214a92aa/)
