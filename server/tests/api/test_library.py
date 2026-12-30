import json
from pathlib import Path
from typing import Any

import psycopg
import pytest

from prior_auth.checklists.library import read_library
from tests.api.conftest import SignIn
from tests.conftest import LIBRARY

BOTOX = "medicare-j15-botox-chronic-migraine"


def test_every_library_file_is_valid() -> None:
    assert len(read_library(LIBRARY)) == len(list(LIBRARY.glob("*.json")))


def test_a_broken_file_does_not_hide_the_others(tmp_path: Path) -> None:
    (tmp_path / "good.json").write_bytes((LIBRARY / f"{BOTOX}.json").read_bytes())
    (tmp_path / "bad.json").write_text("{")
    assert list(read_library(tmp_path)) == [BOTOX]


@pytest.fixture
def next_edition(tmp_path: Path) -> None:
    """Edition 2 rewords the first rule and drops the last."""
    source: dict[str, Any] = json.loads((LIBRARY / f"{BOTOX}.json").read_text())
    source["edition"] = 2
    source["policy"]["label"] = "8"
    source["rules"][0]["wording"] = "Reworded"
    source["rules"].pop()
    (tmp_path / "botox.json").write_text(json.dumps(source))


def test_update_is_a_draft_that_keeps_the_clinics_own_rules(
    signed_in: SignIn, next_edition: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = signed_in("priya")
    (item,) = client.get("/api/checklist-library").json()
    assert not item["newer"]
    assert client.post(f"/api/checklist-library/{BOTOX}").status_code == 409

    checklist = item["checklist_id"]
    path = f"/api/checklists/{checklist}"
    draft = client.post(f"{path}/drafts", json={}).json()["id"]
    house = {
        "section": "Ours",
        "title": "House",
        "wording": "House rule",
        "policy_quote": "Ours",
        "applies_to": "both",
    }
    client.post(f"/api/checklist-versions/{draft}/rules", json=house)
    client.post(f"/api/checklist-versions/{draft}/send")
    client = signed_in("marcus")
    start = {"effective_from": "2030-01-01"}
    assert client.post(f"/api/checklist-versions/{draft}/approve", json=start).status_code == 204

    settings = client.app.state.services.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "library_dir", tmp_path)
    assert client.get("/api/checklist-library").json()[0]["newer"]
    assert client.post(f"/api/checklist-library/{BOTOX}").status_code == 201
    versions = client.get(path).json()["versions"]
    assert [v["state"] for v in versions] == ["draft", "approved", "approved"]
    rules = {rule["wording"]: rule for rule in versions[0]["rules"]}
    assert rules["Reworded"]["policy_label"] == "8"
    assert not rules["House rule"]["retired"]
    assert sum(rule["retired"] for rule in versions[0]["rules"]) == 1


def test_administrator_cannot_use_the_library(signed_in: SignIn) -> None:
    client = signed_in("alex")
    assert client.get("/api/checklist-library").status_code == 200
    assert client.post(f"/api/checklist-library/{BOTOX}").status_code == 403


def test_a_new_treatment_starts_from_the_library(
    signed_in: SignIn, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = json.loads((LIBRARY / f"{BOTOX}.json").read_text())
    source |= {"id": "other", "name": "Another treatment"}
    source["policy"]["code"] = "L1"
    (tmp_path / "other.json").write_text(json.dumps(source))
    client = signed_in("priya")
    settings = client.app.state.services.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "library_dir", tmp_path)
    answer = client.post("/api/checklist-library/other")
    assert answer.status_code == 201, answer.text
    (version,) = client.get(f"/api/checklists/{answer.json()['id']}").json()["versions"]
    assert version["state"] == "draft"
    assert len(version["rules"]) == len(source["rules"])
    path = f"/api/checklist-versions/{version['id']}"
    assert client.post(f"{path}/send").status_code == 204
    signed_in("marcus")
    start = {"effective_from": "2030-01-01"}
    assert client.post(f"{path}/approve", json=start).status_code == 204


def test_the_check_follows_the_rule_until_its_wording_changes(
    signed_in: SignIn, owner: psycopg.Connection[Any]
) -> None:
    client = signed_in("priya")
    checklist = client.get("/api/checklists").json()[0]["id"]
    assert client.post(f"/api/checklists/{checklist}/drafts", json={}).status_code == 201
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]
    rule = next(rule for rule in draft["rules"] if rule["title"] == "Headache days a month")
    body = {key: rule[key] for key in ("section", "title", "wording", "applies_to")}

    def check() -> Any:
        row = owner.execute(
            "select rule -> 'check' ->> 'at_least' as least from checklist_item where id = %s",
            [rule["id"]],
        ).fetchone()
        assert row
        return row["least"]

    path = f"/api/checklist-rules/{rule['id']}"
    assert client.patch(path, json=body | {"section": "Moved"}).status_code == 204
    assert check() == "15"
    assert client.patch(path, json=body | {"wording": "At least 10 days"}).status_code == 204
    assert check() is None
