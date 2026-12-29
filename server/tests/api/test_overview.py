from tests.api.conftest import SignIn


def test_overview_matches_the_work_list(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    found = client.get("/api/overview").json()
    everything = client.post("/api/requests/search", json={"view": "all"}).json()
    counts = everything["counts"]
    assert found["figures"]["todo"] == counts["todo"]
    assert found["figures"]["waiting"] == counts["waiting"]
    late = [row for row in everything["requests"] if row["ends_too_early"]]
    assert found["figures"]["ends_too_early"] == len(late)
    assert len(found["weeks"]) == 6
    assert found["next"]
    assert {row["status"] for row in found["next"]}.isdisjoint({"sent", "approved"})


def test_only_managers_see_the_overview(signed_in: SignIn) -> None:
    assert signed_in("priya").get("/api/overview").status_code == 403
    assert signed_in("alex").get("/api/overview").status_code == 403
