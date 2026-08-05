from collections.abc import Sequence
from unittest import TestCase
from unittest.mock import patch

from app.data.policy_loader import PolicyData, PolicySection
from app.domain import PolicyChunk
from app.rag import Retriever
from app.rag.chunker import PolicyChunker
from app.rag.embeddings import HuggingFaceEmbeddingService, InvalidEmbeddingText, _embedding_offline_enabled
from app.rag.retriever import RetrieverError
from app.rag.vector_index import InMemoryVectorIndex, InvalidTopK, InvalidVector, VectorIndexError
from app.repositories import PolicyRepository


class ChunkerTests(TestCase):
    def setUp(self) -> None:
        self.chunker = PolicyChunker(PolicyRepository(_policy_data()))

    def test_chunk_generation_creates_domain_models(self) -> None:
        chunks = self.chunker.build_chunks()

        self.assertEqual(len(chunks), 4)
        self.assertTrue(all(isinstance(chunk, PolicyChunk) for chunk in chunks))

    def test_chunks_preserve_headings_parent_hierarchy_and_context(self) -> None:
        dispatch_chunk = self.chunker.build_chunks()[1]

        self.assertEqual(dispatch_chunk.section_id, "shipping.dispatch-times")
        self.assertEqual(dispatch_chunk.heading, "Dispatch times")
        self.assertEqual(dispatch_chunk.parent_headings, ("Shipping",))
        self.assertIn("Section: Shipping > Dispatch times", dispatch_chunk.content)
        self.assertIn("Orders dispatch within one business day.", dispatch_chunk.content)

    def test_chunk_order_is_deterministic_depth_first_source_order(self) -> None:
        chunks = self.chunker.build_chunks()

        self.assertEqual(
            [chunk.section_id for chunk in chunks],
            ["shipping", "shipping.dispatch-times", "returns", "returns.return-window"],
        )


class EmbeddingServiceTests(TestCase):
    def test_embedding_service_loads_model_lazily_and_supports_batches(self) -> None:
        factory_calls: list[str] = []
        service = HuggingFaceEmbeddingService(model_factory=lambda name: _FakeModel(factory_calls, name))

        self.assertEqual(factory_calls, [])
        self.assertEqual(service.embed("returns"), (7.0, 1.0))
        self.assertEqual(factory_calls, ["BAAI/bge-small-en-v1.5"])
        self.assertEqual(service.embed_batch(("shipping", "exchange")), ((8.0, 1.0), (8.0, 1.0)))
        self.assertEqual(factory_calls, ["BAAI/bge-small-en-v1.5"])

    def test_embedding_service_rejects_empty_text(self) -> None:
        service = HuggingFaceEmbeddingService(model_factory=lambda name: _FakeModel([], name))

        with self.assertRaises(InvalidEmbeddingText):
            service.embed("   ")

    def test_embedding_offline_flag_uses_environment(self) -> None:
        with patch.dict("os.environ", {"HUGGINGFACE_EMBEDDING_OFFLINE": "1"}):
            self.assertTrue(_embedding_offline_enabled())
        with patch.dict("os.environ", {"HUGGINGFACE_EMBEDDING_OFFLINE": "false"}):
            self.assertFalse(_embedding_offline_enabled())


class VectorIndexTests(TestCase):
    def setUp(self) -> None:
        self.chunks = _chunks()
        self.index = InMemoryVectorIndex(self.chunks, ((1.0, 0.0), (0.0, 1.0), (0.8, 0.2)))

    def test_cosine_similarity_search_returns_relevant_chunks(self) -> None:
        result = self.index.search((1.0, 0.0), top_k=2)

        self.assertEqual([chunk.section_id for chunk in result], ["returns", "returns.return-window"])
        self.assertTrue(all(isinstance(chunk, PolicyChunk) for chunk in result))

    def test_identical_scores_preserve_source_order(self) -> None:
        index = InMemoryVectorIndex(self.chunks[:2], ((1.0, 0.0), (0.0, 1.0)))
        result = index.search((1.0, 1.0), top_k=2)

        self.assertEqual([chunk.section_id for chunk in result], ["returns", "shipping"])

    def test_vector_index_rejects_invalid_vectors_and_top_k(self) -> None:
        with self.assertRaises(VectorIndexError):
            InMemoryVectorIndex(self.chunks, ((1.0, 0.0), (0.0, 1.0)))
        with self.assertRaises(InvalidVector):
            self.index.search((0.0, 0.0))
        with self.assertRaises(InvalidTopK):
            self.index.search((1.0, 0.0), top_k=0)


