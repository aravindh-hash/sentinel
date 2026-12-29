# Knowledge Base Manager - Integration Guide

## 🎯 Integration with Your Existing UI

This guide shows how to integrate the visual Knowledge Base Manager into your existing Streamlit app.

---

## **Option 1: Add as Sidebar Menu Item** (Recommended)

### Update your `app.py`:

```python
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI

# Your existing imports...

st.set_page_config(page_title="QA AI Project", layout="wide")

# Sidebar navigation
with st.sidebar:
    st.title("📱 Navigation")
    page = st.radio(
        "Select Page",
        [
            "🏠 Home",
            "🧪 Test Generation",
            "💬 Assistant",
            "📚 Knowledge Base Manager",  # NEW!
            "⚙️ Settings"
        ]
    )

# Route to pages
if page == "🏠 Home":
    st.title("🏠 Welcome")
    # Your existing home page
    
elif page == "🧪 Test Generation":
    st.title("🧪 Test Generation")
    # Your existing test generation page
    
elif page == "💬 Assistant":
    st.title("💬 Assistant")
    # Your existing assistant page
    
elif page == "📚 Knowledge Base Manager":
    # NEW: Render KB Manager
    ui = KBVisualUI()
    ui.render_main()
    
elif page == "⚙️ Settings":
    st.title("⚙️ Settings")
    # Your existing settings page
```

---

## **Option 2: Add as Separate Tab in Multi-Page App**

### Create `pages/kb_manager.py`:

```python
import streamlit as st
from src.ui.kb_visual_ui import run_kb_ui

st.set_page_config(page_title="KB Manager", layout="wide", page_icon="📚")

# Run KB Manager UI
run_kb_ui()
```

Then in your main `app.py`:

```python
# Streamlit will automatically show this in the multi-page menu
# No changes needed to your existing code!
```

---

## **Option 3: Add as Modal/Pop-up**

```python
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI

# In your main app
st.title("My App")

# Add button to open KB Manager
if st.sidebar.button("📚 Open KB Manager"):
    st.session_state.show_kb = not st.session_state.get("show_kb", False)

# Show KB Manager if toggled
if st.session_state.get("show_kb", False):
    with st.container(border=True):
        col1, col2 = st.columns([10, 1])
        with col2:
            if st.button("✕ Close", key="close_kb"):
                st.session_state.show_kb = False
        
        ui = KBVisualUI()
        ui.render_main()
```

---

## **Option 4: Minimal Integration** (Just Add Upload)

### If you only want the upload functionality:

```python
import streamlit as st
from src.core.kb_manager_visual import create_kb_manager
from pathlib import Path

st.subheader("📤 Upload Document")

# Get manager
manager = create_kb_manager()

# Simple upload form
uploaded_file = st.file_uploader("Upload file", type=["pdf", "docx", "txt", "md"])

if uploaded_file:
    col1, col2, col3 = st.columns(3)
    with col1:
        category = st.text_input("Category", value="General")
    with col2:
        component = st.text_input("Component", value="misc")
    with col3:
        source = st.text_input("Source", value="user_upload")
    
    if st.button("Upload"):
        # Save temp file
        temp_path = Path("temp") / uploaded_file.name
        temp_path.parent.mkdir(exist_ok=True)
        temp_path.write_bytes(uploaded_file.getvalue())
        
        # Upload
        with st.spinner("Uploading..."):
            success, result = manager.upload_document(
                str(temp_path), category, component, source
            )
        
        # Clean up
        temp_path.unlink()
        
        # Show result
        if success:
            st.success("✅ Uploaded successfully!")
            st.json({
                "key": result["item_key"],
                "size": f"{result['size_bytes'] / 1024:.2f} KB"
            })
        else:
            st.error("❌ Upload failed")
            for error in result["errors"]:
                st.error(error)
```

---

## **Integration Patterns**

### Pattern 1: Unified Statistics Dashboard

```python
import streamlit as st
from src.core.kb_manager_visual import create_kb_manager

st.title("📊 Dashboard")

manager = create_kb_manager()
stats = manager.get_stats()

# Create metrics
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("📊 KB Items", stats.total_items)

with col2:
    st.metric("💾 Storage", f"{stats.total_size_mb:.1f} MB")

with col3:
    st.metric("✅ Active", stats.active_items)

with col4:
    st.metric("❤️ Health", stats.health_status)

# Show recent items
st.subheader("Recent Updates")
recent = sorted(
    manager.items_cache.values(),
    key=lambda x: x.updated_at,
    reverse=True
)[:5]

for item in recent:
    st.write(f"✅ **{item.name}** ({item.size_bytes / 1024:.1f} KB)")
```

### Pattern 2: Search Integration

