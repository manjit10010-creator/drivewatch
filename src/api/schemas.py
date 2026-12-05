"""Pydantic schemas: the shape of every response the DriveWatch API returns.

FastAPI uses these to validate what we send, to document the API at /docs, and to turn Python objects
into JSON. A wrong type here fails loudly in the server instead of silently sending bad data.
"""
import datetime as dt
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

RiskBand = Literal["low", "medium", "high"]


class HealthResponse(BaseModel):
    # pydantic reserves the "model_" prefix; we have a field called model_version on purpose
    model_config = ConfigDict(protected_namespaces=())

    status: Literal["ok"]
    model_version: int
    data_date: dt.date
    drives_on_data_date: int
    score_rows: int


class FleetDrive(BaseModel):
    rank: int
    serial_number: str
    model: str
    risk_score: float
    risk_band: RiskBand
    readings_missing: bool  # no readings from the drive on the scoring date


class FleetRiskResponse(BaseModel):
    date: dt.date
    model_filter: Optional[str]
    count: int
    drives: list[FleetDrive]


class DriveDay(BaseModel):
    date: dt.date
    risk_score: float
    risk_band: RiskBand
    rank_in_day: int
    smart_5_raw: Optional[float]
    smart_187_raw: Optional[float]
    smart_188_raw: Optional[float]
    smart_197_raw: Optional[float]
    temp_c: Optional[float]


class DriveResponse(BaseModel):
    serial_number: str
    model: str
    latest_date: dt.date
    latest_score: float
    latest_band: RiskBand
    latest_rank: int
    readings_missing: bool  # on latest_date
    history: list[DriveDay]


class BandCounts(BaseModel):
    low: int
    medium: int
    high: int


class PipelineStatusResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())  # as in HealthResponse

    data_date: dt.date  # latest scored day
    first_date: dt.date
    scored_days: int
    score_rows: int
    drives_scored: int  # on data_date
    bands: BandCounts  # on data_date
    score_model_version: int  # the model that made the scores of data_date
    loaded_model_version: Optional[int]  # the model the API holds now; None if it failed to load
    model_matches: Optional[bool]
    features_date: Optional[dt.date]  # latest day in features_scoring
    scores_behind_features: bool
    warehouse_updated: Optional[dt.datetime]  # when the warehouse file last changed (UTC)


class TimeMachineDrive(BaseModel):
    rank: int
    serial_number: str
    model: str
    risk_score: float
    risk_band: RiskBand
    failed_on: Optional[dt.date]  # only a failure inside the horizon counts
    days_to_failure: Optional[int]


class TimeMachineResponse(BaseModel):
    date: dt.date
    first_date: dt.date
    last_date: dt.date
    horizon_days: int
    top: int
    drives_scored: int
    failures_in_window: int  # scored drives that failed within the horizon
    caught: int  # how many of those are in the list
    expected_by_chance: float  # failures a random list of the same size would hold
    drives: list[TimeMachineDrive]
