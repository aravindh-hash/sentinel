"""
Assistant Module for Sentinel QA

This module contains all assistant-related functionality including:
- Session management (create, delete, switch)
- Bug scope loading and searching
- Answer generation (general and bug-specific)
- Chat UI rendering
- Background processing

Extracted from ui.py for better code organization.
"""

import streamlit as st
import time
import re
import json
from pathlib import Path
from html import escape
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from loguru import logger

from config import APP_CONFIG, JIRA_CONFIG, validate_jira_config
from src.core.persistence import (
    get_session_persistence_path,
    save_assistant_sessions_to_disk,
    load_assistant_sessions_from_disk,
)
from src.core.jira_client import (
    fetch_bugs_from_filter,
    fetch_full_context,
    fetch_full_context_streaming,
    JiraError,
    JiraNotFoundError,
    search_issues_detailed,
)
from src.core.knowledge_base import get_kb
from src.core.ollama_client import call_llm, call_llm_stream, check_ollama_health, OllamaError
import src.core.assistant_core as assistant_core


# =============================================================================
# Executors for Background Processing
# =============================================================================

_BUG_SCOPE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix='assistant-bug-scope')
_ASSISTANT_ANSWER_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix='assistant-answer')


# =============================================================================
# Constants
# =============================================================================

ASSISTANT_SESSION_STATE_FIELDS = (
    'assistant_messages',
    'assistant_mode',
    'assistant_bug_scope',
    'assistant_bug_results',
    'assistant_bug_scope_label',
    'assistant_bug_loaded_scope',
    'assistant_bug_fetch_error',
    'assistant_answer_cache',
)

HINTS = {
    "assistant_bugs_mode": "Bugs mode: ask by sprint, labels, owner, login flow, or bug IDs.",
    "assistant_general_mode": "General mode: ask quality, process, and test strategy questions.",
    "team_context_with_kb": "Team Context: <code>{team}</code> — Using domain KB & existing tests",
    "team_context_missing": "No team selected — Select a team in the sidebar for better test generation",
    "workflow_hidden": "Workflow is hidden. Click Update KB to open step-by-step actions.",
}


# =============================================================================
# Snapshot and State Capture
# =============================================================================

def _copy_bug_results_for_snapshot(bugs: list[dict] | None, limit: int = 200) -> list[dict]:
    """Keep bug snapshots lightweight for fast session switching."""
    if not bugs:
        return []
    return [dict(item) for item in bugs[:limit]]


def _default_assistant_messages() -> list[dict]:
    """Return the default greeting message for new assistant sessions."""
    return [{
        'role': 'assistant',
        'content': 'Ask me about quality, testing strategy, or bugs.'
    }]


def _capture_assistant_snapshot() -> dict:
    """Capture current assistant state into a snapshot for session storage."""
    snapshot = {}
    for key in ASSISTANT_SESSION_STATE_FIELDS:
        value = st.session_state.get(key)
        if key == 'assistant_bug_results':
            snapshot[key] = _copy_bug_results_for_snapshot(value)
        else:
            snapshot[key] = deepcopy(value)
    if not snapshot.get('assistant_messages'):
        snapshot['assistant_messages'] = _default_assistant_messages()
    if snapshot.get('assistant_mode') not in {'general', 'bugs'}:
        snapshot['assistant_mode'] = 'general'
    if snapshot.get('assistant_bug_results') is None:
        snapshot['assistant_bug_results'] = []
    if snapshot.get('assistant_answer_cache') is None:
        snapshot['assistant_answer_cache'] = {}
    return snapshot


def _apply_assistant_snapshot(snapshot: dict) -> None:
    """Apply a snapshot back into session state."""
    for key in ASSISTANT_SESSION_STATE_FIELDS:
        st.session_state[key] = deepcopy(snapshot.get(key))

    if not st.session_state.get('assistant_messages'):
        st.session_state.assistant_messages = _default_assistant_messages()

    # Runtime async flags stay process-local and should not travel across sessions.
    st.session_state.assistant_bug_future = None
    st.session_state.assistant_bug_future_scope = ''
    st.session_state.assistant_bug_fetching = False
    st.session_state.assistant_bug_fetch_started_at = 0.0
    st.session_state.assistant_answer_future = None
    st.session_state.assistant_answer_fetching = False
    st.session_state.assistant_answer_started_at = 0.0
    st.session_state.assistant_answer_question = ''
    st.session_state.assistant_answer_pending_context_signature = None
    st.session_state.assistant_answer_future_cache_key = None
    st.session_state.assistant_stream_pending = None


# =============================================================================
# Persistence Wrappers
# =============================================================================

def _get_session_persistence_path() -> Path:
    """Wrapper for persistence module - returns session persistence path."""
    return get_session_persistence_path()


def _save_assistant_sessions_to_disk() -> None:
    """Wrapper for persistence module - saves assistant sessions."""
    sessions = st.session_state.get('assistant_sessions', {})
    save_assistant_sessions_to_disk(sessions)


def _load_assistant_sessions_from_disk() -> dict:
    """Wrapper for persistence module - loads assistant sessions."""
    return load_assistant_sessions_from_disk()


# =============================================================================
# Session Management
# =============================================================================

def _assistant_max_sessions() -> int:
    """Get the maximum number of assistant sessions allowed."""
    max_sessions = APP_CONFIG.get('assistant_max_sessions', 5)
    try:
        return max(1, int(max_sessions))
    except (TypeError, ValueError):
        return 5


def _set_assistant_session_notice(message: str, level: str = 'success', ttl_seconds: float = 8.0) -> None:
    """Set a temporary session notice with auto-dismiss."""
    ttl = max(1.0, float(ttl_seconds))
    st.session_state.assistant_session_notice_token = int(st.session_state.get('assistant_session_notice_token', 0)) + 1
    st.session_state.assistant_session_notice = message
    st.session_state.assistant_session_notice_level = level
    st.session_state.assistant_session_notice_duration = ttl
    st.session_state.assistant_session_notice_started_at = time.time()
    st.session_state.assistant_session_notice_expires_at = st.session_state.assistant_session_notice_started_at + ttl


def _render_assistant_session_notice() -> None:
    """Render and manage session notice display."""
    notice = (st.session_state.get('assistant_session_notice') or '').strip()
    if not notice:
        return

    expires_at = float(st.session_state.get('assistant_session_notice_expires_at') or 0.0)
    if expires_at and time.time() > expires_at:
        st.session_state.assistant_session_notice = ''
        st.session_state.assistant_session_notice_level = 'info'
        st.session_state.assistant_session_notice_duration = 0.0
        st.session_state.assistant_session_notice_started_at = 0.0
        st.session_state.assistant_session_notice_expires_at = 0.0
        return

    now = time.time()
    duration = float(st.session_state.get('assistant_session_notice_duration') or 5.0)
    started_at = float(st.session_state.get('assistant_session_notice_started_at') or now)
    remaining = max(0.0, expires_at - now) if expires_at else duration
    elapsed = max(0.0, now - started_at)
    progress_pct = int(max(0.0, min(100.0, ((duration - elapsed) / duration) * 100.0))) if duration else 0

    level = (st.session_state.get('assistant_session_notice_level') or 'info').lower()
    style_map = {
        'success': ('toast-success', 'Session Created', 'S'),
        'warning': ('toast-warning', 'Session Updated', '!'),
        'error': ('toast-error', 'Session Issue', 'X'),
        'info': ('toast-info', 'Session Updated', 'I'),
    }
    toast_class, title, icon = style_map.get(level, style_map['info'])
    safe_notice = escape(notice)
    meta_text = f'Dismissing in {int(round(remaining))}s'
    token = int(st.session_state.get('assistant_session_notice_token', 0))
    st.markdown(
        f'<div id="assistant-toast-{token}" class="assistant-session-toast {toast_class} auto-dismiss" style="--toast-dismiss-delay:{max(0.2, remaining)}s;">'
        f'<span class="toast-icon">{icon}</span>'
        '<div class="toast-content">'
        f'<p class="toast-title">{title}</p>'
        f'<div class="toast-message">{safe_notice}</div>'
        f'<div class="toast-meta">{meta_text}</div>'
        '<div class="toast-progress-track">'
        f'<div class="toast-progress-bar" style="width:{progress_pct}%;animation-duration:{max(0.2, remaining)}s;"></div>'
        '</div>'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )


