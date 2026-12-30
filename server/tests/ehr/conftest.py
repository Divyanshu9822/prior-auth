from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from prior_auth.config import Settings
from prior_auth.ehr import fhir
from prior_auth.worker.desk import Desk
from prior_auth.worker.run import open_desk
from tests.ehr.fake_ehr import BOTOX, FakeEhr


@pytest.fixture
def ehr(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeEhr]:
    monkeypatch.setattr(fhir, "WAITS", (0.0,))
    monkeypatch.setattr(fhir.Fhir.__init__, "__defaults__", (None, (0.0,)))
    with FakeEhr() as fake:
        yield fake


@pytest.fixture
def desk(settings: Settings, ehr: FakeEhr, owner: psycopg.Connection[Any]) -> Iterator[Desk]:
    """The worker of a clinic that looks for Botox orders."""
    owner.execute("update checklist set order_codes = %s", [[BOTOX]])
    desk = open_desk(settings.model_copy(update={"ehr_url": ehr.url, "ehr_kind": "standard"}))
    yield desk
    desk.queue.pool.close()
