# DriveWatch

DriveWatch scores every hard drive in a fleet each day for its chance of failing within 30 days, using Backblaze's public Drive Stats data. It is built end to end: scrape and download, process with Spark, store in a DuckDB warehouse, train and select a model, serve it with FastAPI, and explore it in a React web app. A daily pipeline to run it all is planned.

**Status:** Phases 1 to 5 are done on a development sample of three drive models. Phase 6 is in progress: the fleet board, drive inspector, "Why this score" panel, what-if panel, alert triage, pipeline status and time machine work; daily pipeline and drift monitoring are not built yet. The final test-month evaluation has not been run: all results below are validation results.

## Problem framing

The question DriveWatch answers: **which drives in the fleet should be replaced first, before they fail?**

| Item | Definition |
|---|---|
| Persona | Data-center operations lead who can replace a limited number of drives per week |
| Prediction unit | One drive on one day (a row per drive per day) |
| Target (label) | 1 if the drive fails within the next 30 days, else 0. Horizon is a parameter (7, 14 and 30 days can all be tested) |
| Output | Risk score per drive per day, and a ranked replace-first list |
| Stretch target | Remaining useful life in days (regression or survival model) |
| Success metrics | Precision at top K (if ops can replace 50 drives a week, how many were real failures), recall at a fixed false-alarm rate, PR-AUC |
| Metrics to avoid | Plain accuracy: with failures under 1 in 1,000 rows, predicting "never fails" scores above 99% |
| Service targets | API answers in under 500 ms; daily pipeline finishes before the next day's file arrives; app loads in under 3 s |
| Out of scope | Real-time streaming, mixing in other vendors' data, hardware-level root-cause analysis |

### Assumptions and limits

- The data comes from one operator's data centers (Backblaze).
- SMART attributes differ by drive model.
- Results will not transfer to another fleet without retraining.

## Data source and credit

Data: [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data). Thank you to Backblaze for publishing it. Check their terms of use before redistributing anything derived from it. This repo does not include the data.

Data used here: daily files from 2025-01-01 to 2026-06-30 (about 180 million drive-day rows, 6,861 failures, 372,456 distinct drives).

## Architecture

```mermaid
flowchart LR
    A["Backblaze Drive Stats<br/>quarterly zips"] --> B["Bronze<br/>raw files and Parquet"]
    B --> C["Silver<br/>Spark: typed, cleaned,<br/>partitioned Parquet"]
    C --> D["Gold<br/>DuckDB star schema"]
    D --> E["Labels and features<br/>30-day label, rolling windows"]
    E --> F["Training<br/>LightGBM, MLflow"]
    F --> G["MLflow registry<br/>drivewatch-risk @production"]
    G --> H["Daily fleet scoring<br/>fleet_scores table"]
    D --> I["FastAPI service"]
    H --> I
    G --> I
    I --> J["React app<br/>served by nginx"]
```

| Layer | Contents | Where |
|---|---|---|
| Bronze | Downloaded zips, plus one Parquet file per day with every column kept as text | `data/bronze/`, `data/bronze_parquet/` |
| Silver | One unified schema, typed, deduplicated, bad rows quarantined | `data/silver/` (Parquet, zstd, by year and month) |
| Gold | Star schema (`fact_daily_smart`, `fact_failures`, `dim_drive`, `dim_model`, `dim_date`), labels, features, `fleet_scores` | `data/gold/drivewatch.duckdb` |

Data, the DuckDB file, `mlflow.db` and `mlruns/` are git-ignored; everything can be rebuilt from the raw files with the steps below.

## Run with Docker Compose

```powershell
docker compose up --build
```

This starts three services:

- `web` (the app) on http://localhost:8080
- `api` on http://localhost:8000 (interactive docs at `/docs`)
- `mlflow` on http://localhost:5000

`api` starts only after `mlflow` is healthy, so the first start takes about half a minute.

On a fresh clone there is no data and no registered model, so the API starts but `/health` and the endpoints that read the warehouse answer **HTTP 503** with a message saying the warehouse could not be opened. Build the data first (next section), then run `docker compose restart api`.

### Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness, model version, data date |
| `GET /fleet/risk?top=&model=&date=` | Ranked list of the riskiest drives (top 1 to 1000) |
| `GET /drive/{serial}` | One drive's score history |
| `GET /drive/{serial}/explain` | Latest score of one drive, its top 5 contributing features and its 25 stored features |
| `POST /predict` | Score one drive-day from its 25 ready-made features (at least 20 must be filled in) |
| `POST /whatif` | Same scoring as `/predict` for made-up values; not written to the prediction log |
| `GET /pipeline/status` | Latest scored day, model version, drives per risk band and two freshness checks |
| `GET /timemachine` | The list on a past day (January to March 2026) and which drives failed in the next 30 days; build the data with `build_history.ps1` |
| `POST /feedback`, `GET /feedback` | Ops marks an alert true or false positive; list the answers |

Every response carries an `X-Process-Time-ms` header. `POST /predict` takes about 8 ms. Each prediction writes one JSON log line to the logger `drivewatch.predictions`.

## The app

React (Vite, JavaScript, Tailwind, React Router, Recharts) in `frontend/`. The browser calls `/api/...`; nginx (in Compose) or the Vite dev server (in development) forwards those calls to the API.

| Screen | What it shows |
|---|---|
| Fleet board | Drives ranked by risk, with filters kept in the address |
| Drive inspector | Score history, SMART charts, "Why this score" and a what-if panel |
| Pipeline status | How fresh the scores are, which model made them and drives per risk band |
| Time machine | Pick a past day, see the riskiest drives then and what happened to them |
| Alerts | High-risk drives to mark as a real problem or a false alarm |

For frontend development (needs Node), with the API running on port 8000:

```powershell
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.

## Build the data from scratch

Requirements: Windows with WSL2 and Docker Desktop (WSL2 memory limited to 8 GB in `.wslconfig`), about 100 GB free disk. Keep the repo outside OneDrive. All Spark and ML jobs run in Docker, always from the repo root, and the repo must be mounted at `/workspace`.

```powershell
# one-time: Python environment for the ingest scripts
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 1. Docker images
docker build -t drivewatch-spark docker/spark
docker build -t drivewatch-ml docker/ml
docker build -t drivewatch-api:slim -f docker/api/Dockerfile.slim docker/api

# 2. Bronze: manifest, download, convert to Parquet (both years; step 3 keeps up to 2026-06-30)
python -m src.ingest.scraper
python -m src.ingest.downloader --years 2025 2026
python -m src.ingest.to_parquet --years 2025 2026
python -m src.ingest.check_parquet

# 3. Silver, quality checks, gold, drive-model specs
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/bronze_to_silver.py --start 2025-01-01 --end 2026-06-30
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/quality_checks.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/build_gold.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/load_specs.py

# 4. Labels and features (the feature build takes about 24 minutes)
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_labels.py --horizon 30
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_features.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_scoring_features.py

