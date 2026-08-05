"""Lazy Hugging Face embedding adapter used by policy retrieval."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from typing import Protocol, cast


class EmbeddingServiceError(Exception):
    """Raised when an embedding service cannot embed text."""


class InvalidEmbeddingText(EmbeddingServiceError):
    """Raised when embedding input is not usable text."""


class EmbeddingService(Protocol):
    """Embedding contract consumed by the retriever."""

    def embed(self, text: str) -> tuple[float, ...]:
        """Return one embedding vector for text."""

    def embed_batch(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        """Return one embedding vector for each input text."""


class _SentenceTransformerModel(Protocol):
    def encode(self, sentences: object, **kwargs: object) -> object:
        """Encode one or more sentences."""


class HuggingFaceEmbeddingService:
    """Lazy adapter for the BAAI/bge-small-en-v1.5 SentenceTransformer model."""

    DEFAULT_MODEL_NAME = "BAAI/bge-small-en-v1.5"

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        model_factory: Callable[[str], _SentenceTransformerModel] | None = None,
    ) -> None:
        self._model_name = model_name
        self._model_factory = model_factory
        self._model: _SentenceTransformerModel | None = None

    def embed(self, text: str) -> tuple[float, ...]:
        """Generate one normalized embedding vector."""

        return self.embed_batch((text,))[0]

    def embed_batch(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        """Generate normalized embedding vectors, loading the model on first use."""

        normalized_texts = _validate_texts(texts)
        encoded_vectors = self._get_model().encode(
            list(normalized_texts),
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return _normalize_encoded_vectors(encoded_vectors, expected_count=len(normalized_texts))

    def _get_model(self) -> _SentenceTransformerModel:
        if self._model is not None:
            return self._model

        if self._model_factory is not None:
            self._model = self._model_factory(self._model_name)
            return self._model

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingServiceError(
                "sentence-transformers is required for HuggingFaceEmbeddingService; "
                "install it before using policy retrieval"
            ) from exc

        self._model = cast(
            _SentenceTransformerModel,
            SentenceTransformer(self._model_name, local_files_only=_embedding_offline_enabled()),
        )
        return self._model


def _embedding_offline_enabled() -> bool:
    return os.getenv("HUGGINGFACE_EMBEDDING_OFFLINE", "").strip().lower() in ("1", "true", "yes")


def _validate_texts(texts: Sequence[str]) -> tuple[str, ...]:
    if not texts:
        raise InvalidEmbeddingText("at least one text value is required")

    normalized_texts: list[str] = []
    for text in texts:
        if not isinstance(text, str) or not text.strip():
            raise InvalidEmbeddingText("embedding text must be a non-empty string")
        normalized_texts.append(text.strip())
    return tuple(normalized_texts)


def _normalize_encoded_vectors(encoded_vectors: object, *, expected_count: int) -> tuple[tuple[float, ...], ...]:
    try:
        rows = tuple(encoded_vectors)  # type: ignore[arg-type]
    except TypeError as exc:
        raise EmbeddingServiceError("embedding model returned an invalid batch result") from exc

    if len(rows) != expected_count:
        raise EmbeddingServiceError("embedding model returned an unexpected number of vectors")

    vectors: list[tuple[float, ...]] = []
    for row in rows:
        try:
            vector = tuple(float(value) for value in row)  # type: ignore[union-attr]
        except (TypeError, ValueError) as exc:
            raise EmbeddingServiceError("embedding model returned a non-numeric vector") from exc
        if not vector:
            raise EmbeddingServiceError("embedding model returned an empty vector")
        vectors.append(vector)
    return tuple(vectors)
