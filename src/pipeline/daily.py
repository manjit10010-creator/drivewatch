"""Daily run: treat one date of data as if it had just arrived.

Steps for each date: check the day -> build its features -> score it -> replace that date's rows in
features_scoring and fleet_scores -> add a row to pipeline_runs. Other dates are never touched, so
running a date twice is safe. It reads gold only; loading a new quarter is a separate job.

Run from the repo root, inside the drivewatch-ml Docker image (stop the API first):
    python src/pipeline/daily.py --date 2026-06-30 --dry-run     (compare with stored rows, write nothing)
    python src/pipeline/daily.py --date 2026-07-01
    python src/pipeline/daily.py --date 2026-07-02 --end 2026-07-07
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

import duckdb

SRC = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SRC / "features"), str(SRC / "models")]

from build_features import COUNTERS, DB_PATH, DEV_MODELS, TMP_DIR
from build_scoring_features import WINDOWS, base_columns, feature_expressions, read_feature_names
from retrain import check_day_drift, describe, ensure_tables, load_reference
from score_fleet import assign_band, load_production_model, predict

FEATURES_FILE = "reports/selected_features_25.txt"
BANDS_FILE = "reports/risk_bands.json"
LOOKBACK = 120               # same history length as build_scoring_features.py
DAY_COUNT_TOLERANCE = 0.10   # same rule as quality_checks.py


def check_day(con, day):
    """(rows on this day, list of problems). An empty list means the day can be used."""
    n, bad_flags, dupes = con.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE failure IS NULL OR failure NOT IN (0, 1)), "
        "COUNT(*) - COUNT(DISTINCT serial_number) FROM fact_daily_smart WHERE date = ?", [day]).fetchone()
    if n == 0:
        return 0, ["no rows for this date (load its quarter first)"]
    problems = []
    if bad_flags:
        problems.append(f"{bad_flags} bad failure flags")
    if dupes:
        problems.append(f"{dupes} duplicate drives")
    before = [r[0] for r in con.execute(
        "SELECT COUNT(*) FROM fact_daily_smart WHERE date >= ? AND date < ? GROUP BY date",
        [day - dt.timedelta(days=7), day]).fetchall()]
    if before:
        median = statistics.median(before)
        if abs(n - median) / median > DAY_COUNT_TOLERANCE:
            problems.append(f"{n:,} rows against a 7-day median of {int(median):,}")
    return n, problems


def build_day_features(con, day, names):
    """Create temp table day_features with the model's features for one date."""
    exprs = feature_expressions()
    models = ", ".join(f"'{m}'" for m in DEV_MODELS)
    # Only information known on `day` is used to leave drives out: a failure BEFORE this date.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE base AS
        SELECT CAST(date AS DATE) AS date,
               CAST(date AS DATE) - DATE '2000-01-01' AS day_num,
               serial_number, model, {", ".join(base_columns())}
        FROM fact_daily_smart
        WHERE model IN ({models})
          AND date >= DATE '{day}' - {LOOKBACK} AND date <= DATE '{day}'
          AND serial_number NOT IN (SELECT serial_number FROM excluded_drives)
          AND serial_number NOT IN
              (SELECT serial_number FROM fact_failures WHERE failure_date < DATE '{day}')
    """)
    inc = ", ".join(f"CASE WHEN c{n} > LAG(c{n}) OVER o THEN 1 ELSE 0 END AS inc{n}" for n in COUNTERS)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE step AS
        SELECT *, {inc} FROM base
        WINDOW o AS (PARTITION BY serial_number ORDER BY day_num)
    """)
    select_list = ", ".join(f"{exprs[n]} AS {n}" for n in names)
    used = [w for w in WINDOWS if re.search(rf"OVER {w}\b", select_list)]
    windows = "WINDOW " + ", ".join(f"{w} AS ({WINDOWS[w]})" for w in used) if used else ""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE day_features AS
        WITH f AS (SELECT date, serial_number, model, {select_list} FROM step {windows})
        SELECT * FROM f WHERE date = DATE '{day}'
    """)


def score_day(con, booster, version, bands, names):
    """Create temp table day_scores (same columns as fleet_scores) from day_features."""
    df = con.execute("SELECT * FROM day_features").df()
    scores = predict(booster, df, names)
    out = df[["date", "serial_number", "model"]].copy()
    out["model_version"] = version
    out["risk_score"] = scores.astype("float32")
    out["risk_band"] = assign_band(scores, bands)
    con.register("scores_df", out)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE day_scores AS
        SELECT CAST(date AS DATE) AS date, serial_number, model, model_version, risk_score, risk_band,
               CAST(row_number() OVER (ORDER BY risk_score DESC, serial_number) AS INTEGER) AS rank_in_day
        FROM scores_df
    """)
    con.unregister("scores_df")


