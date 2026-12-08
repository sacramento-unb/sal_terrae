"""Domain models for Sal Terrae."""
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    label: str
    protocol: str
    model: str
    base_url: str
    api_key: str
    key_env: str
    key_optional: bool = False
    embed_supported: bool = False
    embed_model: str = "bm25-local"


@dataclass
class Chunk:
    path: str
    text: str
    vector: Sequence[float] = field(default_factory=tuple)
    norm: float = 0.0


@dataclass(frozen=True)
class RetrievedSource:
    id: str
    href: str
    file: str
    score: float
    excerpt: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "href": self.href,
            "file": self.file,
            "score": round(float(self.score), 4),
            "excerpt": self.excerpt,
            "text": self.text,
        }


@dataclass(frozen=True)
class QueryResult:
    answer: str
    provider: str
    model: str
    retrieval_model: str
    sources: list[RetrievedSource]
    cached: bool = False
    latency_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "provider": self.provider,
            "model": self.model,
            "retrieval_model": self.retrieval_model,
            "cached": self.cached,
            "latency_ms": self.latency_ms,
            "sources": [s.to_dict() for s in self.sources],
        }
