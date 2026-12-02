import copy
import joblib
import numpy as np
import pandas as pd
import pytest
from retail.contract import FEATURES, digest, read_json
from retail.inference import predict
from retail.ml.train import train, validate_metrics
from workshop.fixtures import gold_fixture

@pytest.fixture(scope="module")
def release(tmp_path_factory):
    root=tmp_path_factory.mktemp("model")
    gold_fixture(root/"gold")
    train(root/"gold",root/"bundle",scope="fixture")
    return root

def test_real_model_and_both_mae_gates(release):
    folder=release/"bundle"
    m=read_json(folder/"metrics.json")
    validate_metrics(m)
    assert m["candidate"]["mae"] < min(b["mae"] for b in m["baselines"].values())
    assert m["artifact_sha256"]==digest(folder/"model.joblib")
    p=m["partitions"]
    assert p["fit"]["end"] < p["validation"]["start"] <= p["validation"]["end"] < p["holdout"]["start"]
    assert m["split_policy"]=="70/10/20 chronological unique dates"
    assert m["metrics_by_split"]["test_holdout"]==m["candidate"]
    assert set(m["selected_features"]).issubset(FEATURES)
    assert set(m["feature_importance"])==set(FEATURES)
    assert set(m["metrics_by_split"])=={"train_sample", "validation", "test_holdout"}
    assert m["partitions"]["fit"]["dates"]==int(sum(m["partitions"][name]["dates"] for name in ("fit", "validation", "holdout"))*0.7)
    model=joblib.load(folder/"model.joblib")
    forecast=pd.read_parquet(folder/"forecasts.parquet")
    assert list(model.feature_names_in_)==FEATURES
    y=predict(model,forecast)
    assert np.isfinite(y).all() and (y>=0).all()
    np.testing.assert_array_equal(y,predict(model,forecast))
    np.testing.assert_allclose(y,forecast.prediction,rtol=1e-10)
    submission=pd.read_csv(folder/"submission.csv")
    ids=pd.read_parquet(release/"gold/submission_order.parquet").id
    assert list(submission.columns)==["id","sales"] and submission.id.tolist()==ids.tolist()
    np.testing.assert_allclose(submission.sales,forecast.set_index("id").prediction.loc[ids])

def test_gate_recomputes_metrics_and_checks_metadata(release):
    m=read_json(release/"bundle/metrics.json")
    corrupted=copy.deepcopy(m)
    corrupted["candidate"]["mae"]=m["baselines"]["median"]["mae"]
    with pytest.raises(ValueError,match="beat both"):
        validate_metrics(corrupted)
    del m["libraries"]
    with pytest.raises(ValueError,match="Missing metric fields"):
        validate_metrics(m)
