# Integration: Domain Learning Page

## Quick Integration (3 steps)

### Step 1: Update app.py
```python
# In your main app.py
import streamlit as st
from src.ui.domain_learning_page import run_domain_learning

page = st.sidebar.radio("Navigate", [
    "🏠 Home",
    "🧪 Test Generation",
    "💬 Assistant",
    "📚 KB Manager",
    "🎓 Video Domain",        # NEW!
])

# Your existing pages...

if page == "🎓 Video Domain":
    run_domain_learning("Video Domain", "video")
```

### Step 2: Upload Documents via KB Manager
```
1. Go to "📚 KB Manager" tab
2. Upload video-related documents:
   - Category: "Fundamentals" / "Codecs" / "Streaming" / etc.
   - Component: "video"
   - Source: your source name
3. Documents appear immediately in Domain Learning
```

### Step 3: View Learning Page
```
1. Go to "🎓 Video Domain" tab
2. Choose view:
   - 📚 Learning Path (suggested learning)
   - ⚡ Quick Reference (highlights)
   - 🗂️ Browse Topics (by category)
   - 🔍 Search (search concepts)
   - 📊 Statistics (dashboard)
   - 🎯 Modules (organized view)
```

---

## What Gets Displayed

### Based on KB Manager Documents

**If you upload:**
```
1. "What is Video.pdf"
   Category: "Fundamentals"
   Component: "video"
   ↓ Appears in:
   - 📚 Learning Path (under Beginner)
   - ⚡ Quick Reference
   - 🗂️ Browse Topics (Fundamentals section)
   - 🔍 Search results
   - 📊 Statistics (counted)
   - 🎯 Modules (under Fundamentals)

2. "H.264 Codec Guide.pdf"
   Category: "Codecs"
   Component: "video"
   ↓ Appears in:
   - ⚡ Quick Reference
   - 🗂️ Browse Topics (Codecs section)
   - 🔍 Search results
   - 📊 Statistics (counted)
   - 🎯 Modules (under Codecs)

3. "HLS Protocol.pdf"
   Category: "Streaming"
   Component: "video"
   ↓ Appears in:
   - ⚡ Quick Reference
   - 🗂️ Browse Topics (Streaming section)
   - 🔍 Search results
   - 📊 Statistics (counted)
   - 🎯 Modules (under Streaming)
```

---

## Multiple Domains Example

```python
# Support multiple domains
if page == "🎓 Video Domain":
    run_domain_learning("🎬 Video Domain", "video")

elif page == "🎓 Payment Domain":
    run_domain_learning("💳 Payment Domain", "payments")

elif page == "🎓 Auth Domain":
    run_domain_learning("🔐 Authentication Domain", "auth")

elif page == "🎓 Email Domain":
    run_domain_learning("📧 Email Systems", "email")
```

Each domain has its own set of documents uploaded via KB Manager with the corresponding component.

---

## How Categories Map to Learning Path

### Learning Path Levels

```
Beginner Level:
  Looks for categories: "Overview", "Basics", "Introduction", "Fundamentals"
  
Intermediate Level:
  Looks for categories: "Architecture", "Advanced Concepts", "Best Practices"
  
Advanced Level:
  Looks for categories: "Performance", "Optimization", "Deep Dive"
```

### Example: Video Domain

**Beginner Path:**
- ✅ Overview of Video (category: "Overview")
- ✅ Video Basics (category: "Basics")
- ✅ Fundamentals (category: "Fundamentals")

**Intermediate Path:**
- ✅ Codec Architecture (category: "Architecture")
- ✅ Streaming Protocols (category: "Advanced Concepts")
- ✅ Best Practices (category: "Best Practices")

**Advanced Path:**
- ✅ Performance Tuning (category: "Performance")
- ✅ Optimization Techniques (category: "Optimization")
- ✅ Deep Dive Analysis (category: "Deep Dive")

---

## Use Cases

### Use Case 1: Video Streaming Platform
```
Domain: Video Encoding & Streaming
Documents uploaded to "video" component:
  • What is video encoding? (Fundamentals)
  • H.264 codec guide (Codecs)
  • VP9 codec guide (Codecs)
  • HLS protocol (Streaming)
  • DASH protocol (Streaming)
  • Performance optimization (Performance)

Learning path helps QA understand:
  ✅ How video works (Beginner)
  ✅ Codec differences (Intermediate)
  ✅ Streaming protocols (Intermediate)
  ✅ Performance tuning (Advanced)
```

### Use Case 2: Payment Platform
```
Domain: Payment Processing
Documents uploaded to "payments" component:
  • Payment basics (Fundamentals)
  • Credit card processing (Codecs → think: standards)
  • PCI compliance (Security)
  • Error handling (Best Practices)
  • Performance metrics (Performance)

Learning path helps QA understand:
  ✅ How payments work
  ✅ Security requirements
  ✅ Error scenarios
  ✅ Performance benchmarks
```

