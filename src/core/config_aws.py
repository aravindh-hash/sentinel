"""
Enhanced Configuration Management with AWS Support

Provides environment-aware configuration, feature flags, and AWS integration.
Supports seamless transition from local dev to production AWS deployment.
"""

import os
import json
from pathlib import Path
from enum import Enum
from typing import Optional, Dict, Any
from dataclasses import dataclass, field, asdict
from loguru import logger


class Environment(Enum):
    """Deployment environment."""
    LOCAL = "local"
    STAGING = "staging"
    PRODUCTION = "production"


class StorageBackend(Enum):
    """Storage backend type."""
    LOCAL = "local"
    S3 = "s3"
    HYBRID = "hybrid"  # Local cache + S3 remote


class EmbeddingProvider(Enum):
    """Embedding model provider."""
    OLLAMA = "ollama"
    OPENAI = "openai"
    BEDROCK = "bedrock"  # AWS Bedrock
    SAGEMAKER = "sagemaker"  # AWS SageMaker


@dataclass
class RetryPolicy:
    """Configuration for retry logic."""
    max_attempts: int = 3
    initial_delay_ms: int = 100
    max_delay_ms: int = 30000
    exponential_base: float = 2.0
    jitter_enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StorageConfig:
    """Storage backend configuration."""
    backend: StorageBackend = StorageBackend.LOCAL
    local_path: str = "./knowledge_base"
    s3_bucket: Optional[str] = None
    s3_prefix: str = "knowledge_base/"
    s3_region: Optional[str] = None
    cache_locally: bool = True
    max_cache_size_gb: float = 5.0

    def validate(self) -> tuple[bool, str]:
        """Validate storage configuration."""
        if self.backend == StorageBackend.S3 and not self.s3_bucket:
            return False, "S3 bucket required when using S3 backend"
        if self.backend in [StorageBackend.S3, StorageBackend.HYBRID]:
            if not self.s3_region:
                return False, "S3 region required for AWS storage"
        return True, ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "backend": self.backend.value,
            "local_path": self.local_path,
            "s3_bucket": self.s3_bucket,
            "s3_prefix": self.s3_prefix,
            "s3_region": self.s3_region,
            "cache_locally": self.cache_locally,
            "max_cache_size_gb": self.max_cache_size_gb,
        }


@dataclass
class EmbeddingConfig:
    """Embedding provider configuration."""
    provider: EmbeddingProvider = EmbeddingProvider.OLLAMA
    model: str = "nomic-embed-text"
    dimension: int = 768
    timeout_seconds: int = 60
    batch_size: int = 32
    cache_embeddings: bool = True

    # Provider-specific settings
    ollama_url: Optional[str] = None
    openai_api_key: Optional[str] = None
    bedrock_model_id: Optional[str] = None
    bedrock_region: Optional[str] = None

    def validate(self) -> tuple[bool, str]:
        """Validate embedding configuration."""
        if self.provider == EmbeddingProvider.OLLAMA and not self.ollama_url:
            return False, "Ollama URL required when using Ollama provider"
        if self.provider == EmbeddingProvider.OPENAI and not self.openai_api_key:
            return False, "OpenAI API key required"
        if self.provider == EmbeddingProvider.BEDROCK and not self.bedrock_region:
            return False, "Bedrock region required"
        if self.dimension not in [384, 768, 1536]:
            logger.warning(f"Non-standard embedding dimension: {self.dimension}")
        return True, ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider": self.provider.value,
            "model": self.model,
            "dimension": self.dimension,
            "timeout_seconds": self.timeout_seconds,
            "batch_size": self.batch_size,
            "cache_embeddings": self.cache_embeddings,
        }


@dataclass
class KnowledgeBaseConfig:
    """Knowledge Base configuration."""
    storage: StorageConfig = field(default_factory=StorageConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    
    domain_table: str = "domain_kb"
    testcase_table: str = "testcase_kb"
    
    similarity_threshold: float = 0.85
    domain_min_similarity: float = 0.55
    domain_candidate_multiplier: int = 4
    
    chunk_size: int = 1800
    chunk_overlap: int = 250
    max_chunk_count: int = 1000  # Prevent huge documents from overwhelming system
    
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    enable_validation: bool = True
    enable_compression: bool = False

    def validate(self) -> tuple[bool, str]:
        """Validate all configurations."""
        valid, msg = self.storage.validate()
        if not valid:
            return False, f"Storage config error: {msg}"
        
        valid, msg = self.embedding.validate()
        if not valid:
            return False, f"Embedding config error: {msg}"
        
        if self.chunk_size < 100:
            return False, "chunk_size must be >= 100"
        if self.chunk_overlap >= self.chunk_size:
            return False, "chunk_overlap must be < chunk_size"
        
        return True, ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "storage": self.storage.to_dict(),
            "embedding": self.embedding.to_dict(),
            "domain_table": self.domain_table,
            "testcase_table": self.testcase_table,
            "similarity_threshold": self.similarity_threshold,
            "domain_min_similarity": self.domain_min_similarity,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "max_chunk_count": self.max_chunk_count,
        }


