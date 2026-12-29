import sys
import types
import unittest
import time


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

    def toggle(self, label, *args, **kwargs):
        return False

    def form_submit_button(self, *args, **kwargs):
        return False

    def empty(self, *args, **kwargs):
        return _DummyContext()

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
fake_config.APP_CONFIG = {'assistant_max_sessions': 5}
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

import ui


class ChatAndBugDebugTests(unittest.TestCase):
    def setUp(self):
        ui.st.session_state.clear()
        ui.st.session_state.assistant_messages = [{'role': 'assistant', 'content': 'Ask me about quality.'}]
        ui.st.session_state.assistant_mode = 'general'
        ui.st.session_state.assistant_bug_scope = ''
        ui.st.session_state.assistant_bug_loaded_scope = ''
        ui.st.session_state.assistant_bug_scope_label = ''
        ui.st.session_state.assistant_bug_results = []
        ui.st.session_state.assistant_bug_fetching = False
        ui.st.session_state.assistant_bug_future = None
        ui.st.session_state.assistant_answer_cache = {}
        ui.st.session_state.assistant_stream_pending = None
        ui.st.session_state.assistant_answer_fetching = False
        ui.st.session_state.assistant_input_text = ''

    def tearDown(self):
        ui.st.session_state.clear()

    def test_form_submit_with_text_sends_question(self):
        """Test that entering text and submitting sends the question"""
        question = 'How many test cases should I write?'
        ui._handle_assistant_send(question)
        
        # Verify message was added to chat history
        self.assertIn(question, [m['content'] for m in ui.st.session_state.assistant_messages])
        # Verify stream pending was set
        self.assertIsNotNone(ui.st.session_state.assistant_stream_pending)
        self.assertEqual(ui.st.session_state.assistant_stream_pending.get('question'), question)

    def test_empty_question_not_sent(self):
        """Test that empty questions are not sent"""
        question = ''
        ui._handle_assistant_send(question)
        
        # Should return early, no stream pending
        self.assertIsNone(ui.st.session_state.assistant_stream_pending)

    def test_bug_scope_input_triggers_fetch(self):
        """Test that entering a bug scope triggers fetch"""
        ui.st.session_state.assistant_mode = 'bugs'
        ui.st.session_state.assistant_bug_scope = 'VT-1234'
        
        # Call the queue function
        ui._queue_bug_scope_fetch()
        
        # Verify fetching flag set
        self.assertTrue(ui.st.session_state.assistant_bug_fetching)
        # Verify future was submitted
        self.assertIsNotNone(ui.st.session_state.assistant_bug_future)

    def test_bug_scope_cleared_when_empty(self):
        """Test that clearing bug scope resets state"""
        ui.st.session_state.assistant_bug_scope = ''
        ui.st.session_state.assistant_bug_results = [{'key': 'VT-1', 'summary': 'Test bug'}]
        
        ui._queue_bug_scope_fetch()
        
        # Should be cleared
        self.assertEqual(ui.st.session_state.assistant_bug_results, [])
        self.assertEqual(ui.st.session_state.assistant_bug_fetching, False)

    def test_chat_message_appended_to_history(self):
        """Test that messages are appended to history correctly"""
        initial_count = len(ui.st.session_state.assistant_messages)
        
        # Use a longer question to avoid clarification prompt
        ui._handle_assistant_send('How many test cases should I write for this feature?')
        
        # Should have one more message (the user question, not clarification)
        new_count = len(ui.st.session_state.assistant_messages)
        self.assertEqual(new_count, initial_count + 1)
        
        # Last message should be the user's question
        last_message = ui.st.session_state.assistant_messages[-1]
        self.assertEqual(last_message['role'], 'user')
        self.assertIn('test cases', last_message['content'].lower())

    def test_ask_disabled_when_answer_fetching(self):
        """Test that ask button disables during answer fetching"""
        ui.st.session_state.assistant_answer_fetching = True
        ui.st.session_state.assistant_answer_future = type('MockFuture', (), {'done': lambda self: False})()
        
        has_pending = ui._has_pending_assistant_work()
        self.assertTrue(has_pending)

    def test_ask_enabled_when_no_work(self):
        """Test that ask button is enabled when no work pending"""
        ui.st.session_state.assistant_answer_fetching = False
        ui.st.session_state.assistant_answer_future = None
        ui.st.session_state.assistant_bug_fetching = False
        ui.st.session_state.assistant_bug_future = None
        ui.st.session_state.assistant_stream_pending = None
        
        has_pending = ui._has_pending_assistant_work()
        self.assertFalse(has_pending)


if __name__ == '__main__':
    unittest.main()
