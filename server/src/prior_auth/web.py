"""Asking other systems for data. No redirects, no proxies, and never more than the caller allows."""

import json
import ssl
from collections.abc import Mapping
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class NoAnswer(Exception):
    """The other side did not answer, refused, or sent too much. The text never holds what it sent."""

    def __init__(self, why: str, status: int | None = None) -> None:
        super().__init__(why)
        self.status = status


class _StayHere(HTTPRedirectHandler):
    def redirect_request(self, *_: Any) -> None:
        return None


_open = build_opener(ProxyHandler({}), _StayHere()).open


def origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname or "", parts.port


def fetch(
    url: str, *, most: int, seconds: float, headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[bytes, str]:  # fmt: skip
    """Returns the answer and its media type."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise NoAnswer("not a web address")
    request = Request(url, data=body, headers=dict(headers or {}))  # noqa: S310
    try:
        with _open(request, timeout=seconds) as answer:
            content: bytes = answer.read(most + 1)
            kind = answer.headers.get_content_type()
    except HTTPError as error:
        raise NoAnswer(f"answered {error.code}", error.code) from None
    except (OSError, HTTPException, ssl.SSLError, ValueError) as error:
        raise NoAnswer(type(error).__name__) from None
    if len(content) > most:
        raise NoAnswer("too large")
    return content, kind


def fetch_json(url: str, **options: Any) -> Any:
    content, _ = fetch(url, **options)
    try:
        return json.loads(content)
    except ValueError:
        raise NoAnswer("not JSON") from None
