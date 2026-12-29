# AWS-Ready Configuration Guide

This document explains how to use the enhanced configuration system for local, staging, and production deployments.

## Overview

The system now supports seamless transition from local development to AWS production through:

1. **Enhanced Configuration** (`config_aws.py`): Environment-aware config with feature flags
2. **Storage Abstraction** (`storage_backend.py`): Local filesystem, S3, or hybrid storage
3. **Error Handling** (`error_handling.py`): Robust retry logic and health monitoring
4. **Async Jobs** (`async_jobs.py`): Background job processing for large uploads
5. **Validation** (`validation.py`): Input validation and sanitization
6. **UX Helpers** (`ux_helpers.py`): User-friendly error messages and progress tracking

## Environment Variables

### Deployment Configuration

```bash
# Environment: local, staging, production
DEPLOY_ENV=local

# AWS Configuration
AWS_REGION=us-east-1
```

### Storage Configuration

```bash
# Storage Backend: local, s3, hybrid
# local   = filesystem only (development)
# s3      = AWS S3 only (production)
# hybrid  = local cache + S3 remote (recommended for most cases)
STORAGE_BACKEND=local

# Local storage settings
KB_LOCAL_PATH=./knowledge_base
KB_CACHE_LOCALLY=true
KB_CACHE_SIZE_GB=5.0

# AWS S3 settings
KB_S3_BUCKET=your-qa-bucket
KB_S3_PREFIX=knowledge_base/
AWS_REGION=us-east-1

# AWS credentials (set via IAM role in production, env vars in dev)
AWS_ACCESS_KEY_ID=***
AWS_SECRET_ACCESS_KEY=***
```

### Embedding Provider Configuration

```bash
# Provider: ollama, openai, bedrock, sagemaker
EMBEDDING_PROVIDER=ollama

# Ollama (local development)
OLLAMA_URL=http://localhost:11434
EMBEDDING_MODEL=nomic-embed-text

# OpenAI (production - requires API key)
OPENAI_API_KEY=sk-***

# AWS Bedrock (production)
BEDROCK_MODEL_ID=anthropic.titan-embed-text-v1
BEDROCK_REGION=us-east-1

# Common embedding settings
EMBEDDING_DIMENSION=768
EMBEDDING_TIMEOUT=60
EMBEDDING_BATCH_SIZE=32
```

### Knowledge Base Configuration

```bash
# Table names
KB_DOMAIN_TABLE=domain_kb
KB_TESTCASE_TABLE=testcase_kb

# Search parameters
KB_SIMILARITY_THRESHOLD=0.85
KB_DOMAIN_MIN_SIMILARITY=0.55
KB_CANDIDATE_MULTIPLIER=4

# Chunking parameters
KB_CHUNK_SIZE=1800
KB_CHUNK_OVERLAP=250
KB_MAX_CHUNK_COUNT=1000

# Features
KB_ENABLE_VALIDATION=true
KB_ENABLE_COMPRESSION=false
```

## Local Development Setup

```bash
# 1. Create .env file
DEPLOY_ENV=local
STORAGE_BACKEND=local
KB_LOCAL_PATH=./knowledge_base
EMBEDDING_PROVIDER=ollama
OLLAMA_URL=http://localhost:11434
```

```bash
# 2. Start Ollama
ollama serve

# 3. Pull embedding model
ollama pull nomic-embed-text

# 4. Run application
python app.py
```

## AWS Production Setup

### Prerequisites

1. AWS Account with:
   - S3 bucket for KB storage
   - Optional: Bedrock access for embeddings
   - IAM role with S3/Bedrock permissions

2. Install AWS CLI and configure credentials

### Configuration

```bash
# .env.production
DEPLOY_ENV=production
STORAGE_BACKEND=hybrid
KB_S3_BUCKET=qa-knowledge-base
KB_S3_PREFIX=kb/
AWS_REGION=us-east-1

# Use Bedrock for embeddings (no local LLM needed)
EMBEDDING_PROVIDER=bedrock
BEDROCK_MODEL_ID=anthropic.titan-embed-text-v1
BEDROCK_REGION=us-east-1

# Feature flags
KB_ENABLE_VALIDATION=true
```

