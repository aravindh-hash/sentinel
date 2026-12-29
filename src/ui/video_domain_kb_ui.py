"""
Video Streaming Knowledge Base - Clean UI
Displays comprehensive learning content organized by difficulty level
"""

import streamlit as st
# st.html (unsafe_allow_javascript=True) is the replacement for the
# deprecated streamlit.components.v1.html — no import needed.
from pathlib import Path


def _split_markdown_into_pages(content: str, sections_per_page: int = 3) -> list[str]:
    """Split markdown by H2 sections into smaller page-sized chunks."""
    lines = content.splitlines()
    h2_indices = [i for i, line in enumerate(lines) if line.startswith("## ")]

    if not h2_indices:
        return [content]

    intro_lines = lines[:h2_indices[0]]
    sections: list[str] = []

    for idx, start in enumerate(h2_indices):
        end = h2_indices[idx + 1] if idx + 1 < len(h2_indices) else len(lines)
        section_text = "\n".join(lines[start:end]).strip()
        if section_text:
            sections.append(section_text)

    pages: list[str] = []
    for i in range(0, len(sections), sections_per_page):
        chunk = sections[i : i + sections_per_page]
        if i == 0 and intro_lines:
            page_content = "\n".join(intro_lines).strip() + "\n\n" + "\n\n".join(chunk)
        else:
            page_content = "\n\n".join(chunk)
        pages.append(page_content.strip())

    return pages if pages else [content]


def _reset_level_page_state(level: str):
    st.session_state[f"kb_page_{level}"] = 0


def _set_level(level: str):
    st.session_state.kb_level = level
    _reset_level_page_state(level)
    st.session_state.scroll_to_top = True
    try:
        st.query_params["kb_level"] = level
        st.query_params[f"kb_page_{level}"] = "0"
    except Exception:
        return


def _set_page(page_key: str, target_page: int, max_page: int):
    try:
        target = int(target_page)
    except (TypeError, ValueError):
        target = 0

    st.session_state[page_key] = max(0, min(target, max_page))
    st.session_state.scroll_to_top = True
    try:
        st.query_params["kb_level"] = st.session_state.kb_level
        st.query_params[page_key] = str(st.session_state[page_key])
    except Exception:
        return


