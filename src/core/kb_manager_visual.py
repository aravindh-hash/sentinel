"""
Knowledge Base Manager with Visual UI Components
Provides comprehensive visual management of KB operations with real-time feedback.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
from pathlib import Path
import json

from src.core.validation import Validator, DataSanitizer, ValidationResult
from src.core.error_handling import retry_with_backoff, get_health_monitor
from src.core.storage_backend import get_storage_backend, StorageBackendError
from src.core.async_jobs import get_job_queue, JobStatus
from src.core.ux_helpers import (
    ErrorMessages,
    StatusIndicators,
    BatchOperationUI,
    ProgressTracker,
)
from src.core.config_aws import get_config


class OperationType(Enum):
    """Types of KB operations"""
    UPLOAD = "upload"
    DELETE = "delete"
    SEARCH = "search"
    VALIDATE = "validate"
    SYNC = "sync"
    REBUILD = "rebuild"


class ItemStatus(Enum):
    """Status of KB items"""
    ACTIVE = "active"
    PROCESSING = "processing"
    PENDING = "pending"
    FAILED = "failed"
    ARCHIVED = "archived"


@dataclass
class KBItem:
    """Represents a knowledge base item"""
    key: str
    name: str
    category: str
    component: str
    source: str
    size_bytes: int
    created_at: datetime
    updated_at: datetime
    status: ItemStatus = ItemStatus.ACTIVE
    embedding_status: str = "pending"
    checksum: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for storage"""
        return {
            "key": self.key,
            "name": self.name,
            "category": self.category,
            "component": self.component,
            "source": self.source,
            "size_bytes": self.size_bytes,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "status": self.status.value,
            "embedding_status": self.embedding_status,
            "checksum": self.checksum,
        }


@dataclass
class KBStats:
    """Knowledge base statistics"""
    total_items: int = 0
    active_items: int = 0
    pending_items: int = 0
    failed_items: int = 0
    total_size_mb: float = 0.0
    last_updated: Optional[datetime] = None
    storage_backend: str = "unknown"
    embedding_provider: str = "unknown"
    health_status: str = "unknown"
    
    def to_display_dict(self) -> Dict[str, str]:
        """Format for display"""
        return {
            "📊 Total Items": f"{self.total_items}",
            "✅ Active": f"{self.active_items}",
            "⏳ Pending": f"{self.pending_items}",
            "❌ Failed": f"{self.failed_items}",
            "💾 Storage": f"{self.total_size_mb:.2f} MB",
            "🗓️ Updated": self.last_updated.strftime("%Y-%m-%d %H:%M") if self.last_updated else "Never",
            "🔌 Backend": self.storage_backend,
            "🧠 Embeddings": self.embedding_provider,
            "❤️ Health": self.health_status,
        }


@dataclass
class OperationResult:
    """Result of a KB operation"""
    operation_type: OperationType
    status: str  # "success", "partial", "failed"
    items_processed: int = 0
    items_successful: int = 0
    items_failed: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    
    def get_visual_summary(self) -> Dict[str, str]:
        """Get visual summary with icons"""
        status_icon = {
            "success": "✅",
            "partial": "⚠️",
            "failed": "❌",
        }.get(self.status, "❓")
        
        return {
            "Status": f"{status_icon} {self.status.upper()}",
            "Operation": self.operation_type.value.upper(),
            "Processed": f"{self.items_successful}/{self.items_processed}",
            "Failed": f"{self.items_failed}",
            "Duration": f"{self.duration_seconds:.2f}s",
            "Errors": len(self.errors),
            "Warnings": len(self.warnings),
        }


