# Meter-Data Service: starter repo

This repo does the setup for you, so you can spend your time on the interesting parts. Read the assignment brief (`EcoMetricx-take-home-brief.pdf`, in the zip you received) first. This README only covers what's already here and how to run it.

## What's already here

| Piece | Where |
| --- | --- |
| Postgres 16, the mock utility API and an empty app, wired together | `docker-compose.yml` |
| The mock utility API (source included; please don't change it) | `mock-utility-api/` |
| A FastAPI app with `GET /health` (it also checks the database) | `app/main.py` |
| A database connection helper | `app/db.py` |
| An `ingest` command that reads `--date` and does nothing else yet | `ingest/__main__.py` |
| pytest, with two smoke tests | `tests/` |

Everything else is yours: the schema, the API client, storage, both endpoints, the dashboard, your tests and your docs. Change or replace anything outside `mock-utility-api/`, including the dependencies and the folder structure.

## What you need

- Docker Desktop (Windows or Mac) or Docker Engine (Linux), with Docker Compose. Check with `docker compose version`.
- About 2 GB of free disk space.
- Git.

## Getting started

```bash
git init
git add .
git commit -m "Starter repo"
cp .env.example .env
docker compose up --build
```

If git asks who you are, run `git config --global user.name "Your Name"` and `git config --global user.email you@example.com`, then commit again.

On Windows Command Prompt, use `copy .env.example .env`. The `.env` file is optional: the defaults work without it.

Then:

- App: http://localhost:8000/health
- Mock utility API docs: http://localhost:8080/docs
- Postgres: `localhost:5432`, user, password and database all `meter`

### Connect with DBeaver

Create a PostgreSQL connection with host `localhost`, database `meter`, username `meter`, and password `meter`.
Use port `5432`, or the value of `DB_PORT` in `.env` if you changed the published database port.

In a second terminal, while `docker compose up` is running:

```bash
docker compose run --rm app python -m ingest --date 2026-11-01
docker compose run --rm app pytest
```

The app reloads by itself when you change its code. The tests run against the same Postgres. The `meter` user can create databases (for example `CREATE DATABASE meter_test`), so your tests can use their own.

## Changing the mock's settings

The mock's settings live in `.env` (see `.env.example` and `mock-utility-api/README.md`). After a change, run:

```bash
docker compose up -d mock-utility-api
```

- **To see failures**, set `FAIL_503_RATE=0.6`. With good retries almost nothing fails at the default 0.10.
- **To build without 503s**, set `FAIL_503_RATE=0`. To turn off the other faults too, also set `DUPLICATE_RATE=0` and `CORRECTIONS_ENABLED=false`.
- Before you finish, delete these settings from `.env` (or set them back to the defaults), run the command again, and check your service still copes.

Any new mock container starts with an empty memory of earlier fetches, so corrections start again from the second fetch. The same happens after `docker compose restart mock-utility-api`.

## Starting fresh

`docker compose down -v` stops everything and deletes the database.

## If something doesn't work

| Problem | Fix |
| --- | --- |
| `port is already allocated` or `address already in use` | Something on your computer already uses that port (often a local Postgres on 5432). Set `DB_PORT`, `APP_PORT` or `MOCK_PORT` in `.env`, for example `DB_PORT=5433`. |
| Code changes don't apply, or are slow, on Windows | Keep the repo inside WSL (for example `~/ecmx-takehome`), not under `C:\` or `/mnt/c`. It is also much faster. |
| The build can't download packages | Check your internet connection and try `docker compose build --no-cache`. |

## Questions

Email catalin@ecometricx.com.

## Current implementation

The starter-repo description above records what was provided initially. The completed service also includes:

- A daily ingestion command that fetches meter readings from the utility API, records customer fetch status, and stores readings in PostgreSQL.
- A `--all` option for `python -m ingest --date YYYY-MM-DD` to fetch every customer, including customers already successfully fetched for that date. Without `--all`, previously successful customers are skipped.
- `GET /runs/{date}` for per-customer fetch status and the missing-reading total.
- `GET /customers/{customer_id}/usage?date={date}` for hourly usage and missing-reading counts.
- A dashboard at <http://localhost:8000/> and interactive API documentation at <http://localhost:8000/docs>.

The tests use the configured PostgreSQL database with temporary, isolated schemas that are removed after each test. Ingestion tests use a controlled HTTP transport rather than requiring the live mock utility API.


this is my current workflow to test everything using docker commands 

docker commands so i dont forget haha

run and build
docker compose up --build -d


run test and service test
docker compose run --rm app pytest -q 

ingest a date
docker compose run --rm app python -m ingest --date 2026-11-01


check db using docker commands 
docker compose exec db psql -U meter -d meter -c "SELECT status, count(*) FROM fetch_status WHERE local_date = '2026-11-01' GROUP BY status;"
docker compose exec db psql -U meter -d meter -c "SELECT COALESCE(SUM(missing_readings), 0) AS missing_total FROM fetch_status WHERE local_date = '2026-11-01' AND missing_readings IS NOT NULL;"


now simulations for fail rate and duplication rate (always change it back to the default rates in between failure and duplications)

-> change .env to
 (fail rate)
0.6 fail rate
0.01 duplicate rate
corrections enabled : true

then run this commands

docker compose up -d --force-recreate mock-utility-api
docker compose run --rm app python -m ingest --date 2026-11-01 --all
docker compose exec db psql -U meter -d meter -c "SELECT customer_id, status, attempts, last_error FROM fetch_status WHERE local_date = '2026-11-01' AND status = 'failed' ORDER BY customer_id;"

(duplication)

0 fail rate
1.0 duplicate rate
corrections enabled : false

then run this commands

docker compose up -d --force-recreate mock-utility-api
docker compose run --rm app python -m ingest --date 2026-11-01 --all
docker compose exec db psql -U meter -d meter -c "SELECT COUNT(*) AS stored_rows FROM readings WHERE meter_id = 'MTR-100037' AND interval_start >= '2026-11-01 07:00:00+00' AND interval_start < '2026-11-02 08:00:00+00';"

command to check duplication

docker compose exec mock-utility-api python -c "import urllib.request,json,collections; d=json.load(urllib.request.urlopen('http://localhost:8080/customers/1/reads?date=2026-11-01')); c=collections.Counter(x['interval_start'] for x in d['reads']); print('returned:',len(d['reads']),'unique:',len(c),'duplicate copies:',sum(n-1 for n in c.values()))"


to check if there is no duplcation in ingestion

docker compose exec db psql -U meter -d meter -c "SELECT COUNT(*) AS stored_rows, COUNT(DISTINCT interval_start) AS unique_intervals FROM readings WHERE meter_id = 'MTR-100037' AND interval_start >= '2026-11-01 07:00:00+00' AND interval_start < '2026-11-02 08:00:00+00';"

to reset everything to default

fail rate 0.10
duplicate rate 0.01
true

docker compose up -d --force-recreate mock-utility-api

to check if the values is back to default 

docker compose exec mock-utility-api python -c "import os; print(os.getenv('FAIL_503_RATE'), os.getenv('DUPLICATE_RATE'), os.getenv('CORRECTIONS_ENABLED'))"


then to close -> docker compose down

