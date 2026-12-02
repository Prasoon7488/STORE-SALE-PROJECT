"""Create disposable workshop identities. Passwords stay in a separate local client file."""
import argparse
import json
import os
import secrets
from pathlib import Path
from retail.passwords import password_hash
from retail.contract import digest

def accounts(folder, artifacts, expected_hash=None):
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/"server.env").exists() or (folder/"client.json").exists():
        raise FileExistsError("Choose a fresh --out to avoid replacing existing local credentials")
    passwords={name:secrets.token_urlsafe(24) for name in ("viewer","admin","auditor")}
    users={name:{"role":name,"hash":password_hash(value)} for name,value in passwords.items()}
    env={"JWT_SECRET":secrets.token_urlsafe(48),"USERS_JSON":json.dumps(users,separators=(",",":")),
         "MODEL_SHA256":expected_hash or digest(artifacts/"model.joblib"),"ARTIFACT_DIR":artifacts.as_posix(),
         "PROJECTION_BACKEND":"sqlite"}
    for file,content in [("server.env","".join(f"{k}={v}\n" for k,v in env.items())),
                         ("client.json",json.dumps(passwords))]:
        fd=os.open(folder/file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            stream.write(content)
    return env,passwords

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--artifacts",type=Path,default=Path("artifacts"))
    p.add_argument("--out",type=Path,default=Path(".local/demo"))
    a=p.parse_args()
    accounts(a.out,a.artifacts)
    print("Created server.env and client.json in",a.out)
