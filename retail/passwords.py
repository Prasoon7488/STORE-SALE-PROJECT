"""Salted scrypt hashes shared by the provisioning CLI and login."""
import base64
import hashlib
import hmac
import secrets

def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64*1024**2)
    return "$".join(["scrypt",base64.b64encode(salt).decode(),base64.b64encode(key).decode()])

def matches(password, encoded):
    scheme, salt, _ = encoded.split("$")
    return scheme == "scrypt" and hmac.compare_digest(encoded, password_hash(password, base64.b64decode(salt)))
