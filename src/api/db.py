"""Read-only access to the gold DuckDB for the API.

Rules this file follows:
  - The API NEVER writes to the warehouse. It opens the file read-only; the batch scripts do the writing.
  - Every value that comes from a request goes in as a query parameter (the ? marks), never glued into the SQL
    text, so a request cannot change what the query does.
Each function takes a DuckDB cursor and returns plain Python values, which keeps them easy to test.
"""
import datetime as dt
import os

import duckdb

DB_PATH = os.environ.get("DRIVEWATCH_DB", "data/gold/drivewatch.duckdb")


def open_db(path=None):
    return duckdb.connect(path or DB_PATH, read_only=True)


def date_range(cur):
    """(first date, last date) in fleet_scores, or (None, None) when the table is empty."""
    return cur.execute("SELECT MIN(date), MAX(date) FROM fleet_scores").fetchone()


def health_info(cur):
    day, version, rows = cur.execute("SELECT MAX(date), MAX(model_version), COUNT(*) FROM fleet_scores").fetchone()
    if day is None:
        return None
    drives = cur.execute("SELECT COUNT(*) FROM fleet_scores WHERE date = ?", [day]).fetchone()[0]
    return {"model_version": version, "data_date": day, "drives_on_data_date": drives, "score_rows": rows}


def fleet_risk(cur, day, top, model=None):
    """The `top` riskiest drives on one day, riskiest first. rank is the rank across the whole fleet."""
    sql = ("SELECT rank_in_day, serial_number, model, risk_score, risk_band "
           "FROM fleet_scores WHERE date = ?")
    params = [day]
    if model:
        sql += " AND model = ?"
        params.append(model)
    sql += f" ORDER BY rank_in_day LIMIT {int(top)}"  # top is validated as an integer 1..1000 by the API
    return cur.execute(sql, params).fetchall()


def silent_drives(cur, day):
    """Serials scored on `day` whose temperature and power-on hours are both blank (error counters are stored as 0 then)."""
    rows = cur.execute(
        "SELECT serial_number FROM features_scoring WHERE date = ? AND temp_c IS NULL AND smart_9_raw IS NULL", [day]).fetchall()
    return {r[0] for r in rows}


def drive_history(cur, serial):
    """One row per scored day for a drive, with a few SMART values from the same day, oldest first."""
    return cur.execute(
        "SELECT s.date, s.model, s.risk_score, s.risk_band, s.rank_in_day, "
        "       f.smart_5_raw, f.smart_187_raw, f.smart_188_raw, f.smart_197_raw, f.temp_c "
        "FROM fleet_scores s "
        "LEFT JOIN features_scoring f ON f.serial_number = s.serial_number AND f.date = s.date "
        "WHERE s.serial_number = ? ORDER BY s.date",
        [serial],
    ).fetchall()


def latest_features(cur, serial, names):
    """(date, {feature: value}) for the drive's latest scored day, or None if the drive has no features."""
    cols = ", ".join(names)  # names come from the code (predict.FEATURES), never from the request
    row = cur.execute(
        f"SELECT date, {cols} FROM features_scoring WHERE serial_number = ? ORDER BY date DESC LIMIT 1",
        [serial],
    ).fetchone()
    if row is None:
        return None
    return row[0], dict(zip(names, row[1:]))


def pipeline_status(cur):
    """What fleet_scores holds and how fresh it is, or None when the table is empty."""
    first, last, days, rows = cur.execute(
        "SELECT MIN(date), MAX(date), COUNT(DISTINCT date), COUNT(*) FROM fleet_scores").fetchone()
    if last is None:
        return None
    version = cur.execute("SELECT MAX(model_version) FROM fleet_scores WHERE date = ?", [last]).fetchone()[0]
    bands = {"low": 0, "medium": 0, "high": 0}
    counted = cur.execute(
        "SELECT risk_band, COUNT(*) FROM fleet_scores WHERE date = ? GROUP BY risk_band", [last]).fetchall()
    for band, n in counted:
        bands[band] = n
    features_date = cur.execute("SELECT MAX(date) FROM features_scoring").fetchone()[0]
    return {"data_date": last, "first_date": first, "scored_days": days, "score_rows": rows,
            "drives_scored": sum(bands.values()), "bands": bands, "score_model_version": version,
            "features_date": features_date}


