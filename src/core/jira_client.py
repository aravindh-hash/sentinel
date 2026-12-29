"""
JIRA Client for QA AI Copilot

Handles all JIRA API interactions including:
- Fetching tickets, epics, and stories
- Extracting comments and attachments
- Traversing linked issues and epic hierarchies
- Parsing Atlassian Document Format (ADF)
"""

import os
from base64 import b64encode
from copy import deepcopy
from functools import wraps
import threading
import time
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
from tenacity import retry, stop_after_attempt, wait_fixed, retry_if_exception_type
from loguru import logger

from config import JIRA_CONFIG, validate_jira_config


# =============================================================================
# Exceptions
# =============================================================================

class JiraError(Exception):
    """Base exception for JIRA-related errors."""
    pass

class JiraAuthError(JiraError):
    """Raised when authentication fails."""
    pass


class JiraNotFoundError(JiraError):
    """Raised when a ticket is not found."""
    pass


class JiraConnectionError(JiraError):
    """Raised when connection fails."""
    pass


# =============================================================================
# Lightweight In-Process Cache
# =============================================================================

# Cache lifetime in seconds. Set JIRA_CACHE_TTL=0 to disable.
JIRA_CACHE_TTL_SECONDS = int(os.getenv("JIRA_CACHE_TTL", "120"))
JIRA_DEEP_FETCH_WORKERS = int(os.getenv("JIRA_DEEP_FETCH_WORKERS", "4"))
_JIRA_CACHE: dict[tuple, tuple[float, object]] = {}
_JIRA_CACHE_LOCK = threading.Lock()


def _freeze_cache_value(value):
    """Convert nested values into hashable tuples for stable cache keys."""
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze_cache_value(v)) for k, v in value.items()))
    if isinstance(value, list):
        return tuple(_freeze_cache_value(v) for v in value)
    if isinstance(value, set):
        return tuple(sorted(_freeze_cache_value(v) for v in value))
    return value


def _cache_key(func_name: str, args: tuple, kwargs: dict) -> tuple:
    """Create a stable cache key from function name and arguments."""
    frozen_args = _freeze_cache_value(args)
    frozen_kwargs = _freeze_cache_value(kwargs)
    return func_name, frozen_args, frozen_kwargs


