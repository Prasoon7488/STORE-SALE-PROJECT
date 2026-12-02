"""Common input normalization and output policy used by training and the API."""
import numpy as np
import pandas as pd
from retail.contract import CATEGORICAL, FEATURES, NUMERIC

def model_frame(rows):
    frame = rows[FEATURES].copy()
    frame[NUMERIC] = frame[NUMERIC].astype("float32")
    for name in CATEGORICAL:
        frame[name] = frame[name].astype(object).where(frame[name].notna(), np.nan)
    return frame

def predict(model, rows):
    values = np.asarray(model.predict(model_frame(rows)), dtype=float)
    if values.shape != (len(rows),) or not np.isfinite(values).all():
        raise ValueError("Model returned invalid predictions")
    return np.maximum(values, 0)
