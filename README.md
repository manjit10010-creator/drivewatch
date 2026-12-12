# DriveWatch

DriveWatch scores every hard drive in a fleet each day for its chance of failing within 30 days, using Backblaze's public Drive Stats data. It is built end to end: scrape and download, process with Spark, store in a DuckDB warehouse, train and select a model, serve it with FastAPI, and explore it in a React web app. A daily run scores each new day and checks for drift; loading a new quarter of data is a separate step.

**Status:** all six phases are done. The production model (`drivewatch-risk` version 2) covers every drive model in the fleet and was tested once on a held-out month (May 2026): PR-AUC 0.125, and the `high` band caught 58.5% of failing drive-days at 1.09% false alarms. Not done: a scheduled daily run and a demo video. Model details: [`docs/model_card.md`](docs/model_card.md); reasons for each choice: [`docs/decisions.md`](docs/decisions.md).

## Demo video

A walkthrough of how DriveWatch works and a tour of the app.

[![DriveWatch demo video](https://img.youtube.com/vi/HnOX_ZGJ3x0/hqdefault.jpg)](https://youtu.be/HnOX_ZGJ3x0)

## Screenshots

**Fleet board:** every drive ranked by its risk of failing within 30 days, with a badge on drives that stopped sending readings.

![Fleet board](docs/images/fleet-board.png)

| Drive page: score history and SMART charts | What-if panel: change any of the 25 inputs and rescore |
|---|---|
| ![Drive page](docs/images/drive-page.png) | ![What-if panel](docs/images/what-if.png) |
| **Pipeline status:** drift and the retrain rule, with limits as dashed lines | **Time machine:** the riskiest drives on a past day and what happened to them |
| ![Pipeline status](docs/images/pipeline-status.png) | ![Time machine](docs/images/time-machine.png) |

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

Data used here: daily files from 2025-01-01 to 2026-09-30 (213,278,634 drive-day rows, 8,030 failures, 390,298 distinct drives, 85 drive models in the warehouse). Labels stop at 2026-05-31: the model was trained on 2025-02 to 2025-11, chosen on 2026-01 to 2026-03 and tested once on 2026-05. June to September 2026 are only scored, as if they arrived day by day.

## Architecture

```mermaid
flowchart LR
    A["Backblaze Drive Stats<br/>quarterly zips"] --> B["Bronze<br/>raw files and Parquet"]
    B --> C["Silver<br/>Spark: typed, cleaned,<br/>partitioned Parquet"]
    C --> D["Gold<br/>DuckDB star schema"]
    D --> E["Labels and features<br/>30-day label, rolling windows"]
    E --> F["Training<br/>LightGBM, MLflow"]
    F --> G["MLflow registry<br/>drivewatch-risk @production"]
    G --> H["Daily run<br/>features, scoring, drift check<br/>fleet_scores, drift_daily, pipeline_runs"]
    D --> H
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
docker compose up --build -d
docker compose restart api
```

This starts three services:

- `web` (the app) on http://localhost:8080
- `api` on http://localhost:8000 (interactive docs at `/docs`)
- `mlflow` on http://localhost:5000

`api` starts only after `mlflow` is healthy, so the first start takes about half a minute. `--build` is needed after frontend changes; `restart api` after any change to the Python code, because `up --build` can leave the old code loaded in the running container. Stop the stack (`docker compose down`) before any job that writes to the warehouse: DuckDB allows one writer, and the API holds the gold file open read-only.

On a fresh clone there is no data and no registered model, so the API starts but `/health` and the endpoints that read the warehouse answer **HTTP 503** with a message saying the warehouse could not be opened. Build the data first (see "Build the data from scratch"), then run `docker compose restart api`.

### Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness, model version, data date |
| `GET /fleet/risk?top=&model=&date=` | Ranked list of the riskiest drives (top 1 to 1000); each drive has a `readings_missing` flag |
| `GET /drive/{serial}` | One drive's score history and a `readings_missing` flag |
| `GET /drive/{serial}/explain` | Latest score of one drive, its top 5 contributing features and its 25 stored features |
| `POST /predict` | Score one drive-day from its 25 ready-made features (at least 19 must be filled in) |
| `POST /whatif` | Same scoring as `/predict` for made-up values; not written to the prediction log |
| `GET /pipeline/status` | Latest scored day, model version, drives per risk band and two freshness checks |
| `GET /pipeline/runs?limit=` | The latest daily runs from the run log (1 to 100, default 10) |
| `GET /pipeline/drift?days=` | The retrain-rule signals for the latest day with their limits, the 5 most drifted features and the history |
| `GET /timemachine` | The list on a past day (January to March 2026) and which drives failed in the next 30 days |
| `POST /feedback`, `GET /feedback` | Ops marks an alert true or false positive; list the answers |

Every response carries an `X-Process-Time-ms` header. `POST /predict` takes about 8 ms. Each prediction writes one JSON log line to the logger `drivewatch.predictions`.

## The app

React (Vite, JavaScript, Tailwind, React Router, Recharts) in `frontend/`. The browser calls `/api/...`; nginx (in Compose) or the Vite dev server (in development) forwards those calls to the API.

| Screen | What it shows |
|---|---|
| Fleet board | Drives ranked by risk, with filters kept in the address and a readings-missing badge on drives that sent no readings |
| Drive inspector | Score history, SMART charts, "Why this score" and a what-if panel |
| Pipeline status | How fresh the scores are, which model made them and drives per risk band, the recent daily runs and the drift signals against the retrain rule |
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

Requirements: Windows with WSL2 and Docker Desktop (WSL2 memory limited to 8 GB in `.wslconfig`), about 100 GB free disk. Keep the repo outside OneDrive. All Spark and ML jobs run in Docker, always from the repo root, and the repo must be mounted at `/workspace`. The full-fleet steps are built in chunks so they fit in 8 GB.

```powershell
# one-time: Python environment for the ingest scripts
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 1. Docker images
docker build -t drivewatch-spark docker/spark
docker build -t drivewatch-ml docker/ml
docker build -t drivewatch-api:slim -f docker/api/Dockerfile.slim docker/api

# 2. Bronze: manifest, download, convert to Parquet
#    (if the data page does not link a quarter's zip, add it first: python -m src.ingest.add_url <url>)
python -m src.ingest.scraper
python -m src.ingest.downloader --years 2025 2026
python -m src.ingest.to_parquet --years 2025 2026
python -m src.ingest.check_parquet

# 3. Silver, quality checks, gold, drive-model specs
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/bronze_to_silver.py --start 2025-01-01 --end 2026-09-30
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/quality_checks.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/build_gold.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/load_specs.py

# 4. Labels and training features for all drive models (the feature build takes about 76 minutes)
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_labels.py --horizon 30 --all-models --suffix _all --end 2026-05-31
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_features.py --horizon 30 --all-models --suffix _all --chunks 4

# 5. Final model (5 seeds), registry, risk bands
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/final_model_v2.py --variant base25
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/register_model.py --model-file data/models/final2_base25_s1.txt --report reports/final2_base25_validation.json --note "full fleet, base25, seed 1"
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/risk_bands.py --table features_daily_all --out reports/risk_bands_v2.json

# 6. Scores: June to the last day (fleet board), January to March (time machine), drift for June onwards
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_scoring_features.py --all-models --chunks 4
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/score_fleet.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/features/build_scoring_features.py --all-models --chunks 4 --start 2026-01-01 --end 2026-03-31 --table features_history
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/models/score_fleet.py --table features_history --out-table fleet_scores_history
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/pipeline/backfill_drift.py --start 2026-06-01 --end 2026-09-30
```

Notes:

- `register_model.py` creates a new registry version every time it runs: run it once.
- `build_scoring_features.py` and `score_fleet.py` replace the whole target table; use the daily run for single new days.
- `build_scoring_features.py --all-models` compares its output with `features_daily_all` where both have the same days (train/serve check; expect 0 mismatches).
- The one-time test (`src/models/final_test.py`) has been run and refuses a second run. Its results are in `reports/final_test_v2.json`.
- Version 1 (three development models) was built with the same scripts without `--all-models` / `--suffix` (`final_model.py`, `build_history.ps1`); see `docs/decisions.md`.

## Add a quarter and run the daily pipeline

There are two jobs, because Backblaze publishes in quarterly batches:

1. **Quarterly load** (heavy, run by hand): bring a new quarter of files into bronze, silver and gold.
2. **Daily run** (light): treat one date of the stored data as if it had just arrived, score it and check for drift. It reads gold only.

### Quarterly load (Q3 2026 was added with these steps)

```powershell
# only if the data page does not link the zip: add it to the manifest by URL first
python -m src.ingest.add_url <url>
python -m src.ingest.downloader --years 2026
python -m src.ingest.to_parquet --years 2026

# back up data/gold/drivewatch.duckdb first (copy the file), then, from the repo root:
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/bronze_to_silver.py --start 2026-07-01 --end 2026-09-30
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/quality_checks.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/build_gold.py
docker run --rm -v "${PWD}:/workspace" drivewatch-spark python src/etl/load_specs.py
```

Do whole months only. `build_gold.py` blanks the drive-model specs, so always run `load_specs.py` after it. `quality_checks.py` reads the column list from the first file, so compare the column names of the new quarter with the old one by hand. Labels and `features_daily_all` are not rebuilt: the model and its training data stay exactly as they were evaluated.

### Daily run

```powershell
docker compose down
docker run --rm -e GIT_PYTHON_REFRESH=quiet -v "${PWD}:/workspace" drivewatch-ml python src/pipeline/daily.py --date 2026-09-30
docker compose up -d
```

Stop the API first: DuckDB allows one writer. `--end <date>` also processes every date up to that one; `--dry-run` compares a date with what is stored and writes nothing. On all drive models a day takes about 4 to 5 minutes (each day rereads 120 days of history), so for a range of dates use the bulk steps in step 6 above.

For each date the run: (1) checks the day (row count within 10% of the median of the previous 7 days, failure flag only 0 or 1, no duplicate drives), (2) builds the 25 features from data up to that date only, leaving out drives that already failed and the drives in `excluded_drives_all`, (3) scores every drive model with the production model, (4) replaces that date's rows in `features_scoring` and `fleet_scores`, (5) measures drift and applies the retrain rule, (6) adds a row to `pipeline_runs`. Steps 4 to 6 happen in one transaction, so a failed run leaves nothing half written. Other dates are never touched, so running a date twice is safe. A failed day check stops the run and logs a row with status `failed`.

### Drift and the retrain rule

Drift is measured against the validation period (January to March 2026, `features_history`) with PSI (population stability index; under 0.1 stable, over 0.25 a large shift, a rule of thumb). The rule recommends retraining when any one signal stays past its limit for 7 scored days in a row. **Nothing retrains by itself**: a recommendation is a prompt to look.

| Signal | Limit |
|---|---|
| Input drift | 3 or more features above PSI 0.25 (`smart_9_raw` ignored because it grows as drives age; the three temperature features count as one) |
| High-band share | `high` share above 2 times or below 0.5 times the validation share |
| Performance | Recall of the `high` band below 0.45, over drive-days scored 59 to 30 days before the date (only what was known on that date) |

The limits were set on the development sample's validation, where the `high` band's recall ranged from 0.538 to 0.686 over 30-day windows. They were not re-derived for version 2, whose full-fleet validation recall is 0.570. Keep the May 2026 test month out of any retraining window.

Results are stored in `drift_daily` (one row per date, with the streaks) and `drift_features` (PSI per feature per date) and shown on the status page.

**June to September 2026 with version 2:** features over the limit: 0 on every day except 1 on 24 to 26 June; `high` share 1.07 to 1.22 times validation; recall of the `high` band (from 30 July) 0.550 to 0.607; no retrain streaks.

### Drives with no readings

Some drives stop sending SMART values for days or weeks but stay in the files. On 2026-09-30, under version 1, the top-ranked drive (`ZL005208`, 0.9950) had sent no readings since 2026-09-11. API responses and the app carry a `readings_missing` flag (temperature and power-on hours both blank), shown as a badge on the fleet board and a warning on the drive page. Scores and ranks are unchanged. Known limit: on a day with no readings the error counters (`smart_5`, `187`, `188`, `197`) are stored as 0 in the features, so the model and the drive-page charts see "zero errors"; only `miss_smart_187` records the gap. Fixing it means rebuilding the features and retraining.

## Method in short

- **Label:** 1 if the drive's first failure is 0 to 30 days after the scoring date. Rows after a failure and rows whose 30-day window is not yet observed are dropped; 38 drives that reappear after failing are excluded.
- **Features:** 25 selected from 49 on the development sample (error-day counters, 7 and 30-day changes, raw SMART values, temperature, observation count, one missingness flag). Every feature uses only data up to the scoring day.
- **Split by time, with 30-day gaps:** train 2025-02-01 to 2025-11-30, validation 2026-01-01 to 2026-03-31, test 2026-05-01 to 2026-05-31 (**used once**, after every choice was frozen).
- **Imbalance:** all positives plus 3% of healthy rows for training, no class weights. Validation and test are never sampled, so the metrics are exact.
- **Model:** one global LightGBM for all 85 drive models (200 trees, 15 leaves, min child 500), registered in MLflow as `drivewatch-risk` version 2 with alias `production`. A variant with a manufacturer feature scored higher PR-AUC on validation but about the same in the business view, and would have needed a new input everywhere, so the 25-feature model was kept.
- **Risk bands** come from validation false-alarm levels, not fixed score cut-offs, because training on 3% of healthy rows inflates raw scores. `high` (score >= 0.3464) is the 1% false-alarm level, `medium` (>= 0.0632) the 5% level. Ops should act on the ranked list; the bands are a label.

## Results

**Test month (May 2026, used once; the unbiased figures):** 10,899,205 drive-days, 11,348 positives (0.104%), 354,398 drives, 80 drive models.

| Measure | Validation (chose the model) | **Test (May 2026)** |
|---|---|---|
| PR-AUC (random is about 0.001) | 0.1334 | **0.1249** |
| ROC-AUC | 0.891 | **0.889** |
| Recall at 1% / 0.1% false alarms | 0.570 / 0.254 | **0.576 / 0.251** |
| `high` band: recall, false alarms | 0.570, 1% | **0.585, 1.09%** |
| `medium` band: recall, false alarms | 0.717, 5% | **0.689, 4.58%** |
| Rule `smart_5` + `smart_197`: PR-AUC | | 0.0236 |

**Business view on May** (every 7 days the K riskiest drives not yet replaced are replaced; 5 weekly decisions; 855 distinct drives fail):

| Replacements per week | Failures caught by DriveWatch | Precision | Caught by rule `smart_5` + `smart_197` | Caught at random |
|---|---|---|---|---|
| 20 | 44 (5.1%) | 44.0% | 11 | 0.1 |
| 50 | 89 (10.4%) | 35.6% | 17 | 0.1 |
| 100 | 146 (17.1%) | 29.2% | 35 | 0.7 |

Predictability differs a lot by drive model: PR-AUC on May from 0.62 (HGST HUH721212ALE600) down to about 0.01 (ST24000NM002H, the third-largest source of failures, which fails with almost no warning in the SMART values). Per-model figures and the version 1 history are in the model card.

## Known limits

- **One operator's fleet.** Results will not transfer to another fleet or to unseen drive models without retraining.
- **Many failures give no warning.** At 100 replacements a week the model caught 17% of May's failing drives. ST24000NM002H and a few WDC and TOSHIBA models are close to unpredictable.
- **Blank error counters are stored as 0** in the features (see "Drives with no readings"). Such drives are flagged, not excluded, and the time machine does not show the flag.
- **Lifetime counters** (`smart_9`, `smart_12`, `smart_193`) carry weight in the model without a clear physical explanation, and their meaning depends on the vendor.
- **The daily run is slow on all models** (4 to 5 minutes a day) and reads 120 days of history, so a drive back after a longer gap can get different features than the bulk build gives it (59 drives on 2026-09-30).
- **Retrain-rule limits** come from the development sample and were not re-derived for version 2.
- **Some SMART counters look unreliable on Seagate drives:** `smart_188_raw` appears to pack several counters into one integer, and one drive showed `smart_5_raw` falling sharply in a day. Both are untested hypotheses.
- **The drive page's band lines are hard-coded** (0.3464 and 0.0632) instead of read from the API.
- **No frontend tests,** and no scheduled daily run.

## Repo layout

```
src/ingest/      scraper, downloader, Parquet conversion, add_url
src/etl/         Spark jobs, quality checks, gold build
src/features/    labels, training features, scoring features
src/models/      training, selection, comparison, registry, risk bands, fleet scoring, final test
src/api/         FastAPI service
src/pipeline/    daily run, drift report, retrain rule, drift backfill
frontend/        React app, nginx config, Dockerfile
docker/          spark, ml, api, mlflow images
reports/         selected features, risk bands, validation and test reports
tests/           182 tests run by run_tests.ps1, plus ingest tests
docs/            model_card.md, decisions.md
data/            git-ignored: bronze/ silver/ gold/ models/ feedback.db
```

## Tests

```powershell
powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
```

Runs the 182 tests (the API, the retrain rule, the drift maths and the daily-run checks) inside a test image (the slim image plus pinned pytest and httpx, built by `run_tests.ps1` on first use) against fakes and in-memory databases, never against real data. Two further scripts check behaviour on a fresh clone: `check_fresh_clone.ps1` (API alone) and `check_compose.ps1` (the full compose stack).

## Status

- [x] Phase 1: problem framing, scraper and downloader, Parquet conversion, first EDA
- [x] Phase 2: Spark ETL, quality checks, DuckDB star schema
- [x] Phase 3: labels and features (development sample)
- [x] Phase 4: modeling and model selection (validation)
- [x] Phase 5: FastAPI service, tests, Docker Compose
- [x] Phase 6: React app (fleet board, drive inspector, "Why this score", what-if, alerts, pipeline status, time machine); daily run, drift report and retrain rule; Q3 2026 loaded
- [x] Widened to all 85 drive models (model version 2); test month run once
- [ ] Optional: scheduled daily run, demo video, stretch goals
