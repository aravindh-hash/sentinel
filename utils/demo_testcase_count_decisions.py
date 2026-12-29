#!/usr/bin/env python3
"""
Visual demonstration of testcase count mechanism
Shows how decisions are made based on ticket data, NOT randomly
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from testcase_count_mechanism import calculate_testcase_count
from context_builder import calculate_testcase_distribution

print("\n" + "="*80)
print(" "*20 + "TESTCASE COUNT DECISION MECHANISM - DEMO")
print(" "*15 + "(NOT RANDOM - Deterministic Based on Ticket Data)")
print("="*80 + "\n")

# Scenario 1: Simple task
print("SCENARIO 1: SIMPLE TASK")
print("-" * 80)
print("Ticket Data:")
print("  - No child stories/tasks (standalone task)")
print("  - No child bugs")
print("  - 2 subtasks")
print("  - No linked issues")
print("  - 3 comments")
print("  - 350 chars in description")
print("  - 100 chars in acceptance criteria\n")

result1 = calculate_testcase_count(
    story_count=0,
    task_count=0,
    bug_count=0,
    subtask_count=2,
    linked_issues_count=0,
    comment_count=3,
    description_length=350,
    acceptance_criteria_length=100,
)

print("Decision: Generate", result1["total"], "testcases")
print("\nReasoning:")
for factor_key, factor_data in result1["breakdown"].items():
    factor_num = factor_key.split("_")[0]
    factor_name = " ".join(factor_key.split("_")[1:]).title()
    if factor_data["value"] > 0:
        print(f"  {factor_num}. {factor_name:25s} +{factor_data['value']:2d}  ({factor_data['signal']})")

dist1 = calculate_testcase_distribution(result1["total"])
print(f"\nDistribution: {dist1['positive']} positive, {dist1['negative']} negative, {dist1['edge_case']} edge case")

print("\n" + "="*80 + "\n")

# Scenario 2: Medium epic
print("SCENARIO 2: MEDIUM EPIC (Moderately Complex)")
print("-" * 80)
print("Ticket Data:")
print("  - 3 child stories")
print("  - 1 child task")
print("  - 1 child bug (some risk)")
print("  - 5 subtasks")
print("  - 2 linked issues")
print("  - 10 comments (active discussion)")
print("  - 800 chars in description")
print("  - 400 chars in acceptance criteria\n")

result2 = calculate_testcase_count(
    story_count=3,
    task_count=1,
    bug_count=1,
    subtask_count=5,
    linked_issues_count=2,
    comment_count=10,
    description_length=800,
    acceptance_criteria_length=400,
)

print("Decision: Generate", result2["total"], "testcases")
print("\nReasoning:")
for factor_key, factor_data in result2["breakdown"].items():
    factor_num = factor_key.split("_")[0]
    factor_name = " ".join(factor_key.split("_")[1:]).title()
    if factor_data["value"] > 0:
        print(f"  {factor_num}. {factor_name:25s} +{factor_data['value']:2d}  ({factor_data['signal']})")

dist2 = calculate_testcase_distribution(result2["total"])
print(f"\nDistribution: {dist2['positive']} positive, {dist2['negative']} negative, {dist2['edge_case']} edge case")

print("\n" + "="*80 + "\n")

# Scenario 3: Complex high-risk epic
print("SCENARIO 3: COMPLEX HIGH-RISK EPIC (Maximum Complexity)")
print("-" * 80)
print("Ticket Data:")
print("  - 5 child stories (many features)")
print("  - 3 child tasks (complex implementation)")
print("  - 4 child bugs (risky area!)")
print("  - 10 subtasks (lots of work)")
print("  - 6 linked issues (many integrations!)")
print("  - 30 comments (lots of discussion)")
print("  - 1800 chars in description (very detailed)")
print("  - 900 chars in acceptance criteria (many requirements)\n")

result3 = calculate_testcase_count(
    story_count=5,
    task_count=3,
    bug_count=4,
    subtask_count=10,
    linked_issues_count=6,
    comment_count=30,
    description_length=1800,
    acceptance_criteria_length=900,
)

print("Decision: Generate", result3["total"], "testcases")
print("\nReasoning:")
for factor_key, factor_data in result3["breakdown"].items():
    factor_num = factor_key.split("_")[0]
    factor_name = " ".join(factor_key.split("_")[1:]).title()
    if factor_data["value"] > 0:
        print(f"  {factor_num}. {factor_name:25s} +{factor_data['value']:2d}  ({factor_data['signal']})")

if result3["before_clamping"] != result3["total"]:
    print(f"\n  Note: Calculated {result3['before_clamping']}, but clamped to maximum {result3['total']}")

dist3 = calculate_testcase_distribution(result3["total"])
print(f"\nDistribution: {dist3['positive']} positive, {dist3['negative']} negative, {dist3['edge_case']} edge case")

print("\n" + "="*80 + "\n")

# Summary comparison
print("COMPARISON: How Complexity Affects Testcase Count")
print("-" * 80)
print(f"Simple task:        {result1['total']:2d} testcases  (basic coverage)")
print(f"Medium epic:        {result2['total']:2d} testcases  (balanced coverage)")
print(f"Complex high-risk:  {result3['total']:2d} testcases  (comprehensive coverage)")
print("\n✓ DETERMINISTIC: Each decision explained by ticket data")
print("✓ NOT RANDOM: Same ticket = same testcase count every time")
print("✓ AUDITABLE: Can see exactly why N testcases were chosen\n")

print("="*80 + "\n")
