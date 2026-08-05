"""Small immutable in-memory cosine similarity index for policy chunks."""

from __future__ import annotations

from collections.abc import Sequence
from math import sqrt

from app.domain import PolicyChunk


class VectorIndexError(Exception):
    """Raised when an in-memory vector index cannot be constructed or searched."""


class InvalidVector(VectorIndexError):
    """Raised when a vector is empty, non-numeric, or incompatible."""


class InvalidTopK(VectorIndexError):
    """Raised when a requested result count is invalid."""


class InMemoryVectorIndex:
    """Immutable cosine-similarity index aligned to a sequence of policy chunks."""

    __slots__ = ("_chunks", "_vectors", "_norms", "_dimension", "_initialized")

    def __init__(self, chunks: Sequence[PolicyChunk], embeddings: Sequence[Sequence[float]]) -> None:
        if not chunks:
            raise VectorIndexError("at least one policy chunk is required")
        if len(chunks) != len(embeddings):
            raise VectorIndexError("each policy chunk must have exactly one embedding")

        vectors = tuple(_validate_vector(vector) for vector in embeddings)
        dimension = len(vectors[0])
        if any(len(vector) != dimension for vector in vectors):
            raise InvalidVector("all embeddings must have the same dimension")

        object.__setattr__(self, "_chunks", tuple(chunks))
        object.__setattr__(self, "_vectors", vectors)
        object.__setattr__(self, "_norms", tuple(_vector_norm(vector) for vector in vectors))
        object.__setattr__(self, "_dimension", dimension)
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("InMemoryVectorIndex is read-only")
        object.__setattr__(self, name, value)

    def search(self, query_embedding: Sequence[float], top_k: int = 3) -> list[PolicyChunk]:
        """Return the highest-scoring chunks, with stable source-order tie breaking."""

        _validate_top_k(top_k)
        query_vector = _validate_vector(query_embedding)
        if len(query_vector) != self._dimension:
            raise InvalidVector(
                f"query embedding dimension {len(query_vector)} does not match index dimension {self._dimension}"
            )

        query_norm = _vector_norm(query_vector)
        scores = [
            (_cosine_similarity(query_vector, query_norm, vector, vector_norm), position)
            for position, (vector, vector_norm) in enumerate(zip(self._vectors, self._norms, strict=True))
        ]
        scores.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[position] for _, position in scores[:top_k]]


def _validate_top_k(top_k: int) -> None:
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
        raise InvalidTopK("top_k must be a positive integer")


def _validate_vector(vector: Sequence[float]) -> tuple[float, ...]:
    try:
        normalized_vector = tuple(float(value) for value in vector)
    except (TypeError, ValueError) as exc:
        raise InvalidVector("vector must contain numeric values") from exc
    if not normalized_vector:
        raise InvalidVector("vector must not be empty")
    if _vector_norm(normalized_vector) == 0:
        raise InvalidVector("vector must not have zero magnitude")
    return normalized_vector


def _vector_norm(vector: Sequence[float]) -> float:
    return sqrt(sum(value * value for value in vector))


def _cosine_similarity(
    left: Sequence[float],
    left_norm: float,
    right: Sequence[float],
    right_norm: float,
) -> float:
    return sum(left_value * right_value for left_value, right_value in zip(left, right, strict=True)) / (
        left_norm * right_norm
    )
