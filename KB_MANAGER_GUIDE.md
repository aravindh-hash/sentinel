# Knowledge Base Manager - Visual UI Guide

## 📚 Overview

The **Knowledge Base Manager** is a production-ready system for managing your KB with:

- ✅ **Visual Upload Interface** - Drag-drop with progress tracking
- ✅ **Browse & Search** - Find documents instantly with filters
- ✅ **Management Tools** - Sync, validate, health checks
- ✅ **Analytics Dashboard** - Storage breakdown & statistics
- ✅ **Integrated Error Handling** - Friendly messages & recovery
- ✅ **Progress Tracking** - Real-time feedback on all operations
- ✅ **Health Monitoring** - System status & diagnostics

---

## 🎯 Features

### 1. **Upload Documents**
- Drag-and-drop interface
- Multi-file support
- Real-time progress bars
- Automatic validation
- Content sanitization
- Size tracking

### 2. **Browse Knowledge Base**
- List all KB items with filtering
- Search by name, component, source
- Filter by component & category
- View item details & metadata
- Delete items safely

### 3. **Management Operations**
- **Sync with Storage** - Verify all items are accessible
- **Validate All Items** - Check metadata consistency
- **Health Check** - System diagnostics & monitoring

### 4. **Analytics**
- Item count breakdown by status
- Storage usage by component
- Visual charts & statistics
- Component analysis

### 5. **Settings & Configuration**
- View current environment
- Display storage backend type
- Show embedding provider
- Export full configuration

---

## 🚀 Getting Started

### Step 1: Import the Manager

```python
from src.core.kb_manager_visual import create_kb_manager

# Create manager instance
manager = create_kb_manager()
```

### Step 2: Use in Streamlit App

```python
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI

# Create UI
ui = KBVisualUI()

# Render main interface
ui.render_main()
```

### Step 3: Or Use Standalone

```python
# Create a dedicated KB manager page in your app
import streamlit as st
from src.ui.kb_visual_ui import run_kb_ui

st.set_page_config(page_title="KB Manager", layout="wide")
run_kb_ui()
```

---

## 💻 Code Examples

### Example 1: Upload Single Document

```python
from src.core.kb_manager_visual import create_kb_manager

manager = create_kb_manager()

# Upload a document
success, result = manager.upload_document(
    file_path="docs/authentication.pdf",
    category="API",
    component="auth",
    source="official_docs"
)

if success:
    print(f"✅ Uploaded: {result['item_key']}")
    print(f"📊 Size: {result['size_bytes']} bytes")
else:
    print(f"❌ Errors: {result['errors']}")
```

### Example 2: Batch Upload

```python
# Upload multiple files
files = [
    ("docs/auth.pdf", "API", "auth", "docs"),
    ("docs/api.md", "API", "endpoints", "docs"),
    ("docs/errors.md", "API", "errors", "docs"),
]

result = manager.upload_batch(files)

print(f"Status: {result.status}")
print(f"Uploaded: {result.items_successful}/{result.items_processed}")
if result.errors:
    for error in result.errors:
        print(f"❌ {error}")
```

### Example 3: Search Items

```python
# Search for authentication documents
items = manager.search_items("authentication", component="auth")

for item in items:
    print(f"{item.name} ({item.size_bytes} bytes)")
```

### Example 4: Get Statistics

```python
stats = manager.get_stats()

print(f"📊 Total Items: {stats.total_items}")
print(f"✅ Active: {stats.active_items}")
print(f"💾 Storage: {stats.total_size_mb:.2f} MB")
print(f"🔌 Backend: {stats.storage_backend}")
print(f"🧠 Embeddings: {stats.embedding_provider}")
print(f"❤️ Health: {stats.health_status}")
```

### Example 5: Validate All Items

```python
result = manager.validate_all_items()

if result.status == "success":
    print(f"✅ All {result.items_successful} items valid!")
else:
    print(f"⚠️ Found {result.items_failed} issues")
    for error in result.errors:
        print(f"❌ {error}")
```

### Example 6: Get Health Report

```python
report = manager.get_health_report()

print(f"Status: {report['overall_status']}")
print(f"Timestamp: {report['timestamp']}")

# System checks
for check_name, check_result in report['system_checks'].items():
    print(f"{check_result['status']} {check_name}")

# Storage status
print(f"Storage: {report['storage']['message']}")

# KB stats
for stat_name, stat_value in report['kb_items'].items():
    print(f"{stat_name}: {stat_value}")
```

