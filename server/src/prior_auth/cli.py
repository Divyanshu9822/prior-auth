"""Commands that run outside the web server."""

import argparse

import psycopg
from psycopg.rows import dict_row

from prior_auth.audit.chain import check_chains
from prior_auth.clinics.setup import set_up_clinic
from prior_auth.config import Settings
from prior_auth.demo.seed import load_demo
from prior_auth.keys import create_keys
from prior_auth.migrate import migrate


def check_history(settings: Settings) -> None:
    with psycopg.connect(settings.owner_database, row_factory=dict_row) as conn:
        broken = check_chains(conn, settings.history_key)
    if broken:
        raise SystemExit(f"History entry {broken} does not match the one before it.")
    print("The history is complete and unchanged.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="prior-auth", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("keys", help="create passwords and keys if they are missing")
    commands.add_parser("migrate", help="bring the database up to date")
    commands.add_parser("load-demo", help="add the made-up clinic, only in demo mode")
    commands.add_parser("check-history", help="look for changed or missing history entries")
    setup = commands.add_parser("setup", help="add the clinic and its first administrator")
    setup.add_argument("--clinic", required=True)
    setup.add_argument("--time-zone", default="America/New_York")
    setup.add_argument("--name", required=True, help="the administrator's name")
    setup.add_argument("--email", required=True)
    options = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]
    match options.command:
        case "keys":
            create_keys(settings)
        case "migrate":
            migrate(settings)
        case "load-demo":
            load_demo(settings)
        case "check-history":
            check_history(settings)
        case "setup":
            set_up_clinic(settings, options.clinic, options.time_zone, options.name, options.email)
