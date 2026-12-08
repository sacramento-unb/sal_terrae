"""OpenAI-compatible strategy (OpenAI, Kimi, DeepSeek, OpenRouter, Groq, Mistral, xAI, Ollama, Custom)."""
from collections.abc import Iterator
import json

from app.providers.base import ChatProvider, EmbeddingProvider
from app.providers.http_client import post_json, post_sse_stream


class OpenAICompatChatProvider(ChatProvider):
    def _headers(self) -> dict[str, str]:
        if self.config.api_key:
            return {"Authorization": f"Bearer {self.config.api_key}"}
        return {}

    def _payload(self, system_prompt: str, user_prompt: str, *, stream: bool = False) -> dict:
        body: dict = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
        }
        if stream:
            body["stream"] = True
        return body

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.ensure_credentials()
        url = f"{self.config.base_url}/chat/completions"
        answer = post_json(
            url,
            self._payload(system_prompt, user_prompt, stream=False),
            headers=self._headers(),
            label=self.config.label,
        )
        choices = answer.get("choices") or []
        if not choices:
            raise RuntimeError(f"{self.config.label} retornou resposta sem conteúdo.")
        message = choices[0].get("message") or {}
        return message.get("content") or ""

    def stream(self, system_prompt: str, user_prompt: str) -> Iterator[str]:
        self.ensure_credentials()
        url = f"{self.config.base_url}/chat/completions"
        emitted = False
        for _event, data in post_sse_stream(
            url,
            self._payload(system_prompt, user_prompt, stream=True),
            headers=self._headers(),
            label=self.config.label,
        ):
            if not data or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            text = delta.get("content")
            if text:
                emitted = True
                yield text
        if not emitted:
            raise RuntimeError(f"{self.config.label} retornou stream vazio.")


class OpenAICompatEmbeddingProvider(EmbeddingProvider):
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.base_url}/embeddings"
        response = post_json(
            url,
            {"model": self.model, "input": list(texts)},
            headers=self._headers(),
            label=f"{self.provider.upper()} Embeddings",
        )
        data = sorted(response.get("data", []), key=lambda item: item.get("index", 0))
        if len(data) != len(texts):
            raise RuntimeError(f"{self.provider} retornou quantidade inesperada de vetores.")
        return [item["embedding"] for item in data]

    def embed_query(self, text: str) -> list[float]:
        url = f"{self.base_url}/embeddings"
        result = post_json(
            url,
            {"model": self.model, "input": [text]},
            headers=self._headers(),
            label=f"{self.provider.upper()} Embeddings",
        )
        return result["data"][0]["embedding"]
