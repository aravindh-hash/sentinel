# ☁️ AWS Architecture: Current Local → Scalable Cloud

**Version:** 1.0  
**Date:** June 2026  
**Status:** Ready for implementation

---

## 📍 Table of Contents

1. [Current Local Architecture](#current-local-architecture)
2. [AWS Migration Architecture](#aws-migration-architecture)
3. [Phase-by-Phase Migration](#phase-by-phase-migration)
4. [Cost Estimation](#cost-estimation)
5. [Migration Playbook](#migration-playbook)

---

## Current Local Architecture

### **Current Stack (Single Machine)**

```
┌─────────────────────────────────────────────────────┐
│         Developer Laptop / Local Server              │
├─────────────────────────────────────────────────────┤
│                                                      │
│  Streamlit UI ──────┐                               │
│  (Port 8501)        │                               │
│                     ├─→ assistant_core.py          │
│  Chat Interface ────┤   (LLM Orchestration)         │
│                     │                               │
│  User Query ────────┘   ollama_client.py ──→        │
│                         (Ollama LLM)                │
│  .env Config            Port 11434                  │
│  (JIRA/Google/Ollama)   Model: Qwen 2.5            │
│                                                     │
│  Knowledge Base                                     │
│  ├─ LanceDB (local .db)                            │
│  ├─ Sentence-Transformers (embeddings)             │
│  └─ Doc uploads (uploads/ folder)                  │
│                                                     │
│  JIRA Client                                        │
│  ├─ httpx (HTTP requests)                          │
│  ├─ 120s TTL cache (in-memory)                     │
│  └─ Parallel fetch (4-6 workers)                   │
│                                                     │
│  File System                                        │
│  ├─ generated/ (test outputs)                      │
│  ├─ uploads/ (user documents)                      │
│  └─ knowledge_base/ (embedded docs)                │
│                                                     │
└─────────────────────────────────────────────────────┘

External APIs:
├─ JIRA Cloud (REST API v3)
├─ Google Sheets (gspread)
└─ Ollama Local (or remote instance)
```

### **Limitations**
| Issue | Impact |
|-------|--------|
| Single-machine dependency | Uptime = machine uptime |
| No horizontal scaling | Max concurrency = machine cores |
| Manual LLM management | Ollama crashes = system down |
| Local file storage | No backup or disaster recovery |
| No load balancing | Traffic spikes = slowdown |
| Manual deployment | Version rollback is manual |
| No audit logging | Compliance questions unanswered |

---

## AWS Migration Architecture

### **Phase 1: Lift & Shift (Minimal Change)**

```
┌─────────────────────────────────────────────────────────────────────┐
│                         AWS Account                                  │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │ Public Subnet (ALB)                                        │    │
│  │ ┌──────────────────────────────────────────────────────┐  │    │
│  │ │ Application Load Balancer (ALB)                      │  │    │
│  │ │ - Port 443 (HTTPS)                                   │  │    │
│  │ │ - Target Group → ECS Streamlit Service              │  │    │
│  │ └──────────────────────────────────────────────────────┘  │    │
│  └────────────────────────────────────────────────────────────┘    │
│           ↓                                                         │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │ Private Subnet (Compute)                                   │    │
│  │ ┌──────────────────────────────────────────────────────┐  │    │
│  │ │ ECS Cluster (Fargate)                                │  │    │
│  │ │                                                       │  │    │
│  │ │ ┌─────────────────────────────────────────────────┐ │  │    │
│  │ │ │ Streamlit Service                               │ │  │    │
│  │ │ │ ├─ Container: streamlit (2+ tasks, replicas)  │ │  │    │
│  │ │ │ ├─ 512 MB / 0.25 vCPU (baseline)              │ │  │    │
│  │ │ │ ├─ Auto-scaling: 2-10 tasks                   │ │  │    │
│  │ │ │ └─ Mounted: EFS (shared KB/config)            │ │  │    │
│  │ │ └─────────────────────────────────────────────────┘ │  │    │
│  │ │                                                       │  │    │
│  │ │ ┌─────────────────────────────────────────────────┐ │  │    │
│  │ │ │ Ollama LLM Service                              │ │  │    │
│  │ │ │ ├─ Container: ollama:latest (GPU-enabled)      │ │  │    │
│  │ │ │ ├─ Instance: g4dn.xlarge (T4 GPU, $0.35/h)     │ │  │    │
│  │ │ │ ├─ Tasks: 1 (sticky sessions via NLB)         │ │  │    │
│  │ │ │ ├─ Model cache: EBS volume (50GB)             │ │  │    │
│  │ │ │ └─ Internal NLB (service-to-service)          │ │  │    │
│  │ │ └─────────────────────────────────────────────────┘ │  │    │
│  │ └──────────────────────────────────────────────────────┘  │    │
│  └────────────────────────────────────────────────────────────┘    │
│           ↓                                                         │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │ Data Storage                                               │    │
│  │ ├─ RDS PostgreSQL (optional, for future session history)  │    │
│  │ ├─ EFS (Elastic File System)                              │    │
│  │ │  ├─ knowledge_base/                                     │    │
│  │ │  ├─ generated/                                          │    │
│  │ │  ├─ uploads/                                            │    │
│  │ │  └─ LanceDB (vector index)                              │    │
│  │ └─ S3 Bucket (backup, long-term logs)                     │    │
│  └────────────────────────────────────────────────────────────┘    │
│           ↓                                                         │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │ Logging & Monitoring                                       │    │
│  │ ├─ CloudWatch (container logs, metrics)                   │    │
│  │ ├─ CloudWatch Alarms (CPU, memory, errors)               │    │
│  │ ├─ X-Ray (optional tracing)                              │    │
│  │ └─ SNS/SES (email alerts)                                 │    │
│  └────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌────────────────────────────────────────────────────────────┐    │
│  │ Secrets & Configuration                                    │    │
│  │ ├─ AWS Secrets Manager (JIRA token, Google API key)       │    │
│  │ ├─ SSM Parameter Store (JIRA_BASE_URL, OLLAMA_URL)        │    │
│  │ └─ IAM Roles (ECS task roles, service-to-service auth)    │    │
│  └────────────────────────────────────────────────────────────┘    │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘

External:
├─ JIRA Cloud (via VPN or security group rules)
├─ Google Sheets (IAM role with scoped permissions)
├─ Route 53 (DNS: sentinel.company.com)
└─ ACM (SSL/TLS certificate)
```

### **Phase 2: Advanced (Microservices)**

```
┌──────────────────────────────────────────────────────────────────────┐
│                         AWS Account (Advanced)                       │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Edge Layer (CloudFront + Route 53)                           │  │
│  │ - DDoS protection                                            │  │
│  │ - Global caching                                             │  │
│  └──────────────────────────────────────────────────────────────┘  │
│           ↓                                                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Public Tier (ALB, WAF, SSL/TLS)                              │  │
│  │ - Web Application Firewall (AWS WAF)                         │  │
│  │ - Application Load Balancer                                 │  │
│  │ - Target Groups (service discovery)                         │  │
│  └──────────────────────────────────────────────────────────────┘  │
│           ↓                                                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Compute Tier (ECS Fargate + Auto Scaling)                    │  │
│  │                                                               │  │
│  │ Microservices:                                               │  │
│  │ ├─ UI Service (Streamlit, 2-10 replicas)                    │  │
│  │ ├─ API Service (FastAPI, 2-8 replicas)                      │  │
│  │ ├─ LLM Service (Ollama, sticky GPU, 1-2 replicas)          │  │
│  │ ├─ KB Service (Vector search, 2-4 replicas)                │  │
│  │ ├─ JIRA Sync (Background job, 1 replica)                    │  │
│  │ └─ Cache Warmer (Background job, 1 replica)                 │  │
│  │                                                               │  │
│  │ Service Mesh (optional, but recommended):                   │  │
│  │ └─ AWS App Mesh or HashiCorp Consul                         │  │
│  │    ├─ Service-to-service auth (mTLS)                        │  │
│  │    ├─ Traffic policies                                       │  │
│  │    └─ Circuit breakers                                       │  │
│  └──────────────────────────────────────────────────────────────┘  │
│           ↓                                                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Data Tier (Multi-Layer)                                      │  │
│  │                                                               │  │
│  │ Cache:                                                       │  │
│  │ ├─ ElastiCache Redis (session cache, JIRA TTL)              │  │
│  │ └─ Response time: <50ms                                      │  │
│  │                                                               │  │
│  │ Vector DB (KB):                                              │  │
│  │ ├─ Option A: RDS with pgvector (PostgreSQL)                 │  │
│  │ ├─ Option B: Amazon Aurora (serverless)                     │  │
│  │ ├─ Option C: OpenSearch Vector Engine                       │  │
│  │ └─ Multi-AZ for HA                                           │  │
│  │                                                               │  │
│  │ Relational (optional):                                       │  │
│  │ ├─ RDS PostgreSQL (Aurora optional)                         │  │
│  │ ├─ Chat history, audit logs, metadata                       │  │
│  │ ├─ Read replicas (for analytics)                            │  │
│  │ └─ Automated backups (35-day retention)                     │  │
│  │                                                               │  │
│  │ File Storage:                                                │  │
│  │ ├─ S3 (general purpose buckets)                             │  │
│  │ ├─ EFS (hot data, Streamlit mounts)                         │  │
│  │ └─ Glacier (cold backups, <$4/TB/month)                     │  │
│  │                                                               │  │
│  │ LLM Model Store:                                             │  │
│  │ ├─ S3 bucket (versioned)                                     │  │
│  │ ├─ EBS for Ollama working directory                         │  │
│  │ └─ Auto-scaling: Pull fresh model on container start        │  │
│  └──────────────────────────────────────────────────────────────┘  │
│           ↓                                                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Messaging & Async                                            │  │
│  │ ├─ SQS (job queue for long-running analysis)                │  │
│  │ ├─ SNS (notifications, alerts)                              │  │
│  │ ├─ EventBridge (scheduled tasks, JIRA webhooks)             │  │
│  │ └─ Step Functions (workflow orchestration)                  │  │
│  └──────────────────────────────────────────────────────────────┘  │
│           ↓                                                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Observability & Security                                     │  │
│  │                                                               │  │
│  │ Logging:                                                     │  │
│  │ ├─ CloudWatch Logs (container output)                       │  │
│  │ ├─ CloudTrail (API audit)                                    │  │
│  │ ├─ VPC Flow Logs (network traffic)                          │  │
│  │ └─ S3 (log archival)                                         │  │
│  │                                                               │  │
│  │ Monitoring:                                                  │  │
│  │ ├─ CloudWatch Dashboards                                     │  │
│  │ ├─ Alarms (latency, errors, GPU memory)                     │  │
│  │ ├─ X-Ray (tracing)                                           │  │
│  │ └─ Prometheus + Grafana (optional, self-hosted)             │  │
│  │                                                               │  │
│  │ Security:                                                    │  │
│  │ ├─ VPC + Security Groups (network isolation)                │  │
│  │ ├─ Secrets Manager (token rotation)                         │  │
│  │ ├─ KMS (encryption at rest, in transit)                     │  │
│  │ ├─ IAM (fine-grained permissions)                           │  │
│  │ └─ GuardDuty (threat detection)                             │  │
│  │                                                               │  │
│  │ Backup & DR:                                                 │  │
│  │ ├─ AWS Backup (automated snapshots)                         │  │
│  │ ├─ Multi-AZ deployment (HA)                                 │  │
│  │ ├─ RTO: <5 min (Fargate auto-restart)                       │  │
│  │ └─ RPO: <1 hour (automated backups)                         │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘

External Integrations:
├─ JIRA Cloud (webhook-based sync)
├─ Google Workspace (service account + scoped OAuth)
├─ Slack (for alerts & notifications)
└─ GitHub/GitLab (CI/CD pipeline, code deployments)
```

---

## Phase-by-Phase Migration

### **Phase 1: Preparation (Week 1)**
- [ ] AWS account setup + billing alerts
- [ ] VPC + subnets configured
- [ ] IAM roles & policies drafted
- [ ] Secrets Manager setup (JIRA_TOKEN, etc.)
- [ ] RDS PostgreSQL created (optional, for chat history)

### **Phase 2: Containerization (Week 2)**
- [ ] Dockerfile for Streamlit service
- [ ] Dockerfile for Ollama service (with GPU support)
- [ ] ECR repositories created
- [ ] Docker Compose locally for testing
- [ ] Push images to ECR

### **Phase 3: ECS Deployment (Week 3)**
- [ ] Create ECS cluster (Fargate, 2 AZs)
- [ ] Define Streamlit task definition (512MB/0.25vCPU)
- [ ] Define Ollama task definition (g4dn.xlarge GPU)
- [ ] Create ALB + target groups
- [ ] Deploy to staging environment

### **Phase 4: Storage & Persistence (Week 4)**
- [ ] EFS created + mounted to Streamlit containers
- [ ] S3 bucket for backups
- [ ] Migrate knowledge_base/ to EFS
- [ ] Test data persistence after container restart

### **Phase 5: Testing & Monitoring (Week 5)**
- [ ] CloudWatch dashboards
- [ ] Load testing (50+ concurrent users)
- [ ] Failover testing (kill a container, verify recovery)
- [ ] Security scan (ECR image scanning, vulnerability detection)

### **Phase 6: Launch to Production (Week 6)**
- [ ] DNS cutover (Route 53)
- [ ] SSL/TLS certificate (ACM)
- [ ] Gradual traffic migration (10% → 50% → 100%)
- [ ] Rollback plan ready
- [ ] Runbook documentation

### **Phase 7: Optimization (Ongoing)**
- [ ] Auto-scaling policies tuned (based on real traffic)
- [ ] Cost optimization (reserved instances, spot instances)
- [ ] Performance profiling (Ollama latency, KB search speed)
- [ ] Advanced features (async jobs, cache warming)

---

## Cost Estimation

### **Phase 1: Lift & Shift (Baseline)**

| Service | Sizing | Cost/Month | Notes |
|---------|--------|-----------|-------|
| **ECS Fargate** | Streamlit: 2-10 tasks, 512MB RAM, 0.25vCPU | $150-300 | Auto-scales, on-demand |
| **ECS Fargate** | Ollama: 1 task, 8GB RAM, 4vCPU + GPU | $600-800 | g4dn.xlarge (T4 GPU) |
| **EFS** | 100GB initial | $30 | $0.30 per GB/month |
| **RDS** | PostgreSQL t3.micro (optional) | $40 | 20GB storage, single-AZ |
| **ALB** | 1 ALB, 5 target groups | $20 | $16 + $2 per TG |
| **CloudWatch** | Logs, metrics, dashboards | $20 | ~10GB logs/month |
| **NAT Gateway** | 1 per AZ (outbound JIRA/Google) | $32 | $0.32/hour + $0.05 per GB |
| **S3** | Backups, logs (100GB) | $2.50 | $0.023 per GB |
| **Data Transfer** | Out of AWS to JIRA/Google | $50 | Estimate: 10 GB/month |
| **Route 53** | DNS + health checks | $5 | $0.50 per hosted zone |
| **ACM** | SSL/TLS certificate | $0 | Free (AWS-managed) |
| **Secrets Manager** | Token rotation | $0.40 | $0.40 per secret per month |
| **KMS** | Encryption at rest | $1 | $1 per customer master key |
| | **TOTAL (Monthly)** | **~$1,150** | Can reduce to $700 with optimization |

### **Phase 2: Advanced (Post-Optimization)**

| Service | Optimization | Savings |
|---------|--------------|---------|
| **Reserved Instances** | Ollama GPU (1-year) | -$200/month |
| **Spot Instances** | Streamlit replicas (spot) | -$50/month |
| **S3 Lifecycle** | Move backups to Glacier after 90 days | -$5/month |
| **Auto-scaling** | Scale Ollama to 0 during off-hours | -$100/month |
| | **Optimized Total** | **~$800/month** |

### **Cost Comparison**

| Scenario | Monthly | Annual |
|----------|---------|--------|
| **Current (Local machine)** | $0 (capex only) | $0 |
| **AWS Phase 1 (Lift & Shift)** | $1,150 | $13,800 |
| **AWS Phase 2 (Optimized)** | $800 | $9,600 |
| **AWS Phase 2 (Multi-region)** | $1,600 | $19,200 |

---

## Migration Playbook

### **Step 1: Prepare Local Environment**

```bash
# Dockerfile.streamlit
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 8501
CMD ["streamlit", "run", "ui.py", "--server.port=8501"]

# Dockerfile.ollama
FROM ollama/ollama:latest
# Pre-load model on startup
RUN ollama pull qwen2.5:7b-instruct-q4_K_M
EXPOSE 11434
```

### **Step 2: Build & Push to ECR**

```bash
# Authenticate with ECR
aws ecr get-login-password --region us-east-1 | \
  docker login --username AWS --password-stdin $AWS_ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com

# Build & push Streamlit
docker build -t sentinel-streamlit:latest -f Dockerfile.streamlit .
docker tag sentinel-streamlit:latest $AWS_ECR_URI/sentinel-streamlit:latest
docker push $AWS_ECR_URI/sentinel-streamlit:latest

# Build & push Ollama
docker build -t sentinel-ollama:latest -f Dockerfile.ollama .
docker tag sentinel-ollama:latest $AWS_ECR_URI/sentinel-ollama:latest
docker push $AWS_ECR_URI/sentinel-ollama:latest
```

### **Step 3: Create ECS Task Definitions (CloudFormation)**

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: 'Sentinel QA Copilot - ECS Cluster'

Parameters:
  ECRUri:
    Type: String
    Description: ECR repository URI

Resources:
  # Streaming UI Task
  StreamlitTaskDef:
    Type: AWS::ECS::TaskDefinition
    Properties:
      Family: sentinel-streamlit
      NetworkMode: awsvpc
      RequiresCompatibilities: [FARGATE]
      Cpu: '256'
      Memory: '512'
      ContainerDefinitions:
        - Name: streamlit
          Image: !Sub '${ECRUri}/sentinel-streamlit:latest'
          PortMappings:
            - ContainerPort: 8501
          Environment:
            - Name: OLLAMA_URL
              Value: !Sub 'http://ollama-${AWS::StackName}:11434'
            - Name: JIRA_BASE_URL
              Value: !Sub '{{resolve:secretsmanager:sentinel-config::json:JIRA_BASE_URL}}'
          Secrets:
            - Name: JIRA_EMAIL
              ValueFrom: !Sub 'arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:sentinel/jira-email'
            - Name: JIRA_TOKEN
              ValueFrom: !Sub 'arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:sentinel/jira-token'
          LogConfiguration:
            LogDriver: awslogs
            Options:
              awslogs-group: !Ref StreamlitLogGroup
              awslogs-region: !Ref AWS::Region
              awslogs-stream-prefix: ecs
          MountPoints:
            - SourceVolume: efs
              ContainerPath: /app/knowledge_base

  # LLM (Ollama) Task
  OllamaTaskDef:
    Type: AWS::ECS::TaskDefinition
    Properties:
      Family: sentinel-ollama
      NetworkMode: awsvpc
      RequiresCompatibilities: [FARGATE]
      Cpu: '4096'
      Memory: '8192'
      # Note: GPU support in Fargate requires EC2-based ECS cluster
      ContainerDefinitions:
        - Name: ollama
          Image: !Sub '${ECRUri}/sentinel-ollama:latest'
          PortMappings:
            - ContainerPort: 11434
          LogConfiguration:
            LogDriver: awslogs
            Options:
              awslogs-group: !Ref OllamaLogGroup
              awslogs-region: !Ref AWS::Region
              awslogs-stream-prefix: ecs

  StreamlitLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: /ecs/sentinel-streamlit
      RetentionInDays: 30

  OllamaLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: /ecs/sentinel-ollama
      RetentionInDays: 7  # LLM logs are verbose, shorter retention
```

### **Step 4: Deploy to ECS**

```bash
# Create ECS cluster
aws ecs create-cluster --cluster-name sentinel-prod

# Register task definitions
aws ecs register-task-definition --cli-input-json file://task-def-streamlit.json
aws ecs register-task-definition --cli-input-json file://task-def-ollama.json

# Create services
aws ecs create-service \
  --cluster sentinel-prod \
  --service-name sentinel-streamlit \
  --task-definition sentinel-streamlit:1 \
  --desired-count 2 \
  --launch-type FARGATE \
  --load-balancers targetGroupArn=arn:aws:...,containerName=streamlit,containerPort=8501

aws ecs create-service \
  --cluster sentinel-prod \
  --service-name sentinel-ollama \
  --task-definition sentinel-ollama:1 \
  --desired-count 1 \
  --launch-type FARGATE
```

### **Step 5: Test & Monitor**

```bash
# Port-forward to test locally
aws ecs execute-command \
  --cluster sentinel-prod \
  --task <task-id> \
  --container streamlit \
  --interactive \
  --command "/bin/bash"

# Monitor logs
aws logs tail /ecs/sentinel-streamlit --follow
aws logs tail /ecs/sentinel-ollama --follow

# Check service status
aws ecs describe-services \
  --cluster sentinel-prod \
  --services sentinel-streamlit
```

---

## Infrastructure as Code (Terraform)

For teams familiar with Terraform, here's a starter template:

```hcl
# main.tf

provider "aws" {
  region = var.aws_region
}

# VPC
resource "aws_vpc" "sentinel" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = { Name = "sentinel-vpc" }
}

# Public Subnets
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.sentinel.id
  cidr_block              = "10.0.${count.index + 1}.0/24"
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = true

  tags = { Name = "sentinel-public-${count.index + 1}" }
}

# Private Subnets (for ECS tasks)
resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.sentinel.id
  cidr_block        = "10.0.${count.index + 10}.0/24"
  availability_zone = data.aws_availability_zones.available.names[count.index]

  tags = { Name = "sentinel-private-${count.index + 1}" }
}

# ALB
resource "aws_lb" "sentinel" {
  name               = "sentinel-alb"
  internal           = false
  load_balancer_type = "application"
  subnets            = aws_subnet.public[*].id

  tags = { Name = "sentinel-alb" }
}

# ECS Cluster
resource "aws_ecs_cluster" "sentinel" {
  name = "sentinel-prod"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# Streamlit Service
resource "aws_ecs_service" "streamlit" {
  name            = "sentinel-streamlit"
  cluster         = aws_ecs_cluster.sentinel.id
  task_definition = aws_ecs_task_definition.streamlit.arn
  desired_count   = 2
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs_tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.streamlit.arn
    container_name   = "streamlit"
    container_port   = 8501
  }
}

# Auto-scaling
resource "aws_autoscaling_target" "streamlit" {
  max_capacity       = 10
  min_capacity       = 2
  resource_id        = "service/${aws_ecs_cluster.sentinel.name}/${aws_ecs_service.streamlit.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_autoscaling_policy" "streamlit_cpu" {
  name               = "sentinel-streamlit-cpu-scaling"
  policy_type        = "TargetTrackingScaling"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
  resource_id        = aws_autoscaling_target.streamlit.resource_id

  target_tracking_scaling_policy_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
    target_value = 70.0
  }
}

# EFS for shared storage
resource "aws_efs_file_system" "sentinel" {
  creation_token = "sentinel-efs"
  encrypted      = true

  tags = { Name = "sentinel-efs" }
}

resource "aws_efs_mount_target" "sentinel" {
  count           = 2
  file_system_id  = aws_efs_file_system.sentinel.id
  subnet_id       = aws_subnet.private[count.index].id
  security_groups = [aws_security_group.efs.id]
}

# CloudWatch Dashboards
resource "aws_cloudwatch_dashboard" "sentinel" {
  dashboard_name = "sentinel-dashboard"

  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric"
        properties = {
          metrics = [
            ["AWS/ECS", "CPUUtilization", { stat = "Average" }],
            ["AWS/ECS", "MemoryUtilization", { stat = "Average" }],
            ["AWS/ApplicationELB", "TargetResponseTime", { stat = "Average" }],
          ]
          period = 60
          stat   = "Average"
          region = var.aws_region
          title  = "Sentinel Performance Metrics"
        }
      }
    ]
  })
}

