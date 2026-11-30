# Hosted demo

**Live: https://foodmood-app.onrender.com**

![Deployment diagram of the hosted demo: Streamlit and FastAPI as Render web services, Neon PostgreSQL with a read-only role, Databricks as the data source and a maintainer workstation](../assets/architecture/deployment-hosted-demo.svg)

The hosted demo runs the same application image as the local stack, but on
managed free-tier services:

| Part | Service | Notes |
|---|---|---|
| UI | Render web service `foodmood-app` (Streamlit) | free plan, Frankfurt |
| API | Render web service `foodmood-api` (FastAPI) | free plan, Frankfurt |
| Database | Neon (PostgreSQL + PostGIS) | free plan, read-only role for the API |
| Data | Databricks job (`publish` task) or `make demo-db` | gold table + review seed |

- **Infrastructure as code.** Both services are defined in
  [`render.yaml`](../render.yaml) (a Render blueprint) and built from the same
  image as the local stack ([`infra/app.Dockerfile`](../infra/app.Dockerfile)).
  They redeploy on every push.
- **Least privilege.** The public API connects with a role that can only
  `SELECT`. The owner credentials stay in the local `.env` and a Databricks
  secret, and nothing is stored in the repo.
- **Cold starts.** Free Render services sleep after 15 minutes without
  traffic. The frontend waits up to 90 s, retries once, and tells the user
  the backend may be waking up. Neon also scales to zero, but wakes in about
  a second.
- **Data.** The demo serves the Databricks gold layer, 7,175 Berlin restaurants.
  The local quickstart has 7,180, because the gold layer also drops 5
  restaurants tagged Berlin but geocoded elsewhere.

## Setting it up from scratch

All services are free, no credit card needed.

1. **Database.** Create a [Neon](https://neon.com) project and put its owner
   connection string (direct, not pooled) into `.env` as `DEMO_DATABASE_URL`.
   Then run `make databricks-pull demo-db`
   (see [Databricks](databricks.md) for the gold export). This loads the gold
   export and the review seed and creates the read-only role. Its connection
   string ends up in `.env` as `DEMO_API_DATABASE_URL`.
2. **Services.** On [Render](https://render.com), choose New → Blueprint →
   this repository. Set `DATABASE_URL` (foodmood-api) to the read-only URL and
   `API_URL` (foodmood-app) to the API's public URL.
3. **Refreshing the data from Databricks.**
   Run `databricks secrets put-secret foodmood demo_database_url` (the owner URL),
   then `make databricks-run`. The `publish` task reloads the restaurants;
   reviews and mood tags are kept.
4. **Check.** `make demo-check DEMO_API=https://… DEMO_UI=https://…`
