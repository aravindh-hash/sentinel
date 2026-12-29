# Enhanced Architecture & Integration Guide

This document explains how the new robust, scalable, AWS-ready modules work together to provide a production-grade system.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    APPLICATION LAYER                             │
│  (Streamlit UI, Knowledge Base API, Test Generator)              │
└────────────┬──────────────────────────────────────────────────────┘
             │
     ┌───────┴────────┬────────────┬──────────────┬──────────────┐
     │                │            │              │              │
┌────▼─────┐  ┌──────▼──────┐  ┌──▼──────┐  ┌───▼──────┐  ┌────▼──────┐
│ Validation│  │Error       │  │ Async   │  │ Health   │  │UX        │
│          │  │Handling    │  │ Jobs    │  │Monitoring│  │Helpers   │
└──────────┘  └────────────┘  └─────────┘  └──────────┘  └──────────┘
     │                │            │              │              │
     └───────┬────────┴────────────┴──────────────┴──────────────┘
             │
┌────────────▼──────────────────────────────────────────────────────┐
│                 ENHANCED CONFIG LAYER                             │
│  (config_aws.py - Environment detection, feature flags)           │
└────────────┬──────────────────────────────────────────────────────┘
             │
    ┌────────┴──────────────────────────────┐
    │                                       │
┌───▼──────────────┐        ┌──────────────▼───┐
│ Knowledge Base   │        │Storage           │
│Integration       │        │Abstraction       │
│(Core KB system)  │        │(Backend router)  │
└──────────────────┘        └────┬─────┬────┬──┘
                                 │     │    │
                        ┌────────┘     │    └────────────┐
                        │              │                 │
                   ┌────▼────┐    ┌────▼────┐    ┌──────▼──┐
                   │  Local  │    │   S3    │    │ Hybrid  │
                   │Storage  │    │Storage  │    │Storage  │
                   └─────────┘    └─────────┘    └─────────┘
```

## Module Responsibilities

### 1. **config_aws.py** - Enhanced Configuration Management
- **Purpose**: Detect environment and load appropriate configuration
- **Features**:
  - Automatic environment detection (local/staging/production)
  - Feature flags and toggles
  - Multiple storage backend support
  - Multiple embedding provider support
  - Validation of configuration on startup

**Key Classes**:
```python
EnhancedConfig          # Main config manager
StorageConfig          # Storage backend configuration
EmbeddingConfig        # Embedding provider configuration
KnowledgeBaseConfig    # KB-specific settings
RetryPolicy            # Retry strategy configuration
```

### 2. **storage_backend.py** - Multi-Backend Storage Abstraction
- **Purpose**: Provide unified storage interface regardless of backend
- **Features**:
  - Local filesystem backend
  - AWS S3 backend
  - Hybrid backend (local cache + S3 remote)
  - Object metadata tracking
  - Health checks per backend

**Key Classes**:
```python
StorageBackend         # Abstract interface
LocalStorageBackend    # Local filesystem
S3StorageBackend       # AWS S3
HybridStorageBackend   # Local + S3
get_storage_backend()  # Factory function
```

### 3. **error_handling.py** - Robust Error Management
- **Purpose**: Handle errors gracefully with retries and circuit breaker
- **Features**:
  - Exponential backoff retry mechanism
  - Circuit breaker pattern
  - Health monitoring system
  - Error context and categorization
  - Custom exception hierarchy

**Key Classes**:
```python
SentinelException       # Base exception with context
retry_with_backoff()   # Decorator for retries
CircuitBreaker         # Prevents cascading failures
HealthMonitor          # Track system health
HealthCheck            # Abstract health check
```

### 4. **async_jobs.py** - Background Job Processing
- **Purpose**: Handle long-running operations asynchronously
- **Features**:
  - Job queue with workers
  - Progress tracking
  - Result persistence
  - Automatic retries
  - Job state management

**Key Classes**:
```python
AsyncJobQueue          # Main job queue
Job                    # Individual job
JobResult              # Job execution result
JobProgress            # Progress information
get_job_queue()        # Singleton accessor
```

### 5. **validation.py** - Input Validation & Sanitization
- **Purpose**: Validate and sanitize all user inputs
- **Features**:
  - File validation (type, size, readability)
  - Content validation (size, length, format)
  - Metadata validation
  - Text sanitization
  - Pattern matching (email, JIRA, team names)

**Key Classes**:
```python
Validator              # Input validation utilities
DataSanitizer         # Text sanitization
UploadValidation      # Upload request validation
QueryValidation       # Search query validation
```

### 6. **ux_helpers.py** - User Experience Improvements
- **Purpose**: Provide user-friendly feedback and progress tracking
- **Features**:
  - Human-readable error messages
  - Progress tracking UI components
  - Status indicators with icons/colors
  - Operation summaries
  - Batch operation UI helpers

**Key Classes**:
```python
UXMessage              # User-facing message
ErrorMessages          # Error message library
ProgressTracker        # Track progress
StatusIndicators       # Status UI elements
OperationSummary       # Result summary
BatchOperationUI       # Batch operation helper
```

## Integration Patterns

### Pattern 1: Complete Upload Workflow with All Safety Nets

```python
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend
from src.core.validation import UploadValidation, DataSanitizer
from src.core.error_handling import retry_with_backoff, SentinelException
from src.core.ux_helpers import BatchOperationUI
from src.core.async_jobs import get_job_queue

