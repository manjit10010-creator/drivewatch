# Decisions log

Short notes on why choices were made. Add one entry per real decision.

## 2026-11-03: Scraper user-agent
Generic project name, no personal contact details. Add a contact address yourself if you want sites to be able to reach you.

## 2026-11-03: Bronze layout
`data/bronze/<year>/<file>.zip`, with `data/manifest.json` as the source of truth for download status and checksums.

## Backblaze terms and robots.txt (checked 2026-11-03)

**Terms of use for the Drive Stats data** (from the Backblaze Drive Stats page):
1. Cite Backblaze as the source. The README credits "Backblaze Drive Stats".
2. I am solely responsible for how I use the data.
3. I may not sell the dataset itself. DriveWatch uses it for a learning project and portfolio, not for resale.

**robots.txt** (https://www.backblaze.com/robots.txt, read 2026-11-03):
- The rules for all crawlers (`User-agent: *`) block only a few paths: `/api/install_backblaze`, `/win32/`, `/mac/`, `/linux/`, `/gift/`, `/gift_download/`, `/gen/`, `/fix_billing_problem.htm`, `/partials/`, `/feed/` and `/?`.
- The Drive Stats page that my scraper reads is not on that list, so scraping it is allowed.
- The file also has a content signal that allows search, AI input and AI training.
- Decision: the scraper keeps a descriptive user-agent string, waits between requests, and skips files it already has.
- The zip files are served from a different host (check the URLs in `data/manifest.json`), so this robots.txt applies only to the page the scraper reads.

**Data credit:** Backblaze Drive Stats, https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data

## Spark threads (2026-11-04)
CPU is an i9-13900HX (24 cores, 32 logical). The plan's rule (cores minus 2) gives local[22], but with about 6 GB for Spark that leaves about 270 MB per task and risks out-of-memory errors. Decision: start with local[8] (about 750 MB per task); try local[12] if memory allows. WSL2 is capped at 8 GB RAM, 4 GB swap and 12 processors in .wslconfig.

## Phase 2 decisions (2026-11-05)

- **zstd compression for silver Parquet.** Set `spark.sql.parquet.compression.codec` to `zstd`. One month of silver dropped from 610 MB to 477 MB.
- **`reference/` folder for hand-maintained data.** `reference/model_specs.csv` lives at the repo root, not under `data/`, because `data/` is git-ignored and the specs should be versioned.
- **Drive specs came from web searches, not a scraper.** Retailer pages and Toshiba datasheets were used. `scrape_specs.py` was written but never run; it is kept for the scraping learning goal.
- **`release_year` is left blank on purpose.** Sources gave conflicting kinds of dates (announcement, launch, retail), so none is trusted yet.
- **`rpm` and `interface` carry almost no signal.** All 21 filled models are SATA 7200 rpm, so these are constant across about 96% of the fleet.
- **Q2 2026 failure count is +24 (1.6%) above Backblaze's report** (1,522 vs 1,498). Cause unexplained. SSD/boot models had zero failures, so boot drives are not the reason. Gate still passes at 1.6%.
- **Dev sample:** TOSHIBA MG07ACA14TA, ST12000NM0008, TOSHIBA MG08ACA16TA. About 96k drives (26% of the fleet) and about 750 failures in H1 2026.
- **Adding 2025 Q3 and Q4** so rolling features and a time-based split with a 30-day gap have enough history.
## Failure counts vs Backblaze reports (2026-11-05)

- Our failure rows vs Backblaze: 2025 Q1 1,067 vs 1,093 (-2.4%), Q3 1,254 vs 1,273 (-1.5%), full year 4,327 vs 4,317 (+0.2%), 2026 Q1 1,030 vs 1,030, Q2 1,522 vs 1,498 (+1.6%). Gate passed (within about 2.5%).
- Differences are unexplained. Backblaze reports apply filters we do not, and quarter assignment may differ.
- `fact_failures` keeps each drive's first failure only, so quarter counts from it undercount the 18 repeat failures. Compare against failure rows in `fact_daily_smart` instead.

## Reappearing drives excluded from labels (2026-11-06)

- **Decision:** drives that report again after their first failure date (37 drives, 0.54% of failed drives) are excluded entirely from the labelled dataset used for training and evaluation.
- **Why:** many of these "failures" look like drives pulled and returned to service (Backblaze notes firmware-update pulls for Toshiba MG08ACA16TEY). A positive label on a drive that was never unhealthy is noise.
- **How:** the rule is computed from the data when labels are built (any drive with rows after its first failure date), not a hard-coded list, and the excluded drives are written to a table with the reason.
- **Trade-off:** it uses hindsight, which is fine when cleaning a training set but impossible when scoring live. It is stated as a limit in the model card.

## Label definition and EDA class-balance correction
- Label = 1 if the drive's first failure date is 0 to H days after the scoring date (failure-day row counts as positive). Rows after the first failure and rows whose H-day window is not fully observed are dropped. The 37 drives that reappear after failing are excluded and listed in `excluded_drives`.
- The EDA notebook's 0.1164% positive rate (30 days, H1 2026) was inconsistent: its numerator counted rows from the last 30 days, which its denominator excluded. Reproducing it without the cutoff gives 60,406 positives against the notebook's 60,436 (difference probably repeat failures). With the cutoff applied the figure is 0.1127% (failure-day row counted) or 0.1084% (excluded).
- Dev sample, H=30: 49,519,299 rows, 97,260 drives, 54,853 positives (0.1108%).

## Phase 3 baselines (dev sample, H = 30)
- Split: train 2025-02-01..2025-11-30, validation 2026-01-01..2026-03-31, test 2026-05-01..2026-05-31 (untouched); 30-day gaps between periods.
- Validation (8,556,532 rows, 9,668 positives, 0.113%): rule "any reallocated sectors" PR-AUC 0.0075; graded error-count rule 0.0256; logistic regression (class weights, 3% of healthy rows) 0.1558, recall 0.574 at 1% false alarms, precision 0.515 at top 20 per week.
- Grouped check (20% of drives held out): logistic regression PR-AUC 0.150.
- To test in Phase 4: drop days_in_data and days_since_first_nonzero_* (left-censored by the 2025-01-01 data start).

## Phase 4: LightGBM and feature selection (2026-11-07, validation only; test period untouched)

**Setup.** LightGBM trained on all positive rows plus 3% of healthy rows (train 2025-02-01..2025-11-30). Metrics are exact on the full validation period (8,556,532 rows, 9,668 positives, 0.113%). Every run is logged in MLflow (experiment `drivewatch-phase4`) and saved in `reports/lgbm_*.json`. All numbers are single-seed; run-to-run noise is about 0.005 PR-AUC, so smaller differences are treated as ties.

**Result.** Best validation PR-AUC is about 0.19 (logistic regression 0.1558; rule baselines 0.0075 and 0.0256). ROC-AUC is not better than the logistic regression (about 0.86 for both). Recall at 1% false-alarm rate is about 0.60 (logistic regression 0.574).

**Decisions.**
1. Dropped the left-censored features `days_in_data` and `days_since_first_nonzero_*`: PR-AUC 0.1904 without against 0.1891 with them (no cost), and the model now relies on `smart_197_raw` and `err_days30_smart_197` instead of a feature whose meaning shifts over calendar time.
2. No class weighting: `scale_pos_weight` 5 gave 0.1812 against 0.1891. Undersampling healthy rows to 3% is kept; 10% gave 0.1785 at 100 trees for about 3x the data.
3. Use 100 to 200 trees: validation PR-AUC fell with more trees in every run. Regularization (15 leaves, min child 500) changed the best score by about 0.003, which is within noise.
4. Feature selection (`src/models/select_features.py`, `reports/feature_selection.json`): 8 constant `miss_smart_*` flags dropped; 12 highly correlated duplicates dropped (|rho| >= 0.95, simpler feature kept); 29 features left; ranked by permutation importance. Five features did not hurt when permuted: `delta7_smart_198`, `delta7_smart_199`, `temp_std_7`, `smart_199_raw`, `smart_198_raw`.
5. Selected set: the top 25 by permutation importance (`reports/selected_features_25.txt`). Exact validation PR-AUC at 200 trees: all 49 features 0.1925, 29 features 0.1873, top 25 0.1914, top 15 0.1869. These are within noise of each other, so this is a judgment, not a pass of the 1% rule: the top 25 keeps temperature and the raw reallocated-sector count, which the top 15 loses.

**Checks.** Grouped by drive (20% of drives held out, train period): PR-AUC 0.174 to 0.178 against 0.150 for the logistic regression, so the model generalises to unseen drives. SHAP: reallocated sectors (5), pending sectors (197), uncorrectable errors (187) and temperature raise risk, as expected.

**Open items and known limits.**
- `smart_9_raw` (power-on hours), `smart_12_raw` (power cycles) and `smart_193_raw` (load cycles) are important in SHAP, but their effect is not a clear physical failure signal. They may identify drive cohorts or models. Removing them lowered PR-AUC by about 0.005 to 0.008. To be tested with per-model-family models.
- The SHAP direction of `delta30_smart_197` (negative) and `n_obs_30` (negative) is unexplained; rank correlation is only a rough summary of non-monotone effects.
- The weighted PR-AUC printed by `select_features.py` is about 0.02 lower than the exact value (0.171 against 0.1914 for the same 25 features). Use it only to compare feature sets, never as a reported result.
- Feature selection used the validation period, so the validation score of the chosen set is slightly optimistic; the test period is the unbiased figure.


## Phase 4: global model against per-model-family models (2026-11-07, validation only; test period untouched)

Same top-25 features, LightGBM settings (15 leaves, min child 500) and 3% healthy-row sampling for all variants; exact validation metrics; single seed (`src/models/compare_models.py`, `reports/compare_models.json`).

| variant (200 trees) | PR-AUC | recall@1%FPR | P@50 |
|---|---|---|---|
| global, no model column | 0.1914 | 0.606 | 0.438 |
| global + `model` as a feature | 0.1859 | 0.606 | 0.443 |
| one model per drive model (scores pooled) | 0.1761 | 0.592 | 0.438 |

PR-AUC within each drive model at 200 trees (global / global + model column / per-model): ST12000NM0008 0.294 / 0.289 / 0.291; TOSHIBA MG07ACA14TA 0.181 / 0.183 / 0.179; TOSHIBA MG08ACA16TA 0.093 / 0.090 / 0.086.

**Decision.** Use a single global model without a model column (200 trees, 3% healthy-row sampling). The per-model models were lower overall at every tree count (by 0.010 to 0.018), probably because each has only 9,400 to 12,400 training positives instead of 32,100 (hypothesis, not tested). Adding the model as a feature made no difference within noise. Within each drive model, the global model ranks failures as well as the dedicated model, which argues against the lifetime counters (`smart_9_raw`, `smart_12_raw`, `smart_193_raw`) acting only as drive-model markers.

**Limits.** Single seed (noise about 0.005 PR-AUC). Predictability differs a lot by drive model: PR-AUC about 0.29 for ST12000NM0008 against about 0.09 for MG08ACA16TA. Only the three development-sample models were compared; widening to all models is still to do. Results may not transfer to other fleets or drive models without retraining.


## Phase 4: final configuration, seed check and business view (2026-11-07, validation only; test period untouched)

**Final configuration.** Global LightGBM, 25 features (`reports/selected_features_25.txt`), 200 trees, 15 leaves, min child 500, all positives plus 3% of healthy rows, no class weighting, no model column. Trained with 5 seeds (`src/models/final_model.py`, `reports/final_validation.json`). The model registered for serving is seed 1, chosen in advance (not by validation score); an ensemble of seeds is an option for later.

**Validation, exact (mean, range over 5 seeds).** PR-AUC 0.188 (0.182 to 0.195); ROC-AUC 0.861; recall at 1% false-alarm rate 0.608 (0.606 to 0.611); recall at 0.1% 0.32; weekly precision in the top 20 / 50 / 100: 0.54 / 0.44 / 0.37. Baselines: logistic regression PR-AUC 0.156; rules 0.0075 and 0.0256.

**Business view.** Every 7 days the K riskiest drives not yet replaced are replaced; a failing drive counts as caught if picked on a day when it fails within 30 days; 13 weekly decisions; 488 distinct drives fail within the validation labels.

| K per week | model caught (range over seeds) | recall | precision | rule: smart_5 + smart_197 | random (mean of 20) |
|---|---|---|---|---|---|
| 20 | 75.2 (71 to 78) | 15.4% | 28.9% | 29 (5.9%) | 0.2 |
| 50 | 109.0 (106 to 112) | 22.3% | 16.8% | 49 (10.0%) | 0.9 |
| 100 | 126.4 (122 to 132) | 25.9% | 9.7% | 77 (15.8%) | 2.1 |

The weekly precision at top K (0.54 at K = 20) is about twice the distinct-drive precision (28.9%) because it re-counts the same failing drive in consecutive weeks. Report the business-view figures to the operations persona.

**Correction to earlier Phase 4 entries: seed noise.** The entries above assumed run-to-run noise of about 0.005 PR-AUC. The 5-seed range is 0.013 (0.1816 to 0.1949). Differences below about 0.01 in the single-seed comparisons are therefore ties: the feature-set sizes (49, 29, 25, 15), regularization, 10% sampling, class weight 5, and the removal of the lifetime counters (0.005 to 0.008). The conclusions that still hold: every seed beats the logistic regression; the per-model models were below the global model's lowest seed at all three tree counts; adding a model column made no difference. The choices of no class weighting, 3% sampling and the 25-feature set stand because they are simpler, not because they were shown to be better.

**Limits.** Development sample only (3 drive models, about 26% of the fleet); widening to all models is still to do before final results. Business-view simplifications: one decision per 7 days, early picks count as caught if the drive fails within 30 days, failures between decision days with no earlier warning cannot be caught. The test period has not been used.

## Phase 5a: scoring-mode features (no labels)

**Problem.** `features_daily` only holds rows whose 30-day label is known, so its last scoring date is 2026-05-31. The API and the daily pipeline need features for recent days (June 2026 onwards) that have no label yet.

**Decision.** A separate script, `src/features/build_scoring_features.py`, builds only the 25 model features (`reports/selected_features_25.txt`) for any date range, with no label join. It writes `features_scoring` (June 2026: 2,846,832 rows, 95,235 drives, 30 days). `build_features.py` was left untouched, so the training data cannot change by accident. The cost is that the feature formulas live in two files.

**Left-censored features are refused.** `days_in_data` and `days_since_first_nonzero_*` need the full history and were already dropped from the model; the script stops with an error if one is requested.

**Train/serve consistency check.** For days that exist in both tables, the script compares every feature column against `features_daily`. April 2026 (2,856,149 drive-days, 25 features): with a 45-day history lookback there were 201 mismatching values, all in `err_days30_*`. The cause was drives absent for a while: the `LAG` comparison for their first row back used a previous row outside the loaded history. With a 120-day lookback the result is 0 mismatches. The default lookback is now 120 days.

**Known limit.** A drive absent for more than 120 days before the scoring day could still differ from the training build on its first row back. This was not observed in April and is accepted.

**Scope.** Dev sample (3 drive models) only. Widening to all models needs normalized model names (`--all-models`).

## Phase 5b: precomputed scores and risk bands

- The fleet is scored once per day by `score_fleet.py` and the result is stored in the gold table `fleet_scores` (date, serial_number, model, model_version, risk_score, risk_band, rank_in_day). The API serves this table; only `POST /predict` will score live. This keeps `/fleet/risk` and `/drive/{serial}` fast and the scores reproducible.
- The model is loaded through the MLflow registry (`models:/drivewatch-risk@production`) and checked against `data/models/final_s1.txt` (max absolute difference 0).
- Risk bands come from validation false-alarm levels, not fixed score cut-offs: `high` = score >= 0.2907 (1% false-alarm level, recall 0.607), `medium` = score >= 0.0473 (5% level, recall 0.714), `low` below. Raw scores are inflated by the 3% healthy-row sampling used in training, so fixed cut-offs would mean nothing. Ops should act on the ranked list; bands are a label.
- Thresholds are stored in `reports/risk_bands.json`. `risk_bands.py` refuses end dates from 2026-05-01 on so the test month stays untouched.

## Phase 5c: API skeleton

- The API opens the gold DuckDB file read-only, once at startup (FastAPI lifespan), and uses one cursor per request. DuckDB allows one writer, so a Spark or DuckDB job writing to the file blocks the API, and the reverse.
- All SQL is parameterised; path and query inputs are validated by Pydantic/FastAPI (top 1..1000, serial characters restricted), so bad input returns 422 before any query runs.
- Every response carries an `X-Process-Time-ms` header and a warning is logged above 500 ms. Measured: 18.5 ms for `/fleet/risk?top=1000`.
- DuckDB errors are mapped to HTTP 503. Unknown serial or a date with no scores returns 404; a model filter with no matches returns 200 with an empty list.
- `/feedback` (step 5d) will write to a separate SQLite file `data/feedback.db`, never to the gold DuckDB, so the API can stay read-only on gold.
- Top contributing features for `/predict` will use LightGBM `pred_contrib=True` instead of the `shap` library (lighter image, same per-feature contributions).

## Phase 5d: live scoring, alert feedback and prediction logging

- **`POST /predict` takes the 25 ready-made features; it does not compute them.** The rolling windows, deltas and error-day counters need a drive's recent history, so they stay in the daily pipeline (`build_scoring_features.py`). The fleet board reads precomputed `fleet_scores`; only `/predict` runs the model.
- **The model is loaded once, at start-up, from the registry** (`models:/drivewatch-risk@production`), together with the band thresholds from `reports/risk_bands.json`. If loading fails, the API still starts and `/predict` answers 503, so the fleet pages keep working. `load_model` checks that the registry model expects exactly the 25 feature names the code knows, so a mismatch stops scoring instead of producing garbage.
- **Top contributing features come from LightGBM's `pred_contrib=True`** (log-odds, top 5), not from the `shap` library. It gives the same kind of per-feature contributions, needs no extra package, and keeps the image small.
- **Missing features are allowed, but at least 20 of the 25 must be filled in.** Some drive models do not report some SMART attributes, so requiring all 25 would reject real drives. But with every feature missing, LightGBM follows the branches it learned for missing values, and the empty body `{}` scored 0.9979 (band `high`), riskier than the real failing drive `ZHZ42XAP` (0.9904). In June 2026 every real drive-day of the three development models had 24 or 25 features filled (67 rows with 24, the rest 25; `check_nonnull.py`), so 20 leaves room below the observed minimum. **Re-check this number when the model is widened to all drive models.** Unknown field names are rejected (`extra="forbid"`), so a misspelled feature name is a 422 and not a silently missing value.
- **Alert feedback goes to its own SQLite file (`data/feedback.db`), not into the warehouse.** The API opens the gold DuckDB read-only and the pipeline rewrites it, so nothing of ours should live there (DuckDB also has one writer). The log is append-only: a second answer for the same alert is a new row, and the newest row wins when the feedback is used for retraining. The alert must exist (that drive scored on that date), and the model version and risk band are taken from the warehouse, never from the client.
- **Every prediction writes one JSON log line** (time, drive, model version, score, band, milliseconds) to the logger `drivewatch.predictions`. This is the base for the Phase 6 drift checks.
- **Measured:** one `/predict` call takes about 8 ms in the slim image (target: under 500 ms). `ZHZ42XAP` on 2026-06-30 gives 0.9904, the same as the stored `fleet_scores` value.

## Phase 5e: tests, slim image, behaviour without data, compose

- **Tests (`tests/`, 113 tests) never touch real data.** The model is a small fake with LightGBM's `predict` interface, the warehouse is a few rows in an in-memory DuckDB, and the feedback database is a temporary SQLite file. They cover the validation rules, scoring, `/feedback`, the three fleet endpoints (including SQL-injection attempts in `model` and the serial number, and a broken warehouse giving 503), and the fresh-clone behaviour. Two deliberate regressions (validator switched off, contributions unsorted) made the tests fail, so they do catch breakage. They run in the slim image with `run_tests.ps1`; pytest and httpx are installed on the fly, not baked into the image. `pytest.ini` limits pytest to `tests/`, because `src/etl/spark_smoke_test.py` was being collected on Windows and needs PySpark.
- **Slim image (`docker/api/Dockerfile.slim`):** `python:3.11-slim` plus only what the API imports: pinned FastAPI, uvicorn, pydantic, duckdb, lightgbm, numpy, pandas and `mlflow-skinny` (versions from `pip freeze` of the working image). No Spark, Java, scikit-learn or shap. 206 MB of content (911 MB on disk) against 806 MB (2.74 GB) for the development image. **Open:** `sqlalchemy` and `alembic` are still version ranges, not exact pins. The repo is mounted at `/workspace` on purpose, because the registered model's artifact path was recorded as `/workspace/mlruns/...`.
- **The API starts on a fresh clone.** `data/`, `mlflow.db` and `mlruns/` are not in Git (the warehouse has 180M rows), so a fresh clone has no warehouse and no model. Instead of crashing, the API starts; `/health`, `/fleet/risk`, `/drive/{serial}` and `POST /feedback` answer 503 with a message saying the warehouse could not be opened and to build the data (see the README); `/predict` answers 503 if the model is missing. `GET /feedback` and `/docs` keep working. A tiny demo dataset in the repo was considered and not chosen: it would be one more thing to keep in step with the real tables.

## Phase 6: React frontend instead of Streamlit

- **Decision:** the app is a custom React frontend (Vite, JavaScript, Tailwind) in `frontend/`, replacing the Streamlit app in the plan.
- **Why:** Streamlit felt very basic and inflexible.
- **Proxy instead of CORS:** the browser calls `/api/...` on the same address as the app, and the Vite dev server (development) or nginx (Compose) forwards the call to the API. The API needs no CORS settings.
- **Node on Windows for development**, so hot reload works. The Compose image builds the app inside Docker and serves it with nginx.
- **Trade-off:** more code to write and maintain than Streamlit, and no frontend tests yet. The drive page has the two risk-band thresholds hard-coded, so they must be updated if `reports/risk_bands.json` changes.

## Phase 6: Compose start order (2026-12-04)

- **Problem:** on a fresh clone `mlflow` kept restarting with `table _alembic_tmp_tags already exists`.
- **Likely cause (not observed directly):** `api` and `mlflow` built the new `mlflow.db` at the same time and left a temporary table behind. A restart cannot recover from that.
- **Decision:** `mlflow` has a healthcheck on `/health`, and `api` starts only when it is healthy.
- **Checked:** `mlflow` became healthy on two fresh clones; the full `check_compose.ps1` passed on the second, after the script was changed to wait for the API.
- **Trade-offs:** startup takes about 30 seconds longer, and `api` does not start if `mlflow` never becomes healthy. A `mlflow.db` that is already half-built is not repaired by this change.

## Phase 6: what-if panel (2026-12-04)

- **Decision:** the drive page has a panel that starts from the drive's stored features, lets any of the 25 be changed and scores them with the production model.
- **Separate `POST /whatif` endpoint:** same validation and scoring as `/predict`, but nothing goes to the prediction log. That log is meant for drift checks, so it should describe real drives only.
- **`/drive/{serial}/explain` now returns all stored features,** so the panel has a starting point without another endpoint.
- **Limit:** each value is edited on its own. Changing a current counter does not change its 7-day, 30-day or day-count features, so the panel can score combinations that no real drive would show. It shows how the model responds, not what would happen to the drive.
- **Observed on `ZHZ42XAP`:** with 4 values changed (the SMART 197 group set to 0) the score went from 0.9904 to 0.9777, still `high`.
- **Checked:** 121 API tests passed; the panel was tried by hand in the browser. The frontend has no automated tests.

## Phase 6: pipeline status view

- `GET /pipeline/status` is read-only. DuckDB counts the risk bands (`GROUP BY`), so the browser does not
  receive every drive (`/fleet/risk` stops at 1000 drives).
- The page `/status` shows the latest scored day, the model version behind its scores, when the warehouse
  file last changed and the number of drives per band.
- Two checks: scores are not older than the newest rows in `features_scoring`, and the loaded model is the
  one that made the scores.
- Limits: the file time shows when the warehouse last changed, not that a whole pipeline run succeeded.
  The checks do not detect drift.
- Tests: `tests/test_status.py` (8 tests); 129 passed on 2026-12-04.

## Phase 6: time machine

- Past scores cover 2026-01-01 to 2026-03-31, in separate tables `features_history` and
  `fleet_scores_history` (built by `build_history.ps1`), so the June tables are not overwritten.
- Why these dates: training used 2025 up to November, so those scores would flatter the model. May 2026 is
  the untouched test month. January to March was used to choose the model, so it is slightly optimistic.
- A drive counts as failed if its first failure is 0 to 30 days after the chosen day, the same rule as the
  label. Checked: 9,668 such drive-days, equal to the validation label count.
- Features match `features_daily` on all 8,556,532 drive-days (0 mismatches).
- Limits: dev sample of three drive models; the 37 reappearing drives are left out; one day is a small
  sample, so the page is not a measure of overall precision.

## Phase 6: loading a new quarter (Q3 2026)

- **Two jobs, not one.** Backblaze publishes in quarterly batches (and the project plan treats each quarter as a replayable stream), so loading data and scoring a day are separate. The quarterly load (silver for whole months, quality checks, gold rebuild, specs) is run by hand; the daily run (next entry) reads gold only.
- `src/ingest/add_url.py` adds a zip that the data page does not link to the manifest by URL; the normal downloader and `to_parquet` then take over. Python connections to the download host timed out twice on 2026-12-05 (once recovered by the downloader's retry) while `curl.exe` worked; the downloader does not resume partial files.
- **Gold now covers 2025-01-01 to 2026-09-30:** `fact_daily_smart` 213,278,634 rows, `fact_failures` 8,030, `dim_drive` 390,298, `dim_model` 86, `dim_date` 638 (about 19 GB). Failures by quarter: 2025 Q1 1,067, Q2 1,061, Q3 1,250, Q4 932; 2026 Q1 1,029, Q2 1,522, Q3 1,169. Quality checks over 638 days: 4 PASS, 2 WARN (2025-05-12 is a partial day; 38 of 8,030 failed drives reappear).
- **Labels, `features_daily` and `excluded_drives` were not rebuilt with Q3.** Training data and splits stay exactly as evaluated and the test month stays untouched. `excluded_drives` was built on data to June (37 drives).
- **Checks after every load:** `quality_checks.py` reads the schema from the first file, so new columns in a later quarter could be missed: compare column names by hand (done for Q3). `build_gold.py` blanks the `dim_model` specs: always run `load_specs.py` after it. Back up the gold file first; the Q3 backup (10.7 GB) was deleted on 2026-12-08 after the app checks passed.

## Phase 6: the daily run

- `src/pipeline/daily.py` treats one date as if it had just arrived: day check, features, scores, replace that date's rows in `features_scoring` and `fleet_scores`, drift and retrain rule, one row in `pipeline_runs`. It reads gold only.
- **Day check** (same 10% tolerance as `quality_checks.py`): rows within 10% of the median of the previous 7 days, failure flag only 0 or 1, no duplicate drives. A failed check stops the run and logs a `failed` row.
- **Features use only information known on the date:** the 120-day lookback of `build_scoring_features.py`, and drives that failed before the date are left out.
- **Safe to repeat:** only the processed date's rows are replaced, and storing scores, drift and the log row is one transaction, so a failure leaves nothing half written. `--dry-run` compares a date with the stored rows (want 0, 0, 0 differences) and writes nothing; it does not compute drift.
- About 20 to 45 seconds per day. Stop the API (and compose) first: DuckDB has one writer.
- **Limits:** assumes the development sample and one model version; a scheduled run is not set up; there is no minimum-filled-features check like `/predict`'s `MIN_FILLED = 20`; `build_scoring_features.py` and `score_fleet.py` with default settings replace `features_scoring` and `fleet_scores` (use `daily.py` for new days); no tests yet for `daily.py`, `drift.py` or `add_url.py`.

## Phase 6: drift report and retrain rule

- **Drift report (`src/pipeline/drift.py`):** PSI of each of the 25 features against `features_history` (January to March 2026, the period the risk bands were set on). Bins come from the reference quantiles, missing values get their own bin. Thresholds 0.1 and 0.25 are conventions, not laws.
- **The rule recommends, it never trains or promotes** (`src/pipeline/retrain.py`, called by `daily.py`). Online learning was not chosen: labels arrive up to 30 days late, positives are rare, gradient boosting is not naturally incremental, and a frozen versioned model is auditable. The loop is drift or performance rule, retrain on a rolling window, compare in MLflow, promote only if it wins; `/feedback` supplies labelled data. Keep May 2026 out of any retraining window.
- **Three signals, each must hold for 7 scored days in a row:** 3 or more features above PSI 0.25 (`smart_9_raw` ignored because it grows as drives age; the three temperature features count as one, so one temperature shift cannot count three times); `high` share above 2 times or below 0.5 times the validation 1.07%; recall of the `high` band below 0.45.
- **Recall uses only what was known on the date:** drive-days scored 59 to 30 days before it, because their 30-day outcome is known by then.
- **Why 0.45:** a one-off check on validation gave `high` recall of 0.539 (January), 0.585 (February) and 0.686 (March), 30-day windows from 0.538 to 0.686, and 0.607 for the whole period (9,668 positive drive-days). 0.45 is below every window.
- **Tables:** `drift_daily` (one row per date, with streaks and the recommendation text) and `drift_features` (PSI per feature per date). 7 tests in `tests/test_retrain.py`.
- **Q3 backfill (2026-07-02 to 2026-09-30):** 91 of 91 days stored, no day-check stops, streaks 0/0/0 on every day, no recommendation. Features over the limit: 0 on 82 days, 1 on 9 (July to September, from the 2nd). `high` share 1.37 to 1.71 times validation, peak 2026-09-11, elevated all quarter, cause unknown. Recall from 30 July: 0.676 first, 0.595 last, range 0.583 to 0.678, drifting down since early August. The `medium` count ranged from 6,492 to 8,568 with daily moves of up to about 1,000, so the rise on 1 July looks ordinary (cause unknown). June has no drift rows; they start on 2026-07-01.
- **Limits:** thresholds rest on three months of validation data; re-running an earlier date does not recompute the streaks of later dates.

## Phase 6: drives with no readings

- **Found:** `ZL005208` ranked 1 (0.9950) on 2026-09-30 with no readings: 0 of 21 SMART values since 2026-09-11 (20 before). It was already `high` (0.71 on 2026-09-08), then 0.99 once blank. Drives with blank temperature and power-on hours: 0 (06-30), 1 (07-31), 2 (08-31), 1 (09-30), all `high` and all in the top 50.
- **Decision: flag, do not hide.** `readings_missing` is added to `/fleet/risk` drives and `/drive/{serial}` (when `temp_c` and `smart_9_raw` are both blank), shown as a badge on the board and a warning on the drive page. Scores and ranks are unchanged. Hiding such drives would remove drives that may really be failing or dead; the flag leaves the call to the operator.
- **Lesson:** the first version of the rule also required SMART 5, 187, 188 and 197 to be blank. It never matched real data although the tests passed, because blank error counters are stored as 0 in the features. Check test rows against real rows.
- **Known limit:** on a day with no readings the error counters are stored as 0, so the model and the drive-page charts see "zero errors"; only `miss_smart_187` records the gap. The drive page info text still says SMART values are shown unchanged, which is not true on blank days. Fixing it means rebuilding the features and retraining.
- **Open:** it is not known whether the blank drives later failed.

## Phase 6: runs and drift on the status page

- `GET /pipeline/runs?limit=` (1 to 100, default 10) reads the last runs from `pipeline_runs`; `GET /pipeline/drift?days=` (1 to 400, default 120) returns the latest day's signals, their limits, the 5 most drifted features and the history from `drift_daily` and `drift_features`. Both answer 503 with a message when the table does not exist yet.
- The status page shows the runs (failed runs in red) and the three signals with their streaks, a banner for a recommendation, two charts (share ratio and recall, limits as dashed lines) and the top 5 drifted features.
- **The limits are copied into `db.DRIFT_LIMITS`** because the API image does not contain the pipeline code. `tests/test_runs_drift.py` reads `retrain.py` and fails if the two differ.
- **Checked by hand on 2026-12-08:** runs 21/09 to 30/09 all `ok`; on 30/09 0 features over, share 1.66 times validation, recall 0.595, no recommendation; the recall line starts on 30/07, as it needs 60 scored days.
- **Known cosmetic issue:** `smart_9_raw` can top the drifted-feature list in red (PSI 1.018 on 30/09) although the rule ignores it; the note under the list says so.
- 13 new tests; 158 passed on 2026-12-08. The frontend still has no automated tests.

## Phase 6: test image and tests for the pipeline code (2026-12-08)

- **Test image:** `run_tests.ps1` used to install pytest and httpx on every run (it failed once when the container had no internet). It now builds `drivewatch-api:test` from `docker/api/Dockerfile.test` (the slim image plus pytest and httpx pinned in `docker/api/requirements-test.txt`, with the versions found at the first build). The build is cached, so a normal run does not download anything. Only the two top-level packages are pinned, not their dependencies.
- **`tests/test_drift.py` (8 tests):** the PSI maths (bins, shares, PSI value, empty bin, a shifted sample against a similar one, NULL handling).
- **`tests/test_daily.py` (14 tests):** the day check (row-count tolerance, bad failure flags, duplicate drives, no rows), the run log and the store step (replaces only that date, safe to repeat). `daily.py` imports `score_fleet`, which pulls in the training code, so the tests register a stand-in module for it; this lets them run in the slim image.
- **Not covered:** `run_day` (the feature SQL and the scoring) and `compare_with_stored`.
- **`tests/test_add_url.py` (5 tests, no network):** run in the Windows venv (`python -m pytest -q`), not in `run_tests.ps1`, because they need the ingest packages. They depend on the file-name pattern in `src/ingest/scraper.py`.
- Still without tests: the frontend.

## Full fleet: why the model was widened to all drive models (2026-12-09)

- **Problem:** version 1 was trained and validated on three development models (about 26% of the fleet), but the daily run scores every drive.
- **Measured:** version 1 on full-fleet validation (30,595,814 drive-days, 30,801 positives, all models): PR-AUC 0.0441, recall 0.517 at 1% false alarms. On the three development models it still gives 0.1908, so the drop comes from the other models. On the 45 drive models with no validation failures (mostly SSD and boot drives) it flagged 11.3% of drive-days as `high`; a model trained on all models flagged 0.3%.
- **Size of the change:** 86 drive models, 159.9M drive-days in the feature period (3.44 times the development sample), 3,781 training failures (development sample 1,102) and 1,029 validation failures (325). About 37 models have any training failure; the top 20 hold about 94% of them.
- **Decision:** train, score and monitor on all drive models. The development-sample tables are kept unchanged; the full-fleet tables get the suffix `_all`, so nothing evaluated earlier was overwritten.

## Full fleet: model-name merge (2026-12-09)

- One drive model appeared under two names: `WUH721816ALE6L4` and `WDC WUH721816ALE6L4`. It was the only such pair found.
- **Decision:** `MODEL_ALIASES` in `src/etl/build_gold.py` maps the short name to `WDC WUH721816ALE6L4` when gold is built. `dim_model` went from 86 to 85 rows; row, drive and failure counts per quarter did not change.
- Gold was backed up first (`data/gold/drivewatch_before_merge.duckdb`).
- **Open:** `reference/model_specs.csv` still uses the old spelling, so `load_specs.py` warns about it.

## Full fleet: labels and features, built in chunks (2026-12-09)

- `build_labels.py` and `build_features.py` got a `--suffix` option. With `_all` they write `labels_h30_all`, `excluded_drives_all` and `features_daily_all`. Labels end on 2026-05-31, as before.
- `labels_h30_all`: 169,312,229 rows, 369,362 drives, 180,669 positives (0.1067%), checks 0/0. `excluded_drives_all`: 38 drives that report again after their first failure (the development rule, now on all models).
- **Chunked build:** 160M rows do not fit in the 8 GB that Docker has. `build_features.py --chunks N` builds the drives in N groups (`hash(serial_number) % N`). Every window is computed per drive, so the result is the same as one build. `--chunks 4` took 4,547 s (about 76 minutes).
- `features_daily_all`: 159,854,891 rows, 368,967 drives, 62 columns, 170,292 positives; row check against the labels and window check passed.
- `train_lgbm.py --chunk-days` (default 10) scores validation in date chunks for the same reason. With all 49 features, chunks of 10 days ran out of memory; 4 days worked.

## Full fleet: variant study (2026-12-10, validation only)

Five variants trained on `features_daily_all` with the version 1 recipe (all positives plus 3% of healthy rows, 200 trees, 15 leaves, min child 500), each with seeds 1 and 2. Training set: 3,028,655 rows, 106,866 positives. Validation is exact (never sampled).

| Variant | PR-AUC (mean of seeds 1 and 2) |
|---|---|
| `base25`: the 25 version 1 features | 0.1334 |
| plus `manufacturer` | 0.1335 |
| minus `smart_9_raw`, `smart_12_raw`, `smart_193_raw` | 0.1338 |
| `mfr_nl`: plus `manufacturer`, minus those three | 0.1388 |
| all 49 features | 0.1348 |

Only `mfr_nl` was clearly above the rest, so `base25` and `mfr_nl` went to the 5-seed run. A per-model look (seed 1) gave pooled PR-AUC 0.1334 against 0.1395 for `mfr_nl`: flat on the three development models (0.1933 against 0.1898), better on the other 31 models with failures (0.1117 against 0.1215), and worse on false alarms for models with no failures (0.3% against 0.9%). About 17 of the 25 largest models improved and 7 got worse. No full-fleet logistic-regression baseline was run.

## Full fleet: 5-seed run and the choice of `base25` (2026-12-10, validation only)

`src/models/final_model_v2.py`, 5 seeds per variant, reports in `reports/final2_<variant>_validation.json`.

| Mean of 5 seeds | `mfr_nl` | `base25` |
|---|---|---|
| PR-AUC | 0.1382 (0.1371 to 0.1395) | 0.1317 (0.1289 to 0.1334) |
| ROC-AUC | 0.864 | 0.892 |
| Recall at 1% / 0.1% false alarms | 0.573 / 0.265 | 0.571 / 0.253 |
| Weekly precision at 20 / 50 / 100 | 0.66 / 0.51 / 0.42 | 0.63 / 0.47 / 0.39 |

Business view (13 weekly decisions, 1,644 distinct drives fail; distinct failing drives caught, mean of 5 seeds): K = 20: `mfr_nl` 104.6, `base25` 93.2; K = 50: 193.0 and 197.8; K = 100: 270.0 and 256.4. Rule `smart_5` + `smart_197`: 31, 60, 106. Random: 0.2, 0.9, 0.9.

- **Decision: `base25`.** The PR-AUC gain of `mfr_nl` is real (the seed ranges do not overlap), but in the business view the gap is 5 to 12 drives out of 1,644, under one point of recall, and `base25` is ahead at 50 picks a week. `base25` keeps the same 25 inputs, so the API, the daily run, the what-if panel and the drift report needed no schema change. `mfr_nl` would have needed a `manufacturer` input everywhere, with category handling that matches training.
- **Seed 1 is the registered model,** the same rule as version 1 (fixed in advance, not picked by score). For `base25` seed 1 happens to be the best of the five (0.1334), so the registered model's validation figure sits at the top of the range.
- Seeds only change LightGBM's randomness, not the fixed 3% training sample, so the seed range understates the real uncertainty.

## Registry version 2 and new risk bands (2026-12-10)

- `data/models/final2_base25_s1.txt` is registered as `drivewatch-risk` **version 2** with alias `production`. `register_model.py` got a `--note` option; the note reads "full fleet (85 models), base25, seed 1; validation only; test not used". Version 1 stays in the registry.
- New bands from full-fleet validation in `reports/risk_bands_v2.json`: `high` >= 0.3464 (1% false-alarm level, recall 0.570, 1.06% of drive-days flagged), `medium` >= 0.0632 (5% level, recall 0.717). The 0.1% level (0.8350, recall 0.254) is recorded for information only. `reports/risk_bands.json` (version 1) is unchanged.
- The two band lines in `DriveInspector.jsx` are still hard-coded (now 0.3464 and 0.0632). Reading them from the API would remove that step.

## Serving version 2 on all drive models (2026-12-11)

- `predict.py`, `daily.py`, `drift.py` and `score_fleet.py` read `risk_bands_v2.json`.
- `daily.py` scores every drive model and leaves out the drives in `excluded_drives_all`.
- `build_scoring_features.py --all-models` uses `excluded_drives_all`, compares its output with `features_daily_all`, accepts `--chunks N`, and leaves out drive-days after a recorded failure (the same rule as `daily.py`).
- `score_fleet.py` writes each 10-day chunk as it goes, because all models do not fit in memory at once, and checks the registry model against `final2_base25_s1.txt`.
- New `src/pipeline/backfill_drift.py` writes drift rows and run-log rows for dates scored in bulk.

## Bulk rebuild instead of a day-by-day replay (2026-12-11)

- **Problem:** a dry run of `daily.py` on 2026-06-30 for all models scored 355,218 drives (1.19% `high`) but took 293 s, because each day rereads 120 days of history. Replaying June to September day by day would take about 10 hours. Its features matched the stored version 1 rows on all 94,810 development-sample drives (0 mismatches).
- **Decision:** rebuild the score tables in bulk (about 30 minutes in all) and keep the daily run for single new days.
- Version 1 tables were renamed, not dropped: `features_scoring_v1`, `fleet_scores_v1`, `features_history_v1`, `fleet_scores_history_v1`, `drift_daily_v1`, `drift_features_v1`, `pipeline_runs_v1`.
- `features_history` / `fleet_scores_history` (January to March 2026, the time machine and the drift reference): 30,595,814 rows, 351,074 drives, **0 mismatches** against `features_daily_all`.
- `features_scoring` / `fleet_scores` (June to September 2026): 43,953,962 rows, 374,691 drives, 122 days. On 2026-09-30: 369,936 drives (low 348,414, medium 16,804, high 4,718).
- Drift backfill, June to September: features over PSI 0.25: 0 on every day except 1 on 24 to 26 June; `high` share 1.07 to 1.22 times validation (version 1 had 1.37 to 1.71 times on Q3); recall of the `high` band (from 30 July) 0.550 to 0.607; no retrain streaks.
- **Not re-derived:** the retrain-rule limits (PSI 0.25 on 3 features, share 2 times or 0.5 times, recall 0.45) are the ones set on the development sample. On full-fleet validation the `high` band's recall is 0.570, so 0.45 has less room than before. Monthly windows on full-fleet validation were not checked.

## Daily run against the bulk tables: the 59-drive gap (2026-12-11)

- `daily.py --dry-run` on 2026-09-30 against the bulk tables: 0 drives on one side only, 1 feature mismatch, 406 score or rank mismatches.
- **Cause:** 59 TOSHIBA MG08ACA16TA drives sent no readings from 2026-05-30 until 2026-09-03 or 04, longer than the daily run's 120-day lookback. For one of them a counter rose during the gap. The bulk build sees the whole history (as training did); the daily run does not. One changed feature value moves that drive's score and the ranks of the drives around it.
- **Decision:** accept the bulk tables and document the limit. A drive that comes back after a gap of more than about 90 days can get slightly different features in the daily run. A longer lookback would make the daily run, already 4 to 5 minutes, slower.

## `MIN_FILLED` 20 to 19 (2026-12-11)

- On all models (43,953,962 drive-days in `features_scoring`): 98.98% have 25 of 25 features, 0.84% have 24, and the lowest is 19 (0.12%).
- Below 20: every drive-day of the boot drive `DELLBOSS VD` (52,292), which never reports temperature or SMART 9, 12 or 193, plus a few hundred hard-drive days without readings (ST24000NM002H 410, ST16000NM001G 86, others under 50).
- **Decision:** `MIN_FILLED = 19`, so `/predict` and the what-if panel accept every drive the pipeline scores. Empty or near-empty requests are still rejected. The tests use `MIN_FILLED` by name, so they did not need changing.

## The one-time test on May 2026 (2026-12-11)

- **Frozen before the run:** registry version 2, bands from `risk_bands_v2.json`, `features_daily_all` for 2026-05-01 to 2026-05-31. `src/models/final_test.py` refuses a second run. Results in `reports/final_test_v2.json` and `.txt`.
- **Data:** 10,899,205 drive-days, 11,348 positives (0.1041%), 354,398 drives, 80 drive models.

| Measure | Validation | Test (May 2026) |
|---|---|---|
| PR-AUC | 0.1334 | 0.1249 |
| ROC-AUC | 0.8914 | 0.8890 |
| Recall at 1% / 0.1% false alarms | 0.570 / 0.254 | 0.576 / 0.251 |
| `high` band (0.3464): recall / false alarms / precision | 0.570 / 1% / - | 0.585 / 1.09% / 5.29% |
| `medium` band (0.0632): recall / false alarms | 0.717 / 5% | 0.689 / 4.58% |
| Weekly precision at 20 / 50 / 100 | 0.64 / 0.49 / 0.40 | 0.55 / 0.47 / 0.41 |
| Rule `smart_5` + `smart_197`: PR-AUC | - | 0.0236 |

- **Business view on May** (5 weekly decisions, 855 distinct failing drives; caught by model / rule / random): K = 20: 44 / 11 / 0.1; K = 50: 89 / 17 / 0.1; K = 100: 146 / 35 / 0.7. Totals cannot be compared with validation's 13 weeks; compare policies within May.
- **Reading:** PR-AUC dropped from 0.1334 to 0.1249, a modest drop for a model chosen on validation. The frozen bands held: false alarms 1.09% and 4.58% against the 1% and 5% they were set for.
- **Per model:** strong on HGST HUH721212ALE600 (PR-AUC 0.622), WUH722222ALE6L4 (0.362), ST12000NM0008 (0.321), ST16000NM001G (0.267) and MG07ACA14TA (0.230). Weak on ST24000NM002H (0.011; `high` recall 0.017 on 991 positives, the third-largest failure source), TOSHIBA MG11ACA24TE (0.002), MG08ACA16TEY (0.019), WDC WUH721816ALE6L0 (0.026) and WDC WUH721816ALE6L4 (0.045). The 50 models with no May failures had 0.37% `high` false alarms.
- **Rule from here on:** May 2026 is used. Nothing may be tuned or chosen on it, and it stays out of any retraining window.
