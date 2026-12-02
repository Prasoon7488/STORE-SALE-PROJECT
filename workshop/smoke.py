"""Exercise an actual HTTP port. Container mode resolves the port assigned to its own ID."""
import argparse
import json
import math
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from retail.contract import read_json
from workshop.accounts import accounts

def http(base, path, body=None, token=None, form=False):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        body = (urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
    req = urllib.request.Request(base+path, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=8) as r:
            raw = r.read()
            return r.status, json.loads(raw) if "application/json" in r.headers.get("Content-Type","") else None
    except urllib.error.HTTPError as e:
        return e.code,json.load(e)

def verify(base, users, payload):
    def check(path, expected, **kwargs):
        status, obj = http(base,path,**kwargs)
        if status != expected:
            raise AssertionError(f"{path}: expected {expected}, got {status} {obj}")
        return obj
    assert check("/health",200)["status"]=="ok"
    assert check("/ready",200)["status"]=="ready"
    check("/docs",200)
    check("/predict",401,body=payload)
    tokens = {}
    for role in ("viewer","admin","auditor"):
        tokens[role] = check("/login",200,body={"username":role,"password":users[role]},form=True)["access_token"]
    result = check("/predict",200,body=payload,token=tokens["viewer"])
    assert set(result)=={"prediction"} and math.isfinite(result["prediction"]) and result["prediction"]>=0
    repeated = check("/predict",200,body=payload,token=tokens["admin"])
    assert math.isclose(result["prediction"], repeated["prediction"], rel_tol=1e-10, abs_tol=1e-8)
    check("/predict",403,body=payload,token=tokens["auditor"])
    check("/predict",422,body={**payload,"onpromotion":-1},token=tokens["viewer"])
    args={k:v for k,v in payload.items() if k!="onpromotion"}
    published=check("/forecast?"+urllib.parse.urlencode(args),200,token=tokens["viewer"])
    meta=check("/model/info",200,token=tokens["admin"])
    assert published["model_version"]==meta["model_version"]
    print(json.dumps({"url":base,"release":meta["model_version"],"scope":meta["scope"],"request":payload,
                      "response":result,"verified_statuses":[200,401,403,422],"docs":200},indent=2))

def docker(*args):
    return subprocess.check_output(["docker",*args],text=True).strip()

def smoke_container(image, folder, payload):
    secret_names={"JWT_SECRET","USERS_JSON","COSMOS_KEY","AZURE_STORAGE_CONNECTION_STRING"}
    configured=json.loads(docker("image","inspect",image))[0]["Config"]
    assert configured["User"] not in ("","root","0")
    assert not (secret_names & {s.split("=",1)[0] for s in configured["Env"]})
    files=docker("run","--rm","--entrypoint","python",image,"-c",
                 "import pathlib; print('\\n'.join(str(p) for p in pathlib.Path('/app').rglob('*') if p.is_file()))")
    allowed={"/app/requirements-serving.txt","/app/retail/__init__.py","/app/retail/contract.py","/app/retail/inference.py",
             "/app/retail/passwords.py",*{"/app/retail/api/"+s+".py" for s in ("__init__","app","auth","store","identities")}}
    assert set(files.splitlines())==allowed, "Unexpected files in serving image"
    with tempfile.TemporaryDirectory() as tmp:
        _,users=accounts(Path(tmp),folder,os.environ.get("TRUSTED_MODEL_SHA256"))
        mounts=[]
        for name in ("model.joblib","metrics.json","projection.sqlite"):
            src=(folder/name).resolve(strict=True)
            mounts+=["--mount",f"type=bind,source={src},target=/app/artifacts/{name},readonly"]
        cid=docker("run","--detach","--publish","127.0.0.1::8000","--env-file",str(Path(tmp)/"server.env"),
                   "--env","ARTIFACT_DIR=/app/artifacts",*mounts,image)
        try:
            port=docker("port",cid,"8000/tcp").splitlines()[0].rsplit(":",1)[1]
            base="http://127.0.0.1:"+port
            deadline=time.monotonic()+150
            while time.monotonic()<deadline:
                state=json.loads(docker("inspect",cid))[0]["State"]
                if not state["Running"]:
                    raise RuntimeError("Container exited. "+docker("logs",cid))
                if state["Health"]["Status"]=="healthy":
                    break
                time.sleep(1)
            else:
                raise TimeoutError("Container readiness timed out")
            print("Verified container",cid[:12],"non-root UID",configured["User"],"and read-only artifact mounts")
            verify(base,users,payload)
        finally:
            docker("rm","-f",cid)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--image")
    mode.add_argument("--url")
    p.add_argument("--artifacts",type=Path,default=Path("artifacts"))
    p.add_argument("--client",type=Path,default=Path(".local/demo/client.json"))
    p.add_argument("--date",default="2017-08-16")
    p.add_argument("--store",type=int,default=1)
    p.add_argument("--family",default="BEVERAGES")
    p.add_argument("--promotion",type=int,default=0)
    a=p.parse_args()
    payload={"date":a.date,"store_nbr":a.store,"family":a.family,"onpromotion":a.promotion}
    if a.image:
        smoke_container(a.image,a.artifacts,payload)
    else:
        verify(a.url,read_json(a.client),payload)
