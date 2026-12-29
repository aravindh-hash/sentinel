# Domain KB Manager - Integration Guide

## 📚 What is Domain KB Manager?

**Domain KB Manager** is the integration between:
- **KB Manager** (Upload & manage documents)
- **Domain KB** (Search & retrieve with embeddings)

This creates a seamless workflow where documents you upload are automatically indexed for intelligent search.

---

## 🔄 How It Works

### Flow Diagram
```
1. Upload Document
   ↓ (via KB Manager UI)
   
2. Document stored in KB Manager
   ├─ metadata: .kb_metadata.json
   └─ content: storage backend (local/S3)
   ↓
   
3. Sync to Domain KB (automatic or manual)
   ├─ Extract content
   ├─ Generate embeddings
   └─ Index in LanceDB
   ↓
   
4. Search & Retrieve
   ├─ Vector similarity search
   ├─ Return enriched results
   └─ Show original KB metadata
```

### Example: Authentication Documents

```
User uploads: auth_guide.pdf
   ↓
KB Manager stores with:
  - key: "auth/docs/auth_guide"
  - category: "API"
  - component: "authentication"
  - source: "official_docs"
   ↓
Sync to Domain KB:
  - Content chunked (1800 char chunks)
  - Each chunk embedded (768-dim)
  - Indexed in domain_kb table
   ↓
Search now works:
  Query: "How do users authenticate?"
  Result: auth_guide.pdf + relevance score
```

---

## 🎯 Quick Start

### Option 1: Use Integrated UI (Recommended)

```python
# In app.py
import streamlit as st
from src.ui.integrated_kb_ui import run_integrated_kb_ui

st.set_page_config(page_title="QA AI", layout="wide")

page = st.sidebar.radio("Navigate", ["Home", "🧠 Domain KB"])

if page == "🧠 Domain KB":
    run_integrated_kb_ui()
else:
    st.title("Home")
    # Your content
```

Then navigate to **"🧠 Domain KB"** tab and you'll see:
- Sync Dashboard (progress %)
- Pending Items (awaiting sync)
- Batch Sync (sync all at once)
- Search Domain KB (search indexed docs)
- By Component (view docs by component)

### Option 2: Use Programmatically

```python
from src.core.domain_kb_connector import create_domain_connector

# Create connector
connector = create_domain_connector()

# Check sync status
status = connector.get_sync_status()
print(f"Synced: {status['synced_to_domain_kb']}/{status['kb_manager_items']}")

# Sync one item
success, msg = connector.sync_item_to_domain_kb("auth/docs/auth_guide")
print(msg)

# Sync all items
result = connector.sync_all_to_domain_kb()
print(f"✅ {result['synced']} items synced")

# Search domain KB
results = connector.search_domain_kb("authentication flow")
for result in results:
    print(f"📄 {result['source']} (similarity: {result['similarity']:.1%})")
```

---

## 📊 UI Tabs Explained

### 1. 📊 Sync Dashboard
**Shows:** Overall sync progress and status

```
┌─────────────────────────────────────────┐
│ 📁 KB Items: 42                         │
│ ✅ Synced: 28                           │
│ ⏳ Pending: 14                          │
│ 📊 Progress: 67%                        │
├─────────────────────────────────────────┤
│ [████████████░░░░░░░░░░░░░░░] 67%      │
├─────────────────────────────────────────┤
│ Last sync: 2026-06-23 14:32:15         │
└─────────────────────────────────────────┘
```

**Actions:**
- View pending items below
- Get overview of sync status

### 2. ⏳ Pending Items
**Shows:** Documents waiting to be synced

```
📄 auth_guide.pdf (authentication)
  Component: auth
  Category: API
  Size: 2.5 MB
  Created: 2026-06-23 14:32
  [🔄 Sync Now]

📄 api_endpoints.md (api)
  Component: api
  Category: Specifications
  Size: 0.8 MB
  Created: 2026-06-23 14:30
  [🔄 Sync Now]
```

**Actions:**
- Sync individual items
- See why items are pending

### 3. 🚀 Batch Sync
**Shows:** Tools for syncing multiple items

```
[🔄 Sync All Items] [✓ Validate Sync] [📋 View Synced Items]

⏳ Syncing files...
[████████░░░░░░░░░░░░░░░░░░░░] 32%

(After sync completes)
✅ 14/14 items synced to Domain KB!

Synced Items:
│ Item      │ Component │ Sync Time │
├───────────┼───────────┼──────────┤
│ auth.pdf  │ auth      │ 14:32    │
│ api.md    │ api       │ 14:31    │
```

**Actions:**
- [🔄 Sync All Items] - Sync all pending
- [✓ Validate Sync] - Verify integrity
- [📋 View Synced Items] - See history

