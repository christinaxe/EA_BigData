# Local Development Setup

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- Git

---

## First-time setup

### 1. Clone the repo
```bash
git clone <repo-url>
cd EA_HWR
```

### 2. Add credentials to `.env`
Create a `.env` file in the project root (never commit this file):
```
# Cloudflare R2
R2_ACCOUNT_ID=...
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
R2_BUCKET_NAME=tripadvisor-raw
R2_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com

# PostgreSQL (Docker)
POSTGRES_USER=ea_user
POSTGRES_PASSWORD=<choose a password>
POSTGRES_DB=ea_db

# External DB connection (Oracle VM, for non-Docker use)
DATABASE_URL=postgresql://ea_user:<password>@<oracle-vm-ip>:5432/ea_db
```

See `infra/.env.example` for reference.

### 3. Download the JDBC driver
```bash
make download-jdbc
```
This saves `postgresql-42.7.3.jar` into `infra/jars/`. Only needed once.

### 4. Start the containers
```bash
make docker-up
```
First run pulls the images (~1-2 min). Subsequent starts take ~10s.

### 5. Verify everything works
```bash
make smoke-test
```
Should print: `PASS — Spark -> PostgreSQL JDBC round-trip verified (2 rows)`

---

## Daily workflow

### Start
```bash
make docker-up
```

### Stop
```bash
make docker-down
```

### Spark UI
Open http://localhost:8080 in your browser.

### Connect to PostgreSQL
```bash
docker exec -it postgres psql -U ea_user -d ea_db
```
Or use DBeaver / TablePlus: host `localhost`, port `5432`, user `ea_user`, database `ea_db`.

---

## Running the Spark pipeline

Always use the Berlin sample locally — never the full dataset.

```bash
docker exec spark-master \
  /opt/spark/bin/spark-submit \
  --packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
  --jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
  /pipeline/spark_pipeline.py
```

First run downloads ~300MB of jars from Maven (~30s). Subsequent runs use the cache.

---

## After a reboot

1. Start Docker Desktop
2. `cd ~/Documents/GitHub/EA_HWR`
3. `make docker-up`
4. Wait ~10s for Postgres healthcheck, then Spark starts

Database data is preserved across reboots in the `pgdata` Docker volume.

---

## Wipe and reset

```bash
make docker-down
docker volume rm pgdata
make docker-up
```

---

## Deploying to the Oracle Cloud VM

```bash
git pull
# set up .env with production credentials
make download-jdbc
make docker-up
```

Teammates set `DATABASE_URL=postgresql://ea_user:<password>@<oracle-vm-ip>:5432/ea_db` in their local `.env`.
The VM firewall must allow port 5432 inbound.
