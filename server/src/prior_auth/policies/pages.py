"""Reading Medicare's public policy pages. Only these pages are ever fetched, one at a time."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from prior_auth.web import fetch

HOST = "www.cms.gov"
PATH = "/medicare-coverage-database/view/lcd.aspx"
LARGEST = 5_000_000
SECONDS = 60
HEADERS = {"User-Agent": "policy-page-checker/1.0", "Accept": "text/html"}

BODY_STARTS = "LCD Information Document Information"
RULES_START = "CMS National Coverage Policy"
BODY_ENDS = "Associated Documents Attachments"
VERSION = re.compile(r'PublicVersionsView([0-9]{1,6})"')
IN_EFFECT = "Currently in Effect"
LICENSE_BUTTON = 'id="btnAcceptLicense"'


class NotReadable(Exception):
    """The page is not laid out as expected, so nothing on it may be trusted."""


class LicenseAsked(NotReadable):
    """The page asks its reader to accept license terms first. Only a person can do that."""


@dataclass(frozen=True, slots=True)
class PolicyAddress:
    number: str
    version: str | None

    def at(self, version: str | None) -> str:
        chosen = f"&ver={version}" if version else ""
        return f"https://{HOST}{PATH}?lcdid={self.number}{chosen}"


@dataclass(frozen=True, slots=True)
class PublicVersion:
    label: str
    effective_from: date
    in_effect: bool


@dataclass(frozen=True, slots=True)
class PolicyPage:
    text: str
    versions: list[PublicVersion]

    @property
    def current(self) -> PublicVersion:
        """Version numbers skip, so the page's own list decides, never counting up."""
        for version in self.versions:
            if version.in_effect:
                return version
        raise NotReadable("no version is in effect")


def watched(url: str) -> PolicyAddress | None:
    """Anything but a Medicare policy page is left for a person to check."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc.lower() != HOST or port:
        return None
    if parts.path.lower() != PATH:
        return None
    asked = {name.lower(): values[0] for name, values in parse_qs(parts.query).items()}
    number, version = asked.get("lcdid", ""), asked.get("ver")
    if not re.fullmatch(r"[0-9]{1,10}", number):
        return None
    return PolicyAddress(
        number, version if version and re.fullmatch(r"[0-9]{1,6}", version) else None
    )


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.hidden += tag in ("script", "style")
        self.found.append(" ")

    def handle_endtag(self, tag: str) -> None:
        self.hidden = max(self.hidden - (tag in ("script", "style")), 0)
        self.found.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.found.append(data)


def words_of(page: str) -> str:
    reader = _Words()
    reader.feed(page)
    reader.close()
    return " ".join("".join(reader.found).split())


def read_page(page: str) -> PolicyPage:
    if LICENSE_BUTTON in page:
        raise LicenseAsked("the page asks for a license to be accepted")
    return PolicyPage(_policy_text(words_of(page)), _versions(page))


def _policy_text(words: str) -> str:
    """The policy without menus, banners, dates and forms. Menus repeat the headings, so the last one counts."""
    end = words.rfind(BODY_ENDS)
    body = words.rfind(BODY_STARTS, 0, max(end, 0))
    start = words.find(RULES_START, max(body, 0), max(end, 0))
    if min(end, body, start) < 0 or end - start < 200:
        raise NotReadable("the policy text was not found")
    return words[start:end].strip()


def _versions(page: str) -> list[PublicVersion]:
    found = []
    # Cut at the row ends first, so even a broken page is read only once.
    for part in page.split("</tr>")[:-1]:
        row = part[max(part.find("<tr"), 0) :]
        version = VERSION.search(row)
        if not version:
            continue
        words = words_of(row)
        dates = re.findall(r"\d{2}/\d{2}/\d{4}", words)
        if len(dates) < 2:
            continue
        starts = datetime.strptime(dates[1], "%m/%d/%Y").date()
        found.append(PublicVersion(version.group(1), starts, IN_EFFECT in words))
    if not found:
        raise NotReadable("the list of versions was not found")
    return found


def fetch_page(url: str) -> PolicyPage:
    content, kind = fetch(url, most=LARGEST, seconds=SECONDS, headers=HEADERS)
    if kind != "text/html":
        raise NotReadable("not a web page")
    return read_page(content.decode("utf-8", "replace"))
