"""Stores files on disk, encrypted. Names are random, so nothing on disk points to a patient.

Hosting on a bucket later means writing one more class with these four methods."""

import hashlib
import os
from pathlib import Path
from typing import Protocol
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"\x01"
NONCE_BYTES = 12


class FileStore(Protocol):
    key_name: str

    def save(self, name: UUID, content: bytes) -> None: ...
    def read(self, name: UUID, key_name: str, sha256: bytes) -> bytes: ...
    def exists(self, name: UUID) -> bool: ...
    def remove(self, name: UUID) -> None: ...


class DiskFiles:
    def __init__(self, folder: Path, key_file: Path) -> None:
        """The key file has one "name key" pair per line. The last one is used for new files."""
        self.folder = folder
        self.keys: dict[str, AESGCM] = {}
        for line in key_file.read_text().splitlines():
            name, key = line.split()
            self.keys[name] = AESGCM(bytes.fromhex(key))
            self.key_name = name

    def _path(self, name: UUID) -> Path:
        return self.folder / name.hex[:2] / name.hex

    def save(self, name: UUID, content: bytes) -> None:
        nonce = os.urandom(NONCE_BYTES)
        sealed = FORMAT + nonce + self.keys[self.key_name].encrypt(nonce, content, name.bytes)
        path = self._path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_suffix(".new")
        with draft.open("wb") as file:
            file.write(sealed)
            file.flush()
            os.fsync(file.fileno())
        draft.rename(path)

    def read(self, name: UUID, key_name: str, sha256: bytes) -> bytes:
        """The checksum comes from the database, so a file swapped on disk is never used."""
        sealed = self._path(name).read_bytes()
        if sealed[:1] != FORMAT:
            raise ValueError("Unknown file format")
        nonce, body = sealed[1 : 1 + NONCE_BYTES], sealed[1 + NONCE_BYTES :]
        content = self.keys[key_name].decrypt(nonce, body, name.bytes)
        if hashlib.sha256(content).digest() != sha256:
            raise ValueError("The file is not the one that was saved")
        return content

    def exists(self, name: UUID) -> bool:
        return self._path(name).exists()

    def remove(self, name: UUID) -> None:
        self._path(name).unlink(missing_ok=True)