def _touch_active_assistant_session() -> None:
    """Update the active session's last-modified timestamp."""
    active_session_id = st.session_state.get('assistant_active_session_id')
    sessions = st.session_state.get('assistant_sessions', {})
    if not active_session_id or active_session_id not in sessions:
        return

    current = sessions[active_session_id]
    current['snapshot'] = _capture_assistant_snapshot()
    current['updated_at'] = time.time()

    if current.get('name', '').startswith('Session '):
        for message in st.session_state.get('assistant_messages', []):
            if message.get('role') == 'user':
                text = (message.get('content') or '').strip()
                if text:
                    trimmed = text[:42]
                    current['name'] = trimmed + ('...' if len(text) > 42 else '')
                break
    
    _save_assistant_sessions_to_disk()


def _evict_oldest_assistant_session(
    protected_session_ids: set[str] | None = None,
    protect_active_session: bool = True,
) -> tuple[str, str] | None:
    """Remove the oldest session that is not protected."""
    sessions = st.session_state.get('assistant_sessions', {})
    protected_ids = set(protected_session_ids or set())
    active_session_id = st.session_state.get('assistant_active_session_id')
    if protect_active_session and active_session_id:
        protected_ids.add(active_session_id)
    candidates = [
        (session_id, payload)
        for session_id, payload in sessions.items()
        if session_id not in protected_ids
    ]
    if not candidates:
        return None

    oldest_id, _ = min(candidates, key=lambda item: item[1].get('updated_at', 0.0))
    oldest_name = sessions.get(oldest_id, {}).get('name', oldest_id)
    sessions.pop(oldest_id, None)
    _save_assistant_sessions_to_disk()
    return oldest_id, oldest_name


def _enforce_assistant_session_limit(protected_session_ids: set[str] | None = None) -> list[str]:
    """Evict old sessions if limit is exceeded."""
    evicted_names = []
    sessions = st.session_state.get('assistant_sessions', {})
    explicit_protected_ids = set(protected_session_ids or set())
    while len(sessions) > _assistant_max_sessions():
        evicted = _evict_oldest_assistant_session(protected_session_ids=explicit_protected_ids)
        if evicted is None and len(sessions) > _assistant_max_sessions():
            evicted = _evict_oldest_assistant_session(
                protected_session_ids=explicit_protected_ids,
                protect_active_session=False,
            )
        if evicted is None:
            break
        _, evicted_name = evicted
        evicted_names.append(evicted_name)
    return evicted_names


def _normalize_assistant_sessions_state() -> None:
    """Normalize session state to maintain consistency."""
    sessions = st.session_state.get('assistant_sessions')
    if not isinstance(sessions, dict) or not sessions:
        return

    max_sessions = _assistant_max_sessions()
    active_id = st.session_state.get('assistant_active_session_id')
    ordered_ids = sorted(
        sessions.keys(),
        key=lambda session_id: sessions.get(session_id, {}).get('created_at', 0.0),
        reverse=True,
    )
    keep_ids = ordered_ids[:max_sessions]

    if active_id in sessions and active_id not in keep_ids:
        if keep_ids:
            keep_ids[-1] = active_id
        else:
            keep_ids = [active_id]

    normalized = {session_id: sessions[session_id] for session_id in keep_ids if session_id in sessions}
    st.session_state.assistant_sessions = normalized

    if active_id not in normalized and normalized:
        st.session_state.assistant_active_session_id = next(iter(normalized.keys()))


def _create_new_assistant_session(keep_scope: bool = False) -> tuple[str | None, list[str]]:
    """Create a new assistant session."""
    sessions = st.session_state.get('assistant_sessions', {})
    if len(sessions) >= _assistant_max_sessions():
        return None, []

    counter = int(st.session_state.get('assistant_session_counter', 0)) + 1
    st.session_state.assistant_session_counter = counter
    new_id = f'session-{counter}'

    messages = _default_assistant_messages()

    snapshot = {
        'assistant_messages': messages,
        'assistant_mode': 'general',
        'assistant_bug_scope': '',
        'assistant_bug_results': [],
        'assistant_bug_scope_label': '',
        'assistant_bug_loaded_scope': '',
        'assistant_bug_fetch_error': '',
        'assistant_answer_cache': {},
    }

    if keep_scope:
        snapshot['assistant_mode'] = st.session_state.get('assistant_mode', 'general')
        snapshot['assistant_bug_scope'] = st.session_state.get('assistant_bug_scope', '')
        snapshot['assistant_bug_results'] = _copy_bug_results_for_snapshot(st.session_state.get('assistant_bug_results', []))
        snapshot['assistant_bug_scope_label'] = st.session_state.get('assistant_bug_scope_label', '')
        snapshot['assistant_bug_loaded_scope'] = st.session_state.get('assistant_bug_loaded_scope', '')
        snapshot['assistant_bug_fetch_error'] = st.session_state.get('assistant_bug_fetch_error', '')

    now = time.time()
    st.session_state.assistant_sessions[new_id] = {
        'name': f'Session {counter}',
        'created_at': now,
        'updated_at': now,
        'snapshot': snapshot,
    }
    _save_assistant_sessions_to_disk()

    return new_id, []


def _delete_assistant_session(session_id: str) -> tuple[bool, str]:
    """Delete an assistant session."""
    sessions = st.session_state.get('assistant_sessions', {})
    if session_id not in sessions:
        return False, ''
    if len(sessions) <= 1:
        return False, ''

    deleted_name = sessions.get(session_id, {}).get('name', session_id)
    sessions.pop(session_id, None)

    active_id = st.session_state.get('assistant_active_session_id')
    if active_id == session_id:
        remaining_ids = sorted(
            sessions.keys(),
            key=lambda sid: sessions[sid].get('created_at', 0.0),
            reverse=True,
        )
        if remaining_ids:
            replacement_id = remaining_ids[0]
            st.session_state.assistant_active_session_id = replacement_id
            _apply_assistant_snapshot(sessions[replacement_id].get('snapshot', {}))
    
    _save_assistant_sessions_to_disk()
    return True, deleted_name


def _switch_assistant_session(session_id: str) -> None:
    """Switch to a different assistant session."""
    sessions = st.session_state.get('assistant_sessions', {})
    if session_id not in sessions:
        return

    _touch_active_assistant_session()
    st.session_state.assistant_active_session_id = session_id
    _apply_assistant_snapshot(sessions[session_id].get('snapshot', {}))
    st.session_state.assistant_session_applied = True
    sessions[session_id]['updated_at'] = time.time()
    _save_assistant_sessions_to_disk()


def _init_assistant_session_manager() -> None:
    """Initialize or restore assistant sessions from persistence."""
    if 'assistant_sessions' in st.session_state and 'assistant_active_session_id' in st.session_state:
        active_id = st.session_state.assistant_active_session_id
        sessions = st.session_state.assistant_sessions
        _enforce_assistant_session_limit(protected_session_ids={active_id} if active_id else None)
        _normalize_assistant_sessions_state()
        sessions = st.session_state.assistant_sessions
        active_id = st.session_state.assistant_active_session_id
        if active_id not in sessions and sessions:
            st.session_state.assistant_active_session_id = next(iter(sessions.keys()))
            active_id = st.session_state.assistant_active_session_id
        if not st.session_state.get('assistant_session_applied') and active_id in sessions:
            _apply_assistant_snapshot(sessions[active_id].get('snapshot', {}))
            st.session_state.assistant_session_applied = True
        return

    # Try to load persisted sessions from disk
    persisted_sessions = _load_assistant_sessions_from_disk()
    if persisted_sessions:
        st.session_state.assistant_sessions = persisted_sessions
        
        if persisted_sessions:
            active_id = max(
                persisted_sessions.keys(),
                key=lambda sid: persisted_sessions[sid].get('updated_at', 0.0)
            )
            st.session_state.assistant_active_session_id = active_id
            st.session_state.assistant_session_applied = False
            
            counter = 1
            for sid in persisted_sessions.keys():
                try:
                    num = int(sid.split('-')[-1])
                    counter = max(counter, num + 1)
                except (ValueError, IndexError):
                    pass
            st.session_state.assistant_session_counter = counter
        return

    # Create fresh sessions
    now = time.time()
    initial_snapshot = _capture_assistant_snapshot()
    st.session_state.assistant_session_counter = 1
    st.session_state.assistant_active_session_id = 'session-1'
    st.session_state.assistant_session_applied = True
    st.session_state.assistant_sessions = {
        'session-1': {
            'name': 'Session 1',
            'created_at': now,
            'updated_at': now,
            'snapshot': initial_snapshot,
        }
    }
    _save_assistant_sessions_to_disk()