### 4. 🔍 Search Domain KB
**Shows:** Search indexed documents

```
Search: [authentication flow]
Results: [3 ▼] Component: [All ▼]

✅ Found 3 result(s)

Result 1 - auth (API)
  "Users can authenticate using OAuth2..."
  📊 Similarity: 92.5%
  Source: auth_guide.pdf
  Component: authentication
  ✅ Original KB Item: auth.pdf (2.5 MB)

Result 2 - auth (Architecture)
  "Authentication flow diagram..."
  📊 Similarity: 87.3%
  Source: auth_architecture.md
  Component: authentication
  ✅ Original KB Item: auth_architecture.md (0.5 MB)
```

**Actions:**
- Search across all synced documents
- Filter by component
- See original KB metadata
- View similarity scores

### 5. 🏢 By Component
**Shows:** Documents organized by component

```
Component: [auth ▼]

📄 Documents: 5
📁 KB Items: 5
✅ Synced: 5

📄 official_docs/auth_guide.pdf (api)
  "Users can authenticate using OAuth2..."
  ✅ Synced to Domain KB

📄 wiki/auth_architecture.md (architecture)
  "The authentication service uses..."
  ✅ Synced to Domain KB
```

**Actions:**
- View all docs for component
- See sync status per component
- Read content previews

---

## 🔗 Integration with Existing Code

### Update `ui.py` to Add Domain KB Tab

```python
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI
from src.ui.integrated_kb_ui import IntegratedKBUI

st.set_page_config(page_title="QA AI Project", layout="wide")

# Sidebar navigation
with st.sidebar:
    st.title("📱 Navigation")
    page = st.radio(
        "Select",
        [
            "🏠 Home",
            "🧪 Test Generation",
            "💬 Assistant",
            "📚 KB Manager",        # Existing
            "🧠 Domain KB",          # NEW!
        ]
    )

# Route to pages
if page == "🧠 Domain KB":
    ui = IntegratedKBUI()
    ui.render_main()

elif page == "📚 KB Manager":
    # Your existing KB Manager UI
    kb_ui = KBVisualUI()
    kb_ui.render_main()

# ... other pages
```

### Update `app.py` to Use Domain KB Search

```python
from src.core.domain_kb_connector import create_domain_connector

# In your test generation code:
connector = create_domain_connector()

def get_relevant_docs(query):
    """Get relevant documentation for test generation"""
    docs = connector.search_domain_kb(query, limit=5)
    return [doc["content"] for doc in docs]

# Usage:
relevant_docs = get_relevant_docs("user authentication")
# Now use these docs in test generation context
```

---

## 📋 Code Examples

### Example 1: Check Sync Status

```python
from src.core.domain_kb_connector import create_domain_connector

connector = create_domain_connector()
status = connector.get_sync_status()

print(f"""
📊 Sync Status:
  Total Items:    {status['kb_manager_items']}
  Synced:         {status['synced_to_domain_kb']}
  Pending:        {status['pending_sync']}
  Progress:       {status['sync_percentage']}%
  Last Sync:      {status['last_sync_time']}
""")
```

### Example 2: Sync Pending Items

```python
pending = connector.get_pending_items()

print(f"⏳ {len(pending)} items waiting to sync:")
for item in pending:
    print(f"  • {item.name} ({item.component})")

# Sync them
for item in pending:
    success, msg = connector.sync_item_to_domain_kb(item.key)
    print(f"  {'✅' if success else '❌'} {msg}")
```

### Example 3: Search Domain KB

```python
# Search for authentication docs
results = connector.search_domain_kb(
    query="user authentication",
    limit=5,
    component="auth"
)

print(f"✅ Found {len(results)} result(s):\n")
for result in results:
    print(f"📄 {result['source']}")
    print(f"   📊 Similarity: {result['similarity']:.1%}")
    print(f"   🏷️ Category: {result['category']}")
    print(f"   📦 Component: {result['component']}")
    print(f"   Content: {result['content'][:100]}...\n")
```

### Example 4: Get Component Documentation

```python
# Get all docs for auth component
auth_docs = connector.get_component_docs("auth")

print(f"📚 {len(auth_docs)} documents for 'auth' component:\n")
for doc in auth_docs:
    print(f"• {doc['source']} - {doc['category']}")
    if doc['kb_item']:
        print(f"  ✅ From: {doc['kb_item']['name']}")
    else:
        print(f"  ⏳ Pending sync")
```

### Example 5: Validate Sync Integrity

```python
# Verify all synced items are in Domain KB
result = connector.validate_sync()

if result['valid']:
    print("✅ All synced items verified!")
else:
    print("⚠️ Issues found:")
    for issue in result['issues']:
        print(f"  ❌ {issue}")
```

---

## 🚀 Workflow: Complete Example

