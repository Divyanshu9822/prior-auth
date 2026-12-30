"""The made-up records behind the demo: pages, and what the search found on them."""

from typing import NamedTuple


class Page(NamedTuple):
    title: str
    day: int
    text: str
    author: str | None = "A. Pretend, MD"
    usable: str = "yes"


class Found(NamedTuple):
    page: str
    quote: str
    value: str
    number: int | None = None


class Record(NamedTuple):
    pages: dict[str, Page]
    found: dict[str, list[Found]]


def visit(
    day: int,
    *,
    years: str = "three years",
    headache: int = 19,
    migraine: int | None = 11,
    hours: str = "about 8 hours",
    score: str = "HIT-6 score 64",
    first: str = "Amitriptyline",
    second: str = "Metoprolol",
    therapy: str = "Relaxation training was tried",
    dose: str = " at full dose",
    author: str | None = "A. Pretend, MD",
) -> Record:
    """One complete visit note, and the findings that point into it."""
    medicines = (
        f"{first} for 12 weeks{dose} did not help. {second} for 10 weeks{dose} did not help."
    )
    migraines = f" and {migraine} migraine days a month" if migraine else ""
    text = (
        f"Chronic migraine for {years}, throbbing and one-sided with sensitivity to light. "
        f"{headache} headache days a month{migraines}. "
        f"Migraines last {hours} and the pain is moderate to severe. {score}.\n\n"
        f"{medicines} No CGRP medicine has been used.\n\n"
        f"{therapy}. No other treatments are planned.\n\n"
        "No nerve or muscle disease, clotting disorder, allergy or skin infection.\n\n"
        "Plan: onabotulinumtoxinA, 155 units over 31 sites, every 12 weeks."
    )
    facts = {
        "signs": (
            "throbbing and one-sided with sensitivity to light",
            "Throbbing, one-sided, light sensitivity",
        ),
        "three_months": (f"Chronic migraine for {years}", years.capitalize()),
        "headache_days": (f"{headache} headache days a month", f"{headache} days a month"),
        "migraine_hours": (f"Migraines last {hours}", hours.capitalize()),
        "pain": ("the pain is moderate to severe", "Moderate to severe"),
        "daily_life_score": (score, score),
        "two_medicines": (medicines, f"{first} and {second.lower()}, neither helped"),
        "cgrp": ("No CGRP medicine has been used", "Never used"),
        "therapy": (therapy, therapy),
        "other_treatments": ("No other treatments are planned", "None"),
        "product": ("onabotulinumtoxinA", "OnabotulinumtoxinA"),
        "dose": ("155 units over 31 sites", "155 units, 31 sites"),
        "weeks_between": ("every 12 weeks", "Every 12 weeks"),
        "nothing_against": (
            "No nerve or muscle disease, clotting disorder, allergy or skin infection",
            "Nothing found",
        ),
    }
    if migraine:
        facts["migraine_days"] = (
            f"{migraine} migraine days a month",
            f"{migraine} days a month",
        )
    pages = {"visit": Page("Neurology visit", day, text, author)}
    return Record(pages, {key: [Found("visit", *fact)] for key, fact in facts.items()})


def john() -> Record:
    pages = {
        "new": Page(
            "New patient visit", -300,
            "69-year-old man with headaches on most days for the past six months. He counts about 20 "
            "headache days a month, and 12 of those are migraines. Each migraine lasts 6 to 12 hours "
            "if untreated.\n\nThe pain is throbbing and usually on the right side, with nausea and "
            "sensitivity to light. He rates it 8 out of 10. No aura.\n\nChronic migraine without aura. "
            "Start topiramate, building up to 100 mg a day.",
        ),
        "middle": Page(
            "Follow-up visit", -105,
            "Topiramate, 14 weeks, the last 10 at 100 mg a day: no real improvement. Propranolol, "
            "14 weeks, the last 11 at 80 mg twice a day: headaches unchanged.\n\nTaper and stop "
            "propranolol. Finish relaxation training.",
        ),
        "last": Page(
            "Follow-up visit", -19,
            "Diary reviewed today: 18 headache days and 11 migraine days in the past month, each "
            "migraine lasting 6 to 12 hours. HIT-6 score today is 66. He no longer drives at night.\n\n"
            "He finished six sessions of relaxation training with little change. He has never taken a "
            "CGRP medicine.\n\nNo nerve or muscle disease, no clotting disorder and no known allergy to "
            "botulinum toxin. Skin clear at the planned sites.\n\nPlan: onabotulinumtoxinA 155 units "
            "over 31 sites, every 12 weeks. Continue sumatriptan when needed.",
        ),
    }  # fmt: skip
    return Record(
        pages,
        {
            "signs": [Found(
                "new",
                "throbbing and usually on the right side, with nausea and sensitivity to light",
                "Throbbing, one-sided, nausea, light sensitivity",
            )],
            "three_months": [Found("new", "headaches on most days for the past six months", "More than a year")],
            "headache_days": [Found("last", "18 headache days", "18 days a month")],
            "migraine_days": [Found("last", "11 migraine days", "11 days a month")],
            "migraine_hours": [Found("last", "6 to 12 hours", "6 to 12 hours")],
            "pain": [Found("new", "8 out of 10", "8 out of 10")],
            "daily_life_score": [Found("last", "HIT-6 score today is 66", "HIT-6 score 66")],
            "two_medicines": [Found(
                "middle",
                "Topiramate, 14 weeks, the last 10 at 100 mg a day: no real improvement. Propranolol, "
                "14 weeks, the last 11 at 80 mg twice a day: headaches unchanged.",
                "Topiramate and propranolol, neither helped",
            )],
            "cgrp": [Found("last", "never taken a CGRP medicine", "Never used")],
            "therapy": [Found("last", "six sessions of relaxation training", "Six relaxation sessions")],
            "other_treatments": [Found("last", "sumatriptan when needed", "Sumatriptan when needed")],
            "product": [Found("last", "onabotulinumtoxinA", "OnabotulinumtoxinA")],
            "dose": [Found("last", "155 units over 31 sites", "155 units, 31 sites")],
            "weeks_between": [Found("last", "every 12 weeks", "Every 12 weeks")],
            "nothing_against": [Found(
                "last",
                "No nerve or muscle disease, no clotting disorder and no known allergy to botulinum toxin",
                "Nothing found",
            )],
        },
    )  # fmt: skip


