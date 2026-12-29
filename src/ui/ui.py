"""Sentinel QA - AI-Powered Test Generation

Dark mode, minimal interface.
Run with: streamlit run ui.py

ARCHITECTURE:
============
This application is organized into the following concerns:

1. PERSISTENCE LAYER (persistence.py)
   - Centralizes all session and app state save/load operations
   - Provides abstraction over file-based storage
   - Functions: save/load for assistant sessions and core app state

2. ASSISTANT MODULE (in progress)
   - Session management (_create_new_assistant_session, _delete_assistant_session, etc.)
   - Message handling (_append_assistant_message, _render_assistant_hint, etc.)
   - Answer generation (_stream_general_answer, _stream_bug_answer_with_dataset, etc.)
   - UI rendering (render_assistant_panel, _render_assistant_session_notice, etc.)
   - Status: Should be extracted to assistant_manager.py for better separation of concerns

3. CORE FEATURES (Main Workspace)
   - Test case generation (Bugs mode)
   - Test plan generation (Upload mode)
   - Code diff analysis (GitHub mode)
   - Coverage gap analysis (Coverage mode)
   - Infrastructure setup (Infra mode)
   - Status: Partially refactored, suitable for further component extraction

4. KNOWLEDGE BASE MANAGEMENT
   - Team/KB workspace rendering
   - Status: Should be extracted to kb_manager.py

5. UTILITIES & HELPERS
   - JIRA integration helpers
   - Bug loading and formatting
   - Question routing and clarification
   - Status: Already modular, can be split further as needed

REFACTORING ROADMAP:
====================
Phase 1 (Completed):
  ✓ Extract persistence layer → persistence.py

Phase 2 (Next):
  - Extract assistant_manager.py with session + rendering logic
  - Extract kb_manager.py with knowledge base management
  - Extract page_components.py with main workspace rendering

Phase 3 (Future):
  - Create utils/jira_helpers.py
  - Create utils/bug_analysis.py
  - Move CSS to separate file
"""

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from copy import deepcopy
from datetime import datetime
from html import escape
from pathlib import Path
import re
import time
import json
from concurrent.futures import ThreadPoolExecutor
from loguru import logger

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from config import APP_CONFIG, OLLAMA_CONFIG, JIRA_CONFIG, validate_jira_config
import src.core.persistence as persistence
from src.core.persistence import (
    get_session_persistence_path,
    get_core_app_state_persistence_path,
    save_assistant_sessions_to_disk,
    load_assistant_sessions_from_disk,
    save_core_app_state_to_disk,
    load_core_app_state_from_disk,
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
from src.core.context_builder import (
    build_testcase_prompt, build_testplan_prompt, build_combined_prompt,
    build_codediff_prompt, build_coverage_gap_prompt
)
from utils.exporter import export_md, export_docx, parse_test_cases_from_content, GENERATED_DIR
from utils.file_loader import load_file, extract_text_from_uploaded_file
import src.core.assistant_core as assistant_core

# Import all assistant-related functions and helpers
from src.ui.ui_assistant import (
    # Session and snapshot management
    _copy_bug_results_for_snapshot,
    _default_assistant_messages,
    _capture_assistant_snapshot,
    _apply_assistant_snapshot,
    _get_session_persistence_path,
    _save_assistant_sessions_to_disk,
    _load_assistant_sessions_from_disk,
    # Session management
    _assistant_max_sessions,
    _set_assistant_session_notice,
    _render_assistant_session_notice,
    _touch_active_assistant_session,
    _evict_oldest_assistant_session,
    _enforce_assistant_session_limit,
    _normalize_assistant_sessions_state,
    _create_new_assistant_session,
    _delete_assistant_session,
    _switch_assistant_session,
    _init_assistant_session_manager,
    # Message and UI helpers
    _append_assistant_message,
    _render_assistant_hint,
    _get_missing_jira_settings,
    _modern_message,
    # JIRA and formatting
    _extract_jira_key,
    _is_bug_or_jira_question,
    _format_jira_link,
    _format_root_ticket_summary,
    _fetch_root_ticket_context,
    _format_bug_listing,
    _format_knowledge_sources,
    # Bug scope loading
    _extract_bug_scope,
    _issue_type_name,
    _collect_bug_issues,
    _collect_related_subitems,
    _issue_key,
    _append_unique_issues,
    _search_related_bugs,
    _search_related_bugs_for_ticket,
    _search_ticket_scope_fast,
    _load_bug_scope_data,
    _queue_bug_scope_fetch,
    _clear_bug_scope,
    _poll_bug_scope_fetch,
    _ensure_bug_scope_loaded,
    _resolve_bug_scope,
    # Context and KB
    _infer_user_intent_from_context,
    _search_knowledge_context,
    # Answer generation
    _answer_general_chat,
    _answer_bug_chat_with_dataset,
    _answer_bug_chat,
    _generate_assistant_answer,
    _answer_with_kb_only,
    # Answer submission and polling
    _submit_assistant_question,
    _poll_assistant_answer,
    _has_pending_assistant_work,
    _assistant_background_tick_impl,
    _assistant_background_tick,
    # Clarification and streaming
    _build_clarification_prompt,
    _stream_general_answer,
    _stream_bug_answer_with_dataset,
    _handle_assistant_send,
    _render_pending_assistant_stream,
    # Constants and hints
    ASSISTANT_SESSION_STATE_FIELDS,
    HINTS,
    _BUG_SCOPE_EXECUTOR,
    _ASSISTANT_ANSWER_EXECUTOR,
)

# Import video domain KB UI
from src.ui.video_domain_kb_ui import render_video_domain_kb_ui


WORKFLOW_STEP_GUIDANCE = {
    "1) Review Current KB": "Audit current team knowledge, sync existing testcases, and remove stale items.",
    "2) Upload New Knowledge": "Upload new docs, review categories, then index into live or draft destination.",
    "3) Confirm and Publish": "Review index summary and publish draft to live when ready.",
}


def _append_ui_log(event: str, details: dict | None = None) -> None:
    """Append a compact runtime diagnostic line for rerun/click investigations."""
    try:
        log_path = Path("generated") / "ui_runtime.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ts": time.strftime('%Y-%m-%d %H:%M:%S'),
            "event": event,
            "details": details or {},
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, default=str) + "\n")
    except Exception:
        # Logging must never break the app runtime.
        pass


