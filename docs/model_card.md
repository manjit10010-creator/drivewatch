# DriveWatch model card

Model: `drivewatch-risk` **version 2** (alias `production`), registered 2026-12-10, tested once on May 2026 on 2026-12-11. The version 1 card (three development drive models) is kept at the end of this file as history.

## Intended use

Rank every drive in the fleet each day by its risk of failing within 30 days, so an operations team with a fixed weekly replacement budget can replace the riskiest drives first. It is a ranking aid, not a guarantee: many drives fail without any warning in their SMART data. Act on the ranked list; the risk band is a label on it.

Not intended for: other operators' fleets or drive models not seen in training (retrain first), warranty or blame decisions, or any use that needs a calibrated probability.

## Data

- Backblaze Drive Stats (credit: Backblaze), one operator's data centers. Warehouse: 2025-01-01 to 2026-09-30.
- All drive models: 85 after merging one name spelt two ways (`WUH721816ALE6L4` into `WDC WUH721816ALE6L4`). SSD and boot models are included; they have no failures in the labels.
- **Label:** 1 if the drive's first failure is 0 to 30 days after the scoring date (the failure day counts). Rows after the failure and rows whose 30-day window is not fully observed are dropped. 38 drives that report again after their first failure are excluded (`excluded_drives_all`).
- **Split by time, with 30-day gaps:**

| Period | Dates | Drive-days | Positives |
|---|---|---|---|
| Train | 2025-02-01 to 2025-11-30 | 3,028,655 (all positives plus 3% of healthy rows) | 106,866 |
| Validation | 2026-01-01 to 2026-03-31 | 30,595,814 (never sampled) | 30,801 (0.1007%) |
| Test (used once) | 2026-05-01 to 2026-05-31 | 10,899,205 (never sampled), 354,398 drives, 80 models | 11,348 (0.1041%) |

## Model

- One global LightGBM model for all drive models, no model or manufacturer column.
- 25 features (`reports/selected_features_25.txt`, the same set as version 1): error-day counters, 7 and 30-day changes, raw SMART values (including 5, 9, 12, 187, 188, 193 and 197), temperature, number of readings in 30 days, and one missingness flag (`miss_smart_187`). Every feature uses only data up to the scoring day.
- 200 trees, 15 leaves, min child samples 500, no class weights. Trained on all positives plus a fixed 3% sample of healthy rows.
- Seed 1, fixed in advance. File `data/models/final2_base25_s1.txt`; the registry model is checked against it before scoring.
- Chosen over `mfr_nl` (manufacturer added, lifetime counters removed), which had higher validation PR-AUC (0.1382 against 0.1317, mean of 5 seeds) but almost the same business result and would have needed a new input everywhere. See `docs/decisions.md`.

## Results

Validation chose the model and the bands, so its figures are slightly optimistic. **The test month is the unbiased figure.**

| Measure | Validation | **Test (May 2026)** |
|---|---|---|
| PR-AUC (random = positive rate, about 0.001) | 0.1334 | **0.1249** |
| ROC-AUC | 0.8914 | **0.8890** |
| Recall at 1% false alarms | 0.570 | **0.576** |
| Recall at 0.1% false alarms | 0.254 | **0.251** |
| Weekly precision at top 20 / 50 / 100 | 0.64 / 0.49 / 0.40 | **0.55 / 0.47 / 0.41** |
| Rule `smart_5` + `smart_197`: PR-AUC | - | 0.0236 |

Across 5 seeds, validation PR-AUC ranged from 0.1289 to 0.1334 (mean 0.1317); seed 1 is the top of that range. Seeds only change LightGBM's randomness, not the training sample, so this range understates the real uncertainty.

### Business view

Every 7 days the K riskiest drives not yet replaced are replaced; a failing drive counts as caught if it was picked on a day when it fails within 30 days. Precision here is distinct failing drives caught divided by drives picked (weeks times K).

| Picks per week | May: caught of 855 (recall, precision) | May: rule `smart_5` + `smart_197` | May: random |
|---|---|---|---|
| 20 | 44 (5.1%, 44.0%) | 11 | 0.1 |
| 50 | 89 (10.4%, 35.6%) | 17 | 0.1 |
| 100 | 146 (17.1%, 29.2%) | 35 | 0.7 |

May has only 5 weekly decisions; validation had 13 (1,644 failing drives; mean of 5 seeds caught 93.2, 197.8 and 256.4 at K = 20, 50 and 100). Compare policies within one period, not totals across periods. The weekly precision in the results table re-counts the same failing drive in consecutive weeks, so it is higher than the distinct-drive precision; quote this table to operations.

### By drive model (test month)

