# Quick Reference Guide

## 📚 Knowledge Base Manager (NEW!)

```python
# Import manager
from src.core.kb_manager_visual import create_kb_manager

# Create instance
manager = create_kb_manager()

# Upload a file
success, result = manager.upload_document(
    file_path="docs/guide.pdf",
    category="API",
    component="auth",
    source="docs"
)

# Search items
items = manager.search_items("authentication", component="auth")

# Get statistics
stats = manager.get_stats()
print(f"Total items: {stats.total_items}")
print(f"Storage: {stats.total_size_mb} MB")

# Validate all
result = manager.validate_all_items()

# Health check
report = manager.get_health_report()

# For Streamlit UI:
from src.ui.kb_visual_ui import KBVisualUI
ui = KBVisualUI()
ui.render_main()
```

---

## Module Import Cheat Sheet

```python
# Knowledge Base Manager
from src.core.kb_manager_visual import create_kb_manager
from src.ui.kb_visual_ui import KBVisualUI, run_kb_ui

# Domain KB Connector (NEW!)
from src.core.domain_kb_connector import create_domain_connector
from src.ui.integrated_kb_ui import IntegratedKBUI, run_integrated_kb_ui

# Configuration
from src.core.config_aws import get_config, Environment, StorageBackend

# Storage
from src.core.storage_backend import get_storage_backend, StorageBackendError

# Error Handling
from src.core.error_handling import (
    retry_with_backoff,
    CircuitBreaker,
    get_health_monitor,
    SentinelException,
)

# Async Jobs
from src.core.async_jobs import get_job_queue, JobStatus

# Validation
from src.core.validation import Validator, DataSanitizer

# UX
from src.core.ux_helpers import (
    ErrorMessages,
    BatchOperationUI,
    StatusIndicators,
    ProgressTracker,
)
```

---

## Common Tasks

### Task 1: Upload a Document Safely

```python
from src.core.validation import UploadValidation, DataSanitizer
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend
from src.core.error_handling import retry_with_backoff

def upload_doc(file_path, category, component, source):
    # Validate
    valid, errors, warnings = UploadValidation.validate_upload_request(
        file_path, category, component, source
    )
    if not valid:
        return {"error": errors[0]}
    
    # Get storage
    config = get_config()
    storage = get_storage_backend(config.kb_config)
    
    # Check health
    healthy, msg = storage.health_check()
    if not healthy:
        return {"error": msg}
    
    # Upload with retry
    @retry_with_backoff(max_attempts=3)
    def do_upload():
        with open(file_path, 'rb') as f:
            content = f.read()
        text = DataSanitizer.sanitize_for_storage(
            content.decode('utf-8', errors='ignore')
        )
        return storage.put(f"{component}/{source}", text.encode())
    
    try:
        result = do_upload()
        return {"success": True, "key": result.key, "size": result.size_bytes}
    except Exception as e:
        return {"error": str(e)}
```

### Task 2: Submit a Large Job in Background

```python
from src.core.async_jobs import get_job_queue

def submit_batch_processing(file_list, team):
    def process_files(files, team, progress_callback=None):
        results = []
        for i, f in enumerate(files):
            if progress_callback:
                progress_callback({
                    "current": i + 1,
                    "total": len(files),
                    "message": f"Processing {f}"
                })
            # Do work
            results.append({"file": f, "processed": True})
        return results
    
    queue = get_job_queue()
    job_id = queue.submit(process_files, file_list, team, max_retries=2)
    return job_id

# Later, check result
queue = get_job_queue()
result = queue.get_result(job_id)
if result and result.status.value == "completed":
    print(result.result_data)
```

### Task 3: Show Progress to User (Streamlit)

```python
from src.core.ux_helpers import BatchOperationUI

def upload_multiple_documents_ui(documents):
    ui = BatchOperationUI("Uploading Documents", total_items=len(documents))
    
    for i, doc in enumerate(documents):
        try:
            # Upload document
            storage.put(doc.key, doc.content)
            ui.process_item(i, doc.name, success=True)
        except Exception as e:
            ui.process_item(i, doc.name, success=False, error_msg=str(e))
        
        # Show progress in Streamlit
        msg = ui.get_current_ux_message()
        st.progress(msg.progress_percent / 100)
        st.write(msg.message)
    
    # Final result
    summary = ui.finalize()
    final_msg = ui.get_final_ux_message()
    
    if final_msg.status.value == "success":
        st.success(final_msg.message)
    else:
        st.warning(final_msg.message)
    
    return summary.to_dict()
```

### Task 4: Search with Error Handling

```python
from src.core.error_handling import retry_with_backoff, SentinelException

@retry_with_backoff(max_attempts=3, retryable_exceptions=(SentinelException,))
def search_knowledge_base(query, limit=5, component=None):
    kb = KnowledgeBase()
    return kb.search_domain(query, limit=limit, component=component)

try:
    results = search_knowledge_base("how to authenticate", component="auth")
    return {"results": results, "count": len(results)}
except SentinelException as e:
    return {
        "error": e.context.user_message,
        "recoverable": e.context.recoverable
    }
```

