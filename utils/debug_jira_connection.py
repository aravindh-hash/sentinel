#!/usr/bin/env python3
"""Diagnostic script to test JIRA connection"""

import os
import sys
from dotenv import load_dotenv
import httpx
from base64 import b64encode

# Load env
load_dotenv()

# Get config
JIRA_EMAIL = os.getenv("JIRA_EMAIL", "").strip()
JIRA_TOKEN = os.getenv("JIRA_TOKEN", "").strip()
JIRA_BASE_URL = os.getenv("JIRA_BASE_URL", "").strip().rstrip("/")

print("=" * 70)
print("JIRA CONNECTION DIAGNOSTIC")
print("=" * 70)

# Step 1: Check if credentials are set
print("\n1️⃣ CHECKING CREDENTIALS:")
print(f"   JIRA_EMAIL:    {JIRA_EMAIL if JIRA_EMAIL else '❌ NOT SET'}")
print(f"   JIRA_TOKEN:    {JIRA_TOKEN[:10]}..." if JIRA_TOKEN else "❌ NOT SET")
print(f"   JIRA_BASE_URL: {JIRA_BASE_URL if JIRA_BASE_URL else '❌ NOT SET'}")

if not JIRA_EMAIL or not JIRA_TOKEN or not JIRA_BASE_URL:
    print("\n❌ ERROR: Missing JIRA credentials in .env file")
    sys.exit(1)

# Step 2: Test basic URL connectivity
print("\n2️⃣ TESTING URL CONNECTIVITY:")
try:
    print(f"   Testing: {JIRA_BASE_URL}")
    response = httpx.get(f"{JIRA_BASE_URL}/rest/api/3/", timeout=10, verify=False)
    print(f"   ✅ URL is reachable (Status: {response.status_code})")
except httpx.ConnectError as e:
    print(f"   ❌ CANNOT CONNECT: {e}")
    print(f"   → Check if JIRA URL is correct")
    print(f"   → Check if you're connected to internet")
    print(f"   → Check if firewall blocks this URL")
    sys.exit(1)
except httpx.TimeoutException as e:
    print(f"   ❌ TIMEOUT: {e}")
    print(f"   → JIRA server is slow or unreachable")
    sys.exit(1)
except Exception as e:
    print(f"   ❌ ERROR: {e}")
    sys.exit(1)

# Step 3: Test authentication
print("\n3️⃣ TESTING JIRA AUTHENTICATION:")
try:
    # Use Basic auth like the app does
    credentials = f"{JIRA_EMAIL}:{JIRA_TOKEN}"
    encoded = b64encode(credentials.encode("utf-8")).decode("utf-8")
    
    headers = {
        "Authorization": f"Basic {encoded}",
        "Content-Type": "application/json",
    }
    url = f"{JIRA_BASE_URL}/rest/api/3/myself"
    print(f"   Testing: {url}")
    response = httpx.get(url, headers=headers, timeout=10, verify=False)
    
    if response.status_code == 200:
        user_data = response.json()
        print(f"   ✅ AUTHENTICATION SUCCESSFUL")
        print(f"   → Logged in as: {user_data.get('displayName', user_data.get('emailAddress'))}")
    elif response.status_code == 401:
        print(f"   ❌ AUTHENTICATION FAILED (401 Unauthorized)")
        print(f"   → Check if JIRA_TOKEN is valid and not expired")
        print(f"   → Go to: https://id.atlassian.com/manage-profile/security/api-tokens")
        print(f"   → Create a new token and update .env")
        sys.exit(1)
    else:
        print(f"   ❌ UNEXPECTED STATUS: {response.status_code}")
        print(f"   → Response: {response.text[:200]}")
        sys.exit(1)
        
except Exception as e:
    print(f"   ❌ ERROR: {e}")
    sys.exit(1)

# Step 4: Try fetching a test issue (if provided)
print("\n4️⃣ TESTING JIRA API:")
try:
    # Try to list projects as a simple API test
    url = f"{JIRA_BASE_URL}/rest/api/3/project"
    print(f"   Testing: {url}")
    response = httpx.get(url, headers=headers, timeout=10, verify=False)
    
    if response.status_code == 200:
        projects = response.json()
        print(f"   ✅ API WORKING")
        print(f"   → Found {len(projects)} projects in JIRA")
        if projects:
            print(f"   → First project: {projects[0].get('name', 'Unknown')}")
    else:
        print(f"   ❌ API ERROR: {response.status_code}")
        sys.exit(1)
        
except Exception as e:
    print(f"   ❌ ERROR: {e}")
    sys.exit(1)

print("\n" + "=" * 70)
print("✅ ALL TESTS PASSED - JIRA CONNECTION IS WORKING!")
print("=" * 70)
print("\nYou can now use JIRA features in the app.")
print("If Streamlit still shows errors, try restarting it:")
print("  1. Press Ctrl+C to stop Streamlit")
print("  2. Run: streamlit run ui.py")
print("=" * 70)
