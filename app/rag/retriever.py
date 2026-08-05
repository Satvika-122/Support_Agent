"""Public retrieval API for the policy semantic knowledge base."""

from __future__ import annotations

from app.domain import PolicyChunk
from app.rag.chunker import PolicyChunker
from app.rag.embeddings import EmbeddingService, HuggingFaceEmbeddingService, InvalidEmbeddingText
from app.rag.vector_index import InMemoryVectorIndex
from app.repositories import PolicyRepository


class RetrieverError(Exception):
    """Raised when a retrieval request is invalid."""


class Retriever:
    """Retrieve relevant policy chunks without evaluating or explaining policy."""

    __slots__ = ("_embedding_service", "_vector_index", "_initialized")

    def __init__(
        self,
        policy_repository: PolicyRepository,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        chunker = PolicyChunker(policy_repository)
        chunks = chunker.build_chunks()
        if not chunks:
            raise RetrieverError("policy repository contains no sections with retrievable content")

        service = embedding_service or HuggingFaceEmbeddingService()
        embeddings = service.embed_batch(tuple(chunk.content for chunk in chunks))
        object.__setattr__(self, "_embedding_service", service)
        object.__setattr__(self, "_vector_index", InMemoryVectorIndex(chunks, embeddings))
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("Retriever is read-only")
        object.__setattr__(self, name, value)

    def retrieve(self, query: str, top_k: int = 3) -> list[PolicyChunk]:
        """Return the top relevant policy chunks for a non-empty query."""

        try:
            query_embedding = self._embedding_service.embed(query)
        except InvalidEmbeddingText as exc:
            raise RetrieverError("query must be a non-empty string") from exc
        return self._vector_index.search(query_embedding, top_k)
