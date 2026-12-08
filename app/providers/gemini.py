"""Google Gemini strategy for chat (sync + SSE streaming) and embeddings."""
from collections.abc import Iterator
import json
import os

from app.providers.base import ChatProvider, EmbeddingProvider
from app.providers.http_client import post_json, post_sse_stream


def _extract_gemini_text(payload: dict) -> str:
    candidates = payload.get("candidates") or []
    if not candidates:
        feedback = payload.get("promptFeedback", {})
        block = feedback.get("blockReason")
        if block:
            raise RuntimeError(f"Google Gemini bloqueou a resposta ({block}).")
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    return "".join(part.get("text", "") for part in parts if isinstance(part, dict) and not part.get("thought"))


def _build_generation_config() -> dict:
    gen_cfg: dict = {"temperature": 0.1}
    budget = os.getenv("GEMINI_THINKING_BUDGET", "").strip()
    if budget:
        try:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": int(budget)}
        except ValueError:
            pass
    return gen_cfg


class GeminiChatProvider(ChatProvider):
    def _payload(self, system_prompt: str, user_prompt: str) -> dict:
        return {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": _build_generation_config(),
        }

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.ensure_credentials()
        url = f"{self.config.base_url}/{self.config.model}:generateContent"
        response = post_json(
            url,
            self._payload(system_prompt, user_prompt),
            headers={"x-goog-api-key": self.config.api_key},
            label=self.config.label,
        )
        text = _extract_gemini_text(response)
        if not text:
            raise RuntimeError("Google Gemini retornou resposta vazia.")
        return text

    def stream(self, system_prompt: str, user_prompt: str) -> Iterator[str]:
        self.ensure_credentials()
        url = f"{self.config.base_url}/{self.config.model}:streamGenerateContent?alt=sse"
        emitted = False
        for _event, data in post_sse_stream(
            url,
            self._payload(system_prompt, user_prompt),
            headers={"x-goog-api-key": self.config.api_key},
            label=self.config.label,
        ):
            if not data or data == "[DONE]":
                continue
            try:
                chunk_json = json.loads(data)
            except json.JSONDecodeError:
                continue
            piece = _extract_gemini_text(chunk_json)
            if piece:
                emitted = True
                yield piece
        if not emitted:
            raise RuntimeError("Google Gemini retornou stream vazio.")


class GeminiEmbeddingProvider(EmbeddingProvider):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.base_url}/{self.model}:batchEmbedContents"
        response = post_json(
            url,
            {
                "requests": [
                    {
                        "model": "models/" + self.model,
                        "content": {"parts": [{"text": t}]},
                        "taskType": "RETRIEVAL_DOCUMENT",
                    }
                    for t in texts
                ]
            },
            headers={"x-goog-api-key": self.api_key},
            label="Gemini Embeddings",
        )
        embeddings = response.get("embeddings", [])
        if len(embeddings) != len(texts):
            raise RuntimeError("Gemini retornou quantidade inesperada de vetores.")
        return [item["values"] for item in embeddings]

    def embed_query(self, text: str) -> list[float]:
        url = f"{self.base_url}/{self.model}:embedContent"
        result = post_json(
            url,
            {
                "model": "models/" + self.model,
                "content": {"parts": [{"text": text}]},
                "taskType": "RETRIEVAL_QUERY",
            },
            headers={"x-goog-api-key": self.api_key},
            label="Gemini Embeddings",
        )
        return result["embedding"]["values"]
