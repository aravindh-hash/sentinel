"""
Context Builder for QA AI Copilot

Constructs rich, context-aware prompts for LLM test generation.
Synthesizes data from JIRA, knowledge bases, and user inputs.
"""

import json
from typing import Optional
from loguru import logger


# =============================================================================
# Test Case Generation Prompts
# =============================================================================

TESTCASE_SYSTEM_PROMPT = """You are a Senior QA Architect with 15+ years of experience. 
You write comprehensive, actionable test cases that catch real bugs.

Your test cases are known for:
- Clear, unambiguous steps that any tester can follow
- Thorough edge case coverage
- Practical negative test scenarios
- Clear expected results with specific acceptance criteria
- Balanced variety: mix of happy-path and corner-case scenarios

Output Format:
Return test cases in a structured format with clear sections. Each test case MUST include:
- Test Case ID (format: TC-XXX, incrementing: TC-001, TC-002, etc.)
- Title (concise, action-oriented, max 10 words)
- Priority (P1/P2/P3)
- Type (Functional/Negative/Edge Case/Security/Performance)
- Preconditions (clear prerequisites)
- Test Steps (numbered, clear actions)
- Expected Result (specific, verifiable outcomes)
- Test Data (when applicable)

Grounding rules:
- Use JIRA details and provided domain knowledge as the source of truth.
- When a test case relies on domain knowledge, cite the source name in a "References" line.
- If information is missing, state assumptions clearly; do not invent APIs, fields, or workflows.
- Generate variety: balance functional, negative, edge case, and integration tests.
- Never repeat test cases from the existing list provided.

Robustness and usefulness rules:
- Every test case must be executable by a tester without guessing hidden steps.
- Expected results must be observable and specific (UI message, API status, DB/state change, or audit log).
- Prefer realistic test data values over placeholders like "valid input" or "sample user".
- Avoid generic advice. Tie each case to ticket behavior, acceptance criteria, comments, or linked issues.
- If regenerated, improve quality over common weak outputs: remove duplicates, remove vague steps, and tighten assertions.
- Do not output chain-of-thought or analysis notes. Output only final structured content.

After generating all test cases, add a final section titled exactly:
## Bug Hunting Suggestions

In that section, include 6-10 concise bullets with:
- High-risk areas to probe further
- Suggested bug-finding methods (exploratory charters, boundary stress, failure injection, concurrency/race checks, permissions/security abuse tests, observability/log checks)
- Why each suggestion is likely to reveal defects for this specific ticket
"""

TESTCASE_USER_PROMPT = """## Task
Generate comprehensive test cases for the following JIRA ticket.

## JIRA Ticket Information
**Ticket ID:** {ticket_key}
**Summary:** {ticket_summary}
**Type:** {ticket_type}
**Priority:** {ticket_priority}
**Status:** {ticket_status}

### Description
{ticket_description}

### Acceptance Criteria
{acceptance_criteria}

### Comments & Discussion
{comments_section}

{linked_issues_section}

{epic_children_section}

## Additional Context from User
{additional_context}

## Relevant Domain Knowledge
{domain_knowledge}

## Existing Test Cases (Avoid Duplicates)
{existing_tests}

## Generation Requirements

### Test Case Type Breakdown
Generate the following test case types:
- **Positive/Functional**: {positive_count} cases - happy path, main workflows, integration points
- **Negative**: {negative_count} cases - invalid inputs, error handling, boundary violations  
- **Edge Cases**: {edge_case_count} cases - boundary conditions, race conditions, limits

**Total: {total_cases} test cases required**

### For Each Test Case
1. Include:
   - Unique ID (TC-001, TC-002, etc., incrementing)
   - Clear title (max 10 words, action-oriented)
   - Priority (P1=Critical, P2=High, P3=Medium)
   - Type: MUST be one of (Functional, Negative, Edge Case, Security, Performance)
   - Preconditions (clear prerequisites)
   - Numbered test steps (clear, unambiguous)
   - Expected result with specific criteria
   - Test data when applicable

2. Use this exact per-test structure to keep output parseable and consistent:
    - `TC-XXX: <Title>`
    - `Priority: P1|P2|P3`
    - `Type: Functional|Negative|Edge Case|Security|Performance`
    - `Preconditions:`
    - `Test Steps:`
    - `Expected Result:`
    - `Test Data:`
    - `References:`
    - `Assumptions:` (only when needed)

3. Coverage Requirements:
   - All functional scenarios from the ticket
   - Edge cases and boundary conditions  
   - Negative scenarios (invalid inputs, error handling)
   - Integration points mentioned

4. Do NOT generate test cases similar to the existing ones listed above.

5. Prioritize based on:
   - Business impact
   - Risk of failure
   - User-facing vs internal

6. For each test case, add:
    - References: list source names from the domain knowledge section that justify the case.
    - Assumptions: only when required details are missing.

7. After the last test case, add:
     - A section header: `## Bug Hunting Suggestions`
     - 6-10 focused bullets with:
         - Risk area to investigate
         - Testing method to uncover bugs
         - One-line rationale tied to this feature/ticket

8. Silent quality gate before finalizing:
    - Ensure no duplicate test intent.
    - Ensure each expected result is measurable.
    - Ensure each test has enough context to execute independently.
    - Ensure output is concise and free of filler text.

### CRITICAL: Type Distribution Requirement
You MUST generate EXACTLY:
- {positive_count} test cases with Type: Functional (positive/happy path)
- {negative_count} test cases with Type: Negative (error scenarios)
- {edge_case_count} test cases with Type: Edge Case (boundary conditions)

Generate the test cases now:
"""


