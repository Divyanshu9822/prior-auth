"""Does this file name the patient it was added to?"""

import re
from datetime import date


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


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
    """For each page: does it carry both the full name and the birth date? A fax can mix two patients."""
    wanted = set(_plain(name).split())
    dates = _ways_to_write(born)
    found = []
    for page in pages:
        text = f" {_plain(page)} "
        found.append(wanted <= set(text.split()) and any(f" {day} " in text for day in dates))
    return found
