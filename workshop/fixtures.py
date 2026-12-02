"""Three deterministic fixture interfaces. Each command works with only its own module's dependencies."""
import argparse
import hashlib
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

from retail.contract import (CATEGORICAL, FEATURES, FEATURE_VERSION, HORIZON, NUMERIC, SEED, digest,
                             now, runtime_versions, split_dates, write_json)

def sample_tables():
    rng = np.random.default_rng(SEED)
    dates = pd.date_range(end="2017-08-31", periods=176)
    all_rows = []
    for day in dates:
        for store in (1,2):
            for family in ("BEVERAGES","BREAD/BAKERY"):
                promo = int(rng.integers(0,6))
                sales = 20 + 30*store + 55*(family == "BEVERAGES") + 5*day.dayofweek + 40*promo
                all_rows.append((len(all_rows), day, store, family, promo, float(sales)))
    rows = pd.DataFrame(all_rows,columns=["id","date","store_nbr","family","onpromotion","sales"])
    past = rows.date <= dates[-HORIZON-1]
    stores = pd.DataFrame([[1,"Quito","Pichincha","D",1],[2,"Manta","Manabi","B",2]],
                          columns=["store_nbr","city","state","type","cluster"])
    events = pd.DataFrame([[dates[10],"Holiday","National","Ecuador","Scheduled day",False],
                           [dates[45],"Holiday","Local","Manta","City day",False],
                           [dates[60],"Holiday","Regional","Pichincha","Rescheduled day",True]],
                          columns=["date","type","locale","locale_name","description","transferred"])
    future = rows.loc[~past].drop(columns="sales")
    sample = future[["id"]].iloc[::-1].assign(sales=0.0)
    return {"train":rows[past], "test":future, "stores":stores, "holidays_events":events,
            "transactions":rows.loc[past,["date","store_nbr"]].drop_duplicates().assign(transactions=15),
            "oil":pd.DataFrame({"date":dates,"dcoilwtico":np.where(np.arange(len(dates)) % 11,60.,np.nan)}),
            "sample_submission":sample}

def raw_fixture(out):
    out.mkdir(parents=True, exist_ok=True)
    for name, frame in sample_tables().items():
        if name == "train":
            frame = frame.drop(columns="sales")
        frame.to_csv(out / f"{name}.csv", index=False)

def mock_features(rows, origin):
    f = rows.copy()
    f["origin"] = origin
    f["day"], f["month"], f["year"], f["dow"] = f.date.dt.day,f.date.dt.month,f.date.dt.year,f.date.dt.dayofweek
    f["weekend"], f["payday"] = (f.dow>=5).astype(int),(f.day==15).astype(int)
    f["horizon"] = (f.date-origin).dt.days
    f["store_code"], f["cluster_code"] = f.store_nbr.astype(str),f.store_nbr.astype(str)
    f["city"],f["state"],f["store_type"] = "Quito","Pichincha","D"
    f["holiday"],f["oil_asof"] = 0,60.
    # Synthetic priors deliberately contain no observed targets.
    for col in ["lag7","lag14","lag28","weekday_last","weekday_avg","mean7","mean28"]:
        f[col] = 100.
    f["std7"], f["std28"] = 10.,10.
    if "sales" not in f:
        f["sales"] = np.nan
    return f

def gold_fixture(out):
    tables = sample_tables()
    outer,holdout = split_dates(tables["train"].date)
    dates = {"fit":outer[:-16],"validation":outer[-16:],"holdout":holdout,"forecast":tables["test"].date.unique()}
    parts = {}
    for name, days in dates.items():
        folder=out/name
        folder.mkdir(parents=True,exist_ok=True)
        rows = tables["test" if name=="forecast" else "train"]
        rows = rows[rows.date.isin(days)]
        parts[name] = {"rows":len(rows),"dates":len(days),"start":str(days.min().date()),"end":str(days.max().date())}
        for index in range(0,len(days),HORIZON):
            batch = days[index:index+HORIZON]
            mock_features(rows[rows.date.isin(batch)],batch.min()-pd.Timedelta(days=1)).to_parquet(
                folder/f"part-{index:04}.parquet",index=False)
    tables["sample_submission"][["id"]].to_parquet(out/"submission_order.parquet",index=False)
    write_json(out/"manifest.json",{"batch_id":"synthetic-gold","source_checksum":hashlib.sha256(b"fixture-v1").hexdigest(),
               "feature_version":FEATURE_VERSION,"features":FEATURES,"partitions":parts})

def serving_fixture(out):
    from sklearn.compose import ColumnTransformer
    from sklearn.dummy import DummyRegressor
    from sklearn.pipeline import Pipeline
    from retail.inference import model_frame
    out.mkdir(parents=True,exist_ok=True)
    f = mock_features(sample_tables()["test"],pd.Timestamp("2017-08-15")).drop(columns="sales")
    model = Pipeline([("select",ColumnTransformer([("numbers","passthrough",NUMERIC)])),
                      ("regressor",DummyRegressor(strategy="constant",constant=120.0))])
    model.fit(model_frame(f),np.full(len(f),120.0))
    joblib.dump(model,out/"model.joblib")
    meta = {"scope":"mock","model_version":"mock-fixed-v1","feature_version":FEATURE_VERSION,"features":FEATURES,
            "target":"sales","artifact_sha256":digest(out/"model.joblib"),"libraries":runtime_versions(),
            "partitions":{"forecast":{"rows":len(f)}},"trained_at":now(),"batch_id":"synthetic-serving",
            "pipeline_run":"standalone-mock","source_checksum":hashlib.sha256(b"serving-fixture").hexdigest()}
    write_json(out/"metrics.json",meta)
    for k in ("model_version","feature_version","batch_id","pipeline_run","source_checksum"):
        f[k] = meta[k]
    f["prediction"],f["recommended_inventory"],f["demand_risk"],f["created_at"]=120.,132,"standard",meta["trained_at"]
    f.to_parquet(out/"forecasts.parquet",index=False)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("kind",choices=["raw","gold","serving"])
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    {"raw":raw_fixture,"gold":gold_fixture,"serving":serving_fixture}[a.kind](a.out)
    print("Created synthetic",a.kind,"fixture at",a.out)
