"""
Ollama LLM Client for QA AI Copilot

Handles all interactions with the Ollama API including:
- Text generation (test cases, test plans)
- Embeddings (for knowledge base similarity search)
- Robust error handling and retry logic
"""

import httpx
import json
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)
from loguru import logger

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import (
    OLLAMA_CONFIG,
    get_ollama_generate_url,
    get_ollama_embed_url,
)


# =============================================================================
# Exceptions
# =============================================================================

class OllamaError(Exception):
    """Base exception for Ollama-related errors."""
    pass


class OllamaConnectionError(OllamaError):
    """Raised when unable to connect to Ollama."""
    pass


class OllamaModelError(OllamaError):
    """Raised when model is not available or invalid."""
    pass


class OllamaResponseError(OllamaError):
    """Raised when response is invalid or empty."""
    pass


# =============================================================================
# LLM Generation
# =============================================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
    before_sleep=lambda retry_state: logger.warning(
        f"LLM call failed, retrying... (attempt {retry_state.attempt_number})"
    ),
)
def call_llm(prompt: str, temperature: float = None) -> str:
    """
    Call Ollama LLM for text generation.
    
    Args:
        prompt: The prompt to send to the LLM
        temperature: Override default temperature (0.0-1.0)
    
    Returns:
        Generated text response
    
    Raises:
        OllamaConnectionError: Cannot connect to Ollama
        OllamaModelError: Model not available
        OllamaResponseError: Invalid response received
    """
    url = get_ollama_generate_url()
    model = OLLAMA_CONFIG["model"]
    temp = temperature if temperature is not None else OLLAMA_CONFIG["temperature"]
    timeout = OLLAMA_CONFIG["timeout"]
    
    logger.info(f"Calling LLM (model: {model}, temp: {temp})")
    logger.debug(f"Prompt length: {len(prompt)} chars")
    
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                url,
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": temp,
                        "num_predict": 8192,  # Max tokens
                    }
                }
            )
            
            # Check for HTTP errors
            if response.status_code == 404:
                raise OllamaModelError(
                    f"Model '{model}' not found. Run: ollama pull {model}"
                )
            
            response.raise_for_status()
            
            # Parse response
            data = response.json()
            
            if "response" not in data:
                raise OllamaResponseError(
                    f"Invalid response format: {list(data.keys())}"
                )
            
            result = data["response"].strip()
            
            if not result:
                raise OllamaResponseError("Empty response from LLM")
            
            logger.info(f"LLM response received ({len(result)} chars)")
            return result
            
    except httpx.ConnectError as e:
        logger.error(f"Cannot connect to Ollama at {url}")
        raise OllamaConnectionError(
            f"Cannot connect to Ollama. Is it running? URL: {url}"
        ) from e
    
    except httpx.TimeoutException as e:
        logger.error(f"Ollama request timed out after {timeout}s")
        raise OllamaConnectionError(
            f"Request timed out after {timeout}s. The model may be overloaded."
        ) from e


def call_llm_stream(prompt: str, temperature: float = None):
    """Stream Ollama text generation chunks as they arrive.

    Yields:
        str: incremental response chunks from Ollama.
    """
    url = get_ollama_generate_url()
    model = OLLAMA_CONFIG["model"]
    temp = temperature if temperature is not None else OLLAMA_CONFIG["temperature"]
    timeout = OLLAMA_CONFIG["timeout"]

    logger.info(f"Streaming LLM response (model: {model}, temp: {temp})")
    logger.debug(f"Prompt length: {len(prompt)} chars")

    try:
        with httpx.Client(timeout=timeout) as client:
            with client.stream(
                "POST",
                url,
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": True,
                    "options": {
                        "temperature": temp,
                        "num_predict": 8192,
                    },
                },
            ) as response:
                if response.status_code == 404:
                    raise OllamaModelError(
                        f"Model '{model}' not found. Run: ollama pull {model}"
                    )

                response.raise_for_status()

                for line in response.iter_lines():
                    if not line:
                        continue

                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        logger.debug("Skipping non-JSON streaming line from Ollama")
                        continue

                    if data.get("error"):
                        raise OllamaResponseError(str(data.get("error")))

                    chunk = str(data.get("response", ""))
                    if chunk:
                        yield chunk

                    if data.get("done"):
                        break

    except httpx.ConnectError as e:
        logger.error(f"Cannot connect to Ollama at {url}")
        raise OllamaConnectionError(
            f"Cannot connect to Ollama. Is it running? URL: {url}"
        ) from e

    except httpx.TimeoutException as e:
        logger.error(f"Ollama streaming request timed out after {timeout}s")
        raise OllamaConnectionError(
            f"Streaming request timed out after {timeout}s. The model may be overloaded."
        ) from e


