"""
Export Module for QA AI Copilot

Handles export of generated test cases and test plans to multiple formats:
- Markdown (.md)
- Word Document (.docx) with professional styling
- CSV (for spreadsheet import)
- JSON (for API responses)
"""

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from loguru import logger

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from config import GENERATED_DIR, APP_CONFIG


# =============================================================================
# Directory Setup
# =============================================================================

GENERATED_DIR.mkdir(exist_ok=True)


# =============================================================================
# Markdown Export
# =============================================================================

def export_md(
    content: str,
    ticket_id: str,
    mode: str,
    filename: str = None,
) -> Path:
    """
    Export content as Markdown file.
    
    Args:
        content: Generated content (test cases or test plan)
        ticket_id: JIRA ticket ID for naming
        mode: Generation mode (test_cases, test_plan)
        filename: Optional custom filename
    
    Returns:
        Path to created file
    """
    if filename:
        filepath = GENERATED_DIR / filename
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = GENERATED_DIR / f"{ticket_id}_{mode}_{timestamp}.md"
    
    # Add metadata header
    metadata = f"""---
title: {mode.replace('_', ' ').title()}
ticket: {ticket_id}
generated: {datetime.now().isoformat()}
tool: {APP_CONFIG['app_name']} v{APP_CONFIG['version']}
---

"""
    
    filepath.write_text(metadata + content)
    logger.info(f"Exported Markdown: {filepath}")
    
    return filepath


# =============================================================================
# Word Document Export (Professional)
# =============================================================================

def export_docx(
    content: str,
    ticket_id: str,
    mode: str,
    filename: str = None,
) -> Path:
    """
    Export content as professionally formatted Word document.
    
    Args:
        content: Generated content
        ticket_id: JIRA ticket ID
        mode: Generation mode
        filename: Optional custom filename
    
    Returns:
        Path to created file
    """
    if filename:
        filepath = GENERATED_DIR / filename
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = GENERATED_DIR / f"{ticket_id}_{mode}_{timestamp}.docx"
    
    doc = Document()
    
    # Set up document styles
    _setup_document_styles(doc)
    
    # Add title page
    _add_title_page(doc, ticket_id, mode)
    
    # Add table of contents placeholder
    if mode == "test_plan":
        _add_toc_placeholder(doc)
    
    # Parse and add content
    _parse_and_add_content(doc, content)
    
    # Add footer with generation info
    _add_footer(doc, ticket_id)
    
    doc.save(filepath)
    logger.info(f"Exported Word document: {filepath}")
    
    return filepath


def _setup_document_styles(doc: Document):
    """Configure document styles for professional appearance."""
    styles = doc.styles
    
    # Title style
    title_style = styles['Title']
    title_style.font.size = Pt(28)
    title_style.font.bold = True
    title_style.font.color.rgb = RGBColor(0, 51, 102)
    
    # Heading 1
    h1_style = styles['Heading 1']
    h1_style.font.size = Pt(18)
    h1_style.font.bold = True
    h1_style.font.color.rgb = RGBColor(0, 51, 102)
    
    # Heading 2
    h2_style = styles['Heading 2']
    h2_style.font.size = Pt(14)
    h2_style.font.bold = True
    h2_style.font.color.rgb = RGBColor(0, 76, 153)
    
    # Heading 3
    h3_style = styles['Heading 3']
    h3_style.font.size = Pt(12)
    h3_style.font.bold = True