# 5. Final model, registry, risk bands, fleet scores
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/final_model.py
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/register_model.py
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/risk_bands.py
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/score_fleet.py
```

Run `register_model.py` only once: a second run creates version 2. Stop the API before any job that writes to the warehouse: DuckDB allows one writer, and the API opens the gold file read-only.

## Method in short

- **Label:** 1 if the drive's first failure is 0 to 30 days after the scoring date. Rows after a failure and rows whose 30-day window is not yet observed are dropped; 37 drives that reappear after failing are excluded.
- **Features:** 25 selected from 49 (error-day counters, 7 and 30-day changes, raw SMART values, temperature, observation count, one missingness flag). Every feature uses only data up to the scoring day.
- **Split by time, with 30-day gaps:** train 2025-02-01 to 2025-11-30, validation 2026-01-01 to 2026-03-31, test 2026-05-01 to 2026-05-31 (**untouched**). A grouped-by-drive check was also run.
- **Imbalance:** all positives plus 3% of healthy rows for training, no class weights. Validation is never sampled, so the metrics are exact.
- **Model:** one global LightGBM (200 trees, 15 leaves, min child 500), registered in MLflow as `drivewatch-risk` with alias `production`.
- **Risk bands** come from validation false-alarm levels, not fixed score cut-offs, because training on 3% of healthy rows inflates raw scores. `high` is the 1% false-alarm level, `medium` the 5% level. Ops should act on the ranked list; the bands are a label.

## Results (validation only)

| Model | PR-AUC |
|---|---|
| Rule: any `smart_5` above 0 | 0.0075 |
| Graded rule | 0.0256 |
| Logistic regression, class weights | 0.1558 |
| LightGBM, final configuration (5 seeds, mean) | 0.188 (range 0.182 to 0.195) |

Final LightGBM: ROC-AUC 0.861; recall 0.608 at a 1% false-alarm rate and 0.32 at 0.1%. Seed noise is about 0.013 peak to peak, so gaps of 0.01 or less between single runs are ties. On drives held out of training, LightGBM scored 0.174 to 0.178 against 0.150 for logistic regression.

**Business view** (13 weekly decisions on the validation period; replaced drives leave the pool; 488 distinct drives fail within the validation labels):

| Replacements per week | Failures caught by DriveWatch | Precision | Caught by rule `smart_5` + `smart_197` | Caught at random |
|---|---|---|---|---|
| 20 | 75 (15.4%) | 28.9% | 29 | 0.2 |
| 50 | 109 (22.3%) | 16.8% | 49 | 0.9 |
| 100 | 126 (25.9%) | 9.7% | 77 | 2.1 |

A global model matched dedicated per-drive-model models within each drive model, so one model is used.

## Known limits

- **Development sample only:** three drive models (TOSHIBA MG07ACA14TA, ST12000NM0008, TOSHIBA MG08ACA16TA), about 26% of the fleet. Widening to all models is still to do.
- **Not yet evaluated on the test month.** Feature selection used the validation period, so the validation scores are slightly optimistic.
- **Predictability differs by drive model:** PR-AUC about 0.29 for ST12000NM0008, 0.18 for MG07ACA14TA, 0.09 for MG08ACA16TA. Sudden failures with no SMART warning are expected to be missed. At 100 replacements a week the model catches about 26% of failures.
- **Some SMART counters look unreliable on Seagate drives:** `smart_188_raw` appears to pack several counters into one integer, and one drive showed `smart_5_raw` falling sharply in a day, which the delta features do not expect. Both are untested hypotheses.
- **Lifetime counters** (`smart_9`, `smart_12`, `smart_193`) carry weight in the model without a clear physical explanation; they may mark drive cohorts.
- **`/predict` requires at least 20 of the 25 features;** this threshold was set from the three development models and must be re-checked after widening.
- **Scores exist for June 2026 only.** History for a "time machine" view needs earlier scoring.
- **No frontend tests yet.**
- **Drift:** the share of drives in the `high` band on 2026-06-30 was 1.4% against 1.07% on validation, a mild shift to watch in Phase 6.

## Repo layout

```
src/ingest/      scraper, downloader, Parquet conversion
src/etl/         Spark jobs, quality checks, gold build
src/features/    labels, training features, scoring features
src/models/      training, selection, comparison, registry, risk bands, fleet scoring
src/api/         FastAPI service
frontend/        React app, nginx config, Dockerfile
pipelines/       daily DAG (not built yet)
docker/          spark, ml, api, mlflow images
reports/         selected features, risk bands
tests/           135 API tests plus ingest tests
docs/            model_card.md, decisions.md
data/            git-ignored: bronze/ silver/ gold/ feedback.db
```

## Tests

```powershell
powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
```

Runs the API tests inside the slim image against fakes and in-memory databases, never against real data. Two further scripts check behaviour on a fresh clone: `check_fresh_clone.ps1` (API alone) and `check_compose.ps1` (the full compose stack).

## Status

- [x] Phase 1: problem framing, scraper and downloader, Parquet conversion, first EDA
- [x] Phase 2: Spark ETL, quality checks, DuckDB star schema
- [x] Phase 3: labels and features (development sample)
- [x] Phase 4: modeling and model selection (validation)
- [x] Phase 5: FastAPI service, tests, Docker Compose
- [ ] Phase 6 (in progress)
  - [x] React app: fleet board, drive inspector, "Why this score", what-if panel, alert triage, pipeline status, Compose service
  - [x] Time machine
  - [ ] Daily pipeline, drift checks and retrain rule
- [ ] Widen to all drive models, then run the test month once and publish the model card