### Task 5: Validate User Input

```python
from src.core.validation import Validator, DataSanitizer

def process_user_input(user_file, metadata):
    # Check file
    file_result = Validator.validate_file(user_file)
    if not file_result.valid:
        return {"error": file_result.errors[0]}
    
    # Check metadata
    meta_result = Validator.validate_metadata(
        category=metadata.get("category"),
        component=metadata.get("component"),
        source=metadata.get("source"),
    )
    if not meta_result.valid:
        return {"error": meta_result.errors[0]}
    
    # Sanitize
    with open(user_file, 'r') as f:
        content = f.read()
    clean_content = DataSanitizer.sanitize_for_storage(content)
    
    return {"clean_content": clean_content, "valid": True}
```

### Task 6: Check System Health

```python
from src.core.error_handling import get_health_monitor
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend

def check_system_health():
    monitor = get_health_monitor()
    
    # Run checks
    results = monitor.run_checks()
    
    # Get status
    status = monitor.get_status()
    
    if not monitor.is_healthy():
        unhealthy = monitor.get_unhealthy_checks()
        return {
            "healthy": False,
            "issues": [
                {"component": c.name, "message": c.message}
                for c in unhealthy
            ]
        }
    
    return {"healthy": True, "all_systems_nominal": True}
```

### Task 7: Graceful Error Messages

```python
from src.core.ux_helpers import ErrorMessages

def handle_storage_error(error_key, details=""):
    msg = ErrorMessages.get_friendly_message("storage", error_key, details)
    return msg

# Usage
err = handle_storage_error("s3_access_denied", "Check IAM policy")
print(err)  # "Cannot access S3 storage. Check AWS credentials..."
```

### Task 8: Circuit Breaker Pattern

```python
from src.core.error_handling import CircuitBreaker

breaker = CircuitBreaker("api_service", failure_threshold=5)

def call_external_api():
    try:
        result = breaker.call(external_api_function)
        return result
    except RuntimeError as e:
        # Circuit is open, service unavailable
        return {"error": "Service temporarily unavailable"}

# Check status
print(breaker.get_status())  # {"status": "open", ...}
```

### Task 9: Knowledge Base Manager - Upload & Search

```python
from src.core.kb_manager_visual import create_kb_manager

# Create manager
manager = create_kb_manager()

# Upload batch of documents
files = [
    ("docs/auth.pdf", "API", "auth", "official"),
    ("docs/errors.md", "API", "errors", "official"),
]

result = manager.upload_batch(files)
print(f"Uploaded: {result.items_successful}/{result.items_processed}")

# Search items
items = manager.search_items("authentication", component="auth")
for item in items:
    print(f"✅ {item.name} ({item.size_bytes / 1024:.1f} KB)")

# Get statistics
stats = manager.get_stats()
print(f"📊 Total: {stats.total_items}, Storage: {stats.total_size_mb:.1f} MB")
```

### Task 10: Knowledge Base Manager - Validation & Health

```python
from src.core.kb_manager_visual import create_kb_manager

manager = create_kb_manager()

# Validate all items
result = manager.validate_all_items()
if result.status == "success":
    print(f"✅ All {result.items_successful} items valid!")

# Sync with storage
result = manager.sync_with_storage()
print(f"Verified: {result.items_successful} items")

# Get health report
report = manager.get_health_report()
print(f"Status: {report['overall_status']}")

for check_name, check_result in report['system_checks'].items():
    print(f"{check_result['status']} {check_name}")
```

### Task 11: Knowledge Base Manager - Streamlit UI

```python
import streamlit as st
from src.ui.kb_visual_ui import KBVisualUI

st.set_page_config(page_title="KB Manager", layout="wide")

# Create UI
ui = KBVisualUI()

# Render main dashboard
ui.render_main()

# Or render specific sections:
# ui.render_header()
# ui.render_upload_section()
# ui.render_browse_section()
# ui.render_management_section()
# ui.render_analytics_section()
```

### Task 12: Domain KB - Sync & Search (NEW!)

```python
from src.core.domain_kb_connector import create_domain_connector

# Create connector
connector = create_domain_connector()

# Check sync status
status = connector.get_sync_status()
print(f"Synced: {status['synced_to_domain_kb']}/{status['kb_manager_items']}")

# Sync all items to Domain KB
result = connector.sync_all_to_domain_kb()
print(f"✅ {result['synced']} items synced")

# Search domain KB
results = connector.search_domain_kb("user authentication")
for result in results:
    print(f"📄 {result['source']} ({result['similarity']:.1%})")

# Get docs by component
auth_docs = connector.get_component_docs("auth")
print(f"Found {len(auth_docs)} auth docs")

# Render integrated UI in Streamlit
from src.ui.integrated_kb_ui import run_integrated_kb_ui
run_integrated_kb_ui()
```

