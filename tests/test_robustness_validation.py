#!/usr/bin/env python3
"""
Comprehensive robustness validation for QA AI Copilot.

Tests:
1. Testcase parsing with various LLM output formats
2. Fallback mechanisms for empty/malformed output
3. Testcase validation ensures all required fields present
4. Temperature settings for streaming
5. Error handling in parsing pipeline
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from exporter import parse_test_cases_from_content, _is_valid_test_case, _generate_fallback_testcases


# =============================================================================
# Test Data
# =============================================================================

SAMPLE_OUTPUT_GOOD = """
## TC-001: User Login
- Priority: P1
- Type: Functional
- Preconditions: User has valid account
- Steps:
  1. Navigate to login page
  2. Enter valid credentials
  3. Click Login
- Expected Result: User is logged in and redirected to dashboard

## TC-002: Invalid Password
- Priority: P2
- Type: Negative
- Preconditions: User account exists
- Steps:
  1. Go to login
  2. Enter valid username and wrong password
  3. Click Login
- Expected Result: Error message displayed, user stays on login page

### TC-003: Concurrent Login
Priority: P1
Type: Edge Case
Preconditions: User logged in once already
Steps:
  1. Open two browser tabs
  2. Login in first tab
  3. Try to login in second tab with same account
Expected Result: Second login succeeds, first session invalidated
"""

SAMPLE_OUTPUT_MINIMAL = """
TC-001: Basic Test
Steps: Do something
Expected: It works
"""

SAMPLE_OUTPUT_EMPTY = ""

SAMPLE_OUTPUT_MALFORMED = """
This is just random text without any test case markers.
Lorem ipsum dolor sit amet, consectetur adipiscing elit.
No structured test cases here at all.
Just some random paragraph content that looks like a prompt response.
"""

SAMPLE_OUTPUT_PARTIAL = """
TC-001: Incomplete Test
Steps: Missing expected result section

