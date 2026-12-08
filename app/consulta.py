#!/usr/bin/env python3
"""Backwards-compatible thin facade and direct script entrypoint for Sal Terrae.

The monolithic implementation has been refactored into layered modules:
- app.config         : Environment, paths, .env persistence, multi-provider resolution
- app.models         : Typed dataclasses for chunks, sources, results, provider config
- app.providers      : Strategy + Factory pattern (Gemini, Anthropic, OpenAI-compatible + SSE)
- app.retrieval      : Paragraph chunker, cached inverted-index BM25, atomic VectorStore, RRF HybridRetriever
- app.service        : Application Service / Facade (RAG orchestration, streaming, citation linking, LRU cache)
- app.api            : Localhost HTTP server (JSON + SSE streaming)
- app.tui            : Vatican-styled TUI, input handling, and linear REPL fallback
- app.cli            : CLI argument parsing & lifecycle orchestration
"""
from pathlib import Path
import sys

# Support direct execution (`python3 app/consulta.py`) when invoked by OS launchers
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from app.api import create_http_server
from app.catalog import classify_path as _classify_path, load_catalog as _load_catalog
from app.cli import main
from app.config import (
    HARNESS,
    INDEX,
    NOTES,
    PROVIDERS,
    ROOT,
    any_provider_configured as _any_provider_configured,
    detect_default_provider as _detect_default_provider,
    detect_embed_provider as _detect_embed_provider,
    is_provider_configured,
    normalize_provider as _normalize_provider,
    provider_api_key as _provider_api_key,
    resolve_chat_config as _resolve_chat_config,
    resolve_embed_config as _resolve_embed_config,
    upsert_env_file as _upsert_env_file,
)
from app.retrieval import BM25Index, HybridRetriever, VectorIndexRepository, bm25_rank as _bm25_rank, load_chunks as _chunks
from app.service import ConsultationService, SOURCE_LINK_RE, SOURCE_TOKEN_RE, link_citations
from app.tui import VaticanTUI, prompt_api_key_if_missing as _prompt_api_key_if_missing, run_tui

_DEFAULT_SERVICE = ConsultationService()


def index_library() -> int:
    count, _meta = _DEFAULT_SERVICE.index_library()
    return count


def query(question: str, top_k: int = 6, provider: str | None = None, model: str | None = None) -> dict:
    return _DEFAULT_SERVICE.query(question, top_k=top_k, provider=provider, model=model).to_dict()


__all__ = [
    "BM25Index",
    "ConsultationService",
    "HARNESS",
    "HybridRetriever",
    "INDEX",
    "NOTES",
    "PROVIDERS",
    "ROOT",
    "SOURCE_LINK_RE",
    "SOURCE_TOKEN_RE",
    "VaticanTUI",
    "VectorIndexRepository",
    "create_http_server",
    "index_library",
    "is_provider_configured",
    "link_citations",
    "main",
    "query",
    "run_tui",
]

if __name__ == "__main__":
    main()
