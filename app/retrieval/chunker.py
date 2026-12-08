"""Paragraph-aware Markdown chunker with overlap and deduplication."""
import os
from pathlib import Path
import re

from app.config import NOTES, ROOT

DEFAULT_MAX_CHARS = int(os.getenv("SAL_TERRAE_CHUNK_CHARS", "1800") or "1800")
DEFAULT_OVERLAP_CHARS = int(os.getenv("SAL_TERRAE_CHUNK_OVERLAP", "250") or "250")


def _split_oversized_block(block: str, max_chars: int, overlap_chars: int) -> list[str]:
    step = max(200, max_chars - overlap_chars)
    pieces: list[str] = []
    start = 0
    length = len(block)
    while start < length:
        end = min(length, start + max_chars)
        if end < length:
            # Prefer breaking on sentence or whitespace boundary
            boundary = block.rfind(". ", start + step // 2, end)
            if boundary == -1:
                boundary = block.rfind(" ", start + step // 2, end)
            if boundary != -1 and boundary > start:
                end = boundary + 1
        piece = block[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= length:
            break
        start = max(start + 1, end - overlap_chars)
    return pieces


def _tail_overlap_blocks(buf: list[str], overlap_chars: int) -> list[str]:
    if overlap_chars <= 0 or not buf:
        return []
    kept: list[str] = []
    total = 0
    for block in reversed(buf):
        if kept and total + len(block) > overlap_chars:
            break
        if not kept and len(block) > overlap_chars * 2:
            # Avoid duplicating a huge paragraph as overlap
            kept.append(block[-overlap_chars:].lstrip())
            break
        kept.append(block)
        total += len(block) + 2
        if total >= overlap_chars:
            break
    kept.reverse()
    return kept


def load_chunks(
    notes_dir: Path | None = None,
    root_dir: Path | None = None,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
    exclude_duplicated_notes: bool = True,
) -> list[tuple[str, str]]:
    """Splits Markdown files under `notes_dir` into overlapping paragraph-aligned chunks.

    Excludes `referencias/por-tema/` by default because those files repeat the exact
    1,232 footnotes already present in `referencias/notas-*.md`.
    """
    base_notes = notes_dir or NOTES
    base_root = root_dir or ROOT
    if not base_notes.exists():
        return []

    chunks: list[tuple[str, str]] = []
    for path in sorted(base_notes.rglob("*.md")):
        try:
            relative = path.relative_to(base_root).as_posix()
        except ValueError:
            relative = path.relative_to(base_notes).as_posix()

        if exclude_duplicated_notes and "/referencias/por-tema/" in f"/{relative}":
            continue

        text = path.read_text(encoding="utf-8")
        doc_label = ""
        frontmatter = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
        if frontmatter:
            fm_body = frontmatter.group(1)
            m_title = re.search(r"^title:\s*(.+)$", fm_body, re.M)
            m_paras = re.search(r"^paragraphs:\s*(.+)$", fm_body, re.M)
            if m_title:
                doc_label = m_title.group(1).strip()
                if m_paras and m_paras.group(1).strip():
                    doc_label = f"{doc_label} ({m_paras.group(1).strip()})"
            text = text[frontmatter.end():]
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        header_prefix = f"[{doc_label}]\n\n" if doc_label else ""

        def _format_chunk(body_text: str) -> str:
            if header_prefix and not body_text.startswith(header_prefix):
                return header_prefix + body_text
            return body_text

        buf: list[str] = []
        size = 0
        for block in blocks:
            if len(block) > max_chars:
                if buf:
                    chunks.append((relative, _format_chunk("\n\n".join(buf))))
                    buf, size = [], 0
                for piece in _split_oversized_block(block, max_chars, overlap_chars):
                    chunks.append((relative, _format_chunk(piece)))
            elif buf and size + len(block) + 2 > max_chars:
                chunks.append((relative, _format_chunk("\n\n".join(buf))))
                overlap_buf = _tail_overlap_blocks(buf, overlap_chars)
                buf = [*overlap_buf, block]
                size = sum(len(b) for b in buf) + 2 * max(0, len(buf) - 1)
            else:
                buf.append(block)
                size += len(block) + (2 if len(buf) > 1 else 0)
        if buf:
            chunks.append((relative, _format_chunk("\n\n".join(buf))))
    return chunks