- **Strong:** HGST HUH721212ALE600 (PR-AUC 0.622, `high` recall 0.805), WUH722222ALE6L4 (0.362, 0.686), ST12000NM0008 (0.321, 0.805), ST16000NM001G (0.267, 0.727), TOSHIBA MG07ACA14TA (0.230, 0.714).
- **Weak:** ST24000NM002H (0.011; `high` recall 0.017 on 991 positives, the third-largest source of failures), TOSHIBA MG11ACA24TE (0.002), TOSHIBA MG08ACA16TEY (0.019), WDC WUH721816ALE6L0 (0.026), WDC WUH721816ALE6L4 (0.045).
- **False alarms follow real failure rates:** HGST HUH721212ALN604 and ST14000NM0138 had about 4.6% and 4.7% of drive-days in the `high` band without failing within 30 days; both models also fail often. The 50 models with no failures in May had 0.37%.

## Risk bands

Set on validation false-alarm levels, stored in `reports/risk_bands_v2.json`, frozen before the test:

| Band | Score | Set at | Validation recall | Test recall, false alarms |
|---|---|---|---|---|
| `high` | >= 0.3464 | 1% false alarms | 0.570 | 0.585, 1.09% (precision 5.29%) |
| `medium` | >= 0.0632 | 5% false alarms | 0.717 | 0.689, 4.58% |
| `low` | below 0.0632 | | | |

Raw scores are not probabilities: training on 3% of healthy rows inflates them. A drive-day in `high` has about a 1 in 19 chance (test precision 5.29%) of failing within 30 days, roughly 50 times the base rate. The bands are labels on the ranked list.

## How it is served

- Scores are precomputed: the daily run (`src/pipeline/daily.py`) scores every drive model for one date and stores the result in `fleet_scores`; ranges are rebuilt in bulk. `POST /predict` and `POST /whatif` score 25 ready-made features live and need at least 19 of them (`MIN_FILLED`).
- Each scored day is checked for input drift (PSI against January to March 2026), `high` share and `high` recall. Nothing retrains by itself. June to September 2026 with version 2: `high` share 1.07 to 1.22 times validation, recall 0.550 to 0.607, no retrain signal.

## Known limitations

- **Single fleet.** One operator's data centers. SMART attributes differ by vendor and model, so results will not transfer to another fleet without retraining.
- **Sudden failures.** Many drives fail with no warning in the SMART values the model reads. ST24000NM002H is the clearest case: 991 positive drive-days in May and almost none caught.
- **Blank error counters are stored as 0.** On a day a drive reports nothing, SMART 5, 187, 188 and 197 become 0 in the features, so the model sees "zero errors"; only `miss_smart_187` records the gap. The API flags such drives (`readings_missing`); scores are unchanged. Fixing it means rebuilding the features and retraining.
- **Lifetime counters** (`smart_9_raw` power-on hours, `smart_12_raw` power cycles, `smart_193_raw` load cycles) carry weight without a clear physical failure signal, and their meaning depends on the vendor. They may mark drive cohorts.
- **Daily lookback.** The daily run reads 120 days of history. A drive that comes back after a longer gap can get different features than training would give it: 59 TOSHIBA MG08ACA16TA drives did so on 2026-09-30.
- **Boot drives with 19 features.** `DELLBOSS VD` never reports temperature or SMART 9, 12 and 193, so every one of its drive-days has 19 of 25 features. It has no failures in the labels, so its scores are not checked against outcomes.
- **Validation chose the model,** the features (on the development sample), the variant and the bands. Only the test month is unbiased, and it is one month.
- **Seed spread understates uncertainty** (see Results).
- **Reappearing drives excluded.** 38 drives that report again after a recorded failure (often pulled and returned, for example for firmware updates) are left out of training and evaluation. This uses hindsight; a live system may still score them as at risk.
- **Retrain-rule limits** were set on development-sample validation and not re-derived for version 2 (full-fleet validation `high` recall is 0.570 against the 0.45 limit).
- **Possible counter problems on Seagate drives (hypotheses, not verified):** `smart_188_raw` may pack several counters into one number, and `smart_5_raw` was seen to fall sharply in a day, which the change features do not expect.
- **Source data:** Backblaze's file for 2025-05-12 is incomplete, and failure counts differ from Backblaze's quarterly reports by up to about 2.5% (cause unknown).
- **No full-fleet logistic-regression baseline** was run; the rule baseline is the comparison on the test month.

---

## History: version 1 (development sample)

The sections below are the version 1 card as it was written during Phases 4 to 6, kept unchanged except for heading levels. Version 1 was trained on three drive models; it is superseded by version 2 above, and its "still to do" items were done there (full fleet, `MIN_FILLED`, model names, test month).

### Data

Backblaze Drive Stats, 2025-01-01 to 2026-06-30 (credit: Backblaze). One operator's data centers.

### Known limitations

