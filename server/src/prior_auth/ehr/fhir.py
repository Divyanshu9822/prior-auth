"""Reads FHIR R4. It only ever asks, never writes, and never leaves the EHR's own address."""

import re
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

from prior_auth.web import NoAnswer, fetch, read_json

type Row = dict[str, Any]

MOST_PAGES = 50
LARGEST_PAGE = 20_000_000
LARGEST_FILE = 25_000_000
# For all searches of one job together, because the rows stay in memory until they are saved.
MOST_BYTES = 60_000_000
SECONDS = 30
WAITS = (1.0, 3.0)
# A slow EHR must not hold a job so long that another worker takes it over.
MOST_SECONDS = 480
WORTH_ANOTHER_TRY = (408, 429, 500, 502, 503, 504)

# Where each kind of record says which patient it is about.
OWNER = {"AllergyIntolerance": "patient", "Coverage": "beneficiary"}


@dataclass(slots=True)
class Found:
    """`complete` is False when any part could not be read, so nobody mistakes that for "not there"."""

    rows: list[Row] = field(default_factory=list)
    complete: bool = True


def list_of(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def row_of(value: Any) -> Row:
    return value if isinstance(value, dict) else {}


def rows_of(value: Any) -> list[Row]:
    return [row for row in list_of(value) if isinstance(row, dict)]


def has_id(row: Row) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9.-]{1,64}", str(row.get("id") or "")))


def is_about(row: Row, patient: str) -> bool:
    owner = row_of(row.get(OWNER.get(str(row.get("resourceType")), "subject"))).get("reference")
    return isinstance(owner, str) and owner.split("/_history")[0].endswith(f"Patient/{patient}")


class Fhir:
    def __init__(
        self, base: str, token: Callable[[], str] | None = None, waits: tuple[float, ...] = WAITS
    ) -> None:
        self.base, self.token, self.waits = base.rstrip("/"), token, waits
        self.until = time.monotonic() + MOST_SECONDS
        self.room = MOST_BYTES
        # How often the EHR really answered, to tell a part from nothing at all.
        self.answers = 0
        self.may_connect: Callable[[str], bool] = lambda address: True

    @property
    def out_of_time(self) -> bool:
        return time.monotonic() > self.until

    @contextmanager
    def at_most(self, share: float) -> Iterator[None]:
        """Only this share of the time that is left, so one slow part leaves some for the others."""
        whole, now = self.until, time.monotonic()
        self.until = now + max(0.0, whole - now) * share
        try:
            yield
        finally:
            self.until = whole

    def inside(self, url: str) -> str:
        """The full address, if it belongs to this EHR. A token or a patient's id must not go elsewhere."""
        full = urljoin(f"{self.base}/", url)
        ours, theirs = urlsplit(self.base), urlsplit(full)
        path = unquote(unquote(theirs.path))
        same_place = (ours.scheme, ours.netloc.lower()) == (theirs.scheme, theirs.netloc.lower())
        below = path == ours.path or path.startswith(f"{ours.path}/")
        if not same_place or not below or ".." in path.split("/") or "\\" in path:
            raise NoAnswer("the address is outside the EHR", 0)
        return full

    def _headers(self, accept: str) -> dict[str, str]:
        headers = {"Accept": accept, "User-Agent": "fhir-reader/1.0"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token()}"
        return headers

    def _patiently[T](self, ask: Callable[[], T]) -> T:
        if self.out_of_time:
            raise NoAnswer("the EHR took too long", 0)
        for wait in self.waits:
            try:
                return ask()
            except NoAnswer as error:
                if error.status is not None and error.status not in WORTH_ANOTHER_TRY:
                    raise
                if self.out_of_time:
                    raise
            time.sleep(wait)
        return ask()

    def _get(self, url: str) -> Row:
        full = self.inside(url)
        if self.room <= 0:
            raise NoAnswer("too much for one time", 0)
        most = min(LARGEST_PAGE, self.room)
        content, _ = self._patiently(
            lambda: fetch(
                full,
                most=most,
                seconds=SECONDS,
                headers=self._headers("application/fhir+json"),
                allowed=self.may_connect,
            )
        )
        self.room -= len(content)
        answer = read_json(content)
        if not isinstance(answer, dict):
            raise NoAnswer("not a FHIR record", 0)
        self.answers += 1
        return answer

    def about(self) -> Row:
        """What the EHR says about itself, such as its FHIR version."""
        return self._get("metadata")

    def _page(self, url: str) -> Row:
        page = self._get(url)
        if page.get("resourceType") != "Bundle":
            raise NoAnswer("not a list of results", 0)
        return page

    def first_page(self, kind: str, wanted: Mapping[str, str]) -> Row:
        """Unlike a search, it says why it failed."""
        return self._page(f"{kind}?{urlencode(wanted)}")

    def read(self, kind: str, record: str) -> Row:
        row = self._get(f"{kind}/{quote(record, safe='')}")
        if row.get("resourceType") != kind or row.get("id") != record:
            raise NoAnswer("not the record we asked for", 0)
        return row

    def search(self, kind: str, wanted: Mapping[str, str], patient: str | None = None) -> Found:
        """Every page of results. With a patient, records about anyone else are dropped."""
        found = Found()
        query = {"patient": patient, **wanted} if patient else dict(wanted)
        url, seen = f"{kind}?{urlencode(query)}", set[str]()
        while url:
            if url in seen or len(seen) >= MOST_PAGES:
                found.complete = False
                break
            seen.add(url)
            try:
                page = self._page(url)
            except NoAnswer:
                found.complete = False
                break
            for entry in rows_of(page.get("entry")):
                row = row_of(entry.get("resource"))
                if row.get("resourceType") == kind and (not patient or is_about(row, patient)):
                    found.rows.append(row)
            links = rows_of(page.get("link"))
            url = next((str(x.get("url") or "") for x in links if x.get("relation") == "next"), "")
        return found

    def file(self, url: str, kind: str) -> tuple[bytes, str]:
        full = self.inside(url)
        headers = self._headers(kind or "*/*")
        return self._patiently(
            lambda: fetch(
                full, most=LARGEST_FILE, seconds=SECONDS, headers=headers, allowed=self.may_connect
            )
        )
