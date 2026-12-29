"""
Configuration Management for QA AI Copilot

Centralized configuration with environment variable support.
Designed for easy migration from local dev to AWS deployment.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from loguru import logger

# Load environment variables
load_dotenv()


# =============================================================================
# Directory Paths
# =============================================================================

BASE_DIR = Path(__file__).parent
GENERATED_DIR = BASE_DIR / "generated"
UPLOADS_DIR = BASE_DIR / "uploads"
KNOWLEDGE_BASE_DIR = BASE_DIR / "knowledge_base"

# Create directories if they don't exist
GENERATED_DIR.mkdir(exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)
KNOWLEDGE_BASE_DIR.mkdir(exist_ok=True)


# =============================================================================
# JIRA Configuration
# =============================================================================

JIRA_CONFIG = {
    "email": os.getenv("JIRA_EMAIL"),
    "token": os.getenv("JIRA_TOKEN"),
    "base_url": os.getenv("JIRA_BASE_URL", "").rstrip("/"),
}


def validate_jira_config() -> bool:
    """Check if JIRA credentials are configured."""
    if not JIRA_CONFIG["email"]:
        logger.warning("JIRA_EMAIL not set in environment")
        return False
    if not JIRA_CONFIG["token"]:
        logger.warning("JIRA_TOKEN not set in environment")
        return False
    if not JIRA_CONFIG["base_url"]:
        logger.warning("JIRA_BASE_URL not set in environment")
        return False
    return True


# =============================================================================
# Ollama / LLM Configuration
# =============================================================================

OLLAMA_CONFIG = {
    "base_url": os.getenv("OLLAMA_URL", "http://localhost:11434"),
    "model": os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M"),
    "embedding_model": os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
    "temperature": float(os.getenv("OLLAMA_TEMPERATURE", "0.2")),
    "timeout": int(os.getenv("OLLAMA_TIMEOUT", "300")),
}


def validate_ollama_config() -> bool:
    """Check if Ollama is configured."""
    if not OLLAMA_CONFIG["base_url"]:
        logger.warning("OLLAMA_URL not set in environment")
        return False
    return True


# =============================================================================
# Google Sheets Configuration
# =============================================================================

GOOGLE_CONFIG = {
    "service_account_file": os.getenv(
        "GOOGLE_SERVICE_ACCOUNT_FILE",
        str(BASE_DIR / "service_account.json")
    ),
    "service_account_json": os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON"),
}


def validate_google_config() -> bool:
    """Check if Google credentials are available."""
    if GOOGLE_CONFIG["service_account_json"]:
        return True
    if Path(GOOGLE_CONFIG["service_account_file"]).exists():
        return True
    logger.warning("Google Sheets credentials not configured")
    return False


# =============================================================================
# Knowledge Base Configuration
# =============================================================================

# Local path or S3 URI (for AWS migration)
# Local: "./knowledge_base"
# AWS:   "s3://your-bucket/knowledge_base"
KB_PATH = os.getenv("KB_PATH", str(KNOWLEDGE_BASE_DIR))

KB_CONFIG = {
    "path": KB_PATH,
    "domain_table": "domain_kb",
    "testcase_table": "testcase_kb",
    "similarity_threshold": float(os.getenv("KB_SIMILARITY_THRESHOLD", "0.85")),
    "domain_min_similarity": float(os.getenv("KB_DOMAIN_MIN_SIMILARITY", "0.55")),
    "domain_candidate_multiplier": int(os.getenv("KB_DOMAIN_CANDIDATE_MULTIPLIER", "4")),
    "chunk_size": int(os.getenv("KB_CHUNK_SIZE", "1800")),
    "chunk_overlap": int(os.getenv("KB_CHUNK_OVERLAP", "250")),
}


# =============================================================================
# Logging Configuration
# =============================================================================

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Configure loguru
logger.remove()  # Remove default handler
logger.add(
    lambda msg: print(msg, end=""),  # Console output
    level=LOG_LEVEL,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> - <level>{message}</level>",
    colorize=True,
)

# File logging (optional)
LOG_FILE = os.getenv("LOG_FILE")
if LOG_FILE:
    logger.add(
        LOG_FILE,
        level=LOG_LEVEL,
        rotation="10 MB",
        retention="7 days",
    )


# =============================================================================
# Application Settings
# =============================================================================

APP_CONFIG = {
    "app_name": "Sentinel QA",
    "version": "1.0.0",
    "user_role": os.getenv("APP_USER_ROLE", "admin").strip().lower(),
    "assistant_max_sessions": max(1, int(os.getenv("ASSISTANT_MAX_SESSIONS", "5"))),
    "max_test_cases_per_generation": 50,
    "supported_file_types": [
        ".pdf", ".docx", ".pptx", ".xlsx", ".xls",
        ".csv", ".json", ".txt", ".log", ".yaml", ".yml", ".xml", ".zip"
    ],
}


# =============================================================================
# Utility Functions
# =============================================================================

def get_ollama_generate_url() -> str:
    """Get the full URL for Ollama generate endpoint."""
    base = OLLAMA_CONFIG["base_url"].rstrip("/")
    return f"{base}/api/generate"


def get_ollama_embed_url() -> str:
    """Get the full URL for Ollama embeddings endpoint."""
    base = OLLAMA_CONFIG["base_url"].rstrip("/")
    return f"{base}/api/embeddings"


def print_config_status():
    """Print current configuration status for debugging."""
    logger.info(f"=== {APP_CONFIG['app_name']} v{APP_CONFIG['version']} ===")
    logger.info(f"JIRA configured: {validate_jira_config()}")
    logger.info(f"Ollama configured: {validate_ollama_config()}")
    logger.info(f"Google Sheets configured: {validate_google_config()}")
    logger.info(f"Knowledge Base path: {KB_PATH}")
