"""Catalog loader and document classifier for browsing the library."""
from pathlib import Path
import re

from app.config import NOTES, ROOT


def classify_path(rel_path: str) -> str:
    p = str(rel_path)
    if "/fontes-oficiais/" in p:
        return "magisterio"
    if "/referencias/estudos-relacionados" in p:
        return "estudos"
    if "/referencias/" in p:
        return "notas"
    return "compendio"


def extract_scope(rel_path: str, title: str, fm: dict[str, str]) -> str:
    if fm.get("paragraphs"):
        return fm["paragraphs"]
    m_year = re.search(r"\((\d{4})\)", title)
    if m_year:
        return m_year.group(1)
    m_notes = re.search(r"(\d{4})-(\d{4})\.md$", rel_path)
    if m_notes:
        return f"n. {int(m_notes.group(1))}–{int(m_notes.group(2))}"
    if "estudos" in rel_path:
        return "OpenAlex"
    if "analise" in rel_path:
        return "Síntese"
    return "Texto"


def load_catalog(notes_dir: Path | None = None, root_dir: Path | None = None) -> list[dict]:
    base_notes = notes_dir or NOTES
    base_root = root_dir or ROOT
    items: list[dict] = []
    if not base_notes.exists():
        return items
    for path in sorted(base_notes.rglob("*.md")):
        try:
            rel = path.relative_to(base_root).as_posix()
        except ValueError:
            rel = path.relative_to(base_notes).as_posix()
        try:
            raw = path.read_text(encoding="utf-8")
        except Exception:
            continue
        fm: dict[str, str] = {}
        m_fm = re.match(r"^---\s*\n(.*?)\n---\s*\n", raw, re.S)
        if m_fm:
            for line in m_fm.group(1).splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    fm[k.strip()] = v.strip()
            body = raw[m_fm.end():].strip()
        else:
            body = raw.strip()
        m_h1 = re.search(r"^#\s+(.+)$", body, re.M)
        title = fm.get("title") or (m_h1.group(1).strip() if m_h1 else path.stem)
        category = classify_path(rel)
        scope = extract_scope(rel, title, fm)
        size_kb = max(1, int(round(path.stat().st_size / 1024)))
        items.append(
            {
                "path": rel,
                "name": path.name,
                "title": title,
                "category": category,
                "scope": scope,
                "size_str": f"{size_kb} KB",
                "source_meta": fm.get("source", "Acervo Sal Terrae"),
                "body": body,
            }
        )
    return items
