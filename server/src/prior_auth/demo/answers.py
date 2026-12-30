"""What the made-up doctor writes, and what the made-up search copies from the demo's notes."""

from typing import Any

type Details = dict[str, Any]


def _lasted(number: float, unit: str) -> Details:
    return {"lasted": number, "unit": unit, "since_year": None, "since_month": None}


def _medicine(name: str, weeks: int) -> Details:
    return {
        "name": name, "for_this_condition": True, "lasted": weeks, "unit": "weeks",
        "outcome": "no_benefit",
    }  # fmt: skip


NOTHING_NEW = "Reviewed with the patient today. No change to the plan."

# One sentence for each item the doctor can be asked about.
REPLIES = {
    "signs": "The headaches are throbbing and one-sided, with nausea and sensitivity to light.",
    "three_months": "The headaches have gone on for three years.",
    "headache_days": "Diary reviewed: 19 headache days a month.",
    "migraine_days": "Diary reviewed: 12 migraine days a month.",
    "migraine_hours": "An untreated migraine lasts about 8 hours.",
    "pain": "The pain is severe, 8 out of 10.",
    "daily_life_score": "HIT-6 score measured today is 64.",
    "two_medicines": "Duloxetine for 12 weeks at full dose did not help. Metoprolol for 10 weeks at full dose did not help.",
    "cgrp": "No CGRP medicine has been used.",
    "therapy": "Relaxation training was tried.",
    "other_treatments": "No other treatments are planned.",
    "product": "The plan is onabotulinumtoxinA.",
    "dose": "The dose is 155 units over 31 sites.",
    "repeat_dose": "The dose is 155 units over 31 sites.",
    "weeks_between": "Treatments are given every 12 weeks.",
    "nothing_against": "No nerve or muscle disease, clotting disorder, allergy or skin infection.",
}

ANSWERS: list[tuple[str, str, Details]] = [
    ("signs", "throbbing and one-sided, with nausea and sensitivity to light", {}),
    ("signs", "throbbing and one-sided with sensitivity to light", {}),
    ("three_months", "gone on for three years", _lasted(3, "years")),
    ("three_months", "Chronic migraine for three years", _lasted(3, "years")),
    ("headache_days", "19 headache days a month", {"number": 19}),
    ("headache_days", "headache on 18 days a month", {"number": 18}),
    ("migraine_days", "12 migraine days a month", {"number": 12}),
    ("migraine_days", "migraine on 12 days a month", {"number": 12}),
    ("migraine_hours", "migraine lasts about 8 hours", _lasted(8, "hours")),
    ("migraine_hours", "Migraines last about 8 hours", _lasted(8, "hours")),
    ("pain", "The pain is severe, 8 out of 10", {"choice": "severe"}),
    ("pain", "the pain is moderate to severe", {"choice": "moderate"}),
    ("daily_life_score", "HIT-6 score measured today is 64", {"number": 64}),
    ("daily_life_score", "HIT-6 score today is 64", {"number": 64}),
    ("daily_life_score", "HIT-6 score 64", {"number": 64}),
    ("two_medicines", "Duloxetine for 12 weeks at full dose did not help", _medicine("Duloxetine", 12)),
    ("two_medicines", "Amitriptyline for 12 weeks at full dose did not help", _medicine("Amitriptyline", 12)),
    ("two_medicines", "Metoprolol for 10 weeks at full dose did not help", _medicine("Metoprolol", 10)),
    ("cgrp", "No CGRP medicine has been used", {"choice": "never"}),
    ("therapy", "Relaxation training was tried", {}),
    ("other_treatments", "No other treatments are planned", {}),
    ("product", "onabotulinumtoxinA", {}),
    ("dose", "155 units over 31 sites", {"number": 155}),
    ("repeat_dose", "155 units over 31 sites", {"number": 155}),
    ("weeks_between", "every 12 weeks", _lasted(12, "weeks")),
    ("nothing_against", "No nerve or muscle disease, clotting disorder, allergy or skin infection", {"choice": "none"}),
]  # fmt: skip