class EnhancedConfig:
    """
    Enhanced configuration manager with AWS support.
    Detects environment and loads appropriate config.
    """

    def __init__(self):
        """Initialize configuration from environment."""
        self.environment = self._detect_environment()
        self.kb_config = self._load_kb_config()
        self.retry_policy = self.kb_config.retry_policy
        
        logger.info(f"Configuration loaded for {self.environment.value} environment")
        self._log_config_summary()

    @staticmethod
    def _detect_environment() -> Environment:
        """Detect deployment environment from env vars."""
        env = os.getenv("DEPLOY_ENV", "local").lower()
        try:
            return Environment[env.upper()]
        except KeyError:
            logger.warning(f"Unknown environment '{env}', defaulting to LOCAL")
            return Environment.LOCAL

    @staticmethod
    def _get_storage_backend() -> StorageBackend:
        """Determine storage backend."""
        backend = os.getenv("STORAGE_BACKEND", "local").lower()
        try:
            return StorageBackend[backend.upper()]
        except KeyError:
            logger.warning(f"Unknown storage backend '{backend}', using LOCAL")
            return StorageBackend.LOCAL

    @staticmethod
    def _get_embedding_provider() -> EmbeddingProvider:
        """Determine embedding provider."""
        provider = os.getenv("EMBEDDING_PROVIDER", "ollama").lower()
        try:
            return EmbeddingProvider[provider.upper()]
        except KeyError:
            logger.warning(f"Unknown embedding provider '{provider}', using OLLAMA")
            return EmbeddingProvider.OLLAMA

    def _load_kb_config(self) -> KnowledgeBaseConfig:
        """Load KB configuration from environment."""
        storage_backend = self._get_storage_backend()
        
        storage_config = StorageConfig(
            backend=storage_backend,
            local_path=os.getenv("KB_LOCAL_PATH", "./knowledge_base"),
            s3_bucket=os.getenv("KB_S3_BUCKET"),
            s3_prefix=os.getenv("KB_S3_PREFIX", "knowledge_base/"),
            s3_region=os.getenv("AWS_REGION", "us-east-1"),
            cache_locally=os.getenv("KB_CACHE_LOCALLY", "true").lower() == "true",
            max_cache_size_gb=float(os.getenv("KB_CACHE_SIZE_GB", "5.0")),
        )

        embedding_provider = self._get_embedding_provider()
        embedding_config = EmbeddingConfig(
            provider=embedding_provider,
            model=os.getenv("EMBEDDING_MODEL", "nomic-embed-text"),
            dimension=int(os.getenv("EMBEDDING_DIMENSION", "768")),
            timeout_seconds=int(os.getenv("EMBEDDING_TIMEOUT", "60")),
            batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "32")),
            ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            bedrock_model_id=os.getenv("BEDROCK_MODEL_ID"),
            bedrock_region=os.getenv("AWS_REGION", "us-east-1"),
        )

        kb_config = KnowledgeBaseConfig(
            storage=storage_config,
            embedding=embedding_config,
            domain_table=os.getenv("KB_DOMAIN_TABLE", "domain_kb"),
            testcase_table=os.getenv("KB_TESTCASE_TABLE", "testcase_kb"),
            similarity_threshold=float(os.getenv("KB_SIMILARITY_THRESHOLD", "0.85")),
            domain_min_similarity=float(os.getenv("KB_DOMAIN_MIN_SIMILARITY", "0.55")),
            domain_candidate_multiplier=int(os.getenv("KB_CANDIDATE_MULTIPLIER", "4")),
            chunk_size=int(os.getenv("KB_CHUNK_SIZE", "1800")),
            chunk_overlap=int(os.getenv("KB_CHUNK_OVERLAP", "250")),
            max_chunk_count=int(os.getenv("KB_MAX_CHUNK_COUNT", "1000")),
            enable_validation=os.getenv("KB_ENABLE_VALIDATION", "true").lower() == "true",
            enable_compression=os.getenv("KB_ENABLE_COMPRESSION", "false").lower() == "true",
        )

        valid, msg = kb_config.validate()
        if not valid:
            raise ValueError(f"Invalid KB configuration: {msg}")

        return kb_config

    def _log_config_summary(self):
        """Log configuration summary for debugging."""
        logger.info("=== Configuration Summary ===")
        logger.info(f"Environment: {self.environment.value}")
        logger.info(f"Storage Backend: {self.kb_config.storage.backend.value}")
        logger.info(f"Embedding Provider: {self.kb_config.embedding.provider.value}")
        logger.info(f"Chunk Size: {self.kb_config.chunk_size}")
        logger.info(f"Retry Policy: max_attempts={self.retry_policy.max_attempts}")

    def get_kb_config(self) -> KnowledgeBaseConfig:
        """Get KB configuration."""
        return self.kb_config

    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment == Environment.PRODUCTION

    def is_aws(self) -> bool:
        """Check if using AWS storage."""
        return self.kb_config.storage.backend in [StorageBackend.S3, StorageBackend.HYBRID]

    def export_config(self) -> Dict[str, Any]:
        """Export configuration as dictionary."""
        return {
            "environment": self.environment.value,
            "kb_config": self.kb_config.to_dict(),
        }


# Global config instance
_config_instance: Optional[EnhancedConfig] = None


def get_config() -> EnhancedConfig:
    """Get or create global config instance."""
    global _config_instance
    if _config_instance is None:
        _config_instance = EnhancedConfig()
    return _config_instance


def reload_config() -> EnhancedConfig:
    """Reload configuration (useful for testing)."""
    global _config_instance
    _config_instance = EnhancedConfig()
    return _config_instance
