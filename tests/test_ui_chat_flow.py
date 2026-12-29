import sys
import types
import unittest

import assistant_core


class _SessionState(dict):
    def __getattr__(self, name):
        return self.get(name)

    def __setattr__(self, name, value):
        self[name] = value


class _DummyContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None
        return _noop


class _FakeStreamlit(types.ModuleType):
    def __init__(self):
        super().__init__('streamlit')
        self.session_state = _SessionState()
        self.sidebar = _DummyContext()

    def set_page_config(self, *args, **kwargs):
        return None

    def markdown(self, *args, **kwargs):
        return None

    def title(self, *args, **kwargs):
        return None

    def caption(self, *args, **kwargs):
        return None

    def divider(self, *args, **kwargs):
        return None

    def header(self, *args, **kwargs):
        return None

    def subheader(self, *args, **kwargs):
        return None

    def write(self, *args, **kwargs):
        return None

    def info(self, *args, **kwargs):
        return None

    def warning(self, *args, **kwargs):
        return None

    def error(self, *args, **kwargs):
        return None

    def success(self, *args, **kwargs):
        return None

    def stop(self):
        return None

    def rerun(self):
        return None

    def autorefresh(self, *args, **kwargs):
        return None

    def fragment(self, *args, **kwargs):
        def decorator(func):
            return func
        return decorator

    def columns(self, spec, *args, **kwargs):
        count = spec if isinstance(spec, int) else len(spec)
        return [_DummyContext() for _ in range(count)]

    def container(self, *args, **kwargs):
        return _DummyContext()

    def expander(self, *args, **kwargs):
        return _DummyContext()

    def status(self, *args, **kwargs):
        return _DummyContext()

    def spinner(self, *args, **kwargs):
        return _DummyContext()

    def form(self, *args, **kwargs):
        return _DummyContext()

    def chat_message(self, *args, **kwargs):
        return _DummyContext()

    def radio(self, label, options, *args, **kwargs):
        if kwargs.get('key') == 'assistant_mode_selector':
            return 'Bugs'
        return options[-1] if options else None

    def button(self, *args, **kwargs):
        return False

    def text_input(self, *args, **kwargs):
        if 'value' in kwargs and kwargs['value'] is not None:
            return kwargs['value']
        return ''

    def text_area(self, *args, **kwargs):
        if 'value' in kwargs and kwargs['value'] is not None:
            return kwargs['value']
        return ''

    def selectbox(self, label, options, *args, **kwargs):
        return options[0] if options else None

    def file_uploader(self, *args, **kwargs):
        return None

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None
        return _noop


fake_streamlit = _FakeStreamlit()
sys.modules['streamlit'] = fake_streamlit

fake_pandas = types.ModuleType('pandas')
sys.modules['pandas'] = fake_pandas

fake_config = types.ModuleType('config')
fake_config.APP_CONFIG = {}
fake_config.OLLAMA_CONFIG = {'model': 'fake-model'}
fake_config.JIRA_CONFIG = {'base_url': 'https://example.test'}
fake_config.validate_jira_config = lambda: True
sys.modules['config'] = fake_config

fake_jira_client = types.ModuleType('jira_client')
fake_jira_client.fetch_bugs_from_filter = lambda *args, **kwargs: []
fake_jira_client.fetch_full_context = lambda *args, **kwargs: {}
fake_jira_client.fetch_full_context_streaming = lambda *args, **kwargs: {}
fake_jira_client.search_issues_detailed = lambda *args, **kwargs: []
fake_jira_client.JiraError = Exception
fake_jira_client.JiraNotFoundError = Exception
sys.modules['jira_client'] = fake_jira_client

fake_knowledge_base = types.ModuleType('knowledge_base')
fake_knowledge_base.get_kb = lambda: types.SimpleNamespace(search_domain=lambda *args, **kwargs: [])
sys.modules['knowledge_base'] = fake_knowledge_base

fake_ollama_client = types.ModuleType('ollama_client')
fake_ollama_client.call_llm = lambda *args, **kwargs: 'stubbed-llm-response'
fake_ollama_client.call_llm_stream = lambda *args, **kwargs: iter(['stubbed-llm-response'])
fake_ollama_client.check_ollama_health = lambda: {'connected': True, 'model_available': True}
fake_ollama_client.OllamaError = Exception
sys.modules['ollama_client'] = fake_ollama_client

fake_context_builder = types.ModuleType('context_builder')
fake_context_builder.build_testcase_prompt = lambda *args, **kwargs: ''
fake_context_builder.build_testplan_prompt = lambda *args, **kwargs: ''
fake_context_builder.build_combined_prompt = lambda *args, **kwargs: ''
fake_context_builder.build_codediff_prompt = lambda *args, **kwargs: ''
fake_context_builder.build_coverage_gap_prompt = lambda *args, **kwargs: ''
sys.modules['context_builder'] = fake_context_builder

