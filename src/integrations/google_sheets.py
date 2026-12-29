"""
Google Sheets Export Module for QA AI Copilot

Handles exporting test cases to Google Sheets:
- Create new spreadsheets
- Append to existing spreadsheets
- Professional formatting

Authentication uses service account credentials.
For AWS deployment, credentials can be stored in Secrets Manager.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from config import GOOGLE_CONFIG, validate_google_config

# Lazy import gspread to allow running without Google Sheets configured
gspread = None
Credentials = None


def _load_gspread():
    """Lazy load gspread and google-auth modules."""
    global gspread, Credentials
    if gspread is None:
        import gspread as gs
        from google.oauth2.service_account import Credentials as Creds
        gspread = gs
        Credentials = Creds


# =============================================================================
# Authentication
# =============================================================================

def get_gsheets_client():
    """
    Initialize Google Sheets client with service account credentials.
    
    Supports:
    - JSON file path (GOOGLE_SERVICE_ACCOUNT_FILE)
    - Inline JSON string (GOOGLE_SERVICE_ACCOUNT_JSON) for AWS Secrets Manager
    
    Returns:
        Authorized gspread client
    
    Raises:
        ValueError: If credentials are not configured
    """
    _load_gspread()
    
    scopes = [
        'https://www.googleapis.com/auth/spreadsheets',
        'https://www.googleapis.com/auth/drive',
    ]
    
    # Try inline JSON first (for AWS Secrets Manager)
    if GOOGLE_CONFIG["service_account_json"]:
        logger.debug("Using inline service account JSON")
        creds_dict = json.loads(GOOGLE_CONFIG["service_account_json"])
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        return gspread.authorize(creds)
    
    # Try JSON file
    creds_file = Path(GOOGLE_CONFIG["service_account_file"])
    if creds_file.exists():
        logger.debug(f"Using service account file: {creds_file}")
        creds = Credentials.from_service_account_file(str(creds_file), scopes=scopes)
        return gspread.authorize(creds)
    
    raise ValueError(
        "Google Sheets credentials not configured. "
        "Set GOOGLE_SERVICE_ACCOUNT_FILE or GOOGLE_SERVICE_ACCOUNT_JSON in .env"
    )


# =============================================================================
# Export Functions
# =============================================================================

def create_new_spreadsheet(
    test_cases: list[dict],
    spreadsheet_name: str,
    ticket_id: str = "",
) -> str:
    """
    Create a new Google Spreadsheet with test cases.
    
    Args:
        test_cases: List of test case dicts
        spreadsheet_name: Name for the new spreadsheet
        ticket_id: Optional JIRA ticket ID for metadata
    
    Returns:
        URL of the created spreadsheet
    """
    logger.info(f"Creating new spreadsheet: {spreadsheet_name}")
    
    client = get_gsheets_client()
    
    # Create spreadsheet
    spreadsheet = client.create(spreadsheet_name)
    worksheet = spreadsheet.sheet1
    worksheet.update_title("Test Cases")
    
    # Set up headers
    headers = [
        "ID", "Title", "Priority", "Type", 
        "Preconditions", "Steps", "Expected Result",
        "Test Data", "JIRA Ticket", "Generated Date", "Status"
    ]
    
    # Prepare data rows
    rows = [headers]
    for tc in test_cases:
        rows.append([
            tc.get('id', ''),
            tc.get('title', ''),
            tc.get('priority', 'P2'),
            tc.get('type', 'Functional'),
            tc.get('preconditions', ''),
            tc.get('steps', ''),
            tc.get('expected_result', ''),
            tc.get('test_data', ''),
            ticket_id,
            datetime.now().strftime('%Y-%m-%d'),
            'New',
        ])
    
    # Write all data at once (efficient)
    worksheet.update(f'A1:K{len(rows)}', rows)
    
    # Format header row
    worksheet.format('A1:K1', {
        'backgroundColor': {'red': 0.2, 'green': 0.4, 'blue': 0.6},
        'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}},
        'horizontalAlignment': 'CENTER',
    })
    
    # Set column widths
    _set_column_widths(worksheet)
    
    # Freeze header row
    worksheet.freeze(rows=1)
    
    # Make publicly accessible for easy sharing
    # (or use specific email sharing for security)
    spreadsheet.share(None, perm_type='anyone', role='writer')
    
    logger.info(f"Created spreadsheet: {spreadsheet.url}")
    return spreadsheet.url


def append_to_spreadsheet(
    test_cases: list[dict],
    spreadsheet_url: str,
    worksheet_name: str = None,
    ticket_id: str = "",
    replace_all: bool = False,
) -> str:
    """
    Append test cases to an existing Google Spreadsheet.
    
    Args:
        test_cases: List of test case dicts
        spreadsheet_url: URL of existing spreadsheet
        worksheet_name: Name of worksheet/tab (default: first sheet)
        ticket_id: Optional JIRA ticket ID
        replace_all: If True, clear existing data first
    
    Returns:
        URL of the spreadsheet
    """
    logger.info(f"Appending to spreadsheet: {spreadsheet_url}")
    
    client = get_gsheets_client()
    
    # Open spreadsheet
    spreadsheet = client.open_by_url(spreadsheet_url)
    
    # Get worksheet
    if worksheet_name:
        try:
            worksheet = spreadsheet.worksheet(worksheet_name)
        except gspread.WorksheetNotFound:
            logger.warning(f"Worksheet '{worksheet_name}' not found, using first sheet")
            worksheet = spreadsheet.sheet1
    else:
        worksheet = spreadsheet.sheet1
    
    if replace_all:
        # Clear and rewrite
        worksheet.clear()
        
        headers = [
            "ID", "Title", "Priority", "Type", 
            "Preconditions", "Steps", "Expected Result",
            "Test Data", "JIRA Ticket", "Generated Date", "Status"
        ]
        
        rows = [headers]
        for tc in test_cases:
            rows.append(_tc_to_row(tc, ticket_id))
        
        worksheet.update(f'A1:K{len(rows)}', rows)
        
        # Reformat header
        worksheet.format('A1:K1', {
            'backgroundColor': {'red': 0.2, 'green': 0.4, 'blue': 0.6},
            'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}},
        })
    else:
        # Append to existing data
        existing_data = worksheet.get_all_values()
        start_row = len(existing_data) + 1
        
        # If sheet is empty, add headers first
        if not existing_data:
            headers = [
                "ID", "Title", "Priority", "Type", 
                "Preconditions", "Steps", "Expected Result",
                "Test Data", "JIRA Ticket", "Generated Date", "Status"
            ]
            worksheet.update('A1:K1', [headers])
            worksheet.format('A1:K1', {
                'backgroundColor': {'red': 0.2, 'green': 0.4, 'blue': 0.6},
                'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}},
            })
            start_row = 2
        
        # Prepare new rows
        new_rows = [_tc_to_row(tc, ticket_id) for tc in test_cases]
        
        # Append
        worksheet.update(f'A{start_row}:K{start_row + len(new_rows) - 1}', new_rows)
    
    logger.info(f"Added {len(test_cases)} test cases to spreadsheet")
    return spreadsheet.url


def _tc_to_row(tc: dict, ticket_id: str) -> list:
    """Convert test case dict to spreadsheet row."""
    return [
        tc.get('id', ''),
        tc.get('title', ''),
        tc.get('priority', 'P2'),
        tc.get('type', 'Functional'),
        tc.get('preconditions', ''),
        tc.get('steps', ''),
        tc.get('expected_result', ''),
        tc.get('test_data', ''),
        ticket_id,
        datetime.now().strftime('%Y-%m-%d'),
        'New',
    ]


def _set_column_widths(worksheet):
    """Set reasonable column widths for test case data."""
    try:
        # Column widths in pixels
        widths = {
            'A': 80,   # ID
            'B': 300,  # Title
            'C': 70,   # Priority
            'D': 100,  # Type
            'E': 200,  # Preconditions
            'F': 300,  # Steps
            'G': 250,  # Expected Result
            'H': 150,  # Test Data
            'I': 100,  # JIRA Ticket
            'J': 100,  # Generated Date
            'K': 80,   # Status
        }
        
        requests = []
        for col_letter, width in widths.items():
            col_index = ord(col_letter) - ord('A')
            requests.append({
                'updateDimensionProperties': {
                    'range': {
                        'sheetId': worksheet.id,
                        'dimension': 'COLUMNS',
                        'startIndex': col_index,
                        'endIndex': col_index + 1,
                    },
                    'properties': {'pixelSize': width},
                    'fields': 'pixelSize',
                }
            })
        
        worksheet.spreadsheet.batch_update({'requests': requests})
    except Exception as e:
        logger.debug(f"Could not set column widths: {e}")


# =============================================================================
# Utility Functions
# =============================================================================

def check_gsheets_connection() -> dict:
    """
    Check if Google Sheets connection is working.
    
    Returns:
        Dict with connection status and details
    """
    result = {
        'configured': validate_google_config(),
        'connected': False,
        'error': None,
    }
    
    if not result['configured']:
        result['error'] = "Google Sheets credentials not configured"
        return result
    
    try:
        client = get_gsheets_client()
        # Try to list spreadsheets (tests actual connection)
        client.list_spreadsheet_files(page_size=1)
        result['connected'] = True
    except Exception as e:
        result['error'] = str(e)
    
    return result


def list_spreadsheets(search_term: str = None, limit: int = 10) -> list[dict]:
    """
    List available Google Spreadsheets.
    
    Args:
        search_term: Optional search filter
        limit: Maximum results
    
    Returns:
        List of spreadsheet info dicts
    """
    client = get_gsheets_client()
    
    # List all spreadsheets
    files = client.list_spreadsheet_files()
    
    results = []
    for f in files[:limit]:
        if search_term and search_term.lower() not in f['name'].lower():
            continue
        results.append({
            'id': f['id'],
            'name': f['name'],
            'url': f"https://docs.google.com/spreadsheets/d/{f['id']}",
        })
    
    return results


def read_test_cases_from_spreadsheet(
    spreadsheet_url: str,
    worksheet_name: str = None,
) -> list[dict]:
    """
    Read test case rows from a Google Sheet and normalize field names.

    Expected headers can be any of these aliases (case-insensitive):
    - id: ID, test_id, testcase id
    - title: Title, name
    - content: Content
    - steps: Steps
    - expected_result: Expected Result, Expected Results, Expected
    - feature: Feature
    - component: Component
    - jira_key: JIRA Ticket, Jira, Jira Key
    - test_type: Type, Test Type
    - automation_status: Status, Automation, Automation Status
    """
    client = get_gsheets_client()
    spreadsheet = client.open_by_url(spreadsheet_url)

    if worksheet_name:
        worksheet = spreadsheet.worksheet(worksheet_name)
    else:
        worksheet = spreadsheet.sheet1

    records = worksheet.get_all_records(default_blank="")

    def get_value(row: dict, *aliases: str) -> str:
        if not row:
            return ""
        lowered = {str(key).strip().lower(): value for key, value in row.items()}
        for alias in aliases:
            candidate = lowered.get(alias.lower(), "")
            if candidate is not None and str(candidate).strip() != "":
                return str(candidate).strip()
        return ""

    normalized: list[dict] = []
    for row in records:
        normalized.append({
            "id": get_value(row, "id", "test_id", "testcase id", "test case id", "tc id"),
            "title": get_value(row, "title", "name"),
            "content": get_value(row, "content"),
            "steps": get_value(row, "steps"),
            "expected_result": get_value(row, "expected result", "expected results", "expected_result", "expected"),
            "feature": get_value(row, "feature"),
            "component": get_value(row, "component"),
            "jira_key": get_value(row, "jira ticket", "jira", "jira key", "jira_key"),
            "test_type": get_value(row, "type", "test type", "test_type"),
            "automation_status": get_value(row, "status", "automation", "automation status", "automation_status"),
        })

    return normalized


# =============================================================================
# Read Functions
# =============================================================================

def read_test_cases_from_sheet(
    spreadsheet_url: str,
    worksheet_name: str = None,
) -> tuple[list[dict], str]:
    """
    Read test cases from a Google Spreadsheet.
    
    Expects columns: ID, Title, Priority, Type, Preconditions, Steps, Expected Result, etc.
    
    Args:
        spreadsheet_url: URL of the spreadsheet
        worksheet_name: Optional worksheet name (default: first sheet)
    
    Returns:
        Tuple of (list of test case dicts, formatted text for LLM)
    """
    logger.info(f"Reading test cases from: {spreadsheet_url}")
    
    client = get_gsheets_client()
    
    # Open spreadsheet
    spreadsheet = client.open_by_url(spreadsheet_url)
    
    # Get worksheet
    if worksheet_name:
        try:
            worksheet = spreadsheet.worksheet(worksheet_name)
        except:
            worksheet = spreadsheet.sheet1
    else:
        worksheet = spreadsheet.sheet1
    
    # Get all data
    all_data = worksheet.get_all_values()
    
    if len(all_data) < 2:
        return [], "No test cases found in spreadsheet"
    
    # Parse headers
    headers = [h.lower().strip() for h in all_data[0]]
    
    # Map common column names
    col_map = {}
    for i, h in enumerate(headers):
        if 'id' in h:
            col_map['id'] = i
        elif 'title' in h or 'name' in h or 'summary' in h:
            col_map['title'] = i
        elif 'priority' in h:
            col_map['priority'] = i
        elif 'type' in h:
            col_map['type'] = i
        elif 'precondition' in h:
            col_map['preconditions'] = i
        elif 'step' in h:
            col_map['steps'] = i
        elif 'expected' in h or 'result' in h:
            col_map['expected_result'] = i
        elif 'data' in h:
            col_map['test_data'] = i
        elif 'status' in h:
            col_map['status'] = i
    
    # Parse rows
    test_cases = []
    for row in all_data[1:]:
        if not any(row):  # Skip empty rows
            continue
            
        tc = {
            'id': row[col_map['id']] if 'id' in col_map and col_map['id'] < len(row) else '',
            'title': row[col_map['title']] if 'title' in col_map and col_map['title'] < len(row) else '',
            'priority': row[col_map['priority']] if 'priority' in col_map and col_map['priority'] < len(row) else 'P2',
            'type': row[col_map['type']] if 'type' in col_map and col_map['type'] < len(row) else 'Functional',
            'preconditions': row[col_map['preconditions']] if 'preconditions' in col_map and col_map['preconditions'] < len(row) else '',
            'steps': row[col_map['steps']] if 'steps' in col_map and col_map['steps'] < len(row) else '',
            'expected_result': row[col_map['expected_result']] if 'expected_result' in col_map and col_map['expected_result'] < len(row) else '',
        }
        
        if tc['id'] or tc['title']:  # Only add if has ID or title
            test_cases.append(tc)
    
    # Format for LLM
    formatted_text = format_test_cases_for_llm(test_cases)
    
    logger.info(f"Read {len(test_cases)} test cases from spreadsheet")
    return test_cases, formatted_text


def format_test_cases_for_llm(test_cases: list[dict]) -> str:
    """Format test cases as text for LLM analysis."""
    if not test_cases:
        return "No test cases found"
    
    lines = [f"Total Test Cases: {len(test_cases)}\n"]
    
    for tc in test_cases:
        lines.append(f"""
**{tc.get('id', 'TC')}**: {tc.get('title', 'Untitled')}
- Priority: {tc.get('priority', 'P2')}
- Type: {tc.get('type', 'Functional')}
- Preconditions: {tc.get('preconditions', 'None')}
- Steps: {tc.get('steps', 'Not specified')}
- Expected: {tc.get('expected_result', 'Not specified')}
---""")
    
    return "\n".join(lines)


def get_spreadsheet_worksheets(spreadsheet_url: str) -> list[str]:
    """
    Get list of worksheet names in a spreadsheet.
    
    Args:
        spreadsheet_url: URL of the spreadsheet
    
    Returns:
        List of worksheet names
    """
    client = get_gsheets_client()
    spreadsheet = client.open_by_url(spreadsheet_url)
    return [ws.title for ws in spreadsheet.worksheets()]
