# DriveWatch model card (draft)

Status: draft. Metrics, final model and intended-use details are filled in after Phase 4.

## Data

Backblaze Drive Stats, 2025-01-01 to 2026-06-30 (credit: Backblaze). One operator's data centers.

## Known limitations

- **Single fleet.** Results come from one operator's fleet. SMART attributes differ by drive model, so the model will not transfer to another fleet without retraining.
- **Reappearing drives excluded.** 37 drives (0.54% of failed drives) that reappeared after a recorded failure are excluded from training and evaluation, because many of those "failures" look like drives pulled and returned to service (for example firmware updates), not real failures. This uses hindsight and cannot be applied when scoring live, so a live system may see such drives and score them as at-risk.
- **Partial source day.** Backblaze's file for 2025-05-12 is incomplete (about 70k drives missing, 2 failures that day). A few failure events on that day may be missing, and rolling features use date-based windows to avoid distortion.
- **Failure counts differ slightly from Backblaze's reports** (within about 2.5% per quarter); the cause is unexplained.
- **Sudden failures.** Drives that fail with no earlier SMART warning cannot be predicted from SMART data (to be quantified in error analysis).
## Phase 4 update: final model (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) has NOT been used. All figures below are validation figures. Feature selection used the validation period, so they are slightly optimistic.

### Intended use
Rank drives by risk of failing within 30 days, so an operations team with a fixed weekly replacement budget can replace the riskiest drives first. It is a ranking tool, not a guarantee: many failures give no SMART warning.

### Model
- Global LightGBM (one model for all drive models), registered in MLflow as `drivewatch-risk`, version 1, alias `production` (seed 1, chosen in advance, not by validation score).
- 25 features (`reports/selected_features_25.txt`): top 25 by permutation importance after dropping constant and highly correlated columns.
- 200 trees, 15 leaves, min child samples 500, no class weights, no model column.
- Training data: 2025-02-01 to 2025-11-30; all positives plus a 3% deterministic sample of healthy rows (905,329 rows, 32,141 positives).
- Left-censored features (`days_in_data`, `days_since_first_nonzero_*`) are dropped.

### Data
- Backblaze Drive Stats, 2025-01-01 to 2026-06-30.
- Development sample: three drive models (TOSHIBA MG07ACA14TA, ST12000NM0008, TOSHIBA MG08ACA16TA), about 96k drives, 26% of the fleet.
- Label: 1 if the drive's first failure is 0 to 30 days after the scoring date. Rows after failure and rows with an unobserved window are dropped; 37 drives that reappear after failure are excluded.
- Split by time with 30-day gaps. Validation: 2026-01-01 to 2026-03-31 (8,556,532 rows, 9,668 positives, 0.113%), never sampled, so metrics are exact.

### Validation results
| Model | PR-AUC | ROC-AUC | Recall at 1% false alarms |
|---|---|---|---|
| Rule: any smart_5 > 0 | 0.0075 | n/a | n/a |
| Graded rule | 0.0256 | n/a | n/a |
| Logistic regression | 0.1558 | 0.861 | 0.574 |
| LightGBM final (mean of 5 seeds) | 0.188 (0.182 to 0.195) | 0.861 | 0.608 |

Random-guess PR-AUC is 0.113% (the positive rate). Seed noise is about 0.013 peak-to-peak, so differences of 0.01 or less between configurations are ties.

Grouped check (20% of drives held out): LightGBM 0.174 to 0.178 vs logistic regression 0.150.

### Business view (13 weekly decisions, replaced drives leave the pool; 488 distinct drives fail in the validation labels)
| Replacements per week | Model catches | Rule (smart_5 + smart_197) | Random |
|---|---|---|---|
| 20 | 75 (15.4%, precision 28.9%) | 29 | 0.2 |
| 50 | 109 (22.3%, precision 16.8%) | 49 | 0.9 |
| 100 | 126 (25.9%, precision 9.7%) | 77 | 2.1 |

Weekly precision at top K (0.54 / 0.44 / 0.37 for K = 20 / 50 / 100) re-counts drives across weeks and overstates; quote this table instead.

### Known weaknesses
- Roughly three quarters of failures are missed even at 100 replacements per week; sudden failures with no SMART warning are expected.
- Predictability varies by drive model: PR-AUC about 0.29 for ST12000NM0008, 0.18 for MG07ACA14TA, 0.09 for MG08ACA16TA.
- The model relies on lifetime counters (`smart_9_raw`, `smart_12_raw`, `smart_193_raw`) whose effect is not a clear physical signal; they may mark drive cohorts. Two SHAP directions are unexplained (`delta30_smart_197` negative, `n_obs_30` negative).
- Trained and validated on three drive models from one operator's fleet. It will not transfer to other models or fleets without retraining.
- Not yet checked on the full fleet or on the test month.

### Phase 4 gate
Best model beats the baselines on validation (0.188 vs 0.156 logistic regression and 0.026 best rule), it is registered, and this model card is drafted.

