"""Application Service / Facade coordinating retrieval, LLM generation, streaming, and caching."""
from collections import OrderedDict
from collections.abc import Callable
import os
import re
import threading
import time

from app.config import (
    HARNESS,
    PROVIDERS,
    default_top_k,
    is_fast_mode,
    is_provider_configured,
    resolve_chat_config,
    resolve_embed_config,
)
from app.models import QueryResult, RetrievedSource
from app.providers import create_chat_provider, create_embed_provider
from app.retrieval import HybridRetriever, VectorIndexRepository, load_chunks

SOURCE_LINK_RE = re.compile(r"\[(S\d+)\]\(salterrae://source/(S\d+)\)")
SOURCE_TOKEN_RE = re.compile(r"\[(S\d+)\]")
# Matches single or grouped source brackets like [S1], [S1, S2], [S1; S3] not already followed by (salterrae://
_SOURCE_GROUP_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)*)\](?!\(salterrae://)")

DEFAULT_TOP_K = int(os.getenv("SAL_TERRAE_TOP_K", "6") or "6")
QUERY_CACHE_SIZE = 64
QUERY_CACHE_TTL_SEC = 600


def link_citations(text: str, valid_ids: set[str]) -> str:
    """Converts `[S1]` and grouped `[S1, S2]` citations into clickable `salterrae://source/S#` links."""
    if not text or not valid_ids:
        return text

    def _replace_group(match: re.Match) -> str:
        inner = match.group(1)
        tokens = [tok.strip() for tok in re.split(r"[,;]", inner) if tok.strip()]
        if not tokens:
            return match.group(0)
        if not any(tok in valid_ids for tok in tokens):
            return match.group(0)
        rendered = [
            f"[{tok}](salterrae://source/{tok})" if tok in valid_ids else f"[{tok}]"
            for tok in tokens
        ]
        return " ".join(rendered)

    return _SOURCE_GROUP_RE.sub(_replace_group, text)


class ConsultationService:
    """Thread-safe Application Service / Facade for RAG indexing, querying, streaming, and status."""

    def __init__(
        self,
        repository: VectorIndexRepository | None = None,
        retriever: HybridRetriever | None = None,
        chat_provider_factory=create_chat_provider,
        embed_provider_factory=create_embed_provider,
    ):
        self.repository = repository or VectorIndexRepository()
        self.retriever = retriever or HybridRetriever(self.repository)
        self._chat_factory = chat_provider_factory
        self._embed_factory = embed_provider_factory
        self._reindex_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._query_cache: OrderedDict[tuple, tuple[float, QueryResult]] = OrderedDict()

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._query_cache.clear()

    def _cache_get(self, key: tuple) -> QueryResult | None:
        now = time.monotonic()
        with self._cache_lock:
            entry = self._query_cache.get(key)
            if not entry:
                return None
            ts, result = entry
            if now - ts > QUERY_CACHE_TTL_SEC:
                self._query_cache.pop(key, None)
                return None
            self._query_cache.move_to_end(key)
            return QueryResult(
                answer=result.answer,
                provider=result.provider,
                model=result.model,
                retrieval_model=result.retrieval_model,
                sources=result.sources,
                cached=True,
                latency_ms=0,
            )

    def _cache_put(self, key: tuple, result: QueryResult) -> None:
        with self._cache_lock:
            self._query_cache[key] = (time.monotonic(), result)
            self._query_cache.move_to_end(key)
            while len(self._query_cache) > QUERY_CACHE_SIZE:
                self._query_cache.popitem(last=False)

    def index_library(self, batch_size: int = 16) -> tuple[int, dict]:
        """Builds/rebuilds the local vector or BM25 index atomically."""
        with self._reindex_lock:
            chunks = load_chunks(notes_dir=self.repository.notes_dir, root_dir=self.repository.root_dir)
            if not chunks:
                raise RuntimeError(f"Nenhum arquivo Markdown encontrado em {self.repository.notes_dir}.")

            embed_cfg = resolve_embed_config(index_path=self.repository.index_path)
            embedder = self._embed_factory(embed_cfg)

            rows: list[dict] = []
            if embedder is None:
                for path, content in chunks:
                    rows.append({"path": path, "text": content, "vector": []})
                prov_used = "bm25"
                model_used = "bm25-local"
            else:
                for start in range(0, len(chunks), batch_size):
                    batch = chunks[start:start + batch_size]
                    vectors = embedder.embed_documents([content for _, content in batch])
                    rows.extend(
                        {"path": path, "text": content, "vector": vec}
                        for (path, content), vec in zip(batch, vectors)
                    )
                prov_used = embed_cfg["provider"]
                model_used = embed_cfg["model"]

            count = self.repository.save(prov_used, model_used, rows)
            self.clear_cache()
            return count, {"provider": prov_used, "model": model_used}

    def _build_sources_and_context(
        self,
        question: str,
        top_k: int,
    ) -> tuple[list[RetrievedSource], str, str]:
        ranked_pairs, retrieval_mode = self.retriever.retrieve(question, top_k=top_k)
        sources: list[RetrievedSource] = []
        context_blocks: list[str] = []
        for idx, (chunk, score) in enumerate(ranked_pairs, start=1):
            sid = f"S{idx}"
            sources.append(
                RetrievedSource(
                    id=sid,
                    href=f"salterrae://source/{sid}",
                    file=chunk.path,
                    score=round(float(score), 4),
                    excerpt=chunk.text[:900],
                    text=chunk.text,
                )
            )
            context_blocks.append(f"FONTE [{sid}] — {chunk.path}\n{chunk.text}")
        return sources, "\n\n---\n\n".join(context_blocks), retrieval_mode

    def query(
        self,
        question: str,
        top_k: int | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> QueryResult:
        """Executes a synchronous evidence-grounded RAG consultation (with LRU cache)."""
        t0 = time.perf_counter()
        eff_top_k = default_top_k() if top_k is None else top_k
        chat_cfg = resolve_chat_config(provider, model)
        _p, _m, _chunks, _bm25, stamp = self.repository.snapshot()
        cache_key = (question.strip().lower(), eff_top_k, chat_cfg.provider, chat_cfg.model, is_fast_mode(), stamp)
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        sources, context, retrieval_mode = self._build_sources_and_context(question, eff_top_k)
        user_prompt = f"Pergunta: {question}\n\nMaterial recuperado (única base autorizada):\n{context}"
        chat_provider = self._chat_factory(chat_cfg)
        raw_text = chat_provider.generate(HARNESS, user_prompt)
        linked = link_citations(raw_text, {s.id for s in sources})

        result = QueryResult(
            answer=linked,
            provider=chat_cfg.provider,
            model=chat_cfg.model,
            retrieval_model=retrieval_mode,
            sources=sources,
            cached=False,
            latency_ms=int(round((time.perf_counter() - t0) * 1000)),
        )
        self._cache_put(cache_key, result)
        return result

    def query_stream(
        self,
        question: str,
        top_k: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        on_sources: Callable[[list[RetrievedSource], str], None] | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> QueryResult:
        """Streams retrieval sources immediately and LLM tokens live as they arrive."""
        t0 = time.perf_counter()
        eff_top_k = default_top_k() if top_k is None else top_k
        chat_cfg = resolve_chat_config(provider, model)
        _p, _m, _chunks, _bm25, stamp = self.repository.snapshot()
        cache_key = (question.strip().lower(), eff_top_k, chat_cfg.provider, chat_cfg.model, is_fast_mode(), stamp)
        cached = self._cache_get(cache_key)
        if cached is not None:
            if on_sources:
                on_sources(cached.sources, cached.retrieval_model)
            if on_delta and cached.answer:
                on_delta(cached.answer)
            return cached

        sources, context, retrieval_mode = self._build_sources_and_context(question, eff_top_k)
        if on_sources:
            on_sources(sources, retrieval_mode)

        user_prompt = f"Pergunta: {question}\n\nMaterial recuperado (única base autorizada):\n{context}"
        chat_provider = self._chat_factory(chat_cfg)

        parts: list[str] = []
        for delta in chat_provider.stream(HARNESS, user_prompt):
            parts.append(delta)
            if on_delta:
                on_delta(delta)

        raw_text = "".join(parts)
        linked = link_citations(raw_text, {s.id for s in sources})
        result = QueryResult(
            answer=linked,
            provider=chat_cfg.provider,
            model=chat_cfg.model,
            retrieval_model=retrieval_mode,
            sources=sources,
            cached=False,
            latency_ms=int(round((time.perf_counter() - t0) * 1000)),
        )
        self._cache_put(cache_key, result)
        return result

    def health(self) -> dict:
        chat_cfg = resolve_chat_config()
        meta = self.repository.metadata()
        embed_cfg = resolve_embed_config(
            index_meta=meta,
            index_path=self.repository.index_path,
        )
        return {
            "ok": True,
            "indexed_chunks": self.repository.chunk_count(),
            "index_format": meta.get("format", "bm25-memory"),
            "fast_mode": is_fast_mode(),
            "provider": chat_cfg.provider,
            "chat_model": chat_cfg.model,
            "embedding_provider": embed_cfg["provider"],
            "embedding_model": embed_cfg["model"],
        }

    def list_providers(self) -> dict:
        active = resolve_chat_config()
        return {
            "active_provider": active.provider,
            "active_model": active.model,
            "providers": [
                {
                    "id": pid,
                    "label": spec["label"],
                    "default_model": spec["default_model"],
                    "key_env": spec["key_env"],
                    "configured": is_provider_configured(pid),
                }
                for pid, spec in PROVIDERS.items()
            ],
        }
