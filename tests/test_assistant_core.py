import unittest

import assistant_core


class AssistantCoreTests(unittest.TestCase):
    def setUp(self):
        self.bugs = [
            {
                'key': 'VT-1001',
                'summary': 'Login fails for valid users',
                'status': 'Open',
                'priority': 'High',
                'assignee': 'Alice Smith',
                'resolution': '',
                'sprint': 'Sprint 23',
                'labels': ['login', 'ui'],
                'components': ['auth'],
                'description': 'Users cannot login after a password reset.',
            },
            {
                'key': 'VT-1002',
                'summary': 'Checkout crash on payment',
                'status': 'Closed',
                'priority': 'Critical',
                'assignee': 'Bob Lee',
                'resolution': 'Fixed',
                'sprint': 'Sprint 24',
                'labels': ['checkout'],
                'components': ['payments'],
                'description': 'Crash in checkout flow on card submit.',
            },
            {
                'key': 'VT-1003',
                'summary': 'Search page slow',
                'status': 'Done',
                'priority': 'Medium',
                'assignee': '',
                'resolution': 'Done',
                'sprint': 'Sprint 24',
                'labels': ['search'],
                'components': ['search'],
                'description': 'Search latency above threshold.',
            },
        ]

    def test_normalize_question_text(self):
        self.assertEqual(
            assistant_core.normalize_question_text('  How   many\nbugs? '),
            'how many bugs?'
        )

    def test_build_recent_chat_context(self):
        messages = [
            {'role': 'assistant', 'content': 'Hello'},
            {'role': 'user', 'content': 'How many open bugs?'},
            {'role': 'assistant', 'content': 'Open bugs: 1'},
        ]
        context = assistant_core.build_recent_chat_context(messages, limit=2)
        self.assertEqual(context, 'User: How many open bugs?\nAssistant: Open bugs: 1')

    def test_extract_requested_sprints_handles_multiple_and_only(self):
        self.assertEqual(
            assistant_core.extract_requested_sprints('give me bugs from sprint 23 and 24', None),
            ['23', '24']
        )
        self.assertEqual(
            assistant_core.extract_requested_sprints('only 23', None),
            ['23']
        )

    def test_extract_recent_sprint_window(self):
        self.assertEqual(assistant_core.extract_recent_sprint_window('bugs raised in last 2 sprints'), 2)
        self.assertEqual(assistant_core.extract_recent_sprint_window('latest sprint issues'), 1)

    def test_filter_bugs_for_question_limits_to_requested_sprint(self):
        filtered = assistant_core.filter_bugs_for_question(self.bugs, 'only 23', None)
        self.assertEqual([bug['key'] for bug in filtered], ['VT-1001'])

    def test_filter_bugs_for_question_limits_to_requested_priority(self):
        filtered = assistant_core.filter_bugs_for_question(self.bugs, 'high priority bugs', None)
        self.assertEqual([bug['key'] for bug in filtered], ['VT-1001'])

    def test_filter_bugs_for_question_limits_to_assignee(self):
        filtered = assistant_core.filter_bugs_for_question(self.bugs, 'bugs assigned to alice', None)
        self.assertEqual([bug['key'] for bug in filtered], ['VT-1001'])

    def test_filter_bugs_for_question_limits_to_unassigned(self):
        filtered = assistant_core.filter_bugs_for_question(self.bugs, 'unassigned bugs', None)
        self.assertEqual([bug['key'] for bug in filtered], ['VT-1003'])

    def test_filter_bugs_for_question_limits_to_component(self):
        filtered = assistant_core.filter_bugs_for_question(self.bugs, 'component payments', None)
        self.assertEqual([bug['key'] for bug in filtered], ['VT-1002'])

    def test_extract_requested_components_strips_trailing_bug_word(self):
        self.assertEqual(
            assistant_core.extract_requested_components('list component payments bugs'),
            ['payments']
        )

    def test_normalize_bug_counts(self):
        counts = assistant_core.normalize_bug_counts(self.bugs)
        self.assertEqual(counts['total'], 3)
        self.assertEqual(counts['open'], 1)
        self.assertEqual(counts['closed'], 2)
        self.assertEqual(counts['fixed'], 2)

    def test_try_fast_bug_answer_open_count(self):
        answer = assistant_core.try_fast_bug_answer(
            'how many bugs are open?',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertEqual(answer, 'Open bugs in ticket VT-1544: 1')

    def test_try_fast_bug_answer_high_priority_count(self):
        answer = assistant_core.try_fast_bug_answer(
            'how many high priority bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertEqual(answer, 'Bug counts for ticket VT-1544: total 1, open 1, closed 0, fixed 0.')

    def test_try_fast_bug_answer_returns_open_bug_ids(self):
        answer = assistant_core.try_fast_bug_answer(
            'give me all open bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('bugs for ticket VT-1544:', answer)
        self.assertIn('[VT-1001](https://example.test/browse/VT-1001)', answer)
        self.assertNotIn('VT-1002', answer)

    def test_try_fast_bug_answer_followup_list_them_uses_open_context(self):
        answer = assistant_core.try_fast_bug_answer(
            'can you list them',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
            conversation_context=(
                'User: how many bugs are open?\n'
                'Assistant: Open bugs in ticket VT-1544: 1'
            ),
        )
        self.assertIn('bugs for ticket VT-1544:', answer)
        self.assertIn('[VT-1001](https://example.test/browse/VT-1001)', answer)
        self.assertNotIn('VT-1002', answer)

    def test_try_fast_bug_answer_followup_show_them_uses_closed_context(self):
        answer = assistant_core.try_fast_bug_answer(
            'show them',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
            conversation_context=(
                'User: how many bugs are closed?\n'
                'Assistant: Closed bugs in ticket VT-1544: 2'
            ),
        )
        self.assertIn('bugs for ticket VT-1544:', answer)
        self.assertIn('[VT-1002](https://example.test/browse/VT-1002)', answer)
        self.assertIn('[VT-1003](https://example.test/browse/VT-1003)', answer)
        self.assertNotIn('VT-1001', answer)

    def test_try_fast_bug_answer_followup_list_those_uses_fixed_context(self):
        answer = assistant_core.try_fast_bug_answer(
            'list those',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
            conversation_context=(
                'User: how many bugs are fixed?\n'
                'Assistant: Fixed bugs in ticket VT-1544: 2'
            ),
        )
        self.assertIn('bugs for ticket VT-1544:', answer)
        self.assertIn('[VT-1002](https://example.test/browse/VT-1002)', answer)
        self.assertIn('[VT-1003](https://example.test/browse/VT-1003)', answer)
        self.assertNotIn('VT-1001', answer)

    def test_try_fast_bug_answer_returns_high_priority_bug_ids(self):
        answer = assistant_core.try_fast_bug_answer(
            'list high priority bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('bugs for ticket VT-1544:', answer)
        self.assertIn('[VT-1001](https://example.test/browse/VT-1001)', answer)
        self.assertNotIn('VT-1002', answer)

    def test_try_fast_bug_answer_returns_component_bug_ids(self):
        answer = assistant_core.try_fast_bug_answer(
            'list component payments bugs',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('[VT-1002](https://example.test/browse/VT-1002)', answer)
        self.assertNotIn('VT-1001', answer)

    def test_try_fast_bug_answer_returns_focus_areas(self):
        answer = assistant_core.try_fast_bug_answer(
            'what are the focus areas',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Top focus areas for ticket VT-1544', answer)
        self.assertIn('- auth: 1', answer)
        self.assertIn('- payments: 1', answer)

    def test_try_fast_bug_answer_returns_sprint_trend(self):
        answer = assistant_core.try_fast_bug_answer(
            'show sprint trend',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Sprint trend for ticket VT-1544', answer)
        self.assertIn('- Sprint 24: 2', answer)

    def test_try_fast_bug_answer_returns_owner_breakdown(self):
        answer = assistant_core.try_fast_bug_answer(
            'group by owner',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Owner breakdown for ticket VT-1544', answer)
        self.assertIn('- Alice Smith: 1', answer)
        self.assertIn('- Unassigned: 1', answer)

    def test_try_fast_bug_answer_priority_followup_uses_open_context(self):
        answer = assistant_core.try_fast_bug_answer(
            'out of which is high priority?',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
            conversation_context=(
                'User: how many open bugs\n'
                'Assistant: Open bugs in ticket VT-1544: 1'
            ),
        )
        self.assertEqual(answer, 'High priority bugs in ticket VT-1544: 1')

    def test_try_fast_bug_answer_priority_count_shorthand(self):
        answer = assistant_core.try_fast_bug_answer(
            'priority count',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Priority breakdown for ticket VT-1544', answer)
        self.assertIn('- High: 1', answer)

    def test_try_fast_bug_answer_high_priority_expands_when_no_exact_high(self):
        bugs = [
            {
                'key': 'VT-2001',
                'summary': 'Critical failure',
                'status': 'Open',
                'priority': 'Highest',
                'assignee': '',
                'resolution': '',
                'sprint': 'Sprint 23',
                'labels': [],
                'components': [],
                'description': '',
            },
            {
                'key': 'VT-2002',
                'summary': 'Major issue',
                'status': 'Open',
                'priority': 'Major',
                'assignee': '',
                'resolution': '',
                'sprint': 'Sprint 23',
                'labels': [],
                'components': [],
                'description': '',
            },
        ]
        answer = assistant_core.try_fast_bug_answer(
            'give me number of high priority bugs',
            bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertEqual(answer, 'Bug counts for ticket VT-1544: total 2, open 2, closed 0, fixed 0.')

    def test_try_fast_bug_answer_returns_assignee_count(self):
        answer = assistant_core.try_fast_bug_answer(
            'how many bugs assigned to alice',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertEqual(answer, 'Bug counts for ticket VT-1544: total 1, open 1, closed 0, fixed 0.')

    def test_try_fast_bug_answer_returns_exact_sprints(self):
        answer = assistant_core.try_fast_bug_answer(
            'give me bugs from sprint 23 and 24',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('VT-1001', answer)
        self.assertIn('VT-1002', answer)
        self.assertIn('VT-1003', answer)

    def test_try_fast_bug_answer_handles_last_n_sprints(self):
        answer = assistant_core.try_fast_bug_answer(
            'bugs raised in last 2 sprints',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Loaded 3 bug tickets', answer)
        self.assertIn('Sprint 24', answer)
        self.assertIn('Sprint 23', answer)

    def test_try_fast_bug_answer_filter_only_asks_follow_up(self):
        answer = assistant_core.try_fast_bug_answer(
            'high priority',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('Would you like count details, bug IDs, or a breakdown', answer)

    def test_try_fast_bug_answer_ambiguous_short_query(self):
        answer = assistant_core.try_fast_bug_answer(
            'hmm',
            self.bugs,
            'ticket VT-1544',
            lambda key: f'[{key}](https://example.test/browse/{key})',
        )
        self.assertIn('request is ambiguous', answer)

    def test_question_flags(self):
        self.assertTrue(assistant_core.question_requests_bug_details('what is this bug and why is it failing?'))
        self.assertTrue(assistant_core.question_requests_kb_context('show me the KB docs for this issue'))
        self.assertFalse(assistant_core.question_requests_kb_context('how many bugs are open?'))

    def test_signature_helpers(self):
        sig = assistant_core.assistant_context_signature('bugs', 'VT-1544', 'VT-1544', self.bugs)
        self.assertEqual(sig[0], 'bugs')
        self.assertTrue(sig[3].startswith('3:'))
        self.assertEqual(assistant_core.bug_dataset_signature(self.bugs), '3:VT-1001|VT-1002|VT-1003')


if __name__ == '__main__':
    unittest.main()