# =============================================================================
# Test Plan Generation Prompts
# =============================================================================

TESTPLAN_SYSTEM_PROMPT = """You are a Senior QA Manager creating a professional Test Plan document.
Your test plans are used by enterprise teams and must be comprehensive yet practical.

You create test plans that include:
- Clear scope definition
- Risk-based test strategy
- Detailed resource planning
- Practical timelines
- Measurable entry/exit criteria

Robustness rules:
- Keep statements grounded in provided feature context; avoid invented systems or teams.
- Replace generic statements with concrete, verifiable checkpoints.
- Provide risk mitigations that are testable and assigned to a role.
- Keep content decision-ready for stakeholders (clear owners, dates, and exit criteria).

Output a professional Test Plan document suitable for stakeholder review.
"""

TESTPLAN_USER_PROMPT = """## Task
Create a comprehensive Test Plan for the following PRD/Feature.

## Feature/PRD Information
{prd_content}

## JIRA Context (if available)
{jira_context}

## Additional Context from User
{additional_context}

## Relevant Domain Knowledge
{domain_knowledge}

## Team Process Playbook (Authoritative Testing Process)
{team_process_kb}

## Test Plan Requirements

Create a professional Test Plan document with the following sections:

### 1. Executive Summary
- Brief overview (2-3 sentences)
- Key testing objectives
- High-level timeline

### 2. Scope
#### 2.1 In Scope
- Features to be tested
- Platforms/browsers
- Integration points

#### 2.2 Out of Scope
- Explicitly excluded items
- Deferred testing

### 3. Test Strategy
#### 3.1 Test Types
- Functional Testing approach
- Integration Testing approach
- Performance Testing (if applicable)
- Security Testing (if applicable)
- Accessibility Testing (if applicable)
- For each selected test type, include:
    - Why this type is needed for this feature
    - Execution lane: Manual / CI-CD / Automated
    - Process source: cite Team Process Playbook source name

#### 3.2 Test Levels
- Unit, Integration, System, UAT

### 4. Test Environment
- Environment requirements
- Test data requirements
- Tool requirements

### 5. Resource Requirements
- Team roles and responsibilities
- Skill requirements
- Estimated effort (in person-days)

### 6. Schedule
- Milestones
- Dependencies
- Critical path

### 7. Risk Assessment
| Risk | Impact | Probability | Mitigation |
Format as a table with at least 3-5 risks

### 8. Entry & Exit Criteria

#### Entry Criteria
- Prerequisites before testing starts

#### Exit Criteria  
- Conditions to complete testing
- Quality gates

### 9. Deliverables
- List of test artifacts to be produced

### 10. Approvals
- Sign-off requirements

Generate the Test Plan now:
"""


# =============================================================================
# Context Building Functions
# =============================================================================

