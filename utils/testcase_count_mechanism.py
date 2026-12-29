"""
Testcase Count Estimation Mechanism

This module implements a robust, deterministic algorithm for deciding
how many test cases to generate based on ticket complexity signals.

NOT RANDOM - Every testcase count is calculated from ticket data.
"""

def calculate_testcase_count(
    story_count: int = 0,
    task_count: int = 0,
    bug_count: int = 0,
    subtask_count: int = 0,
    linked_issues_count: int = 0,
    comment_count: int = 0,
    description_length: int = 0,
    acceptance_criteria_length: int = 0,
) -> dict:
    """
    Calculate optimal number of test cases based on ticket complexity signals.
    
    This is a DETERMINISTIC mechanism - same inputs always produce same output.
    
    Args:
        story_count: Number of child stories (if epic)
        task_count: Number of child tasks (if epic)
        bug_count: Number of child bugs (if epic)
        subtask_count: Number of subtasks (if story/task)
        linked_issues_count: Number of linked issues
        comment_count: Number of discussion comments
        description_length: Characters in description
        acceptance_criteria_length: Characters in acceptance criteria
    
    Returns:
        dict with:
            - total: final testcase count
            - base: breakdown of each factor
            - reasoning: explanation of calculation
    """
    
    breakdown = {}
    
    # FACTOR 1: Base Coverage
    # Every ticket gets minimum coverage
    breakdown["01_base_coverage"] = {
        "value": 6,
        "signal": "minimum_coverage",
        "reason": "Baseline coverage for any story/ticket (happy path + error cases)"
    }
    
    # FACTOR 2: Feature Complexity (stories, tasks, subtasks)
    # More feature units = more test cases needed
    feature_units = story_count + task_count + subtask_count
    feature_testcases = min(feature_units * 2, 20)  # Each unit needs ~2 tests, capped at 20
    breakdown["02_feature_complexity"] = {
        "value": feature_testcases,
        "signal": f"{story_count}S + {task_count}T + {subtask_count}ST = {feature_units} units",
        "reason": f"Each feature unit needs ~2 test cases (functional + edge case). Cap: 20"
    }
    
    # FACTOR 3: Bug Risk
    # Child bugs indicate risky areas needing more testing
    bug_testcases = min(bug_count * 2, 10)  # Each bug needs ~2 related tests
    breakdown["03_bug_risk"] = {
        "value": bug_testcases,
        "signal": f"{bug_count} child bugs",
        "reason": f"Bug-prone areas need extra coverage (~2 tests per bug). Cap: 10"
    }
    
    # FACTOR 4: Integration Points
    # Linked issues indicate integrations that need testing
    integration_testcases = min(linked_issues_count, 6)  # Max 1 test per linked issue
    breakdown["04_integration_points"] = {
        "value": integration_testcases,
        "signal": f"{linked_issues_count} linked issues",
        "reason": "Integration points need explicit test coverage. Cap: 6"
    }
    
    # FACTOR 5: Discussion Complexity
    # Rich discussions indicate complexity/edge cases
    discussion_testcases = min(comment_count // 2, 8)  # Every 2 comments = 1 test
    breakdown["05_discussion_complexity"] = {
        "value": discussion_testcases,
        "signal": f"{comment_count} comments",
        "reason": "Comments indicate discussed edge cases (~1 test per 2 comments). Cap: 8"
    }
    
    # FACTOR 6: Requirement Richness
    # Long descriptions indicate complex requirements
    requirement_testcases = 0
    if description_length > 1000:
        requirement_testcases += 3
        reason = "Very detailed description (>1000 chars) = complex requirements"
    elif description_length > 500:
        requirement_testcases += 2
        reason = "Detailed description (>500 chars)"
    elif description_length > 200:
        requirement_testcases += 1
        reason = "Moderate description (>200 chars)"
    else:
        reason = "Minimal description"
    
    breakdown["06_requirement_richness"] = {
        "value": requirement_testcases,
        "signal": f"{description_length} chars in description",
        "reason": reason
    }
    
    # FACTOR 7: Acceptance Criteria Precision
    # Detailed acceptance criteria = more testable requirements
    ac_testcases = 0
    if acceptance_criteria_length > 500:
        ac_testcases = 2
        reason = "Detailed acceptance criteria (>500 chars)"
    elif acceptance_criteria_length > 100:
        ac_testcases = 1
        reason = "Moderate acceptance criteria"
    else:
        reason = "Minimal acceptance criteria"
    
    breakdown["07_acceptance_criteria"] = {
        "value": ac_testcases,
        "signal": f"{acceptance_criteria_length} chars in AC",
        "reason": reason
    }
    
    # CALCULATE TOTAL
    total_before_clamping = sum(f["value"] for f in breakdown.values())
    
    # CLAMP to reasonable range
    MIN_TESTCASES = 8   # At least 8 (must cover basics)
    MAX_TESTCASES = 45  # At most 45 (LLM context/quality limits)
    
    total_testcases = max(MIN_TESTCASES, min(total_before_clamping, MAX_TESTCASES))
    
    clamping_reason = ""
    if total_before_clamping < MIN_TESTCASES:
        clamping_reason = f" (clamped up from {total_before_clamping} to minimum {MIN_TESTCASES})"
    elif total_before_clamping > MAX_TESTCASES:
        clamping_reason = f" (clamped down from {total_before_clamping} to maximum {MAX_TESTCASES})"
    
    # BUILD EXPLANATION
    explanation_lines = [
        "Testcase count calculation (DETERMINISTIC - based on ticket data):",
        ""
    ]
    
    for factor_key, factor_data in breakdown.items():
        factor_num = factor_key.split("_")[0]
        factor_name = "_".join(factor_key.split("_")[1:]).replace("_", " ").title()
        explanation_lines.append(
            f"{factor_num}. {factor_name}: +{factor_data['value']:2d}  "
            f"[{factor_data['signal']}]"
        )
        explanation_lines.append(f"   → {factor_data['reason']}")
        explanation_lines.append("")
    
    explanation_lines.append(f"Total: {total_testcases}{clamping_reason}")
    explanation_lines.append(f"Range: {MIN_TESTCASES}-{MAX_TESTCASES} testcases")
    
    return {
        "total": total_testcases,
        "breakdown": breakdown,
        "reasoning": "\n".join(explanation_lines),
        "min": MIN_TESTCASES,
        "max": MAX_TESTCASES,
        "before_clamping": total_before_clamping,
    }


if __name__ == "__main__":
    # Example 1: Simple story
    print("\n" + "="*70)
    print("EXAMPLE 1: Simple Story")
    print("="*70 + "\n")
    result = calculate_testcase_count(
        story_count=0,
        task_count=0,
        bug_count=0,
        subtask_count=2,
        linked_issues_count=1,
        comment_count=4,
        description_length=400,
        acceptance_criteria_length=200,
    )
    print(result["reasoning"])
    
    # Example 2: Complex Epic
    print("\n" + "="*70)
    print("EXAMPLE 2: Complex Epic with Multiple Issues")
    print("="*70 + "\n")
    result = calculate_testcase_count(
        story_count=5,
        task_count=3,
        bug_count=2,
        subtask_count=8,
        linked_issues_count=4,
        comment_count=20,
        description_length=1500,
        acceptance_criteria_length=800,
    )
    print(result["reasoning"])
    
    # Example 3: High-risk ticket
    print("\n" + "="*70)
    print("EXAMPLE 3: High-Risk Ticket (Many Bugs)")
    print("="*70 + "\n")
    result = calculate_testcase_count(
        story_count=2,
        task_count=1,
        bug_count=5,
        subtask_count=4,
        linked_issues_count=6,
        comment_count=30,
        description_length=2000,
        acceptance_criteria_length=1000,
    )
    print(result["reasoning"])