def compare_with_stored(con, day, names):
    """Count differences between today's temp tables and the rows already stored for this date."""
    differs = " OR ".join(
        f"(a.{c} IS NULL) <> (b.{c} IS NULL) OR abs(a.{c} - b.{c}) > 0.001" for c in names)
    stored, missing, features = con.execute(f"""
        SELECT COUNT(b.serial_number),
               COUNT(*) FILTER (WHERE a.serial_number IS NULL OR b.serial_number IS NULL),
               COUNT(*) FILTER (WHERE a.serial_number IS NOT NULL AND b.serial_number IS NOT NULL
                                AND ({differs}))
        FROM day_features a FULL OUTER JOIN
             (SELECT * FROM features_scoring WHERE date = DATE '{day}') b
             ON a.serial_number = b.serial_number
    """).fetchone()
    scores = con.execute(f"""
        SELECT COUNT(*) FILTER (WHERE abs(a.risk_score - b.risk_score) > 0.000001
                                OR a.risk_band <> b.risk_band OR a.rank_in_day <> b.rank_in_day)
        FROM day_scores a JOIN
             (SELECT * FROM fleet_scores WHERE date = DATE '{day}') b USING (serial_number)
    """).fetchone()[0]
    return stored, missing, features, scores


def ensure_log(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            run_at TIMESTAMP, date DATE, status VARCHAR, rows_in BIGINT, drives_scored BIGINT,
            high BIGINT, medium BIGINT, model_version INTEGER, seconds DOUBLE, message VARCHAR)
    """)


def log_run(con, day, status, rows_in, scored, high, medium, version, seconds, message):
    con.execute("INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [dt.datetime.now(dt.timezone.utc).replace(tzinfo=None), day, status, rows_in, scored,
                 high, medium, version, seconds, message])


def store_day(con, day):
    """Replace this date's rows in both tables. The caller wraps this in a transaction."""
    for table, source in (("features_scoring", "day_features"), ("fleet_scores", "day_scores")):
        con.execute(f"DELETE FROM {table} WHERE date = ?", [day])
        con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM {source}")


def run_day(con, day, booster, version, bands, names, dry_run, reference, usual_high):
    """Run one date. Returns False if the run must stop."""
    t0 = time.time()
    rows_in, problems = check_day(con, day)
    if problems:
        message = "; ".join(problems)
        print(f"{day}  STOPPED by day check: {message}")
        if not dry_run:
            log_run(con, day, "failed", rows_in, 0, 0, 0, version, time.time() - t0, message)
        return False

    build_day_features(con, day, names)
    score_day(con, booster, version, bands, names)
    scored, high, medium = con.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE risk_band = 'high'), "
        "COUNT(*) FILTER (WHERE risk_band = 'medium') FROM day_scores").fetchone()
    if scored == 0:
        print(f"{day}  STOPPED: no drives to score")
        if not dry_run:
            log_run(con, day, "failed", rows_in, 0, 0, 0, version, time.time() - t0, "no drives to score")
        return False

    summary = (f"{day}  rows in {rows_in:,}  scored {scored:,}  high {high:,} ({high / scored:.2%})  "
               f"medium {medium:,}")
    if dry_run:
        print(summary + f"  ({time.time() - t0:.0f}s)")
        stored, missing, features, scores = compare_with_stored(con, day, names)
        if stored == 0:
            print("DRY RUN: nothing stored for this date, so there is nothing to compare. Nothing written.")
            return True
        print(f"DRY RUN against {stored:,} stored rows: drives on one side only = {missing}, "
              f"feature mismatches = {features}, score mismatches = {scores} (want 0, 0, 0). Nothing written.")
        return missing == 0 and features == 0 and scores == 0

    con.execute("BEGIN TRANSACTION")
    try:
        store_day(con, day)
        drift = check_day_drift(con, day, reference, usual_high)
        log_run(con, day, "ok", rows_in, scored, high, medium, version, time.time() - t0, "")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    print(summary + f"  stored ({time.time() - t0:.0f}s)")
    print(describe(drift))
    return True


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--date", required=True, type=dt.date.fromisoformat, help="date to process")
    p.add_argument("--end", type=dt.date.fromisoformat, help="also process every date up to this one")
    p.add_argument("--dry-run", action="store_true", help="compare with stored rows, write nothing")
    return p.parse_args()


def main():
    args = parse_args()
    end = args.end or args.date
    if end < args.date:
        raise SystemExit("--end is before --date")

    names = read_feature_names(FEATURES_FILE)
    booster, version = load_production_model()
    if booster.feature_name() != names:
        raise SystemExit(f"Model features differ from {FEATURES_FILE}; stopping.")
    with open(BANDS_FILE) as fh:
        risk = json.load(fh)
    bands = risk["thresholds"]
    usual_high = risk["stats"]["high"]["share_flagged"]

    os.makedirs(TMP_DIR, exist_ok=True)
    con = duckdb.connect(DB_PATH)
    con.execute("SET memory_limit='6GB'")
    con.execute("SET threads=8")
    con.execute(f"SET temp_directory='{TMP_DIR}'")
    reference = None
    if not args.dry_run:
        ensure_log(con)
        ensure_tables(con)
        reference = load_reference(con, names)

    day, ok = args.date, True
    while ok and day <= end:
        ok = run_day(con, day, booster, version, bands, names, args.dry_run, reference, usual_high)
        day += dt.timedelta(days=1)
    con.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
