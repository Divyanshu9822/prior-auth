"""The clinic's own settings. Only its administrator sees and changes them, with their password."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import Field

from prior_auth.access.people import Administrator, Confirmed, changing
from prior_auth.api.context import Shared, note
from prior_auth.db import acting_as

router = APIRouter(tags=["clinic"])


class ClinicSettings(Confirmed):
    remind_after_days: Annotated[int, Field(ge=1, le=30)]
    keep_days: Annotated[int | None, Field(ge=365, le=36500)]


@router.get("/clinic")
def read_settings(shared: Shared, admin: Administrator) -> dict[str, object]:
    with acting_as(shared.pool, admin.id) as conn:
        row = conn.execute("select name, remind_after_days, keep_days from clinic").fetchone()
    return dict(row or {})


@router.put("/clinic", status_code=204)
def save_settings(wanted: ClinicSettings, shared: Shared, admin: Administrator) -> None:
    with changing(shared, admin, wanted.confirm) as conn:
        conn.execute(
            "update clinic set remind_after_days = %s, keep_days = %s where id = %s",
            [wanted.remind_after_days, wanted.keep_days, admin.clinic_id],
        )
        note(conn, shared, admin, "account", "clinic_settings_changed")