- **Single fleet.** Results come from one operator's fleet. SMART attributes differ by drive model, so the model will not transfer to another fleet without retraining.
- **Reappearing drives excluded.** 37 drives (0.54% of failed drives) that reappeared after a recorded failure are excluded from training and evaluation, because many of those "failures" look like drives pulled and returned to service (for example firmware updates), not real failures. This uses hindsight and cannot be applied when scoring live, so a live system may see such drives and score them as at-risk.
- **Partial source day.** Backblaze's file for 2025-05-12 is incomplete (about 70k drives missing, 2 failures that day). A few failure events on that day may be missing, and rolling features use date-based windows to avoid distortion.
- **Failure counts differ slightly from Backblaze's reports** (within about 2.5% per quarter); the cause is unexplained.
- **Sudden failures.** Drives that fail with no earlier SMART warning cannot be predicted from SMART data (to be quantified in error analysis).
### Phase 4 update: final model (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) has NOT been used. All figures below are validation figures. Feature selection used the validation period, so they are slightly optimistic.

#### Intended use
Rank drives by risk of failing within 30 days, so an operations team with a fixed weekly replacement budget can replace the riskiest drives first. It is a ranking tool, not a guarantee: many failures give no SMART warning.

#### Model
- Global LightGBM (one model for all drive models), registered in MLflow as `drivewatch-risk`, version 1, alias `production` (seed 1, chosen in advance, not by validation score).
- 25 features (`reports/selected_features_25.txt`): top 25 by permutation importance after dropping constant and highly correlated columns.
- 200 trees, 15 leaves, min child samples 500, no class weights, no model column.
- Training data: 2025-02-01 to 2025-11-30; all positives plus a 3% deterministic sample of healthy rows (905,329 rows, 32,141 positives).
- Left-censored features (`days_in_data`, `days_since_first_nonzero_*`) are dropped.

#### Data
- Backblaze Drive Stats, 2025-01-01 to 2026-06-30.
- Development sample: three drive models (TOSHIBA MG07ACA14TA, ST12000NM0008, TOSHIBA MG08ACA16TA), about 96k drives, 26% of the fleet.
- Label: 1 if the drive's first failure is 0 to 30 days after the scoring date. Rows after failure and rows with an unobserved window are dropped; 37 drives that reappear after failure are excluded.
- Split by time with 30-day gaps. Validation: 2026-01-01 to 2026-03-31 (8,556,532 rows, 9,668 positives, 0.113%), never sampled, so metrics are exact.

#### Validation results
| Model | PR-AUC | ROC-AUC | Recall at 1% false alarms |
|---|---|---|---|
| Rule: any smart_5 > 0 | 0.0075 | n/a | n/a |
| Graded rule | 0.0256 | n/a | n/a |
| Logistic regression | 0.1558 | 0.861 | 0.574 |
| LightGBM final (mean of 5 seeds) | 0.188 (0.182 to 0.195) | 0.861 | 0.608 |

Random-guess PR-AUC is 0.113% (the positive rate). Seed noise is about 0.013 peak-to-peak, so differences of 0.01 or less between configurations are ties.

Grouped check (20% of drives held out): LightGBM 0.174 to 0.178 vs logistic regression 0.150.

#### Business view (13 weekly decisions, replaced drives leave the pool; 488 distinct drives fail in the validation labels)
| Replacements per week | Model catches | Rule (smart_5 + smart_197) | Random |
|---|---|---|---|
| 20 | 75 (15.4%, precision 28.9%) | 29 | 0.2 |
| 50 | 109 (22.3%, precision 16.8%) | 49 | 0.9 |
| 100 | 126 (25.9%, precision 9.7%) | 77 | 2.1 |

Weekly precision at top K (0.54 / 0.44 / 0.37 for K = 20 / 50 / 100) re-counts drives across weeks and overstates; quote this table instead.

#### Known weaknesses
- Roughly three quarters of failures are missed even at 100 replacements per week; sudden failures with no SMART warning are expected.
- Predictability varies by drive model: PR-AUC about 0.29 for ST12000NM0008, 0.18 for MG07ACA14TA, 0.09 for MG08ACA16TA.
- The model relies on lifetime counters (`smart_9_raw`, `smart_12_raw`, `smart_193_raw`) whose effect is not a clear physical signal; they may mark drive cohorts. Two SHAP directions are unexplained (`delta30_smart_197` negative, `n_obs_30` negative).
- Trained and validated on three drive models from one operator's fleet. It will not transfer to other models or fleets without retraining.
- Not yet checked on the full fleet or on the test month.

#### Phase 4 gate
Best model beats the baselines on validation (0.188 vs 0.156 logistic regression and 0.026 best rule), it is registered, and this model card is drafted.

### Phase 5 update: serving and data-quality weaknesses (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) is still untouched. Nothing below changes the Phase 4 figures.

