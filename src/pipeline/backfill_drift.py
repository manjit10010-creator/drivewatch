"""Drift rows and run log for dates that were scored in bulk (build_scoring_features.py + score_fleet.py).

daily.py builds, scores and checks one date at a time, which takes about 5 minutes per date for all drive
models. To refill months at once, the features and scores are built in bulk instead; this script then
does the rest of what daily.py does for each date, in date order (the drift streaks carry over):
drift_daily and drift_features (retrain.py rules) and one 'ok' row per date in pipeline_runs.

Run from the repo root, inside the drivewatch-ml Docker image, with the app stopped:
    python src/pipeline/backfill_drift.py --start 2026-06-01 --end 2026-09-30
"""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import duckdb

SRC = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SRC / "features"), str(SRC / "models"), str(SRC / "pipeline")]

from build_features import DB_PATH, TMP_DIR
from build_scoring_features import read_feature_names
from daily import BANDS_FILE, FEATURES_FILE, ensure_log, log_run
from retrain import check_day_drift, describe, ensure_tables, load_reference

MESSAGE = "backfill: bulk features and scores (build_scoring_features.py, score_fleet.py)"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--start", required=True, type=dt.date.fromisoformat)
    p.add_argument("--end", required=True, type=dt.date.fromisoformat)
    args = p.parse_args()
    t_all = time.time()

    names = read_feature_names(FEATURES_FILE)
    with open(BANDS_FILE) as fh:
        usual_high = json.load(fh)["stats"]["high"]["share_flagged"]

    con = duckdb.connect(DB_PATH)
    con.execute("SET memory_limit='6GB'")
    con.execute("SET threads=8")
    con.execute(f"SET temp_directory='{TMP_DIR}'")
    ensure_log(con)
    ensure_tables(con)
    print("Loading the drift reference (features_history)...")
    reference = load_reference(con, names)
    print(f"    done ({time.time() - t_all:.0f}s)")

    days = [r[0] for r in con.execute(
        "SELECT DISTINCT date FROM fleet_scores WHERE date BETWEEN ? AND ? ORDER BY date",
        [args.start, args.end]).fetchall()]
    if not days:
        raise SystemExit("No scored dates in that range; run score_fleet.py first.")
    print(f"{len(days)} scored dates from {days[0]} to {days[-1]}")

    for day in days:
        t0 = time.time()
        scored, high, medium, version = con.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE risk_band = 'high'), "
            "COUNT(*) FILTER (WHERE risk_band = 'medium'), MAX(model_version) "
            "FROM fleet_scores WHERE date = ?", [day]).fetchone()
        rows_in = con.execute("SELECT COUNT(*) FROM fact_daily_smart WHERE date = ?", [day]).fetchone()[0]
        con.execute("BEGIN TRANSACTION")
        try:
            drift = check_day_drift(con, day, reference, usual_high)
            con.execute("DELETE FROM pipeline_runs WHERE date = ?", [day])
            log_run(con, day, "ok", rows_in, scored, high, medium, version, time.time() - t0, MESSAGE)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        print(f"{day}  scored {scored:,}  high {high:,} ({high / scored:.2%})  medium {medium:,}  "
              f"({time.time() - t0:.0f}s)")
        print(describe(drift))

    con.close()
    print(f"Done in {time.time() - t_all:.0f}s")


if __name__ == "__main__":
    main()
