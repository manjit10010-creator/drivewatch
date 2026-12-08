"""Tests for GET /pipeline/runs and GET /pipeline/drift.

The tables are created inside each test, on the same in-memory warehouse the fleet_client uses.
"""
import re
from pathlib import Path

import pytest

RUNS_DDL = ("CREATE TABLE pipeline_runs (run_at TIMESTAMP, date DATE, status VARCHAR, rows_in BIGINT, "
            "drives_scored BIGINT, high BIGINT, medium BIGINT, model_version INTEGER, seconds DOUBLE, "
            "message VARCHAR)")
DRIFT_DDL = ("CREATE TABLE drift_daily (date DATE, features_over INTEGER, high_share DOUBLE, share_ratio DOUBLE, "
             "recall DOUBLE, positives BIGINT, input_streak INTEGER, share_streak INTEGER, perf_streak INTEGER, "
             "recommendation VARCHAR)")
FEATURES_DDL = "CREATE TABLE drift_features (date DATE, feature VARCHAR, psi DOUBLE)"


@pytest.fixture
def runs(warehouse):
    warehouse.execute(RUNS_DDL)
    warehouse.execute(
        "INSERT INTO pipeline_runs VALUES "
        "('2026-12-06 02:00:00', '2026-06-29', 'ok', 1000, 900, 10, 50, 1, 31.44, ''), "
        "('2026-12-06 02:01:00', '2026-06-30', 'ok', 1010, 905, 11, 52, 1, 28.0, ''), "
        "('2026-12-06 02:02:00', '2026-07-01', 'failed', 500, 0, 0, 0, 1, 2.2, "
        "'500 rows against a 7-day median of 1,000')")
    return warehouse


@pytest.fixture
def drift(warehouse):
    warehouse.execute(DRIFT_DDL)
    warehouse.execute(FEATURES_DDL)
    warehouse.execute(
        "INSERT INTO drift_daily VALUES "
        "('2026-06-29', 0, 0.011, 1.03, NULL, 0, 0, 0, 0, ''), "
        "('2026-06-30', 1, 0.016, 1.5, 0.6, 9000, 0, 0, 0, ''), "
        "('2026-07-01', 3, 0.03, 2.8, 0.4, 9100, 1, 3, 7, 'RETRAIN recommended: performance')")
    warehouse.execute(
        "INSERT INTO drift_features VALUES "
        "('2026-06-30', 'z_feature', 5.0), "
        "('2026-07-01', 'f_feature', 0.05), ('2026-07-01', 'b_feature', 0.5), ('2026-07-01', 'a_feature', 0.9), "
        "('2026-07-01', 'e_feature', 0.1), ('2026-07-01', 'c_feature', 0.3), ('2026-07-01', 'd_feature', 0.2)")
    return warehouse


# ---------- /pipeline/runs ----------

def test_runs_newest_first(fleet_client, runs):
    body = fleet_client.get("/pipeline/runs").json()
    assert body["count"] == 3
    assert [r["date"] for r in body["runs"]] == ["2026-07-01", "2026-06-30", "2026-06-29"]
    assert body["runs"][0]["status"] == "failed"
    assert "median" in body["runs"][0]["message"]
    assert body["runs"][1]["message"] == ""
    assert body["runs"][1]["seconds"] == 28.0
    assert body["runs"][2]["seconds"] == 31.4  # rounded to one decimal


def test_runs_limit(fleet_client, runs):
    body = fleet_client.get("/pipeline/runs?limit=2").json()
    assert body["count"] == 2
    assert body["runs"][0]["date"] == "2026-07-01"


def test_runs_limit_is_validated(fleet_client, runs):
    assert fleet_client.get("/pipeline/runs?limit=0").status_code == 422
    assert fleet_client.get("/pipeline/runs?limit=101").status_code == 422


def test_runs_empty_table(fleet_client, warehouse):
    warehouse.execute(RUNS_DDL)
    response = fleet_client.get("/pipeline/runs")
    assert response.status_code == 200
    assert response.json() == {"count": 0, "runs": []}


def test_runs_missing_table_gives_503(fleet_client):
    assert fleet_client.get("/pipeline/runs").status_code == 503


def test_runs_no_warehouse_gives_503(no_warehouse_client):
    assert no_warehouse_client.get("/pipeline/runs").status_code == 503


# ---------- /pipeline/drift ----------

def test_drift_latest_day(fleet_client, drift):
    body = fleet_client.get("/pipeline/drift").json()
    latest = body["latest"]
    assert latest["date"] == "2026-07-01"
    assert latest["features_over"] == 3
    assert latest["share_ratio"] == 2.8
    assert latest["recall"] == 0.4
    assert latest["positives"] == 9100
    assert (latest["input_streak"], latest["share_streak"], latest["perf_streak"]) == (1, 3, 7)
    assert latest["recommendation"] == "RETRAIN recommended: performance"
    assert body["limits"]["persist"] == 7


def test_drift_series_is_oldest_first(fleet_client, drift):
    series = fleet_client.get("/pipeline/drift").json()["series"]
    assert [d["date"] for d in series] == ["2026-06-29", "2026-06-30", "2026-07-01"]
    assert series[0]["recall"] is None  # not enough history yet
    assert series[1]["recommendation"] == ""


def test_drift_top_features_are_from_the_latest_day(fleet_client, drift):
    top = fleet_client.get("/pipeline/drift").json()["top_features"]
    assert [t["feature"] for t in top] == ["a_feature", "b_feature", "c_feature", "d_feature", "e_feature"]
    assert top[0]["psi"] == 0.9


def test_drift_days_keeps_the_newest(fleet_client, drift):
    body = fleet_client.get("/pipeline/drift?days=2").json()
    assert [d["date"] for d in body["series"]] == ["2026-06-30", "2026-07-01"]
    assert body["latest"]["date"] == "2026-07-01"


def test_drift_limits_match_the_retrain_rule(fleet_client, drift):
    text = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "retrain.py").read_text(encoding="utf-8")

    def const(name):
        return float(re.search(rf"^{name} = ([0-9.]+)", text, re.M).group(1))

    limits = fleet_client.get("/pipeline/drift").json()["limits"]
    assert limits == {"psi": const("PSI_LIMIT"), "min_features": const("MIN_FEATURES"),
                      "share_high": const("SHARE_HIGH"), "share_low": const("SHARE_LOW"),
                      "min_recall": const("MIN_RECALL"), "persist": const("PERSIST")}


def test_drift_missing_table_gives_503(fleet_client):
    assert fleet_client.get("/pipeline/drift").status_code == 503


def test_drift_empty_table_gives_503(fleet_client, warehouse):
    warehouse.execute(DRIFT_DDL)
    assert fleet_client.get("/pipeline/drift").status_code == 503


def test_drift_marks_ignored_features(fleet_client, drift):
    drift.execute("INSERT INTO drift_features VALUES ('2026-07-01', 'smart_9_raw', 2.0)")
    top = fleet_client.get("/pipeline/drift").json()["top_features"]
    assert len(top) == 5
    assert (top[0]["feature"], top[0]["ignored"]) == ("smart_9_raw", True)
    assert (top[1]["feature"], top[1]["ignored"]) == ("a_feature", False)


def test_ignored_features_match_the_retrain_rule():
    pytest.importorskip("duckdb")
    from src.api import db
    text = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "retrain.py").read_text(encoding="utf-8")
    found = re.search(r"^IGNORED = \{([^}]*)\}", text, re.M).group(1)
    assert db.DRIFT_IGNORED == set(re.findall(r'"([^"]+)"', found))
