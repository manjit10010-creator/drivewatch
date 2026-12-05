"""Tests for GET /pipeline/status. All data comes from the test doubles in conftest.py."""


def test_counts_are_for_the_latest_day(fleet_client):
    body = fleet_client.get("/pipeline/status").json()
    assert body["data_date"] == "2026-06-30"
    assert body["first_date"] == "2026-06-29"
    assert body["scored_days"] == 2
    assert body["score_rows"] == 7
    assert body["drives_scored"] == 4
    assert body["bands"] == {"low": 1, "medium": 1, "high": 2}
    assert body["score_model_version"] == 2


def test_reports_a_model_mismatch(fleet_client):
    body = fleet_client.get("/pipeline/status").json()
    assert body["loaded_model_version"] == 1  # the fake model; the latest scores say version 2
    assert body["model_matches"] is False


def test_matching_model_and_no_features(client):
    body = client.get("/pipeline/status").json()
    assert body["model_matches"] is True
    assert body["features_date"] is None
    assert body["scores_behind_features"] is False


def test_flags_scores_older_than_the_features(fleet_client, warehouse):
    assert fleet_client.get("/pipeline/status").json()["scores_behind_features"] is False
    warehouse.execute("INSERT INTO features_scoring VALUES ('2026-07-01', 'ST_A', 1, 1, 1, 1, 30.0, 900)")
    body = fleet_client.get("/pipeline/status").json()
    assert body["features_date"] == "2026-07-01"
    assert body["scores_behind_features"] is True


def test_works_without_a_model(client_no_model):
    response = client_no_model.get("/pipeline/status")
    assert response.status_code == 200
    assert response.json()["loaded_model_version"] is None
    assert response.json()["model_matches"] is None


def test_empty_scores_give_503(empty_client):
    assert empty_client.get("/pipeline/status").status_code == 503


def test_no_warehouse_gives_503(no_warehouse_client):
    assert no_warehouse_client.get("/pipeline/status").status_code == 503


def test_warehouse_file_time(fleet_client, monkeypatch, tmp_path):
    from src.api import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "missing.duckdb"))
    assert fleet_client.get("/pipeline/status").json()["warehouse_updated"] is None
    present = tmp_path / "present.duckdb"
    present.write_text("x")
    monkeypatch.setattr(db, "DB_PATH", str(present))
    assert fleet_client.get("/pipeline/status").json()["warehouse_updated"] is not None
