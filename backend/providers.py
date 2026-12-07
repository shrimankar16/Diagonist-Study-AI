"""
providers.py - The ONLY place that talks to an AI vendor.

Two interchangeable providers:

GeminiProvider   real embeddings + LLM through the Google GenAI SDK.
OfflineProvider  no network. Embeddings are hashed word vectors (lexical
                 similarity) and the LLM-style tasks are answered by simple
                 rule-based code in `offline.py`. It exists so the app can be
                 demoed, tested and CI-checked without an API key.

Both expose the same three methods, so swapping vendors means changing this
file only (OpenAI, Claude, etc. would be a third class).
"""
import hashlib
import json
import math
import re
import time
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .config import settings

T = TypeVar("T", bound=BaseModel)


class AIProviderError(RuntimeError):
    """Raised when the AI backend fails after retries."""


class AIProvider(ABC):
    name: str = "base"
    is_offline: bool = False

    @property
    def embedding_tag(self) -> str:
        """Short id used in the vector collection name, so vectors from
        different embedding models (different sizes) are never mixed."""
        return re.sub(r"[^a-zA-Z0-9]+", "-", self.name).strip("-").lower()

    @abstractmethod
    def embed(self, texts: list[str], is_query: bool = False) -> list[list[float]]:
        """Turn texts into vectors. `is_query` hints retrieval-style embedding."""

    @abstractmethod
    def generate_text(self, prompt: str) -> str:
        """Free-form text answer."""

    def generate_json(self, prompt: str, schema: type[T]) -> T:
        """Ask for JSON and validate it against a Pydantic schema.
        Retries once with the validation error appended, which fixes most
        malformed replies."""
        last_error = ""
        for attempt in range(2):
            full_prompt = prompt if attempt == 0 else (
                f"{prompt}\n\nYour previous reply was invalid: {last_error}\n"
                "Return ONLY valid JSON that matches the requested structure."
            )
            raw = self.generate_text(full_prompt)
            try:
                return schema.model_validate(_parse_json(raw))
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:500]
        raise AIProviderError(f"Model returned invalid JSON twice: {last_error}")


def _parse_json(raw: str):
    """Parse JSON that may be wrapped in ```json fences or have chatter around it."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback: grab the outermost {...} or [...] block.
        match = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
        if not match:
            raise ValueError("no JSON found in model reply")
        return json.loads(match.group(1))


# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------
class GeminiProvider(AIProvider):
    """Google Gemini via the `google-genai` SDK."""

    def __init__(self, api_key: str):
        # Imported here so offline mode works even if the SDK is not installed.
        from google import genai

        self._genai = genai
        self._client = genai.Client(api_key=api_key)
        self.name = f"gemini-{settings.embedding_model}"

    @staticmethod
    def _retry(fn, attempts: int = 3):
        """Call fn(); on failure wait 1s, 2s, 4s then raise AIProviderError."""
        delay = 1.0
        for i in range(attempts):
            try:
                return fn()
            except Exception as exc:  # SDK raises many different error types
                if i == attempts - 1:
                    raise AIProviderError(f"Gemini request failed: {exc}") from exc
                time.sleep(delay)
                delay *= 2

    def embed(self, texts: list[str], is_query: bool = False) -> list[list[float]]:
        from google.genai import types

        task = "RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT"
        vectors: list[list[float]] = []
        for i in range(0, len(texts), 64):  # the API accepts limited batch sizes
            batch = texts[i : i + 64]
            resp = self._retry(
                lambda b=batch: self._client.models.embed_content(
                    model=settings.embedding_model,
                    contents=b,
                    config=types.EmbedContentConfig(task_type=task),
                )
            )
            vectors.extend([list(e.values) for e in resp.embeddings])
        return vectors

    def generate_text(self, prompt: str) -> str:
        from google.genai import types

        resp = self._retry(
            lambda: self._client.models.generate_content(
                model=settings.llm_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2),
            )
        )
        return resp.text or ""


# --------------------------------------------------------------------------
# Offline
# --------------------------------------------------------------------------
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was",
    "were", "be", "by", "with", "as", "at", "it", "its", "this", "that", "these",
    "those", "from", "which", "what", "when", "how", "why", "state", "explain",
    "define", "describe", "write", "short", "note", "about", "into", "than", "then",
}
EMBED_DIM = 384


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with stop-words removed (shared with offline.py)."""
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


class OfflineProvider(AIProvider):
    """Deterministic, network-free stand-in. See module docstring."""

    name = "offline"
    is_offline = True

    def embed(self, texts: list[str], is_query: bool = False) -> list[list[float]]:
        """Hashing-trick embedding: each word (and word pair) increments one of
        384 buckets; the vector is then L2-normalised so cosine works."""
        out = []
        for text in texts:
            vec = [0.0] * EMBED_DIM
            tokens = tokenize(text)
            grams = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
            for g in grams:
                h = int(hashlib.md5(g.encode()).hexdigest(), 16)
                sign = 1.0 if (h >> 100) & 1 else -1.0
                vec[h % EMBED_DIM] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out

    def generate_text(self, prompt: str) -> str:  # pragma: no cover - never used
        raise AIProviderError("Offline provider has no text generation; offline.py is used instead.")


_provider: AIProvider | None = None


def get_provider() -> AIProvider:
    """Return the process-wide provider (created on first use)."""
    global _provider
    if _provider is None:
        choice = settings.ai_provider
        has_key = bool(settings.gemini_api_key)
        if choice == "gemini" and not has_key:
            raise AIProviderError("AI_PROVIDER=gemini but GEMINI_API_KEY is empty.")
        if choice == "gemini" or (choice == "auto" and has_key):
            _provider = GeminiProvider(settings.gemini_api_key)
        else:
            _provider = OfflineProvider()
    return _provider
