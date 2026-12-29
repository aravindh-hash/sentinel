"""
GitHub Client for Sentinel QA

Fetches repository information, commits, PRs, and diffs
for automated test suggestion generation.
"""

import os
import re
from typing import Optional
from datetime import datetime, timedelta

import httpx
from loguru import logger


# =============================================================================
# Configuration
# =============================================================================

GITHUB_CONFIG = {
    "token": os.getenv("GITHUB_TOKEN", ""),
    "api_base": "https://api.github.com",
}


# =============================================================================
# Exceptions
# =============================================================================

class GitHubError(Exception):
    """Base exception for GitHub-related errors."""
    pass


class GitHubAuthError(GitHubError):
    """Raised when authentication fails."""
    pass


class GitHubNotFoundError(GitHubError):
    """Raised when a resource is not found."""
    pass


# =============================================================================
# Authentication
# =============================================================================

def get_github_headers() -> dict:
    """
    Create GitHub API headers with authentication.
    
    Returns:
        Dict with authorization headers
    """
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "Sentinel-QA",
    }
    
    token = GITHUB_CONFIG["token"]
    if token:
        headers["Authorization"] = f"token {token}"
    
    return headers


def parse_repo_url(url: str) -> tuple[str, str]:
    """
    Parse GitHub URL to extract owner and repo name.
    
    Supports formats:
    - https://github.com/owner/repo
    - https://github.com/owner/repo.git
    - git@github.com:owner/repo.git
    - owner/repo
    
    Returns:
        Tuple of (owner, repo)
    """
    # Remove trailing slashes and .git
    url = url.strip().rstrip('/').replace('.git', '')
    
    # Try different patterns
    patterns = [
        r'github\.com[:/]([^/]+)/([^/]+)',  # https or git@
        r'^([^/]+)/([^/]+)$',  # owner/repo format
    ]
    
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1), match.group(2)
    
    raise GitHubError(f"Cannot parse repository URL: {url}")


# =============================================================================
# Fetch Functions
# =============================================================================

def fetch_recent_commits(
    owner: str,
    repo: str,
    branch: str = "main",
    days: int = 7,
    limit: int = 10,
) -> list[dict]:
    """
    Fetch recent commits from a repository.
    
    Args:
        owner: Repository owner
        repo: Repository name
        branch: Branch name (default: main)
        days: How many days back to look
        limit: Maximum commits to return
    
    Returns:
        List of commit dicts with sha, message, author, date
    """
    since = (datetime.utcnow() - timedelta(days=days)).isoformat() + "Z"
    url = f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}/commits"
    
    logger.info(f"Fetching commits from {owner}/{repo} ({branch})")
    
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(
                url,
                headers=get_github_headers(),
                params={
                    "sha": branch,
                    "since": since,
                    "per_page": limit,
                }
            )
            
            if response.status_code == 404:
                raise GitHubNotFoundError(f"Repository {owner}/{repo} not found")
            if response.status_code == 401:
                raise GitHubAuthError("GitHub authentication failed. Check GITHUB_TOKEN")
            
            response.raise_for_status()
            commits_data = response.json()
            
    except httpx.ConnectError as e:
        raise GitHubError(f"Cannot connect to GitHub API") from e
    
    commits = []
    for c in commits_data:
        commits.append({
            "sha": c.get("sha", "")[:7],
            "full_sha": c.get("sha", ""),
            "message": c.get("commit", {}).get("message", "").split('\n')[0],  # First line
            "author": c.get("commit", {}).get("author", {}).get("name", "Unknown"),
            "date": c.get("commit", {}).get("author", {}).get("date", ""),
            "url": c.get("html_url", ""),
        })
    
    logger.info(f"Found {len(commits)} commits")
    return commits


def fetch_commit_diff(owner: str, repo: str, sha: str) -> dict:
    """
    Fetch the diff for a specific commit.
    
    Args:
        owner: Repository owner
        repo: Repository name
        sha: Commit SHA
    
    Returns:
        Dict with commit info and diff
    """
    url = f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}/commits/{sha}"
    
    logger.info(f"Fetching diff for commit {sha[:7]}")
    
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(
                url,
                headers=get_github_headers(),
            )
            
            if response.status_code == 404:
                raise GitHubNotFoundError(f"Commit {sha} not found")
            
            response.raise_for_status()
            data = response.json()
            
    except httpx.HTTPError as e:
        raise GitHubError(f"Failed to fetch commit: {e}")
    
    # Build diff from files
    diff_parts = []
    changed_files = []
    
    for file in data.get("files", []):
        filename = file.get("filename", "")
        changed_files.append(filename)
        patch = file.get("patch", "")
        
        if patch:
            diff_parts.append(f"--- a/{filename}\n+++ b/{filename}\n{patch}")
    
    return {
        "sha": sha[:7],
        "message": data.get("commit", {}).get("message", ""),
        "author": data.get("commit", {}).get("author", {}).get("name", ""),
        "date": data.get("commit", {}).get("author", {}).get("date", ""),
        "changed_files": changed_files,
        "diff": "\n\n".join(diff_parts),
        "stats": {
            "additions": data.get("stats", {}).get("additions", 0),
            "deletions": data.get("stats", {}).get("deletions", 0),
            "total": data.get("stats", {}).get("total", 0),
        }
    }