def upload_document_with_retry(file_path, category, component, source):
    """Upload document with all safety features."""
    
    # 1. Validate input
    valid, errors, warnings = UploadValidation.validate_upload_request(
        file_path, category, component, source
    )
    if not valid:
        raise ValueError(f"Validation failed: {errors}")
    
    # 2. Get configuration
    config = get_config()
    storage = get_storage_backend(config.kb_config)
    
    # 3. Check health
    healthy, msg = storage.health_check()
    if not healthy:
        raise RuntimeError(f"Storage not ready: {msg}")
    
    # 4. Define upload function with retry
    @retry_with_backoff(max_attempts=3)
    def do_upload():
        with open(file_path, 'rb') as f:
            content = f.read()
        
        # Sanitize before storing
        text = content.decode('utf-8', errors='ignore')
        text = DataSanitizer.sanitize_for_storage(text)
        
        # Store
        result = storage.put(f"{component}/{source}", text.encode())
        return result
    
    # 5. Execute with user feedback
    try:
        result = do_upload()
        return {
            "status": "success",
            "key": result.key,
            "size": result.size_bytes,
            "hash": result.content_hash,
        }
    except SentinelException as e:
        return {
            "status": "error",
            "message": e.context.user_message,
            "recoverable": e.context.recoverable,
        }
```

### Pattern 2: Batch Processing with Progress & Error Handling

```python
def batch_upload_documents(documents, team, category):
    """Upload multiple documents with progress tracking."""
    
    config = get_config()
    storage = get_storage_backend(config.kb_config)
    job_queue = get_job_queue()
    
    # Create progress UI
    ui = BatchOperationUI("Uploading Documents", total_items=len(documents))
    
    for i, doc in enumerate(documents):
        try:
            # Validate
            valid, errors = QueryValidation.validate_search_query(doc.name)
            if not valid:
                raise ValueError(f"Validation: {errors}")
            
            # Upload with retry
            @retry_with_backoff(max_attempts=2)
            def upload():
                return storage.put(
                    f"{team}/{category}/{doc.name}",
                    doc.content.encode()
                )
            
            result = upload()
            ui.process_item(i, doc.name, success=True)
            
        except Exception as e:
            ui.process_item(i, doc.name, success=False, error_msg=str(e))
    
    # Finalize and show results
    summary = ui.finalize()
    final_msg = ui.get_final_ux_message()
    
    return summary.to_dict()
```

### Pattern 3: Async Job Submission for Large Operations

```python
def process_large_upload_async(files, team):
    """Submit large upload as background job."""
    
    def upload_job(files, team, progress_callback=None):
        """Job function - receives progress callback."""
        results = []
        
        for i, file in enumerate(files):
            # Update progress
            if progress_callback:
                progress_callback({
                    "current": i,
                    "total": len(files),
                    "message": f"Processing {file.name}..."
                })
            
            # Do work
            result = process_file(file, team)
            results.append(result)
        
        return {"processed": len(results), "results": results}
    
    # Submit job
    job_queue = get_job_queue()
    job_id = job_queue.submit(
        upload_job,
        files, team,
        job_id="batch-upload-" + str(uuid.uuid4())[:8],
        max_retries=3,
    )
    
    return {
        "job_id": job_id,
        "status": "submitted",
        "message": "Upload started in background"
    }
```

### Pattern 4: Health Monitoring & Circuit Breaking

```python
from src.core.error_handling import get_health_monitor, CircuitBreaker

