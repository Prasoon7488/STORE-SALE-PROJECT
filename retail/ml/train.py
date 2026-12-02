"""Select on an inner chronological window, then score the frozen model on every holdout row."""
import argparse
import math
import os
import platform
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error, root_mean_squared_log_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from threadpoolctl import threadpool_limits

from retail.contract import (CATEGORICAL, FEATURES, FEATURE_VERSION, NUMERIC, SEED, digest, now,
                             read_json, runtime_versions, write_json)
from retail.inference import model_frame, predict

def parts(gold, names, columns=None):
    for name in names:
        for path in sorted((gold / name).glob("*.parquet")):
            yield pd.read_parquet(path, columns=columns)

def fit_sample(gold, names, limit, manifest):
    total = sum(manifest["partitions"][n]["rows"] for n in names)
    pieces = []
    for index, batch in enumerate(parts(gold, names)):
        count = min(len(batch), max(1, math.ceil(limit * len(batch) / total)))
        pieces.append(batch.sample(n=count, random_state=SEED + index))
    result = pd.concat(pieces, ignore_index=True)
    return result.sample(n=min(limit, len(result)), random_state=SEED)

def pipeline(estimator, selected_features=FEATURES):
    numeric = [name for name in NUMERIC if name in selected_features]
    categories = [name for name in CATEGORICAL if name in selected_features]
    categorical = Pipeline([("fill", SimpleImputer(strategy="most_frequent", keep_empty_features=True)),
                            ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float32))])
    pre = ColumnTransformer([("numeric", SimpleImputer(strategy="median", keep_empty_features=True), numeric),
                             ("categorical", categorical, categories)])
    return Pipeline([("preprocessing", pre), ("regressor", estimator)])

def candidates():
    return {
        "hist_gradient_boosting": HistGradientBoostingRegressor(loss="poisson", max_iter=120, max_leaf_nodes=47,
            learning_rate=0.10, early_stopping=False, random_state=SEED),
        "extra_trees": ExtraTreesRegressor(n_estimators=24, max_depth=18, min_samples_leaf=5,
                                           n_jobs=2, random_state=SEED),
    }

def scores(y, predicted):
    return {"mae": float(mean_absolute_error(y, predicted)), "rmse": float(root_mean_squared_error(y, predicted)),
            "r2": float(r2_score(y, predicted)), "rmsle": float(root_mean_squared_log_error(y, predicted))}

def quality(metrics):
    c = metrics["candidate"]["mae"]
    return {name: bool(c < values["mae"]) for name, values in metrics["baselines"].items()}

