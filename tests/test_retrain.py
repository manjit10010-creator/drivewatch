"""Tests for the retrain rule, on a tiny in-memory DuckDB warehouse."""
import datetime as dt
import sys
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "pipeline"))

import retrain  # noqa: E402

START = dt.date(2026, 6, 1)


def days(n):
    return START + dt.timedelta(days=n)


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("CREATE TABLE fleet_scores (date DATE, serial_number VARCHAR, risk_band VARCHAR)")
    c.execute("CREATE TABLE fact_failures (serial_number VARCHAR, failure_date DATE)")
    c.execute("CREATE TABLE features_history (x DOUBLE)")
    c.execute("CREATE TABLE features_scoring (date DATE, x DOUBLE)")
    c.execute("INSERT INTO features_history SELECT i % 10 FROM range(100) t(i)")
    retrain.ensure_tables(c)
    yield c
    c.close()


def add_day(c, day, high=1, low=99):
    for i in range(high + low):
        band = "high" if i < high else "low"
        c.execute("INSERT INTO fleet_scores VALUES (?, ?, ?)", [day, f"d{i}", band])
    c.execute("INSERT INTO features_scoring SELECT ?, i % 10 FROM range(100) t(i)", [day])


def run(c, day):
    return retrain.check_day_drift(c, day, retrain.load_reference(c, ["x"]), 0.01)


def test_temperature_counts_once_and_power_on_hours_is_ignored():
    values = {"temp_c": 0.5, "temp_std_14": 0.5, "temp_std_30": 0.5, "smart_9_raw": 0.9,
              "smart_5_raw": 0.3, "smart_197_raw": 0.25}
    assert retrain.count_drifted(values) == 2


def test_share_limits():
    assert not retrain.share_out_of_range(2.0)
    assert not retrain.share_out_of_range(0.5)
    assert retrain.share_out_of_range(2.01)
    assert retrain.share_out_of_range(0.49)


def test_recall_needs_a_full_window(con):
    for i in range(29):
        add_day(con, days(i), high=1, low=0)
    assert retrain.recall_as_of(con, days(59)) == (None, 0)


def test_recall_counts_drive_days(con):
    for i in range(30):
        add_day(con, days(i), high=1, low=1)  # d0 is high, d1 is low
    con.execute("INSERT INTO fact_failures VALUES ('d0', ?), ('d1', ?)", [days(29), days(9)])
    recall, positives = retrain.recall_as_of(con, days(59))
    assert positives == 40  # d0: 30 days before its failure, d1: 10
    assert recall == pytest.approx(30 / 40)


def test_recommends_on_the_seventh_day_in_a_row(con):
    results = []
    for i in range(7):
        add_day(con, days(i), high=5, low=95)  # 5 times the usual share
        results.append(run(con, days(i)))
    assert [r["recommendation"] for r in results[:6]] == [""] * 6
    assert results[6]["recommendation"] == "RETRAIN recommended: band share"


def test_a_normal_day_restarts_the_streak(con):
    for i, high in enumerate([5, 5, 1, 5]):
        add_day(con, days(i), high=high, low=100 - high)
        result = run(con, days(i))
    assert result["streaks"] == [0, 1, 0]


def test_running_a_date_again_does_not_duplicate(con):
    add_day(con, days(0))
    run(con, days(0))
    run(con, days(0))
    assert con.execute("SELECT COUNT(*) FROM drift_daily").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM drift_features").fetchone()[0] == 1
