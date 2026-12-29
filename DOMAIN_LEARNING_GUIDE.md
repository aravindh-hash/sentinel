# 🎓 Domain Knowledge Learning Page

## What Is It?

A **visual educational interface** that teaches domain knowledge about your product. 

**Example: Video Domain Learning**
```
Product: Video streaming/encoding platform
Domain: Video technology
Learning Page: Teaches about video concepts, codecs, streaming, etc.

Documents (uploaded via KB Manager):
├── Video Fundamentals
│   ├── What is video?
│   ├── Frame rates & resolution
│   └── Color spaces
├── Codecs & Compression
│   ├── H.264 basics
│   ├── VP9 & AV1
│   └── Audio codecs
├── Streaming
│   ├── HLS protocol
│   ├── DASH protocol
│   └── Adaptive bitrate
└── Performance
    ├── Optimization tips
    ├── Quality metrics
    └── Troubleshooting
```

---

## 6 Learning Views

### 1. 📚 Learning Path (Beginner → Advanced)
```
🟢 Beginner Path:
✅ Overview
✅ Basics
✅ Introduction

🟡 Intermediate Path:
✅ Architecture
✅ Advanced Concepts
✅ Best Practices

🔴 Advanced Path:
✅ Performance
✅ Optimization
✅ Deep Dive
```

### 2. ⚡ Quick Reference Cards
```
Displays top documents by category in card format:

┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│ Fundamentals    │ │ Codecs          │ │ Streaming       │
├─────────────────┤ ├─────────────────┤ ├─────────────────┤
│ 📄 What is video│ │ 📄 H.264 Basics │ │ 📄 HLS Protocol │
│ 📄 Frame Rates  │ │ 📄 VP9 Guide    │ │ 📄 DASH Guide   │
│ 📄 Resolution   │ │ 📄 Audio Codecs │ │ 📄 ABR          │
│ + 2 more        │ │                 │ │                 │
└─────────────────┘ └─────────────────┘ └─────────────────┘
```

### 3. 🗂️ Browse Topics (Category View)
```
Select Category: [Codecs ▼]

Codecs (5 documents)

📄 H.264 Codec Overview
   Source: internal_docs
   Size: 2.5 KB
   Added: 2026-06-23

📄 VP9 vs H.264 Comparison
   Source: tech_blog
   Size: 1.8 MB
   Added: 2026-06-22
```

### 4. 🔍 Search Knowledge
```
Search: [video encoding optimization]

✅ Found 3 document(s)

📄 Video Encoding Best Practices
   Source: official_docs
   Size: 3.2 MB
   Added: 2026-06-20

📄 Performance Optimization Guide
   Source: internal_wiki
   Size: 1.5 MB
   Added: 2026-06-19
```

### 5. 📊 Statistics Dashboard
```
📄 Documents:  12       💾 Total Size:  28.5 MB
🏷️ Categories:   4       🕐 Latest:      06-23

Documents by Category:
┌──────────────────┐
│ Fundamentals: 3  │
│ Codecs: 5        │
│ Streaming: 3     │
│ Performance: 1   │
└──────────────────┘
```

### 6. 🎯 Learning Modules
```
📚 Fundamentals (3 items)
   1. What is Video?
      Size: 0.5 MB, Added: 2026-06-20
   2. Frame Rates & Resolution
      Size: 1.2 MB, Added: 2026-06-19
   3. Color Spaces
      Size: 0.8 MB, Added: 2026-06-18

📚 Codecs & Compression (5 items)
   1. H.264 Basics
      Size: 2.5 MB, Added: 2026-06-18
   ... and more
```

---

## Integration with Your App

### Option 1: Add as Tab (Recommended)

```python
# In app.py or ui.py
import streamlit as st
from src.ui.domain_learning_page import run_domain_learning

page = st.sidebar.radio("Navigate", [
    "🏠 Home",
    "🧪 Test Generation",
    "💬 Assistant",
    "📚 KB Manager",
    "🎓 Video Domain Learning",  # NEW!
])

if page == "🎓 Video Domain Learning":
    run_domain_learning(
        domain_name="🎬 Video Domain",
        component="video"
    )
```

### Option 2: Standalone Learning App

```python
# video_domain_learning.py
import streamlit as st
from src.ui.domain_learning_page import run_domain_learning

st.set_page_config(
    page_title="Video Domain Learning",
    page_icon="🎓",
    layout="wide"
)

run_domain_learning("Video Domain", "video")
```

Then run:
```bash
streamlit run video_domain_learning.py
```

