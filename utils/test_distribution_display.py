#!/usr/bin/env python3
"""
Test the testcase distribution calculation and display functionality
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from context_builder import calculate_testcase_distribution
from exporter import get_testcase_distribution

print("\n" + "="*70)
print("TESTCASE DISTRIBUTION CALCULATION TEST")
print("="*70 + "\n")

# Test distribution calculation
test_cases = [8, 12, 15, 20, 25, 30, 45]

print("Distribution calculation (50% functional, 30% negative, 20% edge case):\n")
for total in test_cases:
    dist = calculate_testcase_distribution(total)
    print(f"Total {total:2d}: {dist['positive']:2d} positive + {dist['negative']:2d} negative + {dist['edge_case']:2d} edge case = {dist['total']:2d}")

print("\n" + "="*70)
print("TEST CASE TYPE COUNTING")
print("="*70 + "\n")

# Test the distribution counter
sample_cases = [
    {'id': 'TC-001', 'title': 'Login', 'type': 'Functional', 'steps': 'test', 'expected_result': 'pass'},
    {'id': 'TC-002', 'title': 'Invalid login', 'type': 'Negative', 'steps': 'test', 'expected_result': 'fail'},
    {'id': 'TC-003', 'title': 'Boundary test', 'type': 'Edge Case', 'steps': 'test', 'expected_result': 'pass'},
    {'id': 'TC-004', 'title': 'Logout', 'type': 'Functional', 'steps': 'test', 'expected_result': 'pass'},
    {'id': 'TC-005', 'title': 'Empty input', 'type': 'Negative', 'steps': 'test', 'expected_result': 'fail'},
    {'id': 'TC-006', 'title': 'Race condition', 'type': 'Edge Case', 'steps': 'test', 'expected_result': 'pass'},
]

distribution = get_testcase_distribution(sample_cases)

print("Sample test cases breakdown:\n")
for test_type, count in distribution.items():
    if count > 0:
        print(f"  {test_type:15s}: {count} case(s)")

total = sum(c for c in distribution.values() if c > 0)
print(f"\n  Total: {total} test cases\n")

# Test UI message format
print("="*70)
print("UI MESSAGE FORMATS")
print("="*70 + "\n")

total_cases = 15
dist = calculate_testcase_distribution(total_cases)

print("Step 2 (Estimate):")
breakdown_display = (
    f"**{dist['positive']}** positive/functional, "
    f"**{dist['negative']}** negative, "
    f"**{dist['edge_case']}** edge case"
)
print(f"  Deep analysis complete. Estimated **{total_cases}** test cases: {breakdown_display}")

print("\nStep 4 (Generation):")
breakdown_text = (
    f"{dist['positive']} positive, "
    f"{dist['negative']} negative, "
    f"{dist['edge_case']} edge case"
)
print(f"  **Step 4/4:** Generating {total_cases} test cases: **{breakdown_text}**")

print("\nCompletion message:")
dist_breakdown = []
for test_type, count in distribution.items():
    if count > 0:
        dist_breakdown.append(f"{count} {test_type}")
dist_text = ", ".join(dist_breakdown) if dist_breakdown else "unknown types"
print(f"  ✓ Generated **{len(sample_cases)}** test cases: {dist_text}")

print("\n" + "="*70)
print("✓ Distribution calculation test complete")
print("="*70 + "\n")
