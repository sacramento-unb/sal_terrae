"""Cached in-memory BM25 inverted index tailored for Portuguese queries."""
from collections import Counter, defaultdict
import math
import re
from typing import Sequence
import unicodedata

from app.models import Chunk

PT_STOPWORDS: set[str] = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "do", "dos", "e", "em",
    "entre", "era", "essa", "esse", "esta", "este", "foi", "ha", "isso", "isto", "ja",
    "mais", "mas", "na", "nas", "nao", "no", "nos", "o", "os", "ou", "para", "pela",
    "pelas", "pelo", "pelos", "por", "qual", "quais", "quando", "que", "quem", "se",
    "sem", "ser", "seu", "seus", "so", "sobre", "sua", "suas", "tambem", "tem", "uma",
    "umas", "um", "uns",
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize_pt(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKD", str(text).lower())
    clean = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return [t for t in _TOKEN_RE.findall(clean) if len(t) > 1 and t not in PT_STOPWORDS]


class BM25Index:
    """In-memory inverted index for sub-2ms BM25 retrieval across the corpus."""

    def __init__(self, chunks: Sequence[Chunk], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.n_docs = len(chunks)
        self.doc_lens: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)

        total_len = 0
        for doc_id, chunk in enumerate(chunks):
            tokens = tokenize_pt(f"{chunk.path} {chunk.text}")
            dl = len(tokens)
            self.doc_lens.append(dl)
            total_len += dl
            for term, tf in Counter(tokens).items():
                self.postings[term].append((doc_id, tf))

        self.avgdl = (total_len / self.n_docs) if self.n_docs else 1.0
        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.n_docs - len(docs) + 0.5) / (len(docs) + 0.5))
            for term, docs in self.postings.items()
        }

    def search(self, question: str, top_k: int = 7) -> list[tuple[int, float]]:
        """Returns up to `top_k` pairs of `(doc_index, normalized_score)` sorted descending."""
        if self.n_docs == 0 or top_k <= 0:
            return []
        q_tokens = tokenize_pt(question)
        if not q_tokens:
            return [(i, 0.0) for i in range(min(top_k, self.n_docs))]

        scores: dict[int, float] = defaultdict(float)
        k1 = self.k1
        b = self.b
        avgdl = max(1.0, self.avgdl)

        for term in q_tokens:
            postings = self.postings.get(term)
            if not postings:
                continue
            idf = self.idf[term]
            for doc_id, tf in postings:
                dl = self.doc_lens[doc_id]
                denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
                scores[doc_id] += idf * ((tf * (k1 + 1.0)) / denom)

        if not scores:
            return [(i, 0.0) for i in range(min(top_k, self.n_docs))]

        ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:top_k]
        return [(doc_id, raw / (raw + 4.0)) for doc_id, raw in ranked]


def bm25_rank(question: str, chunk_rows: list[dict], top_k: int = 7) -> list[tuple[dict, float]]:
    """Backwards-compatible helper operating on raw dict rows."""
    chunks = [Chunk(path=r["path"], text=r["text"]) for r in chunk_rows]
    idx = BM25Index(chunks)
    return [(chunk_rows[doc_id], score) for doc_id, score in idx.search(question, top_k=top_k)]
