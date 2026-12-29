"""
QA AI Copilot - Streamlit Web Interface

A professional web UI for AI-powered test generation.

Run with: streamlit run ui.py
"""

import streamlit as st
import pandas as pd
from datetime import datetime
from pathlib import Path

from loguru import logger

# Import project modules
from config import APP_CONFIG, validate_jira_config, validate_google_config, print_config_status
from jira_client import fetch_full_context, JiraError, JiraNotFoundError
from ollama_client import call_llm, check_ollama_health, OllamaError
from context_builder import (
    build_testcase_prompt,
    build_testplan_prompt,
    build_combined_prompt,
)
from exporter import (
    export_md,
    export_docx,
    export_csv,
    parse_test_cases_from_content,
    GENERATED_DIR,
)
from file_loader import load_file, extract_text_from_uploaded_file
from knowledge_base import get_kb, KnowledgeBase
from google_sheets import (
    create_new_spreadsheet,
    append_to_spreadsheet,
    check_gsheets_connection,
    get_spreadsheet_worksheets,
)
from sync_manager import (
    sync_now,
    load_sync_status,
    get_daily_sync_info,
    start_daily_sync,
    stop_daily_sync,
)


# =============================================================================
# Page Configuration
# =============================================================================

st.set_page_config(
    page_title=APP_CONFIG["app_name"],
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for better styling
st.markdown("""
<style>
    .stAlert {
        padding: 10px;
        border-radius: 5px;
    }
    .test-case-card {
        background-color: #f8f9fa;
        border: 1px solid #dee2e6;
        border-radius: 5px;
        padding: 15px;
        margin: 10px 0;
    }
    .priority-p1 { color: #dc3545; font-weight: bold; }
    .priority-p2 { color: #ffc107; font-weight: bold; }
    .priority-p3 { color: #28a745; }
    .duplicate-warning {
        background-color: #fff3cd;
        border: 1px solid #ffc107;
        padding: 10px;
        border-radius: 5px;
        margin: 5px 0;
    }
</style>
""", unsafe_allow_html=True)


# =============================================================================
# Session State Initialization
# =============================================================================

def init_session_state():
    """Initialize session state variables."""
    defaults = {
        'generated_content': None,
        'parsed_test_cases': [],
        'jira_context': None,
        'generation_mode': None,
        'ticket_id': '',
        'show_export_dialog': False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_session_state()


# =============================================================================
# Sidebar - Status & Settings
# =============================================================================

def render_sidebar():
    """Render sidebar with status indicators and settings."""
    with st.sidebar:
        st.title(f"🧪 {APP_CONFIG['app_name']}")
        st.caption(f"v{APP_CONFIG['version']}")
        
        st.divider()
        
        # Connection Status
        st.subheader("🔌 Connection Status")
        
        # JIRA Status
        jira_ok = validate_jira_config()
        st.write(f"{'✅' if jira_ok else '❌'} JIRA: {'Connected' if jira_ok else 'Not configured'}")
        
        # Ollama Status
        ollama_status = check_ollama_health()
        if ollama_status['connected']:
            st.write(f"✅ Ollama: Connected")
            if ollama_status['model_available']:
                st.write(f"   └─ Model: Ready")
            else:
                st.write(f"   └─ ⚠️ Model not found")
        else:
            st.write(f"❌ Ollama: {ollama_status.get('error', 'Not connected')}")
        
        # Google Sheets Status
        gsheets_ok = validate_google_config()
        st.write(f"{'✅' if gsheets_ok else '⚪'} Google Sheets: {'Ready' if gsheets_ok else 'Optional'}")
        
        st.divider()
        
        # Knowledge Base Stats
        st.subheader("📚 Knowledge Base")
        try:
            kb = get_kb()
            stats = kb.get_stats()
            st.write(f"📖 Domain Docs: {stats.get('domain_docs', 0)}")
            st.write(f"🧪 Test Cases: {stats.get('test_cases', 0)}")
        except Exception as e:
            st.write("⚠️ KB not initialized")
        
        st.divider()
        
        # Quick Links
        st.subheader("📁 Generated Files")
        files = list(GENERATED_DIR.glob("*"))
        if files:
            st.caption(f"{len(files)} files in /generated")
            if st.button("🗑️ Clear old files"):
                for f in files:
                    f.unlink()
                st.success("Cleared!")
                st.rerun()
        else:
            st.caption("No generated files yet")


# =============================================================================
# Main Content - Mode Selection
# =============================================================================

def render_mode_selection():
    """Render mode selection tabs."""
    tab1, tab2, tab3 = st.tabs([
        "🧪 Test Cases Generation",
        "📋 Test Plan Creation",
        "📚 Knowledge Base"
    ])
    
    with tab1:
        render_testcase_generation()
    
    with tab2:
        render_testplan_creation()
    
    with tab3:
        render_knowledge_base_management()


# =============================================================================
# Test Case Generation Tab
# =============================================================================

def render_testcase_generation():
    """Render test case generation interface."""
    st.header("🧪 Test Case Generation")
    st.caption("Generate comprehensive test cases from JIRA tickets")
    
    # Input Section
    col1, col2 = st.columns([2, 1])
    
    with col1:
        jira_id = st.text_input(
            "JIRA Ticket/Epic ID",
            placeholder="e.g., PROJ-1234 or PROJ-100 (Epic)",
            value=st.session_state.ticket_id,
            help="Enter a JIRA ticket ID or Epic ID to generate test cases"
        )
    
    with col2:
        include_linked = st.checkbox("Include linked issues", value=True)
    
    # Additional Context
    additional_context = st.text_area(
        "Additional Context (Optional)",
        placeholder="Add any extra requirements, specific scenarios to cover, edge cases to consider...",
        height=100,
    )
    
    # Knowledge Base Options
    col1, col2 = st.columns(2)
    with col1:
        use_domain_kb = st.checkbox("📖 Use Domain Knowledge", value=True)
    with col2:
        use_testcase_kb = st.checkbox("🔍 Check for Duplicates", value=True)
    
    # Generate Button
    if st.button("🚀 Generate Test Cases", type="primary", use_container_width=True):
        if not jira_id:
            st.error("Please enter a JIRA ticket ID")
            return
        
        st.session_state.ticket_id = jira_id
        
        with st.spinner("Generating test cases..."):
            try:
                # Fetch JIRA context
                with st.status("Fetching JIRA ticket...", expanded=True) as status:
                    st.write(f"📥 Fetching {jira_id}...")
                    jira_context = fetch_full_context(jira_id, include_linked=include_linked)
                    st.session_state.jira_context = jira_context
                    
                    ticket = jira_context['ticket']
                    st.write(f"✅ Found: {ticket['summary'][:60]}...")
                    st.write(f"   Type: {ticket['issue_type']}, Priority: {ticket['priority']}")
                    
                    if jira_context['comments']:
                        st.write(f"   💬 {len(jira_context['comments'])} comments")
                    if jira_context['linked_issues']:
                        st.write(f"   🔗 {len(jira_context['linked_issues'])} linked issues")
                    if jira_context['epic_children']:
                        st.write(f"   📚 {len(jira_context['epic_children'])} stories in epic")
                    
                    status.update(label="JIRA data fetched!", state="complete")
                
                # Get knowledge base context
                domain_knowledge = []
                existing_tests = []
                
                if use_domain_kb or use_testcase_kb:
                    with st.status("Searching knowledge base...", expanded=True) as status:
                        kb = get_kb()
                        ticket_components = ticket.get('components', [])
                        preferred_component = ticket_components[0] if ticket_components else None
                        query = "\n".join([
                            ticket.get('summary', ''),
                            ticket.get('description', '')[:600],
                            ticket.get('acceptance_criteria', '')[:400],
                            " ".join(ticket_components),
                            " ".join(ticket.get('labels', [])),
                        ]).strip()
                        
                        if use_domain_kb:
                            domain_knowledge = kb.search_domain(
                                query,
                                limit=6,
                                component=preferred_component,
                            )
                            if not domain_knowledge:
                                domain_knowledge = kb.search_domain(query, limit=6)
                            st.write(f"📖 Found {len(domain_knowledge)} relevant domain docs")
                        
                        if use_testcase_kb:
                            existing_tests = kb.find_similar_tests(query, limit=10)
                            if existing_tests:
                                st.write(f"⚠️ Found {len(existing_tests)} similar existing tests")
                        
                        status.update(label="Knowledge base searched!", state="complete")
                
                # Build prompt and call LLM
                with st.status("Generating test cases with AI...", expanded=True) as status:
                    st.write("🧠 Building context...")
                    system_prompt, user_prompt = build_testcase_prompt(
                        jira_context=jira_context,
                        additional_context=additional_context,
                        domain_knowledge=domain_knowledge,
                        existing_tests=existing_tests,
                    )
                    
                    prompt = build_combined_prompt(system_prompt, user_prompt)
                    st.write(f"📝 Prompt: {len(prompt):,} characters")
                    
                    st.write("🤖 Calling LLM (this may take a minute)...")
                    result = call_llm(prompt)
                    
                    st.session_state.generated_content = result
                    st.session_state.generation_mode = 'test_cases'
                    
                    # Parse test cases
                    st.write("📋 Parsing test cases...")
                    parsed = parse_test_cases_from_content(result)
                    st.session_state.parsed_test_cases = parsed
                    
                    status.update(label=f"Generated {len(parsed)} test cases!", state="complete")
                
                st.success(f"✅ Generated {len(st.session_state.parsed_test_cases)} test cases!")
                st.rerun()
                
            except JiraNotFoundError as e:
                st.error(f"❌ Ticket not found: {jira_id}")
            except JiraError as e:
                st.error(f"❌ JIRA Error: {str(e)}")
            except OllamaError as e:
                st.error(f"❌ LLM Error: {str(e)}")
            except Exception as e:
                st.error(f"❌ Error: {str(e)}")
                logger.exception("Generation failed")
    
    # Display Results
    if st.session_state.parsed_test_cases and st.session_state.generation_mode == 'test_cases':
        render_test_case_results()


def render_test_case_results():
    """Render generated test cases with edit capability."""
    st.divider()
    st.subheader("📝 Generated Test Cases")
    
    test_cases = st.session_state.parsed_test_cases
    
    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total", len(test_cases))
    with col2:
        p1_count = len([tc for tc in test_cases if tc.get('priority') == 'P1'])
        st.metric("P1 (Critical)", p1_count)
    with col3:
        p2_count = len([tc for tc in test_cases if tc.get('priority') == 'P2'])
        st.metric("P2 (High)", p2_count)
    with col4:
        p3_count = len([tc for tc in test_cases if tc.get('priority', 'P3') == 'P3'])
        st.metric("P3 (Medium)", p3_count)
    
    # Convert to DataFrame for editing
    df = pd.DataFrame(test_cases)
    
    # Ensure all columns exist
    columns = ['id', 'title', 'priority', 'type', 'preconditions', 'steps', 'expected_result', 'test_data']
    for col in columns:
        if col not in df.columns:
            df[col] = ''
    
    # Add selection column
    df.insert(0, 'include', True)
    
    # Editable table
    edited_df = st.data_editor(
        df,
        column_config={
            "include": st.column_config.CheckboxColumn("✓", default=True, width="small"),
            "id": st.column_config.TextColumn("ID", width="small"),
            "title": st.column_config.TextColumn("Title", width="large"),
            "priority": st.column_config.SelectboxColumn(
                "Priority",
                options=["P1", "P2", "P3"],
                width="small"
            ),
            "type": st.column_config.SelectboxColumn(
                "Type",
                options=["Functional", "Negative", "Edge Case", "Security", "Performance", "Integration"],
                width="medium"
            ),
            "preconditions": st.column_config.TextColumn("Preconditions", width="medium"),
            "steps": st.column_config.TextColumn("Steps", width="large"),
            "expected_result": st.column_config.TextColumn("Expected Result", width="large"),
            "test_data": st.column_config.TextColumn("Test Data", width="medium"),
        },
        hide_index=True,
        num_rows="dynamic",
        use_container_width=True,
    )
    
    # Update session state with edits
    selected_df = edited_df[edited_df['include'] == True].drop(columns=['include'])
    selected_tests = selected_df.to_dict('records')
    
    st.caption(f"Selected: {len(selected_tests)} of {len(test_cases)} test cases")
    
    # Export Section
    st.divider()
    st.subheader("📤 Export")
    
    col1, col2, col3, col4 = st.columns(4)
    
    ticket_id = st.session_state.ticket_id or "export"
    
    with col1:
        if st.button("📥 Download Markdown", use_container_width=True):
            content = st.session_state.generated_content
            filepath = export_md(content, ticket_id, "test_cases")
            with open(filepath, 'r') as f:
                st.download_button(
                    "⬇️ Download .md",
                    f.read(),
                    file_name=filepath.name,
                    mime="text/markdown",
                )
    
    with col2:
        if st.button("📄 Download Word", use_container_width=True):
            content = st.session_state.generated_content
            filepath = export_docx(content, ticket_id, "test_cases")
            with open(filepath, 'rb') as f:
                st.download_button(
                    "⬇️ Download .docx",
                    f.read(),
                    file_name=filepath.name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
    
    with col3:
        if st.button("📊 Download CSV", use_container_width=True):
            filepath = export_csv(selected_tests, ticket_id)
            with open(filepath, 'r') as f:
                st.download_button(
                    "⬇️ Download .csv",
                    f.read(),
                    file_name=filepath.name,
                    mime="text/csv",
                )
    
    with col4:
        if validate_google_config():
            if st.button("📊 Export to Google Sheets", type="primary", use_container_width=True):
                st.session_state.show_export_dialog = True
        else:
            st.button("📊 Google Sheets (Not configured)", disabled=True, use_container_width=True)
    
    # Google Sheets Export Dialog
    if st.session_state.get('show_export_dialog'):
        render_gsheets_export_dialog(selected_tests, ticket_id)


def render_gsheets_export_dialog(test_cases: list, ticket_id: str):
    """Render Google Sheets export dialog."""
    with st.expander("📊 Export to Google Sheets", expanded=True):
        export_mode = st.radio(
            "Export to:",
            ["Create new spreadsheet", "Append to existing spreadsheet"],
            horizontal=True,
        )
        
        if export_mode == "Create new spreadsheet":
            default_name = f"Test Cases - {ticket_id} - {datetime.now().strftime('%Y%m%d')}"
            sheet_name = st.text_input("Spreadsheet Name", value=default_name)
            
            if st.button("🚀 Create & Export"):
                with st.spinner("Creating spreadsheet..."):
                    try:
                        url = create_new_spreadsheet(test_cases, sheet_name, ticket_id)
                        st.success(f"✅ Created! [Open in Google Sheets]({url})")
                        st.session_state.show_export_dialog = False
                    except Exception as e:
                        st.error(f"❌ Failed: {str(e)}")
        else:
            sheet_url = st.text_input(
                "Spreadsheet URL",
                placeholder="https://docs.google.com/spreadsheets/d/..."
            )
            
            worksheet_name = st.text_input("Worksheet/Tab Name (optional)", value="")
            replace_mode = st.checkbox("Replace existing data (instead of append)")
            
            if st.button("🚀 Export"):
                if not sheet_url:
                    st.error("Please enter a spreadsheet URL")
                else:
                    with st.spinner("Exporting..."):
                        try:
                            url = append_to_spreadsheet(
                                test_cases,
                                sheet_url,
                                worksheet_name or None,
                                ticket_id,
                                replace_all=replace_mode,
                            )
                            st.success(f"✅ Exported! [Open in Google Sheets]({url})")
                            st.session_state.show_export_dialog = False
                        except Exception as e:
                            st.error(f"❌ Failed: {str(e)}")
        
        if st.button("Cancel"):
            st.session_state.show_export_dialog = False
            st.rerun()


# =============================================================================
# Test Plan Creation Tab
# =============================================================================

def render_testplan_creation():
    """Render test plan creation interface."""
    st.header("📋 Test Plan Creation")
    st.caption("Generate professional test plans from PRD documents or JIRA Epics")
    
    # Input mode selection
    input_mode = st.radio(
        "Input Source",
        ["Upload PRD Document", "JIRA Epic ID"],
        horizontal=True,
    )
    
    prd_content = ""
    jira_context = None
    ticket_id = "test_plan"
    
    if input_mode == "Upload PRD Document":
        uploaded_file = st.file_uploader(
            "Upload PRD Document",
            type=["pdf", "docx", "txt", "md"],
            help="Upload your Product Requirements Document"
        )
        
        if uploaded_file:
            # Save temporarily and load
            temp_path = GENERATED_DIR / f"temp_{uploaded_file.name}"
            temp_path.write_bytes(uploaded_file.read())
            prd_content = load_file(str(temp_path))
            temp_path.unlink()
            
            st.success(f"✅ Loaded: {uploaded_file.name} ({len(prd_content):,} characters)")
            ticket_id = uploaded_file.name.split('.')[0]
    
    else:  # JIRA Epic
        epic_id = st.text_input(
            "JIRA Epic ID",
            placeholder="e.g., PROJ-100",
        )
        if epic_id:
            ticket_id = epic_id
            try:
                with st.spinner("Fetching Epic..."):
                    jira_context = fetch_full_context(epic_id, include_linked=True)
                    ticket = jira_context['ticket']
                    prd_content = f"""
# {ticket['summary']}

## Description
{ticket['description']}

## Stories in this Epic
"""
                    for child in jira_context.get('epic_children', []):
                        prd_content += f"- {child['key']}: {child['summary']}\n"
                    
                    st.success(f"✅ Loaded Epic with {len(jira_context.get('epic_children', []))} stories")
            except JiraError as e:
                st.error(f"❌ Failed to fetch Epic: {str(e)}")
    
    # Additional Context
    additional_context = st.text_area(
        "Additional Context (Optional)",
        placeholder="Timeline, team size, specific testing requirements, constraints...",
        height=100,
    )
    
    # Knowledge Base
    use_domain_kb = st.checkbox("📖 Use Domain Knowledge", value=True)
    
    # Generate Button
    if st.button("🚀 Generate Test Plan", type="primary", use_container_width=True):
        if not prd_content:
            st.error("Please upload a PRD or enter an Epic ID")
            return
        
        with st.spinner("Generating test plan..."):
            try:
                # Get domain knowledge
                domain_knowledge = []
                if use_domain_kb:
                    kb = get_kb()
                    domain_knowledge = kb.search_domain(prd_content[:1000], limit=5)
                
                # Build prompt
                system_prompt, user_prompt = build_testplan_prompt(
                    prd_content=prd_content,
                    jira_context=jira_context,
                    additional_context=additional_context,
                    domain_knowledge=domain_knowledge,
                )
                
                prompt = build_combined_prompt(system_prompt, user_prompt)
                
                # Call LLM
                with st.status("Generating test plan...", expanded=True) as status:
                    st.write(f"📝 Prompt: {len(prompt):,} characters")
                    st.write("🤖 Calling LLM...")
                    
                    result = call_llm(prompt)
                    
                    st.session_state.generated_content = result
                    st.session_state.generation_mode = 'test_plan'
                    st.session_state.ticket_id = ticket_id
                    
                    status.update(label="Test plan generated!", state="complete")
                
                st.success("✅ Test Plan generated!")
                st.rerun()
                
            except OllamaError as e:
                st.error(f"❌ LLM Error: {str(e)}")
            except Exception as e:
                st.error(f"❌ Error: {str(e)}")
                logger.exception("Test plan generation failed")
    
    # Display Results
    if st.session_state.generated_content and st.session_state.generation_mode == 'test_plan':
        st.divider()
        st.subheader("📋 Generated Test Plan")
        
        # Display content
        st.markdown(st.session_state.generated_content)
        
        # Export buttons
        st.divider()
        col1, col2 = st.columns(2)
        
        with col1:
            if st.button("📥 Download Markdown", key="tp_md", use_container_width=True):
                content = st.session_state.generated_content
                filepath = export_md(content, ticket_id, "test_plan")
                with open(filepath, 'r') as f:
                    st.download_button(
                        "⬇️ Download .md",
                        f.read(),
                        file_name=filepath.name,
                        mime="text/markdown",
                        key="tp_md_dl",
                    )
        
        with col2:
            if st.button("📄 Download Word", key="tp_docx", use_container_width=True):
                content = st.session_state.generated_content
                filepath = export_docx(content, ticket_id, "test_plan")
                with open(filepath, 'rb') as f:
                    st.download_button(
                        "⬇️ Download .docx",
                        f.read(),
                        file_name=filepath.name,
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key="tp_docx_dl",
                    )


# =============================================================================
# Knowledge Base Management Tab
# =============================================================================

def render_knowledge_base_management():
    """Render knowledge base management interface."""
    st.header("📚 Knowledge Base Management")
    st.caption("Team-first KB workflow with clear Team vs All Teams scope")
    
    try:
        kb = get_kb()
        stats = kb.get_stats()
    except Exception as e:
        st.error(f"Failed to connect to Knowledge Base: {e}")
        return
    
    with st.expander("Organization Summary (All Teams)", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.metric("All Teams Domain Chunks", stats.get('domain_docs', 0))
        with col2:
            st.metric("All Teams Existing Test Cases", stats.get('test_cases', 0))
    
    st.divider()
    
    # Tabs for different KB operations
    kb_tab1, kb_tab2, kb_tab3 = st.tabs([
        "📖 Add Domain Knowledge",
        "🧪 Import Test Cases",
        "🔍 Search KB"
    ])
    
    with kb_tab1:
        st.subheader("Team Knowledge Flow")
        category_options = ["api_spec", "architecture", "business_rule", "compliance", "general"]

        def _move_kb_step(delta: int):
            steps = st.session_state.get("_kb_steps_full", [])
            current = st.session_state.get("kb_workflow_step_full", "1) Select Team")
            if not steps or current not in steps:
                return
            idx = steps.index(current)
            next_idx = max(0, min(len(steps) - 1, idx + delta))
            st.session_state.kb_workflow_step_full = steps[next_idx]

        workflow_steps = [
            "1) Select Team",
            "2) Review Current KB",
            "3) Upload New Knowledge",
            "4) Confirm and Publish",
        ]
        st.session_state["_kb_steps_full"] = workflow_steps
        workflow_step = st.radio(
            "Workflow Step",
            workflow_steps,
            horizontal=True,
            key="kb_workflow_step_full",
        )
        step_rank = {
            "1) Select Team": 1,
            "2) Review Current KB": 2,
            "3) Upload New Knowledge": 3,
            "4) Confirm and Publish": 4,
        }
        st.progress(step_rank[workflow_step] / 4.0)

        kb_teams = [team for team in kb.list_components() if not team.endswith("__draft")]
        folder_teams = []
        kb_folder = Path("knowledge_base")
        if kb_folder.exists():
            folder_teams = [
                entry.name
                for entry in kb_folder.iterdir()
                if entry.is_dir()
                and not entry.name.startswith('.')
                and not entry.name.startswith('_')
                and not entry.name.endswith('.lance')
                and not entry.name.endswith('__draft')
            ]

        teams = sorted(set(kb_teams + folder_teams), key=lambda value: value.lower())
        can_create_teams = APP_CONFIG.get("user_role", "admin") == "admin"
        team_options = ["-- Select Team --"] + teams + (["+ Create new team"] if can_create_teams else [])
        if not team_options:
            st.info("No teams available yet. Ask an admin to create the first team.")
            return

        selected_team = st.selectbox(
            "Which team are you updating?",
            options=team_options,
            help="Choose an existing team, or create a new one",
        )

        team_name = ""
        if selected_team == "-- Select Team --":
            team_name = ""
        elif selected_team == "+ Create new team" and can_create_teams:
            team_name = st.text_input("New Team Name", placeholder="e.g., cms, ad_tech, vms")
        elif selected_team == "+ Create new team":
            st.warning("Only admin can create teams")
            team_name = ""
        else:
            team_name = selected_team
        team_name = team_name.strip()

        current_index = workflow_steps.index(workflow_step)
        can_go_next = current_index < len(workflow_steps) - 1
        if workflow_step == "1) Select Team" and not team_name:
            can_go_next = False

        nav_col1, nav_col2, nav_col3 = st.columns([1, 1, 4])
        with nav_col1:
            st.button(
                "Previous",
                key="kb_prev_step_full",
                disabled=current_index == 0,
                on_click=_move_kb_step,
                args=(-1,),
            )
        with nav_col2:
            st.button(
                "Next",
                key="kb_next_step_full",
                disabled=not can_go_next,
                on_click=_move_kb_step,
                args=(1,),
            )

        if workflow_step == "1) Select Team" and not team_name:
            st.info("Select a team to continue to the next step.")

        draft_component = f"{team_name}__draft" if team_name else ""

        team_docs = kb.get_domain_docs_summary(component=team_name, limit=1000) if team_name else []
        draft_docs = kb.get_domain_docs_summary(component=draft_component, limit=1000) if team_name else []
        team_tests = kb.get_tests_for_component(team_name) if team_name else []

        if workflow_step == "1) Select Team":
            if team_name:
                st.success(f"Current scope: Team = {team_name}")
                health = kb.get_team_health(team_name)
                col_a, col_b, col_c, col_d = st.columns(4)
                with col_a:
                    st.metric("Team Domain Chunks", len(team_docs))
                with col_b:
                    st.metric("Team Domain Sources", health.get("sources", 0))
                with col_c:
                    st.metric("Team Existing Test Cases", len(team_tests))
                with col_d:
                    st.metric("Team Draft Chunks", len(draft_docs))

                with st.expander("Advanced Team Metrics"):
                    quality = kb.get_retrieval_quality_signals(team_name, sample_size=6)
                    col_a, col_b, col_c, col_d = st.columns(4)
                    with col_a:
                        st.metric("Team Avg Similarity", f"{quality.get('avg_similarity', 0.0):.2f}")
                    with col_b:
                        st.metric("Team Low-confidence Hits", quality.get("low_confidence", 0))
                    with col_c:
                        st.metric("Team Stale Sources", health.get("stale_sources", 0))
                    with col_d:
                        st.metric("Team Last Sync Imports", load_sync_status().get("imported", 0))
                    st.caption(
                        f"Team last updated: {health.get('last_updated', 'N/A') or 'N/A'}"
                    )

        if workflow_step == "2) Review Current KB":
            st.caption("Review Team KB (Domain Knowledge + Existing Test Cases)")
            if team_name:
                st.subheader("Team Domain Knowledge")
                if team_docs:
                    source_search = st.text_input("Filter by source name", placeholder="auth, payment, openapi...")
                    category_filter = st.multiselect(
                        "Filter by category",
                        options=sorted({str(item.get("category", "general")) for item in team_docs}),
                    )
                    sort_choice = st.selectbox("Sort by", ["Newest first", "Oldest first", "Source A-Z"])

                    table_rows = []
                    for item in team_docs:
                        table_rows.append({
                            "source": item.get("source", ""),
                            "category": item.get("category", "general"),
                            "updated": item.get("created_at", ""),
                            "preview": item.get("content_preview", ""),
                        })
                    docs_df = pd.DataFrame(table_rows)

                    if source_search:
                        docs_df = docs_df[docs_df["source"].str.contains(source_search, case=False, na=False)]
                    if category_filter:
                        docs_df = docs_df[docs_df["category"].isin(category_filter)]

                    if sort_choice == "Newest first":
                        docs_df = docs_df.sort_values("updated", ascending=False)
                    elif sort_choice == "Oldest first":
                        docs_df = docs_df.sort_values("updated", ascending=True)
                    else:
                        docs_df = docs_df.sort_values("source", ascending=True)

                    st.dataframe(docs_df, use_container_width=True, hide_index=True)
                else:
                    st.info(f"No KB documents found yet for team '{team_name}'")

                st.divider()
                st.subheader("Team Existing Testcase KB")
                if team_tests:
                    tests_df = pd.DataFrame([
                        {
                            "id": test.get("id", ""),
                            "title": test.get("title", ""),
                            "test_type": test.get("test_type", ""),
                            "jira_key": test.get("jira_key", ""),
                            "automation_status": test.get("automation_status", ""),
                            "created_at": test.get("created_at", ""),
                        }
                        for test in team_tests
                    ]).sort_values("created_at", ascending=False)
                    st.dataframe(tests_df, use_container_width=True, hide_index=True)
                else:
                    st.info(f"No testcase KB entries found yet for team '{team_name}'")
            else:
                st.info("Select or create a team to review KB contents")

            st.divider()
            st.subheader("Google Sheets Sync")
            st.caption("Sync existing test cases from Google Sheets into testcase KB")

            default_url = st.session_state.get("sync_sheet_url_full", "")
            sync_sheet_url = st.text_input(
                "Spreadsheet URL",
                value=default_url,
                key="sync_sheet_url_full",
                placeholder="https://docs.google.com/spreadsheets/d/...",
            )
            sync_worksheet = st.text_input(
                "Worksheet (optional)",
                value=st.session_state.get("sync_worksheet_full", "Test Cases"),
                key="sync_worksheet_full",
            )
            sync_component = st.text_input(
                "Default Component/Team",
                value=team_name,
                key="sync_component_full",
            )

            daily_hour = st.number_input(
                "Daily sync hour (0-23)",
                min_value=0,
                max_value=23,
                value=int(st.session_state.get("sync_daily_hour_full", 2)),
                step=1,
                key="sync_daily_hour_full",
            )

            daemon_info = get_daily_sync_info()
            status = load_sync_status()

            sync_col1, sync_col2, sync_col3 = st.columns(3)
            with sync_col1:
                if st.button("Sync Now", key="sync_now_full", type="primary"):
                    if not sync_sheet_url.strip():
                        st.error("Enter a Google Sheets URL first")
                    else:
                        try:
                            result = sync_now(sync_sheet_url.strip(), sync_worksheet.strip(), sync_component.strip())
                            st.success(f"Sync completed. Imported {result.get('imported', 0)} testcase(s).")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Sync failed: {exc}")
            with sync_col2:
                if st.button("Start Daily Sync", key="start_daily_sync_full", disabled=daemon_info.get("running", False)):
                    if not sync_sheet_url.strip():
                        st.error("Enter a Google Sheets URL first")
                    else:
                        try:
                            info = start_daily_sync(
                                sync_sheet_url.strip(),
                                sync_worksheet.strip(),
                                sync_component.strip(),
                                int(daily_hour),
                            )
                            st.success(f"Daily sync started (pid: {info.get('pid')})")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Could not start daily sync: {exc}")
            with sync_col3:
                if st.button("Stop Daily Sync", key="stop_daily_sync_full", disabled=not daemon_info.get("running", False)):
                    info = stop_daily_sync()
                    if info.get("running", False):
                        st.warning("Daily sync still running")
                    else:
                        st.success("Daily sync stopped")
                    st.rerun()

            daemon_info = get_daily_sync_info()
            if daemon_info.get("running", False):
                st.info(
                    f"Daily sync running (pid: {daemon_info.get('pid')}) at {daemon_info.get('daily_hour'):02d}:00 | "
                    f"Log: {daemon_info.get('log_file')}"
                )
            else:
                st.caption("Daily sync is not running")

            if status:
                if status.get("success"):
                    st.caption(
                        f"Last sync: {status.get('last_run', 'N/A')} | Imported: {status.get('imported', 0)} | Team scope: {sync_component or 'N/A'}"
                    )
                else:
                    st.caption(
                        f"Last sync failed: {status.get('last_run', 'N/A')} | Error: {status.get('error', 'Unknown')}"
                    )

        if workflow_step == "3) Upload New Knowledge":
            st.divider()
            st.subheader("Upload New Knowledge for Selected Team")

            upload_mode = st.radio(
                "When source already exists",
                ["Append", "Replace same source"],
                horizontal=True,
            )
            publish_mode = st.radio(
                "Destination",
                ["Publish directly", "Save as draft"],
                horizontal=True,
            )

            uploaded_docs = st.file_uploader(
                "Upload documents",
                type=["txt", "md", "json", "yaml", "yml", "pdf", "docx", "pptx", "csv", "xlsx", "xls", "xml"],
                accept_multiple_files=True,
                help="Files are chunked and indexed into domain KB",
                key="team_kb_upload",
            )

            preview_editor = None
            if uploaded_docs:
                existing_sources = {
                    str(item.get("source", "")).split("#chunk", 1)[0]
                    for item in team_docs
                }
                preview_rows = []
                for index, uploaded in enumerate(uploaded_docs):
                    text_content = extract_text_from_uploaded_file(uploaded)
                    inferred = "general"
                    path_lower = uploaded.name.lower()
                    if any(token in path_lower for token in ("openapi", "swagger", "graphql", "api")):
                        inferred = "api_spec"
                    elif any(token in path_lower for token in ("architecture", "design", "adr", "infra")):
                        inferred = "architecture"
                    elif any(token in path_lower for token in ("prd", "requirement", "business", "workflow", "rule")):
                        inferred = "business_rule"
                    elif any(token in path_lower for token in ("compliance", "security", "privacy", "auth")):
                        inferred = "compliance"

                    preview_rows.append({
                        "row_id": index,
                        "file": uploaded.name,
                        "size_kb": round(len(uploaded.getvalue()) / 1024.0, 1),
                        "category": inferred,
                        "estimated_chunks": kb.estimate_chunk_count(text_content),
                        "duplicate_source": uploaded.name in existing_sources,
                    })

                st.caption("Upload Preview (edit category before indexing)")
                preview_df = pd.DataFrame(preview_rows)
                preview_editor = st.data_editor(
                    preview_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "category": st.column_config.SelectboxColumn("category", options=category_options, required=True),
                    },
                    disabled=["row_id", "file", "size_kb", "estimated_chunks", "duplicate_source"],
                )

                dup_count = int(preview_df["duplicate_source"].sum())
                if dup_count > 0 and upload_mode == "Append":
                    st.warning(f"{dup_count} file(s) have duplicate sources. Append mode may add noisy duplicates.")

            if st.button("📤 Index Files"):
                if not team_name:
                    st.error("Please select or enter a team name")
                elif not uploaded_docs:
                    st.error("Please upload at least one file")
                elif preview_editor is None:
                    st.error("Upload preview is not ready")
                else:
                    destination_component = team_name if publish_mode == "Publish directly" else f"{team_name}__draft"
                    uploaded_count = 0
                    skipped_count = 0
                    replaced_chunks = 0
                    total_chunks = 0
                    errors = []

                    category_map = {}
                    for _, row in preview_editor.iterrows():
                        category_map[str(row["file"])] = str(row["category"])

                    with st.spinner("Indexing files into KB..."):
                        for uploaded in uploaded_docs:
                            try:
                                text_content = extract_text_from_uploaded_file(uploaded).strip()
                                if not text_content:
                                    skipped_count += 1
                                    errors.append(f"{uploaded.name}: empty content")
                                    continue

                                category = category_map.get(uploaded.name, "general")
                                if category not in category_options:
                                    skipped_count += 1
                                    errors.append(f"{uploaded.name}: invalid category '{category}'")
                                    continue

                                if upload_mode == "Replace same source":
                                    replaced_chunks += kb.delete_domain_docs_by_source_prefix(destination_component, uploaded.name)

                                chunk_estimate = kb.estimate_chunk_count(text_content)
                                kb.add_domain_doc(
                                    content=text_content,
                                    category=category,
                                    component=destination_component,
                                    source=uploaded.name,
                                )
                                uploaded_count += 1
                                total_chunks += chunk_estimate
                            except Exception as e:
                                skipped_count += 1
                                errors.append(f"{uploaded.name}: {str(e)}")

                    st.session_state.kb_import_summary = {
                        "team": team_name,
                        "destination": destination_component,
                        "uploaded": uploaded_count,
                        "skipped": skipped_count,
                        "replaced_chunks": replaced_chunks,
                        "chunks": total_chunks,
                        "errors": errors,
                    }
                    st.rerun()

            with st.expander("Advanced: Bulk Import Repository Knowledge"):
                default_repo_kb = str(Path("knowledge_base"))
                repo_kb_path = st.text_input(
                    "Repository Knowledge Folder",
                    value=default_repo_kb,
                    help="Imports .md/.txt/.json/.yaml files and auto-categorizes them",
                )
                if st.button("⚡ Auto-import Repository Knowledge"):
                    with st.spinner("Importing repository knowledge..."):
                        try:
                            imported = kb.import_documents_from_repository(repo_kb_path)
                            st.success(f"✅ Imported {imported} domain document chunks")
                            st.rerun()
                        except Exception as e:
                            st.error(f"❌ Import failed: {str(e)}")

        if workflow_step == "4) Confirm and Publish":
            st.divider()
            st.subheader("Confirm and Publish")

            summary = st.session_state.get("kb_import_summary")
            if summary:
                st.success(
                    f"Indexed {summary.get('uploaded', 0)} file(s), "
                    f"generated ~{summary.get('chunks', 0)} chunks, "
                    f"skipped {summary.get('skipped', 0)} file(s)."
                )
                st.caption(f"Replaced chunks: {summary.get('replaced_chunks', 0)}")
                if summary.get("errors"):
                    with st.expander("View indexing errors"):
                        for item in summary.get("errors", []):
                            st.write(f"- {item}")
            else:
                st.info("No recent upload summary yet.")

            if team_name and draft_docs:
                publish_behavior = st.radio(
                    "Publishing behavior",
                    ["Merge draft with live", "Replace live with draft"],
                    horizontal=True,
                )
                if st.button("✅ Publish Draft to Live Team KB"):
                    try:
                        publish_result = kb.publish_team_draft(
                            team_name,
                            replace_team=(publish_behavior == "Replace live with draft"),
                        )
                        st.success(
                            f"Published {publish_result.get('published', 0)} chunk(s). "
                            f"Replaced {publish_result.get('replaced', 0)} live chunk(s)."
                        )
                        st.rerun()
                    except Exception as e:
                        st.error(f"Publish failed: {str(e)}")
            elif team_name:
                st.info("No draft documents pending for this team.")

        st.divider()
        
        doc_content = st.text_area(
            "Document Content",
            placeholder="Paste API spec, architecture docs, business rules...",
            height=200,
        )
        
        col1, col2 = st.columns(2)
        with col1:
            category = st.selectbox(
                "Category",
                category_options,
            )
        with col2:
            default_component = team_name.strip() if team_name else ""
            component = st.text_input("Component/Team", value=default_component, placeholder="e.g., user-service")
        
        source = st.text_input("Source", placeholder="e.g., api-docs.yaml")
        
        if st.button("➕ Add Document"):
            if not doc_content:
                st.error("Please enter document content")
            else:
                with st.spinner("Adding document..."):
                    try:
                        doc_id = kb.add_domain_doc(
                            content=doc_content,
                            category=category,
                            component=component,
                            source=source or "manual_entry",
                        )
                        st.success(f"✅ Added document: {doc_id}")
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Failed: {str(e)}")
    
    with kb_tab2:
        st.subheader("Import Existing Test Cases")
        
        uploaded_csv = st.file_uploader(
            "Upload CSV file",
            type=["csv"],
            help="CSV with columns: id, title, (steps or content), expected_result",
        )
        
        component_default = st.text_input("Default Component", placeholder="e.g., auth-service")
        
        if uploaded_csv and st.button("📥 Import Test Cases"):
            temp_path = GENERATED_DIR / f"temp_{uploaded_csv.name}"
            temp_path.write_bytes(uploaded_csv.read())
            
            with st.spinner("Importing..."):
                try:
                    count = kb.import_test_cases_from_csv(str(temp_path), component_default)
                    temp_path.unlink()
                    st.success(f"✅ Imported {count} test cases!")
                    st.rerun()
                except Exception as e:
                    temp_path.unlink()
                    st.error(f"❌ Import failed: {str(e)}")
    
    with kb_tab3:
        st.subheader("Search Knowledge Base")
        
        search_query = st.text_input("Search Query", placeholder="Enter search terms...")
        search_type = st.radio("Search in:", ["Domain Knowledge", "Existing Test Cases"], horizontal=True)
        
        if st.button("🔍 Search") and search_query:
            with st.spinner("Searching..."):
                try:
                    if search_type == "Domain Knowledge":
                        results = kb.search_domain(search_query, limit=10)
                    else:
                        results = kb.find_similar_tests(search_query, limit=10, threshold=0.5)
                    
                    if results:
                        st.success(f"Found {len(results)} results")
                        for r in results:
                            with st.expander(f"{r.get('id', 'N/A')} - Similarity: {r.get('similarity', 0):.2%}"):
                                if 'title' in r:
                                    st.write(f"**Title:** {r['title']}")
                                st.write(f"**Content:** {r.get('content', '')[:500]}...")
                    else:
                        st.info("No results found")
                except Exception as e:
                    st.error(f"Search failed: {str(e)}")


# =============================================================================
# Main App
# =============================================================================

def main():
    """Main application entry point."""
    render_sidebar()
    render_mode_selection()


if __name__ == "__main__":
    main()