def _estimate_read_time_minutes(content: str, words_per_minute: int = 220) -> int:
    words = len(content.split())
    return max(1, (words + words_per_minute - 1) // words_per_minute)


def _extract_page_toc(content: str) -> list[str]:
    headings: list[str] = []
    for line in content.splitlines():
        if line.startswith("## "):
            headings.append(line.replace("## ", "", 1).strip())
    return headings


def _load_resume_state(level_order: list[str]):
    """Restore level/page from query params once per app session."""
    if st.session_state.get("kb_resume_loaded"):
        return

    st.session_state.kb_resume_loaded = True

    try:
        query_level = st.query_params.get("kb_level")
        if query_level in level_order:
            st.session_state.kb_level = query_level

        for level in level_order:
            query_page = st.query_params.get(f"kb_page_{level}")
            if query_page is None:
                continue
            if str(query_page).isdigit():
                st.session_state[f"kb_page_{level}"] = int(query_page)
    except Exception:
        # Keep UI functional even if query params are unavailable.
        return


def _save_resume_state(level: str, page_key: str, page_index: int):
    return

def _extract_all_sections(content: str) -> list[tuple[str, int]]:
    """Extract all H2 sections with their line numbers for TOC anchors.
    
    Returns: [(section_title, line_index), ...]
    """
    sections = []
    for i, line in enumerate(content.splitlines()):
        if line.startswith("## "):
            title = line.replace("## ", "", 1).strip()
            sections.append((title, i))
    return sections


def render_video_domain_kb_ui():
    """Main KB interface - Sidebar TOC + full content with anchor navigation"""

    # Streamlit-scoped modern CSS with strong contrast
    st.markdown("""
    <style>
    :root {
        --kb-bg: #000000;
        --kb-panel: #0b0b0b;
        --kb-text: #f5f7fb;
        --kb-muted: #d2d8e1;
        --kb-border: #2b313a;
        --kb-soft: #11151b;
        --kb-link: #66b7ff;
        --kb-link-hover: #93ccff;
        --kb-code-bg: #0f1724;
        --kb-code-text: #ecf2ff;
    }

    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"],
    [data-testid="stMainBlockContainer"] {
        background: var(--kb-bg);
        color: var(--kb-text);
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', sans-serif;
    }

    [data-testid="stMainBlockContainer"] {
        max-width: 1100px;
        padding-top: 1.5rem;
        padding-bottom: 2.25rem;
    }

    .stMarkdown,
    .stMarkdown p,
    .stMarkdown li,
    .stMarkdown span,
    .stMarkdown div {
        color: var(--kb-text);
        font-weight: 400;
        line-height: 1.72;
    }

    .stMarkdown p,
    .stMarkdown li {
        color: var(--kb-muted);
    }

    .stMarkdown h1,
    .stMarkdown h2,
    .stMarkdown h3,
    .stMarkdown h4,
    .stMarkdown h5 {
        color: var(--kb-text);
        font-weight: 520;
        letter-spacing: -0.01em;
    }

    .stMarkdown h1 {
        font-size: 2rem;
        margin-top: 0.5rem;
        margin-bottom: 0.85rem;
    }

    .stMarkdown h2 {
        font-size: 1.45rem;
        margin-top: 1.8rem;
        margin-bottom: 0.8rem;
        padding-bottom: 0.45rem;
        border-bottom: 1px solid var(--kb-border);
        scroll-margin-top: 100px;
    }

    .stMarkdown h3 {
        font-size: 1.14rem;
        margin-top: 1.25rem;
        margin-bottom: 0.45rem;
    }

    .header {
        text-align: center;
        margin: 0.4rem 0 1.35rem 0;
        padding: 1.55rem 1.2rem;
        background: linear-gradient(140deg, #0b0b0b 0%, #111722 100%);
        border: 1px solid var(--kb-border);
        border-radius: 14px;
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
    }

    .header h1 {
        margin: 0;
        font-size: 2.05rem;
        font-weight: 560;
        color: var(--kb-text);
    }

    .header p {
        margin-top: 0.35rem;
        margin-bottom: 0;
        color: var(--kb-muted);
        font-size: 1.01rem;
    }

    [data-testid="stButton"] > button {
        border-radius: 10px;
        border: 1px solid var(--kb-border);
        background: var(--kb-panel);
        color: var(--kb-text);
        font-weight: 500;
        min-height: 2.6rem;
        transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.14s ease;
    }

    [data-testid="stButton"] > button:hover {
        border-color: #4a5565;
        box-shadow: 0 6px 16px rgba(0, 0, 0, 0.42);
        transform: translateY(-1px);
    }

    [data-testid="stButton"] > button:focus {
        outline: none;
        border-color: var(--kb-link);
        box-shadow: 0 0 0 2px rgba(11, 99, 206, 0.2);
    }

    .stMarkdown code {
        background: #151c28;
        color: #ffd7a6;
        border: 1px solid #303a48;
        border-radius: 5px;
        padding: 0.15rem 0.4rem;
        font-size: 0.9em;
        font-weight: 500;
    }

    .stMarkdown pre {
        background: var(--kb-code-bg) !important;
        color: var(--kb-code-text) !important;
        border: 1px solid #293243;
        border-radius: 10px;
        padding: 1rem;
        box-shadow: 0 10px 24px rgba(0, 0, 0, 0.55);
        overflow-x: auto;
    }

    .stMarkdown pre code {
        color: var(--kb-code-text) !important;
        background: transparent !important;
        border: 0;
        padding: 0;
        font-size: 0.88rem;
        font-weight: 420;
    }

    .stMarkdown table {
        width: 100%;
        border-collapse: separate;
        border-spacing: 0;
        border: 1px solid var(--kb-border);
        border-radius: 10px;
        overflow: hidden;
        background: var(--kb-panel);
        margin: 1rem 0;
    }

    .stMarkdown th {
        background: #111722;
        color: var(--kb-text);
        font-weight: 560;
        border-bottom: 1px solid var(--kb-border);
    }

    .stMarkdown th,
    .stMarkdown td {
        padding: 0.68rem 0.75rem;
        border-right: 1px solid #273040;
    }

    .stMarkdown td {
        color: var(--kb-muted);
        background: #0d1016;
    }

    .stMarkdown tr td:last-child,
    .stMarkdown tr th:last-child {
        border-right: 0;
    }

    .stMarkdown tr:nth-child(even) td {
        background: #121722;
    }

    .stMarkdown a {
        color: var(--kb-link);
        text-decoration: none;
        border-bottom: 1px solid transparent;
        transition: color 0.15s ease, border-color 0.15s ease;
    }

    .stMarkdown a:hover {
        color: var(--kb-link-hover);
        border-bottom-color: var(--kb-link-hover);
    }

    [data-testid="stHorizontalBlock"] {
        gap: 0.7rem;
    }

    .stMarkdown hr {
        border: 0;
        border-top: 1px solid var(--kb-border);
        margin: 1.1rem 0;
    }

    [data-testid="stDivider"] {
        background-color: var(--kb-border);
    }

    [data-testid="stMarkdownContainer"] {
        color: var(--kb-text);
    }
    </style>
    """, unsafe_allow_html=True)
    
    # Header
    st.markdown("""
    <div class="header">
    <h1>Video Streaming</h1>
    <p>Complete guide: from fundamentals to advanced architecture</p>
    </div>
    """, unsafe_allow_html=True)
    
    st.divider()
    
    # Initialize session state
    level_order = ["beginner", "intermediate", "advanced"]

    if "kb_level" not in st.session_state:
        st.session_state.kb_level = "beginner"

    _load_resume_state(level_order)

    level_meta = {
        "beginner": {
            "title": "Level 1: Beginner - Fundamentals",
            "duration": "2-3 hours",
            "goal": "Understand core streaming concepts, codecs, and manifests.",
            "file": "BEGINNER_FUNDAMENTALS.md",
        },
        "intermediate": {
            "title": "Level 2: Intermediate - Core Concepts & QA",
            "duration": "4-6 hours",
            "goal": "Master ABR, CDN, ads flow, and practical QA validation.",
            "file": "INTERMEDIATE_STREAMING.md",
        },
        "advanced": {
            "title": "Level 3: Advanced - Architecture & Optimization",
            "duration": "6-8 hours",
            "goal": "Build practical understanding of architecture, observability, and incident RCA patterns.",
            "file": "ADVANCED_ARCHITECTURE.md",
        },
    }

    info_col1, info_col2, info_col3 = st.columns(3)
    with info_col1:
        st.caption("Current Level")
        st.markdown(f"**{level_meta[st.session_state.kb_level]['title']}**")
    with info_col2:
        st.caption("Estimated Duration")
        st.markdown(f"**{level_meta[st.session_state.kb_level]['duration']}**")
    with info_col3:
        st.caption("Outcome")
        st.markdown(level_meta[st.session_state.kb_level]["goal"])

    st.divider()
    
    # Navigation buttons for levels
    col1, col2, col3 = st.columns(3)
    with col1:
        st.button(
            "Beginner",
            use_container_width=True,
            key="nav_beg",
            on_click=_set_level,
            args=("beginner",),
        )
    with col2:
        st.button(
            "Intermediate",
            use_container_width=True,
            key="nav_int",
            on_click=_set_level,
            args=("intermediate",),
        )
    with col3:
        st.button(
            "Advanced",
            use_container_width=True,
            key="nav_adv",
            on_click=_set_level,
            args=("advanced",),
        )
    
    st.divider()
    
    # Load content
    kb_path = Path(__file__).parent.parent.parent / "knowledge_base" / "video"
    level_data = level_meta[st.session_state.kb_level]
    file_path = kb_path / level_data["file"]
    title = f"{level_data['title']} ({level_data['duration']})"
    
    if not file_path.exists():
        st.error(f"Content file not found: {file_path}")
        return

    with open(file_path, 'r') as f:
        content = f.read()

    # Extract all sections for TOC
    sections = _extract_all_sections(content)
    read_time_mins = _estimate_read_time_minutes(content)

    # ━━━ Sidebar TOC Navigation ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    with st.sidebar:
        st.markdown("### 📖 Table of Contents")
        st.caption(f"{len(sections)} sections  •  ~{read_time_mins} min read")
        st.divider()
        for section_title, _ in sections:
            # Create anchor-friendly ID: lowercase, spaces to dashes
            anchor_id = section_title.lower().replace(" ", "-").replace("(", "").replace(")", "")
            st.markdown(f"[{section_title}](#{anchor_id})")
        st.divider()
        st.markdown("**Jump to any section** ↑ using the links above")
    
    # ━━━ Main Content ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    st.markdown(f"## {title}")
    st.divider()

    # Render full content with invisible HTML anchors for sidebar TOC links
    lines = content.splitlines()
    
    # Skip all leading H1/H2 headings and metadata lines at the top
    start_index = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("# ") or stripped.startswith("## ") or stripped.startswith("**Duration:**"):
            start_index = i + 1
        elif stripped and not stripped.startswith("#"):
            break
    
    # Build output with invisible anchor divs
    output_lines = []
    for i in range(start_index, len(lines)):
        line = lines[i]
        if line.startswith("## "):
            # Create anchor for this section heading
            section_title = line.replace("## ", "", 1).strip()
            anchor_id = section_title.lower().replace(" ", "-").replace("(", "").replace(")", "")
            # Add invisible anchor div using HTML comment to avoid rendering
            output_lines.append(f'<a id="{anchor_id}" style="display:none"></a>')
        output_lines.append(line)

    # Render with HTML anchors (they won't be visible)
    content_with_anchors = "\n".join(output_lines)
    st.markdown(content_with_anchors, unsafe_allow_html=True)


if __name__ == "__main__":
    render_video_domain_kb_ui()
