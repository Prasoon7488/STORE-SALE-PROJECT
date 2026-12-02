"""Versioned interfaces shared by data, training and serving."""
import hashlib
import json
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

FEATURE_VERSION = "favorita-direct-v2"
HORIZON = 16
SEED = 42
KEY = ["date", "store_nbr", "family"]
TABLES = {
    "train": ["id", "date", "store_nbr", "family", "sales", "onpromotion"],
    "test": ["id", "date", "store_nbr", "family", "onpromotion"],
    "stores": ["store_nbr", "city", "state", "type", "cluster"],
    "transactions": ["date", "store_nbr", "transactions"],
    "oil": ["date", "dcoilwtico"],
    "holidays_events": ["date", "type", "locale", "locale_name", "description", "transferred"],
    "sample_submission": ["id", "sales"],
}
NUMERIC = ["day", "month", "year", "dow", "weekend", "payday", "horizon", "onpromotion",
           "holiday", "oil_asof", "lag7", "lag14", "lag28", "weekday_last", "weekday_avg",
           "mean7", "std7", "mean28", "std28"]
CATEGORICAL = ["store_code", "family", "city", "state", "store_type", "cluster_code"]
FEATURES = NUMERIC + CATEGORICAL
LIBRARIES = ("scikit-learn", "numpy", "pandas", "scipy", "joblib", "threadpoolctl")

def runtime_versions():
    return {name: version(name) for name in LIBRARIES}

def now():
    return datetime.now(timezone.utc).isoformat()

def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")

def split_dates(dates):
    from pandas import DatetimeIndex
    ordered = DatetimeIndex(dates).unique().sort_values()
    cut = len(ordered) * 4 // 5
    if cut < 2 or cut == len(ordered):
        raise ValueError("At least three distinct labeled dates are required")
    train, holdout = ordered[:cut], ordered[cut:]
    assert train.max() < holdout.min()
    return train, holdout

def three_way_split(dates):
    from pandas import DatetimeIndex
    ordered = DatetimeIndex(dates).unique().sort_values()
    train_end = len(ordered) * 7 // 10
    validation_end = len(ordered) * 8 // 10
    if train_end < 2 or validation_end <= train_end or validation_end == len(ordered):
        raise ValueError("At least ten distinct labeled dates are required")
    train, validation, test = ordered[:train_end], ordered[train_end:validation_end], ordered[validation_end:]
    assert train.max() < validation.min() and validation.max() < test.min()
    return train, validation, test
