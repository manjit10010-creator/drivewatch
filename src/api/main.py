"""DriveWatch API (step 5d: health, fleet ranking, one drive's history, live scoring, alert feedback).

Run from the repo root (inside the drivewatch-api image, see docker/api/Dockerfile):
    uvicorn src.api.main:app --host 0.0.0.0 --port 8000
Then open http://localhost:8000/docs for an interactive page that documents and tests every endpoint.

The fleet endpoints only read the table fleet_scores (written by src/models/score_fleet.py).
POST /predict scores one drive live with the production model, which is loaded once at start-up
(src/api/predict.py). POST /feedback stores ops answers in data/feedback.db (src/api/feedback.py).
"""
import datetime as dt
import logging
import sqlite3
import time
from contextlib import asynccontextmanager
from typing import Optional

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse

from src.api import db, feedback, predict
from src.api.schemas import (BandCounts, DriveDay, DriveResponse, FleetDrive, FleetRiskResponse, HealthResponse,
                             DriftDay, DriftFeature, DriftLimits, DriftResponse, PipelineRun, PipelineRunsResponse,
                             PipelineStatusResponse, TimeMachineDrive, TimeMachineResponse)

log = logging.getLogger("drivewatch.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
SLOW_MS = 500  # the service target from the project plan
NO_WAREHOUSE = (f"The warehouse {db.DB_PATH} could not be opened when the API started. "
                "Build the data first (see the README), then restart the API.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Open the warehouse once at startup (read-only), close it at shutdown. On a fresh clone the file does not
    # exist yet (data/ is not in Git): the API still starts, and every endpoint that needs the warehouse
    # answers 503 with a clear message until the data is built and the API restarted.
    try:
        app.state.con = db.open_db()
        log.info("Opened %s read-only", db.DB_PATH)
    except duckdb.Error:
        app.state.con = None
        log.exception("Could not open the warehouse %s; the fleet endpoints will answer 503", db.DB_PATH)
    feedback.init_db()
    log.info("Feedback database ready at %s", feedback.DB_PATH)
    # Load the production model once. If that fails the API still starts (the fleet pages keep working)
    # and /predict answers 503 until the cause is fixed and the API restarted.
    try:
        t0 = time.perf_counter()
        app.state.model = predict.load_model()
        log.info("Loaded %s = version %s (%d features) in %.1f s", predict.MODEL_URI, app.state.model.version,
                 len(app.state.model.features), time.perf_counter() - t0)
    except Exception:
        app.state.model = None
        log.exception("Could not load the production model; /predict will answer 503")
    yield
    if app.state.con is not None:
        app.state.con.close()


app = FastAPI(title="DriveWatch API", version="0.2.0", lifespan=lifespan)
app.include_router(predict.router)
app.include_router(feedback.router)


@app.middleware("http")
async def time_requests(request: Request, call_next):
    """Add an X-Process-Time-ms header to every response and warn when a request is slower than the target."""
    t0 = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - t0) * 1000
    response.headers["X-Process-Time-ms"] = f"{ms:.1f}"
    if ms > SLOW_MS:
        log.warning("slow request: %s %s took %.0f ms", request.method, request.url.path, ms)
    return response


@app.exception_handler(duckdb.Error)
async def warehouse_error(request: Request, exc: duckdb.Error):
    log.error("warehouse error on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "The warehouse could not answer this request."})


@app.exception_handler(sqlite3.Error)
async def feedback_store_error(request: Request, exc: sqlite3.Error):
    log.error("feedback store error on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "The feedback store could not answer this request."})


def get_cursor(request: Request):
    """One cursor per request: DuckDB lets many cursors share one connection safely."""
    con = request.app.state.con
    if con is None:
        raise HTTPException(status_code=503, detail=NO_WAREHOUSE)
    cur = con.cursor()
    try:
        yield cur
    finally:
        cur.close()


def resolve_day(cur, requested: Optional[dt.date]) -> dt.date:
    lo, hi = db.date_range(cur)
    if lo is None:
        raise HTTPException(status_code=503, detail="fleet_scores is empty; run src/models/score_fleet.py first.")
    if requested is None:
        return hi
    if not (lo <= requested <= hi):
        raise HTTPException(status_code=404, detail=f"No scores for {requested}; available dates are {lo} to {hi}.")
    return requested


@app.get("/health", response_model=HealthResponse)
def health(cur=Depends(get_cursor)):
    """Liveness check: the model version that produced the scores and the date of the latest data."""
    info = db.health_info(cur)
    if info is None:
        raise HTTPException(status_code=503, detail="fleet_scores is empty; run src/models/score_fleet.py first.")
    return HealthResponse(status="ok", **info)


@app.get("/pipeline/status", response_model=PipelineStatusResponse)
def pipeline_status(request: Request, cur=Depends(get_cursor)):
    """How fresh the scores are, which model made them and how many drives are in each risk band."""
    info = db.pipeline_status(cur)
    if info is None:
        raise HTTPException(status_code=503, detail="fleet_scores is empty; run src/models/score_fleet.py first.")
    model = getattr(request.app.state, "model", None)
    loaded = None if model is None else int(model.version)
    features_date = info["features_date"]
    return PipelineStatusResponse(
        **{**info, "bands": BandCounts(**info["bands"])},
        loaded_model_version=loaded,
        model_matches=None if loaded is None else loaded == info["score_model_version"],
        scores_behind_features=features_date is not None and features_date > info["data_date"],
        warehouse_updated=db.warehouse_modified(),
    )


@app.get("/pipeline/runs", response_model=PipelineRunsResponse)
def pipeline_runs(limit: int = Query(10, ge=1, le=100, description="How many runs to list"), cur=Depends(get_cursor)):
    """The latest daily runs from the run log, newest first."""
    rows = db.recent_runs(cur, limit)
    if rows is None:
        raise HTTPException(status_code=503, detail="No run log yet; run src/pipeline/daily.py first.")
    runs = [PipelineRun(run_at=r[0], date=r[1], status=r[2], rows_in=r[3], drives_scored=r[4], high=r[5],
                        medium=r[6], model_version=r[7], seconds=round(r[8], 1), message=r[9] or "")
            for r in rows]
    return PipelineRunsResponse(count=len(runs), runs=runs)


@app.get("/pipeline/drift", response_model=DriftResponse)
def pipeline_drift(days: int = Query(120, ge=1, le=400, description="How many days of history"),
                   cur=Depends(get_cursor)):
    """The retrain-rule signals for the latest day, their limits, and the history behind them."""
    rows = db.drift_series(cur, days)
    if not rows:
        raise HTTPException(status_code=503, detail="No drift results yet; run src/pipeline/daily.py first.")
    series = [DriftDay(date=r[0], features_over=r[1], high_share=r[2], share_ratio=round(r[3], 3),
                       recall=None if r[4] is None else round(r[4], 3), positives=r[5],
                       input_streak=r[6], share_streak=r[7], perf_streak=r[8], recommendation=r[9] or "")
              for r in rows]
    latest = series[-1]
    top = [DriftFeature(feature=f, psi=round(p, 3), ignored=f in db.DRIFT_IGNORED)
           for f, p in db.drift_top_features(cur, latest.date, 5)]
    return DriftResponse(latest=latest, limits=DriftLimits(**db.DRIFT_LIMITS), top_features=top, series=series)


@app.get("/timemachine", response_model=TimeMachineResponse)
def time_machine(
    day: Optional[dt.date] = Query(None, alias="date", description="Past scoring date, default is the latest"),
    top: int = Query(20, ge=1, le=200, description="How many drives to list"),
    cur=Depends(get_cursor),
):
    """The riskiest drives on a past date and whether they failed in the following 30 days."""
    found = db.history_range(cur)
    if found is None:
        raise HTTPException(status_code=503, detail="No score history; run build_history.ps1 first.")
    first, last = found
    the_day = last if day is None else day
    if not (first <= the_day <= last):
        raise HTTPException(status_code=404, detail=f"No history for {the_day}; available {first} to {last}.")
    scored, failures, caught, rows = db.time_machine(cur, the_day, top)
    drives = [
        TimeMachineDrive(rank=r[0], serial_number=r[1], model=r[2], risk_score=round(r[3], 4), risk_band=r[4],
                         failed_on=r[5], days_to_failure=None if r[5] is None else (r[5] - the_day).days)
        for r in rows
    ]
    chance = round(len(drives) * failures / scored, 2) if scored else 0.0
    return TimeMachineResponse(date=the_day, first_date=first, last_date=last, horizon_days=db.HORIZON_DAYS,
                               top=top, drives_scored=scored, failures_in_window=failures, caught=caught,
                               expected_by_chance=chance, drives=drives)


@app.get("/fleet/risk", response_model=FleetRiskResponse)
def fleet_risk(
    top: int = Query(50, ge=1, le=1000, description="How many drives to return"),
    model: Optional[str] = Query(None, max_length=64, description="Only this drive model, e.g. ST12000NM0008"),
    day: Optional[dt.date] = Query(None, alias="date", description="Scoring date, default is the latest day"),
    cur=Depends(get_cursor),
):
    """The riskiest drives on one day, riskiest first. `rank` is the rank across the whole fleet."""
    the_day = resolve_day(cur, day)
    rows = db.fleet_risk(cur, the_day, top, model)
    silent = db.silent_drives(cur, the_day)
    drives = [FleetDrive(rank=r[0], serial_number=r[1], model=r[2], risk_score=round(r[3], 4), risk_band=r[4],
                         readings_missing=r[1] in silent)
              for r in rows]
    return FleetRiskResponse(date=the_day, model_filter=model, count=len(drives), drives=drives)


@app.get("/drive/{serial}", response_model=DriveResponse)
def drive(
    serial: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    cur=Depends(get_cursor),
):
    """One drive's score history and a few SMART values for each scored day."""
    rows = db.drive_history(cur, serial)
    if not rows:
        raise HTTPException(status_code=404, detail=f"Drive {serial} has no scores in the warehouse.")
    history = [
        DriveDay(date=r[0], risk_score=round(r[2], 4), risk_band=r[3], rank_in_day=r[4],
                 smart_5_raw=r[5], smart_187_raw=r[6], smart_188_raw=r[7], smart_197_raw=r[8], temp_c=r[9])
        for r in rows
    ]
    last = rows[-1]
    return DriveResponse(serial_number=serial, model=last[1], latest_date=last[0],
                         latest_score=round(last[2], 4), latest_band=last[3], latest_rank=last[4], history=history,
                         readings_missing=serial in db.silent_drives(cur, last[0]))


@app.get("/drive/{serial}/explain", response_model=predict.ExplainResponse)
def explain_drive(
    request: Request,
    serial: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    cur=Depends(get_cursor),
):
    """The features that moved this drive's latest score the most."""
    model = getattr(request.app.state, "model", None)
    if model is None:
        raise HTTPException(status_code=503, detail="The model is not loaded; see the API start-up log.")
    found = db.latest_features(cur, serial, predict.FEATURES)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Drive {serial} has no stored features.")
    day, values = found
    score, band, top = predict.score_one(model, values)
    return predict.ExplainResponse(serial_number=serial, date=str(day), model_version=model.version,
                                   risk_score=round(score, 4), risk_band=band, top_features=top,
                                   features=values)
