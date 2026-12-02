import pytest
from fastapi.testclient import TestClient
from retail.api.app import create_app
from retail.api.publish import publish_local
from workshop.accounts import accounts
from workshop.fixtures import serving_fixture

@pytest.fixture(scope="module")
def release(tmp_path_factory):
    root=tmp_path_factory.mktemp("api")
    path=root/"release"
    serving_fixture(path)
    publish_local(path)
    env,users=accounts(root/"credentials",path)
    return path,env,users

@pytest.fixture
def settings(release,monkeypatch):
    path,env,users=release
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    return path,users

@pytest.fixture
def client(settings):
    with TestClient(create_app()) as test_client:
        yield test_client

@pytest.fixture
def payload():
    return {"date":"2017-08-16","store_nbr":1,"family":"BREAD/BAKERY","onpromotion":0}
