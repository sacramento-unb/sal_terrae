"""Unit tests for chunker deduplication, BM25 inverted index, atomic VectorStore, and RRF."""
from pathlib import Path
import tempfile
import unittest

from app.models import Chunk
from app.retrieval import (
    BM25Index,
    HybridRetriever,
    VectorIndexRepository,
    load_chunks,
    reciprocal_rank_fusion,
)


class _StubEmbedder:
    def embed_query(self, _text: str) -> list[float]:
        return [1.0, 0.0, 0.0]


class TestRetrieval(unittest.TestCase):
    def test_chunker_excludes_duplicated_por_tema_and_respects_size(self):
        chunks = load_chunks(max_chars=1800, overlap_chars=250, exclude_duplicated_notes=True)
        self.assertGreater(len(chunks), 500)
        for path, text in chunks:
            self.assertNotIn("/referencias/por-tema/", f"/{path}")
            self.assertGreater(len(text), 0)

    def test_bm25_inverted_index_finds_subsidiariedade(self):
        chunks = [
            Chunk(path="a.md", text="O princípio da subsidiariedade protege a iniciativa da pessoa e das comunidades."),
            Chunk(path="b.md", text="O princípio da ecologia integral trata do cuidado com a casa comum e a criação."),
            Chunk(path="c.md", text="O trabalho humano possui dimensão subjetiva e dimensão objetiva."),
        ]
        idx = BM25Index(chunks)
        hits = idx.search("O que é o princípio da subsidiariedade?", top_k=2)
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0][0], 0)
        self.assertGreater(hits[0][1], hits[1][1])

    def test_reciprocal_rank_fusion_promotes_consensus_document(self):
        vec_rank = [(2, 0.91), (0, 0.89), (1, 0.50)]
        bm25_rank = [(0, 0.85), (1, 0.70), (2, 0.20)]
        fused = reciprocal_rank_fusion(vec_rank, bm25_rank, weights=(0.65, 0.35), k=60, top_k=3)
        # Doc 0 is rank #2 in vector + rank #1 in BM25 -> should beat doc 2 (#1 vector, #3 bm25)
        self.assertEqual(fused[0][0], 0)
        self.assertTrue(0.0 < fused[0][1] <= 1.0)

    def test_vector_repository_atomic_save_cache_and_cosine_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx_path = Path(tmp) / "indice" / "vetores.json"
            repo = VectorIndexRepository(index_path=idx_path)
            rows = [
                {"path": "p1.md", "text": "subsidiariedade e bem comum", "vector": [1.0, 0.0, 0.0]},
                {"path": "p2.md", "text": "paz internacional e justiça", "vector": [0.0, 1.0, 0.0]},
                {"path": "p3.md", "text": "família e solidariedade", "vector": [0.6, 0.8, 0.0]},
            ]
            count = repo.save("gemini", "gemini-embedding-001", rows)
            self.assertEqual(count, 3)
            self.assertEqual(repo.chunk_count(), 3)
            self.assertTrue(repo.exists())
            self.assertTrue(repo.meta_path.exists())
            self.assertTrue(repo.bin_path.exists())
            self.assertEqual(repo.metadata()["format"], "binary-f32")

            cos_hits = repo.cosine_search([1.0, 0.0, 0.0], top_k=2)
            self.assertEqual(cos_hits[0][0], 0)
            self.assertAlmostEqual(cos_hits[0][1], 1.0, places=5)
            self.assertEqual(cos_hits[1][0], 2)
            self.assertAlmostEqual(cos_hits[1][1], 0.6, places=5)

            # Hybrid retriever with stub embedder returns hybrid mode
            retriever = HybridRetriever(repo)
            retriever._resolve_query_embedder = lambda _meta: _StubEmbedder()  # type: ignore[method-assign]
            ranked, mode = retriever.retrieve("subsidiariedade", top_k=2)
            self.assertIn("hybrid", mode)
            self.assertEqual(ranked[0][0].path, "p1.md")


if __name__ == "__main__":
    unittest.main()
