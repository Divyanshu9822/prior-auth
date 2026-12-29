from datetime import date
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from prior_auth.clinics import setup
from prior_auth.clinics.holidays import federal_holidays
from prior_auth.demo.seed import load_demo
from prior_auth.keys import create_keys
from prior_auth.migrate import WrongMode, migrate
from tests.conftest import admin, settings_for


def test_holidays() -> None:
    days = federal_holidays(2027)
    assert days[date(2027, 5, 31)] == "Memorial Day"
    assert days[date(2027, 7, 5)] == "Independence Day"
    assert days[date(2027, 11, 25)] == "Thanksgiving Day"
    assert days[date(2027, 12, 24)] == "Christmas Day"


def test_keys_are_made_once(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, "unused")
    before = (settings.app_keys / "file_keys").read_text()
    create_keys(settings)
    assert (settings.app_keys / "file_keys").read_text() == before


def test_real_database_gets_one_clinic_and_never_demo_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = f"real_{uuid4().hex[:8]}"
    settings = settings_for(tmp_path, name, "real")
    with admin() as conn:
        conn.execute(f"create database {name}")
    try:
        migrate(settings)
        pretend = settings.model_copy(update={"mode": "demo"})
        with pytest.raises(WrongMode):
            migrate(pretend)
        for tried in (settings, pretend):
            with pytest.raises(SystemExit):
                load_demo(tried)
        with psycopg.connect(settings.owner_database) as conn:
            assert conn.execute("select count(*) from clinic").fetchone() == (0,)
        monkeypatch.setattr(setup, "send_password_link", lambda *_: None)
        new = ("Clinic", "America/New_York", "Ada Admin", "ada@clinic.example")
        setup.set_up_clinic(settings, *new)
        with pytest.raises(SystemExit):
            setup.set_up_clinic(settings, *new)
    finally:
        with admin() as conn:
            conn.execute(f"drop database {name} with (force)")
