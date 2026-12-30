"""Commands that run outside the web server."""

import argparse

import psycopg
from psycopg.rows import dict_row

from prior_auth.audit.chain import check_chains
from prior_auth.clinics.setup import set_up_clinic
from prior_auth.config import Settings
from prior_auth.demo.seed import load_demo
from prior_auth.documents.parser import serve
from prior_auth.documents.reader import keep_reading
from prior_auth.keys import create_keys
from prior_auth.migrate import migrate
from prior_auth.upkeep.removal import keep_cleaning
from prior_auth.worker.run import keep_working


def check_history(settings: Settings, seen: str | None) -> None:
    """The chain alone cannot show that the newest entries were removed. The code from last time can."""
    with psycopg.connect(settings.owner_database, row_factory=dict_row) as conn:
        found = check_chains(conn, settings.history_key)
        known = (
            seen is None
            or conn.execute(
                "select 1 from audit_event where encode(hash, 'hex') = %s", [seen]
            ).fetchone()
        )
    if found.broken:
        raise SystemExit(f"These history entries were changed or have a gap: {found.broken}")
    if not known:
        raise SystemExit("The entry you saw last time is gone. History was removed.")
    print(f"No changes or gaps in {found.entries} entries.")
    print(f"Keep this code outside the system and pass it with --seen next time: {found.newest}")


def open_files(settings: Settings) -> None:
    """Needs no key and no database, so it is started without them."""
    serve(settings.parser_socket)


def main() -> None:
    parser = argparse.ArgumentParser(prog="prior-auth", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("keys", help="create passwords and keys if they are missing")
    commands.add_parser("migrate", help="bring the database up to date")
    commands.add_parser("read-files", help="turn added files into pages, until stopped")
    commands.add_parser("work", help="do the slow jobs, until stopped")
    commands.add_parser("clean-up", help="delete what the clinic no longer keeps, once a day")
    commands.add_parser("open-files", help="the locked-away part that opens added files")
    commands.add_parser("load-demo", help="add the made-up clinic, only in demo mode")
    check = commands.add_parser("check-history", help="look for changed or missing entries")
    check.add_argument("--seen", help="the code printed by the last check")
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
        case "read-files":
            keep_reading(settings)
        case "work":
            keep_working(settings)
        case "clean-up":
            keep_cleaning(settings)
        case "open-files":
            open_files(settings)
        case "load-demo":
            load_demo(settings)
        case "check-history":
            check_history(settings, options.seen)
        case "setup":
            set_up_clinic(settings, options.clinic, options.time_zone, options.name, options.email)