def validate_metrics(m):
    required = {"candidate", "baselines", "partitions", "features", "target", "model_version", "feature_version",
                "seed", "libraries", "trained_at", "git_commit", "artifact_sha256", "quality_gate", "scope",
                "batch_id", "source_checksum", "pipeline_run", "selected", "selection", "fit_rows", "improvement_pct",
                "selected_features", "feature_importance", "split_policy", "metrics_by_split"}
    if missing := required.difference(m):
        raise ValueError(f"Missing metric fields {sorted(missing)}")
    if m["features"] != FEATURES or m["feature_version"] != FEATURE_VERSION or m["target"] != "sales":
        raise ValueError("Feature or target contract mismatch")
    if m["split_policy"] != "70/10/20 chronological unique dates" or not set(m["selected_features"]).issubset(FEATURES):
        raise ValueError("Invalid split or feature selection")
    p = m["partitions"]
    if not p["fit"]["end"] < p["validation"]["start"] <= p["validation"]["end"] < p["holdout"]["start"]:
        raise ValueError("Overlapping chronological windows")
    total = sum(p[name]["dates"] for name in ("fit", "validation", "holdout"))
    if (p["fit"]["dates"] != total * 7 // 10 or
            p["validation"]["dates"] != total * 8 // 10 - total * 7 // 10):
        raise ValueError("Chronological split must be 70/10/20 by unique date")
    if set(m["baselines"]) != {"median", "seven_day"}:
        raise ValueError("Both baselines are required")
    for group in [m["candidate"], *m["baselines"].values()]:
        if set(group) != {"mae", "rmse", "r2", "rmsle"} or not np.isfinite(list(group.values())).all():
            raise ValueError("Incomplete or nonfinite metrics")
    gates = quality(m)
    if m["quality_gate"] != gates or not all(gates.values()):
        raise ValueError(f"Candidate MAE must beat both baselines: {gates}")

def git_sha():
    run = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return run.stdout.strip() if run.returncode == 0 else None

def produce(gold, release, limit, scope):
    manifest = read_json(gold / "manifest.json")
    if manifest["features"] != FEATURES or manifest["feature_version"] != FEATURE_VERSION:
        raise ValueError("Incompatible Gold feature contract")
    selected_on = fit_sample(gold, ["fit"], limit, manifest)
    x = model_frame(selected_on)
    validation = pd.concat(parts(gold, ["validation"]), ignore_index=True)
    selection = {}
    for name, estimator in candidates().items():
        pipe = pipeline(estimator)
        start = time.perf_counter()
        pipe.fit(x, selected_on.sales)
        fit_time = time.perf_counter() - start
        start = time.perf_counter()
        values = predict(pipe, validation)
        elapsed = time.perf_counter() - start
        selection[name] = {"mae": float(mean_absolute_error(validation.sales, values)),
                           "fit_seconds": fit_time, "predict_rows_per_second": len(values) / elapsed,
                           "fit_rows": len(x), "input_frame_mib": float(x.memory_usage(deep=True).sum() / 2**20)}
        print("Inner validation", name, selection[name], flush=True)
    selected = min(selection, key=lambda k: selection[k]["mae"])
    full_model = pipeline(candidates()[selected]).fit(x, selected_on.sales)
    importance_rows = validation.sample(n=min(4000, len(validation)), random_state=SEED)
    baseline_mae = float(mean_absolute_error(importance_rows.sales, predict(full_model, importance_rows)))
    rng = np.random.default_rng(SEED)
    importance = {}
    for name in FEATURES:
        impacts = []
        for repeat in range(3):
            altered = importance_rows.copy()
            altered[name] = altered[name].to_numpy()[rng.permutation(len(altered))]
            impacts.append(float(mean_absolute_error(altered.sales, predict(full_model, altered)) - baseline_mae))
        importance[name] = {"mae_increase_mean": float(np.mean(impacts)),
                            "mae_increase_std": float(np.std(impacts, ddof=1))}
    important = [name for name in FEATURES if importance[name]["mae_increase_mean"] > 0.5]
    if not important:
        important = FEATURES.copy()
    reduced = pipeline(candidates()[selected], important).fit(x, selected_on.sales)
    reduced_mae = float(mean_absolute_error(validation.sales, predict(reduced, validation)))
    use_reduced = reduced_mae < selection[selected]["mae"]
    selected_features = important if use_reduced else FEATURES.copy()
    selection["feature_selection"] = {"full_validation_mae": selection[selected]["mae"],
                                      "reduced_validation_mae": reduced_mae,
                                      "reduced_accepted": use_reduced,
                                      "permutation_sample_rows": len(importance_rows)}
    del pipe, x, selected_on, full_model, reduced
    fitting = fit_sample(gold, ["fit"], limit, manifest)
    fitted = pipeline(candidates()[selected], selected_features).fit(model_frame(fitting), fitting.sales)
    training_scores = scores(fitting.sales, predict(fitted, fitting))
    validation_scores = scores(validation.sales, predict(fitted, validation))
    del validation
    probe = fitting.iloc[:12].copy()
    fit_rows = len(fitting)
    del fitting
    ytrain = np.concatenate([p.sales.to_numpy(dtype=float) for p in parts(gold, ["fit"], ["sales"])])
    dummy = DummyRegressor(strategy="median").fit(np.zeros((len(ytrain), 1), dtype=np.uint8), ytrain)
    del ytrain
    actual, preds, medians, seasonal = [], [], [], []
    for batch in parts(gold, ["holdout"]):
        base = dummy.predict(np.zeros((len(batch), 1), dtype=np.uint8))
        actual.extend([batch.sales.to_numpy(dtype=float)])
        preds.append(predict(fitted, batch))
        medians.append(base)
        seasonal.append(batch.weekday_last.fillna(float(dummy.constant_.item())).to_numpy(dtype=float))
    actual = np.concatenate(actual)
    candidate = scores(actual, np.concatenate(preds))
    baselines = {"median": scores(actual, np.concatenate(medians)), "seven_day": scores(actual, np.concatenate(seasonal))}
    run = uuid.uuid4().hex
    version = f"{scope}-{run[:12]}"
    joblib.dump(fitted, release / "model.joblib", compress=3)
    restored = joblib.load(release / "model.joblib")  # This process just wrote the artifact.
    np.testing.assert_allclose(predict(restored, probe), predict(fitted, probe), rtol=1e-12, atol=1e-12)
    metrics = {"scope": scope, "model_version": version, "pipeline_run": run, "feature_version": FEATURE_VERSION,
               "features": FEATURES, "target": "sales", "seed": SEED, "trained_at": now(), "git_commit": git_sha(),
               "batch_id": manifest["batch_id"], "source_checksum": manifest["source_checksum"],
               "libraries": runtime_versions(), "python": platform.python_version(), "selected": selected,
               "selection": selection, "fit_rows": fit_rows, "fit_cap": limit, "partitions": manifest["partitions"],
               "selected_features": selected_features, "feature_importance": importance,
               "split_policy": "70/10/20 chronological unique dates",
               "metrics_by_split": {"train_sample": training_scores, "validation": validation_scores,
                                    "test_holdout": candidate},
               "candidate": candidate, "baselines": baselines, "artifact_sha256": digest(release / "model.joblib"),
               "artifact_bytes": (release / "model.joblib").stat().st_size,
               "improvement_pct": {k: (100 * (1 - candidate["mae"]/v["mae"]) if v["mae"] else None)
                                   for k,v in baselines.items()}}
    metrics["quality_gate"] = quality(metrics)
    write_json(release / "metrics.json", metrics)
    pd.DataFrame([{"split": split, **values} for split, values in metrics["metrics_by_split"].items()]).to_csv(
        release / "metrics_by_split.csv", index=False)
    pd.DataFrame([{"feature": name, **values} for name, values in importance.items()]).sort_values(
        "mae_increase_mean", ascending=False).to_csv(release / "feature_importance.csv", index=False)
    print("Holdout", metrics["candidate"], "baseline MAEs", {k:v["mae"] for k,v in baselines.items()}, flush=True)
    future = pd.concat(parts(gold, ["forecast"]), ignore_index=True).drop(columns="sales")
    future["prediction"] = predict(restored, future)
    future["recommended_inventory"] = np.ceil(future.prediction * 1.10).astype("int64")
    future["demand_risk"] = np.where((future.onpromotion > 0) | (future.holiday == 1) | (future.payday == 1),
                                     "elevated", "standard")
    for key in ("model_version", "feature_version", "batch_id", "source_checksum", "pipeline_run"):
        future[key] = metrics[key]
    future["created_at"] = metrics["trained_at"]
    future.to_parquet(release / "forecasts.parquet", index=False)
    order = pd.read_parquet(gold / "submission_order.parquet")
    projected = future.set_index("id").prediction
    if not projected.index.is_unique or order.id.duplicated().any() or set(order.id) != set(projected.index):
        raise ValueError("Forecast and sample submission IDs differ")
    order.assign(sales=order.id.map(projected)).to_csv(release / "submission.csv", index=False)
    return metrics, future

def train(gold, out, limit=160000, scope="full"):
    gold, out = Path(gold), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise FileExistsError(f"Release directory already exists; choose a fresh --out: {out}")
    with tempfile.TemporaryDirectory(dir=out.parent) as temp, threadpool_limits(limits=2):
        stage = Path(temp) / "release"
        stage.mkdir()
        metrics, future = produce(gold, stage, limit, scope)
        stage.rename(out)
    # A failed release retains its measurements for diagnosis and is never published to Gold.
    validate_metrics(metrics)
    releases = gold / "releases"
    releases.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=releases) as temp:
        bundle = Path(temp) / "release"
        bundle.mkdir()
        for name in ("metrics.json", "forecasts.parquet"):
            shutil.copyfile(out / name, bundle / name)
        future.groupby("store_nbr")[["prediction", "recommended_inventory"]].sum().to_parquet(bundle / "store_summary.parquet")
        os.rename(bundle, releases / metrics["model_version"])
    return metrics

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--gold", type=Path)
    src.add_argument("--lake", type=Path)
    p.add_argument("--out", type=Path, default=Path("artifacts"))
    p.add_argument("--fit-cap", type=int, default=160000)
    p.add_argument("--scope", choices=["full", "fixture"], required=True)
    a = p.parse_args()
    if a.fit_cap < 1:
        p.error("--fit-cap must be positive")
    location = a.gold or (a.lake / read_json(a.lake / "current.json")["gold"])
    train(location, a.out, a.fit_cap, a.scope)
