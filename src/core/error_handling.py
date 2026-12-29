"""
Robust Error Handling, Retry Logic, and Health Monitoring

Provides:
- Custom exception hierarchy
- Exponential backoff retry mechanism  
- Circuit breaker pattern
- Health check system
- User-friendly error messages
"""

import time
import random
from datetime import datetime, timedelta
from typing import Callable, TypeVar, Optional, Tuple, Dict, Any, List
from functools import wraps
from enum import Enum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from loguru import logger

T = TypeVar('T')


class ErrorSeverity(Enum):
    """Error severity levels."""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class ErrorCategory(Enum):
    """Error categories for better handling."""
    VALIDATION = "validation"
    STORAGE = "storage"
    EMBEDDING = "embedding"
    NETWORK = "network"
    CONFIGURATION = "configuration"
    RESOURCE = "resource"
    PERMISSION = "permission"
    UNKNOWN = "unknown"


@dataclass
class ErrorContext:
    """Context information for errors."""
    category: ErrorCategory
    severity: ErrorSeverity
    user_message: str  # User-friendly message
    technical_message: str  # Detailed technical info
    recoverable: bool  # Can operation be retried
    timestamp: datetime = field(default_factory=datetime.now)
    retry_count: int = 0
    context_data: Dict[str, Any] = field(default_factory=dict)


class SentinelException(Exception):
    """Base exception for all Sentinel errors."""
    
    def __init__(self, message: str, context: ErrorContext = None):
        self.message = message
        self.context = context or ErrorContext(
            category=ErrorCategory.UNKNOWN,
            severity=ErrorSeverity.ERROR,
            user_message=message,
            technical_message=message,
            recoverable=True,
        )
        super().__init__(self.message)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging/API responses."""
        return {
            "error": self.__class__.__name__,
            "message": self.message,
            "category": self.context.category.value,
            "severity": self.context.severity.value,
            "user_message": self.context.user_message,
            "recoverable": self.context.recoverable,
            "timestamp": self.context.timestamp.isoformat(),
            "retry_count": self.context.retry_count,
        }


class ValidationError(SentinelException):
    """Data validation error."""
    pass


class StorageError(SentinelException):
    """Storage operation error."""
    pass


class EmbeddingError(SentinelException):
    """Embedding generation error."""
    pass


class NetworkError(SentinelException):
    """Network connectivity error."""
    pass


class ConfigurationError(SentinelException):
    """Configuration error."""
    pass


class ResourceError(SentinelException):
    """Resource (memory, disk, etc.) error."""
    pass


def retry_with_backoff(
    max_attempts: int = 3,
    initial_delay_ms: int = 100,
    max_delay_ms: int = 30000,
    exponential_base: float = 2.0,
    jitter_enabled: bool = True,
    retryable_exceptions: Tuple[type, ...] = (Exception,),
):
    """
    Decorator for retry logic with exponential backoff.
    
    Args:
        max_attempts: Maximum number of retry attempts
        initial_delay_ms: Initial delay in milliseconds
        max_delay_ms: Maximum delay between retries
        exponential_base: Base for exponential calculation
        jitter_enabled: Add random jitter to delays
        retryable_exceptions: Exception types that trigger retry
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exception = None
            
            for attempt in range(1, max_attempts + 1):
                try:
                    result = func(*args, **kwargs)
                    if attempt > 1:
                        logger.info(f"{func.__name__} succeeded on attempt {attempt}")
                    return result
                    
                except retryable_exceptions as e:
                    last_exception = e
                    
                    if attempt >= max_attempts:
                        logger.error(f"{func.__name__} failed after {max_attempts} attempts")
                        raise
                    
                    # Calculate backoff
                    delay_ms = min(
                        initial_delay_ms * (exponential_base ** (attempt - 1)),
                        max_delay_ms
                    )
                    
                    if jitter_enabled:
                        delay_ms *= (0.5 + random.random())
                    
                    logger.warning(
                        f"{func.__name__} attempt {attempt} failed, retrying in {delay_ms:.0f}ms: {e}"
                    )
                    time.sleep(delay_ms / 1000.0)
            
            raise last_exception
        
        return wrapper
    return decorator


@dataclass
class CircuitBreakerState:
    """Circuit breaker state."""
    status: str = "closed"  # closed, open, half_open
    failure_count: int = 0
    last_failure_time: Optional[datetime] = None
    total_calls: int = 0
    total_failures: int = 0