class RetrieverTests(TestCase):
    def setUp(self) -> None:
        self.embedding_service = _KeywordEmbeddingService()
        self.retriever = Retriever(PolicyRepository(_policy_data()), self.embedding_service)

    def test_retriever_builds_policy_embeddings_once(self) -> None:
        self.assertEqual(self.embedding_service.batch_calls, 1)

        self.retriever.retrieve("return window")
        self.retriever.retrieve("shipping")

        self.assertEqual(self.embedding_service.batch_calls, 1)
        self.assertEqual(self.embedding_service.embed_calls, 2)

    def test_retrieve_returns_top_k_domain_models_only(self) -> None:
        result = self.retriever.retrieve("return window", top_k=2)

        self.assertEqual([chunk.section_id for chunk in result], ["returns", "returns.return-window"])
        self.assertTrue(all(isinstance(chunk, PolicyChunk) for chunk in result))
        self.assertFalse(hasattr(self.retriever, "vectors"))

    def test_retrieve_honors_top_k_and_unknown_queries(self) -> None:
        self.assertEqual(len(self.retriever.retrieve("shipping", top_k=1)), 1)
        self.assertEqual(len(self.retriever.retrieve("unrelated question", top_k=10)), 4)

    def test_retrieve_rejects_empty_query(self) -> None:
        with self.assertRaisesRegex(RetrieverError, "non-empty"):
            self.retriever.retrieve(" ")

    def test_identical_queries_have_deterministic_ordering(self) -> None:
        first = self.retriever.retrieve("return policy", top_k=3)
        second = self.retriever.retrieve("return policy", top_k=3)

        self.assertEqual([chunk.chunk_id for chunk in first], [chunk.chunk_id for chunk in second])

    def test_retriever_is_immutable(self) -> None:
        with self.assertRaisesRegex(AttributeError, "read-only"):
            self.retriever._vector_index = None  # type: ignore[misc]


class _FakeModel:
    def __init__(self, factory_calls: list[str], model_name: str) -> None:
        factory_calls.append(model_name)

    def encode(self, sentences: object, **kwargs: object) -> list[list[float]]:
        return [[float(len(sentence)), 1.0] for sentence in sentences]  # type: ignore[union-attr]


class _KeywordEmbeddingService:
    def __init__(self) -> None:
        self.batch_calls = 0
        self.embed_calls = 0

    def embed_batch(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        self.batch_calls += 1
        return tuple(self._embedding(text) for text in texts)

    def embed(self, text: str) -> tuple[float, ...]:
        if not isinstance(text, str) or not text.strip():
            raise InvalidEmbeddingText("embedding text must be a non-empty string")
        self.embed_calls += 1
        return self._embedding(text)

    @staticmethod
    def _embedding(text: str) -> tuple[float, ...]:
        normalized_text = text.lower()
        if "return" in normalized_text:
            return (1.0, 0.0)
        if "shipping" in normalized_text or "dispatch" in normalized_text:
            return (0.0, 1.0)
        return (1.0, 1.0)


def _policy_data() -> PolicyData:
    return PolicyData(
        title="Trendly Policy",
        raw_markdown="# Trendly Policy",
        sections=(
            PolicySection(
                section_id="shipping",
                heading="Shipping",
                level=2,
                content="Shipping policy for delivery estimates.",
                children=(
                    PolicySection(
                        section_id="shipping.dispatch-times",
                        heading="Dispatch times",
                        level=3,
                        content="Orders dispatch within one business day.",
                    ),
                ),
            ),
            PolicySection(
                section_id="returns",
                heading="Returns",
                level=2,
                content="Returns are available within thirty days.",
                children=(
                    PolicySection(
                        section_id="returns.return-window",
                        heading="Return window",
                        level=3,
                        content="The return window is thirty calendar days.",
                    ),
                ),
            ),
        ),
    )


def _chunks() -> tuple[PolicyChunk, ...]:
    return (
        PolicyChunk(
            chunk_id="policy:returns",
            section_id="returns",
            heading="Returns",
            content="Section: Returns\n\nReturn policy.",
        ),
        PolicyChunk(
            chunk_id="policy:shipping",
            section_id="shipping",
            heading="Shipping",
            content="Section: Shipping\n\nShipping policy.",
        ),
        PolicyChunk(
            chunk_id="policy:returns.return-window",
            section_id="returns.return-window",
            heading="Return window",
            parent_headings=("Returns",),
            content="Section: Returns > Return window\n\nThirty days.",
        ),
    )