### Deployment on AWS

1. **ECS Task Definition** with:
   - S3 bucket access (IAM role)
   - Bedrock access (IAM role)
   - CloudWatch logging

2. **Load Configuration**:
   ```python
   from src.core.config_aws import get_config
   config = get_config()
   print(config.export_config())
   ```

3. **Health Checks**:
   ```python
   from src.core.storage_backend import get_storage_backend
   storage = get_storage_backend(config.kb_config)
   healthy, msg = storage.health_check()
   ```

## Staging Environment Setup

```bash
# .env.staging
DEPLOY_ENV=staging
STORAGE_BACKEND=hybrid
KB_LOCAL_PATH=/mnt/cache
KB_S3_BUCKET=qa-knowledge-base-staging
EMBEDDING_PROVIDER=openai
OPENAI_API_KEY=sk-***
```

## Usage Examples

### Using Enhanced Configuration

```python
from src.core.config_aws import get_config

# Load configuration automatically
config = get_config()

# Check if production
if config.is_production():
    print("Running in production mode")

# Check if using AWS
if config.is_aws():
    print("Using AWS storage")

# Export config for logging
print(config.export_config())
```

### Using Storage Backend

```python
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend

config = get_config()
storage = get_storage_backend(config.kb_config)

# Health check
healthy, msg = storage.health_check()
print(f"Storage: {msg}")

# Store object
result = storage.put("documents/my-doc.txt", b"content here")
print(f"Stored: {result.key} (size: {result.size_bytes})")

# Retrieve object
content = storage.get("documents/my-doc.txt")

# List objects
keys = storage.list_keys("documents/")
```

### Error Handling with Retry

```python
from src.core.error_handling import retry_with_backoff, NetworkError

@retry_with_backoff(
    max_attempts=3,
    initial_delay_ms=100,
    retryable_exceptions=(NetworkError,)
)
def fetch_remote_data():
    # Your code here
    pass

try:
    result = fetch_remote_data()
except Exception as e:
    print(f"Failed after retries: {e}")
```

### Async Job Processing

```python
from src.core.async_jobs import get_job_queue

# Get global job queue (auto-starts)
queue = get_job_queue(max_workers=4, persistence_dir="./job_results")

# Submit job
job_id = queue.submit(
    expensive_function,
    arg1, arg2,
    job_id="batch-upload-123",
    max_retries=3,
)

# Check status
status = queue.get_status(job_id)

# Get result
result = queue.get_result(job_id)
if result and result.status.value == "completed":
    print(result.result_data)
```

### Input Validation

```python
from src.core.validation import Validator, DataSanitizer

# Validate file
result = Validator.validate_file("my_document.pdf")
if not result.valid:
    print(f"Errors: {result.errors}")

# Validate metadata
result = Validator.validate_metadata(
    category="api_spec",
    component="auth-service",
    source="openapi.yaml"
)

# Sanitize text
safe_text = DataSanitizer.sanitize_for_embedding(raw_text)
```

### User-Friendly Error Messages

```python
from src.core.ux_helpers import ErrorMessages, BatchOperationUI

# Get friendly error message
msg = ErrorMessages.get_friendly_message(
    "storage",
    "s3_access_denied",
    "Additional context here"
)

# Batch operation with progress
ui = BatchOperationUI("Uploading Documents", total_items=100)

for i, doc in enumerate(documents):
    try:
        process_document(doc)
        ui.process_item(i, doc.name, success=True)
    except Exception as e:
        ui.process_item(i, doc.name, success=False, error_msg=str(e))
    
    # Update UI with progress
    progress_msg = ui.get_current_ux_message()

summary = ui.finalize()
final_msg = ui.get_final_ux_message()
print(final_msg.message)
```