def warehouse_modified(path=None):
    """When the warehouse file last changed (UTC), or None if it cannot be read."""
    try:
        stamp = os.path.getmtime(path or DB_PATH)
    except OSError:
        return None
    return dt.datetime.fromtimestamp(stamp, tz=dt.timezone.utc)


HORIZON_DAYS = 30  # the model's label: first failure 0 to 30 days after the scoring date

# fleet_scores_history joined to the failures that happened inside the horizon.
_OUTCOMES = (
    "FROM fleet_scores_history s LEFT JOIN "
    "(SELECT serial_number, MIN(failure_date) AS failure_date FROM fact_failures GROUP BY serial_number) f "
    "ON f.serial_number = s.serial_number "
    f"AND f.failure_date BETWEEN s.date AND s.date + {HORIZON_DAYS} "
)


def history_range(cur):
    """(first date, last date) in fleet_scores_history, or None if the history has not been built."""
    found = cur.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'fleet_scores_history'").fetchone()[0]
    if not found:
        return None
    first, last = cur.execute("SELECT MIN(date), MAX(date) FROM fleet_scores_history").fetchone()
    return None if first is None else (first, last)


def time_machine(cur, day, top):
    """The list as it stood on `day`, plus what happened to those drives afterwards."""
    scored, failures, caught = cur.execute(
        "SELECT COUNT(*), COUNT(f.failure_date), "
        "       COUNT(f.failure_date) FILTER (WHERE s.rank_in_day <= ?) "
        + _OUTCOMES + "WHERE s.date = ?", [top, day]).fetchone()
    rows = cur.execute(
        "SELECT s.rank_in_day, s.serial_number, s.model, s.risk_score, s.risk_band, f.failure_date "
        + _OUTCOMES + "WHERE s.date = ? AND s.rank_in_day <= ? ORDER BY s.rank_in_day", [day, top]).fetchall()
    return scored, failures, caught, rows


# Limits of the retrain rule, as the status page shows them. Keep in step with src/pipeline/retrain.py
# (tests/test_runs_drift.py compares the two).
DRIFT_LIMITS = {"psi": 0.25, "min_features": 3, "share_high": 2.0, "share_low": 0.5, "min_recall": 0.45, "persist": 7}


def table_exists(cur, name):
    """True if the warehouse has a table with this name (the pipeline tables only exist after the first daily run)."""
    return cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?", [name]).fetchone()[0] > 0


def recent_runs(cur, limit):
    """The last `limit` rows of pipeline_runs, newest first; None if the table does not exist."""
    if not table_exists(cur, "pipeline_runs"):
        return None
    return cur.execute(
        "SELECT run_at, date, status, rows_in, drives_scored, high, medium, model_version, seconds, message "
        f"FROM pipeline_runs ORDER BY run_at DESC LIMIT {int(limit)}").fetchall()  # limit is validated by the API


def drift_series(cur, days):
    """The last `days` rows of drift_daily, oldest first; None if the table does not exist."""
    if not table_exists(cur, "drift_daily"):
        return None
    return cur.execute(
        "SELECT date, features_over, high_share, share_ratio, recall, positives, "
        "       input_streak, share_streak, perf_streak, recommendation "
        f"FROM (SELECT * FROM drift_daily ORDER BY date DESC LIMIT {int(days)}) ORDER BY date").fetchall()


def drift_top_features(cur, day, n):
    """The `n` features with the highest PSI on one date, highest first."""
    if not table_exists(cur, "drift_features"):
        return []
    return cur.execute(
        f"SELECT feature, psi FROM drift_features WHERE date = ? ORDER BY psi DESC LIMIT {int(n)}", [day]).fetchall()


# Features the retrain rule ignores (IGNORED in src/pipeline/retrain.py); the status page greys them out.
DRIFT_IGNORED = {"smart_9_raw"}