## Phase 5 update: serving and data-quality weaknesses (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) is still untouched. Nothing below changes the Phase 4 figures.

### How the model is served
- Fleet scores are computed once a day with the registered model (`models:/drivewatch-risk@production`) and stored in the gold table `fleet_scores`. The API serves that table. Only `POST /predict` scores live, from 25 ready-made features; the rolling and change features need a drive's history and are built by the daily pipeline.
- Risk bands come from validation false-alarm levels: `high` = score >= 0.2907 (1% false-alarm level, recall 0.607), `medium` = score >= 0.0473 (5% level, recall 0.714), `low` below. Raw scores are inflated by the 3% healthy-row sampling used in training, so fixed score cut-offs mean nothing. Operations should act on the ranked list; the band is a label.
- `POST /predict` rejects requests with fewer than 20 of the 25 features filled in. With every feature missing the model still returned a very high score (0.9979), higher than for a real failing drive, so an empty or near-empty request must not be scored.
- Scores exist for June to September 2026, made with the frozen model (see the Phase 6 update). Train/serve consistency was checked on April 2026: the scoring features match the training features exactly with a 120-day lookback. A drive absent for more than 120 days could still differ on its first row back.

### Additional known weaknesses
- **`smart_188_raw` may be unreliable for Seagate drives (hypothesis, not verified fleet-wide).** On one failing drive the value jumped from 0 to 131,074, then 4,295,294,981, then 12,885,360,647, which looks like several small counters packed into one integer. If so, `delta7_smart_188` and `err_days30_smart_188` are not meaningful for these drives.
- **Counter resets (hypothesis, not verified).** On the same drive `smart_5_raw` fell from 60,496 to 896 in one day. The change features assume counters only grow, so a reset makes `delta*_smart_5` hugely negative afterwards. The day-to-day decreases of `smart_5_raw` and `smart_197_raw` have not yet been counted in the dev sample.
- **Mild shift in the high band.** On 2026-06-30, 1.4% of scored drives were in the `high` band against 1.07% on validation. This may be real drift or a changing mix of drives; the Phase 6 drift checks later showed 1.37 to 1.71 times the validation share throughout Q3 2026 (cause unknown).
- **Missing-feature threshold.** The minimum of 20 of 25 features was set from the three development models, where every drive-day had 24 or 25 filled. It must be re-checked when the model is widened to all drive models.
- **Model names are spelled inconsistently across the fleet** (for example `WUH721816ALE6L4` with and without the `WDC ` prefix). They must be normalised before the `model` field is used on the full fleet.
- **Reappearing drives.** Drives that come back after a recorded failure were excluded when training and evaluating. A live system may still score them as at-risk.

### Next evaluation step
Widen from the three development models to all drive models, re-run feature selection and the comparison, re-check the thresholds above, and only then run the test month once. No tuning after seeing it.

## Phase 6 update: monitoring and further weaknesses (validation results only)

Status: the test month (2026-05-01 to 2026-05-31) is still untouched. Nothing below changes the Phase 4 figures.

### Q3 2026 and monitoring
- Q3 2026 (July to September) was added to the warehouse and is scored day by day with the frozen model by the daily run. Labels, training features and the model were not rebuilt with it.
- Each scored day is checked against three signals: input drift (PSI of the 25 features against January to March 2026), the share of drives in the `high` band, and the recall of the `high` band over drive-days scored 59 to 30 days earlier. A recommendation to retrain needs one signal past its limit on 7 scored days in a row. Nothing retrains or promotes a model by itself. The limits rest on only three months of validation data.
- Q3 monitoring figures (91 days): `high` share 1.37 to 1.71 times the validation share (cause unknown); features over the PSI limit on 0 days to 1 feature at most; recall of the `high` band 0.676 on 30 July falling to 0.595 on 30 September (range 0.583 to 0.678), against 0.607 on validation. No signal was past its limit. These are monitoring figures from stored scores and recorded failures, not the final evaluation, and the recall has drifted down since early August.

### Additional known weaknesses
- **Blank error counters are stored as 0.** On a day when a drive reports nothing, `smart_5`, `187`, `188` and `197` are stored as 0 in the features, so the model sees "zero errors"; only `miss_smart_187` records the gap. Example: `ZL005208` sent no readings from 2026-09-11 and ranked first on 2026-09-30 (0.9950). Such drives are flagged `readings_missing` (temperature and power-on hours both blank) in the API and app; scores and ranks are unchanged. It is not known whether these drives later failed. Fixing it means rebuilding the features and retraining.
- **The daily run has no minimum-filled-features check** like `POST /predict` does. Flagged drives are scored, not excluded.
- **The first `POST /feedback` after a long idle took 1.2 s,** above the 500 ms target (cause unknown, not investigated).
- **The daily run and drift report assume the development sample and one model version.**
- **No automated tests for the frontend, `daily.py`, `drift.py` or `add_url.py`.**
