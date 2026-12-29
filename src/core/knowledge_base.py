"""
Knowledge Base Management for QA AI Copilot

Dual knowledge base system using LanceDB:
1. Domain KB: API specs, architecture docs, business rules
2. Test Case KB: Existing test cases for duplicate detection

Designed for seamless migration from local storage to AWS S3.
"""

import json
import re
from datetime import timedelta
from datetime import datetime
from pathlib import Path
from typing import Optional

import lancedb
import pyarrow as pa
from loguru import logger

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import KB_CONFIG
from src.core.ollama_client import get_embedding, OllamaError


# =============================================================================
# Schema Definitions
# =============================================================================

# Schema for Domain Knowledge documents
DOMAIN_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("content", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), 768)),  # nomic-embed-text dimension
    pa.field("source", pa.string()),
    pa.field("category", pa.string()),  # api_spec, architecture, business_rule, process_playbook, etc.
    pa.field("component", pa.string()),
    pa.field("created_at", pa.string()),
])

# Schema for Existing Test Cases
TESTCASE_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("title", pa.string()),
    pa.field("content", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), 768)),
    pa.field("feature", pa.string()),
    pa.field("component", pa.string()),
    pa.field("jira_key", pa.string()),
    pa.field("test_type", pa.string()),  # functional, negative, edge_case, etc.
    pa.field("automation_status", pa.string()),  # manual, automated, planned
    pa.field("created_at", pa.string()),
])


# =============================================================================
# Knowledge Base Manager
# =============================================================================