def _inject_refresh_guard_modal() -> None:
    """Inject a front-end refresh guard modal with Cancel/OK actions."""
    st.html(
        """
        <script>
        (function () {
            let rootWin = window;
            try {
                if (window.top && window.top.document) {
                    rootWin = window.top;
                } else if (window.parent) {
                    rootWin = window.parent;
                }
            } catch (err) {
                rootWin = window.parent || window;
            }
            if (!rootWin || rootWin.__sentinelRefreshGuardInstalled) {
                return;
            }
            rootWin.__sentinelRefreshGuardInstalled = true;

            const doc = rootWin.document;
            let allowUnload = false;
            let pendingIntent = 'reload';
            let backGuardBypass = false;

            function buildModal() {
                if (doc.getElementById('sentinel-refresh-guard-overlay')) {
                    return;
                }

                const overlay = doc.createElement('div');
                overlay.id = 'sentinel-refresh-guard-overlay';
                overlay.style.cssText = [
                    'position:fixed',
                    'inset:0',
                    'z-index:2147483647',
                    'display:none',
                    'align-items:flex-start',
                    'justify-content:center',
                    'padding-top:min(13vh,112px)',
                    'background:radial-gradient(120% 120% at 50% -10%, rgba(255,255,255,0.08) 0%, rgba(0,0,0,0.66) 45%, rgba(0,0,0,0.78) 100%)',
                    'backdrop-filter:blur(5px)'
                ].join(';');

                const modal = doc.createElement('div');
                modal.style.cssText = [
                    'width:min(520px,92vw)',
                    'background:linear-gradient(175deg,#14161a 0%,#0b0d11 72%,#07080a 100%)',
                    'border:1px solid rgba(255,255,255,0.14)',
                    'border-radius:24px',
                    'box-shadow:0 42px 110px rgba(0,0,0,0.72), 0 16px 40px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.10)',
                    'padding:24px 24px 20px 24px',
                    'color:#f5f5f5',
                    'font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif',
                    'transform:translateY(-10px) scale(0.985)',
                    'opacity:0',
                    'transition:transform 220ms cubic-bezier(0.2,0.8,0.2,1), opacity 180ms ease'
                ].join(';');

                const title = doc.createElement('h3');
                title.textContent = 'Refresh page?';
                title.style.cssText = 'margin:0 0 10px 0;font-size:22px;font-weight:780;line-height:1.22;color:#ffffff;letter-spacing:-0.01em;';

                const body = doc.createElement('p');
                body.textContent = 'Refreshing page might clear current session. Click Cancel to continue current session or OK to refresh now.';
                body.style.cssText = 'margin:0 0 20px 0;font-size:14px;line-height:1.55;color:#d4d4d8;';

                const actions = doc.createElement('div');
                actions.style.cssText = 'display:flex;justify-content:flex-end;gap:12px;';

                const cancelBtn = doc.createElement('button');
                cancelBtn.type = 'button';
                cancelBtn.textContent = 'Cancel';
                cancelBtn.style.cssText = [
                    'border:1px solid rgba(255,255,255,0.18)',
                    'background:linear-gradient(180deg,#20232a 0%,#181b21 100%)',
                    'color:#ffffff',
                    'padding:10px 16px',
                    'border-radius:12px',
                    'cursor:pointer',
                    'font-size:14px',
                    'font-weight:600',
                    'box-shadow:0 8px 20px rgba(0,0,0,0.35)'
                ].join(';');

                const okBtn = doc.createElement('button');
                okBtn.type = 'button';
                okBtn.textContent = 'OK';
                okBtn.style.cssText = [
                    'border:1px solid rgba(96,165,250,0.45)',
                    'background:linear-gradient(180deg,#1f2937 0%,#111827 100%)',
                    'color:#ffffff',
                    'padding:10px 16px',
                    'border-radius:12px',
                    'cursor:pointer',
                    'font-size:14px',
                    'font-weight:700',
                    'box-shadow:0 10px 22px rgba(17,24,39,0.55)'
                ].join(';');

                function closeModal() {
                    overlay.style.display = 'none';
                    doc.body.style.overflow = '';
                    modal.style.transform = 'translateY(-10px) scale(0.985)';
                    modal.style.opacity = '0';
                }

                function openModal(intent) {
                    pendingIntent = intent || 'reload';
                    if (pendingIntent === 'back') {
                        title.textContent = 'Go back?';
                        body.textContent = 'Going back might clear current session. Click Cancel to stay here or OK to go back.';
                    } else {
                        title.textContent = 'Refresh page?';
                        body.textContent = 'Refreshing page might clear current session. Click Cancel to continue current session or OK to refresh now.';
                    }
                    overlay.style.display = 'flex';
                    doc.body.style.overflow = 'hidden';
                    rootWin.requestAnimationFrame(function () {
                        modal.style.transform = 'translateY(0) scale(1)';
                        modal.style.opacity = '1';
                    });
                }

                cancelBtn.addEventListener('click', function () {
                    allowUnload = false;
                    closeModal();
                });

                okBtn.addEventListener('click', function () {
                    allowUnload = true;
                    closeModal();
                    if (pendingIntent === 'back') {
                        backGuardBypass = true;
                        rootWin.history.back();
                        return;
                    }
                    rootWin.location.reload();
                });

                overlay.addEventListener('click', function (event) {
                    if (event.target === overlay) {
                        closeModal();
                    }
                });

                actions.appendChild(cancelBtn);
                actions.appendChild(okBtn);
                modal.appendChild(title);
                modal.appendChild(body);
                modal.appendChild(actions);
                overlay.appendChild(modal);
                doc.body.appendChild(overlay);

                rootWin.__sentinelOpenRefreshModal = openModal;
            }

            function ensureBackGuardEntry() {
                try {
                    const state = rootWin.history.state || {};
                    if (!state.__sentinelGuardRoot) {
                        rootWin.history.replaceState(
                            Object.assign({}, state, { __sentinelGuardRoot: true }),
                            doc.title,
                            rootWin.location.href
                        );
                    }
                    rootWin.history.pushState({ __sentinelGuardBuffer: true }, doc.title, rootWin.location.href);
                } catch (err) {
                    // Ignore history API issues silently to avoid breaking app runtime.
                }
            }

            function isRefreshShortcut(event) {
                if (!event) {
                    return false;
                }
                const key = String(event.key || '').toLowerCase();
                return key === 'f5' || ((event.ctrlKey || event.metaKey) && key === 'r');
            }

            buildModal();
            ensureBackGuardEntry();

            rootWin.addEventListener('keydown', function (event) {
                if (!isRefreshShortcut(event)) {
                    return;
                }
                event.preventDefault();
                event.stopPropagation();
                const opener = rootWin.__sentinelOpenRefreshModal;
                if (typeof opener === 'function') {
                    opener('reload');
                }
            }, true);

            rootWin.addEventListener('popstate', function () {
                if (backGuardBypass || allowUnload) {
                    return;
                }
                try {
                    rootWin.history.pushState({ __sentinelGuardBuffer: true }, doc.title, rootWin.location.href);
                } catch (err) {
                    // Ignore history API issues silently to avoid breaking app runtime.
                }
                const opener = rootWin.__sentinelOpenRefreshModal;
                if (typeof opener === 'function') {
                    opener('back');
                }
            }, true);

            // Browser toolbar refresh/navigation cannot render custom modals reliably.
            // Use native browser confirmation for those hard-navigation cases.
            rootWin.addEventListener('beforeunload', function (event) {
                if (allowUnload) {
                    return undefined;
                }
                event.preventDefault();
                event.returnValue = '';
                return '';
            });
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


# =============================================================================
# Page Config
# =============================================================================

st.set_page_config(
    page_title="Sentinel QA",
    page_icon="S",
    layout="wide",
    initial_sidebar_state="expanded",
)

_inject_refresh_guard_modal()

# Modern Dark Mode CSS
st.markdown("""
<style>
    /* Base dark theme */
    .stApp { background-color: #0a0a0a; }
    
    h1, h2, h3, p, span, label, div { color: #e0e0e0 !important; }
    
    .block-container { max-width: 900px; padding-top: 1.25rem; }
    
    /* Sidebar */
    section[data-testid="stSidebar"] { 
        background-color: #111 !important; 
        border-right: 1px solid #222 !important;
    }
    section[data-testid="stSidebar"] > div {
        background-color: #111 !important;
        padding: 1rem !important;
    }
    section[data-testid="stSidebar"] h1, 
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] label { color: #e0e0e0 !important; }
    
    /* Clean inputs */
    input, textarea { 
        background: #1a1a1a !important; 
        color: #e0e0e0 !important; 
        border: 1px solid #333 !important;
        border-radius: 8px !important;
    }

    /* Multi-select readability */
    [data-testid="stMultiSelect"] [data-baseweb="select"] {
        background: #1a1a1a !important;
        border: 1px solid #333 !important;
        border-radius: 8px !important;
    }
    [data-testid="stMultiSelect"] [data-baseweb="tag"] {
        background: #2a2a2a !important;
        border: 1px solid #4b5563 !important;
        border-radius: 999px !important;
    }
    [data-testid="stMultiSelect"] [data-baseweb="tag"] span,
    [data-testid="stMultiSelect"] [data-baseweb="tag"] div {
        color: #f5f5f5 !important;
        font-weight: 500 !important;
    }
    [data-baseweb="popover"] [role="option"] {
        color: #f0f0f0 !important;
        background: #121212 !important;
    }
    [data-baseweb="popover"] [role="option"][aria-selected="true"] {
        background: #22314d !important;
        color: #ffffff !important;
    }
    
    /* Modern buttons - no weird boxes */
    button {
        background: #1f1f1f !important;
        color: #fff !important;
        border: none !important;
        border-radius: 8px !important;
        padding: 0.5rem 1rem !important;
        transition: all 0.2s ease !important;
        box-shadow: none !important;
        outline: none !important;
    }
    button:hover {
        background: #333 !important;
    }
    button p, button span, button div {
        color: #fff !important;
    }
    
    /* Primary button - white */
    button[kind="primary"],
    [data-testid="stBaseButton-primary"] {
        background: #fff !important;
        color: #000 !important;
    }
    button[kind="primary"]:hover,
    [data-testid="stBaseButton-primary"]:hover {
        background: #ddd !important;
    }
    button[kind="primary"] p,
    button[kind="primary"] span,
    [data-testid="stBaseButton-primary"] p {
        color: #000 !important;
    }
    
    /* Remove focus outlines and box shadows */
    button:focus, input:focus, textarea:focus {
        outline: none !important;
        box-shadow: none !important;
    }
    
    /* Expander styling */
    [data-testid="stExpander"] {
        background: #151515 !important;
        border: 1px solid #222 !important;
        border-radius: 8px !important;
    }
    
    /* Radio buttons */
    [data-testid="stRadio"] > div {
        gap: 0.5rem !important;
    }
    
    /* Hide Streamlit branding */
    #MainMenu, footer { visibility: hidden; }
    
    .subtitle { color: #666; font-size: 0.9rem; }
    h1.app-title {
        color: #e0e0e0;
        font-size: 2.35rem;
        font-weight: 700;
        line-height: 1.42 !important;
        margin: 0.35rem 0 0.2rem 0 !important;
        padding-top: 0.22rem !important;
        padding-bottom: 0.02rem !important;
        white-space: nowrap;
        overflow: visible !important;
    }
    .title-top-spacer {
        height: 10px;
    }
    [data-testid="stHeadingWithActionElements"] {
        padding-top: 0.35rem !important;
        overflow: visible !important;
    }
    [data-testid="stHeadingWithActionElements"] h1 {
        line-height: 1.35 !important;
        margin-top: 0 !important;
        padding-top: 0.06rem !important;
        overflow: visible !important;
    }
    .block-container h1:not(.app-title) {
        white-space: nowrap;
        overflow-wrap: normal;
        word-break: keep-all;
        line-height: normal !important;
        padding-top: 0 !important;
        margin-top: 0 !important;
        margin-bottom: 0.2rem !important;
    }
    .status { color: #666; font-size: 0.85rem; }
    .status-dot { 
        display: inline-block; 
        width: 6px; height: 6px; 
        border-radius: 50%; 
        background: #4ade80; 
        margin-right: 8px; 
    }
    .team-card {
        background: #1a1a1a;
        padding: 10px;
        border-radius: 6px;
        margin-bottom: 8px;
        border: 1px solid #333;
    }
    .block-container {
        max-width: 1760px;
        padding-top: 1.25rem !important;
        padding-left: 1.2rem !important;
        padding-right: 1.2rem !important;
    }
    [data-testid="stAppViewContainer"] .main .block-container {
        padding-top: 1.25rem !important;
        overflow: visible !important;
    }
    .assistant-shell {
        background: #161b22;
        border-radius: 12px;
        padding: 0.42rem;
        position: sticky;
        top: 0;
        margin-top: 0;
        max-height: calc(100vh - 0.1rem);
        overflow: hidden;
        width: 100%;
    }
    .assistant-shell [data-testid="stVerticalBlockBorderWrapper"] {
        border: 2px solid #30363d !important;
        border-radius: 14px !important;
        background: #161b22 !important;
        box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28) !important;
    }
    .assistant-header {
        border-bottom: 1px solid #30363d;
        padding-top: 0.12rem;
        padding-bottom: 0.22rem;
        margin-bottom: 0.2rem;
    }
    .assistant-title {
        font-size: 0.96rem;
        font-weight: 600;
        color: #f0f6fc;
        line-height: 1.32;
        letter-spacing: 0.01em;
        margin: 0;
        padding-top: 0;
    }
    .assistant-subtitle {
        font-size: 0.76rem;
        color: #8b949e;
        margin: 0.05rem 0 0 0;
    }
    .assistant-hint {
        color: #a0a0a0;
        font-size: 0.71rem;
        margin: 0.06rem 0 0.18rem 0.25rem !important;
        padding-left: 0;
    }
    .assistant-meta-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.3rem;
        margin: 0.06rem 0 0.15rem 0;
    }
    .assistant-meta-row.no-wrap {
        flex-wrap: nowrap;
        overflow-x: auto;
        scrollbar-width: none;
    }
    .assistant-meta-row.no-wrap::-webkit-scrollbar {
        display: none;
    }
    .assistant-meta-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.24rem;
        border: 1px solid #30363d;
        border-radius: 999px;
        padding: 0.08rem 0.42rem;
        font-size: 0.68rem;
        color: #aeb6c2;
        background: #111827;
        line-height: 1.15;
        white-space: nowrap;
    }
    .assistant-meta-pill strong {
        color: #dbe4ee;
        font-weight: 600;
    }
    .assistant-shell [data-testid="stSelectbox"] {
        margin-bottom: 0.04rem !important;
    }
    .assistant-shell [data-testid="stRadio"] {
        margin-top: 0.02rem !important;
        margin-bottom: 0.1rem !important;
    }
    .assistant-shell [data-testid="stToggle"] {
        margin-top: 0.25rem !important;
    }
    .assistant-shell [data-testid="stToggle"] label {
        white-space: nowrap !important;
        display: inline-flex !important;
        align-items: center !important;
        gap: 0.2rem !important;
    }
    .assistant-shell [data-testid="stToggle"] p {
        font-size: 0.71rem !important;
        white-space: nowrap !important;
        margin: 0 !important;
    }
    .assistant-scope-chip {
        display: inline-flex;
        align-items: center;
        gap: 0.42rem;
        background: #0d1117;
        border: 1px solid #30363d;
        border-radius: 999px;
        padding: 0.28rem 0.6rem;
        margin: 0.12rem 0 0.38rem 0;
        font-size: 0.78rem;
        color: #c9d1d9 !important;
    }
    .assistant-scope-id-tag {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 0.12rem 0.5rem;
        border-radius: 999px;
        border: 1px solid #8b949e;
        background: #f6f8fa;
        color: #24292f;
        font-size: 0.72rem;
        font-weight: 600;
        line-height: 1.2;
        letter-spacing: 0.01em;
    }
    .assistant-scope-chip.is-active .assistant-scope-id-tag {
        border-color: #afb8c1;
        background: #f3f4f6;
        color: #111827;
    }
    .assistant-scope-chip.is-loading .assistant-scope-id-tag {
        border-color: #b0892e;
        background: #fff3d8;
        color: #5b3c00;
    }
    .assistant-scope-chip.is-idle .assistant-scope-id-tag {
        border-color: #8b949e;
        background: #f6f8fa;
        color: #24292f;
    }
    .assistant-chip-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.28rem;
        border-radius: 999px;
        padding: 0.12rem 0.42rem;
        font-size: 0.67rem;
        font-weight: 600;
        letter-spacing: 0.01em;
        text-transform: uppercase;
        border: 1px solid transparent;
    }
    .assistant-chip-badge .assistant-chip-icon {
        width: 12px;
        height: 12px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 0.74rem;
        line-height: 1;
        font-weight: 700;
    }
    .assistant-chip-badge.badge-selected {
        color: #3fb950;
        background: rgba(63, 185, 80, 0.12);
        border-color: rgba(63, 185, 80, 0.35);
    }
    .assistant-chip-badge.badge-loading {
        color: #d29922;
        background: rgba(210, 153, 34, 0.16);
        border-color: rgba(210, 153, 34, 0.36);
    }
    .assistant-chip-badge.badge-draft {
        color: #58a6ff;
        background: rgba(88, 166, 255, 0.14);
        border-color: rgba(88, 166, 255, 0.32);
    }
    .assistant-scope-chip.is-active {
        border-color: #238636;
        background: rgba(35, 134, 54, 0.12);
    }
    .assistant-scope-chip.is-loading {
        border-color: #d29922;
        background: rgba(210, 153, 34, 0.12);
    }
    .assistant-scope-chip.is-idle {
        border-color: #1f6feb;
        background: rgba(31, 111, 235, 0.12);
    }
    .assistant-scope-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: #8b949e;
        display: inline-block;
    }
    .assistant-scope-chip.is-active .assistant-scope-dot {
        background: #3fb950;
    }
    .assistant-scope-chip.is-loading .assistant-scope-dot {
        background: #d29922;
    }
    .assistant-scope-chip.is-idle .assistant-scope-dot {
        background: #58a6ff;
    }
    .assistant-input-anchor {
        margin-top: 0;
    }
    .assistant-shell [data-testid="stTextInput"] {
        margin-top: 0 !important;
        margin-bottom: 0.1rem !important;
    }
    .assistant-shell [data-testid="stButton"] {
        margin-top: 0 !important;
    }
    .assistant-shell [data-testid="stButton"] button {
        white-space: nowrap !important;
        min-width: 100% !important;
        font-size: 0.85rem !important;
        line-height: 1.25 !important;
        padding: 0.48rem 0.55rem !important;
    }
    .assistant-shell [data-testid="stButton"] button p {
        line-height: 1.25 !important;
    }
    .st-key-assistant_delete_session_button button {
        min-height: 2.1rem !important;
        padding: 0.36rem 0.2rem !important;
        line-height: 1 !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
    }
    .st-key-assistant_delete_session_button button p {
        font-size: 0.92rem !important;
        line-height: 1 !important;
        margin: 0 !important;
    }
    [data-testid="stSelectbox"] [data-baseweb="select"],
    [data-testid="stMultiSelect"] [data-baseweb="select"],
    [data-testid="stSelectbox"] [data-baseweb="select"] *,
    [data-testid="stMultiSelect"] [data-baseweb="select"] * {
        cursor: pointer !important;
    }
    .assistant-shell [data-testid="stChatMessage"] {
        background: #0d1117;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 0.2rem 0.45rem;
    }
    .assistant-shell [data-testid="stChatMessageAvatarUser"],
    .assistant-shell [data-testid="stChatMessageAvatarAssistant"] {
        width: 1.55rem !important;
        height: 1.55rem !important;
        min-width: 1.55rem !important;
        min-height: 1.55rem !important;
        border-radius: 999px !important;
        border: 1px solid #30363d !important;
        background: #111827 !important;
        font-size: 0.8rem !important;
    }
    .assistant-shell [data-testid="stChatMessageAvatarAssistant"] {
        background: linear-gradient(145deg, #0f172a, #1e293b) !important;
        border-color: #334155 !important;
    }
    .assistant-chatbox [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid #30363d !important;
        border-radius: 10px !important;
        background: #0d1117 !important;
        padding: 0.25rem !important;
    }
    .assistant-chatbox {
        position: relative;
    }
    .assistant-loading-inline {
        width: 100%;
        margin-bottom: 0.45rem;
        border: 1px solid rgba(139, 148, 158, 0.28);
        border-radius: 10px;
        background: linear-gradient(180deg, rgba(13, 17, 23, 0.62), rgba(13, 17, 23, 0.8));
        padding: 0.35rem;
    }
    .assistant-loading-card {
        min-width: 220px;
        max-width: 85%;
        background: rgba(22, 27, 34, 0.92);
        border: 1px solid #30363d;
        border-radius: 12px;
        padding: 0.72rem 0.88rem;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
        display: flex;
        align-items: center;
        gap: 0.7rem;
    }
    .assistant-loading-spinner {
        width: 18px;
        height: 18px;
        border-radius: 50%;
        border: 2px solid rgba(88, 166, 255, 0.3);
        border-top-color: #58a6ff;
        animation: assistantSpin 0.8s linear infinite;
        flex-shrink: 0;
    }
    .assistant-loading-text {
        color: #c9d1d9;
        font-size: 0.79rem;
        line-height: 1.32;
    }
    .assistant-loading-subtext {
        color: #8b949e;
        font-size: 0.71rem;
        margin-top: 0.12rem;
    }
    .assistant-session-toast {
        margin: 0.16rem 0 0.4rem 0;
        border-radius: 12px;
        border: 1px solid #30363d;
        background: linear-gradient(180deg, rgba(13, 17, 23, 0.92), rgba(15, 23, 36, 0.96));
        box-shadow: 0 14px 30px rgba(0, 0, 0, 0.34);
        padding: 0.54rem 0.66rem 0.6rem 0.66rem;
        display: flex;
        align-items: flex-start;
        gap: 0.56rem;
        position: relative;
        overflow: hidden;
        max-height: 160px;
        backdrop-filter: blur(6px);
        animation: assistantToastIn 180ms ease-out;
    }
    .assistant-session-toast.auto-dismiss {
        animation:
            assistantToastIn 180ms ease-out,
            assistantToastOut 260ms ease-in var(--toast-dismiss-delay, 5s) forwards;
    }
    .assistant-session-toast .toast-icon {
        width: 1.22rem;
        height: 1.22rem;
        border-radius: 999px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 0.62rem;
        font-weight: 700;
        flex-shrink: 0;
        margin-top: 0.04rem;
    }
    .assistant-session-toast .toast-content {
        min-width: 0;
        width: 100%;
    }
    .assistant-session-toast .toast-title {
        font-size: 0.69rem;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: #9aa6b2 !important;
        line-height: 1.12;
        margin: 0;
    }
    .assistant-session-toast .toast-message {
        font-size: 0.77rem;
        color: #dbe4ee !important;
        line-height: 1.24;
        margin-top: 0.1rem;
    }
    .assistant-session-toast .toast-meta {
        font-size: 0.67rem;
        color: #8b949e !important;
        margin-top: 0.12rem;
        line-height: 1.12;
    }
    .assistant-session-toast .toast-progress-track {
        position: absolute;
        left: 0;
        right: 0;
        bottom: 0;
        height: 2px;
        background: rgba(255, 255, 255, 0.08);
    }
    .assistant-session-toast .toast-progress-bar {
        height: 100%;
        width: 100%;
        transform-origin: left center;
        background: linear-gradient(90deg, rgba(88, 166, 255, 0.95), rgba(56, 139, 253, 0.65));
        animation-name: assistantToastCountdown;
        animation-timing-function: linear;
        animation-fill-mode: forwards;
    }
    .assistant-session-toast.toast-success {
        border-color: #8ecfa7;
        background: #dff6e7;
    }
    .assistant-session-toast.toast-success .toast-icon {
        background: #ffffff;
        color: #1f8f4a;
        border: 1px solid #8ecfa7;
    }
    .assistant-session-toast.toast-success .toast-title {
        color: #2a6f44 !important;
    }
    .assistant-session-toast.toast-success .toast-message {
        color: #1f3b2b !important;
    }
    .assistant-session-toast.toast-success .toast-meta {
        color: #3b6a4c !important;
    }
    .assistant-session-toast.toast-success .toast-progress-bar {
        background: linear-gradient(90deg, rgba(63, 185, 80, 0.95), rgba(63, 185, 80, 0.55));
    }
    .assistant-session-toast.toast-warning {
        border-color: rgba(210, 153, 34, 0.36);
        background: linear-gradient(180deg, rgba(46, 33, 13, 0.93), rgba(34, 25, 12, 0.96));
    }
    .assistant-session-toast.toast-warning .toast-icon {
        background: rgba(210, 153, 34, 0.2);
        color: #d29922;
        border: 1px solid rgba(210, 153, 34, 0.45);
    }
    .assistant-session-toast.toast-warning .toast-progress-bar {
        background: linear-gradient(90deg, rgba(210, 153, 34, 0.95), rgba(210, 153, 34, 0.55));
    }
    .assistant-session-toast.toast-error {
        border-color: rgba(248, 81, 73, 0.36);
        background: linear-gradient(180deg, rgba(51, 20, 21, 0.93), rgba(39, 17, 18, 0.96));
    }
    .assistant-session-toast.toast-error .toast-icon {
        background: rgba(248, 81, 73, 0.18);
        color: #f85149;
        border: 1px solid rgba(248, 81, 73, 0.44);
    }
    .assistant-session-toast.toast-error .toast-progress-bar {
        background: linear-gradient(90deg, rgba(248, 81, 73, 0.95), rgba(248, 81, 73, 0.55));
    }
    .assistant-session-toast.toast-info .toast-icon {
        background: rgba(88, 166, 255, 0.2);
        color: #58a6ff;
        border: 1px solid rgba(88, 166, 255, 0.4);
    }
    @keyframes assistantToastIn {
        from {
            opacity: 0;
            transform: translateY(-6px) scale(0.985);
        }
        to {
            opacity: 1;
            transform: translateY(0) scale(1);
        }
    }
    @keyframes assistantToastCountdown {
        from {
            transform: scaleX(1);
        }
        to {
            transform: scaleX(0);
        }
    }
    @keyframes assistantToastOut {
        to {
            opacity: 0;
            transform: translateY(-6px) scale(0.985);
            max-height: 0;
            margin-top: 0;
            margin-bottom: 0;
            padding-top: 0;
            padding-bottom: 0;
            border-width: 0;
        }
    }
    @keyframes assistantSpin {
        to {
            transform: rotate(360deg);
        }
    }
    .assistant-footer {
        border-top: 1px solid #30363d;
        margin-top: 0.3rem;
        padding-top: 0.35rem;
        background: #161b22;
    }
    /* Hide Streamlit keyboard/form helper hint (e.g., "Press Enter to submit/apply").
       Keep this global because Streamlit may render the helper outside local wrappers. */
    [data-testid="InputInstructions"],
    [data-testid="stForm"] small,
    [data-testid="stForm"] [aria-live="polite"],
    .stTextInput [data-testid="InputInstructions"],
    .stTextArea [data-testid="InputInstructions"] {
        display: none !important;
    }
</style>
""", unsafe_allow_html=True)


# Session state initialization - these must stay in ui.py
# to ensure proper session state setup on every app run

# Wrapper functions for persistence module
def load_core_app_state_from_disk() -> dict:
    """Loads core app state from disk."""
    return persistence.load_core_app_state_from_disk()

def _save_core_app_state_to_disk() -> None:
    """Saves core app state to disk."""
    core_state = {
        'result': st.session_state.get('result'),
        'test_cases': st.session_state.get('test_cases', []),
        'mode': st.session_state.get('mode'),
        'selected_team': st.session_state.get('selected_team'),
        'saved_at': time.time(),
    }
    persistence.save_core_app_state_to_disk(core_state)

# Initialize or restore core app state (test results, team, mode)
persisted_app_state = load_core_app_state_from_disk()
if 'result' not in st.session_state:
    st.session_state.result = persisted_app_state.get('result')
if 'test_cases' not in st.session_state:
    st.session_state.test_cases = persisted_app_state.get('test_cases', [])
if 'mode' not in st.session_state:
    st.session_state.mode = persisted_app_state.get('mode')
if 'selected_team' not in st.session_state:
    st.session_state.selected_team = persisted_app_state.get('selected_team')

if 'generating' not in st.session_state:
    st.session_state.generating = False
if 'cancel_requested' not in st.session_state:
    st.session_state.cancel_requested = False
if 'assistant_messages' not in st.session_state:
    st.session_state.assistant_messages = _default_assistant_messages()
if 'assistant_mode' not in st.session_state:
    st.session_state.assistant_mode = 'general'
if 'assistant_bug_scope' not in st.session_state:
    st.session_state.assistant_bug_scope = ''
if 'assistant_bug_results' not in st.session_state:
    st.session_state.assistant_bug_results = []
if 'assistant_bug_scope_label' not in st.session_state:
    st.session_state.assistant_bug_scope_label = ''
if 'assistant_bug_loaded_scope' not in st.session_state:
    st.session_state.assistant_bug_loaded_scope = ''
if 'assistant_bug_future' not in st.session_state:
    st.session_state.assistant_bug_future = None
if 'assistant_bug_future_scope' not in st.session_state:
    st.session_state.assistant_bug_future_scope = ''
if 'assistant_bug_fetching' not in st.session_state:
    st.session_state.assistant_bug_fetching = False
if 'assistant_bug_fetch_error' not in st.session_state:
    st.session_state.assistant_bug_fetch_error = ''
if 'assistant_bug_fetch_started_at' not in st.session_state:
    st.session_state.assistant_bug_fetch_started_at = 0.0
if 'assistant_input_text' not in st.session_state:
    st.session_state.assistant_input_text = ''
if 'assistant_answer_future' not in st.session_state:
    st.session_state.assistant_answer_future = None
if 'assistant_answer_fetching' not in st.session_state:
    st.session_state.assistant_answer_fetching = False
if 'assistant_answer_started_at' not in st.session_state:
    st.session_state.assistant_answer_started_at = 0.0
if 'assistant_answer_question' not in st.session_state:
    st.session_state.assistant_answer_question = ''
if 'assistant_answer_pending_context_signature' not in st.session_state:
    st.session_state.assistant_answer_pending_context_signature = None
if 'assistant_answer_cache' not in st.session_state:
    st.session_state.assistant_answer_cache = {}
if 'assistant_stream_pending' not in st.session_state:
    st.session_state.assistant_stream_pending = None
if 'assistant_background_had_pending' not in st.session_state:
    st.session_state.assistant_background_had_pending = False
if 'manage_kb' not in st.session_state:
    st.session_state.manage_kb = False
if 'kb_import_summary' not in st.session_state:
    st.session_state.kb_import_summary = None
if 'assistant_session_notice' not in st.session_state:
    st.session_state.assistant_session_notice = ''
if 'assistant_session_notice_level' not in st.session_state:
    st.session_state.assistant_session_notice_level = 'info'
if 'assistant_session_notice_duration' not in st.session_state:
    st.session_state.assistant_session_notice_duration = 0.0
if 'assistant_session_notice_started_at' not in st.session_state:
    st.session_state.assistant_session_notice_started_at = 0.0
if 'assistant_session_notice_expires_at' not in st.session_state:
    st.session_state.assistant_session_notice_expires_at = 0.0
if 'assistant_session_notice_token' not in st.session_state:
    st.session_state.assistant_session_notice_token = 0
if 'assistant_session_selector_signature' not in st.session_state:
    st.session_state.assistant_session_selector_signature = ''
if 'assistant_session_selector_version' not in st.session_state:
    st.session_state.assistant_session_selector_version = 0
if 'assistant_new_session_keep_scope' not in st.session_state:
    st.session_state.assistant_new_session_keep_scope = True
if 'assistant_new_session_keep_scope_pref' not in st.session_state:
    st.session_state.assistant_new_session_keep_scope_pref = bool(
        st.session_state.get('assistant_new_session_keep_scope', True)
    )

_init_assistant_session_manager()


# =============================================================================
# Right Assistant Rail
# =============================================================================

def _append_assistant_message(role: str, content: str):
    st.session_state.assistant_messages.append({
        'role': role,
        'content': content,
    })
    _touch_active_assistant_session()


def _render_assistant_hint(hint_key: str):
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
    """Display a modern, subtle message without emoji.
    
    Args:
        message: The message text
        style: "info", "warning", "success", or "error"
    """
    styles = {
        "info": "text-align: left; color: #888; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #444;",
        "warning": "text-align: left; color: #d4a574; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #d4a574;",
        "success": "text-align: left; color: #7ac943; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #7ac943;",
        "error": "text-align: left; color: #ff6b6b; font-size: 0.9em; padding: 8px 0; border-left: 3px solid #ff6b6b;",
    }
    style_str = styles.get(style, styles["info"])
    st.markdown(f'<div style="padding-left: 14px; {style_str}">{message}</div>', unsafe_allow_html=True)


def _extract_jira_key(text: str) -> str | None:
    """Extract a JIRA ticket key from free text or a URL."""
    match = re.search(r'\b([A-Z][A-Z0-9]+-\d+)\b', (text or '').upper())
    return match.group(1) if match else None


def _extract_jira_keys(text: str) -> list[str]:
    """Extract unique JIRA ticket keys from free text, preserving order."""
    matches = re.findall(r'\b([A-Z][A-Z0-9]+-\d+)\b', (text or '').upper())
    unique_keys: list[str] = []
    seen: set[str] = set()
    for key in matches:
        if key in seen:
            continue
        seen.add(key)
        unique_keys.append(key)
    return unique_keys


def _is_bug_or_jira_question(question: str) -> bool:
    """Determine whether the question requires JIRA data."""
    lowered = question.lower()
    triggers = [
        'bug', 'bugs', 'jira', 'ticket', 'sprint', 'label', 'labels',
        'open', 'closed', 'fixed', 'raised', 'bug ids', 'bug id'
    ]
    return any(trigger in lowered for trigger in triggers)


def _format_jira_link(issue_key: str) -> str:
    """Format a JIRA issue key as a markdown link when the base URL is configured."""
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


def _search_related_bugs(question: str, root_ticket: dict) -> list[dict]:
    """Search for related bugs in the root ticket's project, then apply local filters."""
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
    """Search KB using the user question plus root ticket context when available.
    
    The current team (from session state) is used as the preferred component so
    team-specific KB docs are prioritised in all modes including general chat.
    """
    try:
        kb = get_kb()
    except Exception:
        return []

    query_parts = [question]
    # Do not force current team context. Keep KB search neutral unless
    # root ticket or explicit team mention in question provides a component.
    preferred_component = None

    # If no team is selected, infer one from the question (e.g. "vms team").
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
        # Root ticket component takes precedence over team if present.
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
        # First search: component-scoped, higher limit
        results = kb.search_domain(search_query, limit=8, component=preferred_component)
        if results:
            return results
        
        # Fallback: broader search without component restriction
        results = kb.search_domain(search_query, limit=8)
        if results:
            return results
        
        # Final fallback: search main question only
        if question:
            results = kb.search_domain(question, limit=6)
        return results if results else []
    except Exception:
        return []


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
    """Normalize issue type names across full-context and list-shaped issue payloads."""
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
                # Deep context entries sometimes wrap the actual issue fields.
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
    """Fast-path JQL search for tickets related to a root key, avoiding deep hierarchy fetch."""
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
            # Fast path first: direct relationship queries are much cheaper than deep context traversal.
            bugs = _search_ticket_scope_fast(scope_value)

            # Fallback only when fast path finds nothing.
            if not bugs:
                root_context = fetch_full_context(scope_value, include_linked=True, deep=False)
                bugs = _search_related_bugs_for_ticket(scope_value, root_context)

            if not bugs:
                # Final fallback: use the same deep child collections the generator uses.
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


def _answer_general_chat(question: str, conversation_context: str = '') -> str:
    """General LLM chat, enriched with KB context when available. Suggests bug mode for bug questions."""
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

    # Step A/B/C: strict intent routing + deterministic candidate execution for factual queries.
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

    # Pass only_simple_counts=True to skip complex queries and let LLM handle all reasoning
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

    # Step E: validate LLM output against deterministic candidate set.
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
    # Poll futures on the fragment timer instead of forcing full-app reruns.
    _poll_bug_scope_fetch()
    _poll_assistant_answer()

    # Keep fetch flags consistent if a future unexpectedly disappeared.
    if st.session_state.get('assistant_bug_fetching') and not st.session_state.get('assistant_bug_future'):
        st.session_state.assistant_bug_fetching = False
        st.session_state.assistant_bug_fetch_started_at = 0.0
    if st.session_state.get('assistant_answer_fetching') and not st.session_state.get('assistant_answer_future'):
        if not st.session_state.get('assistant_stream_pending'):
            st.session_state.assistant_answer_fetching = False
            st.session_state.assistant_answer_started_at = 0.0
            st.session_state.assistant_answer_question = ''

    pending_now = _has_pending_assistant_work()
    st.session_state.assistant_background_had_pending = pending_now


def _assistant_background_tick() -> None:
    """No-op background tick to avoid fragment/autorefresh rerun conflicts."""
    return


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


def _build_clarification_prompt(question: str, mode: str) -> str:
    """Return a smart rephrase request when the question is too ambiguous."""
    text = (question or '').strip()
    normalized = text.lower()
    words = re.findall(r"[a-zA-Z0-9_-]+", normalized)

    greetings = {'hi', 'hello', 'hey', 'hii', 'hola', 'yo', 'sup', 'ok', 'okay', 'start'}
    if normalized in greetings:
        return ''

    # Accept short team follow-ups (e.g. "vms team") so we can continue
    # with team-scoped KB answering instead of forcing a rephrase.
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

    # Step A/B/C: strict intent routing + deterministic candidate execution for factual queries.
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

    # Pass only_simple_counts=True to skip complex queries and let LLM handle all reasoning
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

    # Step E: validate streamed LLM output against deterministic candidate set.
    response = assistant_core.validate_bug_answer_against_candidates(
        question=question,
        response=response,
        candidate_bugs=candidate_bugs,
        scope_label=scope_label,
    )

    answer_box.markdown(response)
    return response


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
    """Render the redesigned analyst rail."""
    _assistant_background_tick()

    panel_container = st.container(border=True)
    with panel_container:
        st.markdown(
            '<div class="assistant-header">'
            '<p class="assistant-title">Ask Sentinel</p>'
            '</div>',
            unsafe_allow_html=True,
        )

        active_session_id = st.session_state.get('assistant_active_session_id')
        _enforce_assistant_session_limit(protected_session_ids={active_session_id} if active_session_id else None)
        _normalize_assistant_sessions_state()
        sessions = st.session_state.get('assistant_sessions', {})
        active_session_id = st.session_state.get('assistant_active_session_id')
        session_ids = sorted(
            sessions.keys(),
            key=lambda session_id: sessions[session_id].get('created_at', 0.0),
            reverse=True,
        )[:_assistant_max_sessions()]
        selector_signature = '|'.join(session_ids)
        if st.session_state.get('assistant_session_selector_signature') != selector_signature:
            st.session_state.assistant_session_selector_signature = selector_signature
            st.session_state.assistant_session_selector_version = int(
                st.session_state.get('assistant_session_selector_version', 0)
            ) + 1
        if active_session_id not in session_ids and session_ids:
            active_session_id = session_ids[0]
            st.session_state.assistant_active_session_id = active_session_id

        # Keep async state healthy regardless of current mode.
        _poll_bug_scope_fetch()
        _poll_assistant_answer()
        if st.session_state.get('assistant_bug_fetching') and not st.session_state.get('assistant_bug_future'):
            st.session_state.assistant_bug_fetching = False
            st.session_state.assistant_bug_fetch_started_at = 0.0

        session_col, new_col = st.columns([5.2, 1.0])
        with session_col:
            dropdown_col, delete_icon_col = st.columns([4.9, 1.3])
            with dropdown_col:
                selector_key = f"assistant_session_selector_{st.session_state.get('assistant_session_selector_version', 0)}"
                selected_session = st.selectbox(
                    'Session',
                    options=session_ids,
                    index=session_ids.index(active_session_id) if active_session_id in session_ids else 0,
                    format_func=lambda session_id: sessions.get(session_id, {}).get('name', session_id),
                    key=selector_key,
                    label_visibility='collapsed',
                )
            with delete_icon_col:
                delete_session = st.button(
                    '🗑️',
                    key='assistant_delete_session_button',
                    use_container_width=True,
                    disabled=len(session_ids) <= 1 or not selected_session,
                    help='Delete selected session',
                )
        session_limit_reached = len(session_ids) >= _assistant_max_sessions()
        with new_col:
            create_new_session = st.button(
                'New',
                key='assistant_new_session_button',
                use_container_width=True,
                disabled=session_limit_reached,
                help='Delete any session to create a new one.' if session_limit_reached else None,
            )

        if selected_session and selected_session != st.session_state.get('assistant_active_session_id'):
            _switch_assistant_session(selected_session)
            st.rerun()

        if create_new_session:
            _touch_active_assistant_session()
            keep_scope_enabled = bool(
                st.session_state.get(
                    'assistant_new_session_keep_scope_pref',
                    st.session_state.get('assistant_new_session_keep_scope', True),
                )
            )
            # Keep widget state and persisted preference in sync across reruns/switches.
            st.session_state.assistant_new_session_keep_scope_pref = keep_scope_enabled
            st.session_state.assistant_new_session_keep_scope = keep_scope_enabled
            new_session_id, evicted_names = _create_new_assistant_session(keep_scope=keep_scope_enabled)
            if not new_session_id:
                notice_text = 'Session limit reached. Delete one session to create a new one.'
                _set_assistant_session_notice(notice_text, level='warning', ttl_seconds=5.0)
                if hasattr(st, 'toast'):
                    st.toast(notice_text, icon='⚠️')
                st.rerun()
            _switch_assistant_session(new_session_id)
            st.session_state.assistant_session_selector_signature = ''
            new_session_name = st.session_state.assistant_sessions.get(new_session_id, {}).get('name', new_session_id)
            if evicted_names:
                rotated = ', '.join(evicted_names)
                notice_text = f'Created {new_session_name}. Replaced oldest session: {rotated}.'
            else:
                notice_text = f'Created {new_session_name}. You are now in a fresh chat session.'

            _set_assistant_session_notice(
                notice_text,
                level='success',
                ttl_seconds=5.0,
            )
            if hasattr(st, 'toast'):
                st.toast(notice_text, icon='✅')
            st.rerun()

        if delete_session and selected_session:
            deleted, deleted_name = _delete_assistant_session(selected_session)
            if deleted:
                st.session_state.assistant_session_selector_signature = ''
                notice_text = f'Deleted {deleted_name}. You can create a new session now.'
                _set_assistant_session_notice(notice_text, level='success', ttl_seconds=5.0)
                if hasattr(st, 'toast'):
                    st.toast(notice_text, icon='✅')
            st.rerun()

        active_name = sessions.get(st.session_state.get('assistant_active_session_id'), {}).get('name', 'Unknown session')
        st.markdown(
            '<div class="assistant-meta-row no-wrap">'
            f'<span class="assistant-meta-pill"><strong>Active</strong> {active_name}</span>'
            f'<span class="assistant-meta-pill"><strong>Sessions</strong> {len(sessions)}/{_assistant_max_sessions()}</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        _render_assistant_session_notice()

        mode_col, keep_scope_col = st.columns([3.8, 1.6])
        with mode_col:
            st.radio(
                'Assistant mode',
                ['General', 'Bugs'],
                index=0 if st.session_state.assistant_mode == 'general' else 1,
                horizontal=True,
                key='assistant_mode_selector',
                label_visibility='collapsed',
            )
        with keep_scope_col:
            st.toggle(
                'Keep scope',
                key='assistant_new_session_keep_scope',
            )
            st.session_state.assistant_new_session_keep_scope_pref = bool(
                st.session_state.get('assistant_new_session_keep_scope', True)
            )
        st.session_state.assistant_mode = 'bugs' if st.session_state.assistant_mode_selector == 'Bugs' else 'general'

        if st.session_state.assistant_mode == 'bugs':
            st.text_input(
                'Root bug scope',
                key='assistant_bug_scope',
                placeholder='Root scope: filter ID, ticket key, or project key',
                on_change=_queue_bug_scope_fetch,
                label_visibility='collapsed',
                help='',
            )
            current_scope = (st.session_state.get('assistant_bug_scope') or '').strip()
            loaded_scope = (st.session_state.get('assistant_bug_loaded_scope') or '').strip()
            future_scope = (st.session_state.get('assistant_bug_future_scope') or '').strip()
            if current_scope:
                scope_tag = (
                    '<span class="assistant-scope-id-tag" '
                    'style="display:inline-flex;align-items:center;gap:0.28rem;padding:0.14rem 0.56rem;'
                    'border-radius:999px;border:1px solid #9ca3af;background:#e5e7eb;color:#111827;'
                    'font-size:0.73rem;font-weight:700;line-height:1.15;">'
                    '<span style="width:0.46rem;height:0.46rem;border-radius:50%;background:#6b7280;display:inline-block;"></span>'
                    f'{current_scope}'
                    '</span>'
                )
                if st.session_state.assistant_bug_fetching and future_scope == current_scope:
                    chip_class = 'assistant-scope-chip is-loading'
                    chip_text = 'Loading bug set'
                elif loaded_scope == current_scope and st.session_state.assistant_bug_results:
                    chip_class = 'assistant-scope-chip is-active'
                    chip_text = f'Loaded {len(st.session_state.assistant_bug_results)} bugs'
                else:
                    chip_class = 'assistant-scope-chip is-idle'
                    chip_text = 'Selected'

                chip_col, clear_col = st.columns([5.2, 1.1])
                with chip_col:
                    st.markdown(
                        f'<div class="{chip_class}"><span class="assistant-scope-dot"></span>{scope_tag}<span>{chip_text}</span></div>',
                        unsafe_allow_html=True,
                    )
                with clear_col:
                    st.button(
                        'Clear',
                        key='assistant_clear_bug_scope',
                        on_click=_clear_bug_scope,
                        use_container_width=True,
                    )

            if st.session_state.assistant_bug_fetching:
                bug_future = st.session_state.get('assistant_bug_future')
                if bug_future and not bug_future.done():
                    pass
            elif st.session_state.assistant_bug_fetch_error:
                st.warning(st.session_state.assistant_bug_fetch_error)
            elif st.session_state.assistant_bug_results:
                scope_label = st.session_state.assistant_bug_scope_label or st.session_state.assistant_bug_loaded_scope
                st.markdown(
                    '<div class="assistant-meta-row">'
                    f'<span class="assistant-meta-pill"><strong>Ready</strong> {len(st.session_state.assistant_bug_results)} bugs</span>'
                    f'<span class="assistant-meta-pill">{scope_label}</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )
        loading_active = False
        loading_title = ''
        loading_detail = 'Please wait while Sentinel prepares the results.'
        if st.session_state.assistant_bug_fetching:
            active_scope = st.session_state.get('assistant_bug_future_scope') or st.session_state.get('assistant_bug_scope', '').strip()
            started_at = float(st.session_state.get('assistant_bug_fetch_started_at') or 0.0)
            elapsed = int(max(0, time.time() - started_at)) if started_at else 0
            loading_active = True
            loading_title = f'Loading bug scope {active_scope} ({elapsed}s)'
            loading_detail = 'Syncing bug tickets and preparing filters.'
        if st.session_state.assistant_answer_fetching:
            started_at = float(st.session_state.get('assistant_answer_started_at') or 0.0)
            elapsed = int(max(0, time.time() - started_at)) if started_at else 0
            active_question = st.session_state.get('assistant_answer_question', '').strip()
            loading_active = True
            if active_question:
                loading_title = f"Analyzing: {active_question[:70]}{'...' if len(active_question) > 70 else ''} ({elapsed}s)"
            else:
                loading_title = f'Analyzing question... ({elapsed}s)'
            answer_future = st.session_state.get('assistant_answer_future')
            if answer_future and not answer_future.done():
                pass
        elif st.session_state.get('assistant_stream_pending'):
            loading_active = True
            loading_title = 'Preparing response...'
            loading_detail = 'Streaming answer into chat.'

        chat_container = st.container(height=480, border=True)
        with chat_container:
            if loading_active:
                st.markdown(
                    '<div class="assistant-loading-inline">'
                    '<div class="assistant-loading-card">'
                    '<div class="assistant-loading-spinner"></div>'
                    f'<div><div class="assistant-loading-text">{loading_title}</div>'
                    f'<div class="assistant-loading-subtext">{loading_detail}</div></div>'
                    '</div>'
                    '</div>',
                    unsafe_allow_html=True,
                )
            for message in st.session_state.assistant_messages[-30:]:
                role = message.get('role', 'assistant')
                avatar = '🤖' if role == 'assistant' else '👤'
                with st.chat_message(role, avatar=avatar):
                    st.markdown(message['content'])
            _render_pending_assistant_stream()

        st.markdown('<div class="assistant-input-anchor"></div>', unsafe_allow_html=True)
        ask_disabled = bool(
            _has_pending_assistant_work()
            or st.session_state.get('assistant_stream_pending')
        )
        # Use an incrementing counter as the form/input key so Streamlit
        # creates a completely fresh widget after each successful submit,
        # guaranteeing the text box is empty. This avoids the Streamlit 1.58+
        # restriction that forbids mutating widget-bound session_state keys.
        input_gen = st.session_state.get('assistant_input_generation', 0)
        form_key = f'assistant_chat_form_{input_gen}'
        input_key = f'assistant_input_text_{input_gen}'

        with st.form(form_key, clear_on_submit=True):
            input_col1, input_col2 = st.columns([4.0, 2.0])
            with input_col1:
                question_input = st.text_input(
                    'Ask Sentinel',
                    key=input_key,
                    placeholder='Ask in General mode or analyze tickets in Bugs mode',
                    label_visibility='collapsed',
                    help='',
                )
            with input_col2:
                submitted = st.form_submit_button('Ask', use_container_width=True, type='primary', disabled=ask_disabled, help='')

        if submitted and question_input:
            outgoing_question = (question_input or '').strip()
            if outgoing_question:
                _handle_assistant_send(outgoing_question)
                # Bump the generation counter → next render gets a fresh widget with empty value
                st.session_state.assistant_input_generation = input_gen + 1
                st.rerun()
        _touch_active_assistant_session()


# =============================================================================
# Sidebar - Team Knowledge Only
# =============================================================================

with st.sidebar:
    st.title("Knowledge Base")
    st.caption("Team learning documents")
    can_create_teams = APP_CONFIG.get("user_role", "admin") == "admin"
    
    # Get list of teams from knowledge_base folder
    kb_path = Path("knowledge_base")
    kb_path.mkdir(exist_ok=True)  # Ensure folder exists
    teams = []
    if kb_path.exists():
        teams = [d.name for d in kb_path.iterdir() if d.is_dir() and not d.name.startswith('.') and not d.name.startswith('_') and not d.name.endswith('.lance')]
    
    st.divider()
    
    # Current Team Selector
    st.subheader("Current Team", anchor=False)
    current_team = st.selectbox(
        "Select your team (for KB & test generation)",
        options=teams if teams else ["None"],
        index=0 if not st.session_state.get("current_team") else (teams.index(st.session_state.get("current_team")) if st.session_state.get("current_team") in teams else 0),
        key="current_team_selector",
        label_visibility="collapsed",
    )
    if current_team != "None":
        st.session_state.current_team = current_team
    else:
        st.session_state.current_team = None
    
    st.divider()

    # Quick KB entrypoint above team list
    st.subheader("Domain KB", anchor=False)
    if st.button("Open Video Domain KB", key="open_product_kb_sidebar", use_container_width=True):
        st.session_state.show_video_domain_kb = True
        st.rerun()

    st.divider()
    
    st.subheader("All Teams", anchor=False)
    if teams:
        for team in sorted(teams):
            with st.expander(team.replace('_', ' ').title(), expanded=False):
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("View", key=f"view_{team}", use_container_width=True):
                        st.session_state.selected_team = team
                        st.session_state.current_team = team  # Also set as current team
                        _save_core_app_state_to_disk()
                        st.session_state.view_team_knowledge = True
                        st.rerun()
                with col2:
                    if st.button("Generate", key=f"gen_{team}", use_container_width=True):
                        st.session_state.selected_team = team
                        st.session_state.current_team = team  # Also set as current team
                        _save_core_app_state_to_disk()
                        st.session_state.generate_team_doc = True
                        st.rerun()
    else:
        st.info("No teams added yet. Add one below.")
    
    st.divider()
    
    # Add new team
    st.subheader("Add Team")
    new_team_name = st.text_input("Team Name", placeholder="e.g., video-pipeline", key="new_team_name", label_visibility="collapsed")
    if st.button("Create Team", key="create_team", use_container_width=True, disabled=not can_create_teams):
        if new_team_name:
            team_folder = kb_path / new_team_name.lower().replace(' ', '_').replace('-', '_')
            team_folder.mkdir(parents=True, exist_ok=True)
            st.success(f"Created: {team_folder.name}")
            st.rerun()
    if not can_create_teams:
        st.caption("Only admin can create teams")

    st.divider()
    if st.button("Manage KB", key="open_kb_manager", use_container_width=True):
        st.session_state.manage_kb = True
        st.session_state.view_team_knowledge = False
        st.session_state.generate_team_doc = False
        st.rerun()


# =============================================================================
# Header
# =============================================================================

main_col, assistant_col = st.columns([3.9, 2.1], gap="medium")

with main_col:
    st.session_state.ui_run_counter = int(st.session_state.get('ui_run_counter', 0)) + 1
    _append_ui_log(
        "run",
        {
            "run_counter": st.session_state.ui_run_counter,
            "mode": st.session_state.get('mode'),
            "generating": bool(st.session_state.get('generating')),
            "assistant_mode": st.session_state.get('assistant_mode'),
            "has_result": bool(st.session_state.get('result')),
        },
    )
    st.markdown('<div class="title-top-spacer"></div>', unsafe_allow_html=True)
    st.markdown('<h1 class="app-title">Sentinel QA</h1>', unsafe_allow_html=True)
    st.markdown('<p class="subtitle">Elevating test standards with AI</p>', unsafe_allow_html=True)

    # Check Ollama/Qwen status
    ollama_status = check_ollama_health()
    model_name = OLLAMA_CONFIG.get('model', 'unknown')
    _append_ui_log(
        "ollama_health",
        {
            "connected": bool(ollama_status.get('connected')),
            "model_available": bool(ollama_status.get('model_available')),
            "error": ollama_status.get('error'),
        },
    )
    is_healthy_now = bool(ollama_status.get('connected') and ollama_status.get('model_available'))
    if 'ollama_last_healthy' not in st.session_state:
        st.session_state.ollama_last_healthy = is_healthy_now
    if is_healthy_now:
        st.session_state.ollama_last_healthy = True
        st.markdown(f'<p class="status"><span class="status-dot"></span>Connected to {model_name}</p>', unsafe_allow_html=True)
    elif ollama_status.get('connected') and not ollama_status.get('model_available'):
        st.error(f"Ollama connected but model '{model_name}' not found. Run: ollama pull {model_name}")
        st.stop()
    elif st.session_state.get('ollama_last_healthy'):
        st.warning("Ollama health check is temporarily unavailable. Continuing with last known healthy state.")
    else:
        st.error(f"Ollama not connected: {ollama_status.get('error', 'Cannot reach Ollama server')}")
        st.info("Make sure Ollama is running: ollama serve")
        st.stop()

    st.divider()

    # =============================================================================
    # Check if showing Video Domain KB
    # =============================================================================
    
    if st.session_state.get("show_video_domain_kb"):
        render_video_domain_kb_ui()
        st.divider()
        if st.button("← Back to Tools", use_container_width=True):
            st.session_state.show_video_domain_kb = False
            st.rerun()
        st.stop()

    # =============================================================================
    # Mode Selection
    # =============================================================================

    mode = st.radio(
        "Select mode",
        ["Test Cases", "Test Plan", "Code Diff", "Coverage Gap", "Infra Setup"],
        label_visibility="collapsed",
        disabled=st.session_state.generating,
        horizontal=True,
    )


def _safe_get_team_process_docs(kb, team_name: str, limit: int = 5) -> list[dict]:
    """Fetch process playbook docs with backward-compatible fallback."""
    if not team_name:
        return []

    if hasattr(kb, "get_team_process_docs"):
        try:
            return kb.get_team_process_docs(team_name, limit=limit)
        except Exception:
            pass

    # Fallback for stale KB instances: use full component docs when available.
    if hasattr(kb, "get_domain_docs_by_component"):
        try:
            rows = kb.get_domain_docs_by_component(team_name)
            process_rows = [
                {
                    "id": row.get("id"),
                    "content": row.get("content", ""),
                    "source": row.get("source", ""),
                    "category": row.get("category", "general"),
                    "component": row.get("component", ""),
                    "created_at": row.get("created_at", ""),
                }
                for row in rows
                if str(row.get("category", "")).strip().lower() == "process_playbook"
            ]
            process_rows = sorted(process_rows, key=lambda item: str(item.get("created_at", "")), reverse=True)
            if process_rows:
                return process_rows[:limit]
        except Exception:
            pass

    # Secondary fallback: summary view only.
    try:
        docs = kb.get_domain_docs_summary(component=team_name, limit=2000)
    except Exception:
        return []

    process_docs = [
        {
            "id": item.get("id"),
            "content": item.get("content_preview", ""),
            "source": item.get("source", ""),
            "category": item.get("category", "general"),
            "component": item.get("component", ""),
            "created_at": item.get("created_at", ""),
        }
        for item in docs
        if str(item.get("category", "")).strip().lower() == "process_playbook"
    ]
    return process_docs[:limit]


def render_kb_manager_workspace():
    """Render team-based KB management workflow without affecting existing tools."""
    from src.integrations.sync_manager import (
        sync_now,
        load_sync_status,
        get_daily_sync_info,
        start_daily_sync,
        stop_daily_sync,
    )

    st.header("Knowledge Base Manager")
    st.caption("Team-first KB workflow with clear Team vs All Teams scope")

    col_left, col_right = st.columns([1.8, 1.2])
    with col_left:
        if st.button("Back to Tools", key="kb_manager_back_top"):
            st.session_state.manage_kb = False
            st.rerun()

    try:
        kb = get_kb()
        stats = kb.get_stats()
    except Exception as exc:
        st.error(f"Failed to open knowledge base: {exc}")
        return

    with st.expander("Organization Summary (All Teams)", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.metric("All Teams Domain Chunks", stats.get("domain_docs", 0))
        with col2:
            st.metric("All Teams Existing Test Cases", stats.get("test_cases", 0))

    category_options = ["api_spec", "architecture", "business_rule", "compliance", "process_playbook", "general"]
    def _move_kb_step(delta: int):
        steps = st.session_state.get("_kb_steps", [])
        current = st.session_state.get("kb_manager_workflow_step", "1) Review Current KB")
        if not steps or current not in steps:
            return
        idx = steps.index(current)
        next_idx = max(0, min(len(steps) - 1, idx + delta))
        st.session_state.kb_manager_workflow_step = steps[next_idx]

    workflow_steps = ["1) Review Current KB", "2) Upload New Knowledge", "3) Confirm and Publish"]
    st.session_state["_kb_steps"] = workflow_steps
    step_rank = {
        "1) Review Current KB": 1,
        "2) Upload New Knowledge": 2,
        "3) Confirm and Publish": 3,
    }

    team_name = ""

    # Keep team workspace visible by default; no extra toggle required.
    show_workflow = True
    if show_workflow:
        kb_teams = [team for team in kb.list_components() if not team.endswith("__draft")]
        folder_teams = []
        kb_folder = Path("knowledge_base")
        if kb_folder.exists():
            folder_teams = [
                entry.name
                for entry in kb_folder.iterdir()
                if entry.is_dir()
                and not entry.name.startswith('.')
                and not entry.name.startswith('_')
                and not entry.name.endswith('.lance')
                and not entry.name.endswith('__draft')
            ]

        teams = sorted(set(kb_teams + folder_teams), key=lambda value: value.lower())
        can_create_teams = APP_CONFIG.get("user_role", "admin") == "admin"
        team_options = ["-- Select Team --"] + teams + (["+ Create new team"] if can_create_teams else [])

        # Pre-select current team if available
        default_team = st.session_state.get("current_team")
        if default_team and default_team in teams:
            default_index = team_options.index(default_team)
        else:
            default_index = 0

        selected_team = st.selectbox(
            "Select team",
            options=team_options,
            index=default_index,
            key="kb_manager_selected_team",
            help="Choose an existing team, or create a new one",
        )

        if selected_team == "-- Select Team --":
            team_name = ""
        elif selected_team == "+ Create new team" and can_create_teams:
            team_name = st.text_input(
                "New Team Name",
                placeholder="e.g., cms, ad_tech, vms",
                key="kb_manager_new_team_name",
            ).strip()
        elif selected_team == "+ Create new team":
            st.warning("Only admin can create teams")
            team_name = ""
        else:
            team_name = selected_team.strip()

        existing_step = st.session_state.get("kb_manager_workflow_step")
        if existing_step not in workflow_steps:
            st.session_state.kb_manager_workflow_step = workflow_steps[0]

        st.markdown(f"<p style='margin: 0.1rem 0 0.6rem 0; font-size: 1.02rem; font-weight: 600; color: #d9d9d9;'>Team Scope: {team_name}</p>", unsafe_allow_html=True)

        workflow_step = "1) Review Current KB"
        st.session_state.kb_manager_workflow_step = workflow_step
    if show_workflow and not team_name:
        st.info("Select a team to continue.")

    draft_component = f"{team_name}__draft" if team_name else ""
    team_docs = kb.get_domain_docs_summary(component=team_name, limit=1000) if team_name else []
    product_team_docs = [
        item for item in team_docs
        if str(item.get("category", "")).strip().lower() != "process_playbook"
    ]
    draft_docs = kb.get_domain_docs_summary(component=draft_component, limit=1000) if draft_component else []
    team_tests = kb.get_tests_for_component(team_name) if team_name else []

    if show_workflow and workflow_step == "1) Review Current KB":
        st.markdown("<p style='margin: 0.35rem 0 0.5rem 0; font-size: 1rem; font-weight: 600; color: #d9d9d9;'>Review Team KB</p>", unsafe_allow_html=True)
        if team_name:
            def _reset_view_state(select_key: str, default_value: str, full_key: str):
                st.session_state[select_key] = default_value
                st.session_state[full_key] = False

            default_tab = st.session_state.pop("kb_manager_default_tab", "")
            tab_labels = ["Overview", "Product KB", "Team Process KB", "Testcase KB"]
            if default_tab in tab_labels:
                tab_labels.remove(default_tab)
                tab_labels.insert(0, default_tab)

            tab_objects = st.tabs(tab_labels)
            tab_map = {label: tab for label, tab in zip(tab_labels, tab_objects)}

            overview_tab = tab_map["Overview"]
            domain_tab = tab_map["Product KB"]
            process_tab = tab_map["Team Process KB"]
            tests_tab = tab_map["Testcase KB"]

            with overview_tab:
                overview_sync = load_sync_status()
                overview_sync_component = str(overview_sync.get("component", "") or "").strip().lower()
                current_team_component = team_name.strip().lower()

                # Last-updated timestamps for team and each KB lane.
                process_docs = _safe_get_team_process_docs(kb, team_name, limit=500)
                product_docs = product_team_docs

                def _max_created_at(rows: list[dict]) -> str:
                    stamps = [str(row.get("created_at", "")).strip() for row in rows if str(row.get("created_at", "")).strip()]
                    return max(stamps) if stamps else "N/A"

                product_last_updated = _max_created_at(product_docs)
                process_last_updated = _max_created_at(process_docs)
                testcase_last_updated = _max_created_at(team_tests)

                all_stamps = [ts for ts in [product_last_updated, process_last_updated, testcase_last_updated] if ts != "N/A"]
                team_kb_last_updated = max(all_stamps) if all_stamps else "N/A"

                o1, o2, o3, o4 = st.columns(4)
                with o1:
                    st.metric("Product Chunks", len(product_docs))
                with o2:
                    st.metric("Process Chunks", len(process_docs))
                with o3:
                    st.metric("Existing Testcases", len(team_tests))
                with o4:
                    st.metric("Draft Chunks", len(draft_docs))

                if overview_sync and overview_sync_component == current_team_component:
                    if overview_sync.get("success"):
                        st.caption(
                            f"Last sync: {overview_sync.get('last_run', 'N/A')} | Imported: {overview_sync.get('imported', 0)} | Team scope: {overview_sync.get('component', 'N/A') or 'N/A'}"
                        )
                    else:
                        st.caption(
                            f"Last sync failed: {overview_sync.get('last_run', 'N/A')} | Error: {overview_sync.get('error', 'Unknown')}"
                        )
                else:
                    st.caption(f"No sync history yet for team scope: {team_name}")

                st.markdown("#### Last Updated")
                lu1, lu2 = st.columns(2)
                with lu1:
                    st.caption(f"Team KB (overall): {team_kb_last_updated}")
                    st.caption(f"Product KB: {product_last_updated}")
                with lu2:
                    st.caption(f"Team Process KB: {process_last_updated}")
                    st.caption(f"Testcase KB: {testcase_last_updated}")

                # --- Retrieval Diagnostics ---
                with st.expander("Retrieval Diagnostics", expanded=False):
                    st.caption(
                        "Test what chunks the LLM would receive for a query. "
                        "High similarity (> 0.7) = good match. Low = KB may need better content."
                    )
                    diag_query = st.text_input(
                        "Enter a test query",
                        placeholder="e.g. how do we handle regression testing?",
                        key="kb_diag_query",
                    )
                    diag_category = st.selectbox(
                        "Filter by category (optional)",
                        options=["all", "process_playbook", "api_spec", "architecture", "business_rule", "compliance", "general"],
                        key="kb_diag_category",
                    )
                    diag_limit = st.slider("Max results", min_value=1, max_value=15, value=5, key="kb_diag_limit")
                    if st.button("Run Diagnostics", key="kb_diag_run", type="primary"):
                        if not diag_query.strip():
                            st.warning("Enter a query first.")
                        else:
                            try:
                                diag_results = kb.search_domain(
                                    diag_query.strip(),
                                    limit=diag_limit,
                                    component=team_name,
                                    category=diag_category if diag_category != "all" else None,
                                    min_similarity=0.0,
                                )
                                if not diag_results:
                                    st.warning("No matches found. Try rephrasing or uploading more relevant content.")
                                else:
                                    st.success(f"{len(diag_results)} chunk(s) matched.")
                                    for i, res in enumerate(diag_results, 1):
                                        sim = res.get("similarity", 0.0)
                                        sim_color = "green" if sim >= 0.70 else ("orange" if sim >= 0.55 else "red")
                                        base_src = str(res.get("source", "")).split("#chunk-")[0]
                                        chunk_label = str(res.get("source", ""))
                                        st.markdown(
                                            f"**{i}.** `{base_src}` — "
                                            f"<span style='color:{sim_color}'>similarity: {sim:.3f}</span> "
                                            f"| category: `{res.get('category', 'N/A')}`",
                                            unsafe_allow_html=True,
                                        )
                                        content_preview = str(res.get("content", ""))[:400]
                                        if len(str(res.get("content", ""))) > 400:
                                            content_preview += "..."
                                        st.text_area(
                                            f"Chunk content — {chunk_label}",
                                            value=content_preview,
                                            height=110,
                                            disabled=True,
                                            key=f"kb_diag_res_{i}",
                                        )
                            except Exception as diag_exc:
                                st.error(f"Diagnostics failed: {diag_exc}")

            with domain_tab:
                st.caption("Team Product Knowledge")
                if product_team_docs:
                    source_search = st.text_input("Filter by source", placeholder="auth, openapi, payment...", key="kb_manager_filter_source")
                    category_filter = st.multiselect(
                        "Filter by category",
                        options=sorted({str(item.get("category", "general")) for item in product_team_docs}),
                        key="kb_manager_filter_category",
                    )
                    sort_choice = st.selectbox("Sort by", ["Newest first", "Oldest first", "Source A-Z"], key="kb_manager_sort")

                    docs_df = pd.DataFrame([
                        {
                            "source": item.get("source", ""),
                            "category": item.get("category", "general"),
                            "updated": item.get("created_at", ""),
                            "preview": item.get("content_preview", ""),
                        }
                        for item in product_team_docs
                    ])

                    if source_search:
                        docs_df = docs_df[docs_df["source"].str.contains(source_search, case=False, na=False)]
                    if category_filter:
                        docs_df = docs_df[docs_df["category"].isin(category_filter)]

                    if sort_choice == "Newest first":
                        docs_df = docs_df.sort_values("updated", ascending=False)
                    elif sort_choice == "Oldest first":
                        docs_df = docs_df.sort_values("updated", ascending=True)
                    else:
                        docs_df = docs_df.sort_values("source", ascending=True)

                    st.dataframe(docs_df, use_container_width=True, hide_index=True)

                    # Focused viewer for existing product KB entries.
                    latest_product_by_source: dict[str, dict] = {}
                    for item in product_team_docs:
                        source_name = str(item.get("source", "")).strip()
                        created_at = str(item.get("created_at", "")).strip()
                        if not source_name:
                            continue
                        if source_name not in latest_product_by_source:
                            latest_product_by_source[source_name] = item
                            continue
                        current_latest = str(latest_product_by_source[source_name].get("created_at", "")).strip()
                        if created_at and (not current_latest or created_at > current_latest):
                            latest_product_by_source[source_name] = item

                    product_view_options = ["-- Select source to view --"] + sorted(latest_product_by_source.keys())
                    selected_product_view = st.selectbox(
                        "View existing product entry",
                        options=product_view_options,
                        key="kb_domain_view_source",
                    )

                    if selected_product_view != "-- Select source to view --":
                        selected_product_entry = latest_product_by_source.get(selected_product_view, {})
                        selected_product_content = str(selected_product_entry.get("content_preview", "")).strip()
                        selected_product_updated = str(selected_product_entry.get("created_at", "")).strip() or "N/A"
                        selected_product_category = str(selected_product_entry.get("category", "general")).strip() or "general"

                        st.caption(
                            f"Selected source: {selected_product_view} | Category: {selected_product_category} | Updated: {selected_product_updated}"
                        )
                        product_view_col1, product_view_col2 = st.columns([1, 2])
                        with product_view_col1:
                            st.button(
                                "Back to source list",
                                key="kb_domain_reset_view_source",
                                on_click=_reset_view_state,
                                args=("kb_domain_view_source", "-- Select source to view --", "kb_domain_view_show_full"),
                            )
                        with product_view_col2:
                            show_full_product_content = st.checkbox(
                                "Show full content",
                                key="kb_domain_view_show_full",
                            )

                        if show_full_product_content:
                            st.text_area(
                                "Product content (read-only)",
                                value=selected_product_content,
                                height=360,
                                disabled=True,
                                key="kb_domain_view_content_full",
                            )
                        else:
                            preview_limit = 1200
                            preview_content = selected_product_content
                            if len(preview_content) > preview_limit:
                                preview_content = f"{preview_content[:preview_limit]}\n\n... (truncated, enable 'Show full content' to view all)"
                            st.text_area(
                                "Product content preview (read-only)",
                                value=preview_content,
                                height=240,
                                disabled=True,
                                key="kb_domain_view_content_preview",
                            )
                else:
                    st.info(f"No product KB entries found yet for team '{team_name}'")

                st.divider()
                st.caption("Upload or update product KB")
                domain_default_category = st.selectbox(
                    "Default category",
                    options=["api_spec", "architecture", "business_rule", "compliance", "general"],
                    key="kb_domain_default_category",
                )
                domain_uploaded_docs = st.file_uploader(
                    "Upload product files",
                    type=["txt", "md", "json", "yaml", "yml", "pdf", "docx", "pptx", "csv", "xlsx", "xls", "xml"],
                    accept_multiple_files=True,
                    key="kb_domain_upload_files",
                )
                if st.button("Upload Product KB", key="kb_domain_upload_btn", type="primary"):
                    if not domain_uploaded_docs:
                        st.warning("Please upload at least one product file")
                    else:
                        destination = team_name
                        uploaded_count = 0
                        for uploaded in domain_uploaded_docs:
                            try:
                                text_content = extract_text_from_uploaded_file(uploaded).strip()
                                if not text_content:
                                    continue
                                # Keep one latest document per source in live team scope.
                                kb.delete_domain_docs_by_source_prefix(destination, uploaded.name)
                                kb.add_domain_doc(
                                    content=text_content,
                                    category=domain_default_category,
                                    component=destination,
                                    source=uploaded.name,
                                )
                                uploaded_count += 1
                            except Exception as exc:
                                st.error(f"{uploaded.name}: {exc}")
                        if uploaded_count:
                            st.success(f"Uploaded {uploaded_count} domain file(s) to {destination}")
                            st.rerun()

                with st.expander("Manage Product KB Entries", expanded=False):
                    if product_team_docs:
                        product_options = [
                            f"{item.get('id', '')} | {item.get('source', 'unknown')}"
                            for item in product_team_docs
                        ]
                        selected_product_entries = st.multiselect(
                            "Select product entries",
                            options=product_options,
                            key="kb_manager_delete_product_selected",
                        )
                        confirm_delete_product = st.checkbox(
                            "I understand this will permanently delete selected product entries",
                            key="kb_manager_delete_product_confirm",
                        )
                        if st.button("Delete Selected Product Entries", key="kb_manager_delete_product_btn", type="secondary"):
                            if not selected_product_entries:
                                st.warning("Select at least one product entry to delete")
                            elif not confirm_delete_product:
                                st.warning("Please confirm deletion")
                            else:
                                ids = [item.split(" | ", 1)[0].strip() for item in selected_product_entries]
                                deleted_total = kb.delete_domain_docs_by_ids(ids)
                                st.success(f"Deleted {deleted_total} product entry(ies)")
                                st.rerun()
                    else:
                        st.caption("No team product entries available for deletion")

            with process_tab:
                st.caption("Team Process Playbooks")
                process_entries = _safe_get_team_process_docs(kb, team_name, limit=500)
                if process_entries:
                    # --- Grouped source summary with chunk count ---
                    # A single upload becomes multiple chunks; group them by base source name.
                    _proc_base_source = lambda s: str(s or "").split("#chunk-")[0].strip()
                    proc_source_groups: dict[str, list] = {}
                    for item in process_entries:
                        base = _proc_base_source(item.get("source", ""))
                        proc_source_groups.setdefault(base, []).append(item)

                    proc_grouped_rows = []
                    for base_src, chunks_list in sorted(proc_source_groups.items()):
                        latest_chunk = max(chunks_list, key=lambda x: str(x.get("created_at", "")))
                        proc_grouped_rows.append({
                            "source": base_src,
                            "chunks stored": len(chunks_list),
                            "updated": latest_chunk.get("created_at", ""),
                        })

                    proc_grouped_df = pd.DataFrame(proc_grouped_rows).sort_values("updated", ascending=False)

                    process_search = st.text_input(
                        "Filter process source",
                        placeholder="team_process, onboarding, playbook...",
                        key="kb_manager_filter_process_source",
                    )
                    if process_search:
                        proc_grouped_df = proc_grouped_df[
                            proc_grouped_df["source"].str.contains(process_search, case=False, na=False)
                        ]

                    st.dataframe(proc_grouped_df, use_container_width=True, hide_index=True)

                    # --- Full source reconstruction viewer ---
                    source_view_options = ["-- Select source to view --"] + sorted(proc_source_groups.keys())
                    selected_view_source = st.selectbox(
                        "View / reconstruct full playbook",
                        options=source_view_options,
                        key="kb_process_view_source",
                    )

                    if selected_view_source != "-- Select source to view --":
                        source_chunks = proc_source_groups.get(selected_view_source, [])
                        # Sort chunks in order: chunk-1, chunk-2 ... using source suffix
                        def _chunk_order(c):
                            src = str(c.get("source", ""))
                            if "#chunk-" in src:
                                try:
                                    return int(src.rsplit("#chunk-", 1)[-1])
                                except ValueError:
                                    pass
                            return 0
                        source_chunks_sorted = sorted(source_chunks, key=_chunk_order)
                        reconstructed = "\n\n".join(
                            str(c.get("content", "")).strip() for c in source_chunks_sorted if c.get("content", "").strip()
                        )
                        selected_view_updated = max((str(c.get("created_at", "")) for c in source_chunks_sorted), default="N/A")

                        st.caption(
                            f"Source: {selected_view_source} | Chunks: {len(source_chunks_sorted)} | "
                            f"Total chars: {len(reconstructed):,} | Updated: {selected_view_updated}"
                        )
                        process_view_col1, process_view_col2, process_view_col3 = st.columns([1, 1, 2])
                        with process_view_col1:
                            st.button(
                                "Back to source list",
                                key="kb_process_reset_view_source",
                                on_click=_reset_view_state,
                                args=("kb_process_view_source", "-- Select source to view --", "kb_process_view_show_full"),
                            )
                        with process_view_col2:
                            if st.button("Edit this playbook", key="kb_process_edit_viewed_source"):
                                st.session_state["kb_process_source_name"] = selected_view_source
                                st.session_state["kb_process_content_text"] = reconstructed
                                st.session_state["kb_process_existing_source"] = selected_view_source
                        with process_view_col3:
                            show_full_process_content = st.checkbox(
                                "Show full content",
                                key="kb_process_view_show_full",
                            )

                        if show_full_process_content:
                            st.text_area(
                                "Full reconstructed playbook (read-only)",
                                value=reconstructed,
                                height=460,
                                disabled=True,
                                key="kb_process_view_content_full",
                            )
                        else:
                            preview_limit = 1200
                            preview_content = reconstructed
                            if len(preview_content) > preview_limit:
                                preview_content = f"{preview_content[:preview_limit]}\n\n... ({len(reconstructed):,} chars total — enable 'Show full content' to view all)"
                            st.text_area(
                                "Playbook content preview (read-only)",
                                value=preview_content,
                                height=260,
                                disabled=True,
                                key="kb_process_view_content_preview",
                            )
                else:
                    st.caption("No Team Process playbook found for this team yet.")

                st.divider()
                st.caption("Add or update Team Process Playbook")
                if process_entries:
                    process_source_options = sorted({str(item.get("source", "")).strip() for item in process_entries if str(item.get("source", "")).strip()})
                    selected_process_source = st.selectbox(
                        "Existing playbook source",
                        options=["-- Select source to edit --"] + process_source_options,
                        key="kb_process_existing_source",
                    )
                    if st.button("Load selected source", key="kb_process_load_source"):
                        if selected_process_source == "-- Select source to edit --":
                            st.warning("Select an existing source first")
                        else:
                            selected_entry = next((item for item in process_entries if str(item.get("source", "")).strip() == selected_process_source), None)
                            if selected_entry:
                                st.session_state["kb_process_source_name"] = selected_process_source
                                st.session_state["kb_process_content_text"] = str(selected_entry.get("content", ""))
                                st.rerun()

                process_source = st.text_input(
                    "Playbook source name",
                    value="TEAM_PROCESS_PLAYBOOK.md",
                    key="kb_process_source_name",
                ).strip()
                process_content = st.text_area(
                    "Process content",
                    height=260,
                    placeholder="Paste or write your team process playbook content...",
                    key="kb_process_content_text",
                )
                if st.button("Save Team Process KB", key="kb_process_save_btn", type="primary"):
                    if not process_source:
                        st.warning("Playbook source name is required")
                    elif not process_content.strip():
                        st.warning("Process content cannot be empty")
                    else:
                        destination = team_name
                        try:
                            # Keep one latest playbook per source in live team scope.
                            kb.delete_domain_docs_by_source_prefix(destination, process_source)
                            kb.add_domain_doc(
                                content=process_content.strip(),
                                category="process_playbook",
                                component=destination,
                                source=process_source,
                            )
                            # Clear editor state after save for cleaner UX.
                            st.session_state["kb_process_source_name"] = "TEAM_PROCESS_PLAYBOOK.md"
                            st.session_state["kb_process_content_text"] = ""
                            if "kb_process_existing_source" in st.session_state:
                                st.session_state["kb_process_existing_source"] = "-- Select source to edit --"
                            st.success(f"Saved team process playbook to {destination}")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Failed to save team process KB: {exc}")

                with st.expander("Delete Team Process Playbooks", expanded=False):
                    if process_entries:
                        process_delete_options = [
                            f"{item.get('id', '')} | {item.get('source', 'unknown')}"
                            for item in process_entries
                        ]
                        selected_process_entries = st.multiselect(
                            "Select process playbooks",
                            options=process_delete_options,
                            key="kb_manager_delete_process_selected",
                        )
                        confirm_delete_process = st.checkbox(
                            "I understand this will permanently delete selected process playbooks",
                            key="kb_manager_delete_process_confirm",
                        )
                        if st.button("Delete Selected Process Playbooks", key="kb_manager_delete_process_btn", type="secondary"):
                            if not selected_process_entries:
                                st.warning("Select at least one process playbook to delete")
                            elif not confirm_delete_process:
                                st.warning("Please confirm deletion")
                            else:
                                ids = [item.split(" | ", 1)[0].strip() for item in selected_process_entries]
                                deleted_total = kb.delete_domain_docs_by_ids(ids)
                                st.success(f"Deleted {deleted_total} process playbook(s)")
                                st.rerun()
                    else:
                        st.caption("No team process playbooks available for deletion")

            with tests_tab:
                st.caption("Team Existing Testcase KB")
                if team_tests:
                    def extract_expected_result(content):
                        """Extract expected result from content field for display."""
                        content_str = str(content).strip() if content else ""
                        if "Expected Result:" in content_str:
                            lines = content_str.split('\n')
                            for i, line in enumerate(lines):
                                if "Expected Result:" in line:
                                    result = '\n'.join(lines[i:]).replace("Expected Result:", "").strip()
                                    return result[:150] + "..." if len(result) > 150 else result
                        return ""
                    
                    tests_df = pd.DataFrame([
                        {
                            "id": test.get("id", ""),
                            "title": test.get("title", ""),
                            "expected_result": extract_expected_result(test.get("content", "")),
                            "test_type": test.get("test_type", ""),
                            "automation_status": test.get("automation_status", ""),
                            "created_at": test.get("created_at", ""),
                        }
                        for test in team_tests
                    ]).sort_values("created_at", ascending=False)
                    
                    # Display without created_at column
                    st.dataframe(tests_df.drop(columns=["created_at"]), use_container_width=True, hide_index=True)

                    # Focused viewer for existing testcase entries.
                    testcase_lookup: dict[str, dict] = {}
                    testcase_view_options = ["-- Select testcase to view --"]
                    for test in team_tests:
                        test_id = str(test.get("id", "")).strip()
                        test_title = str(test.get("title", "")).strip() or "Untitled"
                        if not test_id:
                            continue
                        label = f"{test_title} | {test_id}"
                        testcase_lookup[label] = test
                        testcase_view_options.append(label)

                    selected_testcase_view = st.selectbox(
                        "View existing testcase",
                        options=testcase_view_options,
                        key="kb_test_view_item",
                    )

                    if selected_testcase_view != "-- Select testcase to view --":
                        selected_testcase = testcase_lookup.get(selected_testcase_view, {})
                        test_title = str(selected_testcase.get("title", "")).strip() or "N/A"
                        test_type = str(selected_testcase.get("test_type", "")).strip() or "N/A"
                        test_status = str(selected_testcase.get("automation_status", "")).strip() or "N/A"
                        test_updated = str(selected_testcase.get("created_at", "")).strip() or "N/A"
                        test_content = str(selected_testcase.get("content", "")).strip()

                        st.caption(
                            f"Title: {test_title} | Type: {test_type} | Automation: {test_status} | Updated: {test_updated}"
                        )
                        testcase_view_col1, testcase_view_col2 = st.columns([1, 2])
                        with testcase_view_col1:
                            st.button(
                                "Back to testcase list",
                                key="kb_test_reset_view_item",
                                on_click=_reset_view_state,
                                args=("kb_test_view_item", "-- Select testcase to view --", "kb_test_view_show_full"),
                            )
                        with testcase_view_col2:
                            show_full_testcase_content = st.checkbox(
                                "Show full content",
                                key="kb_test_view_show_full",
                            )

                        if show_full_testcase_content:
                            st.text_area(
                                "Testcase content (read-only)",
                                value=test_content,
                                height=360,
                                disabled=True,
                                key="kb_test_view_content_full",
                            )
                        else:
                            preview_limit = 1200
                            preview_content = test_content
                            if len(preview_content) > preview_limit:
                                preview_content = f"{preview_content[:preview_limit]}\n\n... (truncated, enable 'Show full content' to view all)"
                            st.text_area(
                                "Testcase content preview (read-only)",
                                value=preview_content,
                                height=240,
                                disabled=True,
                                key="kb_test_view_content_preview",
                            )
                else:
                                        st.markdown(
                                                f"""
                                                <div style='padding: 0.7rem 0.85rem; border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; background: rgba(255,255,255,0.02);'>
                                                    <div style='font-weight: 600; color: #e6e6e6; margin-bottom: 0.2rem;'>No testcase KB entries yet</div>
                                                    <div style='font-size: 0.92rem; color: #b8b8b8;'>Team: {team_name}. Add testcase entries via Sync Testcase KB or import baseline cases.</div>
                                                </div>
                                                """,
                                                unsafe_allow_html=True,
                                        )

                with st.expander("Sync Testcase KB", expanded=False):
                    st.caption("Sync existing test cases from Google Sheets into team testcase KB")

                    # Keep the sync target aligned with the currently selected team.
                    last_sync_team = st.session_state.get("sync_component_last_team", "")
                    if team_name and last_sync_team != team_name:
                        st.session_state["sync_component"] = team_name
                        st.session_state["sync_component_last_team"] = team_name

                    sync_sheet_url = st.text_input(
                        "Spreadsheet URL",
                        value=st.session_state.get("sync_sheet_url", ""),
                        key="sync_sheet_url",
                        placeholder="https://docs.google.com/spreadsheets/d/...",
                    )
                    sync_worksheet = st.text_input(
                        "Worksheet (optional)",
                        value=st.session_state.get("sync_worksheet", "Sheet1"),
                        key="sync_worksheet",
                    )
                    sync_component = st.text_input(
                        "Default Component/Team",
                        value=team_name,
                        key="sync_component",
                    )
                    daily_hour = st.number_input(
                        "Daily sync hour (0-23)",
                        min_value=0,
                        max_value=23,
                        value=int(st.session_state.get("sync_daily_hour", 2)),
                        step=1,
                        key="sync_daily_hour",
                    )

                    daemon_info = get_daily_sync_info()
                    status = load_sync_status()
                    status_component = str(status.get("component", "") or "").strip().lower()
                    selected_component = (sync_component or team_name).strip().lower()

                    sync_col1, sync_col2, sync_col3 = st.columns(3)
                    with sync_col1:
                        if st.button("Sync Now", key="sync_now", type="primary"):
                            if not sync_sheet_url.strip():
                                st.error("Enter a Google Sheets URL first")
                            else:
                                effective_component = sync_component.strip() or team_name
                                try:
                                    result = sync_now(sync_sheet_url.strip(), sync_worksheet.strip(), effective_component)
                                    st.success(f"Sync completed. Imported {result.get('imported', 0)} testcase(s).")
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Sync failed: {exc}")
                    with sync_col2:
                        if st.button("Start Daily Sync", key="start_daily_sync", disabled=daemon_info.get("running", False)):
                            if not sync_sheet_url.strip():
                                st.error("Enter a Google Sheets URL first")
                            else:
                                effective_component = sync_component.strip() or team_name
                                try:
                                    info = start_daily_sync(
                                        sync_sheet_url.strip(),
                                        sync_worksheet.strip(),
                                        effective_component,
                                        int(daily_hour),
                                    )
                                    st.success(f"Daily sync started (pid: {info.get('pid')})")
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Could not start daily sync: {exc}")
                    with sync_col3:
                        if st.button("Stop Daily Sync", key="stop_daily_sync", disabled=not daemon_info.get("running", False)):
                            info = stop_daily_sync()
                            if info.get("running", False):
                                st.warning("Daily sync still running")
                            else:
                                st.success("Daily sync stopped")
                            st.rerun()

                    daemon_info = get_daily_sync_info()
                    if daemon_info.get("running", False):
                        st.caption(
                            f"Daily sync running (pid: {daemon_info.get('pid')}) at {daemon_info.get('daily_hour'):02d}:00 | "
                            f"Log: {daemon_info.get('log_file')}"
                        )
                    else:
                        st.caption("Daily sync is not running")

                    if status and status_component == selected_component:
                        if status.get("success"):
                            st.caption(
                                f"Last sync: {status.get('last_run', 'N/A')} | Imported: {status.get('imported', 0)} | Team scope: {status.get('component', 'N/A') or 'N/A'}"
                            )
                        else:
                            st.caption(
                                f"Last sync failed: {status.get('last_run', 'N/A')} | Error: {status.get('error', 'Unknown')}"
                            )
                    else:
                        st.caption(f"No sync status yet for selected scope: {sync_component or team_name}")

                with st.expander("Delete KB Entries", expanded=False):
                    if team_tests:
                        testcase_options = [
                            f"{test.get('id', '')} | {test.get('title', '')}"
                            for test in team_tests
                        ]
                        selected_testcase_entries = st.multiselect(
                            "Select testcase entries",
                            options=testcase_options,
                            key="kb_manager_delete_test_selected",
                        )
                        confirm_delete_test = st.checkbox(
                            "I understand this will permanently delete selected testcase entries",
                            key="kb_manager_delete_test_confirm",
                        )
                        if st.button("Delete Selected Testcase Entries", key="kb_manager_delete_test_btn", type="secondary"):
                            if not selected_testcase_entries:
                                st.warning("Select at least one testcase entry to delete")
                            elif not confirm_delete_test:
                                st.warning("Please confirm deletion")
                            else:
                                ids = [item.split(" | ", 1)[0].strip() for item in selected_testcase_entries]
                                deleted = kb.delete_test_cases_by_ids(ids)
                                st.success(f"Deleted {deleted} testcase entry(ies)")
                                st.rerun()
                    else:
                        st.caption("No team testcase entries available for deletion")
        else:
            st.info("Select or create a team first")

    if show_workflow and workflow_step == "2) Upload New Knowledge":
        st.subheader("Step 2: Upload New Knowledge")
        st.caption("Tip: Add or update Team Process Playbook first, then upload supporting docs.")
        upload_mode = st.radio(
            "When source already exists",
            ["Append", "Replace same source"],
            horizontal=True,
            key="kb_manager_upload_mode",
        )
        publish_mode = st.radio(
            "Destination",
            ["Publish directly", "Save as draft"],
            horizontal=True,
            key="kb_manager_publish_mode",
        )

        uploaded_docs = st.file_uploader(
            "Upload files",
            type=["txt", "md", "json", "yaml", "yml", "pdf", "docx", "pptx", "csv", "xlsx", "xls", "xml"],
            accept_multiple_files=True,
            key="kb_manager_upload_files",
        )

        with st.expander("Quick Add: Team Process Playbook", expanded=False):
            st.caption("Use this when you want to add/update team testing process without preparing a file.")

            playbook_source = st.text_input(
                "Playbook source name",
                value="TEAM_PROCESS_PLAYBOOK.md",
                key="kb_manager_process_playbook_source",
                help="Source label shown in retrieval and plan references",
            ).strip()

            playbook_template = st.text_area(
                "Team process content",
                value=(
                    "## Manual Testing Process\n"
                    "Objective:\n"
                    "Duration:\n"
                    "Steps:\n"
                    "Entry Criteria:\n"
                    "Exit Criteria:\n"
                    "Artifacts and Links:\n"
                    "Owner:\n\n"
                    "## CI/CD Testing Process\n"
                    "Objective:\n"
                    "Duration:\n"
                    "Steps:\n"
                    "Entry Criteria:\n"
                    "Exit Criteria:\n"
                    "Artifacts and Links:\n"
                    "Owner:\n\n"
                    "## Automated Testing Process\n"
                    "Objective:\n"
                    "Duration:\n"
                    "Steps:\n"
                    "Entry Criteria:\n"
                    "Exit Criteria:\n"
                    "Artifacts and Links:\n"
                    "Owner:\n\n"
                    "## Automation Status\n"
                    "Repo Link:\n"
                    "Jira Story:\n"
                    "Scenarios Automated:\n"
                    "Done vs Pending:\n"
                    "Roadmap:\n"
                    "Sample Report Link:\n"
                ),
                height=360,
                key="kb_manager_process_playbook_content",
            )

            save_playbook_clicked = st.button(
                "Save Team Process Playbook",
                key="kb_manager_save_process_playbook",
                type="secondary",
            )

            if save_playbook_clicked:
                if not team_name:
                    st.error("Please select or create a team name first")
                elif not playbook_source:
                    st.error("Playbook source name is required")
                elif not playbook_template.strip():
                    st.error("Team process content cannot be empty")
                else:
                    destination = team_name if publish_mode == "Publish directly" else f"{team_name}__draft"
                    try:
                        if upload_mode == "Replace same source":
                            kb.delete_domain_docs_by_source_prefix(destination, playbook_source)

                        kb.add_domain_doc(
                            content=playbook_template.strip(),
                            category="process_playbook",
                            component=destination,
                            source=playbook_source,
                        )
                        st.success(f"Team process playbook saved to {destination}")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Failed to save playbook: {exc}")

        preview_editor = None
        if uploaded_docs:
            existing_sources = {
                str(item.get("source", "")).split("#chunk", 1)[0]
                for item in team_docs
            }

            preview_rows = []
            for index, uploaded in enumerate(uploaded_docs):
                text_content = extract_text_from_uploaded_file(uploaded)
                path_lower = uploaded.name.lower()
                inferred = "general"
                if any(token in path_lower for token in ("openapi", "swagger", "graphql", "api")):
                    inferred = "api_spec"
                elif any(token in path_lower for token in ("architecture", "design", "adr", "infra")):
                    inferred = "architecture"
                elif any(token in path_lower for token in ("prd", "requirement", "business", "workflow", "rule")):
                    inferred = "business_rule"
                elif any(token in path_lower for token in ("compliance", "security", "privacy", "auth")):
                    inferred = "compliance"
                elif any(token in path_lower for token in ("process", "playbook", "testing", "qa", "sdet", "onboarding")):
                    inferred = "process_playbook"

                preview_rows.append({
                    "row_id": index,
                    "file": uploaded.name,
                    "size_kb": round(len(uploaded.getvalue()) / 1024.0, 1),
                    "category": inferred,
                    "estimated_chunks": kb.estimate_chunk_count(text_content),
                    "duplicate_source": uploaded.name in existing_sources,
                })

            preview_df = pd.DataFrame(preview_rows)
            preview_editor = st.data_editor(
                preview_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "category": st.column_config.SelectboxColumn("category", options=category_options, required=True),
                },
                disabled=["row_id", "file", "size_kb", "estimated_chunks", "duplicate_source"],
                key="kb_manager_preview_editor",
            )

            duplicate_count = int(preview_df["duplicate_source"].sum())
            if duplicate_count > 0 and upload_mode == "Append":
                st.warning(f"{duplicate_count} file(s) have duplicate sources. Replace mode is recommended.")

        if st.button("Index Files", key="kb_manager_index_files"):
            if not team_name:
                st.error("Please select or enter a team name")
            elif not uploaded_docs:
                st.error("Please upload at least one file")
            elif preview_editor is None:
                st.error("Upload preview is not ready")
            else:
                destination = team_name if publish_mode == "Publish directly" else f"{team_name}__draft"
                uploaded_count = 0
                skipped_count = 0
                replaced_chunks = 0
                total_chunks = 0
                errors = []

                category_map = {str(row["file"]): str(row["category"]) for _, row in preview_editor.iterrows()}

                for uploaded in uploaded_docs:
                    try:
                        text_content = extract_text_from_uploaded_file(uploaded).strip()
                        if not text_content:
                            skipped_count += 1
                            errors.append(f"{uploaded.name}: empty content")
                            continue

                        category = category_map.get(uploaded.name, "general")
                        if category not in category_options:
                            skipped_count += 1
                            errors.append(f"{uploaded.name}: invalid category '{category}'")
                            continue

                        if upload_mode == "Replace same source":
                            replaced_chunks += kb.delete_domain_docs_by_source_prefix(destination, uploaded.name)

                        total_chunks += kb.estimate_chunk_count(text_content)
                        kb.add_domain_doc(
                            content=text_content,
                            category=category,
                            component=destination,
                            source=uploaded.name,
                        )
                        uploaded_count += 1
                    except Exception as exc:
                        skipped_count += 1
                        errors.append(f"{uploaded.name}: {exc}")

                st.session_state.kb_import_summary = {
                    "team": team_name,
                    "destination": destination,
                    "uploaded": uploaded_count,
                    "skipped": skipped_count,
                    "replaced_chunks": replaced_chunks,
                    "chunks": total_chunks,
                    "errors": errors,
                }
                st.rerun()

        with st.expander("Advanced: Bulk Import Repository Knowledge"):
            default_repo_kb = str(Path("knowledge_base"))
            repo_kb_path = st.text_input(
                "Repository Knowledge Folder",
                value=default_repo_kb,
                help="Imports .md/.txt/.json/.yaml files and auto-categorizes them",
                key="kb_manager_repo_path",
            )
            if st.button("Auto-import Repository Knowledge", key="kb_manager_auto_import_repo"):
                with st.spinner("Importing repository knowledge..."):
                    try:
                        imported = kb.import_documents_from_repository(repo_kb_path)
                        st.success(f"Imported {imported} domain document chunks")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Import failed: {exc}")

    if show_workflow and workflow_step == "3) Confirm and Publish":
        st.subheader("Step 3: Confirm and Publish")
        summary = st.session_state.get("kb_import_summary")
        if summary:
            st.success(
                f"Indexed {summary.get('uploaded', 0)} file(s), generated about {summary.get('chunks', 0)} chunks, "
                f"skipped {summary.get('skipped', 0)} file(s)."
            )
            st.caption(f"Replaced chunks: {summary.get('replaced_chunks', 0)}")
            if summary.get("errors"):
                with st.expander("Upload issues"):
                    for item in summary.get("errors", []):
                        st.write(f"- {item}")
        else:
            st.info("No recent upload summary yet")

        if team_name and draft_docs:
            publish_behavior = st.radio(
                "Draft publish behavior",
                ["Merge draft with live", "Replace live with draft"],
                horizontal=True,
                key="kb_manager_publish_behavior",
            )
            if st.button("Publish Draft", key="kb_manager_publish_draft"):
                try:
                    result = kb.publish_team_draft(
                        team_name,
                        replace_team=(publish_behavior == "Replace live with draft"),
                    )
                    st.success(
                        f"Published {result.get('published', 0)} chunk(s). "
                        f"Replaced {result.get('replaced', 0)} live chunk(s)."
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Publish failed: {exc}")
        elif team_name:
            st.info("No draft documents pending for this team")

    if st.button("Back to Tools", key="kb_manager_back_bottom"):
        st.session_state.manage_kb = False
        st.rerun()


def render_main_workspace(mode: str):
    """Render the existing tool workspace in the main column."""

    if st.session_state.get('manage_kb'):
        render_kb_manager_workspace()
        return

    # Handle Team Knowledge View
    if st.session_state.get('view_team_knowledge') and st.session_state.selected_team:
        team = st.session_state.selected_team
        st.header(f"{team.replace('_', ' ').title()} Team")

        overview_path = Path(f"knowledge_base/{team}/TEAM_OVERVIEW.md")
        if overview_path.exists():
            st.markdown(overview_path.read_text())
        else:
            st.info("No overview generated yet. Click 'Generate Doc' in sidebar.")

        if st.button("Back to Tools"):
            st.session_state.view_team_knowledge = False
            st.session_state.selected_team = None
            _save_core_app_state_to_disk()
            st.rerun()

        return

    if st.session_state.get('generate_team_doc') and st.session_state.selected_team:
        team = st.session_state.selected_team
        st.header(f"Generate Learning Document: {team.replace('_', ' ').title()}")

        team_path = Path(f"knowledge_base/{team}")
        files = list(team_path.glob("*.*")) if team_path.exists() else []

        st.write(f"Found {len(files)} files in knowledge base")

        if files and st.button("Generate Overview Document", type="primary"):
            with st.status("Generating team overview...", expanded=True):
                st.write("Loading team documents...")
                combined_content = ""
                for f in files[:10]:
                    try:
                        content = load_file(str(f))
                        combined_content += f"\n\n--- {f.name} ---\n{content[:5000]}"
                    except Exception:
                        pass

                st.write(f"Loaded {len(combined_content):,} chars")

                st.write("Generating with AI...")
                prompt = f"""Based on the following team documents, generate a comprehensive learning document.

Structure:
1. **Domain Overview** - What domain/area this team works on
2. **Product Summary** - Main products/services
3. **Key Components** - Important technical components
4. **APIs/Integrations** - Key interfaces
5. **Testing Approach** - How they test
6. **Common Issues** - Known problem areas
7. **Glossary** - Domain-specific terms

Documents:
{combined_content[:15000]}

Generate a clear, structured learning document that helps someone new understand this team's work."""

                try:
                    result = call_llm(prompt)
                    overview_path = team_path / "TEAM_OVERVIEW.md"
                    overview_path.write_text(f"# {team.replace('_', ' ').title()} Team Overview\n\n{result}")

                    st.success("Overview generated and saved!")
                    st.markdown(result)

                except OllamaError as e:
                    st.error(f"Generation failed: {e}")

        if st.button("Back to Tools"):
            st.session_state.generate_team_doc = False
            st.session_state.selected_team = None
            _save_core_app_state_to_disk()
            st.rerun()

        return

    st.divider()

    # =============================================================================
    # Test Cases from JIRA
    # =============================================================================

    if mode == "Test Cases":
        st.subheader("Generate Test Cases")
        
        # Show current team context
        current_team = st.session_state.get("current_team")
        if current_team:
            _modern_message(HINTS["team_context_with_kb"].format(team=current_team), "info")
        else:
            _modern_message(HINTS["team_context_missing"], "warning")
        
        # Input
        jira_id = st.text_input(
            "JIRA Ticket ID(s)",
            placeholder="e.g., PROJ-1234 or PROJ-1234, PROJ-5678",
            help="Enter one or multiple JIRA ticket/story/epic IDs (comma, space, or newline separated)",
            disabled=st.session_state.generating,
        )
        
        context = st.text_area(
            "Additional Context (optional)",
            placeholder="Any specific scenarios, edge cases, or requirements to focus on...",
            height=100,
            disabled=st.session_state.generating,
        )
        
        # Generate/Cancel buttons
        col1, col2 = st.columns([3, 1])
        with col1:
            generate_clicked = st.button(
                "Generate Test Cases", 
                type="primary", 
                disabled=not jira_id or st.session_state.generating,
            )
        with col2:
            if st.session_state.generating:
                if st.button("Cancel", type="secondary"):
                    st.session_state.cancel_requested = True
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    st.rerun()
        
        if generate_clicked:
            # Set generating state and rerun to disable inputs
            st.session_state.generating = True
            st.session_state.cancel_requested = False
            st.session_state.pending_jira_id = jira_id
            st.session_state.pending_context = context
            st.rerun()
        
        # Run generation if in generating state
        if st.session_state.generating and st.session_state.get('pending_jira_id'):
            jira_id = st.session_state.pending_jira_id
            context = st.session_state.get('pending_context', '')
            jira_ids = _extract_jira_keys(jira_id)

            if not jira_ids:
                st.session_state.generating = False
                st.session_state.pending_jira_id = None
                st.error("Enter at least one valid JIRA ticket ID (e.g., PROJ-1234).")
                st.stop()
            
            with st.status("Analyzing & generating...", expanded=True) as status:
                flow_progress = st.progress(0.0)

                # Multi-ticket branch: process each root ticket and merge outputs.
                if len(jira_ids) > 1:
                    if not validate_jira_config():
                        missing_settings = _get_missing_jira_settings()
                        missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
                        st.session_state.generating = False
                        st.session_state.pending_jira_id = None
                        st.error(f"JIRA is not configured. Add {missing_text} to .env and restart the app.")
                        st.stop()

                    st.write(f"**Detected {len(jira_ids)} tickets.** Running generation sequentially and combining results.")

                    combined_sections: list[str] = []
                    combined_parsed: list[dict] = []
                    processed_keys: list[str] = []

                    for idx, current_jira_id in enumerate(jira_ids, start=1):
                        st.write(f"**Ticket {idx}/{len(jira_ids)}:** {current_jira_id}")

                        try:
                            jira_context = fetch_full_context(current_jira_id, include_linked=True, deep=True)
                            ticket = jira_context.get('ticket', {})
                        except Exception as exc:
                            st.warning(f"Skipping {current_jira_id}: {exc}")
                            continue

                        try:
                            from utils.testcase_count_mechanism import calculate_testcase_count
                            from src.core.context_builder import calculate_testcase_distribution

                            comments = jira_context.get('comments', [])
                            attachments = jira_context.get('attachments', [])
                            linked_issues = jira_context.get('linked_issues', [])
                            epic_children = jira_context.get('epic_children', [])
                            subtasks = jira_context.get('subtasks', [])

                            main_comments = len(comments)
                            subtask_comments = sum(len(sub.get('comments', [])) for sub in subtasks)
                            linked_comments = sum(len(link.get('comments', [])) for link in linked_issues)

                            child_comments = 0
                            child_subtasks_count = 0
                            child_subtask_comments = 0
                            for child in epic_children:
                                child_comments += len(child.get('comments', []))
                                child_subs = child.get('subtasks', [])
                                child_subtasks_count += len(child_subs)
                                for sub in child_subs:
                                    child_subtask_comments += len(sub.get('comments', []))

                            total_comments = main_comments + subtask_comments + linked_comments + child_comments + child_subtask_comments

                            story_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'story'])
                            task_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'task'])
                            bug_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'bug'])

                            description = ticket.get('description', '')
                            acceptance_criteria = ticket.get('acceptance_criteria', '')

                            count_result = calculate_testcase_count(
                                story_count=story_count,
                                task_count=task_count,
                                bug_count=bug_count,
                                subtask_count=len(subtasks),
                                linked_issues_count=len(linked_issues),
                                comment_count=total_comments,
                                description_length=len(description),
                                acceptance_criteria_length=len(acceptance_criteria),
                            )
                            estimated_tests = count_result["total"]
                            test_distribution = calculate_testcase_distribution(estimated_tests)

                            domain_knowledge = []
                            existing_tests = []
                            current_team = st.session_state.get("current_team")
                            if current_team:
                                try:
                                    kb = get_kb()
                                    domain_docs = kb.get_domain_docs_summary(component=current_team, limit=10)
                                    domain_knowledge = [
                                        {
                                            "title": doc.get("metadata", {}).get("source", "Unknown"),
                                            "content": doc.get("content", ""),
                                            "category": doc.get("metadata", {}).get("category", "general")
                                        }
                                        for doc in domain_docs[:5]
                                    ]
                                    existing_tests = kb.get_tests_for_component(current_team)[:10]
                                except Exception:
                                    domain_knowledge = []
                                    existing_tests = []

                            system, user = build_testcase_prompt(
                                jira_context=jira_context,
                                additional_context=context,
                                domain_knowledge=domain_knowledge,
                                existing_tests=existing_tests,
                                estimated_tests=estimated_tests,
                            )
                            prompt = build_combined_prompt(system, user)

                            st.caption(
                                f"Generating for {ticket.get('key', current_jira_id)} "
                                f"(~{estimated_tests} cases: "
                                f"{test_distribution['positive']} positive, "
                                f"{test_distribution['negative']} negative, "
                                f"{test_distribution['edge_case']} edge case)"
                            )

                            chunks = []
                            for chunk in call_llm_stream(prompt, temperature=0.6):
                                chunks.append(chunk)

                            single_result = ''.join(chunks).strip()
                            if not single_result:
                                st.warning(f"No model output for {current_jira_id}; skipped.")
                                continue

                            single_parsed = parse_test_cases_from_content(single_result)
                            if not single_parsed:
                                st.warning(f"Could not parse test cases for {current_jira_id}; skipped.")
                                continue

                            combined_sections.append(
                                f"## {ticket.get('key', current_jira_id)} - {ticket.get('summary', 'No summary')}\n\n{single_result}"
                            )
                            combined_parsed.extend(single_parsed)
                            processed_keys.append(ticket.get('key', current_jira_id))
                        except Exception as exc:
                            st.warning(f"Generation failed for {current_jira_id}: {exc}")
                            continue
                        finally:
                            flow_progress.progress(0.05 + (idx / max(len(jira_ids), 1)) * 0.9)

                    if not combined_parsed:
                        st.session_state.generating = False
                        st.session_state.pending_jira_id = None
                        st.error("Generation failed for all provided tickets. Please verify IDs and retry.")
                        st.stop()

                    from utils.exporter import get_testcase_distribution
                    distribution = get_testcase_distribution(combined_parsed)
                    dist_breakdown = []
                    for test_type, count in distribution.items():
                        if count > 0:
                            dist_breakdown.append(f"{count} {test_type}")
                    dist_text = ", ".join(dist_breakdown) if dist_breakdown else "unknown types"

                    combined_result = "\n\n---\n\n".join(combined_sections)

                    st.success(
                        f"✓ Generated **{len(combined_parsed)}** test cases across "
                        f"**{len(processed_keys)}** tickets: {dist_text}"
                    )

                    st.session_state.result = combined_result
                    st.session_state.mode = 'test_cases'
                    st.session_state.ticket_id = ', '.join(processed_keys or jira_ids)
                    st.session_state.test_cases = combined_parsed
                    st.session_state.ticket_info = {
                        "key": "MULTI",
                        "summary": f"Combined generation for {len(processed_keys or jira_ids)} tickets",
                    }
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    _save_core_app_state_to_disk()
                    flow_progress.progress(1.0)
                    status.update(
                        label=(
                            f"Complete: {len(combined_parsed)} test cases generated "
                            f"from {len(processed_keys or jira_ids)} tickets"
                        ),
                        state="complete"
                    )
                    st.rerun()

                jira_id = jira_ids[0]
                
                # Step 1: Fetch JIRA
                st.write("**Step 1/4:** Fetching JIRA ticket...")
                try:
                    if not validate_jira_config():
                        missing_settings = _get_missing_jira_settings()
                        missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
                        st.session_state.generating = False
                        st.session_state.pending_jira_id = None
                        st.error(f"JIRA is not configured. Add {missing_text} to .env and restart the app.")
                        st.stop()

                    fetch_updates = st.empty()
                    fetch_lines = []

                    def _push_fetch_update(message: str):
                        fetch_lines.append(f"- {message}")
                        # Keep last updates visible without growing unbounded.
                        fetch_updates.markdown("\n".join(fetch_lines[-12:]))

                    jira_context = None
                    ticket = None

                    for data_type, data in fetch_full_context_streaming(jira_id, include_linked=True, deep=True):
                        if data_type == 'ticket':
                            ticket = data
                            _push_fetch_update(f"Main ticket loaded: {ticket.get('key', jira_id)} ({ticket.get('issue_type', 'Unknown')})")
                            flow_progress.progress(0.10)
                        elif data_type == 'comments':
                            _push_fetch_update(f"Main ticket comments loaded: {len(data)}")
                            flow_progress.progress(0.13)
                        elif data_type == 'attachments':
                            _push_fetch_update(f"Attachments scanned: {len(data)}")
                            flow_progress.progress(0.16)
                        elif data_type == 'subtasks':
                            _push_fetch_update(f"Subtasks fetched: {len(data)}")
                            flow_progress.progress(0.19)
                        elif data_type == 'linked_issues':
                            _push_fetch_update(f"Linked issues fetched: {len(data)}")
                            flow_progress.progress(0.22)
                        elif data_type == 'epic_children':
                            _push_fetch_update(f"Epic children fetched: {len(data)}")
                            flow_progress.progress(0.24)
                        elif data_type == 'progress':
                            _push_fetch_update(str(data))
                        elif data_type == 'complete':
                            jira_context = data

                    if not jira_context:
                        raise JiraError("JIRA context fetch returned no data")

                    ticket = jira_context['ticket']
                    flow_progress.progress(0.25)
                except Exception as e:
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    error_msg = str(e)
                    if "not found" in error_msg.lower() or "404" in error_msg:
                        st.error(f"Ticket '{jira_id}' not found. Check the ticket ID.")
                    elif "credentials" in error_msg.lower() or "401" in error_msg:
                        st.error("JIRA authentication failed. Check your credentials in .env")
                    elif "not configured" in error_msg.lower():
                        missing_settings = _get_missing_jira_settings()
                        missing_text = ', '.join(missing_settings) if missing_settings else 'JIRA settings'
                        st.error(f"JIRA is not configured. Add {missing_text} to .env and restart the app.")
                    elif "connect" in error_msg.lower():
                        st.error(f"Cannot connect to JIRA at '{JIRA_CONFIG.get('base_url', '')}'. Check JIRA_BASE_URL and network access.")
                    else:
                        st.error(f"JIRA Error: {error_msg}")
                    st.stop()
                
                # Step 2: Analyze ticket hierarchy
                st.write("**Step 2/4:** Analyzing ticket hierarchy...")
                
                issue_type = ticket.get('issue_type', 'Story').lower()
                comments = jira_context.get('comments', [])
                attachments = jira_context.get('attachments', [])
                linked_issues = jira_context.get('linked_issues', [])
                epic_children = jira_context.get('epic_children', [])
                subtasks = jira_context.get('subtasks', [])
                
                # Count details
                main_comments = len(comments)
                subtask_comments = sum(len(sub.get('comments', [])) for sub in subtasks)
                linked_comments = sum(len(link.get('comments', [])) for link in linked_issues)
                
                child_comments = 0
                child_subtasks_count = 0
                child_subtask_comments = 0
                children_with_subtasks = 0
                stories_with_subtasks = 0
                for child in epic_children:
                    child_comments += len(child.get('comments', []))
                    child_subs = child.get('subtasks', [])
                    child_subtasks_count += len(child_subs)
                    if child_subs:
                        children_with_subtasks += 1
                        if child.get('issue_type', '').lower() == 'story':
                            stories_with_subtasks += 1
                    for sub in child_subs:
                        child_subtask_comments += len(sub.get('comments', []))
                
                total_comments = main_comments + subtask_comments + linked_comments + child_comments + child_subtask_comments
                total_subtasks = len(subtasks) + child_subtasks_count
                
                # Count images/docs
                image_types = ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg']
                image_count = len([a for a in attachments if any(a.get('filename', '').lower().endswith(ext) for ext in image_types)])
                doc_count = len(attachments) - image_count
                
                # Display clean analysis
                st.write(f"**{ticket['key']}** - {ticket['summary']}")
                st.caption(f"{ticket.get('issue_type', 'Story')} | {ticket.get('priority', 'Medium')} | {ticket.get('status', 'Unknown')}")
                
                st.write("")
                st.write("**Fetched:**")
                
                # Main ticket info
                fetch_details = []
                fetch_details.append(f"Main ticket: {main_comments} comments, {image_count} images, {doc_count} docs")
                
                # Subtasks (for Stories/Tasks)
                if subtasks:
                    fetch_details.append(f"Subtasks: {len(subtasks)} subtasks with {subtask_comments} comments")
                
                # Epic children
                if epic_children:
                    stories = [c for c in epic_children if c.get('issue_type', '').lower() == 'story']
                    tasks = [c for c in epic_children if c.get('issue_type', '').lower() == 'task']
                    bugs = [c for c in epic_children if c.get('issue_type', '').lower() == 'bug']
                    
                    parts = []
                    if stories:
                        parts.append(f"{len(stories)} stories")
                    if tasks:
                        parts.append(f"{len(tasks)} tasks")
                    if bugs:
                        parts.append(f"{len(bugs)} bugs")
                    
                    child_info = ", ".join(parts) if parts else f"{len(epic_children)} items"
                    fetch_details.append(f"Epic children: {child_info} with {child_comments} comments")
                    fetch_details.append(
                        f"Children's subtasks: {child_subtasks_count} subtasks with {child_subtask_comments} comments "
                        f"({children_with_subtasks}/{len(epic_children)} children have subtasks)"
                    )
                    if stories:
                        fetch_details.append(
                            f"Story coverage: analyzed {len(stories)} story items; {stories_with_subtasks} story items include subtasks"
                        )
                
                # Linked issues
                if linked_issues:
                    fetch_details.append(f"Linked issues: {len(linked_issues)} issues with {linked_comments} comments")
                
                for detail in fetch_details:
                    st.write(f"  - {detail}")
                
                st.write("")
                st.write(f"**Total: {total_comments} comments, {total_subtasks} subtasks analyzed**")
                flow_progress.progress(0.5)
                
                # Use robust deterministic testcase count mechanism
                from utils.testcase_count_mechanism import calculate_testcase_count
                
                story_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'story'])
                task_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'task'])
                bug_count = len([c for c in epic_children if c.get('issue_type', '').lower() == 'bug'])
                
                description = ticket.get('description', '')
                acceptance_criteria = ticket.get('acceptance_criteria', '')
                
                # Calculate using deterministic mechanism
                count_result = calculate_testcase_count(
                    story_count=story_count,
                    task_count=task_count,
                    bug_count=bug_count,
                    subtask_count=len(subtasks),
                    linked_issues_count=len(linked_issues),
                    comment_count=total_comments,
                    description_length=len(description),
                    acceptance_criteria_length=len(acceptance_criteria),
                )
                
                estimated_tests = count_result["total"]
                
                # Create legacy estimate_breakdown for display
                estimate_breakdown = {}
                for factor_key, factor_data in count_result["breakdown"].items():
                    factor_name = " ".join(factor_key.split("_")[1:]).title()
                    estimate_breakdown[factor_name] = factor_data["value"]
                
                # Calculate and display distribution  
                from src.core.context_builder import calculate_testcase_distribution
                test_distribution = calculate_testcase_distribution(estimated_tests)
                
                breakdown_display = (
                    f"**{test_distribution['positive']}** positive/functional, "
                    f"**{test_distribution['negative']}** negative, "
                    f"**{test_distribution['edge_case']}** edge case"
                )
                st.write(f"Deep analysis complete. Estimated **{estimated_tests}** test cases: {breakdown_display}")
                
                # Show detailed calculation reasoning
                with st.expander("📊 See testcase count calculation (deterministic)"):
                    st.caption("NOT RANDOM - Based on ticket complexity signals:")
                    for factor_key, factor_data in count_result["breakdown"].items():
                        factor_num = factor_key.split("_")[0]
                        factor_name = " ".join(factor_key.split("_")[1:]).title()
                        st.write(f"**{factor_num}. {factor_name}**: +{factor_data['value']}")
                        st.caption(f"Signal: {factor_data['signal']}")
                        st.caption(f"Reason: {factor_data['reason']}")
                    st.divider()
                    st.write(f"✓ **Total: {estimated_tests}** test cases (range: {count_result['min']}-{count_result['max']})")
                    if count_result["before_clamping"] != estimated_tests:
                        st.caption(f"Note: Calculated as {count_result['before_clamping']}, clamped to {estimated_tests}")
                
                # Step 3: Build prompt
                st.write("**Step 3/4:** Building context...")
                
                # Load team KB context if available
                domain_knowledge = []
                existing_tests = []
                current_team = st.session_state.get("current_team")
                
                if current_team:
                    try:
                        kb = get_kb()
                        # Load domain docs for team context
                        domain_docs = kb.get_domain_docs_summary(component=current_team, limit=10)
                        domain_knowledge = [
                            {
                                "title": doc.get("metadata", {}).get("source", "Unknown"),
                                "content": doc.get("content", ""),
                                "category": doc.get("metadata", {}).get("category", "general")
                            }
                            for doc in domain_docs[:5]  # Top 5 relevant docs
                        ]
                        
                        # Load existing testcases for deduplication
                        existing_tests = kb.get_tests_for_component(current_team)[:10]  # Top 10 for reference
                        
                        _modern_message(f"Loaded {len(domain_knowledge)} domain docs + {len(existing_tests)} existing tests from <code>{current_team}</code>", "info")
                    except Exception as e:
                        _modern_message(f"Could not load team KB context: {str(e)[:50]}", "warning")
                
                # test_distribution already calculated in Step 2 above
                system, user = build_testcase_prompt(
                    jira_context=jira_context,
                    additional_context=context,
                    domain_knowledge=domain_knowledge,
                    existing_tests=existing_tests,
                    estimated_tests=estimated_tests,
                )
                prompt = build_combined_prompt(system, user)
                st.write(f"Context ready ({len(prompt):,} chars)")
                flow_progress.progress(0.75)
                
                # Step 4: Generate with AI
                breakdown_text = (
                    f"{test_distribution['positive']} positive, "
                    f"{test_distribution['negative']} negative, "
                    f"{test_distribution['edge_case']} edge case"
                )
                st.write(f"**Step 4/4:** Generating {estimated_tests} test cases: **{breakdown_text}**")
                st.caption("Streaming results as they are generated...")
                stream_preview = st.empty()
                error_occurred = False
                result = ""
                
                try:
                    chunks = []
                    streamed_chars = 0
                    chunk_count = 0
                    timeout_counter = 0
                    
                    for chunk in call_llm_stream(prompt, temperature=0.6):
                        chunks.append(chunk)
                        streamed_chars += len(chunk)
                        chunk_count += 1
                        live_text = ''.join(chunks)
                        # Render progressively with a trailing cursor to show active generation.
                        stream_preview.markdown(live_text + "\n\n▌")
                        progress_value = 0.8 + min(0.19, streamed_chars / 50000.0)
                        flow_progress.progress(progress_value)
                        timeout_counter = 0  # Reset on each chunk
                    
                    result = ''.join(chunks).strip()
                    
                    if not result:
                        st.warning("Model returned empty response. Attempting fallback...")
                        error_occurred = True
                    elif chunk_count < 5:
                        st.warning(f"Unusually short response ({chunk_count} chunks). Output may be incomplete.")
                    else:
                        stream_preview.markdown(result)
                        
                except OllamaError as e:
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    st.error(f"LLM Streaming Error: {e}")
                    error_occurred = True
                except StopIteration:
                    if chunks:
                        result = ''.join(chunks).strip()
                        logger.info(f"Stream ended normally after {len(chunks)} chunks")
                    else:
                        error_occurred = True
                except Exception as e:
                    logger.error(f"Unexpected streaming error: {e}")
                    st.warning(f"Streaming interrupted: {str(e)[:100]}")
                    error_occurred = True
                    if chunks:
                        result = ''.join(chunks).strip()
                
                # Parse results (with fallback)
                if error_occurred and not result:
                    st.error("Generation failed completely. Please retry or check LLM status.")
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    st.stop()
                
                parsed = parse_test_cases_from_content(result)
                
                if len(parsed) == 0:
                    st.error("No valid test cases could be parsed from output.")
                    st.session_state.generating = False
                    st.session_state.pending_jira_id = None
                    st.stop()
                elif len(parsed) < estimated_tests // 2:
                    st.warning(f"Generated {len(parsed)} test cases (expected ~{estimated_tests}). Output may be partial.")
                
                # Get distribution breakdown
                from utils.exporter import get_testcase_distribution
                distribution = get_testcase_distribution(parsed)
                dist_breakdown = []
                for test_type, count in distribution.items():
                    if count > 0:
                        dist_breakdown.append(f"{count} {test_type}")
                dist_text = ", ".join(dist_breakdown) if dist_breakdown else "unknown types"
                
                st.success(f"✓ Generated **{len(parsed)}** test cases: {dist_text}")
                
                # Save to session
                st.session_state.result = result
                st.session_state.mode = 'test_cases'
                st.session_state.ticket_id = jira_id
                st.session_state.test_cases = parsed
                st.session_state.ticket_info = ticket
                st.session_state.generating = False
                st.session_state.pending_jira_id = None
                _save_core_app_state_to_disk()
                flow_progress.progress(1.0)
                
                status.update(label=f"Complete: {len(parsed)} test cases generated ({dist_text})", state="complete")
            
            st.rerun()
    
    
    # =============================================================================
    # Test Plan from PRD
    # =============================================================================
    
    elif mode == "Test Plan":
        st.subheader("Generate Test Plan")

        current_team = st.session_state.get("current_team")
        team_process_ready = False
        team_process_count = 0
        team_process_sources: list[str] = []
        if current_team:
            _modern_message(
                f"Using team KB scope: <code>{current_team}</code> (including Team Process Playbook when available)",
                "info",
            )
            try:
                kb = get_kb()
                process_docs = _safe_get_team_process_docs(kb, current_team, limit=5)
                team_process_count = len(process_docs)
                team_process_ready = team_process_count > 0
                team_process_sources = [str(item.get("source", "")).strip() for item in process_docs if str(item.get("source", "")).strip()]
            except Exception:
                team_process_ready = False

            p1, p2 = st.columns(2)
            with p1:
                st.metric("Team Process Playbooks", team_process_count)
            with p2:
                st.metric("Plan Readiness", "Ready" if team_process_ready else "Needs Playbook")

            if team_process_ready and team_process_sources:
                st.caption(f"Process sources: {', '.join(team_process_sources[:3])}")
            elif not team_process_ready:
                st.warning("No team process playbook found. Add one in KB Manager for reliable test type selection.")
        else:
            _modern_message("No team selected. Team Process Playbook will not be applied.", "warning")

        require_team_process = st.checkbox(
            "Require Team Process Playbook for test type selection",
            value=True,
            disabled=not current_team,
            help="Recommended for consistent, team-aligned test plans",
        )

        release_build = st.text_input(
            "Feature/Build Number (optional)",
            placeholder="e.g., build-2026.06.17-rc1",
            disabled=st.session_state.generating,
        )
        
        # File upload
        uploaded = st.file_uploader(
            "Upload PRD Document",
            type=["pdf", "docx", "txt", "md"],
            disabled=st.session_state.generating,
        )
        
        context = st.text_area(
            "Additional Context (optional)",
            placeholder="Timeline, constraints, specific risk areas...",
            height=100,
            disabled=st.session_state.generating,
        )
        
        # Generate/Cancel buttons
        can_generate = uploaded is not None and not st.session_state.generating
        if current_team and require_team_process and not team_process_ready:
            can_generate = False
        
        col1, col2 = st.columns([3, 1])
        with col1:
            generate_plan_clicked = st.button(
                "Generate Test Plan", 
                type="primary", 
                disabled=not can_generate,
            )
        with col2:
            if st.session_state.generating:
                if st.button("Cancel", type="secondary", key="cancel_plan"):
                    st.session_state.cancel_requested = True
                    st.session_state.generating = False
                    st.rerun()
        
        if generate_plan_clicked:
            if current_team and require_team_process and not team_process_ready:
                st.error("Team Process Playbook is required. Add it in KB Manager and try again.")
                return
            
            st.session_state.generating = True
            st.session_state.cancel_requested = False
            
            with st.status("Generating test plan...", expanded=True) as status:
                
                # Step 1: Load document
                st.write("Reading document...")
                temp_path = GENERATED_DIR / f"temp_{uploaded.name}"
                temp_path.write_bytes(uploaded.read())
                prd_content = load_file(str(temp_path))
                temp_path.unlink()
                st.write(f"Loaded: {uploaded.name} ({len(prd_content):,} chars)")
                
                # Step 2: Build prompt
                st.write("Building context...")

                domain_knowledge = []
                team_process_docs = []
                combined_context = context or ""
                if release_build.strip():
                    combined_context = (combined_context + "\n\n" if combined_context else "") + f"Feature/Build Number: {release_build.strip()}"

                if current_team:
                    try:
                        kb = get_kb()
                        query = (prd_content or "")[:1500]
                        domain_knowledge = kb.search_domain(query, limit=5, component=current_team)
                        team_process_docs = _safe_get_team_process_docs(kb, current_team, limit=2)
                        st.write(
                            f"Loaded KB context: {len(domain_knowledge)} domain doc(s), "
                            f"{len(team_process_docs)} process playbook doc(s)"
                        )
                    except Exception as exc:
                        _modern_message(f"Could not load team KB context: {str(exc)[:120]}", "warning")

                system, user = build_testplan_prompt(
                    prd_content=prd_content,
                    additional_context=combined_context,
                    domain_knowledge=domain_knowledge,
                    team_process_docs=team_process_docs,
                )
                prompt = build_combined_prompt(system, user)
                st.write(f"Context ready ({len(prompt):,} chars)")
                
                # Step 3: Generate
                st.write("Generating with AI (this takes 2-3 min)...")
                try:
                    result = call_llm(prompt)
                    st.write("Test plan generated")
                    
                    st.session_state.result = result
                    st.session_state.mode = 'test_plan'
                    st.session_state.ticket_id = uploaded.name.split('.')[0]
                    st.session_state.generating = False
                    _save_core_app_state_to_disk()
                    
                    status.update(label="Test plan complete", state="complete")
                    
                except OllamaError as e:
                    st.session_state.generating = False
                    st.error(f"LLM Error: {e}")
                    st.stop()
            
            st.rerun()
    
    
    # =============================================================================
    # Code Diff to Tests
    # =============================================================================
    
    elif mode == "Code Diff":
        st.subheader("Generate Tests from Code Changes")
        
        # Import GitHub client
        from src.integrations.github_client import (
            parse_repo_url, fetch_recent_commits, fetch_commit_diff,
            fetch_recent_prs, fetch_pr_diff, fetch_compare,
            check_github_connection, GitHubError
        )
        
        # Source selection
        source_type = st.radio(
            "Source",
            ["GitHub Repository", "Paste Diff Manually"],
            horizontal=True,
            disabled=st.session_state.generating,
        )
        
        code_diff = ""
        changed_files_list = []
        pr_description = ""
        
        if source_type == "GitHub Repository":
            # GitHub repo input
            repo_url = st.text_input(
                "Repository URL",
                placeholder="https://github.com/owner/repo or owner/repo",
                disabled=st.session_state.generating,
            )
            
            if repo_url:
                try:
                    owner, repo = parse_repo_url(repo_url)
                    st.caption(f"Repository: **{owner}/{repo}**")
                    
                    # Check connection
                    gh_status = check_github_connection(owner, repo)
                    
                    if not gh_status["connected"]:
                        st.error("Cannot connect to GitHub API")
                    elif not gh_status["repo_accessible"]:
                        if gh_status["authenticated"]:
                            st.error(f"Repository {owner}/{repo} not found or not accessible")
                        else:
                            st.warning("Add GITHUB_TOKEN to .env for private repos")
                    else:
                        # Fetch type selection
                        fetch_type = st.radio(
                            "Analyze",
                            ["Recent Commits", "Pull Request", "Compare Branches"],
                            horizontal=True,
                            disabled=st.session_state.generating,
                        )
                        
                        if fetch_type == "Recent Commits":
                            days = st.slider("Days back", 1, 30, 7, disabled=st.session_state.generating)
                            
                            if st.button("Fetch Commits", disabled=st.session_state.generating):
                                with st.spinner("Fetching commits..."):
                                    commits = fetch_recent_commits(owner, repo, days=days)
                                    st.session_state.gh_commits = commits
                            
                            if 'gh_commits' in st.session_state and st.session_state.gh_commits:
                                commits = st.session_state.gh_commits
                                st.write(f"**Found {len(commits)} recent commits:**")
                                
                                # Select commits to analyze
                                selected_commits = []
                                for c in commits[:10]:
                                    if st.checkbox(
                                        f"`{c['sha']}` - {c['message'][:60]}... ({c['author']})",
                                        key=f"commit_{c['sha']}",
                                        disabled=st.session_state.generating,
                                    ):
                                        selected_commits.append(c['full_sha'])
                                
                                st.session_state.selected_commits = selected_commits
                        
                        elif fetch_type == "Pull Request":
                            pr_input = st.text_input(
                                "PR Number",
                                placeholder="123",
                                disabled=st.session_state.generating,
                            )
                            
                            if pr_input.strip().isdigit():
                                st.session_state.selected_pr = int(pr_input)
                            
                            # Or fetch recent PRs
                            if st.button("Show Recent PRs", disabled=st.session_state.generating):
                                with st.spinner("Fetching PRs..."):
                                    prs = fetch_recent_prs(owner, repo)
                                    st.session_state.gh_prs = prs
                            
                            if 'gh_prs' in st.session_state and st.session_state.gh_prs:
                                prs = st.session_state.gh_prs
                                for pr in prs[:5]:
                                    state_label = "Open" if pr['state'] == 'open' else "Closed"
                                    if st.button(
                                        f"{state_label} #{pr['number']}: {pr['title'][:50]}",
                                        key=f"pr_{pr['number']}",
                                        disabled=st.session_state.generating,
                                    ):
                                        st.session_state.selected_pr = pr['number']
                        
                        elif fetch_type == "Compare Branches":
                            col1, col2 = st.columns(2)
                            with col1:
                                base_branch = st.text_input(
                                    "Base Branch",
                                    value="main",
                                    disabled=st.session_state.generating,
                                )
                            with col2:
                                head_branch = st.text_input(
                                    "Head Branch",
                                    placeholder="feature/my-feature",
                                    disabled=st.session_state.generating,
                                )
                            
                            if base_branch and head_branch:
                                st.session_state.compare_branches = (base_branch, head_branch)
                        
                except GitHubError as e:
                    st.error(str(e))
            
            # Additional context
            pr_description = st.text_area(
                "Additional Context (optional)",
                placeholder="What does this change do? Any specific areas to focus on?",
                height=80,
                disabled=st.session_state.generating,
            )
            
            # Generate button for GitHub
            can_generate = False
            if source_type == "GitHub Repository" and repo_url:
                if st.session_state.get('selected_commits'):
                    can_generate = True
                elif st.session_state.get('selected_pr'):
                    can_generate = True
                elif st.session_state.get('compare_branches'):
                    can_generate = True
            
            col1, col2 = st.columns([3, 1])
            with col1:
                generate_gh_clicked = st.button(
                    "Fetch Diff & Analyze", 
                    type="primary", 
                    disabled=not can_generate or st.session_state.generating,
                )
            with col2:
                if st.session_state.generating:
                    if st.button("Cancel", type="secondary", key="cancel_gh"):
                        st.session_state.generating = False
                        st.rerun()
            
            if generate_gh_clicked:
                st.session_state.generating = True
                
                with st.status("Fetching and analyzing...", expanded=True) as status:
                    try:
                        owner, repo = parse_repo_url(repo_url)
                        
                        # Fetch based on selection
                        if st.session_state.get('selected_commits'):
                            st.write(f"**Fetching {len(st.session_state.selected_commits)} commits...**")
                            diffs = []
                            for sha in st.session_state.selected_commits:
                                diff_data = fetch_commit_diff(owner, repo, sha)
                                diffs.append(diff_data)
                                changed_files_list.extend(diff_data['changed_files'])
                            
                            code_diff = "\n\n--- COMMIT ---\n\n".join([
                                f"Commit: {d['sha']} - {d['message']}\n\n{d['diff']}"
                                for d in diffs
                            ])
                            pr_description = "\n".join([d['message'] for d in diffs])
                            
                        elif st.session_state.get('selected_pr'):
                            pr_num = st.session_state.selected_pr
                            st.write(f"**Fetching PR #{pr_num}...**")
                            diff_data = fetch_pr_diff(owner, repo, pr_num)
                            code_diff = diff_data['diff']
                            changed_files_list = diff_data['changed_files']
                            pr_description = f"PR #{pr_num}: {diff_data['title']}\n\n{diff_data.get('description', '')}"
                            
                        elif st.session_state.get('compare_branches'):
                            base, head = st.session_state.compare_branches
                            st.write(f"**Comparing {base}...{head}...**")
                            diff_data = fetch_compare(owner, repo, base, head)
                            code_diff = diff_data['diff']
                            changed_files_list = diff_data['changed_files']
                            pr_description = f"Comparing {base}...{head}\n\nCommits: {diff_data['stats']['total_commits']}"
                        
                        st.write(f"Fetched diff ({len(code_diff):,} chars)")
                        st.write(f"Changed files: {len(changed_files_list)}")
                        
                        # Build prompt
                        st.write("Building context...")
                        system, user = build_codediff_prompt(
                            code_diff=code_diff,
                            changed_files=changed_files_list,
                            description=pr_description,
                        )
                        prompt = build_combined_prompt(system, user)
                        st.write(f"Context ready ({len(prompt):,} chars)")
                        
                        # Generate
                        st.write("Generating test suggestions...")
                        result = call_llm(prompt)
                        st.write("Analysis complete")
                        
                        st.session_state.result = result
                        st.session_state.mode = 'code_diff'
                        st.session_state.ticket_id = f"{owner}_{repo}"
                        st.session_state.generating = False
                        _save_core_app_state_to_disk()
                        
                        # Clear selections
                        st.session_state.selected_commits = None
                        st.session_state.selected_pr = None
                        st.session_state.compare_branches = None
                        
                        status.update(label="Test suggestions ready", state="complete")
                        
                    except (GitHubError, OllamaError) as e:
                        st.session_state.generating = False
                        st.error(f"Error: {e}")
                        st.stop()
                
                st.rerun()
        
        else:  # Paste Diff Manually
            st.caption("Paste a git diff or code changes directly")
            
            # Code diff input
            code_diff = st.text_area(
                "Code Diff / Changes",
                placeholder="""Paste your git diff here, e.g.:
                
    diff --git a/src/handler.py b/src/handler.py
    --- a/src/handler.py
    +++ b/src/handler.py
    @@ -10,6 +10,15 @@ def process_request(data):
    +    # New validation
    +    if not data.get('user_id'):
    +        raise ValueError("user_id required")
         return handle(data)""",
                height=250,
                disabled=st.session_state.generating,
            )
            
            # Changed files (optional)
            changed_files = st.text_input(
                "Changed Files (optional, comma-separated)",
                placeholder="src/handler.py, src/validator.py, tests/test_handler.py",
                disabled=st.session_state.generating,
            )
            
            # PR description
            pr_description = st.text_area(
                "PR/Commit Description (optional)",
                placeholder="Added user_id validation to prevent null pointer errors...",
                height=80,
                disabled=st.session_state.generating,
            )
            
            # Generate button
            can_generate = len(code_diff.strip()) > 10 and not st.session_state.generating
            
            col1, col2 = st.columns([3, 1])
            with col1:
                generate_diff_clicked = st.button(
                    "Analyze & Suggest Tests", 
                    type="primary", 
                    disabled=not can_generate,
                )
            with col2:
                if st.session_state.generating:
                    if st.button("Cancel", type="secondary", key="cancel_diff"):
                        st.session_state.generating = False
                        st.rerun()
            
            if generate_diff_clicked:
                st.session_state.generating = True
                
                with st.status("Analyzing code changes...", expanded=True) as status:
                    
                    # Parse changed files
                    files_list = []
                    if changed_files.strip():
                        files_list = [f.strip() for f in changed_files.split(',')]
                    
                    st.write(f"**Analyzing diff:** {len(code_diff):,} chars")
                    if files_list:
                        st.write(f"**Files:** {', '.join(files_list)}")
                    
                    # Build prompt
                    st.write("Building context...")
                    system, user = build_codediff_prompt(
                        code_diff=code_diff,
                        changed_files=files_list,
                        description=pr_description,
                    )
                    prompt = build_combined_prompt(system, user)
                    st.write(f"Context ready ({len(prompt):,} chars)")
                    
                    # Generate
                    st.write("Generating test suggestions...")
                    try:
                        result = call_llm(prompt)
                        st.write("Analysis complete")
                        
                        st.session_state.result = result
                        st.session_state.mode = 'code_diff'
                        st.session_state.ticket_id = 'code_diff'
                        st.session_state.generating = False
                        _save_core_app_state_to_disk()
                        
                        status.update(label="Test suggestions ready", state="complete")
                        
                    except OllamaError as e:
                        st.session_state.generating = False
                        st.error(f"LLM Error: {e}")
                        st.stop()
                
                st.rerun()
    
    
    # =============================================================================
    # Coverage Gap Analysis (Simplified MVP)
    # =============================================================================
    
    elif mode == "Coverage Gap":
        st.subheader("Test Coverage Gap Analysis")
        
        st.caption("Analyze your test suite against bugs to find missing coverage")
        
        from src.core.jira_client import fetch_bugs_from_filter, format_bugs_for_llm
        from src.integrations.google_sheets import check_gsheets_connection, read_test_cases_from_sheet
        
        # Google Sheets URL
        sheet_url = st.text_input(
            "Test Cases Google Sheet URL",
            placeholder="https://docs.google.com/spreadsheets/d/...",
            disabled=st.session_state.generating,
        )
        
        # JIRA Bug Filter
        bug_filter_id = st.text_input(
            "JIRA Bug Filter ID",
            placeholder="e.g., 12345",
            disabled=st.session_state.generating,
        )
        
        # Additional comments
        additional_context = st.text_area(
            "Additional Comments (optional)",
            placeholder="Focus on authentication, ignore UI bugs...",
            height=80,
            disabled=st.session_state.generating,
        )
        
        can_generate = (sheet_url or bug_filter_id) and not st.session_state.generating
        
        if st.button("Analyze Coverage Gaps", type="primary", disabled=not can_generate, use_container_width=True):
            st.session_state.generating = True
            
            with st.status("Analyzing...", expanded=True) as status:
                existing_tests = ""
                bugs = ""
                
                # Load test cases from Google Sheets
                if sheet_url:
                    st.write("Loading test cases from Google Sheets...")
                    try:
                        gs_status = check_gsheets_connection()
                        if gs_status['connected']:
                            test_cases_list, existing_tests = read_test_cases_from_sheet(sheet_url)
                            st.write(f"Loaded {len(test_cases_list)} test cases")
                        else:
                            st.warning("Google Sheets not configured")
                    except Exception as e:
                        st.warning(f"Could not load sheets: {e}")
                
                # Load bugs from JIRA
                if bug_filter_id:
                    st.write("Loading bugs from JIRA...")
                    try:
                        bugs_list = fetch_bugs_from_filter(bug_filter_id)
                        bugs = format_bugs_for_llm(bugs_list)
                        st.write(f"Loaded {len(bugs_list)} bugs")
                    except Exception as e:
                        st.warning(f"Could not load bugs: {e}")
                
                if not existing_tests and not bugs:
                    st.session_state.generating = False
                    st.error("Could not load data from either source")
                    st.stop()
                
                # Build prompt and analyze
                st.write("Analyzing gaps...")
                system, user = build_coverage_gap_prompt(
                    existing_tests=existing_tests,
                    bugs=bugs,
                    additional_context=additional_context,
                )
                prompt = build_combined_prompt(system, user)
                
                try:
                    result = call_llm(prompt)
                    st.write("Analysis complete")
                    
                    st.session_state.result = result
                    st.session_state.mode = 'coverage_gap'
                    st.session_state.ticket_id = 'coverage_gap'
                    st.session_state.generating = False
                    _save_core_app_state_to_disk()
                    
                    status.update(label="Coverage analysis ready", state="complete")
                    
                except OllamaError as e:
                    st.session_state.generating = False
                    st.error(f"LLM Error: {e}")
                    st.stop()
            
            st.rerun()
    
    
    # =============================================================================
    # Infrastructure Setup (Simplified MVP)
    # =============================================================================
    
    elif mode == "Infra Setup":
        st.subheader("Infrastructure Setup")
        
        st.caption("Configure your QA automation infrastructure")
        
        # Template repo info
        st.markdown("""
        **How it works:**
        1. Enter your configuration below
        2. Download the config file
        3. Clone the template repo: `git clone https://github.com/comcast/qa-infra-template`
        4. Drop the config file in the repo root
        5. Run `./setup.sh` and start writing tests
        """)
        
        st.divider()
        
        # Configuration form
        st.markdown("**Required Configuration**")
        
        col1, col2 = st.columns(2)
        
        with col1:
            project_name = st.text_input(
                "Project Name",
                placeholder="my-qa-pipeline",
                key="infra_project_name",
                help="Used for resource naming"
            )
            
            aws_account = st.text_input(
                "AWS Account ID",
                placeholder="123456789012",
                key="infra_aws_account",
                help="12-digit AWS account number"
            )
            
            aws_region = st.selectbox(
                "AWS Region",
                ["us-east-1", "us-west-2", "eu-west-1", "ap-south-1"],
                key="infra_aws_region",
            )
        
        with col2:
            environment = st.selectbox(
                "Environment",
                ["qa", "staging", "production"],
                key="infra_environment",
            )
            
            slack_webhook = st.text_input(
                "Slack Webhook URL",
                placeholder="https://hooks.slack.com/services/...",
                key="infra_slack_webhook",
                type="password",
                help="For test result notifications"
            )
            
            github_repo = st.text_input(
                "GitHub Repo (optional)",
                placeholder="org/repo-name",
                key="infra_github_repo",
                help="For CI/CD integration"
            )
        
        st.divider()
        
        # Optional advanced config
        with st.expander("Advanced Configuration"):
            col1, col2 = st.columns(2)
            with col1:
                vpc_id = st.text_input(
                    "VPC ID",
                    placeholder="vpc-xxxxxxxx",
                    key="infra_vpc_id",
                )
                team_name = st.text_input(
                    "Team Name",
                    placeholder="platform-qa",
                    key="infra_team_name",
                )
            with col2:
                private_subnets = st.text_input(
                    "Private Subnets",
                    placeholder="subnet-xxx,subnet-yyy",
                    key="infra_subnets",
                )
                permissions_boundary = st.text_input(
                    "Permissions Boundary ARN",
                    placeholder="arn:aws:iam::...",
                    key="infra_permissions_boundary",
                )
        
        # Generate config file
        can_generate = project_name and aws_account and len(aws_account) == 12 and aws_account.isdigit()
        
        if st.button("Generate Config", type="primary", disabled=not can_generate, use_container_width=True):
            # Build config content
            config_content = f"""# QA Infrastructure Configuration
    # Generated by Sentinel QA
    # Drop this file in the qa-infra-template repo root
    
    # === Required ===
    PROJECT_NAME={project_name}
    AWS_ACCOUNT_ID={aws_account}
    AWS_REGION={aws_region}
    ENVIRONMENT={environment}
    
    # === Notifications ===
    SLACK_WEBHOOK_URL={slack_webhook or ''}
    
    # === CI/CD ===
    GITHUB_REPO={github_repo or ''}
    
    # === Network (optional) ===
    VPC_ID={vpc_id if 'vpc_id' in dir() else ''}
    PRIVATE_SUBNETS={private_subnets if 'private_subnets' in dir() else ''}
    
    # === IAM (optional) ===
    TEAM_NAME={team_name if 'team_name' in dir() else ''}
    PERMISSIONS_BOUNDARY={permissions_boundary if 'permissions_boundary' in dir() else ''}
    """
            
            st.session_state.infra_config = config_content
            st.session_state.infra_config_name = f"{project_name}-config.env"
            st.success("Config generated!")
        
        # Download config
        if 'infra_config' in st.session_state:
            st.download_button(
                "Download Config File",
                data=st.session_state.infra_config,
                file_name=st.session_state.infra_config_name,
                mime="text/plain",
                type="primary",
                use_container_width=True,
            )
            
            st.markdown("""
            **Next steps:**
            ```bash
            git clone https://github.com/comcast/qa-infra-template
            cd qa-infra-template
            mv ~/Downloads/{config_file} .env
            ./setup.sh
            # Start writing tests in tests/
            ```
            """.format(config_file=st.session_state.infra_config_name))
        
        if not can_generate:
            st.info("Enter project name and valid 12-digit AWS Account ID")
    

    
    
    # =============================================================================
    # Results Display
    # =============================================================================
    
    if st.session_state.result:
        st.divider()
        
        if st.session_state.mode == 'test_cases':
            import re
            
            def parse_test_cases(raw_text):
                """Parse test cases from raw LLM output."""
                # Find all TC-XXX patterns and extract blocks
                # Split by TC-XXX: pattern but keep the delimiter
                parts = re.split(r'\n(?=TC-\d{3}:)', raw_text)
                
                test_cases = []
                for part in parts:
                    part = part.strip()
                    # Only keep parts that start with TC-XXX: (actual test cases)
                    if re.match(r'^TC-\d{3}:', part):
                        test_cases.append(part)
                
                # If no TC-XXX format found, try #### TC-XXX format
                if not test_cases:
                    parts = re.split(r'\n(?=####\s*TC-)', raw_text)
                    for part in parts:
                        part = part.strip()
                        if '#### TC-' in part or part.startswith('TC-'):
                            test_cases.append(part)
                
                # If still nothing, try splitting by --- and filter
                if not test_cases:
                    parts = raw_text.split('---')
                    for part in parts:
                        part = part.strip()
                        if 'TC-' in part and len(part) > 50:  # Likely a test case
                            test_cases.append(part)
                
                return test_cases if test_cases else [raw_text]
            
            # Initialize edited_test_cases from result if not set or if new generation
            if 'edited_test_cases' not in st.session_state or 'last_result_hash' not in st.session_state:
                st.session_state.edited_test_cases = parse_test_cases(st.session_state.result)
                st.session_state.last_result_hash = hash(st.session_state.result)
                st.session_state.editing_tc = set()
            elif hash(st.session_state.result) != st.session_state.get('last_result_hash'):
                # New generation detected - reset
                st.session_state.edited_test_cases = parse_test_cases(st.session_state.result)
                st.session_state.last_result_hash = hash(st.session_state.result)
                st.session_state.editing_tc = set()
            
            # Track which test cases are in edit mode
            if 'editing_tc' not in st.session_state:
                st.session_state.editing_tc = set()
            
            # Track which test cases need confirmation to delete
            if 'confirm_delete_tc' not in st.session_state:
                st.session_state.confirm_delete_tc = set()

            total_test_cases = len(st.session_state.edited_test_cases)
            st.subheader(f"Generated Test Cases ({total_test_cases})")
            st.caption("Count updates automatically after delete/edit actions.")
            
            # Bulk actions
            st.divider()
            
            # Each test case with edit/delete/move buttons
            indices_to_delete = []
            for i, tc_block in enumerate(st.session_state.edited_test_cases):
                # Extract title for header - try multiple patterns
                title_match = re.search(r'TC-\d{3}:\s*([^\n(]+)', tc_block)
                if title_match:
                    tc_id = re.search(r'TC-\d{3}', tc_block).group(0)
                    title_text = title_match.group(1).strip()[:60]
                    title = f"{tc_id}: {title_text}"
                else:
                    title = f"Test Case {i+1}"
                
                # Container with border for each test case
                with st.container(border=True):
                    # Header row with title and action buttons
                    col1, col2, col3, col4, col5, col6 = st.columns([6, 1, 1, 1, 1, 1])
                    
                    with col1:
                        status_text = " (editing...)" if i in st.session_state.editing_tc else ""
                        st.markdown(f"**{title}**{status_text}")
                    
                    # Edit button
                    with col2:
                        if i in st.session_state.editing_tc:
                            if st.button("✓", key=f"done_{i}", help="Save changes", use_container_width=True):
                                st.session_state.editing_tc.discard(i)
                                st.session_state.confirm_delete_tc.discard(i)
                                st.rerun()
                        else:
                            if st.button("✎", key=f"edit_{i}", help="Edit", use_container_width=True):
                                st.session_state.editing_tc.add(i)
                                st.rerun()
                    
                    # Delete button
                    with col3:
                        if i in st.session_state.confirm_delete_tc:
                            if st.button("✔", key=f"confirm_delete_{i}", help="Confirm", use_container_width=True):
                                indices_to_delete.append(i)
                                st.session_state.confirm_delete_tc.discard(i)
                                st.rerun()
                        else:
                            if st.button("✕", key=f"delete_{i}", help="Delete", use_container_width=True):
                                st.session_state.confirm_delete_tc.add(i)
                                st.rerun()
                    
                    # Move up button
                    with col4:
                        if i > 0:
                            if st.button("▲", key=f"up_{i}", help="Move up", use_container_width=True):
                                st.session_state.edited_test_cases[i], st.session_state.edited_test_cases[i-1] = \
                                    st.session_state.edited_test_cases[i-1], st.session_state.edited_test_cases[i]
                                st.rerun()
                        else:
                            st.write("")
                    
                    # Move down button
                    with col5:
                        if i < len(st.session_state.edited_test_cases) - 1:
                            if st.button("▼", key=f"down_{i}", help="Move down", use_container_width=True):
                                st.session_state.edited_test_cases[i], st.session_state.edited_test_cases[i+1] = \
                                    st.session_state.edited_test_cases[i+1], st.session_state.edited_test_cases[i]
                                st.rerun()
                        else:
                            st.write("")
                    
                    # Spacer
                    with col6:
                        st.write("")
                    
                    # Show deletion confirmation
                    if i in st.session_state.confirm_delete_tc:
                        st.warning("Click ✔ to confirm deletion")
                    
                    # Show editable or read-only
                    if i in st.session_state.editing_tc:
                        st.markdown("**Editing:**")
                        edited_tc = st.text_area(
                            f"Edit test case {i+1}:",
                            value=tc_block,
                            height=250,
                            key=f"tc_edit_{i}",
                            label_visibility="collapsed",
                        )
                        st.session_state.edited_test_cases[i] = edited_tc
                    else:
                        st.markdown(tc_block)
            
            st.divider()
            
            # Handle deletions and renumber
            if indices_to_delete:
                for idx in sorted(indices_to_delete, reverse=True):
                    st.session_state.edited_test_cases.pop(idx)
                    st.session_state.editing_tc.discard(idx)
                
                # Renumber all test cases (TC-001, TC-002, etc.)
                renumbered = []
                for new_idx, tc_block in enumerate(st.session_state.edited_test_cases, 1):
                    # Replace TC-XXX with new number
                    new_id = f"TC-{new_idx:03d}"
                    updated_tc = re.sub(r'TC-\d{3}', new_id, tc_block, count=1)
                    renumbered.append(updated_tc)
                
                st.session_state.edited_test_cases = renumbered
                st.session_state.editing_tc = set()  # Clear edit states
                
                # Update result and hash
                st.session_state.result = "\n\n---\n\n".join(renumbered)
                st.session_state.last_result_hash = hash(st.session_state.result)
                st.rerun()
            
            # Rebuild full result from edited blocks (for export)
            st.session_state.result = "\n\n---\n\n".join(st.session_state.edited_test_cases)
            st.session_state.last_result_hash = hash(st.session_state.result)
        
        elif st.session_state.mode == 'test_plan':
            st.subheader("Generated Test Plan")
            
            # Editable text area for test plan
            edited_plan = st.text_area(
                "Edit test plan below:",
                value=st.session_state.result,
                height=500,
                key="test_plan_editor",
            )
            
            if edited_plan != st.session_state.result:
                st.session_state.result = edited_plan
            
            with st.expander("Preview formatted"):
                st.markdown(edited_plan)
        
        elif st.session_state.mode == 'code_diff':
            st.subheader("Test Suggestions from Code Changes")
            
            # Editable text area
            edited_result = st.text_area(
                "Edit suggestions:",
                value=st.session_state.result,
                height=500,
                key="code_diff_editor",
            )
            
            if edited_result != st.session_state.result:
                st.session_state.result = edited_result
            
            with st.expander("Preview formatted"):
                st.markdown(edited_result)
        
        elif st.session_state.mode == 'coverage_gap':
            st.subheader("Coverage Gap Analysis")
            
            import re
            from src.integrations.google_sheets import check_gsheets_connection, append_to_spreadsheet, create_new_spreadsheet
            
            def parse_gap_analysis(raw_text):
                """Parse coverage gap analysis - separate analysis from new test cases."""
                # Look for the generated test cases section
                # Common patterns: "## New Test Cases", "## Recommended Test Cases", "## Missing Test Cases"
                tc_section_match = re.search(
                    r'(##\s*(New|Recommended|Missing|Additional|Suggested)\s+Test\s+Cases.*?)(?=$|\Z)',
                    raw_text, re.IGNORECASE | re.DOTALL
                )
                
                analysis_part = raw_text
                new_test_cases = []
                
                if tc_section_match:
                    tc_section = tc_section_match.group(0)
                    analysis_part = raw_text[:tc_section_match.start()].strip()
                    
                    # Parse individual test cases from the section
                    parts = re.split(r'\n(?=TC-\d{3}:)', tc_section)
                    for part in parts:
                        part = part.strip()
                        if re.match(r'^TC-\d{3}:', part):
                            new_test_cases.append(part)
                
                # If no TC-XXX format, try numbered format like "1. **Test Name**"
                if not new_test_cases:
                    numbered_matches = re.findall(
                        r'\d+\.\s*\*?\*?([^*\n]+)\*?\*?\n([^0-9].+?)(?=\n\d+\.|$)',
                        raw_text, re.DOTALL
                    )
                    for i, (title, body) in enumerate(numbered_matches, 1):
                        if 'test' in title.lower() or 'verify' in title.lower():
                            tc_block = f"TC-{i:03d}: {title.strip()}\n{body.strip()}"
                            new_test_cases.append(tc_block)
                
                return analysis_part, new_test_cases
            
            # Parse the result
            if 'gap_analysis' not in st.session_state or 'gap_last_hash' not in st.session_state:
                analysis, new_tcs = parse_gap_analysis(st.session_state.result)
                st.session_state.gap_analysis = analysis
                st.session_state.gap_new_tcs = new_tcs
                st.session_state.gap_last_hash = hash(st.session_state.result)
                st.session_state.gap_editing = set()
            elif hash(st.session_state.result) != st.session_state.get('gap_last_hash'):
                analysis, new_tcs = parse_gap_analysis(st.session_state.result)
                st.session_state.gap_analysis = analysis
                st.session_state.gap_new_tcs = new_tcs
                st.session_state.gap_last_hash = hash(st.session_state.result)
                st.session_state.gap_editing = set()
            
            if 'gap_editing' not in st.session_state:
                st.session_state.gap_editing = set()
            
            # Show analysis summary (collapsible)
            with st.expander("Coverage Analysis Summary", expanded=True):
                edited_analysis = st.text_area(
                    "Analysis:",
                    value=st.session_state.gap_analysis,
                    height=250,
                    label_visibility="collapsed",
                )
                if edited_analysis != st.session_state.gap_analysis:
                    st.session_state.gap_analysis = edited_analysis
            
            # Show new test cases with edit/delete
            if st.session_state.gap_new_tcs:
                st.subheader(f"Generated Test Cases ({len(st.session_state.gap_new_tcs)})")
                
                indices_to_delete = []
                for i, tc_block in enumerate(st.session_state.gap_new_tcs):
                    # Extract title
                    title_match = re.search(r'TC-\d{3}:\s*([^\n(]+)', tc_block)
                    if title_match:
                        tc_id = re.search(r'TC-\d{3}', tc_block).group(0)
                        title_text = title_match.group(1).strip()[:60]
                        title = f"{tc_id}: {title_text}"
                    else:
                        title = f"New Test Case {i+1}"
                    
                    col1, col2, col3 = st.columns([5, 1, 1])
                    with col1:
                        st.markdown(f"**{title}**")
                    with col2:
                        if i in st.session_state.gap_editing:
                            if st.button("Done", key=f"gap_done_{i}", type="primary"):
                                st.session_state.gap_editing.discard(i)
                                st.rerun()
                        else:
                            if st.button("Edit", key=f"gap_edit_{i}"):
                                st.session_state.gap_editing.add(i)
                                st.rerun()
                    with col3:
                        if st.button("Delete", key=f"gap_delete_{i}"):
                            indices_to_delete.append(i)
                    
                    if i in st.session_state.gap_editing:
                        edited_tc = st.text_area(
                            f"Edit test case:",
                            value=tc_block,
                            height=250,
                            key=f"gap_tc_{i}",
                            label_visibility="collapsed",
                        )
                        st.session_state.gap_new_tcs[i] = edited_tc
                    else:
                        st.markdown(tc_block)
                    
                    st.divider()
                
                # Handle deletions and renumber
                if indices_to_delete:
                    for idx in sorted(indices_to_delete, reverse=True):
                        st.session_state.gap_new_tcs.pop(idx)
                        st.session_state.gap_editing.discard(idx)
                    
                    # Renumber
                    renumbered = []
                    for new_idx, tc_block in enumerate(st.session_state.gap_new_tcs, 1):
                        new_id = f"TC-{new_idx:03d}"
                        updated_tc = re.sub(r'TC-\d{3}', new_id, tc_block, count=1)
                        renumbered.append(updated_tc)
                    
                    st.session_state.gap_new_tcs = renumbered
                    st.session_state.gap_editing = set()
                    st.rerun()
            
            # Rebuild full result for export
            full_result = st.session_state.gap_analysis
            if st.session_state.gap_new_tcs:
                full_result += "\n\n## Recommended Test Cases\n\n"
                full_result += "\n\n---\n\n".join(st.session_state.gap_new_tcs)
            st.session_state.result = full_result
            
            # Google Sheets export for new test cases
            if st.session_state.gap_new_tcs:
                st.divider()
                st.write("**Export New Test Cases to Google Sheets**")
                
                gs_status = check_gsheets_connection()
                if gs_status['connected']:
                    export_col1, export_col2 = st.columns(2)
                    
                    with export_col1:
                        export_sheet_url = st.text_input(
                            "Target Spreadsheet URL",
                            value=st.session_state.get('tests_sheet_url', ''),
                            placeholder="https://docs.google.com/spreadsheets/d/...",
                            key="gap_export_url",
                        )
                    
                    with export_col2:
                        worksheet_name = st.text_input(
                            "Worksheet Name",
                            value="New Test Cases",
                            key="gap_export_worksheet",
                        )
                    
                    if st.button("Export to Google Sheets", type="primary", key="export_gap_gs"):
                        if export_sheet_url:
                            try:
                                with st.spinner("Exporting to Google Sheets..."):
                                    # Format test cases for export
                                    rows = []
                                    for tc in st.session_state.gap_new_tcs:
                                        tc_id_match = re.search(r'TC-\d{3}', tc)
                                        tc_id = tc_id_match.group(0) if tc_id_match else ""
                                        title_match = re.search(r'TC-\d{3}:\s*([^\n]+)', tc)
                                        title = title_match.group(1).strip() if title_match else tc[:50]
                                        rows.append([tc_id, title, tc])
                                    
                                    append_to_spreadsheet(
                                        spreadsheet_url=export_sheet_url,
                                        worksheet_name=worksheet_name,
                                        data=rows,
                                        headers=["TC ID", "Title", "Full Test Case"],
                                    )
                                    st.success(f"Exported {len(rows)} test cases to Google Sheets!")
                            except Exception as e:
                                st.error(f"Export failed: {e}")
                        else:
                            st.warning("Enter a spreadsheet URL")
                else:
                    st.info("Connect Google Sheets in .env to enable export")
        
        else:
            # Fallback for unknown modes
            st.subheader("Generated Output")
            st.markdown(st.session_state.result)
        
        # Export
        st.divider()
        col1, col2 = st.columns(2)
        
        ticket_id = st.session_state.get('ticket_id', 'export')
        mode_str = st.session_state.mode
        
        with col1:
            md_path = export_md(st.session_state.result, ticket_id, mode_str)
            with open(md_path, 'r') as f:
                st.download_button(
                    "Download Markdown",
                    f.read(),
                    file_name=md_path.name,
                    mime="text/markdown",
                    use_container_width=True,
                )
        
        with col2:
            docx_path = export_docx(st.session_state.result, ticket_id, mode_str)
            with open(docx_path, 'rb') as f:
                st.download_button(
                    "Download Word",
                    f.read(),
                    file_name=docx_path.name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True,
                )
        
        # Reset
        if st.button("Start New"):
            st.session_state.result = None
            st.session_state.test_cases = []
            st.session_state.mode = None
            _save_core_app_state_to_disk()
            st.session_state.edited_test_cases = []
            st.session_state.editing_tc = set()
            # Clear coverage gap analysis state
            for key in ['gap_analysis', 'gap_new_tcs', 'gap_last_hash', 'gap_editing',
                        'loaded_test_cases', 'loaded_tests_text', 'tests_sheet_url',
                        'loaded_bugs', 'loaded_bugs_text']:
                if key in st.session_state:
                    del st.session_state[key]
            if 'last_result_hash' in st.session_state:
                del st.session_state.last_result_hash
            st.rerun()
    
    
        # Footer
        st.divider()
        st.markdown(f'<p class="footer">{APP_CONFIG["app_name"]} v{APP_CONFIG["version"]}</p>', unsafe_allow_html=True)
    
    
with main_col:
    try:
        _append_ui_log("render_main_start", {"mode": mode})
        render_main_workspace(mode)
        _append_ui_log("render_main_done", {"mode": mode})
    except Exception as exc:
        _append_ui_log("render_main_error", {"mode": mode, "error": str(exc)})
        st.error(f"Main workspace render failed: {exc}")
        st.exception(exc)

with assistant_col:
    try:
        _append_ui_log("render_assistant_start", {})
        render_assistant_panel()
        _append_ui_log("render_assistant_done", {})
    except Exception as exc:
        _append_ui_log("render_assistant_error", {"error": str(exc)})
        st.error(f"Assistant panel render failed: {exc}")
        st.exception(exc)
