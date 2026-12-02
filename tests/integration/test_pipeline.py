import os
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from retail.api.app import create_app
from retail.api.publish import publish_local
from retail.data.prepare import prepare
from retail.ml.train import train
from retail.ml.verify import verify
from workshop.accounts import accounts
from workshop.fixtures import raw_fixture

def test_published_batch_prediction_matches_online(tmp_path,monkeypatch):
    if "RETAIL_TEST_BUNDLE" in os.environ:
        path=Path(os.environ["RETAIL_TEST_BUNDLE"])
    else:
        raw_fixture(tmp_path/"raw")
        gold=prepare(tmp_path/"raw",tmp_path/"lake")
        path=tmp_path/"release"
        train(gold,path,scope="fixture")
        publish_local(path)
    verify(path)
    env,users=accounts(tmp_path/"accounts",path)
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    sample=pd.read_parquet(path/"forecasts.parquet").iloc[0]
    payload={"date":sample.date.date().isoformat(),"store_nbr":int(sample.store_nbr),"family":sample.family,
             "onpromotion":int(sample.onpromotion)}
    with TestClient(create_app()) as client:
        token=client.post("/login",data={"username":"viewer","password":users["viewer"]}).json()["access_token"]
        result=client.post("/predict",json=payload,headers={"Authorization":"Bearer "+token})
        assert result.status_code==200
        np.testing.assert_allclose(result.json()["prediction"],sample.prediction,rtol=1e-10)