### Step 1: Upload Documents (KB Manager)
```python
from src.core.kb_manager_visual import create_kb_manager

manager = create_kb_manager()

# Upload authentication docs
success, result = manager.upload_document(
    file_path="docs/authentication.pdf",
    category="API",
    component="auth",
    source="official_docs"
)
print(f"✅ Uploaded: {result['item_key']}")
```

### Step 2: Check Sync Status
```python
from src.core.domain_kb_connector import create_domain_connector

connector = create_domain_connector()
status = connector.get_sync_status()
print(f"Sync Status: {status['synced_to_domain_kb']}/{status['kb_manager_items']}")
# Output: Sync Status: 0/1 (new item waiting)
```

### Step 3: Sync to Domain KB
```python
# Sync the new item
success, msg = connector.sync_item_to_domain_kb("auth/official_docs/authentication")
print(msg)
# Output: ✅ Synced to domain KB: doc_auth_official_docs_authentication
```

### Step 4: Search Domain KB
```python
# Now it's searchable!
results = connector.search_domain_kb("user authentication flow")
for result in results:
    print(f"📄 {result['source']}: {result['similarity']:.1%} match")
# Output: 📄 official_docs: 94.2% match
```

### Step 5: Use in Test Generation
```python
# Get context for test generation
docs = connector.search_domain_kb("what is authentication")

# Build test context
context = "\n".join([doc["content"] for doc in docs])

# Now use context in test generation...
```

---

## ⚙️ Configuration

### Environment Variables
```bash
# Storage backend (local/s3/hybrid)
STORAGE_BACKEND=local

# Domain KB path (local)
KB_PATH=./knowledge_base

# Domain KB table names
KB_DOMAIN_TABLE=domain_kb
KB_TESTCASE_TABLE=testcase_kb

# Chunking settings
KB_CHUNK_SIZE=1800
KB_CHUNK_OVERLAP=250

# Similarity thresholds
KB_SIMILARITY_THRESHOLD=0.55
KB_DOMAIN_MIN_SIMILARITY=0.55
```

### Python Configuration
```python
# In config.py
KB_CONFIG = {
    "path": "./knowledge_base",
    "domain_table": "domain_kb",
    "testcase_table": "testcase_kb",
    "similarity_threshold": 0.55,
    "domain_min_similarity": 0.55,
    "chunk_size": 1800,
    "chunk_overlap": 250,
}
```

---

## 🧠 How Domain KB Works Internally

### Document Chunking
```
Large PDF (10,000 chars)
  ↓
Split into chunks (1,800 chars each with 250 char overlap)
  ├─ Chunk 1 (chars 0-1800)
  ├─ Chunk 2 (chars 1550-3350)  ← 250 char overlap
  ├─ Chunk 3 (chars 3100-4900)
  └─ Chunk 4 (chars 4650-6450)
```

### Embedding Generation
```
Chunk 1: "User authentication uses OAuth2..."
  ↓
Embedding Model: nomic-embed-text
  ↓
Vector: [0.234, -0.156, 0.892, ...] (768 dimensions)
```

### Vector Search
```
Query: "How do users authenticate?"
  ↓
Query Vector: [0.198, -0.145, 0.856, ...] (768 dimensions)
  ↓
Cosine Similarity against all chunks:
  - Chunk 1: 94.2% match ✅
  - Chunk 2: 78.5% match
  - Chunk 4: 45.3% match ❌
  ↓
Return top 5 matches with similarity scores
```

---

## 🐛 Troubleshooting

| Issue | Solution |
|-------|----------|
| Items not syncing | Check `.kb_sync_state.json` file exists |
| Search returns no results | Ensure items are synced; check sync status |
| Slow search | Verify LanceDB is connected; check query |
| Duplicate documents | Clear sync state and re-sync |
| Memory issues | Reduce chunk size in config |

---

## 📞 Support

| Question | See |
|----------|-----|
| How do I use KB Manager? | KB_MANAGER_GUIDE.md |
| How do I integrate? | KB_MANAGER_INTEGRATION.md |
| How do I search? | This file (Search Domain KB section) |
| How do I troubleshoot? | This file (Troubleshooting section) |

---

## ✅ Summary

**Domain KB Manager** integrates:
- ✅ Document upload (KB Manager)
- ✅ Automatic indexing (Domain KB)
- ✅ Semantic search (Vector embeddings)
- ✅ Unified UI (5 tabs)
- ✅ Programmatic API (Python)
- ✅ Production-ready (Error handling, retry logic)

**Start using it:**
1. Upload documents via KB Manager UI
2. Navigate to "🧠 Domain KB" tab
3. Click "🚀 Sync All Items"
4. Search your documents!

---

**Your knowledge base is now integrated and searchable!** 🚀
