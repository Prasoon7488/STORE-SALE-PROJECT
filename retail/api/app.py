import hmac
import os
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated

import joblib
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

from retail.api import auth
from retail.api.store import document_id, open_store
from retail.contract import FEATURES, FEATURE_VERSION, digest, read_json, runtime_versions
from retail.inference import predict

class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    store_nbr: Annotated[int, Field(strict=True,gt=0,le=2147483647)]
    family: Annotated[str, Field(min_length=1,max_length=100)]
    onpromotion: Annotated[int, Field(strict=True,ge=0,le=2147483647)]

    @field_validator("date", mode="before")
    @classmethod
    def iso_day(cls, value):
        if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use an ISO calendar date (YYYY-MM-DD)")
        return value

    @field_validator("family")
    @classmethod
    def family_name(cls, value):
        if not value.strip():
            raise ValueError("Family is empty")
        return value.strip().upper()

class Prediction(BaseModel):
    prediction: Annotated[float,Field(ge=0,allow_inf_nan=False)]

class BusinessForecast(Prediction):
    date: date
    store_nbr: int
    family: str
    recommended_inventory: int
    demand_risk: str
    model_version: str
    origin: date

def load_release(folder):
    m = read_json(folder / "metrics.json")
    path = folder / "model.joblib"
    trusted = os.environ.get("MODEL_SHA256","").lower()
    if not re.fullmatch("[0-9a-f]{64}", trusted) or not hmac.compare_digest(trusted,digest(path)):
        raise ValueError("Trusted model checksum mismatch")
    if (m["artifact_sha256"] != trusted or m["features"] != FEATURES or m["feature_version"] != FEATURE_VERSION
            or m["libraries"] != runtime_versions() or m["target"] != "sales"):
        raise ValueError("Incompatible model metadata")
    model = joblib.load(path)
    if not isinstance(model,Pipeline) or list(getattr(model,"feature_names_in_",[])) != FEATURES:
        raise ValueError("Incompatible fitted pipeline")
    return m, model

def create_app():
    @asynccontextmanager
    async def lifespan(app):
        folder = Path(os.environ.get("ARTIFACT_DIR","artifacts"))
        app.state.meta, app.state.model = load_release(folder)
        app.state.secret, app.state.users = auth.settings()
        app.state.dummy_hash = auth.password_hash(os.urandom(16).hex())
        app.state.store = open_store(folder)
        marker = app.state.store.read("release-"+app.state.meta["model_version"],0)
        if (not marker or marker.get("artifact_sha256") != app.state.meta["artifact_sha256"]
                or marker.get("rows") != app.state.meta["partitions"]["forecast"]["rows"]):
            raise ValueError("Missing or incompatible serving projection")
        with threadpool_limits(limits=2):
            yield

    app = FastAPI(title="Store Sale Project",version="1.0",lifespan=lifespan)
    permitted = Depends(auth.allowed("admin","viewer"))

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/ready")
    def ready(request: Request):
        marker = request.app.state.store.read("release-"+request.app.state.meta["model_version"],0)
        if marker is None:
            raise HTTPException(503,"Projection unavailable")
        return {"status":"ready","model_version":request.app.state.meta["model_version"]}

    @app.post("/login")
    def login(request: Request, form: OAuth2PasswordRequestForm = Depends()):
        user = request.app.state.users.get(form.username)
        encoded = user["hash"] if user else request.app.state.dummy_hash
        if not auth.matches(form.password,encoded) or not user:
            raise auth.unauthorized()
        return {"access_token":auth.issue(request.app.state.secret,form.username,user["role"]),"token_type":"bearer"}

    def lookup(request, day, store, family):
        version = request.app.state.meta["model_version"]
        doc = request.app.state.store.read(document_id(version,day.isoformat(),family),store)
        if doc is None:
            raise HTTPException(404,"No published forecast for that date, store and family")
        return doc

    @app.post("/predict",response_model=Prediction,dependencies=[permitted])
    def forecast(request: Request, body: PredictRequest):
        doc = lookup(request,body.date,body.store_nbr,body.family)
        features = {**doc["features"], "onpromotion":body.onpromotion}
        value = predict(request.app.state.model,pd.DataFrame([features]))[0]
        return {"prediction":float(value)}

    @app.get("/forecast",response_model=BusinessForecast,dependencies=[permitted])
    def inventory(request: Request, date: date, store_nbr: Annotated[int,Query(gt=0)],
                  family: Annotated[str,Query(min_length=1,max_length=100)]):
        return lookup(request,date,store_nbr,family.strip().upper())

    @app.get("/model/info",dependencies=[Depends(auth.allowed("admin"))])
    def info(request: Request):
        return {key:request.app.state.meta[key] for key in
                ("model_version","feature_version","features","target","scope","trained_at","partitions","artifact_sha256")}
    return app

app = create_app()
