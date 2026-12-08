"""Unit tests for citation linking, ConsultationService (sync/stream/cache), HTTP API, and TUI split-scroll."""
from collections.abc import Iterator
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.api import create_http_server
from app.models import ProviderConfig
from app.providers.base import ChatProvider
from app.retrieval import HybridRetriever, VectorIndexRepository
from app.service import ConsultationService, link_citations
from app.tui.app import VaticanTUI


class _FakeChatProvider(ChatProvider):
    calls = 0

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        _FakeChatProvider.calls += 1
        return "A subsidiariedade protege a dignidade da pessoa [S1, S2] e rejeita [S99]."

    def stream(self, system_prompt: str, user_prompt: str) -> Iterator[str]:
        _FakeChatProvider.calls += 1
        for piece in ("A subsidiariedade ", "protege a dignidade ", "[S1] e [S2]."):
            yield piece


class TestServiceAPIAndTUI(unittest.TestCase):
    def setUp(self):
        _FakeChatProvider.calls = 0
        self.tmp = tempfile.TemporaryDirectory()
        self.notes_dir = Path(self.tmp.name) / "notas-tematicas"
        self.notes_dir.mkdir(parents=True)
        (self.notes_dir / "05-principios-sociais.md").write_text(
            "# Princípios\n\n186 O princípio da subsidiariedade protege as sociedades intermediárias.\n\n"
            + ("Texto complementar sobre o bem comum e solidariedade. " * 60),
            encoding="utf-8",
        )
        (self.notes_dir / "08-vida-economica.md").write_text(
            "# Economia\n\n351 O Estado deve respeitar a subsidiariedade na vida econômica.",
            encoding="utf-8",
        )
        idx_path = Path(self.tmp.name) / "indice" / "vetores.json"
        self.repo = VectorIndexRepository(index_path=idx_path, notes_dir=self.notes_dir, root_dir=Path(self.tmp.name))
        self.service = ConsultationService(
            repository=self.repo,
            retriever=HybridRetriever(self.repo),
            chat_provider_factory=lambda cfg: _FakeChatProvider(cfg),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_link_citations_single_grouped_and_invalid(self):
        out = link_citations("Veja [S1], também [S1, S2] e [S99].", {"S1", "S2"})
        self.assertIn("[S1](salterrae://source/S1)", out)
        self.assertIn("[S2](salterrae://source/S2)", out)
        self.assertIn("[S99]", out)
        self.assertNotIn("salterrae://source/S99", out)
        # Idempotent: calling twice does not double-wrap
        self.assertEqual(link_citations(out, {"S1", "S2"}), out)

    def test_service_query_streaming_and_lru_cache(self):
        deltas: list[str] = []
        seen_sources: list[int] = []
        res1 = self.service.query_stream(
            "O que é subsidiariedade?",
            top_k=2,
            on_sources=lambda srcs, _mode: seen_sources.append(len(srcs)),
            on_delta=deltas.append,
        )
        self.assertEqual(seen_sources, [2])
        self.assertEqual(len(deltas), 3)
        self.assertFalse(res1.cached)
        self.assertIn("[S1](salterrae://source/S1)", res1.answer)
        self.assertEqual(_FakeChatProvider.calls, 1)

        # Second identical query should hit cache without calling provider again
        res2 = self.service.query("O que é subsidiariedade?", top_k=2)
        self.assertTrue(res2.cached)
        self.assertEqual(_FakeChatProvider.calls, 1)

    def test_http_api_endpoints_validation_and_sse(self):
        server = create_http_server("127.0.0.1", 0, self.service, quiet_logs=True)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                health = json.loads(resp.read())
                self.assertTrue(health["ok"])
                self.assertGreaterEqual(health["indexed_chunks"], 2)

            # Invalid JSON body -> 400 (not 500)
            req_bad = Request(
                f"http://127.0.0.1:{port}/v1/query",
                data=b"[]",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req_bad, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
            ctx.exception.close()

            # Invalid top_k -> 400
            req_bad_k = Request(
                f"http://127.0.0.1:{port}/v1/query",
                data=json.dumps({"question": "subsidiariedade", "top_k": "abc"}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(HTTPError) as ctx2:
                urlopen(req_bad_k, timeout=5)
            self.assertEqual(ctx2.exception.code, 400)
            ctx2.exception.close()

            # Valid SSE stream
            req_sse = Request(
                f"http://127.0.0.1:{port}/v1/query",
                data=json.dumps({"question": "subsidiariedade", "top_k": 2, "stream": True}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(req_sse, timeout=5) as resp:
                self.assertIn("text/event-stream", resp.headers.get("Content-Type", ""))
                body = resp.read().decode("utf-8")
                self.assertIn("event: sources", body)
                self.assertIn("event: delta", body)
                self.assertIn("event: done", body)
        finally:
            server.shutdown()
            server.server_close()

    def test_tui_source_split_supports_vertical_scrolling_and_source_cycling(self):
        server = create_http_server("127.0.0.1", 0, self.service, quiet_logs=True)
        try:
            tui = VaticanTUI(server, self.service)
            res = self.service.query("subsidiariedade", top_k=2)
            tui.view = "browser"
            tui.section = "resposta"
            tui.current_answer = res.answer
            tui.current_sources = [s.to_dict() for s in res.sources]
            tui.source_split_id = "S1"

            rendered = tui._render_source_split(96, 18)
            self.assertEqual(len(rendered), 18)
            self.assertEqual(tui.source_split_scroll, 0)

            # Scroll down inside source split
            tui.handle_key("DOWN")
            self.assertEqual(tui.source_split_scroll, 1)
            tui.handle_key("PGDN")
            self.assertEqual(tui.source_split_scroll, 11)

            # Cycle to next source with RIGHT resets scroll
            tui.handle_key("RIGHT")
            self.assertEqual(tui.source_split_id, "S2")
            self.assertEqual(tui.source_split_scroll, 0)

            # ESC closes split view
            tui.handle_key("ESC")
            self.assertIsNone(tui.source_split_id)
        finally:
            server.server_close()


if __name__ == "__main__":
    unittest.main()