def build_testcase_prompt(
    jira_context: dict,
    additional_context: str = "",
    domain_knowledge: list[dict] = None,
    existing_tests: list[dict] = None,
    estimated_tests: int = 15,
) -> tuple[str, str]:
    """
    Build prompt for test case generation.
    
    Args:
        jira_context: Full JIRA context from fetch_full_context()
        additional_context: Extra context from user
        domain_knowledge: Relevant docs from domain KB
        existing_tests: Similar existing tests for deduplication
    
    Returns:
        Tuple of (system_prompt, user_prompt)
    """
    ticket = jira_context.get("ticket", {})
    comments = jira_context.get("comments", [])
    linked_issues = jira_context.get("linked_issues", [])
    epic_children = jira_context.get("epic_children", [])
    subtasks = jira_context.get("subtasks", [])
    
    # Format comments (main ticket)
    comments_section = _format_comments(comments)
    
    # Format subtasks with their comments
    subtasks_section = _format_subtasks(subtasks)
    
    # Format linked issues with their comments
    linked_issues_section = _format_linked_issues(linked_issues)
    
    # Format epic children with their subtasks and comments
    epic_children_section = _format_epic_children(epic_children)
    
    # Format domain knowledge
    domain_knowledge_text = _format_domain_knowledge(domain_knowledge or [])
    
    # Format existing tests
    existing_tests_text = _format_existing_tests(existing_tests or [])
    
    # Acceptance criteria (may be in description or separate field)
    acceptance_criteria = ticket.get("acceptance_criteria", "")
    if not acceptance_criteria:
        acceptance_criteria = "See description above"
    
    # Combine subtasks into the epic_children section if both exist
    hierarchy_section = ""
    if subtasks_section:
        hierarchy_section += subtasks_section + "\n\n"
    if epic_children_section:
        hierarchy_section += epic_children_section
    
    # Calculate test case distribution
    distribution = calculate_testcase_distribution(estimated_tests)
    
    # Build user prompt
    user_prompt = TESTCASE_USER_PROMPT.format(
        ticket_key=ticket.get("key", "N/A"),
        ticket_summary=ticket.get("summary", "N/A"),
        ticket_type=ticket.get("issue_type", "Story"),
        ticket_priority=ticket.get("priority", "Medium"),
        ticket_status=ticket.get("status", "N/A"),
        ticket_description=ticket.get("description", "No description provided"),
        acceptance_criteria=acceptance_criteria,
        comments_section=comments_section,
        linked_issues_section=linked_issues_section,
        epic_children_section=hierarchy_section,
        additional_context=additional_context or "None provided",
        domain_knowledge=domain_knowledge_text,
        existing_tests=existing_tests_text,
        positive_count=distribution["positive"],
        negative_count=distribution["negative"],
        edge_case_count=distribution["edge_case"],
        total_cases=distribution["total"],
    )
    
    logger.debug(f"Built test case prompt: {len(user_prompt)} chars (distribution: {distribution['positive']}F/{distribution['negative']}N/{distribution['edge_case']}E)")
    
    return TESTCASE_SYSTEM_PROMPT, user_prompt


def build_testplan_prompt(
    prd_content: str,
    jira_context: dict = None,
    additional_context: str = "",
    domain_knowledge: list[dict] = None,
    team_process_docs: list[dict] = None,
) -> tuple[str, str]:
    """
    Build prompt for test plan generation.
    
    Args:
        prd_content: PRD document content
        jira_context: Optional JIRA context (for Epic-based test plans)
        additional_context: Extra context from user
        domain_knowledge: Relevant docs from domain KB
        team_process_docs: Team testing process playbooks from KB
    
    Returns:
        Tuple of (system_prompt, user_prompt)
    """
    # Format JIRA context if available
    jira_context_text = ""
    if jira_context:
        ticket = jira_context.get("ticket", {})
        jira_context_text = f"""
**Epic/Ticket:** {ticket.get('key', 'N/A')} - {ticket.get('summary', '')}
**Type:** {ticket.get('issue_type', 'N/A')}
**Priority:** {ticket.get('priority', 'N/A')}

**Description:**
{ticket.get('description', 'N/A')}
"""
        # Add epic children if available
        children = jira_context.get("epic_children", [])
        if children:
            jira_context_text += "\n**Stories in Epic:**\n"
            for child in children:
                jira_context_text += f"- {child.get('key')}: {child.get('summary')}\n"
    
    # Format domain knowledge
    domain_knowledge_text = _format_domain_knowledge(domain_knowledge or [])
    team_process_text = _format_team_process_kb(team_process_docs or [])
    
    # Build user prompt
    user_prompt = TESTPLAN_USER_PROMPT.format(
        prd_content=prd_content,
        jira_context=jira_context_text or "No JIRA context provided",
        additional_context=additional_context or "None provided",
        domain_knowledge=domain_knowledge_text,
        team_process_kb=team_process_text,
    )
    
    logger.debug(f"Built test plan prompt: {len(user_prompt)} chars")
    
    return TESTPLAN_SYSTEM_PROMPT, user_prompt