# =============================================================================
# Message and UI Helpers
# =============================================================================

def _append_assistant_message(role: str, content: str):
    """Append a message to the chat history."""
    st.session_state.assistant_messages.append({
        'role': role,
        'content': content,
    })
    _touch_active_assistant_session()


def _render_assistant_hint(hint_key: str):
    """Render a hint message."""
    hint_text = HINTS.get(hint_key, "")
    if not hint_text:
        return
    st.markdown(f'<p class="assistant-hint">{hint_text}</p>', unsafe_allow_html=True)


def _get_missing_jira_settings() -> list[str]:
    """Return missing required JIRA environment variables."""
    missing = []
    if not JIRA_CONFIG.get('base_url'):
        missing.append('JIRA_BASE_URL')
    if not JIRA_CONFIG.get('email'):
        missing.append('JIRA_EMAIL')
    if not JIRA_CONFIG.get('token'):
        missing.append('JIRA_TOKEN')
    return missing


def _modern_message(message: str, style: str = "info"):
    """Display a modern, subtle message without emoji."""
    styles = {
        "info": "text-align: left; color: #888; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #444;",
        "warning": "text-align: left; color: #d4a574; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #d4a574;",
        "success": "text-align: left; color: #7ac943; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #7ac943;",
        "error": "text-align: left; color: #ff6b6b; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #ff6b6b;",
    }
    style_str = styles.get(style, styles["info"])
    st.markdown(f'<div style="padding-left: 14px; {style_str}">{message}</div>', unsafe_allow_html=True)


# =============================================================================
# JIRA and Formatting Helpers
# =============================================================================

def _extract_jira_key(text: str) -> str | None:
    """Extract a JIRA ticket key from free text or a URL."""
    match = re.search(r'\b([A-Z][A-Z0-9]+-\d+)\b', (text or '').upper())
    return match.group(1) if match else None


def _is_bug_or_jira_question(question: str) -> bool:
    """Determine whether the question requires JIRA data."""
    lowered = question.lower()
    triggers = [
        'bug', 'bugs', 'jira', 'ticket', 'sprint', 'label', 'labels',
        'open', 'closed', 'fixed', 'raised', 'bug ids', 'bug id'
    ]
    return any(trigger in lowered for trigger in triggers)


def _format_jira_link(issue_key: str) -> str:
    """Format a JIRA issue key as a markdown link."""
    base_url = (JIRA_CONFIG.get('base_url') or '').rstrip('/')
    if not base_url:
        return issue_key
    return f'[{issue_key}]({base_url}/browse/{issue_key})'


def _format_root_ticket_summary(root_ticket: dict) -> str:
    """Create a compact summary of the root ticket context."""
    labels = ', '.join(root_ticket.get('labels', [])[:4]) or 'None'
    components = ', '.join(root_ticket.get('components', [])[:4]) or 'None'
    sprint = root_ticket.get('sprint') or 'None'
    return (
        f"Root ticket: {_format_jira_link(root_ticket.get('key', ''))} - {root_ticket.get('summary', 'No summary')}\n"
        f"Status: {root_ticket.get('status', 'Unknown')} | Priority: {root_ticket.get('priority', 'Unknown')} | Sprint: {sprint}\n"
        f"Components: {components}\n"
        f"Labels: {labels}"
    )


def _fetch_root_ticket_context(root_ticket_input: str) -> tuple[dict | None, str]:
    """Fetch root ticket context for the analyst assistant."""
    jira_key = _extract_jira_key(root_ticket_input)
    if not jira_key:
        return None, 'Add a valid root JIRA ticket key or ticket link.'

    if not validate_jira_config():
        missing_settings = _get_missing_jira_settings()
        missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
        return None, f'JIRA is not configured. Add {missing_text} to .env and restart the app.'

    try:
        return fetch_full_context(jira_key, include_linked=True, deep=False), ''
    except JiraNotFoundError as exc:
        return None, str(exc)
    except JiraError as exc:
        return None, f'JIRA lookup failed: {exc}'


def _format_bug_listing(bugs: list[dict], limit: int = 25) -> str:
    """Format bugs with hyperlinks for markdown display."""
    if not bugs:
        return 'No matching bugs found.'

    lines = []
    for bug in bugs[:limit]:
        labels = ', '.join(bug.get('labels', [])[:3]) or 'None'
        sprint = bug.get('sprint') or 'No sprint'
        lines.append(
            f"- {_format_jira_link(bug.get('key', 'BUG'))} - {bug.get('summary', 'Untitled')} | "
            f"Status: {bug.get('status', 'Unknown')} | Sprint: {sprint} | Labels: {labels}"
        )
    return '\n'.join(lines)


def _format_knowledge_sources(kb_results: list[dict]) -> str:
    """Format KB source references for the assistant answer."""
    if not kb_results:
        return 'No relevant knowledge base documents found.'

    lines = []
    for item in kb_results[:5]:
        source_name = Path(item.get('source', 'unknown')).name
        lines.append(f"- {source_name} ({item.get('category', 'general')})")
    return '\n'.join(lines)


# =============================================================================
# Bug Scope Loading
# =============================================================================

def _extract_bug_scope(scope_text: str) -> tuple[str | None, str | None]:
    """Parse bug scope input as filter, ticket, or project."""
    scope_text = (scope_text or '').strip()
    if not scope_text:
        return None, None

    filter_match = re.search(r'(?:filter(?:=|/)|filterView=)(\d+)', scope_text, re.IGNORECASE)
    if filter_match:
        return 'filter', filter_match.group(1)

    if scope_text.isdigit():
        return 'filter', scope_text

    ticket_key = _extract_jira_key(scope_text)
    if ticket_key:
        return 'ticket', ticket_key

    project_match = re.fullmatch(r'[A-Z][A-Z0-9]+', scope_text.upper())
    if project_match:
        return 'project', project_match.group(0)

    return 'raw', scope_text


def _issue_type_name(issue: dict) -> str:
    """Normalize issue type names."""
    issue_type = issue.get('issue_type')
    if issue_type:
        return str(issue_type).strip().lower()

    issuetype = issue.get('issuetype')
    if isinstance(issuetype, dict):
        return str(issuetype.get('name', '')).strip().lower()

    return ''


def _collect_bug_issues(payload) -> list[dict]:
    """Recursively collect unique bug issues from a JIRA context payload."""
    bugs: list[dict] = []
    seen_keys: set[str] = set()

    def visit(node):
        if isinstance(node, dict):
            issue_key = node.get('key')
            if issue_key and _issue_type_name(node) == 'bug' and issue_key not in seen_keys:
                seen_keys.add(issue_key)
                bugs.append(node)

            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(payload)
    return bugs


def _collect_related_subitems(payload) -> list[dict]:
    """Collect subtasks/children from a deep JIRA context payload."""
    related: list[dict] = []
    seen_keys: set[str] = set()

    def add_issue(issue: dict):
        issue_key = _issue_key(issue)
        if issue_key and issue_key not in seen_keys:
            seen_keys.add(issue_key)
            related.append(issue)

    def visit(node, parent_kind: str = ''):
        if isinstance(node, dict):
            issue_key = _issue_key(node)
            node_type = _issue_type_name(node)

            if issue_key and parent_kind in {'subtasks', 'epic_children', 'linked_issues'}:
                if node_type == 'bug' or parent_kind == 'subtasks':
                    add_issue(node)

            for key, value in node.items():
                next_parent = key if key in {'subtasks', 'epic_children', 'linked_issues'} else parent_kind
                visit(value, next_parent)
        elif isinstance(node, list):
            for item in node:
                visit(item, parent_kind)

    visit(payload)
    return related


