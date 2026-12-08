"""True Hybrid Retriever combining Structural Query Routing + Dense Vectors + BM25 via RRF."""
from collections import defaultdict
import os

from app.config import (
    PROVIDERS,
    is_fast_mode,
    is_provider_configured,
    normalize_provider,
    provider_api_key,
    resolve_embed_config,
)
from app.models import Chunk
from app.providers import create_embed_provider
from app.retrieval.router import (
    detect_target_documents,
    extract_paragraph_chunks,
    extract_paragraph_numbers,
    is_footnote_intent,
    is_full_document_intent,
    load_full_document_blocks,
)
from app.retrieval.vector_store import VectorIndexRepository


def reciprocal_rank_fusion(
    *rankings: list[tuple[int, float]],
    weights: tuple[float, ...] | None = None,
    k: int = 60,
    top_k: int = 7,
) -> list[tuple[int, float]]:
    """Fuses multiple ranked lists of `(doc_idx, score)` using weighted Reciprocal Rank Fusion."""
    active = [r for r in rankings if r]
    if not active:
        return []
    if len(active) == 1:
        return active[0][:top_k]

    w_list = weights if (weights and len(weights) == len(active)) else tuple(1.0 for _ in active)
    rrf_scores: dict[int, float] = defaultdict(float)
    for ranking, weight in zip(active, w_list):
        for rank_pos, (doc_idx, _raw_score) in enumerate(ranking, start=1):
            rrf_scores[doc_idx] += weight / (k + rank_pos)

    max_possible = sum(w / (k + 1) for w in w_list)
    ranked = sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    return [(doc_idx, min(1.0, score / max_possible)) for doc_idx, score in ranked]


def _is_footnote_chunk(path: str) -> bool:
    p = f"/{path}"
    return "/referencias/notas-" in p or "/referencias/por-tema/" in p


class HybridRetriever:
    """Routes chapter/paragraph queries directly and runs Vector + BM25 RRF fusion otherwise."""

    def __init__(self, repository: VectorIndexRepository):
        self.repository = repository

    def _resolve_query_embedder(self, index_meta: dict[str, str]):
        cfg = resolve_embed_config(index_meta=index_meta, index_path=self.repository.index_path)
        idx_prov = normalize_provider(index_meta.get("provider", ""))
        if not idx_prov and str(index_meta.get("model", "")).startswith("gemini"):
            idx_prov = "gemini"

        if idx_prov and idx_prov != cfg["provider"]:
            spec = PROVIDERS.get(idx_prov)
            if spec and spec.get("embed_supported") and is_provider_configured(idx_prov):
                cfg = {
                    "provider": idx_prov,
                    "model": index_meta.get("model") or spec["default_embed_model"],
                    "base_url": (os.getenv(f"{idx_prov.upper()}_BASE_URL", "").strip() or spec["base_url"]).rstrip("/"),
                    "api_key": provider_api_key(idx_prov, include_placeholder=True),
                }
            else:
                return None
        return create_embed_provider(cfg)

    def retrieve(self, question: str, top_k: int = 6) -> tuple[list[tuple[Chunk, float]], str]:
        root_dir = self.repository.root_dir

        # 1. Explicit paragraph lookup (e.g. "§ 186", "parágrafos 160 a 164")
        para_nums = extract_paragraph_numbers(question)
        if para_nums:
            direct_paras = extract_paragraph_chunks(para_nums, root_dir)
            if direct_paras:
                label = f"§ {para_nums[0]}" if len(para_nums) == 1 else f"§§ {para_nums[0]}–{para_nums[-1]}"
                return direct_paras[:max(top_k, len(direct_paras))], f"direto ({label})"

        # 2. Explicit chapter / encyclical targeting (e.g. "faça um resumo do capítulo 4")
        target_docs = detect_target_documents(question)
        if target_docs and is_full_document_intent(question):
            full_blocks = load_full_document_blocks(target_docs, root_dir, max_blocks=9)
            if full_blocks:
                names = ", ".join(p.split("/")[-1] for p in target_docs[:2])
                return full_blocks, f"integral ({names})"

        idx_provider, idx_model, chunks, bm25, _stamp = self.repository.snapshot()
        if not chunks:
            raise RuntimeError("Nenhum bloco documental disponível para consulta.")

        candidate_k = max(top_k * 5, 36)
        bm25_hits = bm25.search(question, top_k=candidate_k)

        vector_hits: list[tuple[int, float]] = []
        force_bm25 = is_fast_mode() or normalize_provider(os.getenv("EMBED_PROVIDER", "")) in {"bm25", "local", "lexical"}
        has_vectors = (not force_bm25) and any(bool(c.vector) for c in chunks[:5])
        if has_vectors:
            embedder = self._resolve_query_embedder({"provider": idx_provider, "model": idx_model})
            if embedder is not None:
                try:
                    q_vec = embedder.embed_query(question)
                    if q_vec and len(q_vec) == len(chunks[0].vector):
                        vector_hits = self.repository.cosine_search(q_vec, top_k=candidate_k)
                except Exception:
                    vector_hits = []

        if vector_hits:
            fused = reciprocal_rank_fusion(vector_hits, bm25_hits, weights=(0.65, 0.35), k=60, top_k=candidate_k)
            base_mode = f"hybrid ({idx_model} + bm25)"
        else:
            fused = bm25_hits
            base_mode = "bm25-local"

        # Downweight raw bibliography/footnote lists unless the user explicitly asked for notes/references
        want_footnotes = is_footnote_intent(question)
        target_set = set(target_docs)

        reranked: list[tuple[int, float]] = []
        for idx, score in fused:
            path = chunks[idx].path
            adj = score
            if target_set:
                if path in target_set:
                    adj = min(1.0, adj * 1.45 + 0.15)
                else:
                    adj *= 0.65
            if not want_footnotes and _is_footnote_chunk(path):
                adj *= 0.45
            reranked.append((idx, adj))

        # If a specific chapter/document was named in a focused question, guarantee coverage from it
        if target_set and not any(chunks[idx].path in target_set for idx, _ in reranked[:top_k]):
            scoped = [
                (i, 0.85)
                for i, c in enumerate(chunks)
                if c.path in target_set
            ][: max(1, top_k - 1)]
            reranked = scoped + reranked

        reranked.sort(key=lambda pair: pair[1], reverse=True)
        seen: set[int] = set()
        final_pairs: list[tuple[Chunk, float]] = []
        for idx, score in reranked:
            if idx in seen:
                continue
            seen.add(idx)
            final_pairs.append((chunks[idx], min(1.0, score)))
            if len(final_pairs) >= top_k:
                break

        if target_docs:
            names = ", ".join(p.split("/")[-1] for p in target_docs[:2])
            return final_pairs, f"escopo ({names}) + {base_mode}"
        return final_pairs, base_mode
