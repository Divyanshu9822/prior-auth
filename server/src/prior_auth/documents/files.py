"""Stores files on disk, encrypted. Names are random, so nothing on disk points to a patient.

Hosting on a bucket later means writing one more class with these five methods."""

import contextlib
import hashlib
import os
import time
from datetime import timedelta
from pathlib import Path
from typing import Protocol
from uuid import UUID

from prior_auth.sealing import Sealer


class FileStore(Protocol):
    key_name: str

    def save(self, name: UUID, content: bytes) -> None: ...
    def read(self, name: UUID, key_name: str, sha256: bytes) -> bytes: ...
    def exists(self, name: UUID) -> bool: ...
    def remove(self, name: UUID) -> None: ...
    def older_than(self, age: timedelta) -> list[UUID]: ...


class DiskFiles:
    def __init__(self, folder: Path, key_file: Path) -> None:
        self.folder, self.sealer = folder, Sealer(key_file)
        self.key_name = self.sealer.key_name

    def _path(self, name: UUID) -> Path:
        return self.folder / name.hex[:2] / name.hex

    def save(self, name: UUID, content: bytes) -> None:
        sealed = self.sealer.seal(content, name.bytes)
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
        content = self.sealer.open(self._path(name).read_bytes(), key_name, name.bytes)
        if hashlib.sha256(content).digest() != sha256:
            raise ValueError("The file is not the one that was saved")
        return content

    def exists(self, name: UUID) -> bool:
        return self._path(name).exists()

    def remove(self, name: UUID) -> None:
        path = self._path(name)
        path.with_suffix(".new").unlink(missing_ok=True)
        path.unlink(missing_ok=True)

    def older_than(self, age: timedelta) -> list[UUID]:
        """Files and unfinished drafts written longer ago than this."""
        before = time.time() - age.total_seconds()
        found = set[UUID]()
        for path in self.folder.glob("??/*"):
            with contextlib.suppress(FileNotFoundError, ValueError):
                if path.stat().st_mtime < before:
                    found.add(UUID(path.stem))
        return list(found)
