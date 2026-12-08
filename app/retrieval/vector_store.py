"""Thread-safe Repository + In-Memory Cache with compact float32 binary vector storage."""
from array import array
import json
import math
from operator import mul
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading

from app.config import INDEX, NOTES, ROOT
from app.models import Chunk
from app.retrieval.bm25 import BM25Index
from app.retrieval.chunker import load_chunks

_BIN_MAGIC = b"STVEC001"
_BIN_HEADER = struct.Struct("<8sIII")  # magic, num_chunks, dim, flags (bit 0 = unit-normalized)
_FLAG_UNIT_NORMALIZED = 1


def _l2_norm(vec) -> float:
    if not vec:
        return 0.0
    return math.sqrt(sum(map(mul, vec, vec)))


def _normalize_to_f32(vec) -> tuple[array, float]:
    """Converts a float sequence into a unit-normalized `array('f')` (4 bytes/float)."""
    if not vec:
        return array("f"), 0.0
    norm = _l2_norm(vec)
    if norm == 0.0:
        return array("f", (0.0 for _ in vec)), 0.0
    inv = 1.0 / norm
    return array("f", (x * inv for x in vec)), 1.0


def _atomic_write_bytes(target: Path, data: bytes, prefix: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as tmp_file:
            tmp_file.write(data)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class VectorIndexRepository:
    """Stores embeddings in compact float32 binary (`vetores.bin` + `vetores.meta.json`) with in-memory cache.

    - Cuts cold-start load time from seconds (JSON float parsing) to milliseconds (`array('f').frombytes`).
    - Cuts vector RAM footprint by ~7x (`array('f')` = 4 bytes/float vs ~28 bytes/PyFloat).
    - Pre-normalizes vectors to unit L2 length so cosine similarity is a pure dot product.
    - Transparently reads legacy `vetores.json` files if present.
    - Guarantees atomic persistence via temp-file + `os.replace()`.
    """

    def __init__(
        self,
        index_path: Path | None = None,
        notes_dir: Path | None = None,
        root_dir: Path | None = None,
    ):
        self.index_path = index_path or INDEX
        self.meta_path = self.index_path.with_name("vetores.meta.json")
        self.bin_path = self.index_path.with_name("vetores.bin")
        self.notes_dir = notes_dir or NOTES
        self.root_dir = root_dir or ROOT
        self._lock = threading.RLock()
        self._cached_stamp: tuple[int | None, int | None, int | None] | None = None
        self._provider: str = "bm25"
        self._model: str = "bm25-local"
        self._index_format: str = "bm25-memory"
        self._chunks: list[Chunk] = []
        self._bm25: BM25Index | None = None
        self._loaded: bool = False

    @staticmethod
    def _stat_mtime(path: Path) -> int | None:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    def _disk_stamp(self) -> tuple[int | None, int | None, int | None]:
        return (
            self._stat_mtime(self.meta_path),
            self._stat_mtime(self.bin_path),
            self._stat_mtime(self.index_path),
        )

    def exists(self) -> bool:
        return self.meta_path.exists() or self.index_path.exists()

    def invalidate(self) -> None:
        with self._lock:
            self._loaded = False
            self._cached_stamp = None
            self._bm25 = None

    def _load_binary_format(self) -> tuple[str, str, list[Chunk], str] | None:
        if not self.meta_path.exists():
            return None
        try:
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            raw_chunks = meta.get("chunks") or []
            if not raw_chunks:
                return None
            provider = str(meta.get("provider") or "bm25")
            model = str(meta.get("model") or "bm25-local")
            dim = int(meta.get("dim") or 0)
            chunks: list[Chunk] = []

            if dim > 0 and self.bin_path.exists():
                blob = self.bin_path.read_bytes()
                if len(blob) < _BIN_HEADER.size:
                    return None
                magic, num_chunks, bin_dim, flags = _BIN_HEADER.unpack_from(blob, 0)
                if magic != _BIN_MAGIC or num_chunks != len(raw_chunks) or bin_dim != dim:
                    return None
                floats = array("f")
                floats.frombytes(blob[_BIN_HEADER.size:])
                if sys.byteorder != "little":
                    floats.byteswap()
                if len(floats) != num_chunks * dim:
                    return None
                already_unit = bool(flags & _FLAG_UNIT_NORMALIZED)
                for i, row in enumerate(raw_chunks):
                    start = i * dim
                    vec = floats[start:start + dim]
                    if already_unit:
                        norm = 1.0 if any(vec) else 0.0
                    else:
                        vec, norm = _normalize_to_f32(vec)
                    chunks.append(Chunk(path=row["path"], text=row["text"], vector=vec, norm=norm))
                return provider, model, chunks, "binary-f32"

            for row in raw_chunks:
                chunks.append(Chunk(path=row["path"], text=row["text"]))
            return provider, model, chunks, "bm25-meta"
        except Exception:
            return None

    def _load_legacy_json(self) -> tuple[str, str, list[Chunk], str] | None:
        if not self.index_path.exists():
            return None
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            raw_rows = data.get("chunks") or []
            if not raw_rows:
                return None
            provider = str(data.get("provider") or "bm25")
            model = str(data.get("model") or "bm25-local")
            chunks: list[Chunk] = []
            for row in raw_rows:
                rel_p = str(row.get("path", ""))
                # Filter duplicated por-tema footnote mirrors even when reading a legacy vetores.json
                if "/referencias/por-tema/" in f"/{rel_p}":
                    continue
                vec_raw = row.get("vector") or []
                vec, norm = _normalize_to_f32(vec_raw) if vec_raw else (array("f"), 0.0)
                chunks.append(Chunk(path=rel_p, text=row["text"], vector=vec, norm=norm))
            return provider, model, chunks, "legacy-json"
        except Exception:
            return None

    def _ensure_loaded(self) -> None:
        with self._lock:
            stamp = self._disk_stamp()
            if self._loaded and stamp == self._cached_stamp:
                return

            loaded = self._load_binary_format() or self._load_legacy_json()
            if loaded is not None:
                provider, model, chunks, fmt = loaded
            else:
                raw_chunks = load_chunks(notes_dir=self.notes_dir, root_dir=self.root_dir)
                chunks = [Chunk(path=p, text=t) for p, t in raw_chunks]
                provider = "bm25"
                model = "bm25-local"
                fmt = "bm25-memory"

            self._provider = provider
            self._model = model
            self._index_format = fmt
            self._chunks = chunks
            self._bm25 = BM25Index(chunks)
            self._cached_stamp = stamp
            self._loaded = True

    def snapshot(self) -> tuple[str, str, list[Chunk], BM25Index, tuple | None]:
        """Returns a consistent snapshot `(provider, model, chunks, bm25, stamp)`."""
        with self._lock:
            self._ensure_loaded()
            assert self._bm25 is not None
            return self._provider, self._model, self._chunks, self._bm25, self._cached_stamp

    def metadata(self) -> dict[str, str]:
        with self._lock:
            self._ensure_loaded()
            return {
                "provider": self._provider,
                "model": self._model,
                "format": self._index_format,
            }

    def chunk_count(self) -> int:
        with self._lock:
            self._ensure_loaded()
            return len(self._chunks)

    def has_vectors(self) -> bool:
        with self._lock:
            self._ensure_loaded()
            return any(bool(c.vector) for c in self._chunks[:5])

    def cosine_search(self, query_vector: list[float], top_k: int = 20) -> list[tuple[int, float]]:
        """Fast cosine similarity over unit-normalized float32 vectors (pure dot product)."""
        q_unit, q_norm = _normalize_to_f32(query_vector)
        if not q_unit or q_norm == 0.0:
            return []
        q_len = len(q_unit)
        with self._lock:
            self._ensure_loaded()
            chunks = self._chunks

        scored: list[tuple[int, float]] = []
        for idx, chunk in enumerate(chunks):
            vec = chunk.vector
            if not vec or chunk.norm == 0.0 or len(vec) != q_len:
                continue
            scored.append((idx, float(sum(map(mul, q_unit, vec)))))

        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    def save(self, provider: str, model: str, rows: list[dict]) -> int:
        """Atomically writes compact float32 binary + metadata and refreshes the in-memory cache."""
        with self._lock:
            dim = 0
            for r in rows:
                v = r.get("vector") or []
                if v:
                    dim = len(v)
                    break

            chunks: list[Chunk] = []
            flat = array("f")
            meta_chunks: list[dict[str, str]] = []

            for r in rows:
                path_s = r["path"]
                text_s = r["text"]
                meta_chunks.append({"path": path_s, "text": text_s})
                v = r.get("vector") or []
                if dim > 0:
                    if len(v) == dim:
                        unit_vec, norm = _normalize_to_f32(v)
                    else:
                        unit_vec = array("f", (0.0 for _ in range(dim)))
                        norm = 0.0
                    flat.extend(unit_vec)
                    chunks.append(Chunk(path=path_s, text=text_s, vector=unit_vec, norm=norm))
                else:
                    chunks.append(Chunk(path=path_s, text=text_s))

            if dim > 0:
                if sys.byteorder != "little":
                    flat.byteswap()
                header = _BIN_HEADER.pack(_BIN_MAGIC, len(rows), dim, _FLAG_UNIT_NORMALIZED)
                _atomic_write_bytes(self.bin_path, header + flat.tobytes(), prefix=".vetores-bin-")
                fmt = "binary-f32"
            else:
                if self.bin_path.exists():
                    try:
                        self.bin_path.unlink()
                    except OSError:
                        pass
                fmt = "bm25-meta"

            meta_bytes = json.dumps(
                {
                    "version": 2,
                    "provider": provider,
                    "model": model,
                    "dim": dim,
                    "normalized": dim > 0,
                    "chunks": meta_chunks,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            _atomic_write_bytes(self.meta_path, meta_bytes, prefix=".vetores-meta-")

            self._provider = provider
            self._model = model
            self._index_format = fmt
            self._chunks = chunks
            self._bm25 = BM25Index(chunks)
            self._cached_stamp = self._disk_stamp()
            self._loaded = True
            return len(chunks)
