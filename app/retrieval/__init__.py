"""Retrieval package exports (chunking, cached BM25, atomic vector store, hybrid RRF)."""
from app.retrieval.bm25 import BM25Index, PT_STOPWORDS, bm25_rank, tokenize_pt
from app.retrieval.chunker import DEFAULT_MAX_CHARS, DEFAULT_OVERLAP_CHARS, load_chunks
from app.retrieval.hybrid import HybridRetriever, reciprocal_rank_fusion
from app.retrieval.router import (
    detect_target_documents,
    extract_paragraph_chunks,
    extract_paragraph_numbers,
    is_full_document_intent,
    load_full_document_blocks,
)
from app.retrieval.vector_store import VectorIndexRepository

__all__ = [
    "BM25Index",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_OVERLAP_CHARS",
    "HybridRetriever",
    "PT_STOPWORDS",
    "VectorIndexRepository",
    "bm25_rank",
    "detect_target_documents",
    "extract_paragraph_chunks",
    "extract_paragraph_numbers",
    "is_full_document_intent",
    "load_chunks",
    "load_full_document_blocks",
    "reciprocal_rank_fusion",
    "tokenize_pt",
]