def setup_system_monitoring():
    """Initialize system health monitoring."""
    
    monitor = get_health_monitor()
    config = get_config()
    storage = get_storage_backend(config.kb_config)
    
    # Register health checks
    class StorageHealthCheck(HealthCheck):
        def check(self):
            start = time.time()
            healthy, msg = storage.health_check()
            duration_ms = (time.time() - start) * 1000
            
            return HealthCheckResult(
                name="storage",
                healthy=healthy,
                message=msg,
                duration_ms=duration_ms,
            )
    
    monitor.register_check("storage", StorageHealthCheck())
    
    # Run checks periodically
    while True:
        results = monitor.run_checks()
        
        if not monitor.is_healthy():
            unhealthy = monitor.get_unhealthy_checks()
            logger.warning(f"System degraded: {unhealthy}")
            # Alert or fallback logic here
        
        time.sleep(30)  # Check every 30 seconds
```

### Pattern 5: Graceful Degradation with Fallback Strategies

```python
def search_with_fallback(query, limit=5, component=None):
    """Search with graceful fallback strategy."""
    
    config = get_config()
    kb_search = KnowledgeBase()
    
    # Try primary search
    try:
        results = kb_search.search_domain(
            query,
            limit=limit,
            component=component,
            min_similarity=config.kb_config.domain_min_similarity,
        )
        return {
            "results": results,
            "source": "primary",
            "count": len(results),
        }
    except SentinelException as e:
        logger.warning(f"Primary search failed: {e}")
    
    # Fallback: broader search without component
    try:
        results = kb_search.search_domain(query, limit=limit)
        return {
            "results": results,
            "source": "fallback",
            "count": len(results),
            "warning": "Searched all components (primary search failed)",
        }
    except SentinelException as e:
        logger.error(f"Fallback search failed: {e}")
        return {
            "results": [],
            "source": "none",
            "count": 0,
            "error": e.context.user_message,
        }
```

## Migration Path: Local → AWS

### Step 1: Local Development (No Changes Needed)
```bash
# Uses defaults:
# DEPLOY_ENV=local
# STORAGE_BACKEND=local
# EMBEDDING_PROVIDER=ollama
```

### Step 2: Hybrid Staging (Mix of Local & S3)
```bash
# Update .env
DEPLOY_ENV=staging
STORAGE_BACKEND=hybrid
KB_S3_BUCKET=qa-staging
EMBEDDING_PROVIDER=openai
```

**Benefits**:
- Fast local access with cloud backup
- Test cloud integration before full migration
- Easy rollback to local if needed

### Step 3: Full Production (S3 + Bedrock)
```bash
# Update .env
DEPLOY_ENV=production
STORAGE_BACKEND=s3
KB_S3_BUCKET=qa-prod
EMBEDDING_PROVIDER=bedrock
```

**Data is already in S3 from Step 2**, so transition is seamless!

## Performance Optimization Tips

### For Large Documents
```python
config = get_config()
config.kb_config.chunk_size = 2500  # Larger chunks
config.kb_config.embedding_batch_size = 64  # Batch process
```

### For Memory-Constrained Environments
```python
config.kb_config.chunk_size = 1000  # Smaller chunks
config.kb_config.storage.max_cache_size_gb = 1.0  # Smaller cache
config.kb_config.embedding_batch_size = 8  # Serial processing
```

### For Maximum Speed
```python
config.kb_config.storage.backend = "hybrid"  # Local cache
config.kb_config.embedding_batch_size = 128  # Max parallel
get_job_queue(max_workers=8)  # More workers
```

## Monitoring & Observability

### CloudWatch Integration Example
```python
import boto3
from src.core.error_handling import get_health_monitor

cloudwatch = boto3.client('cloudwatch')
monitor = get_health_monitor()

# Send health metrics to CloudWatch
status = monitor.get_status()
cloudwatch.put_metric_data(
    Namespace='SentinelQA',
    MetricData=[
        {
            'MetricName': 'SystemHealthy',
            'Value': 1 if status['healthy'] else 0,
            'Unit': 'None',
        },
    ]
)
```

## Summary of Benefits

✅ **Robustness**: Multiple safety nets (validation, retries, circuit breakers, health checks)
✅ **Scalability**: Supports local, hybrid, and pure cloud deployments
✅ **Flexibility**: Switch storage/embedding providers with config changes
✅ **UX**: User-friendly error messages and progress tracking
✅ **Observability**: Health monitoring and detailed logging
✅ **Production-Ready**: AWS best practices built-in

The system is now ready to handle enterprise-scale demands while remaining simple to develop and deploy locally!