# Outputs
output "alb_dns_name" {
  value = aws_lb.sentinel.dns_name
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.sentinel.name
}
```

---

## Rollback & Disaster Recovery

### **Rollback Procedure**

```bash
# If new deployment is broken:

# 1. Revert to previous task definition
aws ecs update-service \
  --cluster sentinel-prod \
  --service sentinel-streamlit \
  --task-definition sentinel-streamlit:$(( $current_version - 1 ))

# 2. Verify old tasks are running
aws ecs describe-services --cluster sentinel-prod --services sentinel-streamlit

# 3. Check CloudWatch logs
aws logs tail /ecs/sentinel-streamlit --follow

# 4. If still broken, trigger incident response plan
```

### **Disaster Recovery (DR)**

| Scenario | RTO | RPO | Action |
|----------|-----|-----|--------|
| **Container crash** | 30 sec | 0 | ECS auto-restart |
| **Task failure** | 1 min | 0 | ALB kills task, new one spawns |
| **AZ outage** | 2 min | 0 | Multi-AZ, auto-failover |
| **EFS corruption** | 15 min | 1 hour | Restore from S3 backup |
| **Full region outage** | 30 min | 4 hours | Manual failover to secondary region (future) |

---

## Next Steps

1. **Week 1:** AWS account setup + VPC planning
2. **Week 2:** Dockerfile creation + local Docker Compose testing
3. **Week 3:** ECS cluster + CloudFormation/Terraform
4. **Week 4:** Load testing + security hardening
5. **Week 5:** Production launch + monitoring setup
6. **Ongoing:** Cost optimization + feature additions

---

## Questions?

- **Q: Why Fargate vs. EC2?**  
  A: Fargate is simpler (no node management), scales faster, and is cheaper for variable workloads.

- **Q: Why EFS?**  
  A: Shared storage for knowledge_base/, LanceDB, and uploads/. Persists across task restarts.

- **Q: What about GPU costs?**  
  A: g4dn.xlarge is ~$600/month. Consider running only during business hours (save 50%) or using spot instances (save another 30%).

- **Q: Can we scale Ollama horizontally?**  
  A: Yes, but each Ollama replica needs sticky sessions (same user always hits same LLM instance). Use Network Load Balancer for this.

---

**Document Version:** 1.0  
**Last Updated:** June 2026  
**Next Review:** September 2026