class KnowledgeBase:
    """
    Manages dual knowledge bases for domain knowledge and existing test cases.
    
    Usage:
        kb = KnowledgeBase()
        
        # Add domain knowledge
        kb.add_domain_doc(
            content="API endpoint /users accepts POST...",
            category="api_spec",
            component="user-service",
            source="openapi.yaml"
        )
        
        # Search relevant knowledge
        results = kb.search_domain("user authentication flow")
        
        # Check for duplicate test cases
        similar = kb.find_similar_tests("Verify user can login with valid credentials")
    """
    
    def __init__(self, path: str = None):
        """
        Initialize knowledge base connection.
        
        Args:
            path: KB storage path. Local folder or S3 URI.
                  Defaults to KB_CONFIG["path"]
        """
        self.path = path or KB_CONFIG["path"]
        self.domain_table_name = KB_CONFIG["domain_table"]
        self.testcase_table_name = KB_CONFIG["testcase_table"]
        self.similarity_threshold = KB_CONFIG["similarity_threshold"]
        self.domain_min_similarity = KB_CONFIG.get("domain_min_similarity", 0.55)
        self.domain_candidate_multiplier = max(1, int(KB_CONFIG.get("domain_candidate_multiplier", 4)))
        self.chunk_size = max(400, int(KB_CONFIG.get("chunk_size", 1800)))
        self.chunk_overlap = max(0, int(KB_CONFIG.get("chunk_overlap", 250)))
        
        logger.info(f"Connecting to Knowledge Base at: {self.path}")
        
        # Connect to LanceDB
        self.db = lancedb.connect(self.path)
        
        # Initialize tables if they don't exist
        self._init_tables()
    
    def _init_tables(self):
        """Create tables if they don't exist."""
        existing_tables = self.db.table_names()
        
        if self.domain_table_name not in existing_tables:
            logger.info(f"Creating table: {self.domain_table_name}")
            self.db.create_table(
                self.domain_table_name,
                schema=DOMAIN_SCHEMA,
                mode="create"
            )
        
        if self.testcase_table_name not in existing_tables:
            logger.info(f"Creating table: {self.testcase_table_name}")
            self.db.create_table(
                self.testcase_table_name,
                schema=TESTCASE_SCHEMA,
                mode="create"
            )
    
    # =========================================================================
    # Domain Knowledge Operations
    # =========================================================================
    
    def add_domain_doc(
        self,
        content: str,
        category: str,
        source: str,
        component: str = "",
        doc_id: str = None,
    ) -> str:
        """
        Add a document to the domain knowledge base.
        
        Args:
            content: Document text content
            category: Category (api_spec, architecture, business_rule, etc.)
            source: Source file path or URL
            component: Related component/service name
            doc_id: Optional custom ID
        
        Returns:
            Document ID
        """
        content = (content or "").strip()
        if not content:
            raise ValueError("Domain document content cannot be empty")

        category = (category or "general").strip() or "general"
        source = (source or "manual_entry").strip() or "manual_entry"
        component = (component or "").strip()

        doc_id = doc_id or f"doc_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"

        chunks = self._chunk_text(content)
        logger.debug(f"Adding domain doc: {doc_id} ({category}) with {len(chunks)} chunk(s)")

        table = self.db.open_table(self.domain_table_name)

        rows = []
        for idx, chunk in enumerate(chunks):
            chunk_id = doc_id if len(chunks) == 1 else f"{doc_id}_chunk_{idx + 1:03d}"
            chunk_source = source if len(chunks) == 1 else f"{source}#chunk-{idx + 1}"
            try:
                vector = get_embedding(chunk)
            except OllamaError as e:
                logger.error(f"Failed to get embedding for {chunk_id}: {e}")
                raise

            rows.append({
                "id": chunk_id,
                "content": chunk,
                "vector": vector,
                "source": chunk_source,
                "category": category,
                "component": component,
                "created_at": datetime.now().isoformat(),
            })

        table.add(rows)

        logger.info(f"Added domain doc chunks: {doc_id} ({len(rows)} row(s))")
        return doc_id
    
    def search_domain(
        self,
        query: str,
        limit: int = 5,
        component: str = None,
        category: str = None,
        min_similarity: float = None,
    ) -> list[dict]:
        """
        Semantic search in domain knowledge base.
        
        Args:
            query: Search query text
            limit: Maximum results to return
            component: Filter by component (optional)
            category: Filter by category (optional)
            min_similarity: Minimum relevance score (0-1)
        
        Returns:
            List of matching documents with similarity scores
        """
        query = (query or "").strip()
        if not query:
            return []

        min_similarity = self.domain_min_similarity if min_similarity is None else min_similarity

        logger.debug(f"Searching domain KB: '{query[:50]}...'")
        
        try:
            query_vector = get_embedding(query)
        except OllamaError as e:
            logger.error(f"Failed to get query embedding: {e}")
            return []
        
        table = self.db.open_table(self.domain_table_name)
        
        candidate_limit = max(limit, limit * self.domain_candidate_multiplier)
        results = table.search(query_vector).limit(candidate_limit).to_list()
        
        # Apply post-filters if specified
        if component:
            normalized_component = self._normalize_token(component)
            results = [
                r for r in results
                if self._normalize_token(str(r.get("component", ""))) == normalized_component
            ]
        if category:
            normalized_category = self._normalize_token(category)
            results = [
                r for r in results
                if self._normalize_token(str(r.get("category", ""))) == normalized_category
            ]
        
        # Format results
        formatted = []
        for r in results:
            similarity = 1 - r.get("_distance", 0)
            if similarity < min_similarity:
                continue

            formatted.append({
                "id": r.get("id"),
                "content": r.get("content"),
                "source": r.get("source"),
                "category": r.get("category"),
                "component": r.get("component"),
                "similarity": similarity,
            })

        formatted.sort(key=lambda item: item.get("similarity", 0), reverse=True)
        formatted = formatted[:limit]

        logger.debug(f"Found {len(formatted)} domain matches")
        return formatted
    
    def get_domain_docs_by_component(self, component: str) -> list[dict]:
        """Get all domain documents for a specific component."""
        table = self.db.open_table(self.domain_table_name)
        results = table.search().where(f"component = '{component}'").to_list()
        return results

    def estimate_chunk_count(self, content: str) -> int:
        """Estimate how many chunks a document will generate."""
        return len(self._chunk_text(content or ""))

    def list_components(self) -> list[str]:
        """List unique non-empty component/team names from domain KB."""
        table = self.db.open_table(self.domain_table_name)
        rows = table.search().limit(100000).to_list()
        components = {
            str(row.get("component", "")).strip()
            for row in rows
            if str(row.get("component", "")).strip() and str(row.get("component", "")).strip().lower() not in {"none", "nan"}
        }
        return sorted(components, key=lambda item: item.lower())

    def get_domain_docs_summary(self, component: str = "", limit: int = 20) -> list[dict]:
        """Return a compact summary view of domain docs for UI display."""
        table = self.db.open_table(self.domain_table_name)
        if component:
            safe_component = self._escape_sql_literal(component)
            rows = table.search().where(f"component = '{safe_component}'").to_list()
        else:
            rows = table.search().limit(limit).to_list()

        rows = sorted(rows, key=lambda item: item.get("created_at", ""), reverse=True)
        rows = rows[:limit]

        return [
            {
                "id": row.get("id"),
                "source": row.get("source"),
                "category": row.get("category"),
                "component": row.get("component"),
                "created_at": row.get("created_at"),
                "content_preview": (row.get("content", "")[:220] + "...") if len(row.get("content", "")) > 220 else row.get("content", ""),
            }
            for row in rows
        ]

    def get_team_process_docs(self, component: str, limit: int = 3) -> list[dict]:
        """Return full process playbook docs for a specific team/component."""
        normalized_component = self._normalize_token(component)
        if not normalized_component:
            return []

        table = self.db.open_table(self.domain_table_name)
        rows = table.search().limit(100000).to_list()

        process_docs = [
            row for row in rows
            if self._normalize_token(str(row.get("component", ""))) == normalized_component
            and self._normalize_token(str(row.get("category", ""))) == self._normalize_token("process_playbook")
        ]
        process_docs = sorted(process_docs, key=lambda item: str(item.get("created_at", "")), reverse=True)

        return [
            {
                "id": row.get("id"),
                "content": row.get("content", ""),
                "source": row.get("source", ""),
                "category": row.get("category", "process_playbook"),
                "component": row.get("component", ""),
                "created_at": row.get("created_at", ""),
            }
            for row in process_docs[:limit]
        ]

    def get_team_health(self, component: str, stale_days: int = 30) -> dict:
        """Return team-level summary metrics used by KB management UI."""
        docs = self.get_domain_docs_summary(component=component, limit=5000)
        if not docs:
            return {
                "chunks": 0,
                "sources": 0,
                "categories": {},
                "last_updated": "",
                "stale_sources": 0,
            }

        categories: dict[str, int] = {}
        source_latest: dict[str, str] = {}
        for doc in docs:
            category = str(doc.get("category") or "general")
            categories[category] = categories.get(category, 0) + 1

            source = str(doc.get("source") or "unknown")
            created_at = str(doc.get("created_at") or "")
            if created_at and (source not in source_latest or created_at > source_latest[source]):
                source_latest[source] = created_at

        cutoff = datetime.now() - timedelta(days=stale_days)
        stale_sources = 0
        for timestamp in source_latest.values():
            try:
                if datetime.fromisoformat(timestamp) < cutoff:
                    stale_sources += 1
            except Exception:
                continue

        last_updated = max((doc.get("created_at", "") for doc in docs), default="")

        return {
            "chunks": len(docs),
            "sources": len(source_latest),
            "categories": categories,
            "last_updated": last_updated,
            "stale_sources": stale_sources,
        }

    def get_retrieval_quality_signals(self, component: str, sample_size: int = 6) -> dict:
        """Estimate retrieval quality for a team by self-querying sample docs."""
        docs = self.get_domain_docs_summary(component=component, limit=max(sample_size, 1))
        if not docs:
            return {
                "sampled": 0,
                "avg_similarity": 0.0,
                "low_confidence": 0,
            }

        scores: list[float] = []
        low_confidence = 0
        for doc in docs[:sample_size]:
            query = (doc.get("content_preview") or "").strip()
            if not query:
                continue

            result = self.search_domain(
                query,
                limit=1,
                component=component,
                min_similarity=0.0,
            )
            score = float(result[0].get("similarity", 0.0)) if result else 0.0
            scores.append(score)
            if score < 0.60:
                low_confidence += 1

        avg = sum(scores) / len(scores) if scores else 0.0
        return {
            "sampled": len(scores),
            "avg_similarity": round(avg, 3),
            "low_confidence": low_confidence,
        }

    def delete_domain_docs(self, component: str, source: str = "") -> int:
        """Delete domain docs by component and optional source. Returns deleted rows estimate."""
        table = self.db.open_table(self.domain_table_name)
        before = table.count_rows()

        safe_component = self._escape_sql_literal(component)
        where = f"component = '{safe_component}'"
        if source:
            safe_source = self._escape_sql_literal(source)
            where += f" AND source = '{safe_source}'"

        table.delete(where)
        after = table.count_rows()
        return max(before - after, 0)

    def delete_domain_docs_by_source_prefix(self, component: str, source_prefix: str) -> int:
        """Delete component docs where source starts with source_prefix."""
        table = self.db.open_table(self.domain_table_name)
        safe_component = self._escape_sql_literal(component)
        rows = table.search().where(f"component = '{safe_component}'").to_list()

        ids_to_delete = [
            row.get("id") for row in rows
            if str(row.get("source", "")).startswith(source_prefix)
        ]

        deleted = 0
        for doc_id in ids_to_delete:
            safe_id = self._escape_sql_literal(str(doc_id))
            table.delete(f"id = '{safe_id}'")
            deleted += 1

        return deleted

    def delete_domain_docs_by_ids(self, ids: list[str]) -> int:
        """Delete domain KB entries by ID and return deleted count."""
        if not ids:
            return 0

        table = self.db.open_table(self.domain_table_name)
        deleted = 0
        for raw_id in ids:
            item_id = str(raw_id or "").strip()
            if not item_id:
                continue
            safe_id = self._escape_sql_literal(item_id)
            before = table.count_rows()
            table.delete(f"id = '{safe_id}'")
            after = table.count_rows()
            if after < before:
                deleted += before - after

        return deleted

    def publish_team_draft(self, team: str, replace_team: bool = False) -> dict:
        """Promote draft docs (team__draft) into the team component."""
        draft_component = f"{team}__draft"
        table = self.db.open_table(self.domain_table_name)

        safe_draft = self._escape_sql_literal(draft_component)
        draft_rows = table.search().where(f"component = '{safe_draft}'").to_list()
        if not draft_rows:
            return {"published": 0, "replaced": 0}

        replaced = 0
        if replace_team:
            replaced = self.delete_domain_docs(team)

        migrated_rows = []
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        for index, row in enumerate(draft_rows):
            migrated_rows.append({
                "id": f"{row.get('id', 'doc')}_pub_{stamp}_{index}",
                "content": row.get("content", ""),
                "vector": row.get("vector"),
                "source": row.get("source", ""),
                "category": row.get("category", "general"),
                "component": team,
                "created_at": datetime.now().isoformat(),
            })

        table.add(migrated_rows)
        table.delete(f"component = '{safe_draft}'")

        return {
            "published": len(migrated_rows),
            "replaced": replaced,
        }
    
    # =========================================================================
    # Test Case Knowledge Operations
    # =========================================================================
    
    def add_test_case(
        self,
        title: str,
        content: str,
        test_id: str = None,
        feature: str = "",
        component: str = "",
        jira_key: str = "",
        test_type: str = "functional",
        automation_status: str = "manual",
    ) -> str:
        """
        Add an existing test case to the knowledge base.
        
        Args:
            title: Test case title
            content: Full test case content (steps, expected results, etc.)
            test_id: Test case ID (e.g., TC-001)
            feature: Feature being tested
            component: Related component
            jira_key: Linked JIRA ticket
            test_type: Type (functional, negative, edge_case, etc.)
            automation_status: Status (manual, automated, planned)
        
        Returns:
            Test case ID
        """
        test_id = test_id or f"tc_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        
        logger.debug(f"Adding test case: {test_id}")
        
        # Combine title and content for better embedding
        text_for_embedding = f"{title}\n\n{content}"
        
        try:
            vector = get_embedding(text_for_embedding)
        except OllamaError as e:
            logger.error(f"Failed to get embedding: {e}")
            raise
        
        table = self.db.open_table(self.testcase_table_name)
        table.add([{
            "id": test_id,
            "title": title,
            "content": content,
            "vector": vector,
            "feature": feature,
            "component": component,
            "jira_key": jira_key,
            "test_type": test_type,
            "automation_status": automation_status,
            "created_at": datetime.now().isoformat(),
        }])
        
        logger.info(f"Added test case: {test_id}")
        return test_id
    
    def find_similar_tests(
        self,
        test_content: str,
        limit: int = 5,
        threshold: float = None,
    ) -> list[dict]:
        """
        Find existing test cases similar to the given content.
        
        Used for duplicate detection when generating new test cases.
        
        Args:
            test_content: New test case title or content
            limit: Maximum results
            threshold: Similarity threshold (0-1). Defaults to config value.
        
        Returns:
            List of similar test cases with similarity scores
        """
        threshold = threshold or self.similarity_threshold
        
        logger.debug(f"Finding similar tests for: '{test_content[:50]}...'")
        
        try:
            query_vector = get_embedding(test_content)
        except OllamaError as e:
            logger.error(f"Failed to get embedding: {e}")
            return []
        
        table = self.db.open_table(self.testcase_table_name)
        results = table.search(query_vector).limit(limit).to_list()
        
        # Filter by threshold and format
        similar = []
        for r in results:
            similarity = 1 - r.get("_distance", 0)
            if similarity >= threshold:
                similar.append({
                    "id": r.get("id"),
                    "title": r.get("title"),
                    "content": r.get("content"),
                    "feature": r.get("feature"),
                    "component": r.get("component"),
                    "similarity": round(similarity, 3),
                })
        
        if similar:
            logger.info(f"Found {len(similar)} similar test cases (threshold: {threshold})")
        
        return similar
    
    def get_tests_for_component(self, component: str) -> list[dict]:
        """Get all test cases for a specific component."""
        table = self.db.open_table(self.testcase_table_name)
        normalized_component = self._normalize_token(component)
        if not normalized_component:
            return []

        rows = table.search().limit(100000).to_list()
        return [
            row for row in rows
            if self._normalize_token(str(row.get("component", ""))) == normalized_component
        ]
    
    def get_test_coverage_summary(self) -> dict:
        """Get summary of test case coverage."""
        table = self.db.open_table(self.testcase_table_name)
        all_tests = table.search().limit(100000).to_list()

        if not all_tests:
            return {
                "total_tests": 0,
                "by_component": {},
                "by_type": {},
                "by_automation": {},
            }

        by_component: dict[str, int] = {}
        by_type: dict[str, int] = {}
        by_automation: dict[str, int] = {}

        for test in all_tests:
            component = str(test.get("component") or "")
            test_type = str(test.get("test_type") or "")
            automation_status = str(test.get("automation_status") or "")

            by_component[component] = by_component.get(component, 0) + 1
            by_type[test_type] = by_type.get(test_type, 0) + 1
            by_automation[automation_status] = by_automation.get(automation_status, 0) + 1

        return {
            "total_tests": len(all_tests),
            "by_component": by_component,
            "by_type": by_type,
            "by_automation": by_automation,
        }

    def delete_test_cases_by_ids(self, ids: list[str]) -> int:
        """Delete testcase KB entries by ID and return deleted count."""
        if not ids:
            return 0

        table = self.db.open_table(self.testcase_table_name)
        deleted = 0
        for raw_id in ids:
            item_id = str(raw_id or "").strip()
            if not item_id:
                continue
            safe_id = self._escape_sql_literal(item_id)
            before = table.count_rows()
            table.delete(f"id = '{safe_id}'")
            after = table.count_rows()
            if after < before:
                deleted += before - after

        return deleted
    
    # =========================================================================
    # Bulk Operations
    # =========================================================================
    
    def import_test_cases_from_csv(self, csv_path: str, component: str = "") -> int:
        """
        Bulk import test cases from CSV file.
        
        Expected CSV columns: id, title, content (or steps + expected_result)
        
        Args:
            csv_path: Path to CSV file
            component: Default component for all imported tests
        
        Returns:
            Number of test cases imported
        """
        import pandas as pd
        
        df = pd.read_csv(csv_path)
        count = 0
        
        for _, row in df.iterrows():
            # Build content from available columns
            content = row.get("content", "")
            if not content:
                steps = row.get("steps", "")
                expected = row.get("expected_result", row.get("expected", ""))
                content = f"Steps:\n{steps}\n\nExpected Result:\n{expected}"
            
            try:
                row_component = str(row.get("component", "") or "").strip()
                resolved_component = row_component if row_component else component
                self.add_test_case(
                    title=row.get("title", row.get("name", f"Test {count+1}")),
                    content=content,
                    test_id=str(row.get("id", "")),
                    component=resolved_component,
                    feature=row.get("feature", ""),
                    jira_key=row.get("jira_key", row.get("jira", "")),
                    test_type=row.get("test_type", row.get("type", "functional")),
                    automation_status=row.get("automation_status", row.get("automation", "manual")),
                )
                count += 1
            except Exception as e:
                logger.warning(f"Failed to import row: {e}")
        
        logger.info(f"Imported {count} test cases from {csv_path}")
        return count

    def import_test_cases_from_records(
        self,
        records: list[dict],
        default_component: str = "",
        deduplicate: bool = True,
    ) -> int:
        """
        Bulk import test cases from normalized in-memory records.

        Expected keys are similar to CSV columns:
        id, title/name, content or steps+expected_result, feature,
        component, jira_key/jira, test_type/type, automation_status/automation.
        """
        count = 0

        existing_signatures: set[str] = set()
        if deduplicate:
            table = self.db.open_table(self.testcase_table_name)
            rows = table.search().limit(100000).to_list()
            for row in rows:
                row_component = str(row.get("component", "") or "").strip().lower()
                signature = (
                    f"{str(row.get('title', '')).strip().lower()}||"
                    f"{str(row.get('content', '')).strip().lower()}||"
                    f"{row_component}"
                )
                existing_signatures.add(signature)

        for row in records:
            content = str(row.get("content", "") or "").strip()
            steps = str(row.get("steps", "") or "").strip()
            expected = str(row.get("expected_result", row.get("expected", "")) or "").strip()
            if not content:
                content = f"Steps:\n{steps}\n\nExpected Result:\n{expected}".strip()
            else:
                # Preserve structured fields when sheet provides content and separate expected/steps columns.
                if expected and "expected result" not in content.lower():
                    content = f"{content}\n\nExpected Result:\n{expected}".strip()
                if steps and "steps:" not in content.lower():
                    content = f"Steps:\n{steps}\n\n{content}".strip()

            title = str(row.get("title", row.get("name", f"Test {count + 1}")) or "").strip() or f"Test {count + 1}"
            row_component = str(row.get("component", "") or "").strip()
            resolved_component = row_component if row_component else default_component
            signature = f"{title.lower()}||{content.lower()}||{resolved_component.strip().lower()}"

            if deduplicate and signature in existing_signatures:
                continue

            try:
                self.add_test_case(
                    title=title,
                    content=content,
                    test_id=str(row.get("id", "") or ""),
                    component=resolved_component,
                    feature=str(row.get("feature", "") or ""),
                    jira_key=str(row.get("jira_key", row.get("jira", "")) or ""),
                    test_type=str(row.get("test_type", row.get("type", "functional")) or "functional"),
                    automation_status=str(row.get("automation_status", row.get("automation", "manual")) or "manual"),
                )
                count += 1
                if deduplicate:
                    existing_signatures.add(signature)
            except Exception as e:
                logger.warning(f"Failed to import record: {e}")

        logger.info(f"Imported {count} test cases from records")
        return count
    
    def import_documents_from_folder(self, folder_path: str, category: str = "general") -> int:
        """
        Bulk import documents from a folder.
        
        Supports: .txt, .md, .json, .yaml
        
        Args:
            folder_path: Path to folder
            category: Category for all imported docs
        
        Returns:
            Number of documents imported
        """
        folder = Path(folder_path)
        supported = {".txt", ".md", ".json", ".yaml", ".yml"}
        count = 0
        
        for file_path in folder.rglob("*"):
            if file_path.suffix.lower() in supported:
                try:
                    content = file_path.read_text(encoding="utf-8", errors="ignore")
                    self.add_domain_doc(
                        content=content,
                        category=category,
                        source=str(file_path),
                        component=file_path.parent.name,
                    )
                    count += 1
                except Exception as e:
                    logger.warning(f"Failed to import {file_path}: {e}")
        
        logger.info(f"Imported {count} documents from {folder_path}")
        return count

    def import_documents_from_repository(self, base_path: str, max_files: int = 2000) -> int:
        """
        Import knowledge documents from a repository folder with simple categorization.

        Category heuristic:
        - api_spec: openapi/swagger/graphql/api named docs
        - architecture: architecture/design/adr/infra named docs
        - business_rule: prd/requirement/rule/workflow named docs
        - compliance: compliance/security/privacy/auth named docs
        - process_playbook: process/playbook/testing/sdet/onboarding named docs
        - general: fallback
        """
        folder = Path(base_path)
        if not folder.exists() or not folder.is_dir():
            raise FileNotFoundError(f"Knowledge folder not found: {base_path}")

        supported = {".txt", ".md", ".json", ".yaml", ".yml"}
        count = 0

        for idx, file_path in enumerate(folder.rglob("*")):
            if idx >= max_files:
                logger.warning(f"Stopping import after {max_files} files")
                break

            if file_path.suffix.lower() not in supported:
                continue
            if "__manifest" in file_path.parts:
                continue

            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                if not content.strip():
                    continue

                relative_parts = [part.lower() for part in file_path.relative_to(folder).parts]
                component = relative_parts[0] if relative_parts else ""
                inferred_category = self._infer_category_from_path(str(file_path).lower())

                self.add_domain_doc(
                    content=content,
                    category=inferred_category,
                    source=str(file_path),
                    component=component,
                )
                count += 1
            except Exception as e:
                logger.warning(f"Failed to import {file_path}: {e}")

        logger.info(f"Imported {count} repository knowledge docs from {base_path}")
        return count
    
    # =========================================================================
    # Maintenance
    # =========================================================================
    
    def get_stats(self) -> dict:
        """Get knowledge base statistics."""
        domain_table = self.db.open_table(self.domain_table_name)
        testcase_table = self.db.open_table(self.testcase_table_name)
        
        return {
            "domain_docs": domain_table.count_rows(),
            "test_cases": testcase_table.count_rows(),
            "path": self.path,
        }
    
    def clear_domain_kb(self):
        """Clear all domain knowledge (use with caution)."""
        logger.warning("Clearing domain knowledge base")
        self.db.drop_table(self.domain_table_name)
        self.db.create_table(self.domain_table_name, schema=DOMAIN_SCHEMA)
    
    def clear_testcase_kb(self):
        """Clear all test cases (use with caution)."""
        logger.warning("Clearing test case knowledge base")
        self.db.drop_table(self.testcase_table_name)
        self.db.create_table(self.testcase_table_name, schema=TESTCASE_SCHEMA)

    # =========================================================================
    # Internal Helpers
    # =========================================================================

    def _chunk_text(self, text: str) -> list[str]:
        """Chunk long documents to improve retrieval precision."""
        normalized = re.sub(r"\s+", " ", (text or "").strip())
        if not normalized:
            return []
        if len(normalized) <= self.chunk_size:
            return [normalized]

        chunks = []
        start = 0
        step = max(1, self.chunk_size - self.chunk_overlap)

        while start < len(normalized):
            end = min(len(normalized), start + self.chunk_size)
            chunk = normalized[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end >= len(normalized):
                break
            start += step

        return chunks

    @staticmethod
    def _normalize_token(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", (value or "").strip().lower())

    @staticmethod
    def _infer_category_from_path(path_lower: str) -> str:
        if any(token in path_lower for token in ("process", "playbook", "testing", "qa", "sdet", "onboarding")):
            return "process_playbook"
        if any(token in path_lower for token in ("openapi", "swagger", "graphql", "api")):
            return "api_spec"
        if any(token in path_lower for token in ("architecture", "design", "adr", "infra")):
            return "architecture"
        if any(token in path_lower for token in ("prd", "requirement", "business", "workflow", "rule")):
            return "business_rule"
        if any(token in path_lower for token in ("compliance", "security", "privacy", "auth")):
            return "compliance"
        return "general"

    @staticmethod
    def _escape_sql_literal(value: str) -> str:
        return (value or "").replace("'", "''")


# =============================================================================
# Convenience Functions
# =============================================================================

_kb_instance: Optional[KnowledgeBase] = None


def get_kb() -> KnowledgeBase:
    """Get singleton Knowledge Base instance."""
    global _kb_instance
    if _kb_instance is None:
        _kb_instance = KnowledgeBase()
    # Compatibility guard: Streamlit hot-reload can keep a stale instance
    # from an older class shape (missing newly added methods).
    elif not hasattr(_kb_instance, "get_team_process_docs"):
        logger.warning("Refreshing stale KnowledgeBase singleton to load latest methods")
        _kb_instance = KnowledgeBase()
    return _kb_instance


def search_relevant_knowledge(
    query: str,
    component: str = None,
    include_tests: bool = False,
) -> dict:
    """
    Search for relevant knowledge across both KBs.
    
    Args:
        query: Search query
        component: Filter by component
        include_tests: Include existing test cases in results
    
    Returns:
        Dict with domain_docs and optionally existing_tests
    """
    kb = get_kb()
    
    result = {
        "domain_docs": kb.search_domain(query, component=component),
    }
    
    if include_tests:
        result["existing_tests"] = kb.find_similar_tests(query)
    
    return result
