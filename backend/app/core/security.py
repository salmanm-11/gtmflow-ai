"""Password hashing, opaque session tokens and HMAC helpers."""

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import unquote

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("timing-equaliser")
MAX_SKEW_SECONDS = 300


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Verify against a dummy hash for unknown users so timing does not reveal accounts."""
    try:
        return _hasher.verify(hashed or _DUMMY_HASH, password) and hashed is not None
    except (VerificationError, InvalidHashError):
        return False


def new_session_token() -> tuple[str, str]:
    """Return (token for the client, hash for the database)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def derive_webhook_secret(workspace_id: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"lead-webhook:{workspace_id}".encode(), hashlib.sha256).hexdigest()


def sign_payload(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify_payload(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    if not _fresh(timestamp, 1):
        return False
    return hmac.compare_digest(sign_payload(secret, timestamp, body), signature)


def hubspot_signature_v3(secret: str, method: str, uri: str, body: bytes, timestamp: str) -> str:
    """HubSpot v3: base64(HMAC-SHA256(secret, method + decoded uri + body + timestamp))."""
    path, _, query = uri.partition("?")
    decoded = unquote(path) + (f"?{unquote(query)}" if query else "")
    raw = method.upper().encode() + decoded.encode() + body + timestamp.encode()
    return base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()


def verify_hubspot_v3(
    secret: str, method: str, uri: str, body: bytes, timestamp: str, signature: str
) -> bool:
    if not secret or not _fresh(timestamp, 1000):
        return False
    return hmac.compare_digest(hubspot_signature_v3(secret, method, uri, body, timestamp), signature)


def _fresh(timestamp: str, units_per_second: int) -> bool:
    try:
        return abs(time.time() - int(timestamp) / units_per_second) <= MAX_SKEW_SECONDS
    except (TypeError, ValueError):
        return False
