"""
Sync Google Sheets test cases into LanceDB testcase KB.

Usage examples:
  python sync_gsheets_to_lancedb.py --spreadsheet-url "https://docs.google.com/spreadsheets/d/..." --worksheet "Test Cases" --component vms
  python sync_gsheets_to_lancedb.py --spreadsheet-url "https://docs.google.com/spreadsheets/d/..." --daily

Environment variables (optional):
  GOOGLE_SYNC_SPREADSHEET_URL
  GOOGLE_SYNC_WORKSHEET
  GOOGLE_SYNC_COMPONENT
"""

import argparse
import os
import time
from datetime import datetime, timedelta

from loguru import logger

from .google_sheets import read_test_cases_from_spreadsheet
from src.core.knowledge_base import get_kb


def run_sync(spreadsheet_url: str, worksheet: str, component: str, deduplicate: bool = True) -> int:
    """Read rows from Google Sheets and import into LanceDB testcase KB."""
    logger.info("Starting Google Sheets -> LanceDB sync")
    records = read_test_cases_from_spreadsheet(spreadsheet_url, worksheet_name=worksheet)
    logger.info(f"Fetched {len(records)} record(s) from Google Sheets")

    kb = get_kb()
    imported = kb.import_test_cases_from_records(
        records,
        default_component=component or "",
        deduplicate=deduplicate,
    )
    logger.info(f"Sync complete. Imported {imported} new testcase(s)")
    return imported


def run_daily(spreadsheet_url: str, worksheet: str, component: str, hour: int = 2):
    """Run sync once every day at the specified local hour."""
    logger.info(f"Daily sync daemon started. Next runs at {hour:02d}:00 local time")

    while True:
        now = datetime.now()
        next_run = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if next_run <= now:
            next_run = next_run + timedelta(days=1)

        wait_seconds = int((next_run - now).total_seconds())
        logger.info(f"Sleeping {wait_seconds}s until next sync at {next_run.isoformat(timespec='seconds')}")
        time.sleep(wait_seconds)

        try:
            run_sync(spreadsheet_url, worksheet, component, deduplicate=True)
        except Exception as exc:
            logger.exception(f"Daily sync failed: {exc}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync Google Sheets testcases into LanceDB KB")
    parser.add_argument(
        "--spreadsheet-url",
        default=os.getenv("GOOGLE_SYNC_SPREADSHEET_URL", ""),
        help="Google Sheets URL (or set GOOGLE_SYNC_SPREADSHEET_URL)",
    )
    parser.add_argument(
        "--worksheet",
        default=os.getenv("GOOGLE_SYNC_WORKSHEET", ""),
        help="Worksheet/tab name (optional)",
    )
    parser.add_argument(
        "--component",
        default=os.getenv("GOOGLE_SYNC_COMPONENT", ""),
        help="Default component/team for imported rows",
    )
    parser.add_argument(
        "--daily",
        action="store_true",
        help="Run as daily daemon",
    )
    parser.add_argument(
        "--daily-hour",
        type=int,
        default=2,
        help="Hour for daily sync in local time (0-23)",
    )
    parser.add_argument(
        "--no-deduplicate",
        action="store_true",
        help="Disable deduplication while importing",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    if not args.spreadsheet_url:
        raise ValueError("Missing spreadsheet URL. Use --spreadsheet-url or GOOGLE_SYNC_SPREADSHEET_URL.")

    if args.daily:
        run_daily(args.spreadsheet_url, args.worksheet, args.component, hour=args.daily_hour)
    else:
        run_sync(
            args.spreadsheet_url,
            args.worksheet,
            args.component,
            deduplicate=(not args.no_deduplicate),
        )


if __name__ == "__main__":
    main()
