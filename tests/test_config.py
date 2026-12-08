"""Unit tests for configuration, provider isolation, onboarding detection, and .env security."""
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from app import config


def _clean_env() -> dict[str, str]:
    return {
        k: v
        for k, v in os.environ.items()
        if not any(
            tok in k
            for tok in (
                "KEY",
                "LLM_",
                "OLLAMA",
                "GEMINI",
                "OPENAI",
                "ANTHROPIC",
                "KIMI",
                "MOONSHOT",
                "DEEPSEEK",
                "OPENROUTER",
                "GROQ",
                "MISTRAL",
                "XAI",
                "EMBED_",
            )
        )
    }


class TestConfigAndProviders(unittest.TestCase):
    def test_fresh_install_has_no_provider_configured(self):
        with patch.dict(os.environ, _clean_env(), clear=True):
            self.assertFalse(config.any_provider_configured())
            self.assertFalse(config.is_provider_configured("ollama"))
            self.assertFalse(config.is_provider_configured("gemini"))
            self.assertEqual(config.detect_default_provider(), "gemini")
            self.assertEqual(config.detect_embed_provider(index_meta={}), "bm25")

    def test_ollama_configured_only_when_explicit(self):
        env = _clean_env()
        env["LLM_PROVIDER"] = "ollama"
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(config.is_provider_configured("ollama"))
            self.assertTrue(config.any_provider_configured())
            self.assertEqual(config.detect_default_provider(), "ollama")

    def test_llm_api_key_does_not_leak_to_other_providers(self):
        env = _clean_env()
        env["LLM_API_KEY"] = "sk-custom-only"
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(config.is_provider_configured("custom"))
            self.assertFalse(config.is_provider_configured("gemini"))
            self.assertFalse(config.is_provider_configured("openai"))
            self.assertFalse(config.is_provider_configured("claude"))
            self.assertEqual(config.detect_default_provider(), "custom")

    def test_provider_override_ignores_unrelated_global_model_and_base_url(self):
        env = _clean_env()
        env["GEMINI_API_KEY"] = "AIza-test"
        env["DEEPSEEK_API_KEY"] = "sk-ds-test"
        env["LLM_PROVIDER"] = "gemini"
        env["LLM_MODEL"] = "gemini-3.8-flash"
        env["LLM_BASE_URL"] = "https://custom.example/v1"
        with patch.dict(os.environ, env, clear=True):
            ds_cfg = config.resolve_chat_config(provider_override="deepseek")
            self.assertEqual(ds_cfg.provider, "deepseek")
            self.assertEqual(ds_cfg.model, "deepseek-chat")
            self.assertEqual(ds_cfg.base_url, "https://api.deepseek.com/v1")
            self.assertEqual(ds_cfg.api_key, "sk-ds-test")

            default_cfg = config.resolve_chat_config()
            self.assertEqual(default_cfg.provider, "gemini")
            self.assertEqual(default_cfg.model, "gemini-3.8-flash")

    def test_upsert_env_file_handles_backslashes_and_sets_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("GEMINI_API_KEY=old\nLLM_PROVIDER=gemini\n", encoding="utf-8")
            tricky_key = r"sk-test\1\n\g<0>abc"
            config.upsert_env_file({"GEMINI_API_KEY": tricky_key, "DEEPSEEK_API_KEY": "ds-123"}, env_path=env_file)
            text = env_file.read_text(encoding="utf-8")
            self.assertIn(f"GEMINI_API_KEY={tricky_key}", text)
            self.assertIn("DEEPSEEK_API_KEY=ds-123", text)
            if os.name != "nt":
                mode = stat.S_IMODE(env_file.stat().st_mode)
                self.assertEqual(mode, 0o600)


if __name__ == "__main__":
    unittest.main()
