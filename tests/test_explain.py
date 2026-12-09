"""Tests for GET /drive/{serial}/explain, using a tiny in-memory warehouse and a fake model."""
import datetime as dt
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")  # skip this file where the API packages are not installed
pytest.importorskip("duckdb")

import duckdb
import numpy as np
from fastapi import HTTPException

from src.api import main, predict


class Booster:
    def predict(self, x, pred_contrib=False, num_threads=1):
        if pred_contrib:
            row = np.zeros(len(predict.FEATURES) + 1)
            row[0], row[1] = 2.0, -1.0
            return np.array([row])
        return np.array([0.9])


def request_with(model):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model=model)))


def model():
    return predict.LoadedModel(Booster(), 1, list(predict.FEATURES), {"high": 0.29, "medium": 0.047})


@pytest.fixture
def cur():
    con = duckdb.connect(":memory:")
    cols = ", ".join(f"{n} DOUBLE" for n in predict.FEATURES)
    con.execute(f"CREATE TABLE features_scoring (date DATE, serial_number VARCHAR, {cols})")
    marks = ", ".join("?" for _ in range(len(predict.FEATURES) + 2))
    for day, value in ((dt.date(2026, 6, 29), 1.0), (dt.date(2026, 6, 30), 7.0)):
        con.execute(f"INSERT INTO features_scoring VALUES ({marks})",
                    [day, "A1"] + [value] * len(predict.FEATURES))
    yield con.cursor()
    con.close()


def test_explains_the_latest_day(cur):
    out = main.explain_drive(request=request_with(model()), serial="A1", cur=cur)
    assert out.date == "2026-06-30"
    assert out.risk_band == "high"
    assert [t.feature for t in out.top_features] == predict.FEATURES[:2]
    assert out.top_features[0].value == 7.0


def test_unknown_drive_is_404(cur):
    with pytest.raises(HTTPException) as err:
        main.explain_drive(request=request_with(model()), serial="NOPE", cur=cur)
    assert err.value.status_code == 404


def test_no_model_is_503(cur):
    with pytest.raises(HTTPException) as err:
        main.explain_drive(request=request_with(None), serial="A1", cur=cur)
    assert err.value.status_code == 503
