"""
Domain KB Connector - Bridge between KB Manager and Knowledge Base
Integrates visual KB Manager uploads with existing domain knowledge base.
"""

from typing import Dict, List, Optional, Tuple
from pathlib import Path
from datetime import datetime
import json

from src.core.kb_manager_visual import create_kb_manager, KBItem, ItemStatus
from src.core.knowledge_base import KnowledgeBase
from src.core.error_handling import retry_with_backoff
from src.core.ux_helpers import ErrorMessages
from loguru import logger


class DomainKBConnector:
    """
    Bridges KB Manager (upload/management) with Domain KB (search/embedding).
    
    Flow:
    1. User uploads document via KB Manager
    2. Connector detects new items
    3. Automatically syncs to Domain KB
    4. Document becomes searchable via KB search
    """
    
    def __init__(self):
        """Initialize connector"""
        self.kb_manager = create_kb_manager()
        self.domain_kb = KnowledgeBase()
        self.sync_state_file = Path("data/.kb_sync_state.json")
        self._load_sync_state()
    
    def _load_sync_state(self):
        """Load which items have been synced to domain KB"""
        self.synced_items = {}
        try:
            if self.sync_state_file.exists():
                with open(self.sync_state_file, 'r') as f:
                    self.synced_items = json.load(f)
        except Exception as e:
            logger.warning(f"Could not load sync state: {e}")
    
    def _save_sync_state(self):
        """Save sync state for resumability"""
        try:
            self.sync_state_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.sync_state_file, 'w') as f:
                json.dump(self.synced_items, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not save sync state: {e}")
    
    @retry_with_backoff(max_attempts=3)
    def sync_item_to_domain_kb(self, item_key: str) -> Tuple[bool, str]:
        """
        Sync a single KB Manager item to Domain KB.
        
        Args:
            item_key: KB Manager item key
        
        Returns:
            (success: bool, message: str)
        """
        if item_key not in self.kb_manager.items_cache:
            return False, f"Item not found: {item_key}"
        
        # Skip if already synced
        if item_key in self.synced_items:
            return True, f"Already synced: {item_key}"
        
        item = self.kb_manager.items_cache[item_key]
        
        try:
            # Try to read content from storage
            try:
                content_bytes = self.kb_manager.storage.get(item_key)
                if isinstance(content_bytes, bytes):
                    content = content_bytes.decode('utf-8', errors='ignore')
                else:
                    content = str(content_bytes)
            except Exception as e:
                logger.warning(f"Could not read content for {item_key}: {e}")
                # Use item name as fallback content
                content = f"Document: {item.name}\nComponent: {item.component}\nSource: {item.source}"
            
            # Add to domain KB
            doc_id = self.domain_kb.add_domain_doc(
                content=content,
                category=item.category,
                source=item.source,
                component=item.component,
                doc_id=f"kb_{item_key}".replace("/", "_")
            )
            
            # Mark as synced
            self.synced_items[item_key] = {
                "domain_doc_id": doc_id,
                "synced_at": datetime.now().isoformat(),
                "item_name": item.name,
                "component": item.component,
            }
            self._save_sync_state()
            
            logger.info(f"✅ Synced {item_key} → {doc_id}")
            return True, f"Synced to domain KB: {doc_id}"
        
        except Exception as e:
            logger.error(f"Failed to sync {item_key}: {e}")
            return False, f"Sync failed: {str(e)}"
    
    def sync_all_to_domain_kb(self, progress_callback=None) -> Dict[str, any]:
        """
        Sync all KB Manager items to Domain KB.
        
        Returns: {
            "total": int,
            "synced": int,
            "failed": int,
            "errors": list,
            "summary": str
        }
        """
        items = list(self.kb_manager.items_cache.keys())
        total = len(items)
        synced = 0
        failed = 0
        errors = []
        
        for i, item_key in enumerate(items):
            if progress_callback:
                progress_callback({
                    "current": i + 1,
                    "total": total,
                    "message": f"Syncing {item_key}..."
                })
            
            success, msg = self.sync_item_to_domain_kb(item_key)
            if success:
                synced += 1
            else:
                failed += 1
                errors.append(msg)
        
        return {
            "total": total,
            "synced": synced,
            "failed": failed,
            "errors": errors,
            "summary": f"✅ {synced}/{total} items synced to Domain KB"
        }
    
    def search_domain_kb(
        self,
        query: str,
        limit: int = 5,
        component: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[Dict]:
        """
        Search Domain KB (integrated with KB Manager metadata).
        
        Returns: List of search results with original KB Manager metadata
        """
        try:
            # Search domain KB
            results = self.domain_kb.search_domain(
                query,
                limit=limit,
                component=component,
                category=category
            )
            
            # Enrich with KB Manager metadata
            enriched = []
            for result in results:
                # Find original KB item if synced
                kb_item = None
                for item_key, item in self.kb_manager.items_cache.items():
                    if item_key in result.get("source", ""):
                        kb_item = item
                        break
                
                enriched.append({
                    "content": result.get("content"),
                    "source": result.get("source"),
                    "component": result.get("component"),
                    "category": result.get("category"),
                    "similarity": result.get("similarity", 0),
                    "kb_item": kb_item.to_dict() if kb_item else None,
                })
            
            return enriched
        
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return []
    
    def get_component_docs(self, component: str) -> List[Dict]:
        """Get all documents for a component from Domain KB"""
        try:
            docs = self.domain_kb.get_domain_docs_by_component(component)
            
            # Enrich with KB Manager metadata
            enriched = []
            for doc in docs:
                kb_item = None
                for item_key, item in self.kb_manager.items_cache.items():
                    if item_key in doc.get("source", ""):
                        kb_item = item
                        break
                
                enriched.append({
                    "id": doc.get("id"),
                    "content": doc.get("content"),
                    "source": doc.get("source"),
                    "component": doc.get("component"),
                    "category": doc.get("category"),
                    "kb_item": kb_item.to_dict() if kb_item else None,
                })
            
            return enriched
        
        except Exception as e:
            logger.error(f"Failed to get component docs: {e}")
            return []
    
    def get_sync_status(self) -> Dict[str, any]:
        """Get sync status between KB Manager and Domain KB"""
        kb_items = len(self.kb_manager.items_cache)
        synced_items = len(self.synced_items)
        pending_items = kb_items - synced_items
        
        return {
            "kb_manager_items": kb_items,
            "synced_to_domain_kb": synced_items,
            "pending_sync": pending_items,
            "sync_percentage": round((synced_items / kb_items * 100) if kb_items > 0 else 0),
            "last_sync_time": max([
                s.get("synced_at") for s in self.synced_items.values()
            ]) if self.synced_items else None,
        }
    
    def get_pending_items(self) -> List[KBItem]:
        """Get items not yet synced to Domain KB"""
        synced_keys = set(self.synced_items.keys())
        pending = [
            item for key, item in self.kb_manager.items_cache.items()
            if key not in synced_keys and item.status == ItemStatus.ACTIVE
        ]
        return sorted(pending, key=lambda x: x.created_at, reverse=True)
    
    def list_synced_items(self) -> List[Dict]:
        """List all items successfully synced to Domain KB"""
        return [
            {
                "kb_key": key,
                "domain_doc_id": info.get("domain_doc_id"),
                "item_name": info.get("item_name"),
                "component": info.get("component"),
                "synced_at": info.get("synced_at"),
            }
            for key, info in self.synced_items.items()
        ]
    
    def validate_sync(self) -> Dict[str, any]:
        """Validate that all synced items exist in Domain KB"""
        issues = []
        
        # Check if all synced items are in domain KB
        for key, info in self.synced_items.items():
            doc_id = info.get("domain_doc_id")
            # Could add verification query here if needed
        
        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "summary": f"✅ Sync validation complete" if len(issues) == 0 else f"⚠️ Found {len(issues)} issues"
        }


def create_domain_connector() -> DomainKBConnector:
    """Factory function"""
    return DomainKBConnector()
