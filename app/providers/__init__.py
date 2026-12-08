"""Factory for instantiating ChatProvider and EmbeddingProvider strategies."""
from app.models import ProviderConfig
from app.providers.anthropic import AnthropicChatProvider
from app.providers.base import ChatProvider, EmbeddingProvider
from app.providers.gemini import GeminiChatProvider, GeminiEmbeddingProvider
from app.providers.openai_compat import OpenAICompatChatProvider, OpenAICompatEmbeddingProvider

_CHAT_STRATEGIES: dict[str, type[ChatProvider]] = {
    "gemini": GeminiChatProvider,
    "anthropic": AnthropicChatProvider,
    "openai": OpenAICompatChatProvider,
}


def create_chat_provider(config: ProviderConfig) -> ChatProvider:
    cls = _CHAT_STRATEGIES.get(config.protocol, OpenAICompatChatProvider)
    return cls(config)


def create_embed_provider(embed_cfg: dict) -> EmbeddingProvider | None:
    prov = embed_cfg.get("provider", "bm25")
    if prov in ("bm25", "local", "lexical") or not embed_cfg.get("api_key"):
        return None
    if prov == "gemini":
        return GeminiEmbeddingProvider(
            provider=prov,
            model=embed_cfg["model"],
            base_url=embed_cfg["base_url"],
            api_key=embed_cfg["api_key"],
        )
    return OpenAICompatEmbeddingProvider(
        provider=prov,
        model=embed_cfg["model"],
        base_url=embed_cfg["base_url"],
        api_key=embed_cfg["api_key"],
    )


__all__ = [
    "ChatProvider",
    "EmbeddingProvider",
    "GeminiChatProvider",
    "GeminiEmbeddingProvider",
    "AnthropicChatProvider",
    "OpenAICompatChatProvider",
    "OpenAICompatEmbeddingProvider",
    "create_chat_provider",
    "create_embed_provider",
]