### Example 7: Integrate with Streamlit

```python
import streamlit as st
from src.core.kb_manager_visual import create_kb_manager

st.title("📚 Upload Documents")

# Get manager
manager = create_kb_manager()

# File uploader
uploaded_file = st.file_uploader("Upload a document")

if uploaded_file:
    # Get metadata
    category = st.text_input("Category", value="General")
    component = st.text_input("Component")
    source = st.text_input("Source")
    
    if st.button("Upload"):
        # Save temp file
        with open("temp.pdf", "wb") as f:
            f.write(uploaded_file.getvalue())
        
        # Upload
        success, result = manager.upload_document(
            "temp.pdf", category, component, source
        )
        
        if success:
            st.success(f"✅ Uploaded successfully!")
            st.json(result)
        else:
            st.error(f"❌ Upload failed!")
            st.json(result)
```

### Example 8: Monitor with Progress Callback

```python
# Upload with progress tracking
def progress_callback(update):
    print(f"Step: {update['step']} ({update['percent']}%)")

success, result = manager.upload_document(
    file_path="large_document.pdf",
    category="Docs",
    component="guides",
    source="wiki",
    progress_callback=progress_callback
)
```

---

## 📊 UI Components

### Dashboard Tab
```
┌─ 📊 DASHBOARD ─────────────────────────────┐
│                                             │
│  📊 Total Items: 42    💾 Storage: 125 MB  │
│  ✅ Active: 40         ❤️ Health: 🟢       │
│  ⏳ Pending: 1         🔌 Backend: S3     │
│  ❌ Failed: 1          🧠 Embeddings: OAI  │
│                                             │
└─────────────────────────────────────────────┘
```

### Upload Tab
```
┌─ 📤 UPLOAD ────────────────────────────────┐
│                                             │
│  [Drag files here or click to browse]      │
│                                             │
│  Category: [API ▼]                         │
│  Component: [auth]                         │
│  Source: [docs]                            │
│                                             │
│  [🚀 Upload]                               │
│                                             │
│  ⏳ Uploading files...                     │
│  [████████░░░░░░░░░░░░] 50%                │
│                                             │
└─────────────────────────────────────────────┘
```

### Browse Tab
```
┌─ 🔍 BROWSE ────────────────────────────────┐
│                                             │
│  🔎 Search: [auth____] Component: [All ▼] │
│  Category: [All ▼]                         │
│                                             │
│  ✅ Found 5 item(s)                        │
│                                             │
│  Status │ Name           │ Size │ Updated   │
│  ─────────────────────────────────────────│
│  ✅     │ auth.pdf       │ 2.5  │ 14:32   │
│  ✅     │ api_guide.md   │ 0.8  │ 14:30   │
│  ⏳     │ errors.docx    │ 1.2  │ 14:28   │
│                                             │
└─────────────────────────────────────────────┘
```

### Management Tab
```
┌─ ⚙️ MANAGEMENT ────────────────────────────┐
│                                             │
│  [🔄 Sync]  [✓ Validate]  [❤️ Health]    │
│                                             │
│  ✅ All 42 items verified!                │
│  📊 Health Report:                         │
│     ✅ Storage: Connected                  │
│     ✅ Embeddings: Ready                   │
│     ✅ Database: Healthy                   │
│                                             │
└─────────────────────────────────────────────┘
```

### Analytics Tab
```
┌─ 📈 ANALYTICS ─────────────────────────────┐
│                                             │
│  ✅ Active: 40  ⏳ Pending: 1              │
│  ❌ Failed: 1   🗂️ Archived: 0            │
│                                             │
│  Storage by Component:                     │
│  ┌─────────────────────────────┐          │
│  │ Component │ Size (MB) │Items│          │
│  │ auth      │ 45.2     │ 12  │          │
│  │ api       │ 52.1     │ 15  │          │
│  │ errors    │ 27.9     │ 8   │          │
│  └─────────────────────────────┘          │
│                                             │
│  [📊 Chart: Bar graph showing sizes]      │
│                                             │
└─────────────────────────────────────────────┘
```

---

## 🔒 Data Structure

