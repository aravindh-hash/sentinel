# 🏗️ Complete System Architecture & Data Flow

**Purpose:** Technical reference for understanding how Sentinel works end-to-end  
**Audience:** Engineers, architects, tech leads

---

## Table of Contents

1. [System Components](#system-components)
2. [Data Flow (Happy Path)](#data-flow-happy-path)
3. [Key Subsystems](#key-subsystems)
4. [Error Handling & Resilience](#error-handling--resilience)
5. [Performance Characteristics](#performance-characteristics)

---

## System Components

### **Component Map**

```
┌─────────────────────────────────────────────────────────────────┐
│                     Sentinel QA Copilot                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────────┐                                           │
│  │  Streamlit UI    │  ← User interaction layer                │
│  │  (ui.py)         │  ├─ Chat interface                       │
│  │                  │  ├─ Mode selection (General/Bugs)        │
│  │  ┌────────────┐  │  ├─ KB upload                            │
│  │  │ Dark theme │  │  ├─ Settings panel                       │
│  │  └────────────┘  │  └─ Real-time loader spinners            │
│  └────────┬─────────┘                                           │
│           │                                                     │
│           ↓                                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │       assistant_core.py                                  │  │
│  │  (Deterministic Logic + LLM Orchestration)               │  │
│  │                                                          │  │
│  │  ┌───────────────────────────────────────────────────┐  │  │
│  │  │ Query Auto-Correction                             │  │  │
│  │  │ • typo_map: priroity → priority, assined → assigned │  │  │
│  │  │ • Applies BEFORE parsing                           │  │  │
│  │  └───────────────────────────────────────────────────┘  │  │
│  │                                                          │  │
│  │  ┌───────────────────────────────────────────────────┐  │  │
│  │  │ Fast Answer Path (Conservative)                   │  │  │
│  │  │ • only_simple_counts=True                         │  │  │
│  │  │ • ONLY answers basic "how many" queries           │  │  │
│  │  │ • Everything else → LLM                           │  │  │
│  │  │ • 20+ patterns disabled (list, group, trends)    │  │  │
│  │  └───────────────────────────────────────────────────┘  │  │
│  │                                                          │  │
│  │  ┌───────────────────────────────────────────────────┐  │  │
│  │  │ Filter Extraction                                 │  │  │
│  │  │ • extract_requested_priorities()                  │  │  │
│  │  │ • extract_requested_assignees()                   │  │  │
│  │  │ • extract_requested_sprints()                     │  │  │
│  │  │ • extract_requested_components()                  │  │  │
│  │  │ • extract_requested_labels()                      │  │  │
│  │  │ • Fuzzy matching on all (threshold=0.75)         │  │  │
│  │  └───────────────────────────────────────────────────┘  │  │
│  │                                                          │  │
│  │  ┌───────────────────────────────────────────────────┐  │  │
│  │  │ Context Inference                                 │  │  │
│  │  │ • _infer_followup_status_from_context()           │  │  │
│  │  │ • Inherits "open/closed/fixed" from prior turns   │  │  │
│  │  │ • Enables: "List them" → knows prior intent       │  │  │
│  │  └───────────────────────────────────────────────────┘  │  │
│  │                                                          │  │
│  │  ┌───────────────────────────────────────────────────┐  │  │
│  │  │ Bug Filtering Pipeline                            │  │  │
│  │  │ input: bugs, question, root_ticket               │  │  │
│  │  │ 1. Apply sprint filter                            │  │  │
│  │  │ 2. Apply label filter                             │  │  │
│  │  │ 3. Apply priority filter (+ fallback expansion)  │  │  │
│  │  │ 4. Apply assignee filter                          │  │  │
│  │  │ 5. Apply component filter                         │  │  │
│  │  │ 6. Topic filter (LLM-based narrowing)            │  │  │
│  │  │ output: filtered_bugs                             │  │  │
│  │  └───────────────────────────────────────────────────┘  │  │
│  │                                                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│           │                                                     │
│           ↓                                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │       jira_client.py (Bug Data Fetcher)                 │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Search Phase                                     │   │  │
│  │  │ • POST /rest/api/3/search/jql (with retry)       │   │  │
│  │  │ • Fallback: GET /rest/api/3/search if 410 Gone   │   │  │
│  │  │ • Max results: 100-1000                          │   │  │
│  │  │ • TTL cache: 120 seconds (in-memory)             │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Deep Fetch Phase (Parallel)                      │   │  │
│  │  │ • Extract link issues (subtasks, epics)          │   │  │
│  │  │ • ThreadPoolExecutor: 4-6 workers                │   │  │
│  │  │ • Per-item error isolation                       │   │  │
│  │  │ • _enrich_subtask_with_comments()                │   │  │
│  │  │ • _enrich_linked_issue_with_comments()           │   │  │
│  │  │ • _enrich_epic_child_details()                   │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Retry & Resilience                               │   │  │
│  │  │ • tenacity: exponential backoff                   │   │  │
│  │  │ • Retries: 3 attempts per endpoint                │   │  │
│  │  │ • Timeout: 30 seconds per request                 │   │  │
│  │  │ • Circuit breaker: avoid cascading failures       │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│           │                                                     │
│           ↓                                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │       knowledge_base.py (Vector Search)                 │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Embedding Pipeline                               │   │  │
│  │  │ • sentence-transformers (nomic-embed-text)        │   │  │
│  │  │ • Embedding dim: 768                              │   │  │
│  │  │ • Caches embeddings in LanceDB                    │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ LanceDB (Vector Index)                            │   │  │
│  │  │ • Location: knowledge_base/kb_index.db           │   │  │
│  │  │ • Tables: documents, embeddings                   │   │  │
│  │  │ • Similarity search: cosine distance              │   │  │
│  │  │ • Returns: top K results (relevance score)        │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Document Upload Pipeline                         │   │  │
│  │  │ • file_loader.py: extract text from PDFs/DOCX    │   │  │
│  │  │ • Chunk size: 500 chars, overlap: 100 chars       │   │  │
│  │  │ • Store in LanceDB with metadata                  │   │  │
│  │  │ • Persist to disk (uploaded/ folder)              │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│           │                                                     │
│           ↓                                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │       ollama_client.py (LLM Interface)                  │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Health Check                                     │   │  │
│  │  │ • GET http://localhost:11434/api/tags            │   │  │
│  │  │ • Ensures Ollama is running before queries       │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ call_llm() - Non-streaming                       │   │  │
│  │  │ • POST /api/generate                             │   │  │
│  │  │ • Model: qwen2.5:7b-instruct-q4_K_M              │   │  │
│  │  │ • Temperature: 0.2 (deterministic)               │   │  │
│  │  │ • Timeout: 300 seconds                           │   │  │
│  │  │ • Returns: complete response                     │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ call_llm_stream() - Streaming                    │   │  │
│  │  │ • POST /api/generate (stream=true)               │   │  │
│  │  │ • Returns tokens as they're generated             │   │  │
│  │  │ • Used for real-time UI updates                  │   │  │
│  │  │ • Streamlit displays as: "response ▌" (live)    │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Prompt Engineering                               │   │  │
│  │  │ • System role: "Sentinel Analyst, QA expert"     │   │  │
│  │  │ • Context: full bug dataset + KB + conversation  │   │  │
│  │  │ • Instructions: explicit synthesis modes         │   │  │
│  │  │ • Safety guard: prevent contradictory answers    │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│           │                                                     │
│           ↓                                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │       exporter.py (Output Generation)                   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Export Formats                                   │   │  │
│  │  │ • Markdown (.md) - stored in generated/          │   │  │
│  │  │ • DOCX (.docx) - formatted for Word              │   │  │
│  │  │ • HTML (future)                                  │   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  │  ┌──────────────────────────────────────────────────┐   │  │
│  │  │ Test Case Parsing                                │   │  │
│  │  │ • Extract structured test cases from LLM output  │   │  │
│  │  │ • Format: numbered, indented, with preconditions│   │  │
│  │  └──────────────────────────────────────────────────┘   │  │
│  │                                                          │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

External Integrations:
├─ JIRA Cloud (REST API v3)
├─ Google Sheets (gspread OAuth)
├─ Ollama (local instance)
└─ Local file system (uploads/, knowledge_base/, generated/)
```

---

## Data Flow (Happy Path)

### **Scenario: "List high-priority bugs in Sprint 24 with assignee details"**

```
1. USER INPUT
   ↓
   Question: "List high-priority bugs in Sprint 24 with assignee details"
   Mode: Bugs
   Bug Scope: VT-2216 (cached from prior load)

2. AUTO-CORRECTION (assistant_core.py)
   ↓
   Applied typo corrections: none (question is clean)
   Corrected question: "List high-priority bugs in Sprint 24 with assignee details"

3. FAST-ANSWER CHECK
   ↓
   is_basic_count_query = (
     regex matches "how many/count/total"? NO
     has reasoning keywords? YES ("details" = synthesis)
   )
   Result: SKIP fast-answer → route to LLM

4. FILTER EXTRACTION (assistant_core.py)
   ↓
   extract_requested_priorities("...high-priority...")
   → ["High"] (or fallback to ["Highest", "Major", "Critical"])
   
   extract_requested_sprints("...Sprint 24...")
   → ["24"] (fuzzy match against available sprints)
   
   extract_requested_assignees("...assignee details...")
   → [] (no specific assignee mentioned)
   
   include_details = True (because "details" keyword detected)

5. BUG FILTERING (assistant_core.py)
   ↓
   Start: all bugs in scope (from cache or fresh JIRA fetch)
   Apply filters in order:
   1. Sprint filter → only bugs in Sprint 24
   2. Label filter → n/a
   3. Priority filter → only "High" priority (with fallback if 0 results)
   4. Assignee filter → n/a
   5. Component filter → n/a
   Result: filtered_bugs = [BUG-123, BUG-456, BUG-789, ...]

6. BUILD CANDIDATE SET
   ↓
   include_details = True → use 60-row limit (full bug info)
   include_details = False → use 35-row limit (summary only)
   
   build_bug_rows_for_prompt(filtered_bugs, include_details=True)
   → [
       "BUG-123 | High | Sprint 24 | Assignee: Alice | Auth login flow crash...",
       "BUG-456 | High | Sprint 24 | Assignee: Bob | Payment API timeout...",
       ...
     ]

7. KNOWLEDGE BASE SEARCH
   ↓
   question_requests_kb_context("...high-priority...Sprint 24...")
   → True (asks for context around bugs)
   
   _search_knowledge_context("list high-priority bugs sprint 24")
   1. Embed question using sentence-transformers
   2. Search LanceDB for similar docs
   3. Fallback to broader search if no results
   4. Return top 3-8 relevant excerpts
   
   KB Context:
   [
     "Source: architecture.md | Category: System Design | Content: Our prioritization...",
     "Source: test_strategy.md | Category: QA Process | Content: High-priority tests...",
   ]

8. BUILD LLM PROMPT
   ↓
   prompt = f"""
   You are Sentinel Analyst, a QA expert...
   
   YOU HAVE FULL CONTEXT:
   - Bug dataset (sample below)
   - KB excerpts (for root-cause insight)
   - Recent conversation history
   
   User question:
   {question}
   
   Bug dataset:
   {bug_rows_text}  ← All 3 bugs with full details
   
   KB context:
   {kb_context_full}  ← Architecture + test strategy docs
   """

9. LLM INFERENCE (ollama_client.py)
   ↓
   POST http://localhost:11434/api/generate
   {
     "model": "qwen2.5:7b-instruct-q4_K_M",
     "prompt": <full_prompt>,
     "temperature": 0.2,
     "stream": true
   }
   
   Response (streaming):
   "Here are the high-priority bugs in Sprint 24:\n
    1. **[BUG-123](http://jira/browse/BUG-123)** - Auth login crash\n
       - Assignee: Alice\n
       - Status: In Progress\n
       - Root cause: Token validation missing (see architecture.md line 45)\n
    ..."

10. STREAM TO UI (ui.py)
    ↓
    For each token from LLM:
    ├─ Append to response buffer
    ├─ Update Streamlit markdown area (real-time)
    └─ Display: "response_so_far ▌" (animated cursor)

11. CACHE & STORE (session_state)
    ↓
    cache_key = (context_signature, normalized_question)
    session_state.assistant_answer_cache[cache_key] = full_response
    
    Next question using same scope/context?
    → Return from cache instantly (<10ms)

12. FINAL OUTPUT
    ↓
    Chat history updated:
    User: "List high-priority bugs in Sprint 24 with assignee details"
    Assistant: (formatted response with links + KB citations)
    
    Optional: export_md() or export_docx()
```

---

## Key Subsystems

### **1. Query Parsing & Auto-Correction**

```python
# auto_correct_query (assistant_core.py)
typo_map = {
    r'\bpriroity\b': 'priority',
    r'\bassined\b': 'assigned',
    r'\bcomponet\b': 'component',
    # ...more typo patterns
}

# Applied BEFORE parsing filters
corrected_q = auto_correct_query(question)  # "priroity" → "priority"
priorities = extract_requested_priorities(corrected_q)  # Now finds "priority"
```

### **2. Multi-turn Context Inference**

```python
# _infer_followup_status_from_context (assistant_core.py)

Turn 1:
Q: "How many open bugs?"
A: (system identifies "open" status in answer)

Turn 2:
Q: "Out of which, how many are high priority?"
A: (system infers prior context had "open" bugs)
   → Applies "open" filter automatically
   → Returns count of "open AND high-priority" bugs
```

### **3. Fuzzy Priority Matching with Fallback**

```python
# extract_requested_priorities + fallback logic

User asks: "high priority bugs"
1. Search for exact "High" priority
   → If found: return those bugs
   → If NOT found (0 results): try fallback

2. Fallback set: ["Highest", "Major", "Critical", "Blocker", "P1"]
   (because user asked for HIGH priority, JIRA may store as Highest/Major)

3. Return bugs matching fallback set
```

### **4. Parallel JIRA Fetching with Error Isolation**

```python
# _parallel_collect (jira_client.py)

def _parallel_collect(items, worker_fn, max_workers=4):
    results = []
    errors = {}
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(worker_fn, item): item 
            for item in items
        }
        
        for future in as_completed(futures):
            try:
                result = future.result()
                results.append(result)
            except Exception as e:
                item = futures[future]
                errors[item] = str(e)  # Isolate, don't crash
    
    return results, errors  # Return successes + document failures
```

### **5. KB Search Fallback Strategy**

```python
# _search_knowledge_context (ui.py)

def search_kb(question, root_ticket):
    # Try 1: Scoped search (with component preference)
    results = kb.search_domain(query, limit=8, component=preferred_component)
    if results:
        return results
    
    # Try 2: Broader search (no component filter)
    results = kb.search_domain(query, limit=8)
    if results:
        return results
    
    # Try 3: Just the question (last resort)
    results = kb.search_domain(question, limit=6)
    return results if results else []
```

---

## Error Handling & Resilience

### **JIRA API Errors**

| Error | Handler | Result |
|-------|---------|--------|
| **410 Gone** | Retry with fallback endpoint | Auto-switch to v3 search |
| **401 Unauthorized** | Suggest re-auth | Display: "JIRA credentials invalid" |
| **429 Rate Limit** | Exponential backoff (tenacity) | Retry up to 3 times |
| **Timeout (>30s)** | Move to background thread | Show: "Still fetching..." |
| **Network error** | Use cached data if available | Fall back to last 120s cache |

### **Ollama Errors**

| Error | Handler | Result |
|-------|---------|--------|
| **Connection refused** | check_ollama_health() | Ask user to start Ollama |
| **Timeout (>300s)** | Kill request, return error | User can retry |
| **Out of memory** | Log error, suggest model size | Suggest lighter model (3B) |
| **Invalid prompt** | Catch OllamaError | Return: "LLM error: {error}" |

### **UI-Level Resilience**

```python
# ui.py async patterns

def _handle_assistant_send(question):
    """Queue assistant prompt for in-panel streaming."""
    
    # Check for pending work
    if st.session_state.get('assistant_stream_pending'):
        return  # Don't queue duplicates
    
    # Queue background work
    st.session_state.assistant_stream_pending = {
        'question': question,
        'mode': mode,
        ...
    }
    st.rerun()  # Trigger fetch

def _poll_assistant_answer():
    """Move completed background assistant answers into chat."""
    future = st.session_state.get('assistant_answer_future')
    
    if not future:
        return
    
    if future.done():
        try:
            answer = future.result()  # Get result or exception
            
            # Verify context hasn't changed
            current_sig = assistant_context_signature(...)
            pending_sig = st.session_state.get('assistant_answer_pending_context_signature')
            
            if pending_sig == current_sig:  # Only accept if context matches
                _append_assistant_message('assistant', answer)
        except Exception as exc:
            _append_assistant_message('assistant', f'Analysis failed: {exc}')
        finally:
            st.session_state.assistant_answer_future = None  # Clean up
```

---

## Performance Characteristics

### **Typical Response Times**

| Query Type | Data Source | Time | Bottleneck |
|-----------|-------------|------|-----------|
| **Basic count** | In-memory cache | <100ms | Streamlit render |
| **Count (uncached)** | JIRA API | 500ms-1s | JIRA search |
| **List (simple)** | JIRA + LLM | 1-2s | LLM generation |
| **Analysis (complex)** | JIRA + KB + LLM | 3-5s | KB search + LLM reasoning |
| **Deep analysis** | JIRA deep-fetch + KB + LLM | 5-10s | Parallel JIRA fetch |

### **Concurrency Model**

```
Streamlit UI (single-threaded, reactive)
  ├─ User input
  ├─ Queue background work
  └─ Poll for results on each rerun

Background Executors:
├─ _BUG_SCOPE_EXECUTOR (2 workers)
│  └─ Fetch bug scope data in parallel
└─ _ASSISTANT_ANSWER_EXECUTOR (2 workers)
   └─ Generate LLM responses in parallel

JIRA Deep-Fetch:
├─ ThreadPoolExecutor (4-6 workers)
├─ Fetches subtasks, linked issues, comments
└─ Per-item error isolation
```

### **Memory Usage**

| Component | Size | Notes |
|-----------|------|-------|
| **Streamlit app** | 200-300 MB | Python interpreter + deps |
| **LLM (Qwen 2.5 7B quantized)** | 4-5 GB | GPU VRAM when active |
| **Sentence Transformers** | 500-700 MB | Embedding model in RAM |
| **LanceDB (in-memory)** | 100-500 MB | Vector index depends on KB size |
| **Chat history (session)** | 5-50 MB | Per user, ~100 messages |
| **JIRA cache (120s TTL)** | 50-200 MB | Depends on bug dataset size |

### **Scaling Characteristics**

| Factor | Impact | Mitigation |
|--------|--------|-----------|
| **More bugs** | Linear search time | Add pagination, limit result set |
| **Larger KB** | Vector search slower | Use better embeddings, add indexing |
| **Concurrent users** | One at a time (Streamlit default) | Migrate to FastAPI for multi-user |
| **Complex queries** | LLM takes longer | Model switching, timeout handling |

---

## API Contracts

### **JIRA API v3 Endpoints Used**

```
GET  /rest/api/3/search/jql  (Search issues)
GET  /rest/api/3/issue/{key}  (Fetch single issue)
GET  /rest/api/3/issue/{key}/comments  (Fetch comments)
POST /rest/api/3/search  (Search with complex JQL)
```

### **Ollama API Endpoints Used**

```
GET  /api/tags  (Health check, list models)
POST /api/generate  (Generate text completion)
GET  /api/embed  (Generate embeddings)
```

### **Google Sheets API (if enabled)**

```
sheets.spreadsheets().values().append()  (Write test results)
sheets.spreadsheets().values().update()  (Update cells)
```

---

## Configuration & Deployment

### **Environment Variables**

```bash
# .env
JIRA_EMAIL=user@company.com
JIRA_TOKEN=xxx
JIRA_BASE_URL=https://company.atlassian.net

OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b-instruct-q4_K_M
OLLAMA_EMBED_MODEL=nomic-embed-text
OLLAMA_TEMPERATURE=0.2
OLLAMA_TIMEOUT=300

GOOGLE_SERVICE_ACCOUNT_JSON={}  # Or path to file

# Optional: disable features
DISABLE_KB=false
DISABLE_EXPORT=false
DEBUG=false
```

### **Startup Sequence**

```
1. Load environment variables (.env)
2. Validate config (JIRA credentials, Ollama health)
3. Initialize Streamlit session state
4. Load KB (LanceDB, embeddings)
5. Initialize background thread executors
6. Render UI
7. Wait for user input
```

---

## Monitoring & Observability

### **Key Metrics to Track**

```
Application Metrics:
├─ Query response time (p50, p99)
├─ Cache hit rate (%)
├─ LLM inference latency
├─ JIRA API latency
├─ KB search latency
├─ Error rate (%)
├─ Uptime (%)
└─ User sessions (count)

Resource Metrics:
├─ CPU usage (%)
├─ Memory usage (%)
├─ GPU memory (if applicable)
├─ Disk I/O (IOPS, throughput)
├─ Network I/O (in/out)
└─ File descriptor count

Business Metrics:
├─ Questions asked (count)
├─ Cache utilization (%)
├─ KB searches performed
├─ Export requests (count)
└─ User satisfaction (optional survey)
```

### **Logging Strategy**

```python
from loguru import logger

logger.info("User asked: {question}", question=q)
logger.debug("Filtered bugs: {count}", count=len(filtered))
logger.warning("JIRA slow: {latency}ms", latency=elapsed_ms)
logger.error("LLM failed: {error}", error=exc)
```

---

**Document Version:** 1.0  
**Last Updated:** June 2026  
**Next Review:** September 2026
