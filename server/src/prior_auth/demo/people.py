"""The demo clinic's staff. Everyone here is made up, and the password only works in demo mode."""

from typing import NamedTuple

CLINIC = "Samplewood Neurology Clinic"
DEMO_PASSWORD = "try-the-demo-clinic"  # noqa: S105


class DemoPerson(NamedTuple):
    name: str
    email: str
    roles: list[str]


PEOPLE = [
    DemoPerson("Priya Demo", "priya.demo@demo.example", ["specialist"]),
    DemoPerson("Marcus Demo", "marcus.demo@demo.example", ["manager"]),
    DemoPerson("Alex Demo", "alex.demo@demo.example", ["administrator"]),
    DemoPerson("Dana Demo", "dana.demo@demo.example", ["specialist"]),
    DemoPerson("Elena Demo", "elena.demo@demo.example", ["manager"]),
]