## Health Monitoring

```python
from src.core.error_handling import get_health_monitor, HealthCheck, HealthCheckResult

monitor = get_health_monitor()

# Run health checks
results = monitor.run_checks()

# Get overall status
status = monitor.get_status()
print(f"System healthy: {status['healthy']}")

# Get unhealthy components
unhealthy = monitor.get_unhealthy_checks()
for check in unhealthy:
    print(f"❌ {check.name}: {check.message}")
```

## Migration from Local to AWS

### Step 1: Test in Local Environment
```bash
DEPLOY_ENV=local STORAGE_BACKEND=local python app.py
```

### Step 2: Test with Hybrid Storage (Local + S3)
```bash
DEPLOY_ENV=staging STORAGE_BACKEND=hybrid \
KB_S3_BUCKET=qa-bucket KB_S3_PREFIX=staging/ \
python app.py
```

### Step 3: Production S3 Only
```bash
DEPLOY_ENV=production STORAGE_BACKEND=s3 \
KB_S3_BUCKET=qa-bucket-prod KB_S3_PREFIX=prod/ \
python app.py
```

### Step 4: Scale Embedding Provider
```bash
# Local development
EMBEDDING_PROVIDER=ollama OLLAMA_URL=http://localhost:11434

# Production with OpenAI
EMBEDDING_PROVIDER=openai OPENAI_API_KEY=sk-***

# Production with AWS Bedrock
EMBEDDING_PROVIDER=bedrock BEDROCK_MODEL_ID=anthropic.titan-embed-text-v1
```

## Performance Tuning

### For Large Uploads
```bash
KB_CHUNK_SIZE=2000          # Larger chunks
KB_CHUNK_OVERLAP=300        # More overlap for context
EMBEDDING_BATCH_SIZE=64     # Process more embeddings in parallel
```

### For Memory Constrained Environments
```bash
KB_CHUNK_SIZE=1200          # Smaller chunks
KB_CACHE_SIZE_GB=2.0        # Reduce cache
EMBEDDING_BATCH_SIZE=8      # Fewer parallel embeddings
```

### For Speed Optimization
```bash
EMBEDDING_BATCH_SIZE=128    # Max batch processing
KB_ENABLE_COMPRESSION=true  # Enable compression
STORAGE_BACKEND=hybrid      # Cache locally, store remotely
```

## Troubleshooting

### S3 Connection Issues
```bash
# Test S3 connectivity
aws s3 ls s3://your-bucket --region us-east-1

# Check IAM permissions
aws iam get-user

# Verify credentials
aws sts get-caller-identity
```

### Embedding Provider Issues
```bash
# Ollama
curl http://localhost:11434/api/embed -X POST

# OpenAI
curl https://api.openai.com/v1/models -H "Authorization: Bearer sk-***"

# Bedrock
aws bedrock list-foundation-models --region us-east-1
```

### Storage Issues
```python
from src.core.config_aws import get_config
from src.core.storage_backend import get_storage_backend

config = get_config()
storage = get_storage_backend(config.kb_config)

# Test health
healthy, msg = storage.health_check()
print(msg)

# List content
keys = storage.list_keys()
print(f"Stored keys: {len(keys)}")
```

## Monitoring and Observability

### CloudWatch Integration (Production)
```python
import logging
from aws_xray_sdk.core import xray_recorder

logger = logging.getLogger()
logger.addHandler(logging.StreamHandler())
```

### Custom Metrics
```python
# Send to CloudWatch
import boto3
cloudwatch = boto3.client('cloudwatch')

cloudwatch.put_metric_data(
    Namespace='SentinelQA',
    MetricData=[
        {
            'MetricName': 'DocumentsProcessed',
            'Value': 100,
        },
    ]
)
```

## Support

For issues, see:
- Config validation: Check logs with `LOG_LEVEL=DEBUG`
- Storage issues: Run health checks
- Embedding issues: Check provider configuration
- Performance: Adjust chunk sizes and batch sizes
