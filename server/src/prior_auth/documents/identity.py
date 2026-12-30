"""Does this file name the patient it was added to?"""

import re
from datetime import date

# Ways a page says who it is about: "Patient: Pat", "DOB", "MRN 12", "Patient Pat Doe", "Doe, Pat 1/2/1948".
# The word patient alone is in almost every note, and "Lee, MD 1/2/2026" is a signature.
LABEL = re.compile(
    r"""\b(?:patient|pt)(?:'s)?\s*[:\#=|] | \b(?:patient|pt)(?:'s)?\s+(?:name|id)\b
    | \b(?:name|re|member|member\s+(?:name|id)|subject)\s*[:\#=|]
    | \bd\.?\s?[o0]\.?\s?b\b | \bborn\b | \bbirth\s?(?:date|day)\b | \bdate\s+of\s+birth\b
    | \bmrn\b | \bmedical\s+record\s+(?:number|no)\b
    | (?-i:\b(?:Patient|PATIENT)\s+[A-Z][a-z'-]+\s+[A-Z][a-z'-]+)
    | (?-i:\b[A-Z][A-Za-z'-]+,\s+(?!(?:MD|DO|NP|PA|RN|PhD|DNP|LPN|MA|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))
        [A-Z][A-Za-z'-]+)\s+(?:[A-Z]\.?\s+)?\d{1,2}[/-]\d{1,2}[/-]\d{2,4}""",
    re.I | re.X,
)


ENDINGS = {"jr", "sr", "ii", "iii", "iv"}


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


def _needed(name: str) -> set[str]:
    """First and last name. EHRs often keep a middle name or a Jr that the notes leave out."""
    words = _plain(name).split()
    kept = [word for word in words if word not in ENDINGS] or words
    return {kept[0], kept[-1]} if kept else set()


def _ways_to_write(born: date) -> list[str]:
    year, month, day = born.year, born.month, born.day
    words = [born.strftime("%B").lower(), born.strftime("%b").lower()]
    return [
        *(f"{m} {d} {y}" for m in {month, f"{month:02}"} for d in {day, f"{day:02}"}
          for y in (year, f"{year % 100:02}")),
        f"{year} {month:02} {day:02}",
        *(f"{w} {d} {year}" for w in words for d in (day, f"{day:02}")),
        *(f"{d} {w} {year}" for w in words for d in (day, f"{day:02}")),
    ]  # fmt: skip


def pages_naming(pages: list[str], name: str, born: date) -> list[bool]:
    """For each page: does it carry the first name, last name and birth date? A fax can mix two patients."""
    wanted = _needed(name)
    dates = _ways_to_write(born)
    found = []
    for page in pages:
        text = f" {_plain(page)} "
        found.append(
            bool(wanted)
            and wanted <= set(text.split())
            and any(f" {day} " in text for day in dates)
        )
    return found


def pages_filed(pages: list[str], name: str, born: date) -> list[bool]:
    """For notes the EHR already files under this patient. Many carry no name at all, and those count.
    Notes can be misfiled, so once any page names someone else, only pages that name this patient count."""
    named = pages_naming(pages, name, born)
    labeled = [bool(LABEL.search(page)) for page in pages]
    if any(label and not ours for label, ours in zip(labeled, named, strict=True)):
        return named
    return [ours or bool(page.strip()) for page, ours in zip(pages, named, strict=True)]