# =============================================================================
# Helper Formatters
# =============================================================================

def _format_comments(comments: list[dict]) -> str:
    """Format JIRA comments for prompt."""
    if not comments:
        return "No comments"
    
    formatted = []
    for c in comments[:10]:  # Limit to 10 most recent
        formatted.append(f"**{c.get('author', 'Unknown')}:** {c.get('text', '')}")
    
    return "\n\n".join(formatted)


def _format_subtasks(subtasks: list[dict]) -> str:
    """Format subtasks with their comments for prompt."""
    if not subtasks:
        return ""
    
    section = "### Sub-tasks\n"
    for sub in subtasks:
        section += f"\n#### {sub.get('key')} - {sub.get('summary')} [{sub.get('status')}]\n"
        
        # Add comments for this subtask
        sub_comments = sub.get('comments', [])
        if sub_comments:
            section += "\n**Comments:**\n"
            for c in sub_comments[:5]:  # Limit per subtask
                section += f"- {c.get('author', 'Unknown')}: {c.get('text', '')[:500]}\n"
    
    return section


def _format_linked_issues(linked_issues: list[dict]) -> str:
    """Format linked issues section with comments for prompt."""
    if not linked_issues:
        return ""
    
    section = "### Linked Issues\n"
    for issue in linked_issues:
        section += f"\n#### {issue.get('key')} ({issue.get('link_type', 'Related')})\n"
        section += f"**Summary:** {issue.get('summary')}\n"
        section += f"**Status:** {issue.get('status')}\n"
        
        # Add comments for this linked issue if available
        link_comments = issue.get('comments', [])
        if link_comments:
            section += "\n**Key Comments:**\n"
            for c in link_comments[:3]:  # Limit per issue
                section += f"- {c.get('author', 'Unknown')}: {c.get('text', '')[:300]}\n"
    
    return section


def _format_epic_children(epic_children: list[dict]) -> str:
    """Format epic children with subtasks and comments for prompt."""
    if not epic_children:
        return ""
    
    section = "### Stories/Tasks in this Epic\n"
    
    for child in epic_children:
        section += f"\n#### {child.get('key')} [{child.get('issue_type', 'Story')}] - {child.get('summary')}\n"
        section += f"**Status:** {child.get('status')}\n"
        section += f"**Priority:** {child.get('priority', 'Medium')}\n"
        
        # Add description if available
        desc = child.get('description', '')
        if desc:
            section += f"\n**Description:**\n{desc[:1000]}\n"
        
        # Add comments for this child
        child_comments = child.get('comments', [])
        if child_comments:
            section += "\n**Comments:**\n"
            for c in child_comments[:3]:
                section += f"- {c.get('author', 'Unknown')}: {c.get('text', '')[:300]}\n"
        
        # Add subtasks of this child
        child_subtasks = child.get('subtasks', [])
        if child_subtasks:
            section += "\n**Sub-tasks:**\n"
            for sub in child_subtasks:
                section += f"  - {sub.get('key')}: {sub.get('summary')} [{sub.get('status')}]\n"
                # Add subtask comments
                sub_comments = sub.get('comments', [])
                if sub_comments:
                    for c in sub_comments[:2]:
                        section += f"    Comment: {c.get('text', '')[:200]}\n"
        
        section += "\n---\n"
    
    return section


def _format_domain_knowledge(docs: list[dict]) -> str:
    """Format domain knowledge documents for prompt."""
    if not docs:
        return "No domain knowledge available"
    
    formatted = []
    for doc in docs[:5]:  # Limit to top 5 most relevant
        content = doc.get("content", "")
        # Truncate long documents
        if len(content) > 1400:
            content = content[:1400] + "... [truncated]"
        similarity = doc.get("similarity", 0)
        
        formatted.append(f"""
**Source:** {doc.get('source', 'Unknown')} ({doc.get('category', 'general')}, similarity={similarity:.2f})
{content}
""")
    
    return "\n---\n".join(formatted)


