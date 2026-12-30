"""Talks to the local AI with the common OpenAI-style API, so llama.cpp, Ollama and others all fit.
Patient text goes only to this computer or the private network, and over a network only encrypted."""

import json
import time
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Any

from prior_auth.web import NoAnswer, check_encrypted, fetch_json

LONGEST_ANSWER = 2_000_000
SECONDS = 600
PRIVATE = [
    ip_network(network)
    for network in (
        "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7",
    )
]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Answer:
    content: dict[str, Any]
    seconds: float


def is_private(address: str) -> bool:
    """Only the ranges set aside for this. An address that wraps a public one is in none of them."""
    place = ip_address(address.partition("%")[0])
    if isinstance(place, IPv6Address) and place.ipv4_mapped:
        place = place.ipv4_mapped
    return any(place in network for network in PRIVATE)


class LocalAi:
    def __init__(self, url: str, model: str) -> None:
        check_encrypted(url, "AI")
        self.url, self.model = url.rstrip("/"), model

    def ask(
        self, prompt: str, schema: dict[str, Any], longest: int = 3000, seconds: float = SECONDS
    ) -> Answer:
        """The answer always has the shape of the schema, or this raises NoAnswer."""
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
            seconds=seconds,
            allowed=is_private,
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
