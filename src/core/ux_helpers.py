"""
UX Helper Utilities for Better User Experience

Provides:
- User-friendly error messages
- Progress tracking UI helpers
- Status indicators
- Operation feedback formatting
"""

from typing import Optional, List, Dict, Any
from enum import Enum
from dataclasses import dataclass
from datetime import datetime


class OperationStatus(Enum):
    """Operation status for user feedback."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    CANCELLED = "cancelled"


@dataclass
class UXMessage:
    """User-facing message."""
    status: OperationStatus
    title: str
    message: str
    details: Optional[str] = None
    icon: Optional[str] = None
    progress_percent: int = 0
    actionable: bool = False
    action_label: Optional[str] = None
    dismissible: bool = True


class ErrorMessages:
    """User-friendly error messages."""

    # Validation errors
    VALIDATION = {
        "empty_content": "Please provide content to upload",
        "invalid_file_type": "File type not supported. Supported types: PDF, Word, Excel, CSV, JSON, YAML, Text",
        "file_too_large": "File is too large. Maximum file size: 100 MB",
        "content_too_short": "Content is too short. Minimum 10 characters required",
        "invalid_metadata": "Some metadata is invalid. Please check category, component, and source fields",
    }

    # Storage errors
    STORAGE = {
        "upload_failed": "Failed to upload file. Please try again.",
        "s3_access_denied": "Cannot access S3 storage. Check AWS credentials and permissions.",
        "s3_bucket_not_found": "S3 bucket not found. Check bucket name and region.",
        "local_disk_full": "Local storage is full. Please clean up space and try again.",
        "permission_denied": "Permission denied. Check file permissions.",
    }

    # Embedding errors
    EMBEDDING = {
        "embedding_failed": "Failed to generate embeddings. The model server may be offline.",
        "ollama_timeout": "Embedding generation timed out. Try again or use a faster model.",
        "rate_limited": "Rate limited. Please wait before trying again.",
        "dimension_mismatch": "Embedding dimension mismatch. Check model configuration.",
    }

    # Network errors
    NETWORK = {
        "connection_timeout": "Connection timed out. Check your internet connection.",
        "service_unavailable": "Service temporarily unavailable. Please try again later.",
        "invalid_credentials": "Invalid credentials. Check JIRA/AWS configuration.",
    }

    # Generic
    GENERIC = {
        "unknown_error": "An unexpected error occurred. Please try again.",
        "retry_failed": "Operation failed after multiple retries. Please try again later.",
        "cancelled": "Operation was cancelled.",
    }

    @staticmethod
    def get_friendly_message(error_category: str, error_key: str, details: str = "") -> str:
        """Get friendly error message."""
        messages = getattr(ErrorMessages, error_category.upper(), ErrorMessages.GENERIC)
        message = messages.get(error_key, ErrorMessages.GENERIC["unknown_error"])
        
        if details:
            return f"{message}\n\nDetails: {details}"
        return message


class ProgressTracker:
    """Track and format progress for UI display."""

    def __init__(self, total_items: int, operation_name: str = "Processing"):
        self.total_items = total_items
        self.operation_name = operation_name
        self.current_item = 0
        self.current_step = ""
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def update(self, current_item: int, step: str = ""):
        """Update progress."""
        self.current_item = min(current_item, self.total_items)
        self.current_step = step

    def add_error(self, error: str):
        """Add error message."""
        self.errors.append(error)

    def add_warning(self, warning: str):
        """Add warning message."""
        self.warnings.append(warning)

    def get_percentage(self) -> int:
        """Get progress percentage."""
        if self.total_items == 0:
            return 0
        return int((self.current_item / self.total_items) * 100)

    def get_message(self) -> str:
        """Get progress message for UI."""
        percent = self.get_percentage()
        
        if self.current_step:
            return f"{self.operation_name}: {self.current_item}/{self.total_items} ({percent}%) - {self.current_step}"
        else:
            return f"{self.operation_name}: {self.current_item}/{self.total_items} ({percent}%)"

    def get_ux_message(self) -> UXMessage:
        """Get UX message."""
        if self.get_percentage() == 100:
            status = OperationStatus.SUCCESS if not self.errors else OperationStatus.WARNING
        else:
            status = OperationStatus.IN_PROGRESS

        title = f"{self.operation_name}: {self.get_percentage()}%"
        
        details = []
        if self.warnings:
            details.append(f"Warnings: {len(self.warnings)}")
        if self.errors:
            details.append(f"Errors: {len(self.errors)}")

        return UXMessage(
            status=status,
            title=title,
            message=self.get_message(),
            details="\n".join(details) if details else None,
            progress_percent=self.get_percentage(),
        )


class StatusIndicators:
    """Generate status indicator strings/emojis."""

    ICONS = {
        OperationStatus.PENDING: "⏳",
        OperationStatus.IN_PROGRESS: "⚙️",
        OperationStatus.SUCCESS: "✅",
        OperationStatus.WARNING: "⚠️",
        OperationStatus.ERROR: "❌",
        OperationStatus.CANCELLED: "🚫",
    }

    COLORS = {
        OperationStatus.PENDING: "#666",
        OperationStatus.IN_PROGRESS: "#0066CC",
        OperationStatus.SUCCESS: "#00AA00",
        OperationStatus.WARNING: "#CCAA00",
        OperationStatus.ERROR: "#CC0000",
        OperationStatus.CANCELLED: "#993333",
    }

    @staticmethod
    def get_icon(status: OperationStatus) -> str:
        """Get icon for status."""
        return StatusIndicators.ICONS.get(status, "❓")

    @staticmethod
    def get_color(status: OperationStatus) -> str:
        """Get color for status."""
        return StatusIndicators.COLORS.get(status, "#999")

    @staticmethod
    def format_status_badge(status: OperationStatus, label: str = "") -> str:
        """Format status badge string."""
        icon = StatusIndicators.get_icon(status)
        label = label or status.value.replace("_", " ").title()
        return f"{icon} {label}"


class OperationSummary:
    """Summary of operation results."""

    def __init__(self, operation_name: str):
        self.operation_name = operation_name
        self.start_time = datetime.now()
        self.total_items = 0
        self.successful_items = 0
        self.failed_items = 0
        self.warnings: List[str] = []
        self.error_items: List[Dict[str, Any]] = []

    def finalize(self):
        """Mark operation as complete."""
        self.duration_seconds = (datetime.now() - self.start_time).total_seconds()

    def get_summary_message(self) -> str:
        """Get summary message."""
        total = self.successful_items + self.failed_items
        
        if self.failed_items == 0:
            return (
                f"✅ {self.operation_name} completed successfully\n"
                f"   {self.successful_items} items processed in {self.duration_seconds:.1f}s"
            )
        else:
            return (
                f"⚠️ {self.operation_name} completed with issues\n"
                f"   ✅ Success: {self.successful_items}\n"
                f"   ❌ Failed: {self.failed_items}\n"
                f"   ⏱️ Duration: {self.duration_seconds:.1f}s"
            )

    def get_ux_message(self) -> UXMessage:
        """Get UX message."""
        status = (
            OperationStatus.SUCCESS if self.failed_items == 0
            else OperationStatus.WARNING if self.successful_items > 0
            else OperationStatus.ERROR
        )

        details = []
        if self.warnings:
            details.extend(self.warnings[:3])  # Show first 3 warnings
        
        if len(self.warnings) > 3:
            details.append(f"... and {len(self.warnings) - 3} more warnings")

        return UXMessage(
            status=status,
            title=f"{self.operation_name}: {status.value.replace('_', ' ').title()}",
            message=self.get_summary_message(),
            details="\n".join(details) if details else None,
            dismissible=True,
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "operation": self.operation_name,
            "total_items": self.total_items,
            "successful_items": self.successful_items,
            "failed_items": self.failed_items,
            "duration_seconds": self.duration_seconds,
            "warnings": self.warnings,
            "error_items": self.error_items,
        }


class BatchOperationUI:
    """UI helper for batch operations with progress tracking."""

    def __init__(self, operation_name: str, total_items: int):
        self.operation_name = operation_name
        self.tracker = ProgressTracker(total_items, operation_name)
        self.summary = OperationSummary(operation_name)
        self.summary.total_items = total_items

    def process_item(self, item_index: int, item_name: str, success: bool, error_msg: str = ""):
        """Process single item."""
        self.tracker.update(item_index + 1, f"Processing: {item_name}")
        
        if success:
            self.summary.successful_items += 1
        else:
            self.summary.failed_items += 1
            self.tracker.add_error(f"{item_name}: {error_msg}")
            self.summary.error_items.append({
                "name": item_name,
                "error": error_msg,
            })

    def get_current_ux_message(self) -> UXMessage:
        """Get current progress message."""
        return self.tracker.get_ux_message()

    def finalize(self) -> OperationSummary:
        """Finalize operation."""
        self.summary.finalize()
        return self.summary

    def get_final_ux_message(self) -> UXMessage:
        """Get final result message."""
        return self.summary.get_ux_message()
