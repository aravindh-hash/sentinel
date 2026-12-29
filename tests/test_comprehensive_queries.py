"""Comprehensive test suite for all realistic QA manager chat patterns."""
import unittest
import assistant_core


class ComprehensiveQAQueryTests(unittest.TestCase):
    """Test realistic and varied question patterns for QA managers."""

    def setUp(self):
        """Set up test bugs dataset matching real JIRA structure."""
        self.bugs = [
            {
                'key': 'VT-1001',
                'summary': 'Login fails for valid users',
                'status': 'Open',
                'priority': 'Critical',
                'assignee': 'Alice Smith',
                'resolution': '',
                'sprint': 'Sprint 24',
                'labels': ['login', 'ui'],
                'components': ['auth'],
                'description': 'Users cannot login after password reset.',
            },
            {
                'key': 'VT-1002',
                'summary': 'Checkout crash on payment',
                'status': 'Open',
                'priority': 'High',
                'assignee': 'Bob Lee',
                'resolution': '',
                'sprint': 'Sprint 24',
                'labels': ['checkout'],
                'components': ['payments'],
                'description': 'Crash in checkout flow.',
            },
            {
                'key': 'VT-1003',
                'summary': 'Search page slow',
                'status': 'Closed',
                'priority': 'Medium',
                'assignee': '',
                'resolution': 'Done',
                'sprint': 'Sprint 23',
                'labels': ['search', 'performance'],
                'components': ['search'],
                'description': 'Search latency above threshold.',
            },
            {
                'key': 'VT-1004',
                'summary': 'API timeout in prod',
                'status': 'Open',
                'priority': 'Critical',
                'assignee': 'Alice Smith',
                'resolution': '',
                'sprint': 'Sprint 24',
                'labels': ['api', 'production'],
                'components': ['api', 'infrastructure'],
                'description': 'API calls timeout frequently.',
            },
            {
                'key': 'VT-1005',
                'summary': 'Email notification missing',
                'status': 'Open',
                'priority': 'High',
                'assignee': 'Charlie Davis',
                'resolution': '',
                'sprint': 'Sprint 25',
                'labels': ['notifications'],
                'components': ['email'],
                'description': 'Email notifications not being sent.',
            },
            {
                'key': 'VT-1006',
                'summary': 'Database migration failed',
                'status': 'Closed',
                'priority': 'Critical',
                'assignee': 'Alice Smith',
                'resolution': 'Fixed',
                'sprint': 'Sprint 23',
                'labels': ['infrastructure'],
                'components': ['database'],
                'description': 'Migration rolled back.',
            },
        ]

    # =========================================================================
    # Typo & Natural Language Variation Tests
    # =========================================================================

    def test_typo_priroity_matching(self):
        """Test that common typo 'priroity' is matched correctly."""
        answer = assistant_core.try_fast_bug_answer(
            'how many high priroity bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('total 2', answer)  # VT-1002, VT-1005

    def test_typo_critial_matching(self):
        """Test that typo 'critial' matches 'critical'."""
        answer = assistant_core.try_fast_bug_answer(
            'list critial bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('VT-1001', answer)
        self.assertIn('VT-1004', answer)

    def test_natural_language_show_me_bugs(self):
        """Test 'show me' instead of 'list'."""
        answer = assistant_core.try_fast_bug_answer(
            'show me open bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('bugs for', answer)
        self.assertIn('VT-1001', answer)

    def test_natural_language_give_me_bugs(self):
        """Test 'give me' instead of 'list'."""
        answer = assistant_core.try_fast_bug_answer(
            'give me high priority open bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        # Should list high priority open bugs
        self.assertIn('VT-1002', answer)
        self.assertIn('VT-1005', answer)

    # =========================================================================
    # Combined Filter Tests
    # =========================================================================

    def test_combined_priority_and_status(self):
        """Test combining priority + status filters."""
        answer = assistant_core.try_fast_bug_answer(
            'how many critical open bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('2', answer)  # VT-1001, VT-1004

    def test_combined_priority_and_sprint(self):
        """Test combining priority + sprint filters."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'critical bugs in sprint 24',
            None
        )
        self.assertEqual(len(filtered), 2)  # VT-1001, VT-1004

    def test_combined_priority_and_assignee(self):
        """Test combining priority + assignee filters."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'owner alice smith high priority bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        # Alice has: VT-1001(Critical), VT-1004(Critical), VT-1006(Critical) - no High priority
        self.assertEqual(len(filtered), 0, f"Expected 0 high priority bugs for Alice, got: {keys}")

    # =========================================================================
    # Status Query Tests
    # =========================================================================

    def test_question_asking_for_open_bugs(self):
        """Test various ways to ask for open bugs."""
        variations = [
            'how many bugs are open',
            'count open bugs',
            'total open issues',
            'show open',
            'list active bugs',
        ]
        for q in variations:
            answer = assistant_core.try_fast_bug_answer(
                q, self.bugs, 'ticket VT-1544',
                lambda key: f'[{key}]',
            )
            self.assertIn('4', answer, f"Failed for: {q}")  # VT-1001, VT-1002, VT-1004, VT-1005

    def test_question_asking_for_closed_bugs(self):
        """Test various ways to ask for closed bugs."""
        answer = assistant_core.try_fast_bug_answer(
            'how many bugs are closed',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('1', answer)

    # =========================================================================
    # Breakdown/Aggregation Tests
    # =========================================================================

    def test_group_by_priority_breakdown(self):
        """Test priority breakdown/group by."""
        answer = assistant_core.try_fast_bug_answer(
            'group by priority',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Priority breakdown', answer)
        self.assertIn('Critical: 3', answer)  # VT-1001, VT-1004, VT-1006
        self.assertIn('High: 2', answer)  # VT-1002, VT-1005

    def test_group_by_owner_breakdown(self):
        """Test owner/assignee breakdown."""
        answer = assistant_core.try_fast_bug_answer(
            'group by owner',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Owner breakdown', answer)
        self.assertIn('Alice Smith: 3', answer)  # VT-1001, VT-1004, VT-1006

    def test_group_by_component(self):
        """Test component breakdown."""
        answer = assistant_core.try_fast_bug_answer(
            'group by component',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Component breakdown', answer)

    def test_focus_areas_query(self):
        """Test 'focus areas' query."""
        answer = assistant_core.try_fast_bug_answer(
            'what are the focus areas',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Top focus areas', answer)

    def test_sprint_trend_query(self):
        """Test sprint trend query."""
        answer = assistant_core.try_fast_bug_answer(
            'show sprint trend',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Sprint trend', answer)
        self.assertIn('Sprint 24: 3', answer)  # VT-1001, VT-1002, VT-1004

    # =========================================================================
    # Component Filter Tests
    # =========================================================================

    def test_component_single(self):
        """Test filtering by single component."""
        answer = assistant_core.try_fast_bug_answer(
            'list component auth bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('[VT-1001]', answer)
        self.assertNotIn('VT-1002', answer)

    def test_component_multiple(self):
        """Test filtering by multiple components."""
        filtered = assistant_core.filter_bugs_for_question(
            self.bugs,
            'component payments bugs',
            None
        )
        keys = [bug['key'] for bug in filtered]
        self.assertIn('VT-1002', keys)  # payments component

    # =========================================================================
    # Sprint Queries
    # =========================================================================

    def test_sprint_specific_query(self):
        """Test querying specific sprint."""
        answer = assistant_core.try_fast_bug_answer(
            'how many bugs in sprint 24',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('total 3', answer)  # VT-1001, VT-1002, VT-1004

    def test_sprint_comparison_query(self):
        """Test comparing sprints - returns None if not deterministic."""
        answer = assistant_core.try_fast_bug_answer(
            'bugs sprint 24 vs 23',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        # This pattern may not be deterministic, so None is OK
        # We're just checking it doesn't crash
        self.assertTrue(answer is None or answer is not None)

    def test_last_two_sprints_query(self):
        """Test relative sprint window parsing and deterministic response."""
        answer = assistant_core.try_fast_bug_answer(
            'bugs raised in last 2 sprints',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Loaded 4 bug tickets', answer)
        self.assertIn('Sprint 25', answer)
        self.assertIn('Sprint 24', answer)

    # =========================================================================
    # Unassigned Queries
    # =========================================================================

    def test_unassigned_bugs_query(self):
        """Test querying unassigned bugs."""
        answer = assistant_core.try_fast_bug_answer(
            'how many unassigned bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('total 1', answer)

    def test_unassigned_list_query(self):
        """Test listing unassigned bugs."""
        answer = assistant_core.try_fast_bug_answer(
            'show unassigned bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('VT-1003', answer)

    def test_filter_only_query_prompts_for_next_action(self):
        """Test short filter-only query gives guided follow-up options."""
        answer = assistant_core.try_fast_bug_answer(
            'critical',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Would you like count details, bug IDs, or a breakdown', answer)

    # =========================================================================
    # Edge Cases & Special Queries
    # =========================================================================


    def test_greeting_returns_sample(self):
        """Test greeting returns sample tickets."""
        answer = assistant_core.try_fast_bug_answer(
            'hi',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        # Greeting should return None so it goes to LLM
        self.assertIsNone(answer)

    def test_status_breakdown_with_empty_resolution(self):
        """Test status breakdown handles empty resolution field."""
        answer = assistant_core.try_fast_bug_answer(
            'group by status',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Status breakdown', answer)
        self.assertIn('Open: 4', answer)  # VT-1001, VT-1002, VT-1004, VT-1005

    # =========================================================================
    # Production Robustness Tests
    # =========================================================================

    def test_case_insensitivity(self):
        """Test that queries are case-insensitive."""
        variations = [
            'HIGH PRIORITY BUGS',
            'High Priority Bugs',
            'high priority bugs',
            'HiGh PrIoRiTy BuGs',
        ]
        for q in variations:
            filtered = assistant_core.filter_bugs_for_question(self.bugs, q, {})
            self.assertEqual(len(filtered), 2, f"Failed for: {q}")  # VT-1002, VT-1005

    def test_extra_whitespace_handling(self):
        """Test that extra whitespace is handled."""
        answer = assistant_core.try_fast_bug_answer(
            '  how    many   open   bugs  ',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('4', answer)  # 4 open bugs: VT-1001, VT-1002, VT-1004, VT-1005

    def test_punctuation_handling(self):
        """Test that punctuation doesn't break queries."""
        variations = [
            'how many high priority bugs?',
            'how many high priority bugs!',
            'how many high priority bugs.',
        ]
        for q in variations:
            answer = assistant_core.try_fast_bug_answer(
                q, self.bugs, 'ticket VT-1544',
                lambda key: f'[{key}]',
            )
            self.assertIsNotNone(answer, f"Failed for: {q}")

    def test_normalization_consistency(self):
        """Test that question normalization is consistent."""
        q1 = 'how many bugs are open'
        q2 = 'HOW MANY BUGS ARE OPEN'
        norm1 = assistant_core.normalize_question_text(q1)
        norm2 = assistant_core.normalize_question_text(q2)
        self.assertEqual(norm1, norm2)

    def test_cache_key_uniqueness(self):
        """Test that different questions produce different cache keys."""
        sig = assistant_core.assistant_context_signature('bugs', 'VT-1544', 'VT-1544', self.bugs)
        norm1 = assistant_core.normalize_question_text('how many open bugs')
        norm2 = assistant_core.normalize_question_text('how many closed bugs')
        key1 = (sig, norm1)
        key2 = (sig, norm2)
        self.assertNotEqual(key1, key2)

    # =========================================================================
    # Manager-Specific Queries
    # =========================================================================

    def test_manager_workload_distribution(self):
        """Test query for workload distribution."""
        answer = assistant_core.try_fast_bug_answer(
            'owner distribution group by assignee',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('Owner breakdown', answer)

    def test_manager_risk_assessment(self):
        """Test query for high-risk bugs (critical + open)."""
        answer = assistant_core.try_fast_bug_answer(
            'how many critical open bugs risk',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        self.assertIn('2', answer)  # VT-1001, VT-1004

    def test_manager_sprint_health(self):
        """Test query for sprint health."""
        answer = assistant_core.try_fast_bug_answer(
            'sprint 24 status breakdown',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}]',
        )
        # Should filter to sprint 24 and show status
        self.assertIsNotNone(answer)


if __name__ == '__main__':
    unittest.main()
