"""
Data Validation and Input Sanitization

Provides:
- Input validation schemas
- Data sanitization
- File type validation
- Size validation
- Content sanitization
"""

import re
from pathlib import Path
from typing import Any, List, Dict, Optional, Tuple
from dataclasses import dataclass
from loguru import logger


@dataclass
class ValidationResult:
    """Result of validation."""
    valid: bool
    errors: List[str]
    warnings: List[str]


class Validator:
    """Input validation utility."""

    # Safe file extensions
    ALLOWED_EXTENSIONS = {
        ".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".csv",
        ".json", ".yaml", ".yml", ".txt", ".md", ".log", 
        ".xml", ".html", ".js", ".py", ".go", ".java", ".ts"
    }

    # Max file sizes (in bytes)
    MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB
    MAX_CONTENT_SIZE = 50 * 1024 * 1024  # 50 MB
    MAX_CHUNK_SIZE = 100 * 1024  # 100 KB per chunk

    # Regex patterns
    PATTERNS = {
        "email": r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$",
        "url": r"^https?://[^\s/$.?#].[^\s]*$",
        "jira_key": r"^[A-Z][A-Z0-9]+-\d+$",
        "team_name": r"^[a-z0-9_-]{2,50}$",
        "component": r"^[a-z0-9_-]{1,100}$",
    }

    @staticmethod
    def validate_file(file_path: str) -> ValidationResult:
        """Validate file for upload."""
        errors = []
        warnings = []

        # Check existence
        path = Path(file_path)
        if not path.exists():
            errors.append(f"File not found: {file_path}")
            return ValidationResult(False, errors, warnings)

        # Check extension
        ext = path.suffix.lower()
        if ext not in Validator.ALLOWED_EXTENSIONS:
            errors.append(f"File type not allowed: {ext}. Allowed: {', '.join(sorted(Validator.ALLOWED_EXTENSIONS))}")

        # Check size
        file_size = path.stat().st_size
        if file_size == 0:
            errors.append("File is empty")
        elif file_size > Validator.MAX_FILE_SIZE:
            errors.append(f"File too large: {file_size / 1024 / 1024:.1f}MB (max: {Validator.MAX_FILE_SIZE / 1024 / 1024:.0f}MB)")

        # Check readability
        try:
            with open(path, 'rb') as f:
                f.read(1)
        except Exception as e:
            errors.append(f"Cannot read file: {e}")

        return ValidationResult(len(errors) == 0, errors, warnings)

    @staticmethod
    def validate_content(content: str, max_size: int = None) -> ValidationResult:
        """Validate document content."""
        errors = []
        warnings = []

        max_size = max_size or Validator.MAX_CONTENT_SIZE

        if not content:
            errors.append("Content is empty")
            return ValidationResult(False, errors, warnings)

        # Check size
        content_size = len(content.encode('utf-8'))
        if content_size > max_size:
            errors.append(f"Content too large: {content_size / 1024 / 1024:.1f}MB (max: {max_size / 1024 / 1024:.1f}MB)")

        # Check minimum content
        if len(content.strip()) < 10:
            errors.append("Content too short (minimum 10 characters)")

        # Warnings for potentially problematic content
        if len(content.split()) > 50000:
            warnings.append("Content is very large (>50K words) - processing may be slow")

        return ValidationResult(len(errors) == 0, errors, warnings)

    @staticmethod
    def validate_metadata(
        category: Optional[str] = None,
        component: Optional[str] = None,
        source: Optional[str] = None,
    ) -> ValidationResult:
        """Validate metadata fields."""
        errors = []
        warnings = []

        if category:
            allowed_categories = {
                "api_spec", "architecture", "business_rule", "compliance",
                "process_playbook", "general"
            }
            if category not in allowed_categories:
                errors.append(f"Invalid category: {category}. Allowed: {', '.join(sorted(allowed_categories))}")

        if component:
            if not re.match(Validator.PATTERNS["component"], component):
                errors.append(f"Invalid component name: {component}. Must be lowercase alphanumeric with _ or -")

        if source:
            if len(source) > 500:
                errors.append("Source name too long (max 500 characters)")

        return ValidationResult(len(errors) == 0, errors, warnings)

    @staticmethod
    def validate_email(email: str) -> bool:
        """Validate email address."""
        return bool(re.match(Validator.PATTERNS["email"], email))

    @staticmethod
    def validate_jira_key(key: str) -> bool:
        """Validate JIRA ticket key."""
        return bool(re.match(Validator.PATTERNS["jira_key"], key.upper()))

    @staticmethod
    def validate_team_name(name: str) -> bool:
        """Validate team name."""
        return bool(re.match(Validator.PATTERNS["team_name"], name.lower()))

    @staticmethod
    def sanitize_text(text: str) -> str:
        """Sanitize text content."""
        if not text:
            return ""

        # Remove null bytes
        text = text.replace('\x00', '')

        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)

        # Remove control characters (except newlines, tabs)
        text = ''.join(c for c in text if ord(c) >= 32 or c in '\n\t\r')

        return text.strip()

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """Sanitize filename for safe storage."""
        # Remove path components
        filename = Path(filename).name

        # Remove special characters
        filename = re.sub(r'[^\w\s._-]', '', filename)

        # Replace spaces with underscores
        filename = re.sub(r'\s+', '_', filename)

        # Limit length
        if len(filename) > 200:
            name, ext = filename.rsplit('.', 1) if '.' in filename else (filename, '')
            filename = f"{name[:180]}.{ext}" if ext else filename[:200]

        return filename if filename else "unnamed"

    @staticmethod
    def validate_chunk_size(chunk_size: int) -> ValidationResult:
        """Validate chunk size configuration."""
        errors = []
        
        if chunk_size < 100:
            errors.append(f"Chunk size too small: {chunk_size} (minimum 100)")
        elif chunk_size > 10000:
            errors.append(f"Chunk size too large: {chunk_size} (maximum 10000)")

        return ValidationResult(len(errors) == 0, errors, [])

    @staticmethod
    def validate_similarity_threshold(threshold: float) -> ValidationResult:
        """Validate similarity threshold."""
        errors = []

        if not 0 <= threshold <= 1:
            errors.append(f"Similarity threshold must be between 0 and 1, got {threshold}")

        return ValidationResult(len(errors) == 0, errors, [])


