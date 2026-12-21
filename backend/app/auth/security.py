"""Password hashing (scrypt), access tokens (JWT HS256) and refresh secrets."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
import uuid

from app.auth.settings import platform_settings

# OWASP-recommended scrypt cost (32 MiB per hash).
_N, _R, _P = 2**15, 8, 3
_MAXMEM = 64 * 1024 * 1024


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32,
    )
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


# Verified against when the account does not exist, so response time does not
# reveal which e-mail addresses are registered.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    scheme, n, r, p, salt, digest = (stored or _DUMMY_HASH).split("$")
    if scheme != "scrypt":
        return False
    actual = hashlib.scrypt(
        password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
        maxmem=_MAXMEM, dklen=32,
    )
    return hmac.compare_digest(actual, _unb64(digest)) and stored is not None


class InvalidToken(Exception):
    """The access token is malformed, forged or expired."""


def _sign(message: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest())


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT", "kid": platform_settings.auth_jwt_kid}
    claims = {
        "sub": str(user_id), "role": role, "iat": now,
        "exp": now + platform_settings.access_token_ttl_sec,
    }
    message = ".".join(
        _b64(json.dumps(part, separators=(",", ":")).encode()) for part in (header, claims)
    )
    return f"{message}.{_sign(message, platform_settings.auth_jwt_secret)}"


def decode_access_token(token: str) -> dict:
    try:
        head, body, signature = token.split(".")
        header = json.loads(_unb64(head))
        # The algorithm is fixed; the header only selects the key.
        secret = platform_settings.verify_keys().get(header.get("kid"))
        if header.get("alg") != "HS256" or not secret:
            raise InvalidToken("unknown signing key")
        if not hmac.compare_digest(_sign(f"{head}.{body}", secret), signature):
            raise InvalidToken("bad signature")
        claims = json.loads(_unb64(body))
        if int(claims["exp"]) <= time.time():
            raise InvalidToken("expired")
        claims["sub"] = uuid.UUID(claims["sub"])
        claims["iat"] = int(claims["iat"])
        return claims
    except InvalidToken:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, binascii.Error) as exc:
        raise InvalidToken("malformed token") from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
