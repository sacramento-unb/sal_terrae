"""Anthropic Claude strategy for chat (sync + SSE streaming)."""
from collections.abc import Iterator
import json

from app.providers.base import ChatProvider
from app.providers.http_client import post_json, post_sse_stream


class AnthropicChatProvider(ChatProvider):
    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.config.api_key,
            "anthropic-version": "2023-06-01",
        }

    def _payload(self, system_prompt: str, user_prompt: str, *, stream: bool = False) -> dict:
        body: dict = {
            "model": self.config.model,
            "max_tokens": 8192,
            "temperature": 0.1,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if stream:
            body["stream"] = True
        return body

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.ensure_credentials()
        url = f"{self.config.base_url}/messages"
        answer = post_json(
            url,
            self._payload(system_prompt, user_prompt, stream=False),
            headers=self._headers(),
            label=self.config.label,
        )
        blocks = answer.get("content", [])
        return "".join(b.get("text", "") for b in blocks if b.get("type") in (None, "text"))

    def stream(self, system_prompt: str, user_prompt: str) -> Iterator[str]:
        self.ensure_credentials()
        url = f"{self.config.base_url}/messages"
        emitted = False
        for event, data in post_sse_stream(
            url,
            self._payload(system_prompt, user_prompt, stream=True),
            headers=self._headers(),
            label=self.config.label,
        ):
            if not data or data == "[DONE]":
                continue
            try:
                msg = json.loads(data)
            except json.JSONDecodeError:
                continue
            if event == "error" or msg.get("type") == "error":
                err = msg.get("error", {}).get("message", data)
                raise RuntimeError(f"{self.config.label}: {err}")
            if msg.get("type") == "content_block_delta":
                delta = msg.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    emitted = True
                    yield delta["text"]
        if not emitted:
            raise RuntimeError(f"{self.config.label} retornou stream vazio.")
