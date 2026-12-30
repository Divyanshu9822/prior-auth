"""What differs from one EHR to the next. Everything else in this folder sees one common shape."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from prior_auth.config import Settings
from prior_auth.ehr.fhir import Fhir, Found
from prior_auth.ehr.sign_in import token_from

NOTES = "DocumentReference"
CODED = ("Condition", "MedicationRequest", "AllergyIntolerance", "Observation")
ORDERS = {"ServiceRequest": "authored", "MedicationRequest": "authoredon"}
READ = (NOTES, *CODED, "ServiceRequest", "Coverage", "Patient")


@dataclass(frozen=True, slots=True)
class Adapter:
    """The plain US Core way. Another EHR overrides only what it does differently."""

    # Extra search words for each kind of record.
    wanted: dict[str, dict[str, str]] = field(
        default_factory=lambda: {"Observation": {"category": "survey"}}
    )
    # Some EHRs list orders only for one patient at a time.
    orders_need_patient: bool = False
    # Group lists the patients to look at, where the EHR offers it.
    scopes: tuple[str, ...] = tuple(f"system/{kind}.read" for kind in (*READ, "Binary", "Group"))

    def records(self, fhir: Fhir, kind: str, patient: str) -> Found:
        return fhir.search(kind, self.wanted.get(kind, {}), patient)

    def orders(self, fhir: Fhir, kind: str, codes: list[str], since: str) -> Found:
        return fhir.search(kind, {"code": ",".join(codes), ORDERS[kind]: f"ge{since}"})


# Oracle Health lists orders one patient at a time, with no search by date. Its public listing has no
# Group either, so the patients to look at come from the settings and from the clinic's own requests.
ORACLE = Adapter(
    wanted={
        "Observation": {"category": "survey", "_count": "50"},
        NOTES: {"_count": "50"},
        "ServiceRequest": {"_count": "50"},
    },
    orders_need_patient=True,
    scopes=tuple(f"system/{kind}.read" for kind in (*READ, "Binary")),
)

ADAPTERS = {"standard": Adapter(), "oracle": ORACLE}


def check_address(url: str) -> None:
    """Records may cross a network only encrypted. Plain http is for a server on this computer."""
    parts = urlsplit(url)
    here = parts.hostname in ("127.0.0.1", "localhost", "host.docker.internal")
    if parts.scheme != "https" and not (parts.scheme == "http" and here):
        raise ValueError("The EHR address must start with https.")


def open_ehr(settings: Settings) -> tuple[Fhir, Adapter]:
    check_address(settings.ehr_url)
    adapter = ADAPTERS[settings.ehr_kind]
    token = token_from(
        settings.ehr_token_url,
        settings.ehr_client_id,
        settings.ehr_key_file,
        settings.ehr_key_id,
        " ".join(adapter.scopes),
    )
    return Fhir(settings.ehr_url, token), adapter
