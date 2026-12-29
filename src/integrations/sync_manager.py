"""Google Sheets sync process management for KB testcase ingestion."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from loguru import logger

from .sync_gsheets_to_lancedb import run_sync

BASE_DIR = Path(__file__).parent
SYNC_DIR = BASE_DIR / "generated" / "sync"
SYNC_DIR.mkdir(parents=True, exist_ok=True)

PID_FILE = SYNC_DIR / "daily_sync_pid.json"
STATUS_FILE = SYNC_DIR / "sync_status.json"
LOG_FILE = SYNC_DIR / "daily_sync.log"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load_sync_status() -> dict:
    if not STATUS_FILE.exists():
        return {}
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_sync_status(status: dict):
    STATUS_FILE.write_text(json.dumps(status, indent=2), encoding="utf-8")


def sync_now(spreadsheet_url: str, worksheet: str = "", component: str = "") -> dict:
    """Run one-time sync and persist status metadata."""
    try:
        imported = run_sync(spreadsheet_url, worksheet, component, deduplicate=True)
        status = {
            "last_run": _now(),
            "success": True,
            "imported": imported,
            "error": "",
            "spreadsheet_url": spreadsheet_url,
            "worksheet": worksheet,
            "component": component,
        }
        save_sync_status(status)
        return status
    except Exception as exc:
        status = {
            "last_run": _now(),
            "success": False,
            "imported": 0,
            "error": str(exc),
            "spreadsheet_url": spreadsheet_url,
            "worksheet": worksheet,
            "component": component,
        }
        save_sync_status(status)
        raise


def _read_pid_info() -> dict:
    if not PID_FILE.exists():
        return {}
    try:
        return json.loads(PID_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_pid_info(data: dict):
    PID_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _is_pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def get_daily_sync_info() -> dict:
    info = _read_pid_info()
    pid = int(info.get("pid", 0) or 0)
    running = _is_pid_running(pid) if pid else False
    return {
        "running": running,
        "pid": pid,
        "started_at": info.get("started_at", ""),
        "spreadsheet_url": info.get("spreadsheet_url", ""),
        "worksheet": info.get("worksheet", ""),
        "component": info.get("component", ""),
        "daily_hour": info.get("daily_hour", 2),
        "log_file": str(LOG_FILE),
    }


def start_daily_sync(spreadsheet_url: str, worksheet: str = "", component: str = "", daily_hour: int = 2) -> dict:
    """Start detached daily sync daemon if not already running."""
    current = get_daily_sync_info()
    if current.get("running"):
        return current

    cmd = [
        sys.executable,
        str(BASE_DIR / "sync_gsheets_to_lancedb.py"),
        "--spreadsheet-url",
        spreadsheet_url,
        "--daily",
        "--daily-hour",
        str(int(daily_hour)),
    ]
    if worksheet:
        cmd.extend(["--worksheet", worksheet])
    if component:
        cmd.extend(["--component", component])

    with LOG_FILE.open("a", encoding="utf-8") as log_fp:
        proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=log_fp,
            stderr=log_fp,
            start_new_session=True,
        )

    info = {
        "pid": proc.pid,
        "started_at": _now(),
        "spreadsheet_url": spreadsheet_url,
        "worksheet": worksheet,
        "component": component,
        "daily_hour": int(daily_hour),
    }
    _write_pid_info(info)
    logger.info(f"Started daily sync daemon pid={proc.pid}")
    return get_daily_sync_info()


def stop_daily_sync() -> dict:
    """Stop detached daily sync daemon if running."""
    info = _read_pid_info()
    pid = int(info.get("pid", 0) or 0)
    if not pid:
        return get_daily_sync_info()

    if _is_pid_running(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception as exc:
            logger.warning(f"Failed to stop pid {pid}: {exc}")

    return get_daily_sync_info()
