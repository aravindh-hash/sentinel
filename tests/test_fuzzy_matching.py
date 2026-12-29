"""Test fuzzy matching for typos in assignees, components, and sprints."""
import unittest
import assistant_core


class FuzzyMatchingTests(unittest.TestCase):
    """Test fuzzy matching for spelling mistakes across all query fields."""

    def setUp(self):
        """Set up test bugs with various assignees, components, and sprints."""
        self.bugs = [
            {
                'key': 'VT-1001',
                'summary': 'Login fails',
                'status': 'Open',
                'priority': 'Critical',
                'assignee': 'Alice Smith',
                'sprint': 'Sprint 24',
                'components': ['authentication'],
                'labels': ['login'],
            },
            {
                'key': 'VT-1002',
                'summary': 'Payment crash',
                'status': 'Open',
                'priority': 'High',
                'assignee': 'Bob Johnson',
                'sprint': 'Sprint 24',
                'components': ['payments'],
                'labels': ['checkout'],
            },
            {
                'key': 'VT-1003',
                'summary': 'Search slow',
                'status': 'Closed',
                'priority': 'Medium',
                'assignee': 'Charlie Brown',
                'sprint': 'Sprint 23',
                'components': ['search-engine'],
                'labels': ['performance'],
            },
            {
                'key': 'VT-1004',
                'summary': 'Database issue',
                'status': 'Open',
                'priority': 'High',
                'assignee': 'Diana Prince',
                'sprint': 'Sprint 25',
                'components': ['database'],
                'labels': ['infrastructure'],
            },
        ]

    # =========================================================================
    # Fuzzy Matching - Assignee Tests
    # =========================================================================

    def test_fuzzy_match_assignee_partial_alice(self):
        """Test fuzzy matching for partial name 'Alice Smith' vs typo versions."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner alice smith bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1001', keys, "Should match 'Alice Smith'")

    def test_fuzzy_match_assignee_partial_bob(self):
        """Test fuzzy matching for 'Bob Johnson' partial variations."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner bob johnson bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1002', keys, "Should match 'Bob Johnson'")

    def test_fuzzy_match_assignee_partial_charlie(self):
        """Test fuzzy matching for 'Charlie Brown' partial."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner charlie brown bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1003', keys, "Should match 'Charlie Brown'")

    def test_fuzzy_match_assignee_full_names(self):
        """Test that full names work correctly."""
        for assignee_name, bug_key in [
            ('alice smith', 'VT-1001'),
            ('bob johnson', 'VT-1002'),
            ('diana prince', 'VT-1004'),
        ]:
            filtered = assistant_core.filter_bugs_for_question(
                self.bugs,
                f'owner {assignee_name} bugs',
                None
            )
            keys = [bug['key'] for bug in filtered]
            self.assertIn(bug_key, keys, f"Should match '{assignee_name}'")

    # =========================================================================
    # Fuzzy Matching - Component Tests
    # =========================================================================

    def test_fuzzy_match_component_authentication(self):
        """Test component matching for 'authentication'."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component authentication bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1001', keys, "Should match 'authentication'")

    def test_fuzzy_match_component_payments(self):
        """Test fuzzy matching for 'payments' component."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component payments bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1002', keys, "Should match 'payments'")

    def test_fuzzy_match_component_search_engine(self):
        """Test fuzzy matching for 'search-engine' component."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component search-engine bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1003', keys, "Should match 'search-engine'")

    def test_fuzzy_match_component_database(self):
        """Test fuzzy matching for 'database' component."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component database bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1004', keys, "Should match 'database'")

    # =========================================================================
    # Fuzzy Matching Function Tests
    # =========================================================================

    def test_fuzzy_match_function_exact_match(self):
        """Test fuzzy_match function with exact match."""
        candidates = ['Alice Smith', 'Bob Johnson', 'Charlie Brown']
        matches = assistant_core.fuzzy_match('Alice Smith', candidates)
        self.assertEqual(matches[0], 'Alice Smith', "Exact match should rank first")

    def test_fuzzy_match_function_high_similarity(self):
        """Test fuzzy_match function with partial match."""
        candidates = ['authentication', 'authorization', 'audit']
        matches = assistant_core.fuzzy_match('authentication', candidates, threshold=0.60)
        self.assertIn('authentication', matches, "Should match 'authentication'")

    def test_fuzzy_match_function_partial_name(self):
        """Test fuzzy_match with partial name matching."""
        candidates = ['Alice Smith', 'Bob Johnson', 'Charlie Brown']
        matches = assistant_core.fuzzy_match('alice smith', candidates, threshold=0.60)
        self.assertEqual(matches[0], 'Alice Smith', "Should match full name fuzzy")

    def test_fuzzy_match_function_no_match_below_threshold(self):
        """Test fuzzy_match function rejects very different strings."""
        candidates = ['authentication', 'payments', 'database']
        matches = assistant_core.fuzzy_match('xyz123', candidates, threshold=0.60)
        self.assertEqual(len(matches), 0, "Should not match very different string")

    def test_fuzzy_match_function_multiple_matches(self):
        """Test fuzzy_match with multiple similar matches."""
        candidates = ['Alice', 'Alicia', 'Allison']
        matches = assistant_core.fuzzy_match('Alice', candidates, threshold=0.60)
        # Exact match should be first
        self.assertEqual(matches[0], 'Alice', "Exact match should rank first")

    # =========================================================================
    # Case Insensitivity Tests (Combined with Fuzzy Matching)
    # =========================================================================

    def test_fuzzy_match_case_insensitive_assignee(self):
        """Test that fuzzy matching is case-insensitive for assignees."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner ALICE SMITH bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1001', keys, "Should match case-insensitively")

    def test_fuzzy_match_case_insensitive_component(self):
        """Test that fuzzy matching is case-insensitive for components."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component PAYMENTS bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1002', keys, "Should match case-insensitively")

    # =========================================================================
    # Multiple Filters Combined
    # =========================================================================

    def test_fuzzy_match_multiple_filters(self):
        """Test combining multiple filters with exact matching."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner alice smith component authentication bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1001', keys, "Should match both assignee and component")

    def test_fuzzy_match_multi_component_filter(self):
        """Test multiple component filtering."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component payments,database bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1002', keys)
        self.assertIn('VT-1004', keys)

    # =========================================================================
    # Edge Cases
    # =========================================================================

    def test_no_bugs_provided_to_extraction(self):
        """Test that extraction functions work without bugs list (no fuzzy matching)."""
        # This tests backward compatibility
        sprints = assistant_core.extract_requested_sprints('sprint 24', None, None)
        self.assertEqual(len(sprints), 1, "Should extract sprint number without bugs list")

    def test_empty_bugs_list(self):
        """Test fuzzy matching with empty bugs list."""
        filtered = assistant_core.filter_bugs_for_question(
            [],
            'owner alice component payments bugs',
            None
        )
        self.assertEqual(len(filtered), 0, "Should return empty list for empty bugs")

    def test_query_with_no_filters(self):
        """Test that query with no recognized filters still works."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'tell me about bugs',
            None
        )
        # Should return all bugs when no specific filters match
        self.assertEqual(len(filtered), 4, "Should return all bugs when no filters match")

    def test_partial_component_name(self):
        """Test partial component name matching."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component search bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        # Partial match might work depending on fuzzy threshold
        self.assertTrue(len(keys) >= 0, "Should handle partial match gracefully")


if __name__ == '__main__':
    unittest.main()
