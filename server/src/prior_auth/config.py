"""Settings, read from the environment. Secrets are files, never environment values."""

from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRIOR_AUTH_")

    mode: Literal["demo", "real"]
    site_url: str
    database_host: str = "db"
    database_port: int = 5432
    database_name: str = "prior_auth"
    owner_keys: Path = Path("/keys/owner")
    app_keys: Path = Path("/keys/app")
    api_keys: Path = Path("/keys/api")
    reader_keys: Path = Path("/keys/reader")
    mail_keys: Path = Path("/keys/mail")
    library_dir: Path = Path("/library")
    files_dir: Path = Path("/data/files")
    parser_socket: Path = Path("/run/parser/socket")
    mail_host: str = "mail"
    mail_port: int = 1025
    mail_from: str = "Prior Authorization <no-reply@prior-auth.example>"
    mail_tls: bool = False

    @property
    def secure_cookies(self) -> bool:
        return self.site_url.startswith("https://")

    def _url(self, user: str, password: str, driver: str = "postgresql") -> str:
        place = f"{self.database_host}:{self.database_port}/{self.database_name}"
        return f"{driver}://{user}:{password}@{place}"

    @property
    def api_database(self) -> str:
        return self._url("app_api", read_secret(self.api_keys / "password"))

    @property
    def reader_database(self) -> str:
        return self._url("app_reader", read_secret(self.reader_keys / "password"))

    @property
    def owner_database(self) -> str:
        return self._url("postgres", read_secret(self.owner_keys / "password"))

    @property
    def migration_database(self) -> str:
        return self._url(
            "postgres", read_secret(self.owner_keys / "password"), "postgresql+psycopg"
        )

    @cached_property
    def history_key(self) -> bytes:
        return bytes.fromhex(read_secret(self.app_keys / "history_key"))


def read_secret(path: Path) -> str:
    return path.read_text().strip()
