"""Settings, read from the environment. Secrets are files, never environment values."""

from functools import cached_property
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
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
    worker_keys: Path = Path("/keys/worker")
    retention_keys: Path = Path("/keys/retention")
    mail_keys: Path = Path("/keys/mail")
    library_dir: Path = Path("/library")
    files_dir: Path = Path("/data/files")
    parser_socket: Path = Path("/run/parser/socket")
    # Both stay empty in the demo, and in a clinic that adds files by hand.
    ehr_url: str = ""
    ai_url: str = ""
    ehr_kind: Literal["standard", "oracle"] = "oracle"
    # Signing in to the EHR. Open test servers need none of it.
    ehr_token_url: str = ""
    ehr_client_id: str = ""
    ehr_key_file: Path = Path("/keys/ehr/private_key.pem")
    ehr_key_id: str = ""
    # Where to look for orders when the EHR lists them only per patient: a FHIR Group, or ids with commas.
    ehr_group: str = ""
    ehr_patients: str = ""
    # The only hosts an administrator may connect to on the screen, with commas. Empty means any public one.
    ehr_hosts: str = ""
    ai_model: str = "gemma-4-12b"
    # How many tokens the AI server holds at once. Longer records are read in parts.
    ai_context: int = Field(8192, ge=4096)
    mail_host: str = "mail"
    mail_port: int = 1025
    mail_from: str = "Prior Authorization <no-reply@prior-auth.example>"
    mail_tls: bool = False

    @model_validator(mode="after")
    def demo_stays_apart(self) -> Self:
        if self.mode == "demo" and (self.ehr_url or self.ai_url):
            raise ValueError("The demo never connects to an EHR or an AI.")
        return self

    @property
    def reads_ehr(self) -> bool:
        """The demo plays its own EHR and search, so every step can be seen there too."""
        return self.mode == "demo" or bool(self.ehr_url)

    @property
    def searches(self) -> bool:
        return self.mode == "demo" or bool(self.ai_url)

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
    def worker_database(self) -> str:
        return self._url("app_worker", read_secret(self.worker_keys / "password"))

    @property
    def retention_database(self) -> str:
        return self._url("app_retention", read_secret(self.retention_keys / "password"))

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