fake_exporter = types.ModuleType('exporter')
fake_exporter.export_md = lambda *args, **kwargs: ''
fake_exporter.export_docx = lambda *args, **kwargs: ''
fake_exporter.parse_test_cases_from_content = lambda *args, **kwargs: []
fake_exporter.GENERATED_DIR = 'generated'
sys.modules['exporter'] = fake_exporter

fake_file_loader = types.ModuleType('file_loader')
fake_file_loader.load_file = lambda *args, **kwargs: ''
fake_file_loader.extract_text_from_uploaded_file = lambda *args, **kwargs: ''
sys.modules['file_loader'] = fake_file_loader

import ui  # noqa: E402


class FakeFuture:
    def __init__(self, result_value, done=True):
        self._result_value = result_value
        self._done = done

    def done(self):
        return self._done

    def result(self):
        return self._result_value


class FakeExecutor:
    def __init__(self, future):
        self.future = future
        self.calls = []

    def submit(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.future


class AssistantUiChatFlowTests(unittest.TestCase):
    def setUp(self):
        ui.st.session_state.clear()
        ui.APP_CONFIG['assistant_max_sessions'] = 5
        ui.st.session_state.assistant_messages = [{'role': 'assistant', 'content': 'intro'}]
        ui.st.session_state.assistant_mode = 'bugs'
        ui.st.session_state.assistant_bug_scope = 'VT-1544'
        ui.st.session_state.assistant_bug_loaded_scope = 'VT-1544'
        ui.st.session_state.assistant_bug_scope_label = 'ticket VT-1544'
        ui.st.session_state.assistant_bug_results = [
            {
                'key': 'VT-1001',
                'summary': 'Login fails for valid users',
                'status': 'Open',
                'priority': 'High',
                'resolution': '',
                'sprint': 'Sprint 23',
                'labels': ['login', 'ui'],
                'components': ['auth'],
                'description': 'Users cannot login after a password reset.',
            }
        ]
        ui.st.session_state.assistant_answer_cache = {}
        ui.st.session_state.assistant_answer_future = None
        ui.st.session_state.assistant_answer_fetching = False
        ui.st.session_state.assistant_answer_started_at = 0.0
        ui.st.session_state.assistant_answer_question = ''
        ui.st.session_state.assistant_answer_pending_context_signature = None
        ui.st.session_state.assistant_answer_future_cache_key = None

        self.original_executor = ui._ASSISTANT_ANSWER_EXECUTOR

    def tearDown(self):
        ui._ASSISTANT_ANSWER_EXECUTOR = self.original_executor
        ui.APP_CONFIG['assistant_max_sessions'] = 5
        ui.st.session_state.clear()

    def _seed_assistant_sessions(self, count):
        sessions = {}
        for index in range(1, count + 1):
            session_id = f'session-{index}'
            sessions[session_id] = {
                'name': f'Session {index}',
                'created_at': float(index),
                'updated_at': float(index),
                'snapshot': {
                    'assistant_messages': [{'role': 'assistant', 'content': f'intro {index}'}],
                    'assistant_mode': 'general',
                    'assistant_bug_scope': '',
                    'assistant_bug_results': [],
                    'assistant_bug_scope_label': '',
                    'assistant_bug_loaded_scope': '',
                    'assistant_bug_fetch_error': '',
                    'assistant_answer_cache': {},
                },
            }
        ui.st.session_state.assistant_sessions = sessions
        ui.st.session_state.assistant_session_counter = count
        ui.st.session_state.assistant_active_session_id = f'session-{count}'

    def test_create_new_session_returns_none_at_five_limit(self):
        self._seed_assistant_sessions(5)

        new_session_id, evicted_names = ui._create_new_assistant_session(keep_scope=False)

        self.assertEqual(len(ui.st.session_state.assistant_sessions), 5)
        self.assertIsNone(new_session_id)
        self.assertEqual(evicted_names, [])

    def test_create_new_session_respects_limit_one(self):
        ui.APP_CONFIG['assistant_max_sessions'] = 1
        self._seed_assistant_sessions(1)

        new_session_id, evicted_names = ui._create_new_assistant_session(keep_scope=False)

        self.assertEqual(len(ui.st.session_state.assistant_sessions), 1)
        self.assertIsNone(new_session_id)
        self.assertEqual(evicted_names, [])

    def test_delete_session_frees_slot_for_new_session(self):
        self._seed_assistant_sessions(5)

        deleted, deleted_name = ui._delete_assistant_session('session-2')
        self.assertTrue(deleted)
        self.assertEqual(deleted_name, 'Session 2')
        self.assertEqual(len(ui.st.session_state.assistant_sessions), 4)

        new_session_id, _ = ui._create_new_assistant_session(keep_scope=False)
        self.assertIsNotNone(new_session_id)
        self.assertEqual(len(ui.st.session_state.assistant_sessions), 5)

    def test_delete_active_session_switches_to_remaining_session(self):
        self._seed_assistant_sessions(3)
        ui._switch_assistant_session('session-2')

        deleted, _ = ui._delete_assistant_session('session-2')

        self.assertTrue(deleted)
        self.assertEqual(ui.st.session_state.assistant_active_session_id, 'session-3')

    def test_create_new_session_keep_scope_copies_scope_state(self):
        self._seed_assistant_sessions(2)
        ui.st.session_state.assistant_mode = 'bugs'
        ui.st.session_state.assistant_bug_scope = 'VT-2216'
        ui.st.session_state.assistant_bug_loaded_scope = 'VT-2216'
        ui.st.session_state.assistant_bug_scope_label = 'ticket VT-2216'
        ui.st.session_state.assistant_bug_fetch_error = 'scope warning'
        ui.st.session_state.assistant_bug_results = [{'key': 'VT-1'}]

        new_session_id, _ = ui._create_new_assistant_session(keep_scope=True)
        snapshot = ui.st.session_state.assistant_sessions[new_session_id]['snapshot']

        self.assertEqual(snapshot['assistant_mode'], 'bugs')
        self.assertEqual(snapshot['assistant_bug_scope'], 'VT-2216')
        self.assertEqual(snapshot['assistant_bug_loaded_scope'], 'VT-2216')
        self.assertEqual(snapshot['assistant_bug_scope_label'], 'ticket VT-2216')
        self.assertEqual(snapshot['assistant_bug_fetch_error'], 'scope warning')
        self.assertEqual(snapshot['assistant_bug_results'], [{'key': 'VT-1'}])

    def test_init_session_manager_trims_existing_sessions_to_cap(self):
        ui.APP_CONFIG['assistant_max_sessions'] = 3
        self._seed_assistant_sessions(6)

        ui._init_assistant_session_manager()

        self.assertEqual(len(ui.st.session_state.assistant_sessions), 3)
        self.assertIn(ui.st.session_state.assistant_active_session_id, ui.st.session_state.assistant_sessions)

    def test_set_session_notice_increments_token_every_time(self):
        ui.st.session_state.assistant_session_notice_token = 0

        ui._set_assistant_session_notice('first', level='success', ttl_seconds=5)
        first_token = ui.st.session_state.assistant_session_notice_token

        ui._set_assistant_session_notice('second', level='success', ttl_seconds=5)
        second_token = ui.st.session_state.assistant_session_notice_token

        self.assertEqual(first_token, 1)
        self.assertEqual(second_token, 2)
        self.assertEqual(ui.st.session_state.assistant_session_notice, 'second')

    def test_submit_uses_cached_answer_for_same_scope_and_question(self):
        cache_key = (
            assistant_core.assistant_context_signature(
                'bugs',
                'VT-1544',
                'VT-1544',
                ui.st.session_state.assistant_bug_results,
            ),
            assistant_core.normalize_question_text('how many bugs are open?'),
        )
        ui.st.session_state.assistant_answer_cache[cache_key] = 'Open bugs in ticket VT-1544: 1'

        fake_executor = FakeExecutor(FakeFuture('should not be used'))
        ui._ASSISTANT_ANSWER_EXECUTOR = fake_executor

        accepted = ui._submit_assistant_question('how many bugs are open?')

        self.assertTrue(accepted)
        self.assertEqual(len(fake_executor.calls), 0)
        self.assertEqual(ui.st.session_state.assistant_messages[-2]['role'], 'user')
        self.assertEqual(ui.st.session_state.assistant_messages[-1]['role'], 'assistant')
        self.assertEqual(ui.st.session_state.assistant_messages[-1]['content'], 'Open bugs in ticket VT-1544: 1')

    def test_poll_discards_stale_answer_after_scope_change(self):
        fake_future = FakeFuture('Open bugs in ticket VT-1544: 1', done=True)
        fake_executor = FakeExecutor(fake_future)
        ui._ASSISTANT_ANSWER_EXECUTOR = fake_executor

        accepted = ui._submit_assistant_question('how many bugs are open?')
        self.assertTrue(accepted)

        ui.st.session_state.assistant_bug_scope = 'VT-9999'
        ui.st.session_state.assistant_bug_loaded_scope = 'VT-9999'
        ui.st.session_state.assistant_bug_scope_label = 'ticket VT-9999'
        ui.st.session_state.assistant_bug_results = []

        ui._poll_assistant_answer()

        contents = [message['content'] for message in ui.st.session_state.assistant_messages]
        self.assertIn('how many bugs are open?', contents)
        self.assertNotIn('Open bugs in ticket VT-1544: 1', contents)
        self.assertIsNone(ui.st.session_state.assistant_answer_future)
        self.assertFalse(ui.st.session_state.assistant_answer_fetching)


if __name__ == '__main__':
    unittest.main()
