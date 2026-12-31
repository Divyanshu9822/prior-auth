"""What differs from one EHR to the next. Everything else in this folder sees one common shape."""

from dataclasses import dataclass, field

from prior_auth.ehr.fhir import Fhir, Found
from prior_auth.ehr.sign_in import SystemToken
from prior_auth.ehr.source import Ehr
from prior_auth.web import check_encrypted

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
        return fhir.search(kind, self.order_search(kind, codes, since))

    def order_search(self, kind: str, codes: list[str], since: str) -> dict[str, str]:
        return {"code": ",".join(codes), ORDERS[kind]: f"ge{since}"}


# Oracle Health lists orders one patient at a time, with no search by date. Its public listing has no
# Group either, so the patients to look at come from the settings and from the clinic's own requests.
ORACLE = Adapter(
    wanted={
        "Observation": {"category": "survey", "_count": "50"},
        NOTES: {"_count": "50"},
        "ServiceRequest": {"_count": "50"},
        "MedicationRequest": {"_count": "50"},
    },
    orders_need_patient=True,
    scopes=tuple(f"system/{kind}.read" for kind in (*READ, "Binary")),
)

ADAPTERS = {"standard": Adapter(), "oracle": ORACLE}


def open_ehr(ehr: Ehr) -> tuple[Fhir, Adapter]:
    check_encrypted(ehr.url, "EHR")
    ehr.check_host(ehr.url)
    adapter, token = ADAPTERS[ehr.kind], None
    if ehr.token_url:
        ehr.check_host(ehr.token_url)
        token = SystemToken(
            ehr.token_url, ehr.client_id, ehr.key(), ehr.key_id, " ".join(adapter.scopes),
            ehr.may_connect,
        )  # fmt: skip
    fhir = Fhir(ehr.url, token)
    fhir.may_connect = ehr.may_connect
    return fhir, adapter