def _issue_key(issue: dict) -> str:
    """Return a normalized issue key."""
    return str(issue.get('key', '')).strip().upper()


def _append_unique_issues(target: list[dict], seen_keys: set[str], issues: list[dict]) -> None:
    """Append issues to a list only if their key has not been seen yet."""
    for issue in issues:
        key = _issue_key(issue)
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        target.append(issue)


def _search_related_bugs(question: str, root_ticket: dict) -> list[dict]:
    """Search for related bugs in the root ticket's project."""
    project_key = root_ticket.get('key', '').split('-', 1)[0]
    if not project_key:
        return []

    query_terms = assistant_core.extract_query_terms(question)
    jql = f'project = {project_key} AND issuetype = Bug ORDER BY created DESC'
    bugs = search_issues_detailed(jql, max_results=100)

    if query_terms:
        text_query = ' '.join(query_terms[:2]).replace('"', '')
        if text_query:
            narrowed_jql = (
                f'project = {project_key} AND issuetype = Bug '
                f'AND text ~ "{text_query}" ORDER BY created DESC'
            )
            narrowed_bugs = search_issues_detailed(narrowed_jql, max_results=100)
            if narrowed_bugs:
                bugs = narrowed_bugs

    return assistant_core.filter_bugs_with_topic_terms(bugs, question, root_ticket)


def _search_related_bugs_for_ticket(ticket_key: str, root_context: dict) -> list[dict]:
    """Find bug issues related to a ticket through common JIRA hierarchy/link relationships."""
    bugs = _collect_bug_issues(root_context)
    related_items = _collect_related_subitems(root_context)
    seen_keys = {_issue_key(issue) for issue in bugs if _issue_key(issue)}

    if related_items:
        _append_unique_issues(bugs, seen_keys, related_items)

    jql_queries = [
        f'parent = {ticket_key} AND issuetype = Bug ORDER BY created DESC',
        f'"Parent Link" = {ticket_key} AND issuetype = Bug ORDER BY created DESC',
        f'"Epic Link" = {ticket_key} AND issuetype = Bug ORDER BY created DESC',
        f'issue in linkedIssues("{ticket_key}") AND issuetype = Bug ORDER BY created DESC',
    ]

    for jql in jql_queries:
        try:
            related_bugs = search_issues_detailed(jql, max_results=150)
        except Exception:
            related_bugs = []

        _append_unique_issues(bugs, seen_keys, related_bugs)

    return bugs


def _search_ticket_scope_fast(ticket_key: str) -> list[dict]:
    """Fast-path JQL search for tickets related to a root key."""
    issues: list[dict] = []
    seen_keys: set[str] = set()

    jql_queries = [
        f'parent = {ticket_key} ORDER BY created DESC',
        f'"Parent Link" = {ticket_key} ORDER BY created DESC',
        f'"Epic Link" = {ticket_key} ORDER BY created DESC',
        f'issue in linkedIssues("{ticket_key}") ORDER BY created DESC',
    ]

    for jql in jql_queries:
        try:
            results = search_issues_detailed(jql, max_results=200)
        except Exception:
            results = []
        _append_unique_issues(issues, seen_keys, results)

    return issues


def _load_bug_scope_data(scope_text: str) -> tuple[str, list[dict], str]:
    """Load bug data for a root scope, including hierarchy and common JIRA relations."""
    scope_kind, scope_value = _extract_bug_scope(scope_text)
    if not scope_kind or not scope_value:
        return '', [], 'Provide a root bug scope such as filter id/link, ticket key/link, or project key.'

    try:
        if scope_kind == 'filter':
            bugs = fetch_bugs_from_filter(scope_value)
            return f'filter {scope_value}', bugs, ''

        if scope_kind == 'project':
            jql = f'project = {scope_value} AND issuetype = Bug ORDER BY created DESC'
            bugs = search_issues_detailed(jql, max_results=150)
            return f'project {scope_value}', bugs, ''

        if scope_kind == 'ticket':
            bugs = _search_ticket_scope_fast(scope_value)

            if not bugs:
                root_context = fetch_full_context(scope_value, include_linked=True, deep=False)
                bugs = _search_related_bugs_for_ticket(scope_value, root_context)

            if not bugs:
                bugs = _collect_related_subitems(root_context)

            if not bugs:
                return f'ticket {scope_value}', [], (
                    f'No bug tickets were found under {scope_value}. '
                    'If the bugs are linked through a different hierarchy or filter, '
                    'share that scope and I can trace it.'
                )

            return f'ticket {scope_value}', bugs, ''

        return '', [], 'Unsupported bug scope. Use filter id/link, ticket key/link, or project key.'
    except JiraNotFoundError as exc:
        return '', [], str(exc)
    except JiraError as exc:
        return '', [], f'Bug lookup failed: {exc}'


def _queue_bug_scope_fetch() -> None:
    """Start loading the current bug scope in the background."""
    scope_text = (st.session_state.get('assistant_bug_scope') or '').strip()
    if not scope_text:
        st.session_state.assistant_bug_results = []
        st.session_state.assistant_bug_scope_label = ''
        st.session_state.assistant_bug_loaded_scope = ''
        st.session_state.assistant_bug_future = None
        st.session_state.assistant_bug_future_scope = ''
        st.session_state.assistant_bug_fetch_error = ''
        st.session_state.assistant_bug_fetching = False
        st.session_state.assistant_bug_fetch_started_at = 0.0
        return

    if st.session_state.assistant_bug_loaded_scope == scope_text and st.session_state.assistant_bug_results:
        return

    existing_future = st.session_state.get('assistant_bug_future')
    if existing_future and st.session_state.get('assistant_bug_future_scope') == scope_text and not existing_future.done():
        st.session_state.assistant_bug_fetching = True
        return

    if existing_future and not existing_future.done():
        try:
            existing_future.cancel()
        except Exception:
            pass

    st.session_state.assistant_bug_fetching = True
    st.session_state.assistant_bug_fetch_error = ''
    st.session_state.assistant_bug_fetch_started_at = time.time()
    st.session_state.assistant_bug_future_scope = scope_text
    st.session_state.assistant_bug_scope_label = ''

    st.session_state.assistant_bug_future = _BUG_SCOPE_EXECUTOR.submit(_load_bug_scope_data, scope_text)


def _clear_bug_scope() -> None:
    """Clear the currently selected bug scope and any loaded bug results."""
    existing_future = st.session_state.get('assistant_bug_future')
    if existing_future and not existing_future.done():
        try:
            existing_future.cancel()
        except Exception:
            pass

    st.session_state.assistant_bug_scope = ''
    st.session_state.assistant_bug_results = []
    st.session_state.assistant_bug_scope_label = ''
    st.session_state.assistant_bug_loaded_scope = ''
    st.session_state.assistant_bug_future = None
    st.session_state.assistant_bug_future_scope = ''
    st.session_state.assistant_bug_fetch_error = ''
    st.session_state.assistant_bug_fetching = False
    st.session_state.assistant_bug_fetch_started_at = 0.0


def _poll_bug_scope_fetch() -> None:
    """Promote finished background bug lookups into session state."""
    future = st.session_state.get('assistant_bug_future')
    if not future:
        return

    if future.done():
        try:
            scope_label, bugs, error = future.result()
            st.session_state.assistant_bug_scope_label = scope_label
            st.session_state.assistant_bug_results = bugs
            st.session_state.assistant_bug_loaded_scope = st.session_state.get('assistant_bug_future_scope', '')
            st.session_state.assistant_bug_fetch_error = error
        except Exception as exc:
            st.session_state.assistant_bug_scope_label = ''
            st.session_state.assistant_bug_results = []
            st.session_state.assistant_bug_fetch_error = f'Bug lookup failed: {exc}'
        finally:
            st.session_state.assistant_bug_future = None
            st.session_state.assistant_bug_future_scope = ''
            st.session_state.assistant_bug_fetching = False
            st.session_state.assistant_bug_fetch_started_at = 0.0
    else:
        st.session_state.assistant_bug_fetching = True