class CircuitBreaker:
    """
    Circuit breaker pattern implementation.
    Prevents cascading failures by stopping calls to failing service.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout_seconds: int = 60,
        success_threshold: int = 2,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.success_threshold = success_threshold
        self.state = CircuitBreakerState()
        self.last_failure_time = None

    def call(self, func: Callable[..., T], *args, **kwargs) -> T:
        """Execute function with circuit breaker protection."""
        if self.state.status == "open":
            if self._should_attempt_reset():
                self.state.status = "half_open"
                logger.info(f"Circuit breaker '{self.name}' attempting recovery")
            else:
                raise RuntimeError(
                    f"Circuit breaker '{self.name}' is open. Service unavailable."
                )

        try:
            result = func(*args, **kwargs)
            self._record_success()
            return result
        except Exception as e:
            self._record_failure()
            raise

    def _record_success(self):
        """Record successful call."""
        self.state.total_calls += 1
        
        if self.state.status == "half_open":
            self.state.failure_count += 1
            if self.state.failure_count >= self.success_threshold:
                self.state.status = "closed"
                self.state.failure_count = 0
                logger.info(f"Circuit breaker '{self.name}' closed (recovered)")

    def _record_failure(self):
        """Record failed call."""
        self.state.total_calls += 1
        self.state.total_failures += 1
        self.state.failure_count += 1
        self.state.last_failure_time = datetime.now()
        self.last_failure_time = datetime.now()

        if self.state.failure_count >= self.failure_threshold:
            self.state.status = "open"
            logger.error(
                f"Circuit breaker '{self.name}' opened after {self.state.failure_count} failures"
            )

    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt recovery."""
        if not self.last_failure_time:
            return True
        elapsed = (datetime.now() - self.last_failure_time).total_seconds()
        return elapsed >= self.recovery_timeout_seconds

    def get_status(self) -> Dict[str, Any]:
        """Get circuit breaker status."""
        return {
            "name": self.name,
            "status": self.state.status,
            "failure_count": self.state.failure_count,
            "total_calls": self.state.total_calls,
            "total_failures": self.state.total_failures,
            "last_failure": self.state.last_failure_time.isoformat() if self.state.last_failure_time else None,
        }


@dataclass
class HealthCheckResult:
    """Result of a health check."""
    name: str
    healthy: bool
    message: str
    timestamp: datetime = field(default_factory=datetime.now)
    duration_ms: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


class HealthCheck(ABC):
    """Abstract base for health checks."""

    @abstractmethod
    def check(self) -> HealthCheckResult:
        """Perform health check."""
        pass


class HealthMonitor:
    """
    Monitors health of system components.
    Aggregates multiple health checks.
    """

    def __init__(self):
        self.checks: Dict[str, HealthCheck] = {}
        self.results: Dict[str, HealthCheckResult] = {}
        self.last_check_time: Optional[datetime] = None

    def register_check(self, name: str, check: HealthCheck):
        """Register a health check."""
        self.checks[name] = check
        logger.info(f"Registered health check: {name}")

    def run_checks(self) -> Dict[str, HealthCheckResult]:
        """Run all health checks."""
        results = {}
        
        for name, check in self.checks.items():
            try:
                result = check.check()
                results[name] = result
                status = "✓" if result.healthy else "✗"
                logger.info(f"Health check '{name}': {status} ({result.duration_ms:.0f}ms)")
            except Exception as e:
                results[name] = HealthCheckResult(
                    name=name,
                    healthy=False,
                    message=f"Check failed: {e}",
                )
                logger.error(f"Health check '{name}' failed: {e}")

        self.results = results
        self.last_check_time = datetime.now()
        return results

    def is_healthy(self) -> bool:
        """Check if all systems are healthy."""
        return all(result.healthy for result in self.results.values())

    def get_status(self) -> Dict[str, Any]:
        """Get overall health status."""
        return {
            "healthy": self.is_healthy(),
            "last_check": self.last_check_time.isoformat() if self.last_check_time else None,
            "checks": {
                name: {
                    "healthy": result.healthy,
                    "message": result.message,
                    "duration_ms": result.duration_ms,
                }
                for name, result in self.results.items()
            },
        }

    def get_unhealthy_checks(self) -> List[HealthCheckResult]:
        """Get list of unhealthy checks."""
        return [r for r in self.results.values() if not r.healthy]


# Global health monitor
_health_monitor: Optional[HealthMonitor] = None


def get_health_monitor() -> HealthMonitor:
    """Get or create global health monitor."""
    global _health_monitor
    if _health_monitor is None:
        _health_monitor = HealthMonitor()
    return _health_monitor


def error_context(
    category: ErrorCategory = ErrorCategory.UNKNOWN,
    severity: ErrorSeverity = ErrorSeverity.ERROR,
    user_message: str = "An error occurred",
    recoverable: bool = True,
):
    """Decorator to wrap function with error context."""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            try:
                return func(*args, **kwargs)
            except SentinelException:
                raise
            except Exception as e:
                ctx = ErrorContext(
                    category=category,
                    severity=severity,
                    user_message=user_message,
                    technical_message=str(e),
                    recoverable=recoverable,
                )
                raise SentinelException(user_message, ctx)
        return wrapper
    return decorator
