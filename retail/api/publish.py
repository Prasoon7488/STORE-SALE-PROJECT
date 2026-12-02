"""Project only the selected forecast horizon. Publish the release marker last."""
import argparse
import json
import os
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

from retail.contract import FEATURES, FEATURE_VERSION, KEY, read_json
from retail.api.store import cosmos_container, document_id, partition_field, partition_value

def documents(folder):
    m = read_json(folder / "metrics.json")
    df = pd.read_parquet(folder / "forecasts.parquet")
    if (not len(df) or df.duplicated(KEY).any() or len(df) != m["partitions"]["forecast"]["rows"]
        or not np.isfinite(df.prediction).all() or (df.prediction < 0).any()):
        raise ValueError("Invalid forecast projection")
    for key in ("model_version","batch_id","source_checksum","pipeline_run","feature_version"):
        if not df[key].eq(m[key]).all():
            raise ValueError(f"Projection lineage mismatch: {key}")
    if m["feature_version"] != FEATURE_VERSION:
        raise ValueError("Feature version mismatch")
    for row in df.to_dict("records"):
        date = pd.Timestamp(row["date"]).date().isoformat()
        yield {"id": document_id(m["model_version"],date,row["family"]), "date":date,
               "store_nbr":int(row["store_nbr"]), "family":row["family"], "origin":str(pd.Timestamp(row["origin"]).date()),
               "features":{f:(None if pd.isna(row[f]) else row[f]) for f in FEATURES},
               **{k:row[k] for k in ("prediction","recommended_inventory","demand_risk","model_version","batch_id",
                                     "pipeline_run","source_checksum","feature_version","created_at")}}
    yield {"id":"release-"+m["model_version"], "store_nbr":0, "rows":len(df),
           "artifact_sha256":m["artifact_sha256"], "feature_version":FEATURE_VERSION}

def publish_local(folder):
    target = folder / "projection.sqlite"
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        staged = Path(temp) / "projection.sqlite"
        with closing(sqlite3.connect(staged)) as conn, conn:
            conn.execute("CREATE TABLE documents(store INTEGER, id TEXT, body TEXT NOT NULL, PRIMARY KEY(store,id))")
            conn.executemany("INSERT INTO documents VALUES (?,?,?)", ((d["store_nbr"],d["id"],
                             json.dumps(d,allow_nan=False,separators=(",",":"))) for d in documents(folder)))
        os.replace(staged, target)
    print("Published", target)

def publish_cosmos(folder, container):
    field = partition_field(container)
    pending = defaultdict(list)
    def flush(store):
        ops = [("upsert", (doc,)) for doc in pending[store]]
        container.execute_item_batch(batch_operations=ops, partition_key=partition_value(field, store))
        pending[store].clear()
    for doc in documents(folder):
        doc[field] = partition_value(field, doc["store_nbr"])
        if doc["store_nbr"] == 0:
            for key in list(pending):
                if pending[key]:
                    flush(key)
            container.upsert_item(doc)
            print("Published Cosmos marker", doc["id"], "for", doc["rows"], "forecast documents")
        else:
            store = doc["store_nbr"]
            pending[store].append(doc)
            if len(pending[store]) == 60:
                flush(store)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    p.add_argument("--backend", choices=["sqlite","cosmos"], default="sqlite")
    a=p.parse_args()
    if a.backend == "sqlite":
        publish_local(a.artifacts)
    else:
        publish_cosmos(a.artifacts, cosmos_container(create=True))
