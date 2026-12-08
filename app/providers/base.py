"""Abstract Strategy interfaces for LLM chat and embedding providers."""
from abc import ABC, abstractmethod
from collections.abc import Iterator

from app.models import ProviderConfig


class ChatProvider(ABC):
    """Strategy interface for chat-completion LLM providers."""

    def __init__(self, config: ProviderConfig):
        self.config = config

    def ensure_credentials(self) -> None:
        if not self.config.api_key and not self.config.key_optional:
            raise RuntimeError(
                f"Chave de API ausente para {self.config.label}. "
                f"Configure `{self.config.key_env}` no arquivo `.env` "
                "ou troque de provedor com `/provedor` (atalho `m`)."
            )

    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generates a complete response synchronously."""

    def stream(self, system_prompt: str, user_prompt: str) -> Iterator[str]:
        """Yields incremental text chunks. Subclasses override with native SSE streaming."""
        yield self.generate(system_prompt, user_prompt)


class EmbeddingProvider(ABC):
    """Strategy interface for text embedding providers."""

    def __init__(self, provider: str, model: str, base_url: str, api_key: str):
        self.provider = provider
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generates embedding vectors for a batch of document chunks."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Generates an embedding vector for a single search query."""
