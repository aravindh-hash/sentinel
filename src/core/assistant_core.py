"""Core assistant logic for deterministic bug analysis and stable prompt handling.

This module keeps the chat policy, bug filtering, and deterministic answers
independent from Streamlit state so the UI can stay thin and easier to test.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from difflib import SequenceMatcher


def fuzzy_match(query: str, candidates: list[str], threshold: float = 0.75) -> list[str]:
    """Find candidates that fuzzy-match the query string.
    
    Args:
        query: The string to match (e.g., "paymnets" or "Alce Smith")
        candidates: List of valid values to match against (e.g., ["payments", "auth"])
        threshold: Similarity threshold (0.0-1.0). Default 0.75 catches most typos.
    
    Returns:
        List of matching candidates, sorted by similarity.
    """
    if not query or not candidates:
        return []
    
    query_lower = query.lower().strip()
    matches: list[tuple[float, str]] = []
    
    for candidate in candidates:
        candidate_lower = str(candidate).lower().strip()
        # Exact match gets highest priority
        if query_lower == candidate_lower:
            matches.append((1.0, candidate))
        else:
            # Fuzzy similarity
            similarity = SequenceMatcher(None, query_lower, candidate_lower).ratio()
            if similarity >= threshold:
                matches.append((similarity, candidate))
    
    # Sort by similarity descending, return unique candidates
    matches.sort(reverse=True)
    seen: set[str] = set()
    result: list[str] = []
    for _, candidate in matches:
        if candidate not in seen:
            result.append(candidate)
            seen.add(candidate)
    return result


def normalize_question_text(question: str) -> str:
    """Normalize a question for stable caching and comparison."""
    return re.sub(r"\s+", " ", (question or "").strip().lower())


def bug_dataset_signature(bugs: list[dict]) -> str:
    """Create a compact signature for a loaded bug dataset."""
    keys = [str(bug.get("key", "")).strip().upper() for bug in bugs if bug.get("key")]
    return f"{len(keys)}:{'|'.join(keys[:40])}"


def assistant_context_signature(mode: str, bug_scope: str, cached_scope: str, cached_bugs: list[dict]) -> tuple:
    """Create a stable signature for the current assistant answer context."""
    return (
        mode,
        (bug_scope or "").strip().lower(),
        (cached_scope or "").strip().lower(),
        bug_dataset_signature(cached_bugs) if mode == "bugs" else "",
    )


def build_recent_chat_context(messages: list[dict], limit: int = 8) -> str:
    """Build a compact chat transcript for prompt continuity."""
    if not messages:
        return ""

    lines = []
    for item in messages[-limit:]:
        role = item.get("role", "user").strip().lower()
        content = (item.get("content") or "").strip()
        if not content:
            continue
        speaker = "User" if role == "user" else "Assistant"
        lines.append(f"{speaker}: {content[:320]}")
    return "\n".join(lines)


def _infer_followup_status_from_context(question: str, conversation_context: str = "") -> str | None:
    """Infer open/closed/fixed intent for short follow-up listing prompts."""
    q = (question or "").strip().lower()
    if not q or not conversation_context:
        return None

    asks_listing = bool(re.search(r"\b(show|list|give)\b", q)) or ("all" in q and ("bug" in q or "bugs" in q))
    referential = bool(re.search(r"\b(them|those|these|ones|it)\b", q))
    if not asks_listing or not referential:
        return None

    if re.search(r"\b(open|opened|unresolved|active|closed|resolved|done|fixed)\b", q):
        return None

    transcript = (conversation_context or "").lower()

    if "assistant: open bugs in" in transcript or "user: how many bugs are open" in transcript:
        return "open"
    if "assistant: closed bugs in" in transcript or "user: how many bugs are closed" in transcript:
        return "closed"
    if "assistant: fixed bugs in" in transcript or "user: how many bugs are fixed" in transcript:
        return "fixed"

    return None


def _infer_followup_priorities_from_context(question: str, conversation_context: str = "") -> list[str]:
    """Infer priority intent for short referential follow-up prompts.

    Example:
    - Q1: "how many high priority bugs?"
    - Q2: "give me all open ones"
    Q2 should inherit "high priority" when no explicit priority is provided.
    """
    q = (question or "").strip().lower()
    transcript = (conversation_context or "").lower()
    if not q or not transcript:
        return []

    referential = bool(re.search(r"\b(them|those|these|ones|it)\b", q))
    asks_listing = bool(re.search(r"\b(show|list|give|display|which)\b", q))
    asks_count = bool(re.search(r"\b(how\s+many|count|counts|number\s+of|total)\b", q))
    if not referential or not (asks_listing or asks_count):
        return []

    # If user explicitly asked priority in this turn, do not infer.
    if extract_requested_priorities(q):
        return []

    ordered_aliases = [
        ("high priority", "High"),
        ("highest priority", "Highest"),
        ("critical", "Critical"),
        ("major", "Major"),
        ("medium", "Medium"),
        ("low", "Low"),
        ("blocker", "Blocker"),
        ("p1", "Blocker"),
    ]

    # Choose the latest mentioned priority in conversation text.
    best_idx = -1
    best_priority = ""
    for token, normalized in ordered_aliases:
        idx = transcript.rfind(token)
        if idx > best_idx:
            best_idx = idx
            best_priority = normalized

    return [best_priority] if best_idx >= 0 and best_priority else []


def extract_query_terms(question: str) -> list[str]:
    """Extract lightweight search terms from the question."""
    stopwords = {
        "how", "what", "which", "when", "where", "show", "give", "get", "find", "tell", "about",
        "bugs", "bug", "ticket", "jira", "issue", "issues", "root", "related", "all", "with",
        "that", "this", "have", "from", "into", "then", "they", "their", "there", "team",
        "manager", "managers", "count", "counts", "many", "much", "open", "closed", "fixed",
        "raised", "sprint", "labels", "label", "particular", "summary", "report", "reports",
    }
    terms = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", (question or "").lower()):
        if token not in stopwords and token not in terms:
            terms.append(token)
    return terms[:5]


def extract_requested_sprints(question: str, root_ticket: dict | None, bugs: list[dict] | None = None) -> list[str]:
    """Extract sprint filters from the question using fuzzy matching.
    
    Args:
        question: The user question
        root_ticket: Optional root ticket context
        bugs: List of bug dicts to extract actual sprint values from (for fuzzy matching)
    """
    lowered = (question or "").lower()
    sprints: list[str] = []

    if root_ticket and ("this sprint" in lowered or "same sprint" in lowered or "current sprint" in lowered):
        root_sprint = str(root_ticket.get("sprint") or "").strip()
        if root_sprint:
            sprints.append(root_sprint)

    sprint_chunks = re.findall(r"sprints?\s*[:\-]?\s*([^\n.!?]+)", lowered, re.IGNORECASE)
    for chunk in sprint_chunks:
        numbers = re.findall(r"\b\d+\b", chunk)
        for num in numbers:
            if num not in sprints:
                sprints.append(num)

    only_match = re.search(r"\bonly\s+(\d+)\b", lowered)
    if only_match:
        sprint_num = only_match.group(1)
        if sprint_num not in sprints:
            sprints.append(sprint_num)
    
    # Apply fuzzy matching if bugs provided and we have requested sprints
    if sprints and bugs:
        all_sprints: list[str] = []
        for bug in bugs:
            sprint = str(bug.get("sprint", "")).strip()
            if sprint:
                all_sprints.append(sprint)
        
        # Fuzzy match each requested sprint against known sprints
        matched_sprints: list[str] = []
        for req_sprint in sprints:
            fuzzy_matches = fuzzy_match(req_sprint, all_sprints, threshold=0.75)
            if fuzzy_matches:
                matched_sprints.extend(fuzzy_matches)
            else:
                # Keep original if no fuzzy match found
                matched_sprints.append(req_sprint)
        sprints = matched_sprints
        
        # Deduplicate
        seen: set[str] = set()
        result: list[str] = []
        for sprint in sprints:
            if sprint not in seen:
                result.append(sprint)
                seen.add(sprint)
        sprints = result

    return sprints


def extract_recent_sprint_window(question: str) -> int | None:
    """Extract relative sprint window requests like 'last 2 sprints'."""
    lowered = (question or "").lower()
    match = re.search(r"\b(?:last|past|recent)\s+(\d+)\s+sprints?\b", lowered)
    if match:
        value = int(match.group(1))
        if value > 0:
            return min(value, 12)

    if re.search(r"\b(?:last|latest|current|recent)\s+sprint\b", lowered):
        return 1

    return None


def _sprint_sort_key(sprint_value: str) -> tuple[int, int, str]:
    """Sort sprints by numeric token descending, then by recency fallback."""
    raw = str(sprint_value or "").strip()
    if not raw:
        return (0, -1, "")
    match = re.search(r"(\d+)(?!.*\d)", raw)
    if not match:
        return (0, -1, raw.lower())
    return (1, int(match.group(1)), raw.lower())


def resolve_recent_sprints(bugs: list[dict], window: int) -> list[str]:
    """Resolve most recent unique sprint labels from bug data."""
    if not bugs or window <= 0:
        return []

    unique: list[str] = []
    seen: set[str] = set()
    for bug in bugs:
        sprint = str(bug.get("sprint") or "").strip()
        if sprint and sprint not in seen:
            unique.append(sprint)
            seen.add(sprint)

    if not unique:
        return []

    unique.sort(key=_sprint_sort_key, reverse=True)
    return unique[:window]


def bug_matches_requested_sprint(bug: dict, requested_sprints: list[str]) -> bool:
    """Return True when a bug sprint matches any requested sprint token/number."""
    sprint_value = str(bug.get("sprint") or "")
    sprint_lower = sprint_value.lower()
    for requested in requested_sprints:
        candidate = str(requested or "").strip().lower()
        if not candidate:
            continue
        if candidate.isdigit():
            if re.search(rf"\b{re.escape(candidate)}\b", sprint_lower):
                return True
        elif candidate in sprint_lower:
            return True
    return False


def extract_requested_labels(question: str, root_ticket: dict | None) -> list[str]:
    """Extract label filters requested in the question."""
    lowered = (question or "").lower()
    if root_ticket and ("same label" in lowered or "same labels" in lowered):
        return root_ticket.get("labels", [])

    match = re.search(r"labels?\s+[\"\']?([A-Za-z0-9_\-, ]+)", question, re.IGNORECASE)
    if not match:
        return []

    label_text = match.group(1).strip()
    if not label_text:
        return []

    labels = [label.strip() for label in label_text.split(",") if label.strip()]
    return labels[:5]


def auto_correct_query(question: str) -> str:
    """Auto-correct common typos and informal language in user questions.
    
    Common patterns: 
    - priorty/priroity/priroties -> priority/priorities
    - bug/bugs -> bugs, issues -> issues
    - whats -> what's, hows -> how's
    - assined -> assigned, componnet -> component
    """
    corrected = (question or "").strip()
    
    typo_map = {
        r'\bprioity\b': 'priority',
        r'\bpriroity\b': 'priority',
        r'\bpriroities\b': 'priorities',
        r'\bassined\b': 'assigned',
        r'\bcomponet\b': 'component',
        r'\bcomponets\b': 'components',
        r'\bstatsu\b': 'status',
        r'\bspirnt\b': 'sprint',
        r'\bticket\b': 'ticket',
        r'\btickets\b': 'tickets',
        r'\bdefects\b': 'bugs',
        r'\bissues\b': 'bugs',
        r'\bwhats\b': "what's",
        r'\bhows\b': "how's",
        r'\bwhos\b': "who's",
        r'\bwhys\b': "why's",
        r'\bcant\b': "can't",
        r'\bdont\b': "don't",
        r'\bisnt\b': "isn't",
    }
    
    for typo_pattern, correction in typo_map.items():
        corrected = re.sub(typo_pattern, correction, corrected, flags=re.IGNORECASE)
    
    return corrected


def extract_requested_priorities(question: str) -> list[str]:
    """Extract requested priority values from the question, including common typos."""
    lowered = (question or "").lower()
    priorities: list[str] = []
    aliases = {
        "critical": "Critical",
        "critial": "Critical",
        "highest": "Highest",
        "high": "High",
        "major": "Major",
        "priroity": "High",
        "priroities": "High",
        "medium": "Medium",
        "low": "Low",
        "lowest": "Lowest",
        "blocker": "Blocker",
    }

    for token, normalized in aliases.items():
        if re.search(rf"\b{re.escape(token)}\b", lowered):
            priorities.append(normalized)

    seen: list[str] = []
    for priority in priorities:
        if priority not in seen:
            seen.append(priority)
    return seen


def extract_requested_assignees(question: str, bugs: list[dict] | None = None) -> list[str]:
    """Extract requested assignee/owner filters from the question using fuzzy matching.
    
    Args:
        question: The user question
        bugs: List of bug dicts to extract actual assignee values from (for fuzzy matching)
    """
    lowered = (question or "").lower()
    if "unassigned" in lowered:
        return ["__unassigned__"]

    patterns = [
        r"(?:owner|assignee)\s+([a-z][a-z0-9 ._-]+?)(?=\s+(?:component|components|sprint|label|labels|priority|priorities|bug|bugs|issues?)\b|[.?!,]|$)",
        r"assigned\s+to\s+([a-z][a-z0-9 ._-]+?)(?=\s+(?:component|components|sprint|label|labels|priority|priorities|bug|bugs|issues?)\b|[.?!,]|$)",
    ]
    results: list[str] = []
    for pattern in patterns:
        match = re.search(pattern, lowered, re.IGNORECASE)
        if match:
            value = match.group(1).strip(" .,!?")
            if value:
                results.append(value)
    
    # Apply fuzzy matching if bugs provided
    if results and bugs:
        assignees: list[str] = []
        for bug in bugs:
            assignee = str(bug.get("assignee", "")).strip()
            if assignee:
                assignees.append(assignee)
        
        # Fuzzy match each result against known assignees
        matched_results: list[str] = []
        for result in results:
            fuzzy_matches = fuzzy_match(result, assignees, threshold=0.75)
            if fuzzy_matches:
                matched_results.extend(fuzzy_matches)
            else:
                # Keep original if no fuzzy match found
                matched_results.append(result)
        results = matched_results
    
    seen: list[str] = []
    for result in results:
        if result not in seen:
            seen.append(result)
    return seen


def extract_requested_components(question: str, bugs: list[dict] | None = None) -> list[str]:
    """Extract requested component filters from the question using fuzzy matching.
    
    Args:
        question: The user question
        bugs: List of bug dicts to extract actual component values from (for fuzzy matching)
    """
    match = re.search(r"components?\s+[\"\']?([A-Za-z0-9_\-, ]+?)(?:\s+bugs?\b|\s+issues?\b|[.?!]|$)", question or "", re.IGNORECASE)
    if not match:
        return []

    component_text = match.group(1).strip()
    if not component_text:
        return []

    requested_components = [item.strip() for item in component_text.split(",") if item.strip()][:5]
    
    # Apply fuzzy matching if bugs provided
    if requested_components and bugs:
        all_components: list[str] = []
        for bug in bugs:
            bug_components = bug.get("components", []) or []
            if bug_components:
                all_components.extend(str(comp).strip() for comp in bug_components)
        
        # Fuzzy match each requested component against known components
        matched_components: list[str] = []
        for req_comp in requested_components:
            fuzzy_matches = fuzzy_match(req_comp, all_components, threshold=0.75)
            if fuzzy_matches:
                matched_components.extend(fuzzy_matches)
            else:
                # Keep original if no fuzzy match found
                matched_components.append(req_comp)
        requested_components = matched_components
    
    # Deduplicate
    seen: set[str] = set()
    result: list[str] = []
    for comp in requested_components:
        if comp not in seen:
            result.append(comp)
            seen.add(comp)
    return result


def _group_counts(values: list[str], empty_label: str = "None") -> list[tuple[str, int]]:
    """Count grouped values and return them in descending frequency order."""
    counts: dict[str, int] = {}
    for value in values:
        label = (value or "").strip() or empty_label
        counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))


def _top_component_counts(bugs: list[dict]) -> list[tuple[str, int]]:
    """Return component counts across the provided bugs."""
    components: list[str] = []
    for bug in bugs:
        bug_components = bug.get("components", []) or []
        if bug_components:
            components.extend(str(component) for component in bug_components)
        else:
            components.append("None")
    return _group_counts(components)


def _top_sprint_counts(bugs: list[dict]) -> list[tuple[str, int]]:
    """Return sprint counts across the provided bugs."""
    return _group_counts([str(bug.get("sprint") or "No sprint") for bug in bugs], empty_label="No sprint")


def _top_assignee_counts(bugs: list[dict]) -> list[tuple[str, int]]:
    """Return assignee counts across the provided bugs."""
    return _group_counts([str(bug.get("assignee") or "Unassigned") for bug in bugs], empty_label="Unassigned")


def _top_priority_counts(bugs: list[dict]) -> list[tuple[str, int]]:
    """Return priority counts across the provided bugs."""
    return _group_counts([str(bug.get("priority") or "Unknown") for bug in bugs], empty_label="Unknown")


def _parse_jira_datetime(value: str | None) -> datetime | None:
    """Parse JIRA datetime strings safely into timezone-aware UTC datetimes."""
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None

    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _calculate_resolution_hours(bug: dict) -> float | None:
    """Calculate time-to-resolution in hours when timestamps are available."""
    created_dt = _parse_jira_datetime(bug.get("created"))
    resolved_dt = _parse_jira_datetime(bug.get("resolutiondate"))
    if not created_dt or not resolved_dt:
        return None

    delta_hours = (resolved_dt - created_dt).total_seconds() / 3600.0
    if delta_hours < 0:
        return None
    return delta_hours


def _percentile(sorted_values: list[float], percentile: float) -> float:
    """Return percentile using nearest-rank style interpolation."""
    if not sorted_values:
        return 0.0
    if percentile <= 0:
        return sorted_values[0]
    if percentile >= 100:
        return sorted_values[-1]

    rank = (percentile / 100.0) * (len(sorted_values) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_values) - 1)
    weight = rank - low
    return (sorted_values[low] * (1.0 - weight)) + (sorted_values[high] * weight)


def _infer_bug_area(bug: dict) -> str:
    """Infer a stable product area label for hotspot analysis."""
    components = [str(c).strip() for c in (bug.get("components") or []) if str(c).strip()]
    if components:
        return components[0]

    text = " ".join([
        str(bug.get("summary") or ""),
        str(bug.get("description") or ""),
        " ".join(bug.get("labels") or []),
    ]).lower()

    keyword_map = [
        ("Dashboard", ["dashboard", "widget", "panel"]),
        ("Metrics", ["metric", "sla", "availability", "prometheus", "kpi"]),
        ("Logs", ["log", "504", "timeout", "loading"]),
        ("Alerts", ["alert", "red block", "alarm", "incident"]),
        ("UI", ["ui", "dropdown", "pagination", "navigation", "blank row", "layout"]),
        ("Data Sync", ["smartsheet", "sync", "mismatch", "cicd", "production", "import"]),
        ("Timeline", ["timeline", "history", "trend"]),
        ("Auth/Access", ["auth", "permission", "role", "access", "login"]),
        ("API/Backend", ["api", "backend", "service", "endpoint", "query"]),
    ]

    for label, keywords in keyword_map:
        if any(keyword in text for keyword in keywords):
            return label

    return "Uncategorized"


def _top_area_counts(bugs: list[dict]) -> list[tuple[str, int]]:
    """Return inferred product area counts for bug hotspot analysis."""
    areas = [_infer_bug_area(bug) for bug in bugs]
    return _group_counts(areas, empty_label="Uncategorized")


def normalize_bug_counts(bugs: list[dict]) -> dict:
    """Return simple counts for open, closed, and fixed bugs."""
    counts = {
        "total": len(bugs),
        "open": 0,
        "closed": 0,
        "fixed": 0,
    }

    closed_statuses = {"closed", "resolved", "done", "fixed"}
    fixed_values = {"fixed", "done"}

    for bug in bugs:
        status = str(bug.get("status", "")).strip().lower()
        resolution = str(bug.get("resolution", "")).strip().lower()

        if status in closed_statuses:
            counts["closed"] += 1
        else:
            counts["open"] += 1

        if resolution in fixed_values or status == "fixed":
            counts["fixed"] += 1

    return counts


def filter_bugs_for_question(bugs: list[dict], question: str, root_ticket: dict | None) -> list[dict]:
    """Filter bugs by sprint and labels, without doing topic narrowing."""
    # Auto-correct typos in the question first so all filter extraction benefits
    corrected_question = auto_correct_query(question)
    
    filtered = bugs

    requested_sprints = extract_requested_sprints(corrected_question, root_ticket, bugs)
    if not requested_sprints:
        recent_window = extract_recent_sprint_window(corrected_question)
        if recent_window:
            requested_sprints = resolve_recent_sprints(bugs, recent_window)
    if requested_sprints:
        filtered = [bug for bug in filtered if bug_matches_requested_sprint(bug, requested_sprints)]

    requested_labels = extract_requested_labels(corrected_question, root_ticket)
    if requested_labels:
        filtered = [
            bug for bug in filtered
            if any(label.lower() in [item.lower() for item in bug.get("labels", [])] for label in requested_labels)
        ]

    requested_priorities = extract_requested_priorities(corrected_question)
    if requested_priorities:
        lowered_question = (corrected_question or "").lower()
        requested_priority_set = {priority.lower() for priority in requested_priorities}
        filtered = [
            bug for bug in filtered
            if str(bug.get("priority", "")).strip().lower() in requested_priority_set
        ]

        # If the user asks for high priority but this Jira uses adjacent labels (e.g., Highest/Major),
        # widen only when exact High yields no results.
        if not filtered and "high priority" in lowered_question and "only high" not in lowered_question:
            widened_priority_set = requested_priority_set | {
                "highest", "major", "critical", "blocker", "p1", "sev1", "sev2"
            }
            filtered = [
                bug for bug in bugs
                if str(bug.get("priority", "")).strip().lower() in widened_priority_set
            ]

    requested_assignees = extract_requested_assignees(corrected_question, bugs)
    if requested_assignees:
        requested_assignee_set = {assignee.lower() for assignee in requested_assignees}
        filtered = [
            bug for bug in filtered
            if (
                ("__unassigned__" in requested_assignee_set and not str(bug.get("assignee", "")).strip())
                or any(assignee in str(bug.get("assignee", "")).strip().lower() for assignee in requested_assignee_set if assignee != "__unassigned__")
            )
        ]

    requested_components = extract_requested_components(corrected_question, bugs)
    if requested_components:
        requested_component_set = {component.lower() for component in requested_components}
        filtered = [
            bug for bug in filtered
            if any(component.lower() in requested_component_set for component in bug.get("components", []))
        ]

    return filtered


def filter_bugs_with_topic_terms(bugs: list[dict], question: str, root_ticket: dict | None) -> list[dict]:
    """Apply structured filtering followed by lightweight topic narrowing."""
    filtered = filter_bugs_for_question(bugs, question, root_ticket)

    query_terms = extract_query_terms(question)
    if query_terms:
        narrowed = []
        for bug in filtered:
            haystack = " ".join([
                bug.get("summary", ""),
                bug.get("description", ""),
                " ".join(bug.get("labels", [])),
                " ".join(bug.get("components", [])),
                bug.get("sprint", ""),
            ]).lower()
            if any(term in haystack for term in query_terms):
                narrowed.append(bug)
        if narrowed:
            filtered = narrowed

    return filtered


def question_requests_bug_details(question: str) -> bool:
    """Return True when user explicitly asks for bug-level explanation/details."""
    q = (question or "").lower()
    detail_signals = [
        "explain", "details", "detail", "description", "root cause", "why",
        "reason", "analysis", "impact", "steps", "repro", "reproduce",
        "summary of", "tell me about", "what is this bug",
    ]
    return any(signal in q for signal in detail_signals)


def question_requests_kb_context(question: str) -> bool:
    """Return True when the user explicitly asks for docs/KB-backed explanation."""
    q = (question or "").lower()
    kb_signals = [
        "knowledge base", "kb", "documentation", "docs", "confluence",
        "design doc", "architecture", "spec", "reference", "source",
    ]
    return any(signal in q for signal in kb_signals)


def build_bug_rows_for_prompt(bugs: list[dict], include_details: bool, limit: int = 120) -> list[str]:
    """Build compact or detailed bug rows for the LLM prompt."""
    rows = []
    for bug in bugs[:limit]:
        base = (
            f"{bug.get('key', 'BUG')}: {bug.get('summary', 'Untitled')}\n"
            f"Status: {bug.get('status', 'Unknown')} | Priority: {bug.get('priority', 'Unknown')} | "
            f"Sprint: {bug.get('sprint') or 'No sprint'} | Resolution: {bug.get('resolution') or 'Unresolved'}\n"
            f"Labels: {', '.join(bug.get('labels', [])) or 'None'} | Components: {', '.join(bug.get('components', [])) or 'None'}"
        )
        if include_details:
            base += f"\nDescription: {(bug.get('description') or '')[:500]}"
        rows.append(base)
    return rows


def question_requests_provenance(question: str) -> bool:
    """Return True when user asks for source/trust/explainability metadata."""
    q = (question or "").lower()
    signals = [
        "source", "provenance", "how calculated", "how did you", "why this count",
        "show calculation", "trust", "confidence", "bug_ids used", "ids used",
    ]
    return any(signal in q for signal in signals)


def format_bug_query_provenance(payload: dict) -> str:
    """Format deterministic provenance payload as concise markdown text."""
    if not payload:
        return ""
    source = payload.get("count_source", "unknown")
    bug_ids = payload.get("bug_ids_used") or []
    filters = payload.get("filters_applied") or {}
    priorities = filters.get("priorities") or []
    sampled = ", ".join(bug_ids[:10]) if bug_ids else "none"
    suffix = "" if len(bug_ids) <= 10 else f" (+{len(bug_ids) - 10} more)"
    pr_text = ", ".join(priorities) if priorities else "none"
    return (
        "\n\nProvenance:\n"
        f"- count source: {source}\n"
        f"- bug_ids used: {sampled}{suffix}\n"
        f"- priority filters: {pr_text}"
    )


def classify_bug_query_intent(question: str, conversation_context: str = "") -> str:
    """Classify bug query into deterministic or analysis intents.

    Intents:
    - COUNT
    - LIST
    - FOLLOWUP_COUNT
    - ANALYSIS
    - UNKNOWN
    """
    q = auto_correct_query(question).lower().strip()
    if not q:
        return "UNKNOWN"

    asks_count = bool(re.search(r"\b(how\s+many|count|counts|number\s+of|total)\b", q))
    asks_list = bool(re.search(r"\b(show|list|give|display|which)\b", q)) or "bug ids" in q
    referential = bool(re.search(r"\b(out\s+of\s+those|among\s+them|of\s+them|those|them|these)\b", q))
    asks_analysis = any(token in q for token in [
        "why", "reason", "cause", "root cause", "analysis", "trend", "pattern", "impact", "recommend",
        "summarise", "summarize", "summary", "overview", "breakdown", "insights",
    ])
    # If "summarise/summarize/summary" is present, always escalate to ANALYSIS regardless of "give/show".
    if asks_analysis:
        asks_list = False

    if asks_count and referential:
        return "FOLLOWUP_COUNT"
    if asks_count and not asks_analysis:
        return "COUNT"
    if asks_list and not asks_analysis:
        return "LIST"
    if asks_analysis:
        return "ANALYSIS"

    # Inherit follow-up count intent from chat transcript when user asks short referential prompts.
    inferred = _infer_followup_status_from_context(question, conversation_context)
    if inferred and referential:
        return "FOLLOWUP_COUNT"

    return "UNKNOWN"


def _filter_bugs_by_status_for_question(bugs: list[dict], question: str, conversation_context: str = "") -> list[dict]:
    """Apply open/closed/fixed status filtering inferred from question and context."""
    q = (question or "").lower()
    asks_open = bool(re.search(r"\b(open|opened|unresolved|active)\b", q))
    asks_closed = bool(re.search(r"\b(closed|resolved|done)\b", q))
    asks_fixed = bool(re.search(r"\bfixed\b", q))

    inferred_status = _infer_followup_status_from_context(question, conversation_context)
    if inferred_status == "open":
        asks_open = True
    elif inferred_status == "closed":
        asks_closed = True
    elif inferred_status == "fixed":
        asks_fixed = True

    if not (asks_open or asks_closed or asks_fixed):
        return bugs

    filtered = []
    for bug in bugs:
        status = str(bug.get("status", "")).strip().lower()
        resolution = str(bug.get("resolution", "")).strip().lower()
        is_closed = status in {"closed", "resolved", "done", "fixed"}
        is_fixed = resolution in {"fixed", "done"} or status == "fixed"
        is_open = not is_closed

        if (asks_open and is_open) or (asks_closed and is_closed) or (asks_fixed and is_fixed):
            filtered.append(bug)
    return filtered


def execute_deterministic_bug_query(
    question: str,
    bugs: list[dict],
    scope_label: str,
    format_jira_link,
    conversation_context: str = "",
) -> dict | None:
    """Execute COUNT/LIST/FOLLOWUP bug queries deterministically.

    Returns metadata-rich payload for provenance when deterministic execution applies,
    otherwise returns None so caller can continue with LLM analysis path.
    """
    intent = classify_bug_query_intent(question, conversation_context)
    if intent not in {"COUNT", "LIST", "FOLLOWUP_COUNT"}:
        return None

    corrected_question = auto_correct_query(question)
    candidate = filter_bugs_for_question(bugs, corrected_question, None)
    if not candidate:
        candidate = bugs
    candidate = _filter_bugs_by_status_for_question(candidate, corrected_question, conversation_context)

    requested_priorities = extract_requested_priorities(corrected_question)
    if not requested_priorities:
        requested_priorities = _infer_followup_priorities_from_context(corrected_question, conversation_context)
    if requested_priorities:
        requested_priority_set = {priority.lower() for priority in requested_priorities}
        narrowed = [
            bug for bug in candidate
            if str(bug.get("priority", "")).strip().lower() in requested_priority_set
        ]
        if narrowed:
            candidate = narrowed

    counts = normalize_bug_counts(candidate)
    bug_ids = [str(bug.get("key", "")).strip() for bug in candidate if bug.get("key")]

    if intent in {"COUNT", "FOLLOWUP_COUNT"}:
        q = corrected_question.lower()
        priority_prefix = ""
        if requested_priorities:
            priority_prefix = f"{', '.join(requested_priorities)} priority "
        if re.search(r"\b(open|opened|unresolved|active)\b", q):
            answer = f"Open {priority_prefix}bugs in {scope_label}: {counts['open']}"
        elif re.search(r"\b(closed|resolved|done)\b", q):
            answer = f"Closed {priority_prefix}bugs in {scope_label}: {counts['closed']}"
        elif re.search(r"\bfixed\b", q):
            answer = f"Fixed {priority_prefix}bugs in {scope_label}: {counts['fixed']}"
        elif requested_priorities:
            answer = f"{', '.join(requested_priorities)} priority bugs in {scope_label}: {counts['total']}"
        else:
            answer = (
                f"Bug counts for {scope_label}: total {counts['total']}, "
                f"open {counts['open']}, closed {counts['closed']}, fixed {counts['fixed']}."
            )

        return {
            "intent": intent,
            "answer": answer,
            "bug_ids_used": bug_ids,
            "count_source": "deterministic",
            "filters_applied": {
                "priorities": requested_priorities,
            },
        }

    if intent == "LIST":
        if not candidate:
            answer = f"No matching bugs found for {scope_label}."
        else:
            lines = []
            for bug in candidate[:30]:
                key = bug.get("key", "")
                summary = (bug.get("summary") or "").strip()
                status = (bug.get("status") or "").strip()
                priority = (bug.get("priority") or "").strip()
                link = format_jira_link(key)
                meta = " | ".join(filter(None, [status, priority]))
                line = f"- {link}: {summary}" + (f" ({meta})" if meta else "")
                lines.append(line)
            suffix = "" if len(candidate) <= 30 else f"\n(+{len(candidate) - 30} more)"
            answer = f"{len(candidate)} bugs for {scope_label}:\n" + "\n".join(lines) + suffix

        return {
            "intent": intent,
            "answer": answer,
            "bug_ids_used": bug_ids,
            "count_source": "deterministic",
            "filters_applied": {
                "priorities": requested_priorities,
            },
        }

    return None


def _extract_first_integer(text: str) -> int | None:
    """Extract first integer from text for lightweight answer validation."""
    match = re.search(r"\b(\d+)\b", text or "")
    return int(match.group(1)) if match else None


def validate_bug_answer_against_candidates(
    question: str,
    response: str,
    candidate_bugs: list[dict],
    scope_label: str,
) -> str:
    """Validate LLM bug response against deterministic counts and auto-correct obvious mismatches."""
    q = (question or "").lower()
    normalized_response = (response or "").lower()
    counts = normalize_bug_counts(candidate_bugs)
    first_number = _extract_first_integer(response)

    # Existing contradiction guard retained and strengthened with count mismatch checks.
    if re.search(r"\bno\s+open\s+bugs?\b", normalized_response) and counts["open"] > 0:
        return f"Open bugs in {scope_label}: {counts['open']}"
    if re.search(r"\bno\s+closed\s+bugs?\b", normalized_response) and counts["closed"] > 0:
        return f"Closed bugs in {scope_label}: {counts['closed']}"

    asks_count = bool(re.search(r"\b(how\s+many|count|counts|number\s+of|total)\b", q))
    if not asks_count or first_number is None:
        return response

    if re.search(r"\b(open|opened|unresolved|active)\b", q) and first_number != counts["open"]:
        return f"Open bugs in {scope_label}: {counts['open']}"
    if re.search(r"\b(closed|resolved|done)\b", q) and first_number != counts["closed"]:
        return f"Closed bugs in {scope_label}: {counts['closed']}"
    if re.search(r"\bfixed\b", q) and first_number != counts["fixed"]:
        return f"Fixed bugs in {scope_label}: {counts['fixed']}"
    if re.search(r"\b(total|overall|all\s+bugs|bugs)\b", q) and first_number != counts["total"]:
        return (
            f"Bug counts for {scope_label}: total {counts['total']}, "
            f"open {counts['open']}, closed {counts['closed']}, fixed {counts['fixed']}."
        )

    return response


def try_fast_bug_answer(
    question: str,
    bugs: list[dict],
    scope_label: str,
    format_jira_link,
    conversation_context: str = "",
    only_simple_counts: bool = False,
) -> str | None:
    """Handle simple bug questions locally without an LLM round trip.
    
    Args:
        only_simple_counts: If True, only return answers for basic count queries.
                           Otherwise, handle all deterministic patterns (for backward compatibility).
                           DEFAULT: Use False to preserve existing behavior in most calls.
                           SET True to let LLM handle complex queries with full reasoning.
    """
    q = (question or "").strip().lower()
    if not q:
        return None
    if q in {"hi", "hello", "hey", "hii", "hola", "yo", "sup", "ok", "okay", "start"}:
        return None

    structured_filtered = filter_bugs_for_question(bugs, question, None)
    compact_q = re.sub(r"[^a-z0-9]+", "", q)
    asks_count = (
        bool(re.search(r"\b(how\s+many|count|counts|number\s+of|total)\b", q))
        or 'howmany' in compact_q
        or 'wmany' in compact_q
        or ('total' in q and 'bug' in q)
    )
    
    # If only_simple_counts is True, skip all complex queries and defer to LLM
    if only_simple_counts:
        if not asks_count:
            return None
        # Even for counts, skip if there are reasoning keywords
        if any(kw in q for kw in ['why', 'reason', 'cause', 'trend', 'pattern', 'analysis', 'root', 'insight']):
            return None
    
    asks_open = bool(re.search(r"\b(open|opened|unresolved|active)\b", q))
    asks_closed = bool(re.search(r"\b(closed|resolved|done)\b", q))
    asks_fixed = bool(re.search(r"\bfixed\b", q))
    inferred_status = _infer_followup_status_from_context(question, conversation_context)
    if inferred_status == "open":
        asks_open = True
    elif inferred_status == "closed":
        asks_closed = True
    elif inferred_status == "fixed":
        asks_fixed = True
    asks_ids = any(token in q for token in ['bug ids', 'bug id', 'list ids', 'list bugs', 'show ids', 'which ids'])
    requested_sprints = extract_requested_sprints(question, None)
    recent_sprint_window = extract_recent_sprint_window(question)
    if not requested_sprints and recent_sprint_window:
        requested_sprints = resolve_recent_sprints(bugs, recent_sprint_window)
    requested_labels = extract_requested_labels(question, None)
    requested_priorities = extract_requested_priorities(question)
    requested_assignees = extract_requested_assignees(question)
    requested_components = extract_requested_components(question)
    asks_sprint_listing = bool(requested_sprints) and any(token in q for token in ['show', 'list', 'give', 'from', 'only'])
    if re.search(r"\bonly\s+\d+\b", q):
        asks_sprint_listing = True
    asks_listing = bool(re.search(r"\b(show|list|give)\b", q)) or ('all' in q and ('bug' in q or 'bugs' in q))
    asks_status_breakdown = any(token in q for token in ['group by status', 'status breakdown', 'by status'])
    asks_priority_breakdown = any(token in q for token in ['group by priority', 'priority breakdown', 'by priority', 'priority count', 'priority counts', 'count by priority'])
    asks_component_breakdown = any(token in q for token in ['group by component', 'component breakdown', 'by component'])
    asks_owner_breakdown = any(token in q for token in ['group by owner', 'group by assignee', 'by owner', 'by assignee'])
    asks_sprint_breakdown = any(token in q for token in ['group by sprint', 'by sprint', 'sprint trend', 'trend by sprint'])
    asks_focus_areas = any(token in q for token in ['focus areas', 'focus area', 'testing focus', 'where should we focus', 'what should we focus on'])
    asks_aging = any(token in q for token in ['aging', 'ageing', 'stale bugs', 'old bugs', 'bug age', 'aging report'])
    asks_resolution_time = any(token in q for token in ['time to resolve', 'resolution time', 'ttr', 'close time', 'mean time to resolve', 'mttr'])
    asks_hotspots = any(token in q for token in [
        'fractured area', 'fracture area', 'fractured areas', 'hotspot', 'hotspots',
        'problem area', 'problem areas', 'weak area', 'weak areas',
        'where more bugs', 'areas with more bugs', 'where are more bugs', 'most bugs area',
    ])
    asks_referential_priority_count = bool(requested_priorities) and any(
        token in q for token in ['out of which', 'among them', 'of these', 'of them', 'which is', 'which are']
    )

    target = structured_filtered
    if not target and not (requested_sprints or requested_labels or requested_priorities or requested_assignees or requested_components):
        target = bugs

    if (inferred_status in {'open', 'closed', 'fixed'}) and not (asks_open or asks_closed or asks_fixed):
        if inferred_status == 'open':
            target = [
                bug for bug in target
                if bug.get('status', '').strip().lower() not in {'closed', 'resolved', 'done', 'fixed'}
            ]
        elif inferred_status == 'closed':
            target = [
                bug for bug in target
                if bug.get('status', '').strip().lower() in {'closed', 'resolved', 'done', 'fixed'}
            ]
        else:
            target = [
                bug for bug in target
                if (
                    (bug.get('resolution', '').strip().lower() in {'fixed', 'done'})
                    or bug.get('status', '').strip().lower() == 'fixed'
                )
            ]

    counts = normalize_bug_counts(target)

    if asks_listing and (asks_open or asks_closed or asks_fixed):
        status_target = [
            bug for bug in target
            if (
                (asks_open and (bug.get('status', '').strip().lower() not in {'closed', 'resolved', 'done', 'fixed'}))
                or (asks_closed and (bug.get('status', '').strip().lower() in {'closed', 'resolved', 'done', 'fixed'}))
                or (asks_fixed and ((bug.get('resolution', '').strip().lower() in {'fixed', 'done'}) or bug.get('status', '').strip().lower() == 'fixed'))
            )
        ]
        if not status_target:
            return f"No matching bugs found for {scope_label}."
        lines = []
        for bug in status_target[:30]:
            key = bug.get('key', '')
            summary = (bug.get('summary') or '').strip()
            status_val = (bug.get('status') or '').strip()
            priority = (bug.get('priority') or '').strip()
            link = format_jira_link(key)
            meta = ' | '.join(filter(None, [status_val, priority]))
            lines.append(f"- {link}: {summary}" + (f" ({meta})" if meta else ""))
        suffix = '' if len(status_target) <= 30 else f"\n(+{len(status_target) - 30} more)"
        return f"{len(status_target)} bugs for {scope_label}:\n" + '\n'.join(lines) + suffix

    if asks_status_breakdown:
        by_status: dict[str, int] = {}
        for bug in target:
            status = (bug.get('status') or 'Unknown').strip() or 'Unknown'
            by_status[status] = by_status.get(status, 0) + 1
        ordered = sorted(by_status.items(), key=lambda item: item[1], reverse=True)
        lines = [f"{status}: {count}" for status, count in ordered[:8]]
        return (
            f"Status breakdown for {scope_label} ({counts['total']} bugs):\n"
            + '\n'.join([f"- {line}" for line in lines])
        )

    if asks_priority_breakdown:
        rows = [f"- {priority}: {count}" for priority, count in _top_priority_counts(target)[:8]]
        return f"Priority breakdown for {scope_label} ({counts['total']} bugs):\n" + "\n".join(rows)

    if requested_priorities and asks_referential_priority_count and not (asks_listing or asks_ids):
        rows = _top_priority_counts(target)
        if len(rows) == 1:
            priority, count = rows[0]
            return f"{priority} priority bugs in {scope_label}: {count}"
        lines = [f"- {priority}: {count}" for priority, count in rows[:8]]
        return f"Priority counts in {scope_label}:\n" + "\n".join(lines)

    if asks_hotspots:
        area_counts = _top_area_counts(target)
        if not area_counts:
            return f"I could not detect clear bug hotspots for {scope_label}."

        total = max(1, counts['total'])
        top_areas = area_counts[:5]
        lines = []
        for area, count in top_areas:
            pct = int(round((count / total) * 100))
            area_bugs = [b for b in target if _infer_bug_area(b) == area][:3]
            sample = ', '.join(format_jira_link(b.get('key')) for b in area_bugs if b.get('key'))
            sample_text = f" | samples: {sample}" if sample else ""
            lines.append(f"- {area}: {count} bugs ({pct}%){sample_text}")

        return (
            f"Top fractured areas for {scope_label} ({counts['total']} bugs analyzed):\n"
            + "\n".join(lines)
            + "\n\nRecommendation: Start with the top 2 areas for root-cause analysis and regression pack updates."
        )

    if asks_component_breakdown or asks_focus_areas:
        rows = [f"- {component}: {count}" for component, count in _top_component_counts(target)[:8]]
        header = "Top focus areas" if asks_focus_areas else "Component breakdown"
        return f"{header} for {scope_label} ({counts['total']} bugs):\n" + "\n".join(rows)

    if asks_aging:
        now_utc = datetime.now(timezone.utc)
        buckets = {
            '0-7d': 0,
            '8-30d': 0,
            '31-90d': 0,
            '90d+': 0,
            'unknown': 0,
        }

        for bug in target:
            created_dt = _parse_jira_datetime(bug.get('created'))
            if not created_dt:
                buckets['unknown'] += 1
                continue
            age_days = int((now_utc - created_dt).total_seconds() // 86400)
            if age_days <= 7:
                buckets['0-7d'] += 1
            elif age_days <= 30:
                buckets['8-30d'] += 1
            elif age_days <= 90:
                buckets['31-90d'] += 1
            else:
                buckets['90d+'] += 1

        return (
            f"Bug aging for {scope_label} ({counts['total']} bugs):\n"
            f"- 0-7d: {buckets['0-7d']}\n"
            f"- 8-30d: {buckets['8-30d']}\n"
            f"- 31-90d: {buckets['31-90d']}\n"
            f"- 90d+: {buckets['90d+']}\n"
            f"- Unknown age: {buckets['unknown']}"
        )

    if asks_resolution_time:
        resolution_hours = [h for h in (_calculate_resolution_hours(b) for b in target) if h is not None]
        if not resolution_hours:
            return (
                f"Resolution-time analysis for {scope_label}: insufficient timestamp data. "
                "Need both created and resolutiondate on resolved bugs."
            )

        resolution_hours.sort()
        median_hours = _percentile(resolution_hours, 50)
        p90_hours = _percentile(resolution_hours, 90)
        avg_hours = sum(resolution_hours) / len(resolution_hours)

        return (
            f"Time-to-resolution for {scope_label} ({len(resolution_hours)} resolved bugs):\n"
            f"- Average: {avg_hours / 24:.1f} days\n"
            f"- Median: {median_hours / 24:.1f} days\n"
            f"- P90: {p90_hours / 24:.1f} days"
        )

    if asks_owner_breakdown:
        rows = [f"- {owner}: {count}" for owner, count in _top_assignee_counts(target)[:8]]
        return f"Owner breakdown for {scope_label} ({counts['total']} bugs):\n" + "\n".join(rows)

    if asks_sprint_breakdown:
        rows = [f"- {sprint}: {count}" for sprint, count in _top_sprint_counts(target)[:8]]
        return f"Sprint trend for {scope_label} ({counts['total']} bugs):\n" + "\n".join(rows)

    if asks_count and (asks_open or asks_closed or asks_fixed):
        if asks_open:
            return f"Open bugs in {scope_label}: {counts['open']}"
        if asks_closed:
            return f"Closed bugs in {scope_label}: {counts['closed']}"
        return f"Fixed bugs in {scope_label}: {counts['fixed']}"

    if asks_open and not asks_ids:
        return f"Open bugs in {scope_label}: {counts['open']}"
    if asks_closed and not asks_ids:
        return f"Closed bugs in {scope_label}: {counts['closed']}"
    if asks_fixed and not asks_ids:
        return f"Fixed bugs in {scope_label}: {counts['fixed']}"

    if asks_count:
        return (
            f"Bug counts for {scope_label}: total {counts['total']}, "
            f"open {counts['open']}, closed {counts['closed']}, fixed {counts['fixed']}."
        )

    if recent_sprint_window and not (asks_listing or asks_ids):
        keys = [bug.get('key', '') for bug in target if bug.get('key')]
        recent_label = ', '.join(requested_sprints) if requested_sprints else f'last {recent_sprint_window} sprint(s)'
        sample_rows = [
            f"- {format_jira_link(bug.get('key'))} ({bug.get('sprint') or 'No sprint'})"
            for bug in target[:12] if bug.get('key')
        ]
        summary = (
            f"Loaded {len(target)} bug tickets from {recent_label} in {scope_label}."
            f"\nOpen: {counts['open']} | Closed: {counts['closed']} | Fixed: {counts['fixed']}"
        )
        if sample_rows:
            summary += "\n\nSample bug IDs:\n" + "\n".join(sample_rows)
        elif keys:
            linked = ', '.join(format_jira_link(key) for key in keys[:20])
            summary += f"\n\nBug IDs:\n{linked}"
        return summary

    filter_only_query = bool(requested_sprints or requested_labels or requested_priorities or requested_assignees or requested_components)
    if filter_only_query and not (asks_count or asks_listing or asks_ids):
        return (
            f"I found {counts['total']} matching bugs in {scope_label}. "
            "Would you like count details, bug IDs, or a breakdown by status/priority?"
        )

    token_count = len(re.findall(r"[A-Za-z0-9_\-]+", q))
    if token_count <= 3 and not re.search(r"\b(group|count|list|show|open|closed|fixed|trend|breakdown|focus)\b", q):
        return (
            "I can help quickly, but that request is ambiguous. "
            "Try one of these: 'count open bugs', 'list high priority bug ids', 'group by status', or 'bugs in last 2 sprints'."
        )

    if asks_listing and (requested_sprints or requested_labels or requested_priorities or requested_assignees or requested_components):
        if not target:
            return f"No matching bugs found for {scope_label}."
        lines = []
        for bug in target[:30]:
            key = bug.get('key', '')
            summary = (bug.get('summary') or '').strip()
            status_val = (bug.get('status') or '').strip()
            priority = (bug.get('priority') or '').strip()
            link = format_jira_link(key)
            meta = ' | '.join(filter(None, [status_val, priority]))
            lines.append(f"- {link}: {summary}" + (f" ({meta})" if meta else ""))
        suffix = '' if len(target) <= 30 else f"\n(+{len(target) - 30} more)"
        return f"{len(target)} bugs for {scope_label}:\n" + '\n'.join(lines) + suffix

    if asks_ids or asks_sprint_listing:
        keys = [bug.get('key', '') for bug in target if bug.get('key')]
        if not keys:
            return f"No matching bug IDs found for {scope_label}."
        linked = ', '.join(format_jira_link(key) for key in keys[:30])
        suffix = '' if len(keys) <= 30 else f"\n(+{len(keys) - 30} more)"
        return f"Matching bug IDs for {scope_label}:\n{linked}{suffix}"

    return None