### Use Case 3: Authentication System
```
Domain: Authentication
Documents uploaded to "auth" component:
  • OAuth2 basics (Fundamentals)
  • JWT tokens (Advanced Concepts)
  • SAML protocol (Advanced Concepts)
  • Security best practices (Best Practices)
  • Performance considerations (Performance)

Learning path helps QA understand:
  ✅ Auth fundamentals
  ✅ Protocol differences
  ✅ Security implications
  ✅ Performance optimization
```

---

## Code Template

### Minimal Template
```python
# app.py
import streamlit as st
from src.ui.domain_learning_page import run_domain_learning

st.set_page_config(page_title="My App", layout="wide")

# Navigation
page = st.sidebar.radio("Navigate", [
    "Home",
    "KB Manager",
    "Video Domain"
])

if page == "Video Domain":
    run_domain_learning("Video Domain", "video")
```

### Full Template with Multiple Domains
```python
# app.py
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI
from src.ui.domain_learning_page import run_domain_learning

st.set_page_config(page_title="QA AI", layout="wide")

# Navigation
page = st.sidebar.radio("Navigate", [
    "Home",
    "KB Manager",
    "Video Domain",
    "Payment Domain",
    "Auth Domain",
])

if page == "Home":
    st.title("QA AI Project")
    # Your home page

elif page == "KB Manager":
    kb_ui = KBVisualUI()
    kb_ui.render_main()

elif page == "Video Domain":
    run_domain_learning("Video Domain", "video")

elif page == "Payment Domain":
    run_domain_learning("Payment Domain", "payments")

elif page == "Auth Domain":
    run_domain_learning("Authentication Domain", "auth")
```

### Advanced Template with Custom Styling
```python
# app.py
import streamlit as st
from src.ui.domain_learning_page import run_domain_learning

st.set_page_config(
    page_title="QA AI",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom styling
st.markdown("""
<style>
    .main { padding: 0rem 1rem; }
    [data-testid="stSidebar"] { background-color: #f0f2f6; }
</style>
""", unsafe_allow_html=True)

# Navigation
with st.sidebar:
    st.title("🚀 QA AI")
    page = st.radio("Navigate", [
        "🏠 Home",
        "📚 KB Manager",
        "🎬 Video Domain",
        "💳 Payments Domain",
        "🔐 Auth Domain",
    ])

if "Video Domain" in page:
    run_domain_learning("🎬 Video Domain", "video")
elif "Payments" in page:
    run_domain_learning("💳 Payment Domain", "payments")
elif "Auth" in page:
    run_domain_learning("🔐 Authentication Domain", "auth")
```

---

## Workflow: Complete Example

### 1. User opens app
```
App loads
  ↓
Sidebar shows: Home | KB Manager | Video Domain
```

### 2. User goes to KB Manager
```
Click "📚 KB Manager"
  ↓
Upload: "H.264 Codec Guide.pdf"
  ├─ Category: "Codecs"
  ├─ Component: "video"
  └─ Source: "technical_docs"
  ↓
✅ Uploaded successfully
```

### 3. User goes to Video Domain
```
Click "🎬 Video Domain"
  ↓
Learning page shows:
  - 📚 Learning Path (shows new Codec doc)
  - ⚡ Quick Reference (shows new Codec doc)
  - 🗂️ Browse Topics → select "Codecs" (shows new doc!)
  - 🔍 Search → search "H.264" (finds it!)
  - 📊 Statistics (Codecs count: 1)
  - 🎯 Modules → Codecs module (shows new doc!)
```

### 4. User explores learning
```
Clicks through 6 views:
  1. 📚 See suggested learning path
  2. ⚡ Get quick reference overview
  3. 🗂️ Browse docs by category
  4. 🔍 Search for specific topics
  5. 📊 See what's available
  6. 🎯 Review organized modules
```

### 5. User learns domain knowledge
```
Understands:
  ✅ How video works (if has Fundamentals docs)
  ✅ Codec details (reads Codec docs)
  ✅ Streaming (if has Streaming docs)
  ✅ Performance (if has Performance docs)
```

### 6. Use in test generation
```
When generating video tests:
  "Use domain knowledge to generate H.264 related tests"
  ↓
  Test generator can reference:
  - Knowledge from learning page
  - Documents uploaded via KB Manager
  ↓
  ✅ Generate contextually aware tests
```

---

## Summary

**Domain Learning Page = Educational Hub**

- 📚 Organized by category
- 🎓 Suggested learning paths
- 🔍 Searchable interface
- 📊 Statistics dashboard
- 🎯 Module organization
- ⚡ Quick reference
- 🔗 Powered by KB Manager

**Perfect for:**
- 🎬 Teaching video domain concepts
- 💳 Explaining payment systems
- 🔐 Learning authentication
- 🌐 Any technical domain

**To use:**
1. Upload docs via KB Manager
2. Add page to app.py
3. Click tab to explore
4. Use in test generation

---

**Ready to launch your domain learning center!** 🚀
