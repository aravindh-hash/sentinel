# Project Structure

This document describes the organized folder structure of the QA_AI_Project.

## Directory Layout

```
QA_AI_Project/
├── src/                          # Main source code
│   ├── core/                     # Core business logic
│   │   ├── assistant_core.py     # Assistant question/answer logic
│   │   ├── context_builder.py    # Prompt and context building
│   │   ├── jira_client.py        # JIRA API integration
│   │   ├── knowledge_base.py     # Vector DB and KB search
│   │   ├── ollama_client.py      # Local LLM integration
│   │   ├── persistence.py        # Session/state persistence
│   │   └── prompt_builder.py     # Prompt template construction
│   │
│   ├── ui/                       # User interface
│   │   ├── ui.py                 # Main Streamlit application
│   │   ├── ui_assistant.py       # Assistant panel components
│   │   └── ui_full.py            # Legacy full UI
│   │
│   └── integrations/             # External service integrations
│       ├── github_client.py       # GitHub API integration
│       ├── google_sheets.py       # Google Sheets sync
│       ├── infra_generator.py     # Infrastructure generation
│       ├── sync_gsheets_to_lancedb.py  # Google Sheets sync
│       └── sync_manager.py        # Data synchronization
│
├── utils/                        # Utility functions and helpers
│   ├── exporter.py              # Test case export (MD/DOCX)
│   ├── file_loader.py           # Document file loading
│   ├── debug_jira_connection.py # JIRA debugging utilities
│   ├── generate_presentation.py # Presentation generation
│   └── (other utilities)
│
├── tests/                       # Test files
│   ├── test_robustness_validation.py
│   └── (other test files)
│
├── docs/                        # Documentation
│   ├── AWS_ARCHITECTURE.md      # AWS infrastructure details
│   ├── SYSTEM_ARCHITECTURE.md   # System design documentation
│   └── PROJECT_STRUCTURE.md     # This file
│
├── generated/                   # Generated output files
├── knowledge_base/             # KB data and embeddings
├── uploads/                    # Uploaded files
│
├── app.py                       # CLI entry point
├── ui.py                        # Streamlit launcher (re-exports src/ui/ui.py)
├── config.py                    # Configuration
├── requirements.txt             # Python dependencies
├── .env                         # Environment variables
└── .env.example                 # Example environment variables
```

## Module Organization

### src/core/ - Core Business Logic
Contains the core functionality of the application:
- **assistant_core.py**: Query validation, bug analysis, and answer generation
- **jira_client.py**: JIRA API interactions
- **ollama_client.py**: Local LLM integration
- **knowledge_base.py**: Vector database searches
- **context_builder.py**: Prompt engineering
- **persistence.py**: Session state management

### src/ui/ - User Interface
Streamlit-based web interface:
- **ui.py**: Main application with all page modes
- **ui_assistant.py**: Extracted assistant chat panel
- **ui_full.py**: Legacy alternative UI

### src/integrations/ - External Integrations
Third-party service integrations:
- GitHub for code diff analysis
- Google Sheets for KB syncing
- External APIs

### utils/ - Utility Functions
Helper functions and scripts:
- File loading and processing
- Export functionality
- Debugging tools

### tests/ - Test Suite
Test files for validation and debugging

### docs/ - Documentation
Architecture and design documents

## Running the Application

### Streamlit UI
```bash
streamlit run ui.py
```

### CLI Mode
```bash
python app.py
```

## Import Paths

When importing modules:

```python
# From root level
from config import APP_CONFIG
from src.core.jira_client import fetch_bugs_from_filter
from src.core.ollama_client import call_llm
from utils.exporter import export_md
from src.integrations.github_client import get_repo_diff
```

## Adding New Modules

- **Business Logic**: Add to `src/core/`
- **UI Components**: Add to `src/ui/`
- **External Integrations**: Add to `src/integrations/`
- **Helper Functions**: Add to `utils/`
- **Tests**: Add to `tests/`

## Future Organization

Phase 2 improvements:
- Extract KB manager functions to `src/ui/kb_manager.py`
- Create `utils/jira_helpers.py` for JIRA utilities
- Create `utils/bug_analysis.py` for bug analysis helpers
- Move CSS to separate `assets/` folder
