#### Scaling

The current setup is deliberately small: single-node or serverless processing
and free hosting. The architecture is built so that each part can grow
independently.

| Area | Today | At scale |
|---|---|---|
| Storage format | One CSV file; with line breaks in fields it has to be read as one stream | Parquet or Delta, **partitioned by country**, so many workers read in parallel |
| Processing | Spark on one machine, or Databricks serverless | A multi-node Spark cluster with **autoscaling**, work partitioned by region |
| Loading | Full reload of the restaurants table | **Incremental loads** (Delta `MERGE`, change data feed): only new or changed restaurants |
| Orchestration | `make` targets and manual job runs | Scheduled workflows (Databricks Workflows or Airflow) with alerting |
| Serving queries | Candidates scored in Python: 1.7–3.2 s for a 20 km search on all of Europe | Scoring inside the database, or **precomputed mood scores** per restaurant; spatial partitioning and read replicas |
| API | One container | **Stateless containers behind a load balancer**, scaled horizontally, with a cache for frequent queries and address lookups |
| Enrichment | Sequential batches within a free API quota | **Distributed inference** on GPUs (e.g. Spark UDFs), triggered by new restaurants through a queue; real reviews where licensing allows |
| Coverage | Berlin (7,175 restaurants) | All 24 countries (1.07M restaurants) |

#### Limitations

- **Synthetic reviews.** The reviews and the mood tags derived from them are
  generated, not written by guests (see *Enrichment*).
- **Data from 2021.** Restaurants, prices and opening hours may have changed.
- **Review coverage.** Every rated restaurant in Berlin (6,488) has a review;
  the 692 without a rating have none and get no NLP bonus.
- **Silver-standard evaluation.** The tagger was evaluated against
  machine-made labels, spot-checked by hand, not against human annotation.
- **Small infrastructure.** Spark runs on a single node locally; the hosted
  demo runs on free tiers, so the first request after a quiet period can take
  up to a minute while the services wake up.
- **One city.** The demo serves Berlin only (see *Data*).
