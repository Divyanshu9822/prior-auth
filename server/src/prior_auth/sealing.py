"""Encrypts what is kept, with keys that are never in the database."""

import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"\x01"
NONCE_BYTES = 12


class Sealer:
    def __init__(self, key_file: Path) -> None:
        """The key file has one "name key" pair per line. The last one is used for new content."""
        self.keys: dict[str, AESGCM] = {}
        for line in key_file.read_text().splitlines():
            name, key = line.split()
            self.keys[name] = AESGCM(bytes.fromhex(key))
            self.key_name = name

    def seal(self, content: bytes, about: bytes) -> bytes:
        """`about` names what it belongs to, so it cannot be opened in the place of something else."""
        nonce = os.urandom(NONCE_BYTES)
        return FORMAT + nonce + self.keys[self.key_name].encrypt(nonce, content, about)

    def open(self, sealed: bytes, key_name: str, about: bytes) -> bytes:
        if sealed[:1] != FORMAT:
            raise ValueError("Unknown file format")
        nonce, body = sealed[1 : 1 + NONCE_BYTES], sealed[1 + NONCE_BYTES :]
        return self.keys[key_name].decrypt(nonce, body, about)