def _add_title_page(doc: Document, ticket_id: str, mode: str):
    """Add a professional title page."""
    # Add some spacing at top
    for _ in range(4):
        doc.add_paragraph()
    
    # Title
    title_text = mode.replace('_', ' ').title()
    title = doc.add_heading(title_text, 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    # Subtitle with ticket ID
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run(f"Ticket: {ticket_id}")
    run.font.size = Pt(16)
    run.font.color.rgb = RGBColor(100, 100, 100)
    
    # Add spacing
    for _ in range(4):
        doc.add_paragraph()
    
    # Generation info
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = info.add_run(f"Generated: {datetime.now().strftime('%B %d, %Y')}")
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(128, 128, 128)
    
    info2 = doc.add_paragraph()
    info2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = info2.add_run(f"Tool: {APP_CONFIG['app_name']} v{APP_CONFIG['version']}")
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(128, 128, 128)
    
    # Page break after title
    doc.add_page_break()


def _add_toc_placeholder(doc: Document):
    """Add table of contents placeholder."""
    doc.add_heading("Table of Contents", level=1)
    toc = doc.add_paragraph()
    toc.add_run("[Update this field to generate Table of Contents]")
    toc.runs[0].font.italic = True
    toc.runs[0].font.color.rgb = RGBColor(128, 128, 128)
    doc.add_page_break()


def _parse_and_add_content(doc: Document, content: str):
    """Parse markdown-like content and add to document with formatting."""
    lines = content.split('\n')
    i = 0
    
    while i < len(lines):
        line = lines[i]
        
        # Headings
        if line.startswith('### '):
            doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith('## '):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith('# '):
            doc.add_heading(line[2:].strip(), level=1)
        
        # Horizontal rule (page break for test plans)
        elif line.strip() in ('---', '***', '___'):
            doc.add_paragraph()  # Add spacing instead of page break
        
        # Tables (detect by | character)
        elif '|' in line and line.strip().startswith('|'):
            # Collect all table rows
            table_lines = [line]
            i += 1
            while i < len(lines) and '|' in lines[i]:
                if not lines[i].strip().startswith('|--'):  # Skip separator rows
                    table_lines.append(lines[i])
                i += 1
            i -= 1  # Back up one since loop will increment
            
            _add_table(doc, table_lines)
        
        # Bullet points
        elif line.strip().startswith('- ') or line.strip().startswith('* '):
            text = line.strip()[2:]
            p = doc.add_paragraph(text, style='List Bullet')
        
        # Numbered lists
        elif re.match(r'^\d+\.\s', line.strip()):
            text = re.sub(r'^\d+\.\s', '', line.strip())
            p = doc.add_paragraph(text, style='List Number')
        
        # Bold text lines (like **Title:**)
        elif line.strip().startswith('**') and ':**' in line:
            p = doc.add_paragraph()
            # Parse bold sections
            parts = re.split(r'\*\*([^*]+)\*\*', line)
            for j, part in enumerate(parts):
                if j % 2 == 1:  # Bold parts
                    run = p.add_run(part)
                    run.bold = True
                else:
                    p.add_run(part)
        
        # Code blocks
        elif line.strip().startswith('```'):
            # Collect code block content
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith('```'):
                code_lines.append(lines[i])
                i += 1
            
            # Add as formatted paragraph
            code_content = '\n'.join(code_lines)
            p = doc.add_paragraph()
            run = p.add_run(code_content)
            run.font.name = 'Courier New'
            run.font.size = Pt(9)
            p.paragraph_format.left_indent = Inches(0.5)
        
        # Regular paragraphs
        elif line.strip():
            p = doc.add_paragraph(line)
        
        i += 1


def _add_table(doc: Document, table_lines: list):
    """Add a table to the document."""
    if not table_lines:
        return
    
    # Parse rows
    rows = []
    for line in table_lines:
        cells = [c.strip() for c in line.split('|')[1:-1]]  # Remove empty first/last
        if cells:
            rows.append(cells)
    
    if not rows:
        return
    
    # Create table
    num_cols = len(rows[0])
    table = doc.add_table(rows=len(rows), cols=num_cols)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    
    # Fill cells
    for i, row_data in enumerate(rows):
        row = table.rows[i]
        for j, cell_text in enumerate(row_data):
            if j < len(row.cells):
                cell = row.cells[j]
                cell.text = cell_text
                
                # Bold header row
                if i == 0:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.bold = True
    
    doc.add_paragraph()  # Add spacing after table


def _add_footer(doc: Document, ticket_id: str):
    """Add footer with generation information."""
    # Add section at the end
    doc.add_paragraph()
    doc.add_paragraph()
    
    footer = doc.add_paragraph()
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("─" * 50)
    run.font.color.rgb = RGBColor(200, 200, 200)
    
    footer2 = doc.add_paragraph()
    footer2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    text = f"Generated by {APP_CONFIG['app_name']} | {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    run = footer2.add_run(text)
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(150, 150, 150)


# =============================================================================
# CSV Export (for Google Sheets / TestRail import)
# =============================================================================

def export_csv(
    test_cases: list[dict],
    ticket_id: str,
    filename: str = None,
) -> Path:
    """
    Export test cases as CSV for spreadsheet import.
    
    Args:
        test_cases: List of test case dicts with standard fields
        ticket_id: JIRA ticket ID
        filename: Optional custom filename
    
    Returns:
        Path to created file
    """
    if filename:
        filepath = GENERATED_DIR / filename
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = GENERATED_DIR / f"{ticket_id}_test_cases_{timestamp}.csv"
    
    # Standard columns for test case export
    fieldnames = [
        'id', 'title', 'priority', 'type', 
        'preconditions', 'steps', 'expected_result', 
        'test_data', 'jira_ticket', 'generated_date'
    ]
    
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for tc in test_cases:
            row = {
                'id': tc.get('id', ''),
                'title': tc.get('title', ''),
                'priority': tc.get('priority', 'P2'),
                'type': tc.get('type', 'Functional'),
                'preconditions': tc.get('preconditions', ''),
                'steps': tc.get('steps', ''),
                'expected_result': tc.get('expected_result', ''),
                'test_data': tc.get('test_data', ''),
                'jira_ticket': ticket_id,
                'generated_date': datetime.now().strftime('%Y-%m-%d'),
            }
            writer.writerow(row)
    
    logger.info(f"Exported CSV: {filepath}")
    return filepath


# =============================================================================
# JSON Export (for API / structured data)
# =============================================================================

def export_json(
    data: dict | list,
    ticket_id: str,
    mode: str,
    filename: str = None,
) -> Path:
    """
    Export data as JSON file.
    
    Args:
        data: Data to export
        ticket_id: JIRA ticket ID
        mode: Generation mode
        filename: Optional custom filename
    
    Returns:
        Path to created file
    """
    if filename:
        filepath = GENERATED_DIR / filename
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = GENERATED_DIR / f"{ticket_id}_{mode}_{timestamp}.json"
    
    export_data = {
        "metadata": {
            "ticket_id": ticket_id,
            "mode": mode,
            "generated_at": datetime.now().isoformat(),
            "tool": APP_CONFIG['app_name'],
            "version": APP_CONFIG['version'],
        },
        "data": data,
    }
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(export_data, f, indent=2, ensure_ascii=False)
    
    logger.info(f"Exported JSON: {filepath}")
    return filepath


# =============================================================================
# Test Case Parser
# =============================================================================

def parse_test_cases_from_content(content: str) -> list[dict]:
    """
    Parse generated test cases from LLM output into structured format.
    
    This parser handles common LLM output formats for test cases and validates output.
    
    Args:
        content: Raw LLM output containing test cases
    
    Returns:
        List of parsed test case dictionaries (guaranteed to have all required fields)
    """
    test_cases = []
    current_tc = None
    current_field = None
    
    if not content or not content.strip():
        logger.warning("Empty content provided to parse_test_cases_from_content")
        return []
    
    lines = content.split('\n')
    
    for line in lines:
        line_stripped = line.strip()
        
        # Detect new test case (various formats)
        tc_match = re.match(r'^(?:##\s*)?(?:Test Case\s*)?(?:TC[-_]?\d+|TC\d+)\s*[:.]?\s*(.*)', line_stripped, re.IGNORECASE)
        if tc_match or line_stripped.startswith('## TC-') or re.match(r'^TC[-_]?\d+', line_stripped):
            # Save previous test case (with validation)
            if current_tc and _is_valid_test_case(current_tc):
                test_cases.append(current_tc)
            
            # Extract ID (strict format)
            id_match = re.search(r'(TC[-_]?\d+)', line_stripped, re.IGNORECASE)
            if id_match:
                tc_id = id_match.group(1).upper()
                # Normalize to TC-XXX format
                tc_id = re.sub(r'_', '-', tc_id)
            else:
                tc_id = f"TC-{len(test_cases)+1:03d}"
            
            # Extract title (non-empty)
            title = re.sub(r'^(?:##\s*)?(?:Test Case\s*)?TC[-_]?\d+\s*[:.]?\s*', '', line_stripped, flags=re.IGNORECASE).strip()
            if not title:
                title = f"Test Case {len(test_cases)+1}"
            
            current_tc = {
                'id': tc_id,
                'title': title[:100],  # Enforce max length
                'priority': 'P2',
                'type': 'Functional',
                'preconditions': '',
                'steps': '',
                'expected_result': '',
                'test_data': '',
            }
            current_field = 'title'
            continue
        
        if not current_tc:
            continue
        
        # Detect field labels
        line_lower = line_stripped.lower()
        
        if any(kw in line_lower for kw in ['priority:', 'priority -']):
            priority_match = re.search(r'(P[123]|High|Medium|Low|Critical)', line_stripped, re.IGNORECASE)
            if priority_match:
                p = priority_match.group(1).upper()
                current_tc['priority'] = {'HIGH': 'P1', 'CRITICAL': 'P1', 'MEDIUM': 'P2', 'LOW': 'P3'}.get(p, p)
            continue
        
        if any(kw in line_lower for kw in ['type:', 'test type:']):
            type_match = re.search(r'(Functional|Negative|Edge Case|Security|Performance|Integration)', line_stripped, re.IGNORECASE)
            if type_match:
                current_tc['type'] = type_match.group(1).title()
            continue
        
        if any(kw in line_lower for kw in ['precondition', 'pre-condition', 'prerequisites']):
            current_field = 'preconditions'
            # Check if content is on same line
            content_match = re.search(r'(?:preconditions?|prerequisites?)\s*[:.-]\s*(.+)', line_stripped, re.IGNORECASE)
            if content_match:
                current_tc['preconditions'] = content_match.group(1)
            continue
        
        if any(kw in line_lower for kw in ['steps:', 'test steps', 'steps to reproduce']):
            current_field = 'steps'
            continue
        
        if any(kw in line_lower for kw in ['expected result', 'expected outcome', 'expected:']):
            current_field = 'expected_result'
            content_match = re.search(r'expected\s*(?:result)?s?\s*[:.-]\s*(.+)', line_stripped, re.IGNORECASE)
            if content_match:
                current_tc['expected_result'] = content_match.group(1)
            continue
        
        if any(kw in line_lower for kw in ['test data', 'data:']):
            current_field = 'test_data'
            continue
        
        # Add content to current field
        if current_field and line_stripped:
            if current_tc.get(current_field):
                current_tc[current_field] += '\n' + line_stripped
            else:
                current_tc[current_field] = line_stripped
    
    # Don't forget the last test case (with validation)
    if current_tc and _is_valid_test_case(current_tc):
        test_cases.append(current_tc)
    
    if not test_cases:
        logger.warning("No valid test cases parsed from content")
        return _generate_fallback_testcases(content)
    
    logger.info(f"Parsed {len(test_cases)} valid test cases from content")
    return test_cases


def _is_valid_test_case(tc: dict) -> bool:
    """Validate that a test case has required fields with content."""
    required_fields = ['id', 'title', 'steps', 'expected_result']
    for field in required_fields:
        if not tc.get(field) or not str(tc.get(field)).strip():
            return False
    return True


def _generate_fallback_testcases(content: str) -> list[dict]:
    """Generate minimal testcases if parsing fails, to prevent empty output."""
    logger.warning("Generating fallback test cases due to parse failure")
    
    # Try to extract key information from content
    lines = [l.strip() for l in content.split('\n') if l.strip()]
    
    fallback_cases = []
    
    # Attempt 1: Find any numbered or bullet-pointed items
    for i, line in enumerate(lines[:20]):  # Scan first 20 lines
        if re.match(r'^[1-9]\.|^-|^\*', line) and len(line) > 10:
            fallback_cases.append({
                'id': f"TC-{len(fallback_cases)+1:03d}",
                'title': line[:80],
                'priority': 'P2',
                'type': 'Functional',
                'preconditions': 'System is operational',
                'steps': line,
                'expected_result': 'Action completes successfully',
                'test_data': '',
            })
            if len(fallback_cases) >= 3:
                break
    
    # Attempt 2: If nothing found, create a generic placeholder
    if not fallback_cases:
        fallback_cases.append({
            'id': 'TC-001',
            'title': 'Manual Review Required',
            'priority': 'P3',
            'type': 'Functional',
            'preconditions': 'N/A',
            'steps': content[:200] if content else 'Review LLM output manually',
            'expected_result': 'Verify test case requirements',
            'test_data': '',
        })
    
    logger.info(f"Generated {len(fallback_cases)} fallback test cases")
    return fallback_cases


def get_testcase_distribution(test_cases: list[dict]) -> dict:
    """
    Count test cases by type (Functional, Negative, Edge Case, etc.).
    
    Args:
        test_cases: List of parsed test case dictionaries
    
    Returns:
        dict with counts for each type
    """
    distribution = {
        'Functional': 0,
        'Negative': 0,
        'Edge Case': 0,
        'Security': 0,
        'Performance': 0,
        'Other': 0,
    }
    
    for tc in test_cases:
        tc_type = tc.get('type', 'Functional').strip()
        if tc_type in distribution:
            distribution[tc_type] += 1
        else:
            distribution['Other'] += 1
    
    return distribution



# =============================================================================
# Utility Functions
# =============================================================================

def get_generated_files(ticket_id: str = None) -> list[Path]:
    """
    Get list of generated files, optionally filtered by ticket.
    
    Args:
        ticket_id: Optional ticket ID filter
    
    Returns:
        List of file paths
    """
    pattern = f"{ticket_id}_*" if ticket_id else "*"
    return list(GENERATED_DIR.glob(pattern))


def cleanup_old_files(days: int = 30):
    """Remove generated files older than specified days."""
    import time
    
    cutoff = time.time() - (days * 86400)
    removed = 0
    
    for filepath in GENERATED_DIR.iterdir():
        if filepath.stat().st_mtime < cutoff:
            filepath.unlink()
            removed += 1
    
    logger.info(f"Cleaned up {removed} old files")
    return removed