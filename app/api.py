"""Localhost HTTP API server delegating to ConsultationService (JSON + SSE streaming)."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from app.config import default_top_k
from app.service import ConsultationService


def create_http_server(
    host: str,
    port: int,
    service: ConsultationService,
    *,
    quiet_logs: bool = False,
) -> ThreadingHTTPServer:
    """Creates a ThreadingHTTPServer bound to a specific ConsultationService instance."""

    class SalTerraeHandler(BaseHTTPRequestHandler):
        svc = service
        quiet = quiet_logs

        def log_message(self, fmt, *args):
            if not self.quiet:
                print("[api] " + fmt % args)

        def _send_cors_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _json(self, status: int, body: dict):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(data)

        def _sse_event(self, event: str, payload: dict):
            encoded = json.dumps(payload, ensure_ascii=False)
            frame = f"event: {event}\ndata: {encoded}\n\n".encode("utf-8")
            self.wfile.write(frame)
            self.wfile.flush()

        def do_OPTIONS(self):
            self.send_response(204)
            self._send_cors_headers()
            self.end_headers()

        def do_GET(self):
            if self.path == "/v1/providers":
                return self._json(200, self.svc.list_providers())
            if self.path == "/health":
                return self._json(200, self.svc.health())
            return self._json(404, {"error": "endpoint não encontrado"})

        def do_POST(self):
            if self.path == "/v1/reindex":
                try:
                    count, meta = self.svc.index_library()
                    return self._json(
                        200,
                        {
                            "indexed_chunks": count,
                            "embedding_provider": meta["provider"],
                            "embedding_model": meta["model"],
                        },
                    )
                except Exception as exc:
                    return self._json(500, {"error": str(exc)})

            if self.path != "/v1/query":
                return self._json(404, {"error": "endpoint não encontrado"})

            try:
                raw_len = self.headers.get("Content-Length", "0")
                length = int(raw_len)
            except ValueError:
                return self._json(400, {"error": "Content-Length inválido"})

            if not 0 < length <= 32768:
                return self._json(400, {"error": "corpo ausente ou maior que 32 KiB"})

            try:
                body = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._json(400, {"error": "JSON inválido no corpo da requisição"})

            if not isinstance(body, dict):
                return self._json(400, {"error": "o corpo JSON deve ser um objeto"})

            question_raw = body.get("question", "")
            if not isinstance(question_raw, str):
                return self._json(400, {"error": "question deve ser uma string"})
            question = question_raw.strip()
            if not question or len(question) > 4000:
                return self._json(400, {"error": "question obrigatória, até 4.000 caracteres"})

            try:
                raw_k = body.get("top_k")
                top_k = default_top_k() if raw_k is None else min(max(int(raw_k), 1), 12)
            except (TypeError, ValueError):
                return self._json(400, {"error": "top_k deve ser um inteiro entre 1 e 12"})

            req_provider = body.get("provider")
            req_model = body.get("model")
            want_stream = bool(body.get("stream", False))

            if want_stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self._send_cors_headers()
                self.end_headers()
                try:
                    result = self.svc.query_stream(
                        question,
                        top_k=top_k,
                        provider=req_provider,
                        model=req_model,
                        on_sources=lambda srcs, mode: self._sse_event(
                            "sources",
                            {"retrieval_model": mode, "sources": [s.to_dict() for s in srcs]},
                        ),
                        on_delta=lambda text: self._sse_event("delta", {"text": text}),
                    )
                    self._sse_event("done", result.to_dict())
                except Exception as exc:
                    self._sse_event("error", {"error": str(exc)})
                return

            try:
                result = self.svc.query(
                    question,
                    top_k=top_k,
                    provider=req_provider,
                    model=req_model,
                )
                return self._json(200, result.to_dict())
            except Exception as exc:
                return self._json(500, {"error": str(exc)})

    server = ThreadingHTTPServer((host, port), SalTerraeHandler)
    server.handler_class = SalTerraeHandler  # type: ignore[attr-defined]
    return server
