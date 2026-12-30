"""Talks to the local AI with the common OpenAI-style API, so llama.cpp, Ollama and others all fit.
Patient text goes only to an address inside this computer or the private network."""

import json
import socket
import time
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

from prior_auth.web import NoAnswer, fetch_json

LONGEST_ANSWER = 2_000_000
SECONDS = 600


class NotPrivate(ValueError):
    """The AI address is on the public internet."""


@dataclass(frozen=True, slots=True)
class Answer:
    content: dict[str, Any]
    seconds: float


def check_private(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise NotPrivate("The AI address is not a web address.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        found = {str(place[4][0]) for place in socket.getaddrinfo(parts.hostname, port)}
    except OSError:
        raise NoAnswer("the AI address cannot be found") from None
    for address in found:
        place = ip_address(address.partition("%")[0])
        if place.is_global or not (place.is_private or place.is_loopback or place.is_link_local):
            raise NotPrivate("The AI must run on this computer or in the private network.")


class LocalAi:
    def __init__(self, url: str, model: str) -> None:
        self.url, self.model = url.rstrip("/"), model

    def ask(self, prompt: str, schema: dict[str, Any], longest: int = 3000) -> Answer:
        """The answer always has the shape of the schema, or this raises NoAnswer."""
        check_private(self.url)
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "seed": 1,
            "max_tokens": longest,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema, "strict": True},
            },
            "chat_template_kwargs": {"enable_thinking": False},
        }
        begin = time.monotonic()
        reply = fetch_json(
            f"{self.url}/chat/completions",
            most=LONGEST_ANSWER,
            seconds=SECONDS,
            headers={"Content-Type": "application/json"},
            body=json.dumps(body).encode(),
        )
        try:
            content = json.loads(reply["choices"][0]["message"]["content"])
        except KeyError, IndexError, TypeError, ValueError:
            raise NoAnswer("the AI's answer was cut off or broken") from None
        if not isinstance(content, dict):
            raise NoAnswer("the AI's answer has the wrong shape")
        return Answer(content, time.monotonic() - begin)
