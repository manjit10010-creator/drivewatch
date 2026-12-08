"""Tests for the parts of the daily run that need only DuckDB: the day check, the run log and the store step.

daily.py imports score_fleet, which pulls in the training code and MLflow, so a stand-in module is registered
first. run_day itself (the feature SQL and the scoring) is not covered here.
"""
import datetime as dt
import sys
import types
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "pipeline"))

_stand_in = types.ModuleType("score_fleet")
_stand_in.assign_band = _stand_in.load_production_model = _stand_in.predict = None
sys.modules.setdefault("score_fleet", _stand_in)

import daily  # noqa: E402

DAY = dt.date(2026, 7, 8)


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("CREATE TABLE fact_daily_smart (date DATE, serial_number VARCHAR, failure INTEGER)")
    yield c
    c.close()


def fill(c, day, n):
    c.execute(f"INSERT INTO fact_daily_smart SELECT DATE '{day}', 's' || i, 0 FROM range({n}) t(i)")


def fill_week(c, n=100):
    for back in range(1, 8):
        fill(c, DAY - dt.timedelta(days=back), n)


# ---------- check_day ----------

def test_a_normal_day_passes(con):
    fill_week(con)
    fill(con, DAY, 100)
    assert daily.check_day(con, DAY) == (100, [])


def test_a_day_with_no_rows_is_refused(con):
    fill_week(con)
    rows, problems = daily.check_day(con, DAY)
    assert rows == 0
    assert "no rows" in problems[0]


@pytest.mark.parametrize("bad", ["2", "NULL"])
def test_bad_failure_flags_are_refused(con, bad):
    fill_week(con)
    fill(con, DAY, 100)
    con.execute(f"UPDATE fact_daily_smart SET failure = {bad} WHERE date = DATE '{DAY}' AND serial_number = 's0'")
    _, problems = daily.check_day(con, DAY)
    assert "1 bad failure flags" in problems


def test_duplicate_drives_are_refused(con):
    fill_week(con)
    fill(con, DAY, 100)
    con.execute(f"INSERT INTO fact_daily_smart VALUES (DATE '{DAY}', 's0', 0)")
    _, problems = daily.check_day(con, DAY)
    assert "1 duplicate drives" in problems


@pytest.mark.parametrize("rows, passes", [(110, True), (90, True), (111, False), (89, False)])
def test_row_count_must_be_within_ten_percent_of_the_median(con, rows, passes):
    fill_week(con, 100)
    fill(con, DAY, rows)
    _, problems = daily.check_day(con, DAY)
    assert (problems == []) is passes
    if not passes:
        assert "7-day median of 100" in problems[0]


def test_the_first_days_have_no_median_to_compare_with(con):
    fill(con, DAY, 100)
    assert daily.check_day(con, DAY) == (100, [])


# ---------- run log ----------

def test_log_run_writes_one_row(con):
    daily.ensure_log(con)
    daily.log_run(con, DAY, "failed", 500, 0, 0, 0, 1, 2.2, "too few rows")
    row = con.execute(
        "SELECT date, status, rows_in, drives_scored, model_version, seconds, message, run_at FROM pipeline_runs"
    ).fetchone()
    assert row[:7] == (DAY, "failed", 500, 0, 1, 2.2, "too few rows")
    assert row[7] is not None


def test_ensure_log_can_run_twice(con):
    daily.ensure_log(con)
    daily.ensure_log(con)
    assert con.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0] == 0


# ---------- store_day ----------

@pytest.fixture
def stored(con):
    con.execute("CREATE TABLE features_scoring (date DATE, serial_number VARCHAR, x DOUBLE)")
    con.execute("CREATE TABLE fleet_scores (date DATE, serial_number VARCHAR, risk_score DOUBLE)")
    con.execute("INSERT INTO features_scoring VALUES ('2026-07-01', 'a', 1), ('2026-07-01', 'b', 2), "
                "('2026-07-02', 'a', 99)")
    con.execute("INSERT INTO fleet_scores VALUES ('2026-07-01', 'a', 0.1), ('2026-07-01', 'b', 0.2), "
                "('2026-07-02', 'a', 0.9)")
    # columns in a different order from the stored tables: the insert goes by name
    con.execute("CREATE TEMP TABLE day_features (serial_number VARCHAR, x DOUBLE, date DATE)")
    con.execute("CREATE TEMP TABLE day_scores (risk_score DOUBLE, serial_number VARCHAR, date DATE)")
    con.execute("INSERT INTO day_features VALUES ('a', 5, '2026-07-02'), ('c', 6, '2026-07-02')")
    con.execute("INSERT INTO day_scores VALUES (0.5, 'a', '2026-07-02'), (0.6, 'c', '2026-07-02')")
    return con


def test_store_day_replaces_only_that_date(stored):
    daily.store_day(stored, dt.date(2026, 7, 2))
    features = stored.execute(
        "SELECT serial_number, x FROM features_scoring WHERE date = '2026-07-02' ORDER BY 1").fetchall()
    scores = stored.execute(
        "SELECT serial_number, risk_score FROM fleet_scores WHERE date = '2026-07-02' ORDER BY 1").fetchall()
    assert features == [("a", 5.0), ("c", 6.0)]
    assert scores == [("a", 0.5), ("c", 0.6)]
    assert stored.execute("SELECT COUNT(*) FROM features_scoring WHERE date = '2026-07-01'").fetchone()[0] == 2
    assert stored.execute("SELECT COUNT(*) FROM fleet_scores WHERE date = '2026-07-01'").fetchone()[0] == 2


def test_store_day_twice_does_not_duplicate(stored):
    daily.store_day(stored, dt.date(2026, 7, 2))
    daily.store_day(stored, dt.date(2026, 7, 2))
    assert stored.execute("SELECT COUNT(*) FROM features_scoring WHERE date = '2026-07-02'").fetchone()[0] == 2
    assert stored.execute("SELECT COUNT(*) FROM fleet_scores WHERE date = '2026-07-02'").fetchone()[0] == 2