def fetch_recent_prs(
    owner: str,
    repo: str,
    state: str = "all",
    limit: int = 10,
) -> list[dict]:
    """
    Fetch recent pull requests.
    
    Args:
        owner: Repository owner
        repo: Repository name
        state: PR state (open, closed, all)
        limit: Maximum PRs to return
    
    Returns:
        List of PR dicts
    """
    url = f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}/pulls"
    
    logger.info(f"Fetching PRs from {owner}/{repo}")
    
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(
                url,
                headers=get_github_headers(),
                params={
                    "state": state,
                    "sort": "updated",
                    "direction": "desc",
                    "per_page": limit,
                }
            )
            
            if response.status_code == 404:
                raise GitHubNotFoundError(f"Repository {owner}/{repo} not found")
            
            response.raise_for_status()
            prs_data = response.json()
            
    except httpx.HTTPError as e:
        raise GitHubError(f"Failed to fetch PRs: {e}")
    
    prs = []
    for pr in prs_data:
        prs.append({
            "number": pr.get("number"),
            "title": pr.get("title", ""),
            "state": pr.get("state", ""),
            "author": pr.get("user", {}).get("login", "Unknown"),
            "created_at": pr.get("created_at", ""),
            "updated_at": pr.get("updated_at", ""),
            "url": pr.get("html_url", ""),
            "base_branch": pr.get("base", {}).get("ref", "main"),
            "head_branch": pr.get("head", {}).get("ref", ""),
        })
    
    logger.info(f"Found {len(prs)} PRs")
    return prs


def fetch_pr_diff(owner: str, repo: str, pr_number: int) -> dict:
    """
    Fetch the diff for a specific pull request.
    
    Args:
        owner: Repository owner
        repo: Repository name
        pr_number: PR number
    
    Returns:
        Dict with PR info and diff
    """
    url = f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}/pulls/{pr_number}"
    
    logger.info(f"Fetching diff for PR #{pr_number}")
    
    try:
        with httpx.Client(timeout=30) as client:
            # Get PR info
            response = client.get(url, headers=get_github_headers())
            response.raise_for_status()
            pr_data = response.json()
            
            # Get diff
            diff_headers = get_github_headers()
            diff_headers["Accept"] = "application/vnd.github.v3.diff"
            
            diff_response = client.get(url, headers=diff_headers)
            diff_response.raise_for_status()
            diff_text = diff_response.text
            
            # Get files
            files_response = client.get(f"{url}/files", headers=get_github_headers())
            files_response.raise_for_status()
            files_data = files_response.json()
            
    except httpx.HTTPError as e:
        raise GitHubError(f"Failed to fetch PR: {e}")
    
    changed_files = [f.get("filename", "") for f in files_data]
    
    return {
        "number": pr_number,
        "title": pr_data.get("title", ""),
        "description": pr_data.get("body", ""),
        "state": pr_data.get("state", ""),
        "author": pr_data.get("user", {}).get("login", ""),
        "base_branch": pr_data.get("base", {}).get("ref", ""),
        "head_branch": pr_data.get("head", {}).get("ref", ""),
        "changed_files": changed_files,
        "diff": diff_text[:50000],  # Limit size
        "stats": {
            "additions": pr_data.get("additions", 0),
            "deletions": pr_data.get("deletions", 0),
            "changed_files": pr_data.get("changed_files", 0),
        }
    }


def fetch_compare(owner: str, repo: str, base: str, head: str) -> dict:
    """
    Compare two branches or commits.
    
    Args:
        owner: Repository owner
        repo: Repository name
        base: Base branch/commit
        head: Head branch/commit
    
    Returns:
        Dict with comparison info and diff
    """
    url = f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}/compare/{base}...{head}"
    
    logger.info(f"Comparing {base}...{head} in {owner}/{repo}")
    
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(url, headers=get_github_headers())
            
            if response.status_code == 404:
                raise GitHubNotFoundError(f"Cannot compare {base}...{head}")
            
            response.raise_for_status()
            data = response.json()
            
    except httpx.HTTPError as e:
        raise GitHubError(f"Failed to compare: {e}")
    
    # Build diff from files
    diff_parts = []
    changed_files = []
    
    for file in data.get("files", []):
        filename = file.get("filename", "")
        changed_files.append(filename)
        patch = file.get("patch", "")
        
        if patch:
            diff_parts.append(f"--- a/{filename}\n+++ b/{filename}\n{patch}")
    
    commits = []
    for c in data.get("commits", []):
        commits.append({
            "sha": c.get("sha", "")[:7],
            "message": c.get("commit", {}).get("message", "").split('\n')[0],
        })
    
    return {
        "base": base,
        "head": head,
        "ahead_by": data.get("ahead_by", 0),
        "behind_by": data.get("behind_by", 0),
        "commits": commits,
        "changed_files": changed_files,
        "diff": "\n\n".join(diff_parts)[:50000],  # Limit size
        "stats": {
            "total_commits": len(commits),
            "files_changed": len(changed_files),
        }
    }


def check_github_connection(owner: str = None, repo: str = None) -> dict:
    """
    Check if GitHub API is accessible.
    
    Returns:
        Dict with connection status
    """
    result = {
        "connected": False,
        "authenticated": False,
        "repo_accessible": False,
        "error": None,
    }
    
    try:
        with httpx.Client(timeout=10) as client:
            # Check API access
            response = client.get(
                f"{GITHUB_CONFIG['api_base']}/rate_limit",
                headers=get_github_headers()
            )
            
            if response.status_code == 200:
                result["connected"] = True
                data = response.json()
                # If rate limit > 60, we're authenticated
                rate_limit = data.get("rate", {}).get("limit", 0)
                result["authenticated"] = rate_limit > 60
            
            # Check repo access if specified
            if owner and repo:
                repo_response = client.get(
                    f"{GITHUB_CONFIG['api_base']}/repos/{owner}/{repo}",
                    headers=get_github_headers()
                )
                result["repo_accessible"] = repo_response.status_code == 200
                
    except Exception as e:
        result["error"] = str(e)
    
    return result