class DataSanitizer:
    """Text sanitization utilities."""

    @staticmethod
    def sanitize_for_embedding(text: str) -> str:
        """Sanitize text before embedding."""
        text = Validator.sanitize_text(text)
        
        # Remove URLs (they don't help with embeddings)
        text = re.sub(r'https?://\S+', '', text)
        
        # Remove email addresses
        text = re.sub(r'\S+@\S+', '[EMAIL]', text)
        
        # Collapse multiple newlines
        text = re.sub(r'\n{3,}', '\n\n', text)

        return text

    @staticmethod
    def sanitize_for_storage(text: str) -> str:
        """Sanitize text for storage."""
        text = Validator.sanitize_text(text)
        
        # Normalize common patterns
        text = text.replace('\r\n', '\n')
        text = text.replace('\r', '\n')

        return text

    @staticmethod
    def extract_text_preview(text: str, max_length: int = 500) -> str:
        """Extract preview text."""
        if len(text) <= max_length:
            return text

        # Try to break at sentence boundary
        preview = text[:max_length]
        last_period = preview.rfind('.')
        
        if last_period > max_length * 0.8:
            return preview[:last_period + 1]

        return f"{preview}..."


# Validation schemas for common operations

class UploadValidation:
    """Validation schema for document uploads."""

    @staticmethod
    def validate_upload_request(
        file_path: str,
        category: str,
        component: str,
        source: str,
    ) -> Tuple[bool, List[str], List[str]]:
        """Validate complete upload request."""
        errors = []
        warnings = []

        # File validation
        file_result = Validator.validate_file(file_path)
        errors.extend(file_result.errors)
        warnings.extend(file_result.warnings)

        # Metadata validation
        metadata_result = Validator.validate_metadata(category, component, source)
        errors.extend(metadata_result.errors)
        warnings.extend(metadata_result.warnings)

        return len(errors) == 0, errors, warnings


class QueryValidation:
    """Validation schema for search queries."""

    @staticmethod
    def validate_search_query(
        query: str,
        limit: int = 5,
        component: Optional[str] = None,
    ) -> Tuple[bool, List[str]]:
        """Validate search query parameters."""
        errors = []

        if not query or len(query.strip()) < 3:
            errors.append("Query must be at least 3 characters")

        if limit < 1 or limit > 100:
            errors.append(f"Limit must be between 1 and 100, got {limit}")

        if component and not Validator.validate_team_name(component):
            errors.append(f"Invalid component: {component}")

        return len(errors) == 0, errors