def _ensure_bug_scope_loaded() -> None:
    """Fetch the current bug scope data once and cache it in session state."""
    scope_text = (st.session_state.get('assistant_bug_scope') or '').strip()
    if not scope_text:
        st.session_state.assistant_bug_results = []
        st.session_state.assistant_bug_scope_label = ''
        st.session_state.assistant_bug_loaded_scope = ''
        st.session_state.assistant_bug_fetch_error = ''
        st.session_state.assistant_bug_fetching = False
        return

    if st.session_state.assistant_bug_loaded_scope == scope_text and st.session_state.assistant_bug_results:
        return

    st.session_state.assistant_bug_fetching = True
    st.session_state.assistant_bug_fetch_error = ''

    with st.spinner(f'Fetching bugs for {scope_text}...'):
        scope_label, bugs, error = _load_bug_scope_data(scope_text)

    st.session_state.assistant_bug_fetching = False
    st.session_state.assistant_bug_scope_label = scope_label
    st.session_state.assistant_bug_results = bugs
    st.session_state.assistant_bug_loaded_scope = scope_text
    st.session_state.assistant_bug_fetch_error = error


def _resolve_bug_scope(scope_text: str) -> tuple[str, list[dict], str]:
    """Resolve bug scope to a label and bug list."""
    scope_kind, scope_value = _extract_bug_scope(scope_text)
    if not scope_kind or not scope_value:
        return '', [], 'Provide a root bug scope such as filter id/link, ticket key/link, or project key.'

    try:
        if scope_kind == 'filter':
            bugs = fetch_bugs_from_filter(scope_value)
            return f'filter {scope_value}', bugs, ''

        if scope_kind == 'project':
            jql = f'project = {scope_value} AND issuetype = Bug ORDER BY created DESC'
            bugs = search_issues_detailed(jql, max_results=150)
            return f'project {scope_value}', bugs, ''

        if scope_kind == 'ticket':
            root_context = fetch_full_context(scope_value, include_linked=True, deep=True)
            bugs = _search_related_bugs_for_ticket(scope_value, root_context)

            if not bugs:
                return f'ticket {scope_value}', [], (
                    f'No bug tickets were found under {scope_value}. '
                    'If the bugs are linked through a different hierarchy or filter, '
                    'share that scope and I can trace it.'
                )

            return f'ticket {scope_value}', bugs, ''

        return '', [], 'Unsupported bug scope. Use filter id/link, ticket key/link, or project key.'
    except JiraNotFoundError as exc:
        return '', [], str(exc)
    except JiraError as exc:
        return '', [], f'Bug lookup failed: {exc}'


# =============================================================================
# Context and Knowledge Base
# =============================================================================

def _infer_user_intent_from_context(conversation_context: str) -> str:
    """Infer the user's apparent intent from recent conversation."""
    if not conversation_context:
        return ''
    context_lower = conversation_context.lower()
    
    intents = {
        'bug-count': ['how many', 'count', 'total', 'number of', 'how many bugs'],
        'bug-list': ['list', 'show', 'what are', 'which', 'display'],
        'root-cause': ['why', 'reason', 'cause', 'root cause', 'what caused'],
        'priority-analysis': ['priority', 'high priority', 'critical', 'urgent'],
        'trend': ['trend', 'increasing', 'pattern', 'history', 'over time'],
        'impact': ['impact', 'affect', 'blocked', 'depends', 'blocking'],
    }
    
    detected = []
    for intent, keywords in intents.items():
        if any(kw in context_lower for kw in keywords):
            detected.append(intent)
    
    return ', '.join(detected[:2]) if detected else ''


def _search_knowledge_context(question: str, root_ticket: dict | None) -> list[dict]:
    """Search KB using the user question plus root ticket context when available."""
    try:
        kb = get_kb()
    except Exception:
        return []

    query_parts = [question]
    preferred_component = None

    # Infer team from question
    inferred_team = None
    if not preferred_component and question:
        team_hint = re.search(r"\b([a-zA-Z0-9_-]{2,})\s+team\b", question, flags=re.IGNORECASE)
        if team_hint:
            inferred_team = team_hint.group(1)
        else:
            kb_path = Path('knowledge_base')
            if kb_path.exists():
                team_dirs = [
                    d.name for d in kb_path.iterdir()
                    if d.is_dir() and not d.name.startswith('.') and not d.name.startswith('_') and not d.name.endswith('.lance')
                ]
                lower_question = question.lower()
                for team_name in team_dirs:
                    if re.search(rf"\b{re.escape(team_name.lower())}\b", lower_question):
                        inferred_team = team_name
                        break

    if inferred_team and not preferred_component:
        preferred_component = inferred_team

    if root_ticket:
        components = root_ticket.get('components', [])
        if components:
            preferred_component = components[0]
        query_parts.extend([
            root_ticket.get('summary', ''),
            root_ticket.get('description', '')[:400],
            root_ticket.get('acceptance_criteria', '')[:300],
            ' '.join(components),
            ' '.join(root_ticket.get('labels', [])),
        ])

    try:
        search_query = '\n'.join([part for part in query_parts if part])
        # First search: component-scoped
        results = kb.search_domain(search_query, limit=8, component=preferred_component)
        if results:
            return results
        
        # Fallback: broader search
        results = kb.search_domain(search_query, limit=8)
        if results:
            return results
        
        # Final fallback: search main question only
        if question:
            results = kb.search_domain(question, limit=6)
        return results if results else []
    except Exception:
        return []


# =============================================================================
# Answer Generation
# =============================================================================

def _answer_general_chat(question: str, conversation_context: str = '') -> str:
    """General LLM chat, enriched with KB context."""
    q_lower = (question or '').lower()
    bug_keywords = {'bug', 'bugs', 'issue', 'issues', 'defect', 'crash', 'fail', 'error', 'priority', 'status', 'open', 'closed', 'assigned', 'sprint'}
    if any(kw in q_lower for kw in bug_keywords):
        return (
            "I notice your question is about bugs. Switch to **Bugs mode** (radio button at top) "
            "and enter a bug scope (JIRA ticket, filter ID, or project key) for better bug analysis.\n\n"
            "Or ask me here and I'll give general guidance based on knowledge base."
        )
    
    kb_results = _search_knowledge_context(question, None)
    kb_context = []
    for item in kb_results[:4]:
        source_name = Path(item.get('source', 'unknown')).name
        kb_context.append(
            f"Source: {source_name}\n"
            f"Category: {item.get('category', 'unknown')}\n"
            f"Component: {item.get('component', 'n/a')}\n"
            f"Content:\n{item.get('content', '')[:1000]}"
        )

    kb_context_text = '\n\n'.join(kb_context) if kb_context else 'No relevant KB excerpts found.'
    prompt = f"""You are Sentinel Analyst, a quality and QA expert assistant.

## Instructions
1. Synthesize these sources in order: (a) Knowledge base excerpts, (b) conversation history, (c) your expertise
2. Provide a direct, practical answer grounded in the data
3. If KB data is available and relevant, cite sources at the end
4. When uncertain, state assumptions and suggest how to verify them
5. Keep responses concise (1-2 paragraphs) unless the user asks for more detail

Recent conversation:
{conversation_context or 'No prior context'}

User question:
{question}

Knowledge base context:
{kb_context_text}
"""

    try:
        answer = call_llm(prompt, temperature=0.2)
    except OllamaError as exc:
        return f'General analysis failed: {exc}'

    if kb_results:
        answer += f"\n\nKnowledge sources:\n{_format_knowledge_sources(kb_results)}"
    return answer


