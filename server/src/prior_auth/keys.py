"""Creates the passwords and keys on first start. Existing ones are never replaced."""

import os
import secrets
from pathlib import Path

from prior_auth.config import Settings

APP_USER = 10001
DATABASE_GROUP = 999


def write_once(path: Path, value: str, group: int) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".new")
    draft.write_text(value + "\n")
    draft.chmod(0o440)
    if os.geteuid() == 0:
        os.chown(draft, APP_USER, group)
    draft.rename(path)


def create_keys(settings: Settings) -> None:
    write_once(settings.owner_keys / "password", secrets.token_hex(32), DATABASE_GROUP)
    write_once(settings.mail_keys / "login", f"admin:{secrets.token_urlsafe(18)}", APP_USER)
    write_once(settings.api_keys / "password", secrets.token_hex(32), APP_USER)
    write_once(settings.reader_keys / "password", secrets.token_hex(32), APP_USER)
    write_once(settings.worker_keys / "password", secrets.token_hex(32), APP_USER)
    write_once(settings.retention_keys / "password", secrets.token_hex(32), APP_USER)
    write_once(settings.app_keys / "history_key", secrets.token_hex(32), APP_USER)
    write_once(settings.app_keys / "file_keys", f"k1 {secrets.token_hex(32)}", APP_USER)
