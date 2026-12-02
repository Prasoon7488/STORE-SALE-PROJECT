"""Local workshop identities. Only salted password hashes are supplied to the service."""
import base64
import json
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from retail.passwords import matches, password_hash

ISSUER = "store-sale-project"
AUDIENCE = "retail-api"
TOKEN_MINUTES = 30
bearer = OAuth2PasswordBearer(tokenUrl="/login")

def settings():
    secret = os.environ["JWT_SECRET"]
    if len(secret.encode()) < 32:
        raise ValueError("JWT_SECRET requires at least 32 bytes")
    if os.environ.get("AUTH_BACKEND","env") == "cosmos":
        from retail.api.identities import CosmosUsers
        return secret, CosmosUsers()
    users = json.loads(os.environ["USERS_JSON"])
    if not users:
        raise ValueError("Configure at least one hashed identity")
    for name, entry in users.items():
        if not name or not entry.get("role") or len(entry["hash"].split("$")) != 3:
            raise ValueError("Invalid identity configuration")
        scheme, salt, key = entry["hash"].split("$")
        if scheme != "scrypt" or len(base64.b64decode(salt, validate=True)) != 16 or len(base64.b64decode(key, validate=True)) != 64:
            raise ValueError("Invalid scrypt hash")
    return secret, users

def unauthorized():
    return HTTPException(401, "Invalid credentials or bearer token", headers={"WWW-Authenticate":"Bearer"})

def issue(secret, username, role):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub":username,"role":role,"iss":ISSUER,"aud":AUDIENCE,"iat":now,
                       "exp":now + timedelta(minutes=TOKEN_MINUTES)}, secret, algorithm="HS256")

def allowed(*roles):
    def check(request: Request, token: str = Depends(bearer)):
        try:
            claims = jwt.decode(token, request.app.state.secret, algorithms=["HS256"], audience=AUDIENCE,
                                issuer=ISSUER, options={"require":["exp","iat","sub","role","aud","iss"]})
            user = request.app.state.users.get(claims["sub"])
            if not user or user["role"] != claims["role"]:
                raise unauthorized()
        except jwt.InvalidTokenError:
            raise unauthorized() from None
        if claims["role"] not in roles:
            raise HTTPException(403, "Role lacks permission")
        return claims["sub"]
    return check