def _answer_bug_chat_with_dataset(question: str, scope_label: str, bugs: list[dict], conversation_context: str = '') -> str:
    """LLM-driven bug analysis using an already loaded bug dataset."""
    if not bugs:
        return f'No bugs found for {scope_label}.'

    normalized_question = (question or '').strip().lower()
    greeting_inputs = {
        'hi', 'hello', 'hey', 'hii', 'hola', 'yo', 'sup', 'ok', 'okay', 'start'
    }
    if normalized_question in greeting_inputs:
        sample_keys = [bug.get('key', 'BUG') for bug in bugs[:8] if bug.get('key')]
        keys_text = ', '.join(sample_keys) if sample_keys else 'No ticket keys available'
        return (
            f"Loaded {len(bugs)} bug tickets for {scope_label}.\n\n"
            f"Sample tickets: {keys_text}\n\n"
            "Try asking:\n"
            "- how many bugs are open?\n"
            "- list major bugs\n"
            "- show bug ids in sprint 24\n"
            "- group by status"
        )

    # Use deterministic bug query execution
    deterministic = assistant_core.execute_deterministic_bug_query(
        question=question,
        bugs=bugs,
        scope_label=scope_label,
        format_jira_link=_format_jira_link,
        conversation_context=conversation_context,
    )
    if deterministic:
        answer = deterministic.get('answer', '')
        if assistant_core.question_requests_provenance(question):
            answer += assistant_core.format_bug_query_provenance(deterministic)
        return answer

    # Fast answer fallback
    fast_answer = assistant_core.try_fast_bug_answer(
        question,
        bugs,
        scope_label,
        _format_jira_link,
        conversation_context,
        only_simple_counts=True,
    )
    if fast_answer:
        return fast_answer

    include_details = assistant_core.question_requests_bug_details(question)
    filtered_bugs = assistant_core.filter_bugs_with_topic_terms(bugs, question, None)
    candidate_bugs = filtered_bugs if filtered_bugs else bugs
    row_limit = 60 if include_details else 35
    bug_rows = assistant_core.build_bug_rows_for_prompt(candidate_bugs, include_details=include_details, limit=row_limit)

    kb_context = []
    if assistant_core.question_requests_kb_context(question):
        kb_results = _search_knowledge_context(question, None)
        for item in kb_results[:3]:
            source_name = Path(item.get('source', 'unknown')).name
            kb_context.append(
                f"Source: {source_name}\n"
                f"Category: {item.get('category', 'unknown')}\n"
                f"Content:\n{item.get('content', '')[:500]}"
            )

    base_url = (JIRA_CONFIG.get('base_url') or '').rstrip('/')
    bug_rows_text = '\n\n'.join(bug_rows)
    kb_context_full = '\n\n'.join(kb_context) if kb_context else 'No KB context'
    recent_intent = _infer_user_intent_from_context(conversation_context)
    
    prompt = f"""You are Sentinel Analyst, a QA expert for bug triage and analysis.

YOU HAVE FULL CONTEXT. This prompt includes:
- Complete bug dataset for analysis
- Knowledge base excerpts (docs, architecture, designs)
- Recent conversation history (context)
- JIRA links for quick reference

## Your Task
1. **Read the user question carefully** - understand what they're really asking
2. **Synthesize ALL available data**: bug dataset + KB excerpts + conversation context
3. **Provide direct, actionable answers** - not just raw data, but insights
4. **Use reasoning** - combine facts, patterns, and knowledge to explain "why" and "so what"
5. **Format smartly** - use bullet lists for multiple items, tables for comparisons, numbered steps for processes

## Answer Styles
- **Counts/Status**: Direct number with brief context
- **Lists**: Formatted IDs [BUG-123]({base_url}/browse/BUG-123) with key attributes
- **Root-cause**: Explain using patterns + KB + conversation
- **Comparisons**: Use the data to substantiate contrasts
- **Trends/Insights**: Identify patterns across the bug dataset

Recent conversation context:
{conversation_context or '(No prior context)'}
{f'(Inferred intent: {recent_intent})' if recent_intent else ''}

User question:
{question}

Bug scope being analyzed:
{scope_label}

Bug dataset (ready for analysis):
{bug_rows_text}

Available knowledge base insights (if relevant to question):
{kb_context_full}

Respond directly. Leverage ALL the context above to provide the best analysis.
"""

    try:
        response = call_llm(prompt, temperature=0.2)
    except OllamaError as exc:
        return f'Bug analysis failed: {exc}'

    # Validate response against candidates
    response = assistant_core.validate_bug_answer_against_candidates(
        question=question,
        response=response,
        candidate_bugs=candidate_bugs,
        scope_label=scope_label,
    )

    return response


def _answer_bug_chat(question: str, bug_scope: str, conversation_context: str = '') -> str:
    """LLM-driven bug analysis based on user keywords and requested filters."""
    if not validate_jira_config():
        missing_settings = _get_missing_jira_settings()
        missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
        return f'JIRA is not configured. Add {missing_text} in .env and restart the app.'

    requested_scope = (bug_scope or '').strip()
    cached_scope = (st.session_state.get('assistant_bug_loaded_scope') or '').strip()
    future_scope = (st.session_state.get('assistant_bug_future_scope') or '').strip()

    if future_scope == requested_scope and st.session_state.get('assistant_bug_future') and not st.session_state.assistant_bug_future.done():
        return f'Bug data for {requested_scope} is still loading in the background. Please wait a moment and ask again.'

    if cached_scope == requested_scope and st.session_state.get('assistant_bug_results'):
        scope_label = st.session_state.get('assistant_bug_scope_label') or f'ticket {bug_scope}'
        bugs = st.session_state.get('assistant_bug_results', [])
        error = ''
    else:
        scope_label, bugs, error = _load_bug_scope_data(bug_scope)
    if error:
        return error

    return _answer_bug_chat_with_dataset(question, scope_label, bugs, conversation_context)


def _generate_assistant_answer(
    question: str,
    mode: str,
    bug_scope: str,
    cached_scope: str,
    cached_scope_label: str,
    cached_bugs: list[dict],
    conversation_context: str,
) -> str:
    """Generate an answer without touching Streamlit session state (thread-safe worker)."""
    if mode == 'bugs':
        if not validate_jira_config():
            missing_settings = _get_missing_jira_settings()
            missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
            return f'JIRA is not configured. Add {missing_text} in .env and restart the app.'

        requested_scope = (bug_scope or '').strip()
        if cached_scope == requested_scope and cached_bugs:
            scope_label = cached_scope_label or f'ticket {bug_scope}'
            bugs = cached_bugs
            error = ''
        else:
            scope_label, bugs, error = _load_bug_scope_data(bug_scope)
        if error:
            return error
        return _answer_bug_chat_with_dataset(question, scope_label, bugs, conversation_context)

    return _answer_general_chat(question, conversation_context)


def _answer_with_kb_only(question: str) -> str:
    """Fallback answer when no root ticket is provided and only KB can be used."""
    kb_results = _search_knowledge_context(question, None)
    if not kb_results:
        return 'Add a root JIRA ticket for bug analysis. I could not find relevant KB context for this question alone.'

    context_chunks = []
    for item in kb_results[:4]:
        source_name = Path(item.get('source', 'unknown')).name
        context_chunks.append(
            f"Source: {source_name}\n"
            f"Category: {item.get('category', 'unknown')}\n"
            f"Content:\n{item.get('content', '')[:1200]}"
        )

    kb_context_text = "\n\n".join(context_chunks)
    prompt = f"""You are Sentinel Analyst, a cross-team assistant for managers, QA, and engineering.

Answer the question using only the knowledge base excerpts below. If bug or sprint analysis is needed, say that a root JIRA ticket is required.

Question:
{question}

Knowledge base context:
{kb_context_text}
"""

    try:
        answer = call_llm(prompt, temperature=0.2)
    except OllamaError as exc:
        return f'Knowledge base analysis failed: {exc}'

    return f"{answer}\n\nKnowledge sources:\n{_format_knowledge_sources(kb_results)}"


# =============================================================================
# Answer Submission and Polling
# =============================================================================