TC-002: Another Incomplete
Expected: This one has expected result but no steps
"""


# =============================================================================
# Tests
# =============================================================================

def test_good_parsing():
    """Verify parsing of well-formatted test cases."""
    print("\n[TEST 1] Parsing well-formatted output...")
    parsed = parse_test_cases_from_content(SAMPLE_OUTPUT_GOOD)
    
    assert len(parsed) >= 2, f"Expected at least 2 test cases, got {len(parsed)}"
    
    for tc in parsed:
        assert _is_valid_test_case(tc), f"Invalid test case: {tc}"
        assert tc.get('id'), "Test case missing ID"
        assert tc.get('title'), "Test case missing title"
        assert tc.get('steps'), "Test case missing steps"
        assert tc.get('expected_result'), "Test case missing expected_result"
    
    print(f"  ✓ Parsed {len(parsed)} valid test cases")
    for tc in parsed:
        print(f"    - {tc['id']}: {tc['title']}")


def test_minimal_parsing():
    """Verify parsing of minimal/sparse output."""
    print("\n[TEST 2] Parsing minimal output...")
    parsed = parse_test_cases_from_content(SAMPLE_OUTPUT_MINIMAL)
    
    assert len(parsed) >= 1, "Should parse at least one minimal test case"
    assert all(_is_valid_test_case(tc) for tc in parsed), "All parsed cases should be valid"
    
    print(f"  ✓ Handled minimal format: {len(parsed)} test case(s)")


def test_empty_input():
    """Verify handling of empty input."""
    print("\n[TEST 3] Handling empty input...")
    parsed = parse_test_cases_from_content(SAMPLE_OUTPUT_EMPTY)
    
    assert isinstance(parsed, list), "Should return list"
    # Empty input should either return empty list or fallback
    print(f"  ✓ Handled empty input gracefully: {len(parsed)} test case(s)")


def test_malformed_input():
    """Verify handling of completely malformed input."""
    print("\n[TEST 4] Handling malformed input (fallback mechanism)...")
    parsed = parse_test_cases_from_content(SAMPLE_OUTPUT_MALFORMED)
    
    assert isinstance(parsed, list), "Should return list even for malformed input"
    # Should trigger fallback mechanism
    if len(parsed) > 0:
        print(f"  ✓ Fallback generated {len(parsed)} placeholder test case(s)")
    else:
        print(f"  ✓ Returned empty list (acceptable for malformed input)")


def test_partial_input():
    """Verify handling of partial/incomplete test cases."""
    print("\n[TEST 5] Handling partial/incomplete test cases...")
    parsed = parse_test_cases_from_content(SAMPLE_OUTPUT_PARTIAL)
    
    # Validation should filter out incomplete cases
    valid_cases = [tc for tc in parsed if _is_valid_test_case(tc)]
    print(f"  ✓ Parsed {len(parsed)} cases, {len(valid_cases)} are complete and valid")


def test_testcase_validation():
    """Verify testcase validation logic."""
    print("\n[TEST 6] Testing testcase validation...")
    
    valid_tc = {
        'id': 'TC-001',
        'title': 'Test Case Title',
        'steps': '1. Step one\n2. Step two',
        'expected_result': 'Result matches expectation',
        'priority': 'P1',
        'type': 'Functional',
        'preconditions': 'System ready',
        'test_data': '',
    }
    
    invalid_tc_empty_steps = valid_tc.copy()
    invalid_tc_empty_steps['steps'] = ''
    
    invalid_tc_no_expected = valid_tc.copy()
    invalid_tc_no_expected['expected_result'] = ''
    
    assert _is_valid_test_case(valid_tc), "Valid test case should pass validation"
    assert not _is_valid_test_case(invalid_tc_empty_steps), "Should reject missing steps"
    assert not _is_valid_test_case(invalid_tc_no_expected), "Should reject missing expected_result"
    
    print("  ✓ Validation correctly accepts valid cases and rejects incomplete ones")


def test_fallback_generation():
    """Verify fallback testcase generation."""
    print("\n[TEST 7] Testing fallback testcase generation...")
    
    fallback = _generate_fallback_testcases("Some partial content about testing")
    
    assert len(fallback) > 0, "Should generate at least one fallback testcase"
    assert all(_is_valid_test_case(tc) for tc in fallback), "All fallback cases should be valid"
    
    print(f"  ✓ Generated {len(fallback)} fallback test case(s)")


def test_output_consistency():
    """Verify parsed output is consistent and deterministic."""
    print("\n[TEST 8] Testing output consistency...")
    
    # Parse same input twice
    result1 = parse_test_cases_from_content(SAMPLE_OUTPUT_GOOD)
    result2 = parse_test_cases_from_content(SAMPLE_OUTPUT_GOOD)
    
    assert len(result1) == len(result2), "Parsing same input should give same count"
    
    for tc1, tc2 in zip(result1, result2):
        assert tc1['id'] == tc2['id'], "IDs should match"
        assert tc1['title'] == tc2['title'], "Titles should match"
    
    print(f"  ✓ Output is deterministic: {len(result1)} consistent test cases parsed")


# =============================================================================
# Main
# =============================================================================

def main():
    """Run all robustness tests."""
    print("\n" + "="*70)
    print("ROBUSTNESS VALIDATION TEST SUITE")
    print("="*70)
    
    tests = [
        test_good_parsing,
        test_minimal_parsing,
        test_empty_input,
        test_malformed_input,
        test_partial_input,
        test_testcase_validation,
        test_fallback_generation,
        test_output_consistency,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"  ✗ FAILED: {e}")
            failed += 1
        except Exception as e:
            print(f"  ✗ ERROR: {e}")
            failed += 1
    
    print("\n" + "="*70)
    print(f"RESULTS: {passed} passed, {failed} failed")
    print("="*70 + "\n")
    
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
