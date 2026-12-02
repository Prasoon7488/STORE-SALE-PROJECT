import math
import os
from datetime import datetime,timedelta,timezone
import jwt
import pytest
from retail.api.auth import AUDIENCE,ISSUER

def header(client,role,users):
    result=client.post("/login",data={"username":role,"password":users[role]})
    assert result.status_code==200 and result.json()["token_type"]=="bearer"
    return {"Authorization":"Bearer "+result.json()["access_token"]}

@pytest.mark.parametrize("role",["admin","viewer"])
def test_prediction_contract_and_business_lookup(client,settings,payload,role):
    h=header(client,role,settings[1])
    result=client.post("/predict",json=payload,headers=h)
    assert result.status_code==200 and set(result.json())=={"prediction"}
    assert result.json()["prediction"]==120.0 and math.isfinite(result.json()["prediction"])
    assert client.get("/health").status_code==client.get("/ready").status_code==client.get("/docs").status_code==200
    query={k:v for k,v in payload.items() if k!="onpromotion"}
    business=client.get("/forecast",params=query,headers=h)
    assert business.status_code==200 and business.json()["recommended_inventory"]==132
    assert client.get("/model/info",headers=h).status_code==(200 if role=="admin" else 403)

@pytest.mark.parametrize("token_kind",["missing","malformed","wrong_signature","expired","wrong_audience","unknown_subject"])
def test_authentication_returns_401(client,payload,token_kind):
    now=datetime.now(timezone.utc)
    claims={"sub":"viewer","role":"viewer","iss":ISSUER,"aud":AUDIENCE,"iat":now-timedelta(minutes=2),
            "exp":now+timedelta(minutes=10)}
    secret=os.environ["JWT_SECRET"]
    if token_kind=="expired":
        claims["exp"]=now-timedelta(seconds=1)
    if token_kind=="wrong_audience":
        claims["aud"]="other-api"
    if token_kind=="unknown_subject":
        claims["sub"]="absent"
    token=jwt.encode(claims,(secret+"x") if token_kind=="wrong_signature" else secret,algorithm="HS256")
    if token_kind=="malformed":
        token="invalid.token"
    h={} if token_kind=="missing" else {"Authorization":"Bearer "+token}
    result=client.post("/predict",json=payload,headers=h)
    assert result.status_code==401 and result.headers["www-authenticate"]=="Bearer" and "detail" in result.json()

def test_real_but_unpermitted_identity_and_wrong_password(client,settings,payload):
    result=client.post("/predict",json=payload,headers=header(client,"auditor",settings[1]))
    assert result.status_code==403 and result.json()["detail"]
    assert client.post("/login",data={"username":"viewer","password":"incorrect"}).status_code==401

@pytest.mark.parametrize("change",[{"date":"2017-02-30"},{"date":1234},{"family":""},{"store_nbr":"1"},
    {"onpromotion":-1},{"onpromotion":True},{"sales":50}, {"remove":"family"}])
def test_invalid_payload_returns_422(client,settings,payload,change):
    if "remove" in change:
        payload.pop(change["remove"])
    else:
        payload.update(change)
    result=client.post("/predict",json=payload,headers=header(client,"viewer",settings[1]))
    assert result.status_code==422 and result.json()["detail"]

def test_outside_release_coverage(client,settings,payload):
    result=client.post("/predict",json={**payload,"date":"2025-08-31"},headers=header(client,"viewer",settings[1]))
    assert result.status_code==404