def _submit_assistant_question(question: str) -> bool:
    """Submit a question for background processing. Returns True when accepted."""
    active_future = st.session_state.get('assistant_answer_future')
    if active_future and not active_future.done():
        return False

    _append_assistant_message('user', question)

    mode = st.session_state.assistant_mode
    bug_scope = (st.session_state.get('assistant_bug_scope') or '').strip()
    cached_scope = (st.session_state.get('assistant_bug_loaded_scope') or '').strip()
    cached_scope_label = st.session_state.get('assistant_bug_scope_label') or ''
    cached_bugs = list(st.session_state.get('assistant_bug_results') or [])
    conversation_context = assistant_core.build_recent_chat_context(st.session_state.get('assistant_messages', []), limit=8)
    context_signature = assistant_core.assistant_context_signature(mode, bug_scope, cached_scope, cached_bugs)
    cache_key = (context_signature, assistant_core.normalize_question_text(question))

    cached_answer = st.session_state.assistant_answer_cache.get(cache_key)
    if cached_answer:
        _append_assistant_message('assistant', cached_answer)
        return True

    st.session_state.assistant_answer_fetching = True
    st.session_state.assistant_answer_started_at = time.time()
    st.session_state.assistant_answer_question = question
    st.session_state.assistant_answer_pending_context_signature = context_signature
    st.session_state.assistant_answer_future_cache_key = cache_key
    st.session_state.assistant_answer_future = _ASSISTANT_ANSWER_EXECUTOR.submit(
        _generate_assistant_answer,
        question,
        mode,
        bug_scope,
        cached_scope,
        cached_scope_label,
        cached_bugs,
        conversation_context,
    )
    return True


def _poll_assistant_answer() -> None:
    """Move completed background assistant answers into chat history."""
    future = st.session_state.get('assistant_answer_future')
    if not future:
        return

    if future.done():
        try:
            answer = future.result()
            current_signature = assistant_core.assistant_context_signature(
                st.session_state.assistant_mode,
                st.session_state.get('assistant_bug_scope') or '',
                st.session_state.get('assistant_bug_loaded_scope') or '',
                list(st.session_state.get('assistant_bug_results') or []),
            )
            pending_signature = st.session_state.get('assistant_answer_pending_context_signature')
            if pending_signature == current_signature:
                _append_assistant_message('assistant', answer)
                cache_key = st.session_state.get('assistant_answer_future_cache_key')
                if cache_key:
                    st.session_state.assistant_answer_cache[cache_key] = answer
        except Exception as exc:
            _append_assistant_message('assistant', f'Assistant analysis failed: {exc}')
        finally:
            st.session_state.assistant_answer_future = None
            st.session_state.assistant_answer_fetching = False
            st.session_state.assistant_answer_started_at = 0.0
            st.session_state.assistant_answer_question = ''
            st.session_state.assistant_answer_pending_context_signature = None
            st.session_state.assistant_answer_future_cache_key = None
    else:
        st.session_state.assistant_answer_fetching = True


def _has_pending_assistant_work() -> bool:
    """Return True while bug-scope fetch or answer generation is still running."""
    bug_future = st.session_state.get('assistant_bug_future')
    if bug_future and not bug_future.done():
        return True

    answer_future = st.session_state.get('assistant_answer_future')
    if answer_future and not answer_future.done():
        return True

    return False


def _assistant_background_tick_impl() -> None:
    """Trigger periodic reruns while background assistant work is active."""
    if _has_pending_assistant_work():
        st.rerun()


# Background tick setup
if hasattr(st, 'fragment'):
    _assistant_background_tick = st.fragment(run_every='2s')(_assistant_background_tick_impl)
else:
    def _assistant_background_tick() -> None:
        if _has_pending_assistant_work() and hasattr(st, 'autorefresh'):
            st.autorefresh(interval=2000, key='assistant_background_refresh')


# =============================================================================
# Clarification and Streaming
# =============================================================================

def _build_clarification_prompt(question: str, mode: str) -> str:
    """Return a smart rephrase request when the question is too ambiguous."""
    text = (question or '').strip()
    normalized = text.lower()
    words = re.findall(r"[a-zA-Z0-9_-]+", normalized)

    greetings = {'hi', 'hello', 'hey', 'hii', 'hola', 'yo', 'sup', 'ok', 'okay', 'start'}
    if normalized in greetings:
        return ''

    team_followup = bool(re.fullmatch(r"[a-zA-Z0-9_-]{2,}\s+team", text))
    if mode != 'bugs' and team_followup:
        return ''

    too_short = len(words) < 3
    vague_only = {
        'this', 'that', 'it', 'same', 'again', 'help', 'issue', 'problem',
        'explain', 'details', 'why', 'what', 'how', 'check'
    }
    mostly_vague = bool(words) and all(token in vague_only for token in words)

    if not (too_short or mostly_vague):
        return ''

    if mode == 'bugs':
        return (
            "I can help with that. Could you rephrase with a bit more detail so I give the right bug analysis?\n\n"
            "Try this format:\n"
            "- Scope: ticket/filter/project (example: VT-2216 or filter 12345)\n"
            "- Goal: count, list, trend, or root-cause view\n"
            "- Optional filters: sprint, status, assignee, label\n\n"
            "Example: `List open P1 bugs for VT-2216 in sprint 24 with assignee names.`"
        )

    return (
        "I want to make sure I answer exactly what you need. Could you rephrase with:\n"
        "- Your goal\n"
        "- Context (feature/ticket/team)\n"
        "- Desired output format (summary, table, or checklist)\n\n"
        "Example: `Summarize key risks for VT-2216 as a checklist with priorities.`"
    )


def _stream_general_answer(question: str, conversation_context: str = '') -> str:
    """Stream general assistant answer grounded in KB context."""
    kb_results = _search_knowledge_context(question, None)
    active_team = st.session_state.get('current_team') or ''
    kb_context = []
    for item in kb_results[:4]:
        source_name = Path(item.get('source', 'unknown')).name
        kb_context.append(
            f"Source: {source_name}\n"
            f"Category: {item.get('category', 'unknown')}\n"
            f"Component: {item.get('component', 'n/a')}\n"
            f"Content:\n{item.get('content', '')[:1000]}"
        )

    kb_context_text = '\n\n'.join(kb_context) if kb_context else 'No relevant KB excerpts found.'
    team_note = f"Explicit team in context: {active_team}" if active_team else ""
    prompt = f"""You are Sentinel Analyst, a QA assistant.

You have access to knowledge base documents below. Prioritise KB content when answering.

If the KB context is limited or absent, provide a useful general answer and clearly note it is based on general knowledge.
Keep responses practical and concise unless the user asks for deep detail.
If the user's question is ambiguous, ask one concise clarification question instead of guessing.

{team_note}

Recent conversation:
{conversation_context or 'No prior context'}

User question:
{question}

Knowledge base context:
{kb_context_text}
"""
    answer_box = st.empty()
    chunks = []
    for chunk in call_llm_stream(prompt, temperature=0.2):
        chunks.append(chunk)
        answer_box.markdown(''.join(chunks) + "\n\n▌")

    answer = ''.join(chunks).strip()
    if kb_results:
        answer += f"\n\nKnowledge sources:\n{_format_knowledge_sources(kb_results)}"
    answer_box.markdown(answer)
    return answer