### KBItem (Individual Document)
```python
{
    "key": "auth/docs/authentication",
    "name": "authentication.pdf",
    "category": "API",
    "component": "auth",
    "source": "official_docs",
    "size_bytes": 262144,
    "created_at": "2026-06-23T14:32:15",
    "updated_at": "2026-06-23T14:32:15",
    "status": "active",
    "embedding_status": "pending",
    "checksum": "abc123def456"
}
```

### KBStats (Aggregated)
```python
{
    "total_items": 42,
    "active_items": 40,
    "pending_items": 1,
    "failed_items": 1,
    "total_size_mb": 125.4,
    "storage_backend": "s3",
    "embedding_provider": "openai",
    "health_status": "🟢 Healthy"
}
```

### OperationResult (After Any Operation)
```python
{
    "operation_type": "upload",
    "status": "success",  # success | partial | failed
    "items_processed": 5,
    "items_successful": 5,
    "items_failed": 0,
    "errors": [],
    "warnings": [],
    "duration_seconds": 12.5
}
```

---

## 🎨 Visual Indicators

### Status Icons
- ✅ Active/Success
- ⏳ Processing/Pending
- ❌ Failed/Error
- 🗂️ Archived
- ⚠️ Warning
- 🟢 Healthy
- 🔴 Unhealthy

### Section Icons
- 📊 Dashboard/Stats
- 📤 Upload
- 🔍 Browse/Search
- ⚙️ Management/Settings
- 📈 Analytics
- ❤️ Health
- 💾 Storage
- 🧠 Embeddings

---

## 🔗 Integration Points

### With Existing KB System
```python
# Your existing KB class
class KnowledgeBase:
    def add_document(self, content, metadata):
        # Use manager for persistence
        manager = create_kb_manager()
        manager.upload_document(...)
```

### With Test Generation
```python
# Generate tests for KB items
from src.core.kb_manager_visual import create_kb_manager

manager = create_kb_manager()
items = manager.get_items_by_component("auth")

for item in items:
    # Generate tests for each item
    generate_tests(item.key, item.name)
```

### With Analytics
```python
# Track usage
stats = manager.get_stats()
log_analytics({
    "total_items": stats.total_items,
    "storage_mb": stats.total_size_mb,
    "health": stats.health_status,
})
```

---

## 🐛 Error Handling

### Automatic Recovery
```
Error → Retry 3x → Circuit Breaker → Graceful Fallback
```

### User-Friendly Messages
```python
# Instead of:
"LanceDBError: Connection timeout"

# You get:
"Cannot connect to knowledge base storage.
 Check internet connection or contact support."
```

### Detailed Logging
All operations log detailed context for debugging:
- Operation start/end
- Progress milestones
- Errors with full stack trace
- Recovery attempts
- Final status

---

## 📚 Related Files

- `src/core/kb_manager_visual.py` - Core manager logic
- `src/ui/kb_visual_ui.py` - Streamlit UI components
- `src/core/storage_backend.py` - Storage abstraction
- `src/core/validation.py` - Input validation
- `src/core/error_handling.py` - Error recovery
- `src/core/ux_helpers.py` - User-friendly messages

---

## 🚀 Next Steps

1. **Integrate into your app.py:**
   ```python
   if st.sidebar.button("📚 Knowledge Base Manager"):
       from src.ui.kb_visual_ui import run_kb_ui
       run_kb_ui()
   ```

2. **Test locally:**
   ```bash
   streamlit run app.py
   # Navigate to KB Manager tab
   # Upload a test file
   # Verify it appears in Browse tab
   ```

3. **Configure for AWS:**
   ```bash
   # Update .env
   STORAGE_BACKEND=s3
   KB_S3_BUCKET=your-bucket
   AWS_REGION=us-east-1
   ```

4. **Monitor health:**
   - Check Health Dashboard regularly
   - Review sync and validation reports
   - Monitor storage growth

---

## 💡 Pro Tips

- **Batch Uploads:** Upload multiple files at once for efficiency
- **Regular Validation:** Run validation weekly to catch issues
- **Monitor Storage:** Check analytics to manage costs
- **Health Checks:** Daily health check ensures system reliability
- **Progressive Upload:** Start with local storage, migrate to S3 when ready

---

This Knowledge Base Manager is **production-ready** and integrates seamlessly with your existing system! 🎉
