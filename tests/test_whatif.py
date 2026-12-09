"""What-if panel: POST /whatif and the stored features returned by /drive/{serial}/explain."""
import logging

import pytest

pytest.importorskip("fastapi")  # skip this file where the API packages are not installed
pytest.importorskip("duckdb")
pytest.importorskip("httpx")  # TestClient needs it

import duckdb
import numpy as np
from fastapi.testclient import TestClient

from src.api import predict
from src.api.main import app, get_cursor


class StepBooster:
    """High score when there are pending sectors, low otherwise."""

    def predict(self, x, num_threads=1, pred_contrib=False):
        i = predict.FEATURES.index("smart_197_raw")
        if pred_contrib:
            out = np.zeros((1, len(predict.FEATURES) + 1))
            out[0, i] = 1.0
            return out
        return np.array([0.9 if x[0, i] > 0 else 0.01])


MODEL = predict.LoadedModel(StepBooster(), 1, list(predict.FEATURES), {"high": 0.29, "medium": 0.047})


def body(**changes):
    values = {name: 0.0 for name in predict.FEATURES}
    values.update(changes)
    return values


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.state._state, "model", MODEL)
    return TestClient(app)  # not used as a context manager, so the real start-up does not run


def test_whatif_scores_like_predict(client):
    sent = body(smart_197_raw=8)
    a = client.post("/whatif", json=sent)
    b = client.post("/predict", json=sent)
    assert a.status_code == 200
    assert a.json() == b.json()
    assert a.json()["risk_band"] == "high"


def test_whatif_is_not_logged_as_a_prediction(client, caplog):
    caplog.set_level(logging.INFO, logger="drivewatch.predictions")
    client.post("/whatif", json=body())
    assert [r for r in caplog.records if r.name == "drivewatch.predictions"] == []
    client.post("/predict", json=body())
    assert len([r for r in caplog.records if r.name == "drivewatch.predictions"]) == 1


def test_whatif_rejects_too_few_features(client):
    assert client.post("/whatif", json={"smart_197_raw": 1}).status_code == 422


def test_whatif_without_model_is_503(client, monkeypatch):
    monkeypatch.setitem(app.state._state, "model", None)
    assert client.post("/whatif", json=body()).status_code == 503


def test_explain_returns_all_stored_features(client, monkeypatch):
    con = duckdb.connect()
    cols = ", ".join(f"{name} DOUBLE" for name in predict.FEATURES)
    con.execute(f"CREATE TABLE features_scoring (date DATE, serial_number VARCHAR, {cols})")
    marks = ", ".join("?" for _ in predict.FEATURES)
    row = [None if name == "temp_c" else 2.0 for name in predict.FEATURES]
    con.execute(f"INSERT INTO features_scoring VALUES (DATE '2026-06-30', 'ABC1', {marks})", row)
    monkeypatch.setitem(app.dependency_overrides, get_cursor, lambda: con.cursor())

    answer = client.get("/drive/ABC1/explain")

    assert answer.status_code == 200
    features = answer.json()["features"]
    assert set(features) == set(predict.FEATURES)
    assert features["temp_c"] is None
    assert features["smart_197_raw"] == 2.0
    con.close()
