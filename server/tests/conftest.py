"""Each test worker gets its own database, filled with the demo clinic and one more clinic."""

import fcntl
import os
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from prior_auth.config import Settings
from prior_auth.demo.seed import load_demo
from prior_auth.documents.pages import Page
from prior_auth.documents.parser import ask_parser
from prior_auth.keys import create_keys
from prior_auth.migrate import migrate

HOST = os.environ.get("TEST_DATABASE_HOST", "127.0.0.1")
LIBRARY = Path(__file__).parents[2] / "library"
PORT = int(os.environ.get("TEST_DATABASE_PORT", "55432"))


def admin() -> psycopg.Connection[Any]:
    return psycopg.connect(host=HOST, port=PORT, user="postgres", autocommit=True)


def settings_for(folder: Path, name: str, mode: Any = "demo") -> Settings:
    settings = Settings(
        mode=mode,
        site_url="http://testserver",
        database_host=HOST,
        database_port=PORT,
        database_name=name,
        owner_keys=folder / "owner",
        app_keys=folder / "app",
        api_keys=folder / "api",
        reader_keys=folder / "reader",
        worker_keys=folder / "worker",
        retention_keys=folder / "retention",
        mail_keys=folder / "mail",
        library_dir=LIBRARY,
        files_dir=folder / "files",
        mail_host="127.0.0.1",
        mail_port=1,
    )
    create_keys(settings)
    return settings


@pytest.fixture(scope="session")
def template(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Settings]:
    name = f"template_{uuid4().hex[:8]}"
    settings = settings_for(tmp_path_factory.mktemp("template"), name)
    # Roles belong to the whole server, so workers create them one at a time.
    with (Path(tempfile.gettempdir()) / "prior-auth-test.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with admin() as conn:
            conn.execute(f"create database {name}")
        migrate(settings)
    load_demo(settings)
    with psycopg.connect(settings.owner_database) as conn:
        add_other_clinic(conn)
    yield settings
    with admin() as conn:
        conn.execute(f"drop database {name} with (force)")


def add_other_clinic(conn: psycopg.Connection[Any]) -> None:
    clinic, person, patient, request = (uuid4() for _ in range(4))
    conn.execute("insert into clinic values (%s, 'Other Clinic')", [clinic])
    conn.execute(
        "insert into app_user (id, clinic_id, name, email) values (%s, %s, 'Olive Other', 'olive@other.example')",
        [person, clinic],
    )
    conn.execute("insert into user_role values (%s, 'specialist')", [person])
    conn.execute(
        "insert into patient (id, clinic_id, ehr_id, mrn, name, born) values (%s, %s, 'x', 'TEST-99', 'Otto Other', '1950-01-01')",
        [patient, clinic],
    )
    conn.execute(
        """insert into request (id, clinic_id, patient_id, treatment, region, round, planned_on)
           values (%s, %s, %s, 't', 'J15', 'first', current_date)""",
        [request, clinic, patient],
    )


@pytest.fixture
def settings(template: Settings) -> Iterator[Settings]:
    """A fresh copy of the database, for tests that save changes."""
    name = f"test_{uuid4().hex[:8]}"
    with admin() as conn:
        conn.execute(f"create database {name} template {template.database_name}")
    yield template.model_copy(update={"database_name": name})
    with admin() as conn:
        conn.execute(f"drop database {name} with (force)")


@pytest.fixture
def owner(settings: Settings) -> Iterator[psycopg.Connection[Any]]:
    """Looks behind the scenes, with no access rules in the way."""
    with psycopg.connect(settings.owner_database, row_factory=dict_row, autocommit=True) as conn:
        yield conn


@pytest.fixture(scope="session")
def parse() -> Iterator[Callable[[bytes, str], list[Page]]]:
    """The real parser with its own Python and packages, as in its container, over its socket."""
    server = Path(__file__).parents[1]
    environment = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        place = Path(folder) / "s"
        parser = subprocess.Popen(
            ["uv", "run", "-q", "--frozen", "--project", server / "parser", "python", "-m",
             "prior_auth.documents.parser", place],
            env=environment | {"PYTHONPATH": str(server / "src")},
        )  # fmt: skip
        while not place.exists():
            assert parser.poll() is None, "the parser did not start"
            time.sleep(0.05)
        yield partial(ask_parser, place)
        parser.terminate()
        parser.wait()
