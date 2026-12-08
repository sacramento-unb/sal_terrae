"""Controller & event loop (MVC Controller layer) for the interactive VaticanTUI."""
from datetime import datetime
import os
import select
import shutil
import signal
import sys
import threading
import time

from app.catalog import classify_path, load_catalog
from app.config import (
    PROVIDERS,
    apply_fast_mode,
    is_fast_mode,
    is_provider_configured,
    normalize_provider,
    resolve_chat_config,
    upsert_env_file,
)
from app.service import ConsultationService, SOURCE_TOKEN_RE
from app.tui import views
from app.tui.input import (
    HAS_MSVCRT,
    HAS_TERMIOS,
    edit_text_buffer,
    msvcrt,
    read_key_posix,
    read_key_windows,
    termios,
    tty,
)
from app.tui.repl import run_linear_repl
from app.tui.theme import ICON, strip_ansi, visible_len


class VaticanTUI:
    SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def __init__(self, server, service: ConsultationService, *, stream: bool = True):
        self.server = server
        self.service = service
        self.stream_enabled = stream
        self.host, self.port = server.server_address[0], server.server_address[1]
        self.catalog = load_catalog(notes_dir=service.repository.notes_dir, root_dir=service.repository.root_dir)
        self.chunks_count = service.repository.chunk_count()
        self.view = "splash"
        self.region = "content"
        self.section = "all"
        self.mode = "list"
        self.show_help = False

        self.search_buf = ""
        self.search_cursor = 0
        self.last_question = ""
        self.filter_buf = ""
        self.filter_cursor = 0
        self.key_buf = ""
        self.key_cursor = 0
        self.key_target_provider: str | None = None

        self.list_cursor = 0
        self.list_scroll = 0
        self.source_cursor = 0
        self.source_scroll = 0
        self.history_cursor = 0
        self.history_scroll = 0
        self.provider_cursor = 0
        self.answer_scroll = 0
        self.detail_scroll = 0
        self.source_split_scroll = 0
        self.detail_target: dict | None = None

        chat_cfg = resolve_chat_config()
        self.active_provider = chat_cfg.provider
        self.active_label = chat_cfg.label
        self.active_model = chat_cfg.model
        p_keys = list(PROVIDERS.keys())
        if self.active_provider in p_keys:
            self.provider_cursor = p_keys.index(self.active_provider)

        self.current_answer = ""
        self.current_sources: list[dict] = []
        self.current_retrieval_mode = ""
        self.current_latency_ms = 0
        self.current_cached = False
        self.source_split_id: str | None = None
        self.source_link_hits: list[tuple[int, int, int, str]] = []
        self.history: list[dict] = []
        self.notice = f"API local ativa em http://{self.host}:{self.port}"
        self.notice_kind = "gold"

        self._worker_lock = threading.Lock()
        self.loading = False
        self.loading_question = ""
        self.spinner_idx = 0
        self._stream_chunks: list[str] = []
        self._stream_sources: list[dict] | None = None
        self._stream_retrieval_mode = ""
        self._worker_result = None
        self._worker_error: str | None = None
        self.running = True
        self.needs_redraw = True

    def _filtered_catalog(self) -> list[dict]:
        items = self.catalog
        if self.section in {"compendio", "magisterio", "notas", "estudos"}:
            items = [i for i in items if i["category"] == self.section]
        q = self.filter_buf.strip().lower()
        if q:
            items = [
                i
                for i in items
                if q in i["title"].lower() or q in i["path"].lower() or q in i["scope"].lower()
            ]
        return items

    def _active_list_items(self):
        if self.section == "fontes":
            return self.current_sources
        if self.section == "historico":
            return self.history
        if self.section == "provedor":
            return list(PROVIDERS.items())
        if self.section == "resposta":
            return []
        return self._filtered_catalog()

    def _switch_provider(self, prov_name: str, model_name: str | None = None) -> None:
        norm = normalize_provider(prov_name)
        if not norm:
            self.notice = f"{ICON['error']} Provedor '{prov_name}' desconhecido"
            self.notice_kind = "crimson"
            self.needs_redraw = True
            return
        os.environ["LLM_PROVIDER"] = norm
        if model_name:
            os.environ["LLM_MODEL"] = model_name.strip()
        else:
            os.environ.pop("LLM_MODEL", None)
        cfg = resolve_chat_config(norm, model_name)
        self.active_provider = cfg.provider
        self.active_label = cfg.label
        self.active_model = cfg.model
        p_keys = list(PROVIDERS.keys())
        if self.active_provider in p_keys:
            self.provider_cursor = p_keys.index(self.active_provider)
        configured = is_provider_configured(self.active_provider)
        status_msg = "configurado" if configured else f"defina {cfg.key_env} em .env"
        self.notice = f"{ICON['done']} Provedor: {cfg.label} · {cfg.model} ({status_msg})"
        self.notice_kind = "good" if configured else "gold"
        self.needs_redraw = True

    def _save_provider_key(self, prov_name: str, api_key: str) -> None:
        norm = normalize_provider(prov_name) or self.active_provider
        spec = PROVIDERS.get(norm, PROVIDERS["custom"])
        clean_key = api_key.strip().strip("\"'")
        if not clean_key:
            self.notice = f"{ICON['error']} Chave vazia ignorada"
            self.notice_kind = "crimson"
            self.needs_redraw = True
            return
        os.environ[spec["key_env"]] = clean_key
        os.environ["LLM_PROVIDER"] = norm
        upsert_env_file({spec["key_env"]: clean_key, "LLM_PROVIDER": norm})
        self._switch_provider(norm)
        self.notice = f"{ICON['done']} Chave {spec['key_env']} salva em .env (0600) e {spec['label']} ativado"
        self.notice_kind = "good"
        self.needs_redraw = True

    def _start_query(self, question: str) -> None:
        q = question.strip()
        if not q:
            self.view = "browser"
            self.mode = "list"
            self.region = "content"
            self.needs_redraw = True
            return
        if q.lower() in {"/sair", "/quit", "exit"}:
            self.running = False
            return
        if q.lower() in {"?", "/ajuda"}:
            self.view = "browser"
            self.show_help = True
            self.mode = "list"
            self.needs_redraw = True
            return
        if q.lower().startswith(("/chave", "/key", "/apikey")):
            parts = q.split()
            self.view = "browser"
            self.section = "provedor"
            self.region = "content"
            if len(parts) == 1:
                p_keys = list(PROVIDERS.keys())
                self.key_target_provider = p_keys[self.provider_cursor] if p_keys else self.active_provider
                self.key_buf = ""
                self.key_cursor = 0
                self.mode = "apikey"
            elif len(parts) == 2:
                maybe_prov = normalize_provider(parts[1])
                if maybe_prov:
                    self.key_target_provider = maybe_prov
                    p_keys = list(PROVIDERS.keys())
                    if maybe_prov in p_keys:
                        self.provider_cursor = p_keys.index(maybe_prov)
                    self.key_buf = ""
                    self.key_cursor = 0
                    self.mode = "apikey"
                else:
                    self.mode = "list"
                    self._save_provider_key(self.active_provider, parts[1])
            else:
                self.mode = "list"
                self._save_provider_key(parts[1], parts[2])
            self.needs_redraw = True
            return
        if q.lower().startswith(("/provedor", "/provider", "/modelo", "/model")):
            parts = q.split()
            self.view = "browser"
            self.mode = "list"
            if len(parts) == 1:
                self.section = "provedor"
                self.region = "content"
            elif parts[0].lower() in {"/modelo", "/model"} and len(parts) == 2:
                self._switch_provider(self.active_provider, parts[1])
            else:
                self._switch_provider(parts[1], parts[2] if len(parts) > 2 else None)
            self.needs_redraw = True
            return
        if q.lower() in {"/rapido", "/fast"}:
            enable = not is_fast_mode()
            apply_fast_mode(enable)
            self.notice = (
                f"{ICON['done']} Modo rápido ATIVO (BM25 0,2ms · top_k=4 · thinking=0)"
                if enable
                else f"{ICON['done']} Modo completo ATIVO (busca híbrida RRF · top_k=6)"
            )
            self.notice_kind = "good" if enable else "gold"
            self.view = "browser"
            self.mode = "list"
            self.needs_redraw = True
            return
        if q.lower() == "/limpar":
            self.search_buf = ""
            self.search_cursor = 0
            self.filter_buf = ""
            self.filter_cursor = 0
            self.view = "splash"
            self.mode = "search"
            self.needs_redraw = True
            return
        if self.loading:
            return

        self.last_question = q
        self.loading = True
        self.loading_question = q
        self.current_answer = ""
        self.current_sources = []
        self.current_retrieval_mode = ""
        self.current_latency_ms = 0
        self.current_cached = False
        self.source_split_id = None
        self.source_split_scroll = 0
        with self._worker_lock:
            self._stream_chunks = []
            self._stream_sources = None
            self._stream_retrieval_mode = ""
            self._worker_result = None
            self._worker_error = None

        self.view = "browser"
        self.section = "resposta"
        self.region = "content"
        self.mode = "list"
        self.answer_scroll = 0
        self.notice = f"Consultando via {self.active_provider.upper()} ({self.active_model})…"
        self.notice_kind = "gold"
        self.needs_redraw = True

        prov_sel = self.active_provider
        mod_sel = self.active_model
        use_stream = self.stream_enabled

        def _on_sources(sources, mode):
            with self._worker_lock:
                self._stream_sources = [s.to_dict() for s in sources]
                self._stream_retrieval_mode = mode

        def _on_delta(text):
            with self._worker_lock:
                self._stream_chunks.append(text)

        def _task():
            try:
                if use_stream:
                    res = self.service.query_stream(
                        q, provider=prov_sel, model=mod_sel, on_sources=_on_sources, on_delta=_on_delta
                    )
                else:
                    res = self.service.query(q, provider=prov_sel, model=mod_sel)
                with self._worker_lock:
                    self._worker_result = res
            except Exception as exc:
                with self._worker_lock:
                    self._worker_error = str(exc)

        threading.Thread(target=_task, daemon=True).start()

    def _poll_worker(self) -> None:
        if not self.loading:
            return
        self.spinner_idx = (self.spinner_idx + 1) % len(self.SPINNER_FRAMES)
        self.needs_redraw = True

        with self._worker_lock:
            if self._stream_sources is not None:
                self.current_sources = self._stream_sources
                self.current_retrieval_mode = self._stream_retrieval_mode
                self._stream_sources = None
            if self._stream_chunks:
                self.current_answer += "".join(self._stream_chunks)
                self._stream_chunks.clear()
            res = self._worker_result
            err = self._worker_error
            if res is not None:
                self._worker_result = None
            if err is not None:
                self._worker_error = None

        if res is not None:
            self.loading = False
            self.current_answer = res.answer.strip()
            self.current_sources = [s.to_dict() for s in res.sources]
            self.current_retrieval_mode = res.retrieval_model
            self.current_latency_ms = res.latency_ms
            self.current_cached = res.cached
            self.source_cursor = 0
            self.source_scroll = 0
            self.history.insert(
                0,
                {
                    "question": self.loading_question,
                    "answer": self.current_answer,
                    "sources": self.current_sources,
                    "retrieval_model": self.current_retrieval_mode,
                    "latency_ms": self.current_latency_ms,
                    "time": datetime.now().strftime("%H:%M"),
                },
            )
            self.history_cursor = 0
            self.history_scroll = 0
            timing = "cache" if res.cached else f"{res.latency_ms / 1000:.1f}s"
            self.notice = (
                f"{ICON['done']} Concluída ({timing}) · {len(self.current_sources)} fontes · "
                f"{self.current_retrieval_mode}"
            )
            self.notice_kind = "good"
        elif err is not None:
            self.loading = False
            cfg = resolve_chat_config(self.active_provider, self.active_model)
            self.current_answer = (
                "# Consulta não concluída\n\n"
                f"{err}\n\n"
                f"Verifique se `{cfg.key_env}` está configurada em `.env` (pressione `m` → `c` para inserir) "
                "ou alterne para outro provedor."
            )
            self.notice = f"{ICON['error']} Falha na consulta ({self.active_provider.upper()})"
            self.notice_kind = "crimson"

    def _render_source_split(self, width: int, height: int) -> list[str]:
        return views.render_source_split(self, width, height)

    def render_screen(self) -> None:
        cols, rows = shutil.get_terminal_size((96, 28))
        cols = max(56, cols)
        rows = max(16, rows)
        frame_lines = views.render_splash(self, cols, rows) if self.view == "splash" else views.render_browser(self, cols, rows)

        buf = ["\033[H"]
        self.source_link_hits = []
        if self.section == "resposta" and not self.source_split_id:
            source_ids = {s.get("id") for s in self.current_sources}
            for y, line in enumerate(frame_lines[:rows], 1):
                plain = strip_ansi(line)
                for match in SOURCE_TOKEN_RE.finditer(plain):
                    if match.group(1) in source_ids:
                        self.source_link_hits.append(
                            (
                                y,
                                visible_len(plain[:match.start()]) + 1,
                                visible_len(plain[:match.end()]) + 1,
                                match.group(1),
                            )
                        )
        for idx, line in enumerate(frame_lines[:rows]):
            end_ch = "\r\n" if idx < rows - 1 else ""
            buf.append(f"\033[2K{line}{end_ch}")
        sys.stdout.write("".join(buf))
        sys.stdout.flush()
        self.needs_redraw = False

    def _open_selected_item(self) -> None:
        if self.section == "fontes":
            if not self.current_sources:
                return
            src = self.current_sources[self.source_cursor]
            match = next((i for i in self.catalog if i["path"] == src["file"]), None)
            self.detail_target = {
                "title": match["title"] if match else src["file"],
                "path": src["file"],
                "category": classify_path(src["file"]),
                "scope": f"relevância {src['score']:.4f}",
                "body": (
                    f"# Trecho Recuperado (Score {src['score']:.4f})\n\n"
                    f"{src.get('text') or src.get('excerpt', '')}\n\n"
                    + (f"# Documento Completo\n\n{match['body']}" if match else "")
                ),
            }
            self.detail_scroll = 0
            self.mode = "detail"
        elif self.section == "historico":
            if not self.history:
                return
            entry = self.history[self.history_cursor]
            self.last_question = entry["question"]
            self.current_answer = entry["answer"]
            self.current_sources = entry["sources"]
            self.current_retrieval_mode = entry.get("retrieval_model", "")
            self.current_latency_ms = entry.get("latency_ms", 0)
            self.section = "resposta"
            self.answer_scroll = 0
        elif self.section == "provedor":
            p_keys = list(PROVIDERS.keys())
            if not p_keys:
                return
            sel_prov = p_keys[self.provider_cursor]
            spec = PROVIDERS[sel_prov]
            if not is_provider_configured(sel_prov) and not spec.get("key_optional"):
                self.key_target_provider = sel_prov
                self.key_buf = ""
                self.key_cursor = 0
                self.mode = "apikey"
            else:
                self._switch_provider(sel_prov)
        elif self.section in {"all", "compendio", "magisterio", "notas", "estudos"}:
            items = self._filtered_catalog()
            if not items:
                return
            self.detail_target = items[self.list_cursor]
            self.detail_scroll = 0
            self.mode = "detail"

    def _move_list_cursor(self, delta: int) -> None:
        items = self._active_list_items()
        count = len(items)
        if count == 0:
            return
        attr = {
            "fontes": "source_cursor",
            "historico": "history_cursor",
            "provedor": "provider_cursor",
        }.get(self.section, "list_cursor")
        cur = getattr(self, attr)
        if delta < 0 and cur == 0 and delta == -1:
            self.mode = "search"
        else:
            setattr(self, attr, max(0, min(count - 1, cur + delta)))
        self.needs_redraw = True

    def handle_key(self, key: str) -> None:
        if not key:
            return
        if key.startswith("MOUSE:"):
            try:
                button, col, row, action = key[6:].split(";")
                if button == "0" and action == "M" and not self.source_split_id:
                    for hit_y, left, right, source_id in self.source_link_hits:
                        if int(row) == hit_y and left <= int(col) < right:
                            self.source_split_id = source_id
                            self.source_split_scroll = 0
                            self.section = "resposta"
                            self.region = "content"
                            self.needs_redraw = True
                            break
            except ValueError:
                pass
            return
        if key in {"CTRL_C", "CTRL_D"}:
            self.running = False
            return

        if self.source_split_id:
            if key in {"ESC", "BACKSPACE"}:
                self.source_split_id = None
                self.source_split_scroll = 0
                self.needs_redraw = True
            elif key in {"UP", "k"}:
                self.source_split_scroll = max(0, self.source_split_scroll - 1)
                self.needs_redraw = True
            elif key in {"DOWN", "j"}:
                self.source_split_scroll += 1
                self.needs_redraw = True
            elif key == "PGUP":
                self.source_split_scroll = max(0, self.source_split_scroll - 10)
                self.needs_redraw = True
            elif key in {"PGDN", " "}:
                self.source_split_scroll += 10
                self.needs_redraw = True
            elif key in {"LEFT", "h", "[", "p", "RIGHT", "l", "]", "n"}:
                if self.current_sources:
                    ids = [s.get("id") for s in self.current_sources]
                    idx = ids.index(self.source_split_id) if self.source_split_id in ids else 0
                    step = 1 if key in {"RIGHT", "l", "]", "n"} else -1
                    self.source_split_id = ids[(idx + step) % len(ids)]
                    self.source_split_scroll = 0
                    self.needs_redraw = True
            elif key == "q":
                self.running = False
            return

        if self.view == "browser" and self.mode == "list" and self.section == "resposta" and key.isdigit() and key != "0":
            index = int(key) - 1
            if index < len(self.current_sources):
                self.source_split_id = self.current_sources[index].get("id")
                self.source_split_scroll = 0
                self.needs_redraw = True
            return
        if key == "CTRL_L":
            sys.stdout.write("\033[2J\033[H")
            self.needs_redraw = True
            return
        if self.show_help:
            if key in {"?", "ESC", "ENTER", "q"}:
                self.show_help = False
                self.needs_redraw = True
            return

        if self.view == "splash":
            if key == "ESC":
                self.running = False
            elif key in {"TAB", "DOWN"}:
                self.view = "browser"
                self.mode = "list"
                self.region = "content"
                self.needs_redraw = True
            elif key == "?" and not self.search_buf:
                self.view = "browser"
                self.show_help = True
                self.mode = "list"
                self.needs_redraw = True
            elif key == "ENTER":
                q = self.search_buf.strip()
                self.search_buf = ""
                self.search_cursor = 0
                self._start_query(q)
            else:
                self.search_buf, self.search_cursor = edit_text_buffer(self.search_buf, self.search_cursor, key)
                self.needs_redraw = True
            return

        if self.mode == "search":
            if key == "ESC":
                self.mode = "list"
                self.needs_redraw = True
            elif key == "DOWN":
                self.mode = "list"
                self.region = "content"
                self.needs_redraw = True
            elif key == "ENTER":
                q = self.search_buf.strip()
                self.search_buf = ""
                self.search_cursor = 0
                if q:
                    self._start_query(q)
                else:
                    self.mode = "list"
                    self.needs_redraw = True
            else:
                self.search_buf, self.search_cursor = edit_text_buffer(self.search_buf, self.search_cursor, key)
                self.needs_redraw = True
            return

        if self.mode == "filter":
            if key == "ESC":
                self.filter_buf = ""
                self.filter_cursor = 0
                self.list_cursor = 0
                self.list_scroll = 0
                self.mode = "list"
            elif key in {"ENTER", "DOWN"}:
                self.mode = "list"
            else:
                self.filter_buf, self.filter_cursor = edit_text_buffer(self.filter_buf, self.filter_cursor, key)
                self.list_cursor = 0
                self.list_scroll = 0
            self.needs_redraw = True
            return

        if self.mode == "apikey":
            if key == "ESC":
                self.key_buf = ""
                self.key_cursor = 0
                self.mode = "list"
                self.needs_redraw = True
            elif key == "ENTER":
                target = self.key_target_provider or self.active_provider
                entered = self.key_buf.strip()
                self.key_buf = ""
                self.key_cursor = 0
                self.mode = "list"
                if entered:
                    self._save_provider_key(target, entered)
                else:
                    self.needs_redraw = True
            else:
                self.key_buf, self.key_cursor = edit_text_buffer(self.key_buf, self.key_cursor, key)
                self.needs_redraw = True
            return

        if self.mode == "detail":
            if key in {"ESC", "LEFT", "h", "BACKSPACE"}:
                self.mode = "list"
            elif key in {"UP", "k"}:
                self.detail_scroll = max(0, self.detail_scroll - 1)
            elif key in {"DOWN", "j"}:
                self.detail_scroll += 1
            elif key == "PGUP":
                self.detail_scroll = max(0, self.detail_scroll - 10)
            elif key in {"PGDN", " "}:
                self.detail_scroll += 10
            elif key in {"/", "c"}:
                self.mode = "search"
            elif key == "?":
                self.show_help = True
            elif key == "q":
                self.running = False
                return
            self.needs_redraw = True
            return

        if key == "?":
            self.show_help = True
            self.needs_redraw = True
            return
        if key == "q":
            self.running = False
            return
        if key == "c" and self.section == "provedor" and self.region == "content":
            p_keys = list(PROVIDERS.keys())
            if p_keys:
                self.key_target_provider = p_keys[self.provider_cursor]
                self.key_buf = ""
                self.key_cursor = 0
                self.mode = "apikey"
                self.needs_redraw = True
                return
        if key in {"/", "c"}:
            self.mode = "search"
            self.region = "content"
            self.needs_redraw = True
            return
        if key in {"TAB", "SHIFT_TAB"}:
            self.region = "sidebar" if self.region == "content" else "content"
            self.needs_redraw = True
            return

        quick_sections = {"1": "all", "2": "compendio", "3": "magisterio", "4": "notas"}
        if key in quick_sections:
            self.section = quick_sections[key]
            self.region = "content"
            self.list_cursor = 0
            self.needs_redraw = True
            return
        if key == "r":
            self.section = "resposta"
            self.region = "content"
            self.needs_redraw = True
            return
        if key == "m":
            self.section = "provedor"
            self.region = "content"
            self.needs_redraw = True
            return
        if key == "f":
            if self.section in {"all", "compendio", "magisterio", "notas", "estudos"}:
                self.mode = "filter"
            else:
                self.section = "fontes"
            self.region = "content"
            self.needs_redraw = True
            return

        if self.region == "sidebar":
            nav_keys = [k for k, _ in views.NAV_ITEMS]
            cur_idx = nav_keys.index(self.section) if self.section in nav_keys else 0
            if key in {"UP", "k"}:
                self.section = nav_keys[(cur_idx - 1) % len(nav_keys)]
                self.list_cursor = 0
                self.list_scroll = 0
                self.needs_redraw = True
            elif key in {"DOWN", "j"}:
                self.section = nav_keys[(cur_idx + 1) % len(nav_keys)]
                self.list_cursor = 0
                self.list_scroll = 0
                self.needs_redraw = True
            elif key in {"RIGHT", "l", "ENTER"}:
                self.region = "content"
                self.needs_redraw = True
            elif key == "ESC":
                self.view = "splash"
                self.mode = "search"
                self.needs_redraw = True
            return

        if key in {"LEFT", "h"}:
            self.region = "sidebar"
            self.needs_redraw = True
            return
        if key == "ESC":
            if self.filter_buf:
                self.filter_buf = ""
                self.filter_cursor = 0
                self.list_cursor = 0
                self.list_scroll = 0
            else:
                self.region = "sidebar"
            self.needs_redraw = True
            return

        if self.section == "resposta":
            if key in {"UP", "k"}:
                if self.answer_scroll > 0:
                    self.answer_scroll -= 1
                else:
                    self.mode = "search"
                self.needs_redraw = True
            elif key in {"DOWN", "j"}:
                self.answer_scroll += 1
                self.needs_redraw = True
            elif key == "PGUP":
                self.answer_scroll = max(0, self.answer_scroll - 10)
                self.needs_redraw = True
            elif key in {"PGDN", " "}:
                self.answer_scroll += 10
                self.needs_redraw = True
            return

        if key in {"UP", "k"}:
            self._move_list_cursor(-1)
        elif key in {"DOWN", "j"}:
            self._move_list_cursor(1)
        elif key == "PGUP":
            self._move_list_cursor(-10)
        elif key == "PGDN":
            self._move_list_cursor(10)
        elif key == "ENTER" and self._active_list_items():
            self._open_selected_item()
            self.needs_redraw = True

    def run(self) -> None:
        handler_cls = getattr(self.server, "handler_class", None)
        if handler_cls is not None:
            handler_cls.quiet = True
        last_size = shutil.get_terminal_size((96, 28))

        if HAS_TERMIOS:
            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)

            def _on_resize(_signum, _frame):
                self.needs_redraw = True

            has_sigwinch = hasattr(signal, "SIGWINCH")
            prev_sigwinch = signal.getsignal(signal.SIGWINCH) if has_sigwinch else None
            if has_sigwinch:
                signal.signal(signal.SIGWINCH, _on_resize)
            try:
                sys.stdout.write("\033[?1049h\033[?25l\033[?1000h\033[?1006h\033[2J\033[H")
                sys.stdout.flush()
                tty.setcbreak(fd)
                while self.running:
                    self._poll_worker()
                    if self.needs_redraw:
                        self.render_screen()
                    timeout = 0.05 if self.loading else 0.25
                    ready, _, _ = select.select([fd], [], [], timeout)
                    if ready:
                        self.handle_key(read_key_posix(fd))
            finally:
                if handler_cls is not None:
                    handler_cls.quiet = False
                if has_sigwinch:
                    signal.signal(signal.SIGWINCH, prev_sigwinch)
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
                sys.stdout.write("\033[?1006l\033[?1000l\033[?25h\033[?1049l")
                sys.stdout.flush()
        elif HAS_MSVCRT:
            try:
                sys.stdout.write("\033[?1049h\033[?25l\033[?1000h\033[?1006h\033[2J\033[H")
                sys.stdout.flush()
                while self.running:
                    self._poll_worker()
                    cur_size = shutil.get_terminal_size((96, 28))
                    if cur_size != last_size:
                        last_size = cur_size
                        self.needs_redraw = True
                    if self.needs_redraw:
                        self.render_screen()
                    timeout = 0.05 if self.loading else 0.25
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        if msvcrt.kbhit():
                            self.handle_key(read_key_windows())
                            break
                        time.sleep(0.015)
            finally:
                if handler_cls is not None:
                    handler_cls.quiet = False
                sys.stdout.write("\033[?1006l\033[?1000l\033[?25h\033[?1049l")
                sys.stdout.flush()
        else:
            if handler_cls is not None:
                handler_cls.quiet = False
            run_linear_repl(self.server, self.service, stream=self.stream_enabled)


def run_tui(server, service: ConsultationService, *, stream: bool = True) -> None:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if sys.stdin.isatty() and sys.stdout.isatty() and os.getenv("TERM") != "dumb":
            VaticanTUI(server, service, stream=stream).run()
        else:
            run_linear_repl(server, service, stream=stream)
    finally:
        server.shutdown()