#### How the model is served
- Fleet scores are computed once a day with the registered model (`models:/drivewatch-risk@production`) and stored in the gold table `fleet_scores`. The API serves that table. Only `POST /predict` scores live, from 25 ready-made features; the rolling and change features need a drive's history and are built by the daily pipeline.
- Risk bands come from validation false-alarm levels: `high` = score >= 0.2907 (1% false-alarm level, recall 0.607), `medium` = score >= 0.0473 (5% level, recall 0.714), `low` below. Raw scores are inflated by the 3% healthy-row sampling used in training, so fixed score cut-offs mean nothing. Operations should act on the ranked list; the band is a label.
- `POST /predict` rejects requests with fewer than 20 of the 25 features filled in. With every feature missing the model still returned a very high score (0.9979), higher than for a real failing drive, so an empty or near-empty request must not be scored.
- Scores exist for June to September 2026, made with the frozen model (see the Phase 6 update). Train/serve consistency was checked on April 2026: the scoring features match the training features exactly with a 120-day lookback. A drive absent for more than 120 days could still differ on its first row back.

#### Additional known weaknesses
- **`smart_188_raw` may be unreliable for Seagate drives (hypothesis, not verified fleet-wide).** On one failing drive the value jumped from 0 to 131,074, then 4,295,294,981, then 12,885,360,647, which looks like several small counters packed into one integer. If so, `delta7_smart_188` and `err_days30_smart_188` are not meaningful for these drives.
- **Counter resets (hypothesis, not verified).** On the same drive `smart_5_raw` fell from 60,496 to 896 in one day. The change features assume counters only grow, so a reset makes `delta*_smart_5` hugely negative afterwards. The day-to-day decreases of `smart_5_raw` and `smart_197_raw` have not yet been counted in the dev sample.
- **Mild shift in the high band.** On 2026-06-30, 1.4% of scored drives were in the `high` band against 1.07% on validation. This may be real drift or a changing mix of drives; the Phase 6 drift checks later showed 1.37 to 1.71 times the validation share throughout Q3 2026 (cause unknown).
- **Missing-feature threshold.** The minimum of 20 of 25 features was set from the three development models, where every drive-day had 24 or 25 filled. It must be re-checked when the model is widened to all drive models.
- **Model names are spelled inconsistently across the fleet** (for example `WUH721816ALE6L4` with and without the `WDC ` prefix). They must be normalised before the `model` field is used on the full fleet.
- **Reappearing drives.** Drives that come back after a recorded failure were excluded when training and evaluating. A live system may still score them as at-risk.

#### Next evaluation step
Widen from the three development models to all drive models, re-run feature selection and the comparison, re-check the thresholds above, and only then run the test month once. No tuning after seeing it.

### Phase 6 update: monitoring and further weaknesses (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) is still untouched. Nothing below changes the Phase 4 figures.

#### Q3 2026 and monitoring
- Q3 2026 (July to September) was added to the warehouse and is scored day by day with the frozen model by the daily run. Labels, training features and the model were not rebuilt with it.
- Each scored day is checked against three signals: input drift (PSI of the 25 features against January to March 2026), the share of drives in the `high` band, and the recall of the `high` band over drive-days scored 59 to 30 days earlier. A recommendation to retrain needs one signal past its limit on 7 scored days in a row. Nothing retrains or promotes a model by itself. The limits rest on only three months of validation data.
- Q3 monitoring figures (91 days): `high` share 1.37 to 1.71 times the validation share (cause unknown); features over the PSI limit on 0 days to 1 feature at most; recall of the `high` band 0.676 on 30 July falling to 0.595 on 30 September (range 0.583 to 0.678), against 0.607 on validation. No signal was past its limit. These are monitoring figures from stored scores and recorded failures, not the final evaluation, and the recall has drifted down since early August.

#### Additional known weaknesses
- **Blank error counters are stored as 0.** On a day when a drive reports nothing, `smart_5`, `187`, `188` and `197` are stored as 0 in the features, so the model sees "zero errors"; only `miss_smart_187` records the gap. Example: `ZL005208` sent no readings from 2026-09-11 and ranked first on 2026-09-30 (0.9950). Such drives are flagged `readings_missing` (temperature and power-on hours both blank) in the API and app; scores and ranks are unchanged. It is not known whether these drives later failed. Fixing it means rebuilding the features and retraining.
- **The daily run has no minimum-filled-features check** like `POST /predict` does. Flagged drives are scored, not excluded.
- **The first `POST /feedback` after a long idle took 1.2 s,** above the 500 ms target (cause unknown, not investigated).
- **The daily run and drift report assume the development sample and one model version.**
- **No automated tests for the frontend, `daily.py`, `drift.py` or `add_url.py`.**