### Option 3: Multiple Domain Learning Pages

```python
# For payment domain
from src.ui.domain_learning_page import run_domain_learning

if page == "💳 Payment Domain Learning":
    run_domain_learning("Payment Domain", "payments")

# For auth domain
elif page == "🔐 Auth Domain Learning":
    run_domain_learning("Authentication Domain", "auth")

# For video domain
elif page == "🎬 Video Domain Learning":
    run_domain_learning("Video Domain", "video")
```

---

## How It Works

### 1. Upload Documents via KB Manager
```
User action: Upload video_fundamentals.pdf
   ├─ Category: "Fundamentals"
   ├─ Component: "video"
   ├─ Source: "official_docs"
   └─ Size: 2.5 MB
```

### 2. Documents Auto-Appear in Learning Page
```
Learning page automatically shows:
   ✅ In "📚 Learning Path" (if category matches beginner/intermediate/advanced)
   ✅ In "⚡ Quick Reference" 
   ✅ In "🗂️ Browse Topics" (under Fundamentals category)
   ✅ Counted in "📊 Statistics"
   ✅ Searchable in "🔍 Search"
   ✅ Listed in "🎯 Learning Modules"
```

### 3. User Navigates Learning Page
```
User clicks tabs to:
   📚 Follow structured learning path
   ⚡ See quick reference cards
   🗂️ Browse topics by category
   🔍 Search for specific concepts
   📊 View statistics & progress
   🎯 See organized modules
```

---

## Code Examples

### Example 1: Basic Usage

```python
from src.ui.domain_learning_page import run_domain_learning

# Run video domain learning page
run_domain_learning("Video Domain", "video")
```

### Example 2: Custom Domain

```python
from src.ui.domain_learning_page import create_domain_learning

# Create custom learning page
learning = create_domain_learning("Payment Systems", "payments")
learning.render_main()
```

### Example 3: Programmatic Access

```python
from src.ui.domain_learning_page import DomainKnowledgeLearning

# Get domain topics
learning = DomainKnowledgeLearning("Video Domain", "video")
topics = learning.get_domain_topics()

# Output:
# {
#   "Fundamentals": ["What is Video?", "Frame Rates"],
#   "Codecs": ["H.264 Basics", "VP9 Guide"],
#   "Streaming": ["HLS Protocol", "DASH"]
# }
```

### Example 4: Use in Test Generation

```python
from src.ui.domain_learning_page import DomainKnowledgeLearning
from src.core.kb_manager_visual import create_kb_manager

# Get domain knowledge
learning = DomainKnowledgeLearning("Video Domain", "video")
kb_manager = create_kb_manager()

# Get all video domain docs
items = kb_manager.get_items_by_component("video")

# Build context for test generation
context = f"""
Domain: Video Encoding
Available Knowledge:
"""

for item in items:
    context += f"\n- {item.name} ({item.category})"

# Use in test generation...
```

---

## Features

### 📚 Learning Organization
- ✅ Suggested learning paths (Beginner → Advanced)
- ✅ Documents grouped by category
- ✅ Structured modules
- ✅ Quick reference cards

### 🔍 Discovery
- ✅ Browse by category
- ✅ Full-text search
- ✅ Statistics view
- ✅ Document previews

### 📊 Insights
- ✅ Total documents count
- ✅ Storage size
- ✅ Category breakdown
- ✅ Category charts

### 🎯 Organization
- ✅ Auto-grouped by category
- ✅ Component filtering
- ✅ Source tracking
- ✅ Size metrics

---

## For Video Domain Example

### Typical Structure
```
🎓 Video Domain Learning Center

📚 Learning Paths:
  🟢 Beginner
     • Overview of Video Technology
     • Basic Concepts
     • Video Fundamentals
  
  🟡 Intermediate
     • Codec Architecture
     • Streaming Protocols
     • Quality Metrics
  
  🔴 Advanced
     • Performance Optimization
     • Advanced Encoding
     • Hardware Acceleration

📊 17 documents available
   🏷️ 5 categories
   💾 42.5 MB total
```

### Sample Documents to Upload
```
Fundamentals (Category):
  • What is Video? (2 MB)
  • Frame Rates & Resolution (1.5 MB)
  • Color Spaces & Gamma (0.8 MB)

Codecs (Category):
  • H.264 Codec Overview (3 MB)
  • VP9 vs H.264 Comparison (2.5 MB)
  • HEVC/H.265 Guide (3.2 MB)
  • Audio Codec Basics (1 MB)

Streaming (Category):
  • HLS Protocol Guide (2.1 MB)
  • DASH Streaming (2.8 MB)
  • Adaptive Bitrate (ABR) (1.5 MB)

Performance (Category):
  • Encoding Optimization (2.2 MB)
  • Quality Metrics (1.8 MB)
  • Troubleshooting Guide (1.5 MB)
```