def _stream_bug_answer_with_dataset(question: str, scope_label: str, bugs: list[dict], conversation_context: str = '') -> str:
    """Stream bug analysis answer using loaded bug dataset."""
    if not bugs:
        return f'No bugs found for {scope_label}.'

    normalized_question = (question or '').strip().lower()
    greeting_inputs = {
        'hi', 'hello', 'hey', 'hii', 'hola', 'yo', 'sup', 'ok', 'okay', 'start'
    }
    if normalized_question in greeting_inputs:
        sample_keys = [bug.get('key', 'BUG') for bug in bugs[:8] if bug.get('key')]
        keys_text = ', '.join(sample_keys) if sample_keys else 'No ticket keys available'
        return (
            f"Loaded {len(bugs)} bug tickets for {scope_label}.\n\n"
            f"Sample tickets: {keys_text}\n\n"
            "Try asking:\n"
            "- how many bugs are open?\n"
            "- list major bugs\n"
            "- show bug ids in sprint 24\n"
            "- group by status"
        )

    # Deterministic query execution
    deterministic = assistant_core.execute_deterministic_bug_query(
        question=question,
        bugs=bugs,
        scope_label=scope_label,
        format_jira_link=_format_jira_link,
        conversation_context=conversation_context,
    )
    if deterministic:
        answer = deterministic.get('answer', '')
        if assistant_core.question_requests_provenance(question):
            answer += assistant_core.format_bug_query_provenance(deterministic)
        return answer

    # Fast answer
    fast_answer = assistant_core.try_fast_bug_answer(
        question,
        bugs,
        scope_label,
        _format_jira_link,
        conversation_context,
        only_simple_counts=True,
    )
    if fast_answer:
        return fast_answer

    include_details = assistant_core.question_requests_bug_details(question)
    filtered_bugs = assistant_core.filter_bugs_with_topic_terms(bugs, question, None)
    candidate_bugs = filtered_bugs if filtered_bugs else bugs
    row_limit = 60 if include_details else 35
    bug_rows = assistant_core.build_bug_rows_for_prompt(candidate_bugs, include_details=include_details, limit=row_limit)

    kb_context = []
    if assistant_core.question_requests_kb_context(question):
        kb_results = _search_knowledge_context(question, None)
        for item in kb_results[:3]:
            source_name = Path(item.get('source', 'unknown')).name
            kb_context.append(
                f"Source: {source_name}\n"
                f"Category: {item.get('category', 'unknown')}\n"
                f"Content:\n{item.get('content', '')[:500]}"
            )

    base_url = (JIRA_CONFIG.get('base_url') or '').rstrip('/')
    bug_rows_text = '\n\n'.join(bug_rows)
    kb_context_full = '\n\n'.join(kb_context) if kb_context else 'No KB context'

    prompt = f"""You are Sentinel Analyst, a QA expert for bug analysis.

YOU HAVE COMPLETE CONTEXT FOR THIS QUESTION:
- Full bug dataset (below)
- Knowledge base excerpts (docs, architecture, practices)
- Recent conversation history (for context continuity)
- JIRA links ready for quick access

## YOUR TASK
Analyze the user's question using ALL available context. Synthesize the bug data with KB insights.
Do not just return raw data - provide analysis, patterns, and reasoning where appropriate.

Answer style based on the question:
- **Counts**: Direct number with context
- **Lists**: Format IDs with key attributes [BUG-123]({base_url}/browse/BUG-123)
- **Analysis**: Synthesize data + KB to explain patterns, causes, impacts
- **Comparisons**: Use data to substantiate differences
- **Why/Root-cause**: Combine facts from dataset + KB knowledge

Be direct. Use the full context to give the best answer.

Recent conversation:
{conversation_context or '(No prior context)'}

User question:
{question}

Bug scope being analyzed:
{scope_label}

Bug dataset (for analysis):
{bug_rows_text}

Knowledge base insights:
{kb_context_full}
"""

    answer_box = st.empty()
    chunks = []
    for chunk in call_llm_stream(prompt, temperature=0.2):
        chunks.append(chunk)
        answer_box.markdown(''.join(chunks) + "\n\n▌")

    response = ''.join(chunks).strip()

    # Validate response
    response = assistant_core.validate_bug_answer_against_candidates(
        question=question,
        response=response,
        candidate_bugs=candidate_bugs,
        scope_label=scope_label,
    )

    answer_box.markdown(response)
    return response


def _handle_assistant_send(question: str | None = None):
    """Queue assistant prompt for in-panel streaming."""
    question = (question if question is not None else st.session_state.get('assistant_input_text', '')).strip()
    if not question:
        return

    if st.session_state.get('assistant_stream_pending'):
        return

    clarification_prompt = _build_clarification_prompt(question, st.session_state.assistant_mode)
    if clarification_prompt:
        _append_assistant_message('user', question)
        _append_assistant_message('assistant', clarification_prompt)
        return

    mode = st.session_state.assistant_mode
    bug_scope = (st.session_state.get('assistant_bug_scope') or '').strip()
    cached_scope = (st.session_state.get('assistant_bug_loaded_scope') or '').strip()
    cached_scope_label = st.session_state.get('assistant_bug_scope_label') or ''
    cached_bugs = list(st.session_state.get('assistant_bug_results') or [])
    conversation_context = assistant_core.build_recent_chat_context(st.session_state.get('assistant_messages', []), limit=8)
    context_signature = assistant_core.assistant_context_signature(mode, bug_scope, cached_scope, cached_bugs)
    cache_key = (context_signature, assistant_core.normalize_question_text(question))

    cached_answer = st.session_state.assistant_answer_cache.get(cache_key)
    if cached_answer:
        _append_assistant_message('user', question)
        _append_assistant_message('assistant', cached_answer)
        return

    _append_assistant_message('user', question)

    st.session_state.assistant_stream_pending = {
        'question': question,
        'mode': mode,
        'bug_scope': bug_scope,
        'cached_scope': cached_scope,
        'cached_scope_label': cached_scope_label,
        'cached_bugs': cached_bugs,
        'conversation_context': conversation_context,
        'cache_key': cache_key,
    }
    st.session_state.assistant_answer_fetching = True
    st.session_state.assistant_answer_started_at = time.time()
    st.session_state.assistant_answer_question = question


def _render_pending_assistant_stream() -> None:
    """Render and finalize any queued assistant response as a live stream."""
    pending = st.session_state.get('assistant_stream_pending')
    if not pending:
        return

    question = pending.get('question', '')
    mode = pending.get('mode', 'general')
    bug_scope = pending.get('bug_scope', '')
    cached_scope = pending.get('cached_scope', '')
    cached_scope_label = pending.get('cached_scope_label', '')
    cached_bugs = pending.get('cached_bugs', [])
    conversation_context = pending.get('conversation_context', '')
    cache_key = pending.get('cache_key')

    with st.chat_message('assistant', avatar='🤖'):
        try:
            if mode == 'bugs':
                if not validate_jira_config():
                    missing_settings = _get_missing_jira_settings()
                    missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
                    answer = f'JIRA is not configured. Add {missing_text} in .env and restart the app.'
                    st.markdown(answer)
                else:
                    requested_scope = (bug_scope or '').strip()
                    future_scope = (st.session_state.get('assistant_bug_future_scope') or '').strip()
                    future = st.session_state.get('assistant_bug_future')

                    if requested_scope and requested_scope == future_scope and future and not future.done() and not (cached_scope == requested_scope and cached_bugs):
                        answer = (
                            f"I got your message. Bug scope `{requested_scope}` is still loading in the background. "
                            "I will be ready as soon as loading completes."
                        )
                        st.markdown(answer)
                    else:
                        if cached_scope == requested_scope and cached_bugs:
                            scope_label = cached_scope_label or f'ticket {bug_scope}'
                            bugs = cached_bugs
                            error = ''
                        else:
                            scope_label, bugs, error = _load_bug_scope_data(bug_scope)

                        if error:
                            answer = error
                            st.markdown(answer)
                        else:
                            answer = _stream_bug_answer_with_dataset(question, scope_label, bugs, conversation_context)
            else:
                answer = _stream_general_answer(question, conversation_context)

        except OllamaError as exc:
            answer = f'Assistant analysis failed: {exc}'
            st.markdown(answer)
        except Exception as exc:
            answer = f'Assistant analysis failed: {exc}'
            st.markdown(answer)

    _append_assistant_message('assistant', answer)
    if cache_key and answer and not answer.lower().startswith('assistant analysis failed:'):
        st.session_state.assistant_answer_cache[cache_key] = answer

    st.session_state.assistant_stream_pending = None
    st.session_state.assistant_answer_fetching = False
    st.session_state.assistant_answer_started_at = 0.0
    st.session_state.assistant_answer_question = ''

    st.rerun()


def render_assistant_panel():
    """Render the redesigned analyst rail. This is called from ui.py."""
    # The implementation is large, so we'll keep this in ui.py for now
    # This file provides all the helper functions needed by render_assistant_panel
    pass
