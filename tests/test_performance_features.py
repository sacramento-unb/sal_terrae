"""Tests for Keep-Alive HTTP pooling, binary float32 vector store, legacy fallback, and fast mode."""
from array import array
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from app.config import apply_fast_mode, default_top_k, is_fast_mode
from app.providers.http_client import close_http_pool, get_http_pool, post_json, post_sse_stream
from app.retrieval import HybridRetriever, VectorIndexRepository


class _KeepAliveMockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    drop_next_keepalive = False

    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        if self.path == "/json":
            if _KeepAliveMockHandler.drop_next_keepalive:
                _KeepAliveMockHandler.drop_next_keepalive = False
                self.close_connection = True
                return
            body = json.dumps({"ok": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/sse":
            chunks = [
                b"event: delta\ndata: {\"t\": \"ola\"}\n\n",
                b"event: delta\ndata: {\"t\": \" mundo\"}\n\n",
            ]
            payload = b"".join(chunks)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            for chunk in chunks:
                self.wfile.write(chunk)
                self.wfile.flush()


class TestPerformanceFeatures(unittest.TestCase):
    def tearDown(self):
        close_http_pool()

    def test_keep_alive_pool_reuses_sockets_for_json_and_sse_and_retries_stale(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _KeepAliveMockHandler)
        server.daemon_threads = True
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {}, clear=False):
                for var in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
                    os.environ.pop(var, None)
                pool = get_http_pool()
                before_reused = pool.reused_connections

                r1 = post_json(f"http://127.0.0.1:{port}/json", {"a": 1}, {}, label="Test")
                r2 = post_json(f"http://127.0.0.1:{port}/json", {"a": 2}, {}, label="Test")
                self.assertTrue(r1["ok"] and r2["ok"])
                self.assertGreaterEqual(pool.reused_connections, before_reused + 1)

                # Reuse pooled socket for SSE stream too
                reused_before_sse = pool.reused_connections
                events = list(post_sse_stream(f"http://127.0.0.1:{port}/sse", {"s": True}, {}, label="Test"))
                self.assertEqual(len(events), 2)
                self.assertEqual(events[0][0], "delta")
                self.assertGreaterEqual(pool.reused_connections, reused_before_sse + 1)

                # Simulate server dropping a pooled idle socket -> transparent retry must succeed
                _KeepAliveMockHandler.drop_next_keepalive = True
                r3 = post_json(f"http://127.0.0.1:{port}/json", {"a": 3}, {}, label="Test")
                self.assertTrue(r3["ok"])
        finally:
            close_http_pool()
            server.shutdown()
            server.server_close()

    def test_binary_f32_cold_reload_and_legacy_json_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx_path = Path(tmp) / "indice" / "vetores.json"
            repo1 = VectorIndexRepository(index_path=idx_path)
            rows = [
                {"path": "a.md", "text": "bem comum", "vector": [3.0, 4.0, 0.0]},
                {"path": "b.md", "text": "trabalho", "vector": [0.0, 0.0, 5.0]},
            ]
            repo1.save("gemini", "gemini-embedding-001", rows)

            # Brand-new instance cold-loads from binary float32 files
            repo2 = VectorIndexRepository(index_path=idx_path)
            _p, _m, chunks, _bm25, _stamp = repo2.snapshot()
            self.assertEqual(repo2.metadata()["format"], "binary-f32")
            self.assertIsInstance(chunks[0].vector, array)
            self.assertEqual(chunks[0].vector.typecode, "f")
            hits = repo2.cosine_search([3.0, 4.0, 0.0], top_k=2)
            self.assertEqual(hits[0][0], 0)
            self.assertAlmostEqual(hits[0][1], 1.0, places=5)
            self.assertAlmostEqual(hits[1][1], 0.0, places=5)

            # Legacy vetores.json fallback when binary files are absent
            repo1.meta_path.unlink()
            repo1.bin_path.unlink()
            idx_path.write_text(
                json.dumps({"provider": "gemini", "model": "gemini-embedding-001", "chunks": rows}),
                encoding="utf-8",
            )
            repo3 = VectorIndexRepository(index_path=idx_path)
            self.assertEqual(repo3.metadata()["format"], "legacy-json")
            hits_legacy = repo3.cosine_search([0.0, 0.0, 1.0], top_k=1)
            self.assertEqual(hits_legacy[0][0], 1)
            self.assertAlmostEqual(hits_legacy[0][1], 1.0, places=5)

    def test_fast_mode_skips_remote_embeddings_and_tunes_top_k(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx_path = Path(tmp) / "indice" / "vetores.json"
            repo = VectorIndexRepository(index_path=idx_path)
            repo.save(
                "gemini",
                "gemini-embedding-001",
                [
                    {"path": "p1.md", "text": "princípio da subsidiariedade", "vector": [1.0, 0.0]},
                    {"path": "p2.md", "text": "ecologia integral", "vector": [0.0, 1.0]},
                ],
            )
            retriever = HybridRetriever(repo)

            def _should_not_be_called(_meta):
                raise AssertionError("Remote embedder must not be called in fast mode!")

            retriever._resolve_query_embedder = _should_not_be_called  # type: ignore[method-assign]

            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SAL_TERRAE_TOP_K", None)
                os.environ.pop("EMBED_PROVIDER", None)
                os.environ.pop("GEMINI_THINKING_BUDGET", None)
                os.environ.pop("SAL_TERRAE_FAST_MODE", None)

                self.assertFalse(is_fast_mode())
                self.assertEqual(default_top_k(), 6)

                apply_fast_mode(True)
                self.assertTrue(is_fast_mode())
                self.assertEqual(default_top_k(), 4)
                self.assertEqual(os.environ.get("EMBED_PROVIDER"), "bm25")
                self.assertEqual(os.environ.get("GEMINI_THINKING_BUDGET"), "0")

                ranked, mode = retriever.retrieve("subsidiariedade", top_k=2)
                self.assertEqual(mode, "bm25-local")
                self.assertEqual(ranked[0][0].path, "p1.md")

                apply_fast_mode(False)
                self.assertFalse(is_fast_mode())
                self.assertEqual(default_top_k(), 6)


if __name__ == "__main__":
    unittest.main()