---

## Integration Points

### With KB Manager
```
User uploads docs via KB Manager
   ↓
Documents stored with component="video"
   ↓
Learning page automatically shows them
```

### With Test Generation
```
Get domain knowledge from learning page
   ↓
Use as context for test generation
   ↓
Generate tests based on domain concepts
```

### With Assistant
```
User asks domain questions
   ↓
Search documents from learning page
   ↓
Include in assistant context
   ↓
Answer with domain knowledge
```

---

## Workflow Example

### Step 1: Upload Video Knowledge Documents
```python
from src.core.kb_manager_visual import create_kb_manager

manager = create_kb_manager()

# Upload fundamentals
manager.upload_document(
    "video_fundamentals.pdf",
    category="Fundamentals",
    component="video",
    source="official_docs"
)

# Upload codecs
manager.upload_document(
    "h264_guide.pdf",
    category="Codecs",
    component="video",
    source="technical_docs"
)

# Upload streaming
manager.upload_document(
    "hls_protocol.pdf",
    category="Streaming",
    component="video",
    source="implementation_guide"
)
```

### Step 2: Open Learning Page
```python
from src.ui.domain_learning_page import run_domain_learning

run_domain_learning("Video Domain", "video")
```

### Step 3: Explore Knowledge
- Go to "📚 Learning Path" - see suggested learning order
- Go to "⚡ Quick Reference" - see highlights
- Go to "🗂️ Browse Topics" - explore by category
- Go to "🔍 Search" - search for concepts
- Go to "📊 Statistics" - see what's available
- Go to "🎯 Modules" - see organized modules

### Step 4: Use in Test Generation
```python
# Get context for tests
from src.ui.domain_learning_page import DomainKnowledgeLearning

learning = DomainKnowledgeLearning("Video Domain", "video")
items = learning.kb_manager.get_items_by_component("video")

# Build context
context = "\n".join([item.name for item in items])

# Use in test generation...
```

---

## File Structure

```
Your App (app.py or ui.py)
  ├─ Tab 1: Home
  ├─ Tab 2: Test Generation
  ├─ Tab 3: Assistant
  ├─ Tab 4: 📚 KB Manager (upload docs)
  └─ Tab 5: 🎓 Domain Learning (learn domain)
             │
             └─ Uses KB Manager documents
                ├─ Component: "video" (or "payments", "auth", etc.)
                ├─ Auto-organizes by category
                └─ Provides 6 learning views
```

---

## Key Differences: Learning Page vs Search

| Feature | Search (Domain KB) | Learning (This Page) |
|---------|-------------------|---------------------|
| **Purpose** | Find specific info | Learn systematically |
| **Organization** | Vector search | Category-based |
| **Interface** | Query box | Multiple views |
| **Path** | Keyword-based | Suggested learning path |
| **Use Case** | "Find how X works" | "Learn about video" |

---

## Quick Start

1. **Add to app:**
   ```python
   from src.ui.domain_learning_page import run_domain_learning
   
   if page == "🎓 Domain Learning":
       run_domain_learning("Video Domain", "video")
   ```

2. **Upload documents via KB Manager:**
   - Upload PDFs/Markdown with component="video"
   - Organize by category (Fundamentals, Codecs, etc.)

3. **Open Learning Page:**
   - Click tab to view learning interface
   - Explore using 6 different views

4. **Use in tests/generation:**
   - Reference domain knowledge
   - Use as context for generation

---

## Summary

**Domain Knowledge Learning Page** is a visual, educational interface that:

✅ Teaches domain concepts (e.g., video technology)  
✅ Organizes documents by category  
✅ Provides 6 different learning views  
✅ Integrates with KB Manager  
✅ Supports multiple domains  
✅ Fully searchable  
✅ Beautiful UI  

**Perfect for:**
- 🎬 Video domain (codecs, streaming, encoding)
- 💳 Payment systems (protocols, security)
- 🔐 Authentication (OAuth, JWT, security)
- 📧 Email systems (SMTP, MIME, etc.)
- 🌐 Any technical domain!

---

**Ready to use - just integrate and start uploading domain knowledge!** 🚀