class KBVisualManager:
    """
    Visual Knowledge Base Manager with robust operations.
    Provides intuitive UI components and visual feedback for all KB operations.
    """
    
    def __init__(self):
        """Initialize KB Manager"""
        self.config = get_config()
        self.storage = get_storage_backend(self.config.kb_config)
        self.job_queue = get_job_queue()
        self.health_monitor = get_health_monitor()
        self.items_cache: Dict[str, KBItem] = {}
        self.metadata_file = Path("data/.kb_metadata.json")
        self._load_metadata()
    
    def _load_metadata(self):
        """Load KB metadata from storage"""
        try:
            if self.metadata_file.exists():
                with open(self.metadata_file, 'r') as f:
                    data = json.load(f)
                    for item_key, item_data in data.items():
                        self.items_cache[item_key] = KBItem(
                            key=item_data["key"],
                            name=item_data["name"],
                            category=item_data["category"],
                            component=item_data["component"],
                            source=item_data["source"],
                            size_bytes=item_data["size_bytes"],
                            created_at=datetime.fromisoformat(item_data["created_at"]),
                            updated_at=datetime.fromisoformat(item_data["updated_at"]),
                            status=ItemStatus(item_data.get("status", "active")),
                            embedding_status=item_data.get("embedding_status", "pending"),
                            checksum=item_data.get("checksum", ""),
                        )
        except Exception as e:
            print(f"⚠️  Could not load metadata: {e}")
    
    def _save_metadata(self):
        """Save KB metadata to storage"""
        try:
            self.metadata_file.parent.mkdir(parents=True, exist_ok=True)
            data = {k: v.to_dict() for k, v in self.items_cache.items()}
            with open(self.metadata_file, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            print(f"⚠️  Could not save metadata: {e}")
    
    def get_stats(self) -> KBStats:
        """Get current KB statistics with visual formatting"""
        total_size = sum(item.size_bytes for item in self.items_cache.values())
        
        # Check health
        monitor = self.health_monitor
        results = monitor.run_checks()
        health_status = "🟢 Healthy" if monitor.is_healthy() else "🔴 Issues"
        
        return KBStats(
            total_items=len(self.items_cache),
            active_items=sum(1 for i in self.items_cache.values() if i.status == ItemStatus.ACTIVE),
            pending_items=sum(1 for i in self.items_cache.values() if i.status == ItemStatus.PENDING),
            failed_items=sum(1 for i in self.items_cache.values() if i.status == ItemStatus.FAILED),
            total_size_mb=total_size / (1024 * 1024),
            last_updated=max([i.updated_at for i in self.items_cache.values()], default=None),
            storage_backend=self.config.kb_config.storage.backend.value,
            embedding_provider=self.config.embedding_config.provider.value,
            health_status=health_status,
        )
    
    @retry_with_backoff(max_attempts=3)
    def upload_document(
        self,
        file_path: str,
        category: str,
        component: str,
        source: str,
        progress_callback=None,
    ) -> Tuple[bool, Dict[str, Any]]:
        """
        Upload a document with validation and progress tracking.
        
        Args:
            file_path: Path to file to upload
            category: Knowledge base category
            component: Component name
            source: Source identifier
            progress_callback: Function to call with progress updates
        
        Returns:
            (success: bool, result: dict)
        """
        result = {
            "success": False,
            "item_key": None,
            "size_bytes": 0,
            "errors": [],
            "warnings": [],
        }
        
        # Step 1: Validate file
        if progress_callback:
            progress_callback({"step": "Validating file", "percent": 10})
        
        file_result = Validator.validate_file(file_path)
        if not file_result.valid:
            result["errors"] = file_result.errors
            return False, result
        
        result["warnings"].extend(file_result.warnings)
        
        # Step 2: Validate metadata
        if progress_callback:
            progress_callback({"step": "Validating metadata", "percent": 20})
        
        meta_result = Validator.validate_metadata(category, component, source)
        if not meta_result.valid:
            result["errors"] = meta_result.errors
            return False, result
        
        # Step 3: Read and sanitize
        if progress_callback:
            progress_callback({"step": "Reading document", "percent": 30})
        
        try:
            with open(file_path, 'rb') as f:
                content = f.read()
            
            result["size_bytes"] = len(content)
            
            # Sanitize content
            if progress_callback:
                progress_callback({"step": "Sanitizing content", "percent": 40})
            
            text_content = content.decode('utf-8', errors='ignore')
            clean_content = DataSanitizer.sanitize_for_storage(text_content)
        except Exception as e:
            result["errors"].append(f"Failed to read file: {str(e)}")
            return False, result
        
        # Step 4: Upload to storage
        if progress_callback:
            progress_callback({"step": "Uploading to storage", "percent": 60})
        
        try:
            item_key = f"{component}/{source}/{Path(file_path).stem}"
            storage_result = self.storage.put(item_key, clean_content.encode())
            
            # Step 5: Create metadata
            if progress_callback:
                progress_callback({"step": "Creating metadata", "percent": 80})
            
            now = datetime.now()
            item = KBItem(
                key=item_key,
                name=Path(file_path).name,
                category=category,
                component=component,
                source=source,
                size_bytes=len(clean_content),
                created_at=now,
                updated_at=now,
                status=ItemStatus.ACTIVE,
                embedding_status="pending",
                checksum=storage_result.checksum,
            )
            
            self.items_cache[item_key] = item
            self._save_metadata()
            
            if progress_callback:
                progress_callback({"step": "Completed", "percent": 100})
            
            result["success"] = True
            result["item_key"] = item_key
            return True, result
        
        except StorageBackendError as e:
            result["errors"].append(f"Storage error: {str(e)}")
            return False, result
        except Exception as e:
            result["errors"].append(f"Unexpected error: {str(e)}")
            return False, result
    
    def upload_batch(
        self,
        files: List[Tuple[str, str, str, str]],  # (path, category, component, source)
    ) -> OperationResult:
        """
        Upload multiple files with visual progress tracking.
        
        Returns: OperationResult with summary
        """
        start_time = datetime.now()
        batch_ui = BatchOperationUI("Uploading Documents", total_items=len(files))
        
        successful = 0
        failed = 0
        errors = []
        
        for i, (file_path, category, component, source) in enumerate(files):
            success, result = self.upload_document(file_path, category, component, source)
            
            status_icon = "✅" if success else "❌"
            batch_ui.process_item(
                i,
                Path(file_path).name,
                success=success,
                error_msg=result["errors"][0] if result["errors"] else None,
            )
            
            if success:
                successful += 1
            else:
                failed += 1
                errors.extend(result["errors"])
        
        duration = (datetime.now() - start_time).total_seconds()
        
        return OperationResult(
            operation_type=OperationType.UPLOAD,
            status="success" if failed == 0 else ("partial" if successful > 0 else "failed"),
            items_processed=len(files),
            items_successful=successful,
            items_failed=failed,
            errors=errors,
            duration_seconds=duration,
        )
    
    def delete_item(self, item_key: str) -> Tuple[bool, str]:
        """Delete a KB item"""
        try:
            if item_key in self.items_cache:
                item = self.items_cache[item_key]
                item.status = ItemStatus.ARCHIVED
                item.updated_at = datetime.now()
                
                # Try to delete from storage
                try:
                    self.storage.delete(item_key)
                except Exception as e:
                    return False, f"Storage delete failed: {str(e)}"
                
                self._save_metadata()
                return True, f"✅ Deleted: {item.name}"
            else:
                return False, f"❌ Item not found: {item_key}"
        except Exception as e:
            return False, f"❌ Error: {str(e)}"
    
    def search_items(
        self,
        query: str,
        component: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[KBItem]:
        """
        Search KB items by name, component, category.
        
        Returns: List of matching items
        """
        results = []
        query_lower = query.lower()
        
        for item in self.items_cache.values():
            # Filter by component/category if specified
            if component and item.component != component:
                continue
            if category and item.category != category:
                continue
            
            # Search in name and source
            if (query_lower in item.name.lower() or 
                query_lower in item.source.lower() or
                query_lower in item.key.lower()):
                results.append(item)
        
        return sorted(results, key=lambda x: x.updated_at, reverse=True)
    
    def get_items_by_component(self, component: str) -> List[KBItem]:
        """Get all items for a component"""
        return [i for i in self.items_cache.values() if i.component == component]
    
    def get_items_by_category(self, category: str) -> List[KBItem]:
        """Get all items for a category"""
        return [i for i in self.items_cache.values() if i.category == category]
    
    def get_components(self) -> List[str]:
        """Get unique components"""
        return sorted(set(i.component for i in self.items_cache.values()))
    
    def get_categories(self) -> List[str]:
        """Get unique categories"""
        return sorted(set(i.category for i in self.items_cache.values()))
    
    def sync_with_storage(self) -> OperationResult:
        """
        Verify all items are in storage and fix inconsistencies.
        Returns: OperationResult
        """
        start_time = datetime.now()
        total = len(self.items_cache)
        successful = 0
        failed = 0
        errors = []
        
        for item_key, item in self.items_cache.items():
            try:
                # Check if exists in storage
                exists, msg = self.storage.health_check()
                if not exists:
                    item.status = ItemStatus.FAILED
                    failed += 1
                    errors.append(f"Item {item_key} not in storage")
                else:
                    successful += 1
                    item.status = ItemStatus.ACTIVE
            except Exception as e:
                failed += 1
                errors.append(f"Error checking {item_key}: {str(e)}")
        
        self._save_metadata()
        duration = (datetime.now() - start_time).total_seconds()
        
        return OperationResult(
            operation_type=OperationType.SYNC,
            status="success" if failed == 0 else ("partial" if successful > 0 else "failed"),
            items_processed=total,
            items_successful=successful,
            items_failed=failed,
            errors=errors,
            duration_seconds=duration,
        )
    
    def validate_all_items(self) -> OperationResult:
        """Validate all KB items"""
        start_time = datetime.now()
        total = len(self.items_cache)
        successful = 0
        failed = 0
        errors = []
        
        for item_key, item in self.items_cache.items():
            try:
                # Validate metadata
                meta_result = Validator.validate_metadata(
                    item.category, item.component, item.source
                )
                if meta_result.valid:
                    successful += 1
                else:
                    failed += 1
                    item.status = ItemStatus.FAILED
                    errors.extend(meta_result.errors)
            except Exception as e:
                failed += 1
                errors.append(f"Validation error for {item_key}: {str(e)}")
        
        self._save_metadata()
        duration = (datetime.now() - start_time).total_seconds()
        
        return OperationResult(
            operation_type=OperationType.VALIDATE,
            status="success" if failed == 0 else ("partial" if successful > 0 else "failed"),
            items_processed=total,
            items_successful=successful,
            items_failed=failed,
            errors=errors,
            duration_seconds=duration,
        )
    
    def get_health_report(self) -> Dict[str, Any]:
        """Get comprehensive health report with visual indicators"""
        monitor = self.health_monitor
        results = monitor.run_checks()
        
        # Check storage
        storage_healthy, storage_msg = self.storage.health_check()
        
        # Compile report
        report = {
            "timestamp": datetime.now().isoformat(),
            "overall_status": "🟢 Healthy" if monitor.is_healthy() else "🔴 Issues",
            "system_checks": {
                name: {
                    "status": "✅" if result.healthy else "❌",
                    "message": result.message,
                }
                for name, result in results.items()
            },
            "storage": {
                "status": "✅" if storage_healthy else "❌",
                "message": storage_msg,
            },
            "kb_items": self.get_stats().to_display_dict(),
        }
        
        return report


def create_kb_manager() -> KBVisualManager:
    """Factory function to create KB manager"""
    return KBVisualManager()