def thea() -> Record:
    pages = {
        "before": Page(
            "Visit before treatment", -98,
            "Before the first treatment: 21 headache days, 14 migraine days and 12 migraine episodes a "
            "month. Migraines last about 9 hours. HIT-6 is 68.\n\nFirst round of onabotulinumtoxinA "
            "given today, 155 units over 31 sites.",
        ),
        "after": Page(
            "Follow-up visit", -11,
            "12 weeks after the first round: 10 headache days, 6 migraine days and 5 migraine episodes "
            "a month. Migraines now last about 5 hours. HIT-6 is 54, down from 68, and she is back at "
            "work full time.\n\nRelaxation training reviewed. It helps and she will continue. No CGRP "
            "medicine has been used. Sumatriptan when needed.\n\nNo new nerve or muscle disease, "
            "clotting disorder, allergy or skin infection.\n\nPlan: second round of "
            "onabotulinumtoxinA, 155 units over 31 sites, at least 12 weeks after the first.",
        ),
    }  # fmt: skip

    def both(
        before: str, first: str, after: str, second: str, numbers: tuple[int, int] | None = None
    ) -> list[Found]:
        old, new = numbers or (None, None)
        return [Found("after", after, second, new), Found("before", before, first, old)]

    return Record(
        pages,
        {
            "migraine_days_down": both("14 migraine days", "14 days before", "6 migraine days", "6 days now", (14, 6)),
            "migraine_episodes_down": both(
                "12 migraine episodes", "12 episodes before", "5 migraine episodes", "5 episodes now", (12, 5)
            ),
            "daily_life_better": both("HIT-6 is 68", "HIT-6 68 before", "HIT-6 is 54", "HIT-6 54 now"),
            "numbers_recorded": both(
                "21 headache days, 14 migraine days and 12 migraine episodes a month", "Before treatment",
                "10 headache days, 6 migraine days and 5 migraine episodes a month", "After the first round",
            ),
            "therapy_assessed": [Found("after", "Relaxation training reviewed. It helps and she will continue.", "Relaxation training, continuing")],
            "cgrp": [Found("after", "No CGRP medicine has been used", "Never used")],
            "other_treatments": [Found("after", "Sumatriptan when needed", "Sumatriptan when needed")],
            "product": [Found("after", "onabotulinumtoxinA", "OnabotulinumtoxinA")],
            "repeat_dose": [Found("after", "155 units over 31 sites", "155 units")],
            "weeks_between": [Found("after", "at least 12 weeks after the first", "At least 12 weeks after the first")],
            "nothing_against": [Found("after", "No new nerve or muscle disease, clotting disorder, allergy or skin infection", "Nothing found")],
        },
    )  # fmt: skip


def robert() -> Record:
    record = visit(
        -76, headache=18, migraine=8, hours="5 to 8 hours", score="HIT-6 score 62",
        first="Venlafaxine", second="Verapamil", therapy="Biofeedback was started, weekly",
    )  # fmt: skip
    record.pages["intake"] = Page(
        "Nurse intake", -76,
        "Patient reports 9 headache days in the past month, 8 of them migraine.\n\n"
        "Blood pressure 128/76. Medicines reviewed.", "K. Osei, RN",
    )  # fmt: skip
    record.found["headache_days"].append(
        Found("intake", "9 headache days in the past month", "9 days a month")
    )
    return record


def linda() -> Record:
    record = visit(-40, first="Duloxetine", headache=17, migraine=9)
    record.pages["letter"] = Page(
        "Outside clinic letter", -121,
        "Patient: Linda Exampleton, born Feb 9, 1948.\n\nNortriptyline 50 mg nightly for 10 weeks was "
        "not helpful. Verapamil 240 mg daily for 9 weeks was not helpful.",
        "R. Imaginary, MD", "wrong_patient",
    )  # fmt: skip
    return record


RECORDS = {
    "Karen Testcase": visit(-131),
    "Mary Sample": visit(
        -55, years="four years", headache=20, migraine=None, hours="about 10 hours",
        score="MIDAS score 38",
    ),
    "James Demo": visit(
        -14, author=None, headache=22, migraine=13, first="Topiramate", second="Nadolol"
    ),
    "George Fictional": visit(-21, headache=24, migraine=15, score="MIDAS score 46"),
    "William Mock": visit(-26),
    "Robert Test": robert(),
    "Susan Trial": visit(-28, headache=16, migraine=9),
    "Thea Sandbox": thea(),
    "John Doe": john(),
    "Linda Example": linda(),
    "Patricia Specimen": visit(-27, dose=""),
    "Barbara Placeholder": visit(-28),
}  # fmt: skip
