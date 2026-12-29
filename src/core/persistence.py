"""Persistence layer for sessions and app state.

Persistence is intentionally disabled so browser refresh starts a fresh session.
Public function signatures are kept for compatibility with existing call sites.
"""

from pathlib import Path


def get_session_persistence_path() -> Path:
    """Get path to the persistent assistant sessions JSON file."""
    return Path(__file__).parent / '.assistant_sessions.json'


def get_core_app_state_persistence_path() -> Path:
    """Get path to the persistent core app state JSON file."""
    return Path(__file__).parent / '.app_state.json'


def save_assistant_sessions_to_disk(sessions: dict) -> None:
    """No-op: assistant sessions are not persisted across refreshes."""
    return None


def load_assistant_sessions_from_disk() -> dict:
    """Always return empty state to force a fresh session on reload."""
    return {}


def save_core_app_state_to_disk(app_state: dict) -> None:
    """No-op: core app state is not persisted across refreshes."""
    return None


def load_core_app_state_from_disk() -> dict:
    """Always return empty state to force a fresh session on reload."""
    return {}