# =============================================================================
# Embeddings
# =============================================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
)
def get_embedding(text: str) -> list[float]:
    """
    Get embedding vector for text using Ollama.
    
    Args:
        text: Text to embed
    
    Returns:
        Embedding vector (list of floats)
    
    Raises:
        OllamaError: On any embedding failure
    """
    url = get_ollama_embed_url()
    model = OLLAMA_CONFIG["embedding_model"]
    
    # Truncate very long texts to avoid issues
    max_chars = 8000
    if len(text) > max_chars:
        text = text[:max_chars]
        logger.debug(f"Truncated text to {max_chars} chars for embedding")
    
    try:
        with httpx.Client(timeout=60) as client:
            response = client.post(
                url,
                json={
                    "model": model,
                    "prompt": text,
                }
            )
            
            if response.status_code == 404:
                raise OllamaModelError(
                    f"Embedding model '{model}' not found. Run: ollama pull {model}"
                )
            
            response.raise_for_status()
            
            data = response.json()
            
            if "embedding" not in data:
                raise OllamaResponseError(
                    f"No embedding in response: {list(data.keys())}"
                )
            
            return data["embedding"]
            
    except httpx.ConnectError as e:
        raise OllamaConnectionError(
            f"Cannot connect to Ollama for embeddings. URL: {url}"
        ) from e


def get_embeddings_batch(texts: list[str]) -> list[list[float]]:
    """
    Get embeddings for multiple texts.
    
    Args:
        texts: List of texts to embed
    
    Returns:
        List of embedding vectors
    """
    embeddings = []
    for i, text in enumerate(texts):
        logger.debug(f"Embedding text {i+1}/{len(texts)}")
        embeddings.append(get_embedding(text))
    return embeddings


# =============================================================================
# Health Check
# =============================================================================

def check_ollama_health() -> dict:
    """
    Check if Ollama is running and models are available.
    
    Returns:
        Dict with status information
    """
    base_url = OLLAMA_CONFIG["base_url"].rstrip("/")
    
    result = {
        "connected": False,
        "model_available": False,
        "embed_model_available": False,
        "error": None,
    }
    
    try:
        with httpx.Client(timeout=10) as client:
            # Check connection
            response = client.get(f"{base_url}/api/tags")
            response.raise_for_status()
            
            result["connected"] = True
            
            # Check available models
            data = response.json()
            available_models = [m["name"] for m in data.get("models", [])]
            
            model = OLLAMA_CONFIG["model"]
            embed_model = OLLAMA_CONFIG["embedding_model"]
            
            # Check main model (handle both "qwen2.5:14b" and "qwen2.5" formats)
            model_base = model.split(":")[0]
            result["model_available"] = any(
                m.startswith(model_base) or m == model
                for m in available_models
            )
            
            # Check embedding model
            embed_base = embed_model.split(":")[0]
            result["embed_model_available"] = any(
                m.startswith(embed_base) or m == embed_model
                for m in available_models
            )
            
            if not result["model_available"]:
                result["error"] = f"Model '{model}' not found. Available: {available_models}"
            
    except httpx.ConnectError:
        result["error"] = f"Cannot connect to Ollama at {base_url}"
    except Exception as e:
        result["error"] = str(e)
    
    return result