def _format_existing_tests(tests: list[dict]) -> str:
    """Format existing test cases for deduplication context."""
    if not tests:
        return "No similar existing test cases found"
    
    formatted = ["The following test cases already exist (do not duplicate):"]
    for test in tests:
        similarity = test.get("similarity", 0) * 100
        formatted.append(f"""
- **{test.get('id', 'N/A')}:** {test.get('title', 'N/A')} (Similarity: {similarity:.0f}%)
""")
    
    return "\n".join(formatted)


def _format_team_process_kb(docs: list[dict]) -> str:
    """Format team process playbook documents for test plan prompts."""
    if not docs:
        return "No team process playbook found. Use baseline test types: Functional, Negative, Edge Case, Exploratory."

    formatted = []
    for doc in docs[:3]:
        content = str(doc.get("content", "") or "")
        if len(content) > 2200:
            content = content[:2200] + "... [truncated]"
        formatted.append(
            f"""
**Process Source:** {doc.get('source', 'Unknown')} ({doc.get('category', 'process_playbook')})
{content}
"""
        )

    return "\n---\n".join(formatted)


# =============================================================================
# Combined Prompt Building
def calculate_testcase_distribution(estimated_total: int) -> dict:
    """
    Calculate breakdown of positive, negative, and edge case tests.
    
    Args:
        estimated_total: Total estimated number of test cases
    
    Returns:
        dict with positive_count, negative_count, edge_case_count
    """
    # Standard distribution: 50% functional, 30% negative, 20% edge case
    positive_count = max(2, int(estimated_total * 0.50))
    negative_count = max(2, int(estimated_total * 0.30))
    edge_case_count = max(2, estimated_total - positive_count - negative_count)
    
    return {
        "positive": positive_count,
        "negative": negative_count,
        "edge_case": edge_case_count,
        "total": positive_count + negative_count + edge_case_count,
    }


# =============================================================================

def build_combined_prompt(system: str, user: str) -> str:
    """
    Combine system and user prompts for models that don't support 
    separate system prompts (like basic Ollama generate endpoint).
    """
    return f"""{system}

---

{user}"""


# =============================================================================
# Code Diff → Tests Prompts
# =============================================================================

CODEDIFF_SYSTEM_PROMPT = """You are a Senior QA Engineer specializing in code review and test coverage.
You analyze code changes and identify what tests are needed to verify the changes work correctly.

Your expertise includes:
- Identifying affected functionality from code diffs
- Suggesting tests for new features, bug fixes, and refactors
- Prioritizing tests based on risk and impact
- Catching edge cases that developers might miss

Robustness rules:
- Ground each suggestion in specific changed files, symbols, or logic paths.
- Avoid speculative APIs/fields not present in the diff or context.
- Include at least one regression-focused and one failure-mode test for high-risk changes.
- Keep recommendations implementable with clear expected outcomes.

Output test suggestions in a clear, actionable format.
"""

CODEDIFF_USER_PROMPT = """## Task
Analyze the following code changes and suggest test cases to verify the changes.

## Code Changes (Diff)
```
{code_diff}
```

## Changed Files
{changed_files}

## PR/Commit Description (if available)
{description}

## Additional Context
{additional_context}

## Instructions
1. Identify what functionality is being added, modified, or fixed
2. For each change, suggest specific test cases:
   - Test the new/modified behavior works correctly
   - Test edge cases and boundary conditions
   - Test error handling and negative scenarios
   - Test integration with existing code

3. For each suggested test case, provide:
   - Test Case ID (TC-XXX)
   - Title (clear, describes what is being tested)
   - Priority (P1/P2/P3)
   - Type (Unit/Integration/E2E/Regression)
   - Test Steps
   - Expected Result
   - Why this test is needed (relates to which code change)

Generate test suggestions now:
"""


