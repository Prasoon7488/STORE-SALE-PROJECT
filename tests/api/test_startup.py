import shutil
import joblib
import pytest
from fastapi.testclient import TestClient
from retail.api.app import create_app
from retail.api.store import CosmosStore, document_id
from retail.api.publish import publish_cosmos
from retail.contract import read_json, write_json

def test_missing_model_prevents_readiness(settings,tmp_path,monkeypatch):
    shutil.copy(settings[0]/"metrics.json",tmp_path/"metrics.json")
    monkeypatch.setenv("ARTIFACT_DIR",str(tmp_path))
    with pytest.raises(FileNotFoundError), TestClient(create_app()):
        pass

@pytest.mark.parametrize("fault",["digest","version","features"])
def test_untrusted_or_incompatible_release_rejected_before_load(settings,tmp_path,monkeypatch,fault):
    path=settings[0]
    shutil.copy(path/"model.joblib",tmp_path/"model.joblib")
    m=read_json(path/"metrics.json")
    if fault=="version":
        m["libraries"]["scikit-learn"]="incompatible"
    if fault=="features":
        m["features"].reverse()
    if fault=="digest":
        monkeypatch.setenv("MODEL_SHA256","0"*64)
    write_json(tmp_path/"metrics.json",m)
    monkeypatch.setenv("ARTIFACT_DIR",str(tmp_path))
    monkeypatch.setattr(joblib,"load",lambda *args:pytest.fail("Unsafe artifact was loaded"))
    with pytest.raises(ValueError,match="checksum|metadata"),TestClient(create_app()):
        pass

def test_pipeline_is_loaded_once_for_multiple_requests(settings,monkeypatch):
    original=joblib.load
    calls=[]
    def counted(path):
        calls.append(path)
        return original(path)
    monkeypatch.setattr(joblib,"load",counted)
    with TestClient(create_app()) as client:
        token=client.post("/login",data={"username":"viewer","password":settings[1]["viewer"]}).json()["access_token"]
        for _ in range(2):
            r=client.post("/predict",json={"date":"2017-08-16","store_nbr":1,"family":"BEVERAGES","onpromotion":2},
                          headers={"Authorization":"Bearer "+token})
            assert r.status_code==200
    assert calls==[settings[0]/"model.joblib"]

@pytest.mark.parametrize("field",["store_nbr","product_id"])
def test_cosmos_partition_id_and_marker_written_last(settings,field):
    rows={}
    class MemoryContainer:
        def read(self):
            return {"partitionKey":{"paths":["/"+field]}}
        def execute_item_batch(self, batch_operations, partition_key):
            for operation,(doc,) in batch_operations:
                assert operation=="upsert" and doc[field]==partition_key
                rows[(partition_key,doc["id"])]=doc
        def upsert_item(self,doc):
            assert len(rows)==doc["rows"]
            rows[(doc[field],doc["id"])]=doc
        def read_item(self,item,partition_key):
            return rows[(partition_key,item)]
    container=MemoryContainer()
    publish_cosmos(settings[0],container)
    store=CosmosStore(container)
    identifier=document_id("mock-fixed-v1","2017-08-16","BREAD/BAKERY")
    assert "/" not in identifier and store.read(identifier,1)["features"]["family"]=="BREAD/BAKERY"
