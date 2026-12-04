"""Tests for GET /timemachine, on a tiny history added to the in-memory warehouse from conftest.py."""
import pytest


@pytest.fixture
def history(warehouse):
    """One past day (2026-01-10) with four drives. A fails after 5 days, C after 30, D after 31, B never."""
    warehouse.execute("CREATE TABLE fleet_scores_history AS SELECT * FROM fleet_scores LIMIT 0")
    warehouse.execute("CREATE TABLE fact_failures (serial_number VARCHAR, failure_date DATE)")
    warehouse.execute("INSERT INTO fleet_scores_history VALUES "
                      "('2026-01-10', 'A', 'M1', 1, 0.9, 'high', 1), "
                      "('2026-01-10', 'B', 'M1', 1, 0.8, 'high', 2), "
                      "('2026-01-10', 'C', 'M2', 1, 0.2, 'medium', 3), "
                      "('2026-01-10', 'D', 'M2', 1, 0.1, 'medium', 4)")
    warehouse.execute("INSERT INTO fact_failures VALUES "
                      "('A', '2026-01-15'), ('C', '2026-02-09'), ('D', '2026-02-10')")
    return warehouse


def test_marks_failures_inside_the_horizon(history, fleet_client):
    body = fleet_client.get("/timemachine?top=2").json()
    assert body["date"] == "2026-01-10"
    assert [d["serial_number"] for d in body["drives"]] == ["A", "B"]
    assert body["drives"][0]["failed_on"] == "2026-01-15"
    assert body["drives"][0]["days_to_failure"] == 5
    assert body["drives"][1]["failed_on"] is None


def test_counts(history, fleet_client):
    body = fleet_client.get("/timemachine?top=2").json()
    assert body["drives_scored"] == 4
    assert body["failures_in_window"] == 2  # A and C; D is one day too late
    assert body["caught"] == 1
    assert body["expected_by_chance"] == 1.0


def test_day_30_counts_and_day_31_does_not(history, fleet_client):
    drives = fleet_client.get("/timemachine?top=10").json()["drives"]
    assert drives[2]["days_to_failure"] == 30
    assert drives[3]["failed_on"] is None


def test_date_outside_history_is_404(history, fleet_client):
    assert fleet_client.get("/timemachine?date=2026-05-10").status_code == 404


def test_top_is_limited(history, fleet_client):
    assert fleet_client.get("/timemachine?top=201").status_code == 422


def test_without_history_is_503(fleet_client):
    response = fleet_client.get("/timemachine")
    assert response.status_code == 503
    assert "build_history" in response.json()["detail"]