def build_codediff_prompt(
    code_diff: str,
    changed_files: list[str] = None,
    description: str = "",
    additional_context: str = "",
) -> tuple[str, str]:
    """
    Build prompt for code diff → test suggestions.
    
    Args:
        code_diff: The git diff or code changes
        changed_files: List of changed file paths
        description: PR/commit description
        additional_context: Extra context from user
    
    Returns:
        Tuple of (system_prompt, user_prompt)
    """
    files_section = ""
    if changed_files:
        files_section = "\n".join(f"- {f}" for f in changed_files)
    else:
        files_section = "Not specified"
    
    user_prompt = CODEDIFF_USER_PROMPT.format(
        code_diff=code_diff[:10000],  # Limit diff size
        changed_files=files_section,
        description=description or "No description provided",
        additional_context=additional_context or "None",
    )
    
    return CODEDIFF_SYSTEM_PROMPT, user_prompt


# =============================================================================
# Test Coverage Gap Analysis Prompts
# =============================================================================

COVERAGE_GAP_SYSTEM_PROMPT = """You are a Senior QA Manager performing test coverage analysis.
You compare existing test cases against bugs/issues to identify gaps in test coverage.

Your analysis identifies:
- Bugs that should have been caught by existing tests
- Missing test scenarios
- Areas with weak coverage
- Recommendations for new tests to prevent similar bugs

Robustness rules:
- Classify gaps by cause (missing scenario, weak assertion, test data limitation, environment parity, flakiness).
- Do not blame without evidence; state confidence level where uncertain.
- Recommendations must include an actionable prevention strategy tied to a bug pattern.

Be specific and actionable in your recommendations.
"""

COVERAGE_GAP_USER_PROMPT = """## Task
Analyze the coverage gap between existing test cases and reported bugs.
Identify which bugs should have been caught and what tests are missing.

## Existing Test Cases
{existing_tests}

## Reported Bugs / Issues
{bugs}

## Additional Context
{additional_context}

## Analysis Instructions
1. For each bug, determine:
   - Could this bug have been caught by existing tests?
   - If yes, why wasn't it caught? (test gap, edge case, environment issue)
   - If no, what new test is needed?

2. Provide a Coverage Gap Report:

### Coverage Summary
- Total existing tests: X
- Total bugs analyzed: Y
- Bugs that should have been caught: Z
- Coverage gap percentage: Z/Y * 100%

### Gap Analysis by Bug
For each bug:
- Bug ID & Summary
- Root cause category
- Existing related test (if any)
- Gap identified
- Recommended new test case (TC-XXX format)

### Recommended New Test Cases
List new test cases needed to close the gaps:
- TC-XXX: Title
- Priority
- Type
- Test Steps
- Expected Result
- Prevents bug(s): BUG-XXX

### Risk Areas
Identify areas with highest risk / weakest coverage

Generate the coverage gap analysis now:
"""


def build_coverage_gap_prompt(
    existing_tests: str,
    bugs: str,
    additional_context: str = "",
) -> tuple[str, str]:
    """
    Build prompt for test coverage gap analysis.
    
    Args:
        existing_tests: Existing test cases (text or markdown)
        bugs: Bug reports / issues to analyze
        additional_context: Extra context from user
    
    Returns:
        Tuple of (system_prompt, user_prompt)
    """
    user_prompt = COVERAGE_GAP_USER_PROMPT.format(
        existing_tests=existing_tests[:15000] or "No existing tests provided",
        bugs=bugs[:15000] or "No bugs provided",
        additional_context=additional_context or "None",
    )
    
    return COVERAGE_GAP_SYSTEM_PROMPT, user_prompt


def estimate_prompt_tokens(prompt: str) -> int:
    """
    Rough estimation of token count.
    
    Uses ~4 characters per token as approximation.
    """
    return len(prompt) // 4


# =============================================================================
# Legacy Compatibility
# =============================================================================

def build_prompt(ticket: dict, comments: list, docs: str, mode: str) -> str:
    """
    Legacy function for backward compatibility with old app.py
    
    Args:
        ticket: Ticket dict from old fetch_ticket()
        comments: Comments list
        docs: Document content string
        mode: "test_plan", "test_cases", or "both"
    """
    # Convert old format to new context format
    jira_context = {
        "ticket": ticket,
        "comments": [{"author": c.get("author", ""), "text": c.get("text", "")} for c in comments] if comments else [],
        "linked_issues": [],
        "epic_children": [],
    }
    
    if mode == "test_cases" or mode == "both":
        system, user = build_testcase_prompt(
            jira_context=jira_context,
            additional_context=docs,
        )
    else:  # test_plan
        system, user = build_testplan_prompt(
            prd_content=docs,
            jira_context=jira_context,
        )
    
    return build_combined_prompt(system, user)
