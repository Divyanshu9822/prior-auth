"""Signing in to the EHR as a system, the way SMART Backend Services describes it. The app proves
who it is with a private key, and gets a short-lived token that can only read."""

import base64
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.hashes import SHA384
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from prior_auth.web import NoAnswer, fetch_json

ASSERTION = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
EARLY = 60


def _plain(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode()


def signed_claim(key: RSAPrivateKey, key_id: str, client_id: str, url: str) -> str:
    now = int(time.time())
    head = {"alg": "RS384", "typ": "JWT", "kid": key_id}
    claim = {
        "iss": client_id, "sub": client_id, "aud": url, "jti": str(uuid4()),
        "iat": now, "exp": now + 240,
    }  # fmt: skip
    text = ".".join(_plain(json.dumps(part).encode()) for part in (head, claim))
    return f"{text}.{_plain(key.sign(text.encode(), PKCS1v15(), SHA384()))}"


class SystemToken:
    """Asks for a new token shortly before the old one runs out."""

    def __init__(
        self, url: str, client_id: str, key_file: Path, key_id: str, scopes: str
    ) -> None:  # fmt: skip
        parts = urlsplit(url)
        if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("The EHR's sign-in address must start with https.")
        key = load_pem_private_key(key_file.read_bytes(), None)
        if not isinstance(key, RSAPrivateKey):
            raise ValueError("The EHR key must be an RSA key.")
        self.url, self.client_id, self.key, self.key_id = url, client_id, key, key_id
        self.scopes = scopes
        self.token, self.good_until = "", 0.0

    def __call__(self) -> str:
        if time.monotonic() >= self.good_until:
            self._renew()
        return self.token

    def _renew(self) -> None:
        body = {
            "grant_type": "client_credentials",
            "scope": self.scopes,
            "client_assertion_type": ASSERTION,
            "client_assertion": signed_claim(self.key, self.key_id, self.client_id, self.url),
        }
        answer: Any = fetch_json(
            self.url,
            most=100_000,
            seconds=30,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            body=urlencode(body).encode(),
        )
        try:
            token, lasts = str(answer["access_token"]), float(answer.get("expires_in", 300))
        except KeyError, TypeError, ValueError, AttributeError:
            raise NoAnswer("the EHR gave no token", 0) from None
        if not token.isascii() or not token.isprintable():
            raise NoAnswer("the EHR gave no token", 0)
        self.token, self.good_until = token, time.monotonic() + max(lasts - EARLY, 0)


def token_from(
    url: str, client_id: str, key_file: Path, key_id: str, scopes: str
) -> Callable[[], str] | None:
    """Open test servers need no token."""
    return SystemToken(url, client_id, key_file, key_id, scopes) if url else None
