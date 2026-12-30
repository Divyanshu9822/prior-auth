import hashlib
import os
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag

from prior_auth.documents.files import DiskFiles

TEXT = b"Mary Sample, chronic migraine"
SUM = hashlib.sha256(TEXT).digest()


@pytest.fixture
def files(tmp_path: Path) -> DiskFiles:
    keys = tmp_path / "file_keys"
    keys.write_text(f"k1 {'11' * 32}\n")
    return DiskFiles(tmp_path / "files", keys)


def on_disk(files: DiskFiles) -> list[Path]:
    return [path for path in files.folder.rglob("*") if path.is_file()]


def test_saved_file_comes_back(files: DiskFiles) -> None:
    name = uuid4()
    files.save(name, TEXT)
    assert files.read(name, "k1", SUM) == TEXT
    files.remove(name)
    assert not files.exists(name)


def test_nothing_readable_on_disk(files: DiskFiles) -> None:
    files.save(uuid4(), TEXT)
    (path,) = on_disk(files)
    assert b"Mary" not in path.read_bytes()
    assert "mary" not in str(path.relative_to(files.folder)).lower()


def test_changed_or_swapped_file_is_refused(files: DiskFiles) -> None:
    name, other = uuid4(), uuid4()
    files.save(name, TEXT)
    (path,) = on_disk(files)
    sealed = path.read_bytes()
    path.write_bytes(sealed[:-1] + bytes([sealed[-1] ^ 1]))
    with pytest.raises(InvalidTag):
        files.read(name, "k1", SUM)
    files.save(other, TEXT)
    path.write_bytes(next(p for p in on_disk(files) if p != path).read_bytes())
    with pytest.raises(InvalidTag):
        files.read(name, "k1", SUM)


def test_new_key_for_new_files_and_old_files_still_open(files: DiskFiles, tmp_path: Path) -> None:
    old, new = uuid4(), uuid4()
    files.save(old, TEXT)
    keys = tmp_path / "file_keys"
    keys.write_text(keys.read_text() + f"k2 {'22' * 32}\n")
    later = DiskFiles(files.folder, keys)
    later.save(new, TEXT)
    assert later.key_name == "k2"
    assert later.read(old, "k1", SUM) == later.read(new, "k2", SUM) == TEXT


def test_old_files_and_drafts_are_listed(files: DiskFiles) -> None:
    old, draft, new = uuid4(), uuid4(), uuid4()
    for name in (old, draft, new):
        files.save(name, TEXT)
    day_ago = time.time() - 90_000
    for path in on_disk(files):
        if path.name == draft.hex:
            path = path.rename(path.with_suffix(".new"))
        if path.stem != new.hex:
            os.utime(path, (day_ago, day_ago))
    assert set(files.older_than(timedelta(days=1))) == {old, draft}
    files.remove(draft)
    assert len(on_disk(files)) == 2