---

## Environment Setup Examples

### Development (Local Only)
```bash
DEPLOY_ENV=local
STORAGE_BACKEND=local
EMBEDDING_PROVIDER=ollama
OLLAMA_URL=http://localhost:11434
```

### Staging (Testing AWS Integration)
```bash
DEPLOY_ENV=staging
STORAGE_BACKEND=hybrid
KB_S3_BUCKET=qa-staging
EMBEDDING_PROVIDER=openai
OPENAI_API_KEY=sk-***
```

### Production (Full AWS)
```bash
DEPLOY_ENV=production
STORAGE_BACKEND=s3
KB_S3_BUCKET=qa-prod
EMBEDDING_PROVIDER=bedrock
AWS_REGION=us-east-1
```

---

## Debugging Tips

### Check Configuration
```python
from src.core.config_aws import get_config

config = get_config()
print(config.export_config())
```

### Storage Backend Test
```python
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend

config = get_config()
storage = get_storage_backend(config.kb_config)

healthy, msg = storage.health_check()
print(f"Storage: {msg}")
```

### Job Queue Status
```python
from src.core.async_jobs import get_job_queue

queue = get_job_queue()
status = queue.get_queue_status()
print(f"Jobs: {status}")
```

### Health Monitor
```python
from src.core.error_handling import get_health_monitor

monitor = get_health_monitor()
results = monitor.run_checks()

for name, result in results.items():
    status = "✓" if result.healthy else "✗"
    print(f"{status} {name}: {result.message}")
```

### Validation Errors
```python
from src.core.validation import Validator

result = Validator.validate_file("test.docx")
if not result.valid:
    for error in result.errors:
        print(f"❌ {error}")
    for warning in result.warnings:
        print(f"⚠️ {warning}")
```

---

## Performance Tuning

### For Large Documents
```python
from src.core.config_aws import get_config

config = get_config()
config.kb_config.chunk_size = 2500  # Larger chunks
config.kb_config.chunk_overlap = 400  # More context
config.kb_config.embedding_batch_size = 64  # Batch 64 at a time
```

### For Memory Constraints
```python
config.kb_config.chunk_size = 800  # Smaller chunks
config.kb_config.chunk_overlap = 100
config.kb_config.storage.max_cache_size_gb = 1.0  # Smaller cache
config.kb_config.embedding_batch_size = 4  # Process one by one
```

### For Maximum Speed
```python
config.kb_config.storage.backend = "hybrid"  # Cache locally
config.kb_config.embedding_batch_size = 256  # Max parallel
from src.core.async_jobs import get_job_queue
queue = get_job_queue(max_workers=8)  # More workers
```

---

## Common Error Patterns & Solutions

| Error | Solution |
|-------|----------|
| S3 connection timeout | Check AWS credentials, network, region |
| Embedding timeout | Increase EMBEDDING_TIMEOUT or use faster model |
| Memory full | Reduce chunk size, cache size, batch size |
| Validation failed | Check file type, size, content length |
| Job queue full | Reduce max_workers or increase DB retention |
| Circuit breaker open | Wait for recovery timeout or check service |

---

## File Locations

```
src/core/
├── kb_manager_visual.py       # Knowledge Base Manager
├── domain_kb_connector.py     # Domain KB Integration (NEW!)
├── config_aws.py              # Enhanced configuration
├── storage_backend.py         # Multi-backend storage
├── error_handling.py          # Retry & circuit breaker
├── async_jobs.py              # Background job queue
├── validation.py              # Input validation
└── ux_helpers.py              # User-friendly messages

src/ui/
├── kb_visual_ui.py            # Streamlit UI components
└── integrated_kb_ui.py        # Domain KB UI (NEW!)

docs/
├── AWS_SETUP_GUIDE.md           # Complete setup instructions
├── INTEGRATION_GUIDE.md         # Architecture & patterns
└── IMPLEMENTATION_SUMMARY.md    # What was built

examples/
└── kb_manager_demo.py           # Demo & usage examples

KB_MANAGER_GUIDE.md              # KB Manager documentation
KB_MANAGER_INTEGRATION.md        # Integration patterns
KB_MANAGER_VISUAL_SHOWCASE.md    # Visual mockups
KB_MANAGER_README.md             # Package overview
DOMAIN_KB_GUIDE.md               # Domain KB documentation (NEW!)
.env.example                     # Configuration template
QUICK_REFERENCE.md               # This file
```

---

## Contact & Support

For questions about these modules:
1. Check the module docstrings
2. Read AWS_SETUP_GUIDE.md
3. See INTEGRATION_GUIDE.md for patterns
4. Check error messages (they're user-friendly!)