```python
import streamlit as st
from src.core.kb_manager_visual import create_kb_manager

st.title("🔍 Search KB")

manager = create_kb_manager()

# Search form
query = st.text_input("Search knowledge base...")

if query:
    results = manager.search_items(query)
    
    if results:
        st.success(f"✅ Found {len(results)} item(s)")
        
        for item in results:
            with st.expander(f"📄 {item.name}"):
                st.write(f"**Component:** {item.component}")
                st.write(f"**Size:** {item.size_bytes / 1024:.1f} KB")
                st.write(f"**Updated:** {item.updated_at}")
    else:
        st.info("No results found")
```

### Pattern 3: Admin Dashboard

```python
import streamlit as st
from src.core.kb_manager_visual import create_kb_manager

st.set_page_config(page_title="Admin", layout="wide")
st.title("⚙️ Admin Dashboard")

manager = create_kb_manager()

# Tabs
tab1, tab2, tab3 = st.tabs(["Health", "Operations", "Statistics"])

with tab1:
    report = manager.get_health_report()
    
    if "Healthy" in report["overall_status"]:
        st.success(f"✅ {report['overall_status']}")
    else:
        st.error(f"❌ {report['overall_status']}")
    
    for check_name, check_result in report["system_checks"].items():
        st.write(f"{check_result['status']} {check_name}")

with tab2:
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("🔄 Sync with Storage"):
            result = manager.sync_with_storage()
            if result.status == "success":
                st.success(f"✅ {result.items_successful} items verified!")
            else:
                st.warning(f"⚠️ Issues found: {result.items_failed}")
    
    with col2:
        if st.button("✓ Validate All"):
            result = manager.validate_all_items()
            st.json(result.get_visual_summary())
    
    with col3:
        if st.button("❤️ Health Check"):
            report = manager.get_health_report()
            st.json(report)

with tab3:
    stats = manager.get_stats()
    display_dict = stats.to_display_dict()
    
    for key, value in display_dict.items():
        st.metric(key, value)
```

---

## **File Structure After Integration**

```
app.py (your main app)
├── Import KBVisualUI from src/ui/kb_visual_ui.py
├── Add routing for KB Manager page
└── Display with: ui.render_main()

src/
├── core/
│   ├── kb_manager_visual.py      (Core manager logic)
│   ├── config_aws.py             (Configuration)
│   ├── storage_backend.py        (Storage abstraction)
│   ├── error_handling.py         (Error recovery)
│   ├── validation.py             (Input validation)
│   ├── ux_helpers.py             (User messages)
│   └── async_jobs.py             (Background jobs)
└── ui/
    └── kb_visual_ui.py           (Streamlit components)
```

---

## **Testing Your Integration**

### Step 1: Test Import
```bash
python -c "from src.ui.kb_visual_ui import KBVisualUI; print('✅ Import successful')"
```

### Step 2: Run Demo
```bash
python examples/kb_manager_demo.py
```

### Step 3: Run Streamlit App
```bash
streamlit run app.py
```

### Step 4: Navigate to KB Manager
- Open your app in browser
- Click "📚 Knowledge Base Manager" in sidebar
- Upload a test file
- Verify it appears in Browse tab

---

## **Common Integration Issues & Solutions**

| Issue | Solution |
|-------|----------|
| Import error | Ensure `src/` folder is in Python path |
| Storage not found | Check `.env` file and STORAGE_BACKEND setting |
| UI not rendering | Check Streamlit version: `pip install streamlit --upgrade` |
| No items showing | Upload a file through UI first |
| Health check fails | Verify storage backend is accessible |

---

## **Performance Tips**

1. **Cache Manager Instance**
   ```python
   @st.cache_resource
   def get_kb_manager():
       from src.core.kb_manager_visual import create_kb_manager
       return create_kb_manager()
   
   manager = get_kb_manager()
   ```

2. **Lazy Load Analytics**
   ```python
   if st.checkbox("📊 Show Analytics"):
       # Only compute if checked
       stats = manager.get_stats()
       display_charts(stats)
   ```

3. **Async Upload for Large Files**
   ```python
   job_id = manager.job_queue.submit(
       manager.upload_document,
       file_path, category, component, source
   )
   st.success(f"Upload queued: {job_id}")
   ```

---

## **Next Steps**

1. **Choose integration option** (1-4 above)
2. **Update your `app.py`** with the code
3. **Test in Streamlit** (`streamlit run app.py`)
4. **Upload a test file** to verify it works
5. **Deploy to production** with confidence!

---

## **Support**

- See [KB_MANAGER_GUIDE.md](KB_MANAGER_GUIDE.md) for full reference
- Check [QUICK_REFERENCE.md](QUICK_REFERENCE.md) for code examples
- Review [src/ui/kb_visual_ui.py](src/ui/kb_visual_ui.py) for all components

---

**Your KB Manager is now integrated!** 🎉
