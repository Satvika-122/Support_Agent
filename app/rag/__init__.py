"""Public interface for the policy retrieval module."""

from app.rag.retriever import Retriever, RetrieverError

__all__ = ["Retriever", "RetrieverError"]