def ttl_cache(func):
    """Cache function outputs for a short TTL to reduce repeated JIRA calls."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if JIRA_CACHE_TTL_SECONDS <= 0:
            return func(*args, **kwargs)

        key = _cache_key(func.__name__, args, kwargs)
        now = time.monotonic()

        with _JIRA_CACHE_LOCK:
            cached = _JIRA_CACHE.get(key)
            if cached:
                expires_at, value = cached
                if now < expires_at:
                    return deepcopy(value)
                _JIRA_CACHE.pop(key, None)

        value = func(*args, **kwargs)

        with _JIRA_CACHE_LOCK:
            _JIRA_CACHE[key] = (now + JIRA_CACHE_TTL_SECONDS, deepcopy(value))

        return value

    return wrapper


# =============================================================================
# Authentication
# =============================================================================

def get_auth_headers() -> dict:
    """
    Create JIRA Basic Auth headers.
    
    Returns:
        Dict with authorization headers
    
    Raises:
        JiraAuthError: If credentials are not configured
    """
    email = JIRA_CONFIG["email"]
    token = JIRA_CONFIG["token"]
    
    if not email or not token:
        raise JiraAuthError(
            "JIRA credentials not configured. "
            "Set JIRA_EMAIL and JIRA_TOKEN in .env file"
        )
    
    credentials = f"{email}:{token}"
    encoded = b64encode(credentials.encode("utf-8")).decode("utf-8")
    
    return {
        "Authorization": f"Basic {encoded}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _jira_search_endpoints(base_url: str) -> list[str]:
    """Return search endpoints in preferred fallback order."""
    root = (base_url or "").rstrip("/")
    return [
        f"{root}/rest/api/3/search",
        f"{root}/rest/api/3/search/jql",
    ]


def _post_jira_search(client: httpx.Client, base_url: str, payload: dict) -> httpx.Response:
    """POST a JQL search request with endpoint fallback for 410 responses."""
    last_response: httpx.Response | None = None
    endpoints = _jira_search_endpoints(base_url)

    for idx, endpoint in enumerate(endpoints):
        response = client.post(endpoint, headers=get_auth_headers(), json=payload)
        last_response = response

        if response.status_code == 410 and idx < len(endpoints) - 1:
            logger.warning(
                f"JIRA search endpoint returned 410 Gone: {endpoint}. Trying fallback endpoint."
            )
            continue

        return response

    # Should not happen, but keep a safe fallback return/raise path.
    if last_response is None:
        raise JiraError("JIRA search failed before receiving a response")
    return last_response


# =============================================================================
# ADF Parsing
# =============================================================================

def extract_text_from_adf(node: dict | list | None) -> str:
    """
    Extract plain text from Atlassian Document Format (ADF).
    
    Handles nested structures common in JIRA descriptions and comments.
    
    Args:
        node: ADF node (dict, list, or None)
    
    Returns:
        Extracted plain text
    """
    if node is None:
        return ""
    
    if isinstance(node, str):
        return node
    
    if isinstance(node, list):
        return " ".join(extract_text_from_adf(item) for item in node)
    
    if isinstance(node, dict):
        # Text node
        if node.get("type") == "text":
            return node.get("text", "")
        
        # Code block
        if node.get("type") == "codeBlock":
            content = extract_text_from_adf(node.get("content", []))
            return f"\n```\n{content}\n```\n"
        
        # List items
        if node.get("type") in ("bulletList", "orderedList"):
            items = []
            for i, item in enumerate(node.get("content", []), 1):
                prefix = "- " if node.get("type") == "bulletList" else f"{i}. "
                items.append(prefix + extract_text_from_adf(item))
            return "\n".join(items)
        
        # Headings
        if node.get("type") == "heading":
            level = node.get("attrs", {}).get("level", 1)
            text = extract_text_from_adf(node.get("content", []))
            return f"\n{'#' * level} {text}\n"
        
        # Paragraph or other container
        result = []
        for child in node.get("content", []):
            result.append(extract_text_from_adf(child))
        return " ".join(filter(None, result))
    
    return ""


# =============================================================================
# Core Fetch Functions
# =============================================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(2),
    retry=retry_if_exception_type(JiraConnectionError),
    reraise=True,
)
@ttl_cache
def fetch_ticket(ticket_id: str) -> dict:
    """
    Fetch JIRA issue details.
    
    Args:
        ticket_id: JIRA issue key (e.g., "PROJ-123")
    
    Returns:
        Dict with ticket information
    
    Raises:
        JiraNotFoundError: If ticket doesn't exist
        JiraError: On other API errors
    """
    base_url = JIRA_CONFIG["base_url"]
    url = f"{base_url}/rest/api/3/issue/{ticket_id}"
    
    logger.info(f"Fetching JIRA ticket: {ticket_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            
            if response.status_code == 404:
                raise JiraNotFoundError(f"Ticket '{ticket_id}' not found")
            
            if response.status_code == 401:
                raise JiraAuthError("Invalid JIRA credentials")
            
            response.raise_for_status()
            issue = response.json()
            
    except httpx.ConnectError as e:
        raise JiraConnectionError(f"Cannot connect to JIRA at {base_url}") from e
    except httpx.TimeoutException as e:
        raise JiraConnectionError(f"JIRA request timed out") from e
    
    fields = issue.get("fields", {})
    
    # Extract acceptance criteria (common custom field names)
    acceptance_criteria = ""
    for field_name in ["customfield_10014", "customfield_10015", "acceptance_criteria"]:
        if fields.get(field_name):
            ac_field = fields[field_name]
            if isinstance(ac_field, dict):
                acceptance_criteria = extract_text_from_adf(ac_field)
            else:
                acceptance_criteria = str(ac_field)
            break
    
    ticket = {
        "key": issue.get("key", ticket_id),
        "summary": fields.get("summary", ""),
        "description": extract_text_from_adf(fields.get("description")),
        "status": fields.get("status", {}).get("name", "Unknown"),
        "priority": fields.get("priority", {}).get("name", "Medium"),
        "issue_type": fields.get("issuetype", {}).get("name", "Story"),
        "reporter": fields.get("reporter", {}).get("displayName", "") if fields.get("reporter") else "",
        "assignee": fields.get("assignee", {}).get("displayName", "") if fields.get("assignee") else "",
        "labels": fields.get("labels", []),
        "components": [c.get("name", "") for c in fields.get("components", [])],
        "acceptance_criteria": acceptance_criteria,
        "story_points": fields.get("customfield_10016"),  # Common story points field
        "sprint": _extract_sprint_name(fields),
        "created": fields.get("created", ""),
        "updated": fields.get("updated", ""),
    }
    
    logger.debug(f"Fetched ticket: {ticket['key']} - {ticket['summary'][:50]}...")
    return ticket


def _extract_sprint_name(fields: dict) -> str:
    """Extract sprint name from JIRA fields."""
    sprint_field = fields.get("customfield_10010")  # Common sprint field
    if sprint_field and isinstance(sprint_field, list) and sprint_field:
        sprint = sprint_field[0]
        if isinstance(sprint, dict):
            return sprint.get("name", "")
        elif isinstance(sprint, str) and "name=" in sprint:
            # Parse sprint string format
            import re
            match = re.search(r"name=([^,\]]+)", sprint)
            return match.group(1) if match else ""
    return ""


@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def fetch_comments(ticket_id: str) -> list[dict]:
    """
    Fetch all comments for a JIRA issue.
    
    Args:
        ticket_id: JIRA issue key
    
    Returns:
        List of comment dicts with author and text
    """
    base_url = JIRA_CONFIG["base_url"]
    url = f"{base_url}/rest/api/3/issue/{ticket_id}/comment"
    
    logger.debug(f"Fetching comments for: {ticket_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.warning(f"Failed to fetch comments: {e}")
        return []
    
    comments = []
    for comment in data.get("comments", []):
        body = extract_text_from_adf(comment.get("body"))
        if body.strip():
            comments.append({
                "author": comment.get("author", {}).get("displayName", "Unknown"),
                "text": body.strip(),
                "created": comment.get("created", ""),
            })
    
    logger.debug(f"Found {len(comments)} comments")
    return comments


@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def fetch_attachments(ticket_id: str) -> list[dict]:
    """
    Fetch attachment metadata for a JIRA issue.
    
    Note: Does not download attachment content, only metadata.
    
    Args:
        ticket_id: JIRA issue key
    
    Returns:
        List of attachment metadata dicts
    """
    base_url = JIRA_CONFIG["base_url"]
    url = f"{base_url}/rest/api/3/issue/{ticket_id}?fields=attachment"
    
    logger.debug(f"Fetching attachments for: {ticket_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.warning(f"Failed to fetch attachments: {e}")
        return []
    
    attachments = []
    for att in data.get("fields", {}).get("attachment", []):
        attachments.append({
            "filename": att.get("filename", ""),
            "mime_type": att.get("mimeType", ""),
            "size": att.get("size", 0),
            "content_url": att.get("content", ""),
            "created": att.get("created", ""),
        })
    
    logger.debug(f"Found {len(attachments)} attachments")
    return attachments


@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def fetch_linked_issues(ticket_id: str) -> list[dict]:
    """
    Fetch all linked issues (blocks, is blocked by, relates to, etc.)
    
    Args:
        ticket_id: JIRA issue key
    
    Returns:
        List of linked issue summaries
    """
    base_url = JIRA_CONFIG["base_url"]
    url = f"{base_url}/rest/api/3/issue/{ticket_id}?fields=issuelinks"
    
    logger.debug(f"Fetching linked issues for: {ticket_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.warning(f"Failed to fetch linked issues: {e}")
        return []
    
    links = []
    for link in data.get("fields", {}).get("issuelinks", []):
        link_type = link.get("type", {}).get("name", "Related")
        
        # Get either outward or inward linked issue
        linked = link.get("outwardIssue") or link.get("inwardIssue")
        if linked:
            direction = "outward" if link.get("outwardIssue") else "inward"
            links.append({
                "key": linked.get("key", ""),
                "summary": linked.get("fields", {}).get("summary", ""),
                "status": linked.get("fields", {}).get("status", {}).get("name", ""),
                "link_type": link_type,
                "direction": direction,
            })
    
    logger.debug(f"Found {len(links)} linked issues")
    return links


# =============================================================================
# Epic & Hierarchy Functions
# =============================================================================

@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def fetch_epic_children(epic_key: str) -> list[dict]:
    """
    Fetch all stories/issues under an Epic.
    
    Tries multiple JQL approaches since different JIRA instances
    use different field names for Epic Link.
    
    Args:
        epic_key: JIRA Epic key (e.g., "PROJ-100")
    
    Returns:
        List of child issue summaries
    """
    base_url = JIRA_CONFIG["base_url"]
    # Try multiple JQL queries - different JIRAs use different fields
    jql_queries = [
        f'"Epic Link" = {epic_key}',
        f'"Parent Link" = {epic_key}',
        f'parent = {epic_key}',
        f'parentEpic = {epic_key}',
        f'"Epic" = {epic_key}',
    ]
    
    logger.info(f"Fetching children of Epic: {epic_key}")
    
    children = []
    
    for jql in jql_queries:
        try:
            with httpx.Client(timeout=60, verify=False) as client:
                response = _post_jira_search(
                    client,
                    base_url,
                    {
                        "jql": jql,
                        "maxResults": 100,
                        "fields": ["key", "summary", "status", "issuetype", "priority", "description"],
                    },
                )
                
                if response.status_code == 400:
                    # JQL field not supported, try next
                    logger.debug(f"JQL query failed (field not found): {jql}")
                    continue
                    
                response.raise_for_status()
                data = response.json()
                
                issues = data.get("issues", [])
                if issues:
                    logger.info(f"Found {len(issues)} children using JQL: {jql}")
                    for issue in issues:
                        fields = issue.get("fields", {})
                        children.append({
                            "key": issue.get("key", ""),
                            "summary": fields.get("summary", ""),
                            "description": extract_text_from_adf(fields.get("description")),
                            "status": fields.get("status", {}).get("name", ""),
                            "issue_type": fields.get("issuetype", {}).get("name", ""),
                            "priority": fields.get("priority", {}).get("name", ""),
                        })
                    break  # Found children, stop trying other queries
                    
        except httpx.HTTPError as e:
            logger.debug(f"JQL query error: {jql} - {e}")
            continue
    
    # If no children found via JQL, try fetching via epic's children endpoint
    if not children:
        logger.info("Trying alternative method to fetch epic children...")
        children = _fetch_epic_children_via_issue(epic_key)
    
    logger.info(f"Total: Found {len(children)} issues in Epic {epic_key}")
    return children


def _fetch_epic_children_via_issue(epic_key: str) -> list[dict]:
    """
    Alternative method: fetch epic and look for child issues in its data.
    """
    base_url = JIRA_CONFIG["base_url"]
    
    # First get the epic's internal ID
    try:
        url = f"{base_url}/rest/api/3/issue/{epic_key}?fields=subtasks"
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            data = response.json()
            
            # Check subtasks field (sometimes epics have children here)
            subtasks = data.get("fields", {}).get("subtasks", [])
            if subtasks:
                children = []
                for sub in subtasks:
                    children.append({
                        "key": sub.get("key", ""),
                        "summary": sub.get("fields", {}).get("summary", ""),
                        "status": sub.get("fields", {}).get("status", {}).get("name", ""),
                        "issue_type": sub.get("fields", {}).get("issuetype", {}).get("name", ""),
                        "priority": sub.get("fields", {}).get("priority", {}).get("name", ""),
                    })
                return children
    except Exception as e:
        logger.debug(f"Alternative fetch failed: {e}")
    
    # Try agile board endpoint for epic issues
    try:
        # Get epic ID first
        url = f"{base_url}/rest/api/3/issue/{epic_key}"
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            epic_data = response.json()
            epic_id = epic_data.get("id")
            
            if epic_id:
                # Try agile API
                agile_url = f"{base_url}/rest/agile/1.0/epic/{epic_id}/issue"
                response = client.get(agile_url, headers=get_auth_headers())
                
                if response.status_code == 200:
                    data = response.json()
                    children = []
                    for issue in data.get("issues", []):
                        fields = issue.get("fields", {})
                        children.append({
                            "key": issue.get("key", ""),
                            "summary": fields.get("summary", ""),
                            "description": extract_text_from_adf(fields.get("description")),
                            "status": fields.get("status", {}).get("name", ""),
                            "issue_type": fields.get("issuetype", {}).get("name", ""),
                            "priority": fields.get("priority", {}).get("name", ""),
                        })
                    if children:
                        logger.info(f"Found {len(children)} children via Agile API")
                        return children
    except Exception as e:
        logger.debug(f"Agile API fetch failed: {e}")
    
    return []


@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def fetch_subtasks(ticket_id: str) -> list[dict]:
    """
    Fetch all subtasks for a Story/Task.
    
    Args:
        ticket_id: JIRA issue key
    
    Returns:
        List of subtask dicts
    """
    base_url = JIRA_CONFIG["base_url"]
    url = f"{base_url}/rest/api/3/issue/{ticket_id}?fields=subtasks"
    
    logger.debug(f"Fetching subtasks for: {ticket_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(url, headers=get_auth_headers())
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.warning(f"Failed to fetch subtasks: {e}")
        return []
    
    subtasks = []
    for sub in data.get("fields", {}).get("subtasks", []):
        subtasks.append({
            "key": sub.get("key", ""),
            "summary": sub.get("fields", {}).get("summary", ""),
            "status": sub.get("fields", {}).get("status", {}).get("name", ""),
            "issue_type": sub.get("fields", {}).get("issuetype", {}).get("name", "Sub-task"),
            "priority": sub.get("fields", {}).get("priority", {}).get("name", ""),
        })
    
    logger.debug(f"Found {len(subtasks)} subtasks")
    return subtasks


def _fetch_issue_with_comments(ticket_key: str) -> dict:
    """
    Fetch a single issue with its comments (helper for deep fetching).
    
    Args:
        ticket_key: JIRA issue key
    
    Returns:
        Dict with issue details and comments
    """
    try:
        ticket = fetch_ticket(ticket_key)
        comments = fetch_comments(ticket_key)
        subtasks = fetch_subtasks(ticket_key)
        
        return {
            **ticket,
            "comments": comments,
            "subtasks": subtasks,
        }
    except Exception as e:
        logger.warning(f"Failed to fetch details for {ticket_key}: {e}")
        return {"key": ticket_key, "error": str(e)}


def _deep_fetch_worker_count(item_count: int) -> int:
    """Return a safe bounded worker count for deep parallel fetches."""
    if item_count <= 1:
        return 1
    configured = max(2, min(JIRA_DEEP_FETCH_WORKERS, 6))
    return max(2, min(configured, item_count))


def _parallel_collect(items: list[dict], worker_fn, label: str) -> list[dict]:
    """Process items in parallel while preserving input order."""
    if not items:
        return []

    workers = _deep_fetch_worker_count(len(items))
    results: list[dict | None] = [None] * len(items)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(worker_fn, item): idx
            for idx, item in enumerate(items)
        }

        for future in as_completed(futures):
            idx = futures[future]
            try:
                results[idx] = future.result()
            except Exception as exc:
                key = str(items[idx].get("key", "unknown"))
                logger.warning(f"Failed deep fetch for {label} {key}: {exc}")
                results[idx] = items[idx]

    return [item for item in results if item is not None]


def _enrich_subtask_with_comments(subtask: dict) -> dict:
    """Attach comments to a subtask, tolerating per-item API failures."""
    sub_key = str(subtask.get("key", "")).strip()
    if not sub_key:
        return {**subtask, "comments": []}

    try:
        sub_comments = fetch_comments(sub_key)
    except Exception as exc:
        logger.warning(f"Failed comments fetch for subtask {sub_key}: {exc}")
        sub_comments = []

    return {
        **subtask,
        "comments": sub_comments,
    }


def _enrich_linked_issue_with_comments(linked_issue: dict) -> dict:
    """Attach comments to a linked issue, tolerating per-item API failures."""
    linked_key = str(linked_issue.get("key", "")).strip()
    if not linked_key:
        return {**linked_issue, "comments": []}

    try:
        link_comments = fetch_comments(linked_key)
    except Exception as exc:
        logger.warning(f"Failed comments fetch for linked issue {linked_key}: {exc}")
        link_comments = []

    return {
        **linked_issue,
        "comments": link_comments,
    }


def _enrich_epic_child_details(child_issue: dict) -> dict:
    """Fetch full epic child details, comments, and subtask comments robustly."""
    child_key = str(child_issue.get("key", "")).strip()
    if not child_key:
        return {
            **child_issue,
            "comments": [],
            "subtasks": [],
        }

    try:
        child_ticket = fetch_ticket(child_key)
    except Exception as exc:
        logger.warning(f"Failed ticket fetch for epic child {child_key}: {exc}")
        child_ticket = {**child_issue, "key": child_key}

    try:
        child_comments = fetch_comments(child_key)
    except Exception as exc:
        logger.warning(f"Failed comments fetch for epic child {child_key}: {exc}")
        child_comments = []

    try:
        child_subtasks = fetch_subtasks(child_key)
    except Exception as exc:
        logger.warning(f"Failed subtasks fetch for epic child {child_key}: {exc}")
        child_subtasks = []

    child_subtask_details = _parallel_collect(
        child_subtasks,
        _enrich_subtask_with_comments,
        label="epic-child-subtask",
    )

    return {
        **child_ticket,
        "comments": child_comments,
        "subtasks": child_subtask_details,
    }


@ttl_cache
def fetch_full_context(ticket_id: str, include_linked: bool = True, deep: bool = True) -> dict:
    """
    Fetch complete context for a ticket including all related data.
    
    This is the main entry point for gathering all JIRA information
    needed for test case generation. When deep=True, it will also
    fetch comments and subtasks for all child/linked issues.
    
    Args:
        ticket_id: JIRA issue key
        include_linked: Whether to fetch linked issues
        deep: Whether to deeply fetch comments/subtasks for children
    
    Returns:
        Dict with comprehensive ticket context
    """
    logger.info(f"Fetching full context for: {ticket_id} (deep={deep})")
    
    # Fetch main ticket
    ticket = fetch_ticket(ticket_id)
    
    # Fetch comments for main ticket
    comments = fetch_comments(ticket_id)
    
    # Fetch attachments metadata
    attachments = fetch_attachments(ticket_id)
    
    # Fetch subtasks for main ticket (Stories/Tasks have subtasks)
    subtasks = []
    subtask_details = []
    issue_type = ticket["issue_type"].lower()
    
    if issue_type in ("story", "task", "bug"):
        subtasks = fetch_subtasks(ticket_id)
        
        # Deep fetch: get comments for each subtask
        if deep and subtasks:
            logger.info(f"Deep fetching {len(subtasks)} subtasks...")
            subtask_details = _parallel_collect(
                subtasks,
                _enrich_subtask_with_comments,
                label="subtask",
            )
    
    # Fetch linked issues if requested
    linked_issues = []
    linked_details = []
    if include_linked:
        linked_issues = fetch_linked_issues(ticket_id)
        
        # Deep fetch: get comments for linked issues
        if deep and linked_issues:
            logger.info(f"Deep fetching {len(linked_issues)} linked issues...")
            linked_details = _parallel_collect(
                linked_issues,
                _enrich_linked_issue_with_comments,
                label="linked-issue",
            )
    
    # If it's an Epic, get all children with their details
    epic_children = []
    epic_children_details = []
    if issue_type == "epic":
        epic_children = fetch_epic_children(ticket_id)
        
        # Deep fetch: get full details for each epic child
        if deep and epic_children:
            logger.info(f"Deep fetching {len(epic_children)} epic children...")
            epic_children_details = _parallel_collect(
                epic_children,
                _enrich_epic_child_details,
                label="epic-child",
            )
    
    context = {
        "ticket": ticket,
        "comments": comments,
        "attachments": attachments,
        "subtasks": subtask_details if deep else subtasks,
        "linked_issues": linked_details if deep else linked_issues,
        "epic_children": epic_children_details if deep else epic_children,
    }
    
    # Summary stats
    total_comments = len(comments)
    total_subtasks = len(subtask_details) if deep else len(subtasks)
    
    if deep:
        for sub in subtask_details:
            total_comments += len(sub.get("comments", []))
        for link in linked_details:
            total_comments += len(link.get("comments", []))
        for child in epic_children_details:
            total_comments += len(child.get("comments", []))
            for sub in child.get("subtasks", []):
                total_comments += len(sub.get("comments", []))
                total_subtasks += 1
    
    logger.info(
        f"Context gathered: {total_comments} total comments, "
        f"{len(attachments)} attachments, {len(linked_issues)} links, "
        f"{len(epic_children)} epic children, {total_subtasks} subtasks"
    )
    
    return context


def fetch_full_context_streaming(ticket_id: str, include_linked: bool = True, deep: bool = True):
    """
    Stream JIRA context as data becomes available.
    
    Fetches ticket details in parallel and yields results progressively.
    Better UX than waiting for all data before displaying.
    
    Args:
        ticket_id: JIRA issue key
        include_linked: Whether to fetch linked issues
        deep: Whether to deeply fetch comments/subtasks
    
    Yields:
        Tuples of (data_type, data) where data_type is one of:
        - 'ticket': Main ticket dict
        - 'comments': List of comments
        - 'attachments': List of attachments
        - 'subtasks': List of subtasks with optional comments
        - 'linked_issues': List of linked issues with optional comments
        - 'epic_children': List of epic children with full details
        - 'progress': Human-readable progress message
        - 'complete': Full context dict (final yield)
    """
    logger.info(f"Streaming context for: {ticket_id} (deep={deep})")
    
    # Fetch main ticket first - fast, show immediately
    try:
        ticket = fetch_ticket(ticket_id)
        yield ('ticket', ticket)
        yield ('progress', f"Fetched main ticket: {ticket.get('key', ticket_id)}")
    except Exception as e:
        logger.error(f"Failed to fetch ticket: {e}")
        raise
    
    context = {
        "ticket": ticket,
        "comments": [],
        "attachments": [],
        "subtasks": [],
        "linked_issues": [],
        "epic_children": [],
    }
    
    # Parallel fetch of all other data
    issue_type = ticket["issue_type"].lower()
    
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {}
        
        # Submit all fetch tasks
        futures['comments'] = executor.submit(fetch_comments, ticket_id)
        futures['attachments'] = executor.submit(fetch_attachments, ticket_id)
        
        # Subtasks if applicable
        if issue_type in ("story", "task", "bug"):
            futures['subtasks'] = executor.submit(fetch_subtasks, ticket_id)
        
        # Linked issues if requested
        if include_linked:
            futures['linked_issues'] = executor.submit(fetch_linked_issues, ticket_id)
        
        # Epic children if applicable
        if issue_type == "epic":
            futures['epic_children'] = executor.submit(fetch_epic_children, ticket_id)
        
        # Process results as they complete (streaming)
        for future in as_completed(futures.values()):
            result = future.result()
            
            # Find which task this was
            for task_name, task_future in futures.items():
                if task_future == future:
                    
                    # Process different data types
                    if task_name == 'comments':
                        context['comments'] = result
                        yield ('progress', f"Fetched {len(result)} comments from main ticket")
                        yield ('comments', result)
                    
                    elif task_name == 'attachments':
                        context['attachments'] = result
                        yield ('progress', f"Fetched {len(result)} attachments from main ticket")
                        yield ('attachments', result)
                    
                    elif task_name == 'subtasks':
                        if deep and result:
                            # Deep fetch: get comments for each subtask
                            logger.info(f"Deep fetching {len(result)} subtasks...")
                            subtask_details = _parallel_collect(
                                result,
                                _enrich_subtask_with_comments,
                                label="subtask",
                            )
                            yield ('progress', f"Completed deep fetch for {len(subtask_details)} subtasks")
                            context['subtasks'] = subtask_details
                            yield ('subtasks', subtask_details)
                        else:
                            context['subtasks'] = result
                            if result:
                                yield ('progress', f"Fetched {len(result)} subtasks")
                            yield ('subtasks', result)
                    
                    elif task_name == 'linked_issues':
                        if deep and result:
                            # Deep fetch: get comments for linked issues
                            logger.info(f"Deep fetching {len(result)} linked issues...")
                            linked_details = _parallel_collect(
                                result,
                                _enrich_linked_issue_with_comments,
                                label="linked-issue",
                            )
                            yield ('progress', f"Completed deep fetch for {len(linked_details)} linked issues")
                            context['linked_issues'] = linked_details
                            yield ('linked_issues', linked_details)
                        else:
                            context['linked_issues'] = result
                            if result:
                                yield ('progress', f"Fetched {len(result)} linked issues")
                            yield ('linked_issues', result)
                    
                    elif task_name == 'epic_children':
                        if deep and result:
                            # Deep fetch: full details for each epic child
                            logger.info(f"Deep fetching {len(result)} epic children...")
                            epic_details = _parallel_collect(
                                result,
                                _enrich_epic_child_details,
                                label="epic-child",
                            )
                            yield ('progress', f"Completed deep fetch for {len(epic_details)} epic children")
                            context['epic_children'] = epic_details
                            yield ('epic_children', epic_details)
                        else:
                            context['epic_children'] = result
                            if result:
                                yield ('progress', f"Fetched {len(result)} epic children")
                            yield ('epic_children', result)
                    
                    break
    
    # Final complete context
    logger.info("Context stream complete")
    yield ('progress', "JIRA context fetch complete")
    yield ('complete', context)


# =============================================================================
# Search Functions
# =============================================================================

@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
@ttl_cache
def search_issues(jql: str, max_results: int = 50) -> list[dict]:
    """
    Search JIRA issues using JQL.
    
    Args:
        jql: JQL query string
        max_results: Maximum results to return
    
    Returns:
        List of matching issues
    """
    base_url = JIRA_CONFIG["base_url"]
    logger.debug(f"Searching JIRA: {jql[:100]}...")
    
    try:
        with httpx.Client(timeout=60, verify=False) as client:
            response = _post_jira_search(
                client,
                base_url,
                {
                    "jql": jql,
                    "maxResults": max_results,
                    "fields": ["key", "summary", "status", "issuetype", "priority", "created"],
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.error(f"Search failed: {e}")
        return []
    
    issues = []
    for issue in data.get("issues", []):
        fields = issue.get("fields", {})
        issues.append({
            "key": issue.get("key", ""),
            "summary": fields.get("summary", ""),
            "status": fields.get("status", {}).get("name", ""),
            "issue_type": fields.get("issuetype", {}).get("name", ""),
            "priority": fields.get("priority", {}).get("name", ""),
        })
    
    return issues


def fetch_project_bugs(project_key: str, max_results: int = 100) -> list[dict]:
    """
    Fetch all bugs for a project.
    
    Args:
        project_key: JIRA project key (e.g., "PROJ")
        max_results: Maximum bugs to return
    
    Returns:
        List of bug issues
    """
    jql = f'project = {project_key} AND issuetype = Bug ORDER BY created DESC'
    return search_issues(jql, max_results)


@ttl_cache
def fetch_bugs_from_filter(filter_id: str) -> list[dict]:
    """
    Fetch bugs from a JIRA saved filter.
    
    Args:
        filter_id: JIRA filter ID (number)
    
    Returns:
        List of bug issues with full details
    """
    base_url = JIRA_CONFIG["base_url"]
    
    # First, get the filter's JQL
    filter_url = f"{base_url}/rest/api/3/filter/{filter_id}"
    
    logger.info(f"Fetching bugs from filter: {filter_id}")
    
    try:
        with httpx.Client(timeout=30, verify=False) as client:
            response = client.get(filter_url, headers=get_auth_headers())
            
            if response.status_code == 404:
                raise JiraNotFoundError(f"Filter {filter_id} not found")
            
            response.raise_for_status()
            filter_data = response.json()
            
    except httpx.HTTPError as e:
        raise JiraError(f"Failed to fetch filter: {e}")
    
    jql = filter_data.get("jql", "")
    filter_name = filter_data.get("name", "Unknown")
    
    logger.info(f"Filter '{filter_name}' JQL: {jql[:100]}...")
    
    # Now search using the filter's JQL
    return search_issues_detailed(jql, max_results=100)


@ttl_cache
def search_issues_detailed(jql: str, max_results: int = 50) -> list[dict]:
    """
    Search JIRA issues with full details (description, comments).
    
    Args:
        jql: JQL query string
        max_results: Maximum results to return
    
    Returns:
        List of issues with full details
    """
    base_url = JIRA_CONFIG["base_url"]
    logger.debug(f"Searching JIRA (detailed): {jql[:100]}...")
    
    try:
        with httpx.Client(timeout=60, verify=False) as client:
            response = _post_jira_search(
                client,
                base_url,
                {
                    "jql": jql,
                    "maxResults": max_results,
                    "fields": [
                        "key", "summary", "status", "issuetype", "priority",
                        "created", "updated", "description", "labels", "components",
                        "assignee",
                        "resolution", "resolutiondate", "customfield_10010"
                    ],
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as e:
        logger.error(f"Search failed: {e}")
        return []
    
    issues = []
    for issue in data.get("issues", []):
        fields = issue.get("fields", {})
        issues.append({
            "key": issue.get("key", ""),
            "summary": fields.get("summary", ""),
            "description": extract_text_from_adf(fields.get("description")),
            "status": fields.get("status", {}).get("name", ""),
            "issue_type": fields.get("issuetype", {}).get("name", ""),
            "priority": fields.get("priority", {}).get("name", ""),
            "labels": fields.get("labels", []),
            "components": [c.get("name", "") for c in fields.get("components", [])],
            "assignee": fields.get("assignee", {}).get("displayName", "") if fields.get("assignee") else "",
            "resolution": fields.get("resolution", {}).get("name", "") if fields.get("resolution") else "",
            "resolutiondate": fields.get("resolutiondate", ""),
            "sprint": _extract_sprint_name(fields),
            "created": fields.get("created", ""),
            "updated": fields.get("updated", ""),
        })
    
    logger.info(f"Found {len(issues)} issues")
    return issues


def format_bugs_for_llm(bugs: list[dict]) -> str:
    """Format bugs as text for LLM analysis."""
    if not bugs:
        return "No bugs found"
    
    lines = [f"Total Bugs: {len(bugs)}\n"]
    
    for bug in bugs:
        lines.append(f"""
**{bug.get('key', 'BUG')}**: {bug.get('summary', 'Untitled')}
- Priority: {bug.get('priority', 'Medium')}
- Status: {bug.get('status', 'Unknown')}
- Resolution: {bug.get('resolution', 'Unresolved')}
- Components: {', '.join(bug.get('components', [])) or 'None'}
- Labels: {', '.join(bug.get('labels', [])) or 'None'}
- Description: {bug.get('description', 'No description')[:500]}
---""")
    
    return "\n".join(lines)
