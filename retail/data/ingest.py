"""Byte-preserving Bronze ingestion and typed Silver validation."""
import csv
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from retail.contract import KEY, TABLES, digest, now, read_json, write_json

UNIQUE = {"train": KEY, "test": KEY, "stores": ["store_nbr"], "transactions": ["date", "store_nbr"],
          "oil": ["date"], "holidays_events": TABLES["holidays_events"], "sample_submission": ["id"]}
INTEGER = {"store_nbr", "id", "cluster", "transactions", "onpromotion"}
TEXT = {"city", "state", "type", "family", "locale", "locale_name", "description"}

def publish_dir(stage, dest):
    try:
        stage.rename(dest)
    except OSError:
        if not dest.is_dir():
            raise

def bronze(source, lake):
    source, lake = Path(source), Path(lake)
    parent = lake / "bronze"
    parent.mkdir(parents=True, exist_ok=True)
    hashes = {name: digest(source / f"{name}.csv") for name in sorted(TABLES)}
    checksum = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    batch = checksum[:20]
    dest = parent / batch
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            stage = Path(tmp) / "batch"
            stage.mkdir()
            files = {}
            for name, sha in hashes.items():
                filename = f"{name}.csv"
                path = stage / filename
                shutil.copyfile(source / filename, path)
                if digest(path) != sha:
                    raise ValueError(f"Source changed during ingestion: {filename}")
                with path.open(encoding="utf-8-sig", newline="") as f:
                    rows = csv.reader(f)
                    next(rows)
                    count = sum(1 for _ in rows)
                files[name] = {"filename": filename, "source": str((source / filename).resolve()),
                               "rows": count, "bytes": path.stat().st_size, "sha256": sha}
            write_json(stage / "manifest.json", {"batch_id": batch, "ingested_at": now(),
                       "source_checksum": checksum, "files": files})
            publish_dir(stage, dest)
    for name, sha in hashes.items():
        if digest(dest / f"{name}.csv") != sha:
            raise ValueError(f"Bronze integrity failure: {name}")
    return dest

def clean(name, raw, references):
    expected = TABLES[name]
    if set(raw.columns) != set(expected) or len(raw.columns) != len(expected):
        raise ValueError(f"{name}: required columns {expected}, received {list(raw.columns)}")
    data = raw[expected].copy()
    reasons = np.full(len(raw), "", dtype=object)

    def reject(mask, error):
        # Retain the first violated rule and the entire original record.
        idx = np.asarray(pd.Series(mask, index=data.index).fillna(True), dtype=bool) & (reasons == "")
        reasons[idx] = error

    for col in expected:
        if col == "date":
            data[col] = pd.to_datetime(raw[col], format="%Y-%m-%d", errors="coerce")
            reject(data[col].isna(), "INVALID_DATE")
        elif col in INTEGER or col in {"sales", "dcoilwtico"}:
            values = pd.to_numeric(raw[col], errors="coerce")
            missing_allowed = raw[col].isna() if col == "dcoilwtico" else False
            invalid = ~np.isfinite(values) & ~np.asarray(missing_allowed)
            if col != "dcoilwtico":
                invalid |= values < (1 if col in {"store_nbr", "cluster"} else 0)
            if col in INTEGER:
                invalid |= (values % 1 != 0) | (values > np.iinfo(np.int32).max)
            reject(invalid, "INVALID_" + col.upper())
            data[col] = values
        elif col == "transferred":
            data[col] = raw[col].astype("string").str.lower().map({"true": True, "false": False})
            reject(data[col].isna(), "INVALID_TRANSFERRED")
        elif col in TEXT:
            data[col] = raw[col].astype("string").str.strip()
            if col == "family":
                data[col] = data[col].str.upper()
            reject(data[col].isna() | data[col].eq(""), "EMPTY_" + col.upper())
    if name == "holidays_events":
        reject(~data["locale"].isin(["National", "Regional", "Local"]), "UNKNOWN_LOCALE")
        reject(~data["type"].isin(["Holiday", "Transfer", "Bridge", "Additional", "Event", "Work Day"]),
               "UNKNOWN_EVENT_TYPE")
    if "store_nbr" in data and name != "stores":
        reject(~data.store_nbr.isin(references["stores"]), "UNKNOWN_STORE")
    if name == "test":
        reject(~data.family.isin(references["families"]), "UNKNOWN_FAMILY")
        reject(data.id.isin(references["train_ids"]), "OVERLAPPING_ID")
        reject(data.date <= references["last_train"], "TEST_BEFORE_ORIGIN")
    if name == "sample_submission":
        reject(~data.id.isin(references["test_ids"]), "UNKNOWN_TEST_ID")
    exact = data.duplicated()
    reject(exact, "EXACT_DUPLICATE")
    for key in ([UNIQUE[name], ["id"]] if name in {"train", "test"} else [UNIQUE[name]]):
        distinct = data.loc[~exact]
        conflicts = distinct.duplicated(key, keep=False)
        reject(data.index.isin(distinct.index[conflicts]), "DUPLICATE_KEY")
    good = data.loc[reasons == ""].copy()
    for col in INTEGER.intersection(good.columns):
        good[col] = good[col].astype("int32")
    if "transferred" in good:
        good["transferred"] = good["transferred"].astype(bool)
    bad = raw.loc[reasons != ""].copy()
    bad["error_code"] = reasons[reasons != ""]
    return good, bad

def silver(bronze_dir, lake):
    manifest = read_json(bronze_dir / "manifest.json")
    parent = Path(lake) / "silver"
    parent.mkdir(parents=True, exist_ok=True)
    dest = parent / manifest["batch_id"]
    if not dest.exists():
        refs, profile = {}, {}
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            stage = Path(tmp) / "validated"
            (stage / "quarantine").mkdir(parents=True)
            for name in ("stores", "train", "test", "transactions", "oil", "holidays_events", "sample_submission"):
                raw = pd.read_csv(bronze_dir / f"{name}.csv", dtype="string", keep_default_na=False,
                                  na_values=[""])
                good, bad = clean(name, raw, refs)
                good.to_parquet(stage / f"{name}.parquet", index=False)
                bad.to_parquet(stage / "quarantine" / f"{name}.parquet", index=False)
                profile[name] = {"input_rows": len(raw), "columns": len(raw.columns), "accepted": len(good),
                    "quarantined": len(bad), "errors": {str(k): int(v) for k,v in bad.error_code.value_counts().items()},
                    "dtypes": good.dtypes.astype(str).to_dict(), "nulls": raw.isna().sum().astype(int).to_dict(),
                    "date_range": [str(good.date.min().date()), str(good.date.max().date())] if "date" in good and len(good) else None}
                if name == "stores":
                    refs["stores"] = good.store_nbr.unique()
                if name == "train":
                    refs.update(families=good.family.unique(), train_ids=good.id.to_numpy(), last_train=good.date.max())
                if name == "test":
                    refs["test_ids"] = good.id.to_numpy()
                if name == "sample_submission":
                    profile[name]["missing_test_ids"] = len(pd.Index(refs["test_ids"]).difference(good.id))
                del raw, good, bad
            write_json(stage / "profile.json", profile)
            publish_dir(stage, dest)
    profile = read_json(dest / "profile.json")
    if any(p["quarantined"] or p.get("missing_test_ids") for p in profile.values()):
        raise ValueError(f"Silver validation failed. Inspect {dest / 'quarantine'} and profile.json")
    return dest

def write_pointer(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as out:
        json.dump(value, out)
        name = out.name
    os.replace(name, path)
