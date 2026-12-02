import argparse
from pathlib import Path
import pandas as pd
from retail.contract import digest, read_json
from retail.ml.train import validate_metrics

def verify(folder):
    m = read_json(folder / "metrics.json")
    validate_metrics(m)
    if m["artifact_sha256"] != digest(folder / "model.joblib"):
        raise ValueError("Model checksum mismatch")
    forecast = pd.read_parquet(folder / "forecasts.parquet")
    if len(forecast) != m["partitions"]["forecast"]["rows"] or forecast.id.duplicated().any():
        raise ValueError("Invalid forecast coverage")
    print(m["scope"], m["model_version"], m["quality_gate"], len(forecast), "forecast rows")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    verify(p.parse_args().folder)
