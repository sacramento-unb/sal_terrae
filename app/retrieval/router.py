"""Structural Query Router for chapter-integral, encyclical-scoped, and exact-paragraph retrieval."""
import math
from pathlib import Path
import re
import unicodedata

from app.models import Chunk

# Exact mapping of Compêndio chapters (1..12) plus Introdução and Conclusão
CHAPTER_FILES: dict[int, str] = {
    1: "notas-tematicas/02-designio-de-deus.md",
    2: "notas-tematicas/03-missao-da-igreja.md",
    3: "notas-tematicas/04-pessoa-e-direitos.md",
    4: "notas-tematicas/05-principios-sociais.md",
    5: "notas-tematicas/06-familia.md",
    6: "notas-tematicas/07-trabalho.md",
    7: "notas-tematicas/08-vida-economica.md",
    8: "notas-tematicas/09-comunidade-politica.md",
    9: "notas-tematicas/10-comunidade-internacional.md",
    10: "notas-tematicas/11-ambiente.md",
    11: "notas-tematicas/12-paz.md",
    12: "notas-tematicas/13-acao-eclesial.md",
}

COMPENDIO_PARAGRAPH_RANGES: tuple[tuple[int, int, str], ...] = (
    (1, 19, "notas-tematicas/01-introducao.md"),
    (20, 59, "notas-tematicas/02-designio-de-deus.md"),
    (60, 104, "notas-tematicas/03-missao-da-igreja.md"),
    (105, 159, "notas-tematicas/04-pessoa-e-direitos.md"),
    (160, 208, "notas-tematicas/05-principios-sociais.md"),
    (209, 254, "notas-tematicas/06-familia.md"),
    (255, 322, "notas-tematicas/07-trabalho.md"),
    (323, 376, "notas-tematicas/08-vida-economica.md"),
    (377, 427, "notas-tematicas/09-comunidade-politica.md"),
    (428, 450, "notas-tematicas/10-comunidade-internacional.md"),
    (451, 487, "notas-tematicas/11-ambiente.md"),
    (488, 520, "notas-tematicas/12-paz.md"),
    (521, 574, "notas-tematicas/13-acao-eclesial.md"),
    (575, 583, "notas-tematicas/14-conclusao.md"),
)

MAGISTERIUM_FILES: dict[str, str] = {
    "rerum novarum": "notas-tematicas/fontes-oficiais/rerum-novarum.md",
    "quadragesimo anno": "notas-tematicas/fontes-oficiais/quadragesimo-anno.md",
    "mater et magistra": "notas-tematicas/fontes-oficiais/mater-et-magistra.md",
    "pacem in terris": "notas-tematicas/fontes-oficiais/pacem-in-terris.md",
    "populorum progressio": "notas-tematicas/fontes-oficiais/populorum-progressio.md",
    "octogesima adveniens": "notas-tematicas/fontes-oficiais/octogesima-adveniens.md",
    "laborem exercens": "notas-tematicas/fontes-oficiais/laborem-exercens.md",
    "sollicitudo rei socialis": "notas-tematicas/fontes-oficiais/sollicitudo-rei-socialis.md",
    "centesimus annus": "notas-tematicas/fontes-oficiais/centesimus-annus.md",
    "gaudium et spes": "notas-tematicas/fontes-oficiais/gaudium-et-spes.md",
    "lumen gentium": "notas-tematicas/fontes-oficiais/lumen-gentium.md",
    "evangelium vitae": "notas-tematicas/fontes-oficiais/evangelium-vitae.md",
    "veritatis splendor": "notas-tematicas/fontes-oficiais/veritatis-splendor.md",
    "redemptor hominis": "notas-tematicas/fontes-oficiais/redemptor-hominis.md",
    "dives in misericordia": "notas-tematicas/fontes-oficiais/dives-in-misericordia.md",
    "evangelii nuntiandi": "notas-tematicas/fontes-oficiais/evangelii-nuntiandi.md",
    "familiaris consortio": "notas-tematicas/fontes-oficiais/familiaris-consortio.md",
    "novo millennio ineunte": "notas-tematicas/fontes-oficiais/novo-millennio-ineunte.md",
}

_ROMAN_TO_INT: dict[str, int] = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6,
    "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12,
}

_ORDINAL_TO_INT: dict[str, int] = {
    "primeiro": 1, "1o": 1, "segundo": 2, "2o": 2, "terceiro": 3, "3o": 3,
    "quarto": 4, "4o": 4, "quinto": 5, "5o": 5, "sexto": 6, "6o": 6,
    "setimo": 7, "7o": 7, "oitavo": 8, "8o": 8, "nono": 9, "9o": 9,
    "decimo": 10, "10o": 10, "decimo primeiro": 11, "11o": 11,
    "decimo segundo": 12, "12o": 12,
}

_NUM_TOK = r"(?:1[0-2]|[1-9]|xii|xi|ix|viii|vii|vi|iv|iii|ii|x|v|i)"
_CHAPTER_LIST_RE = re.compile(
    rf"\bcap(?:itulos?|s)?\.?\s*(?:n[o°º]?\s*)?({_NUM_TOK})(?:\s*(?:,|e|a|-|–)\s*({_NUM_TOK}))?\b"
)
_ORDINAL_CHAPTER_RE = re.compile(
    r"\b(decimo\s+segundo|decimo\s+primeiro|primeiro|segundo|terceiro|quarto|quinto|sexto|setimo|oitavo|nono|decimo)\s+capitulo\b"
)
_PARA_RANGE_RE = re.compile(
    r"(?:§§?|paragrafos?|n\.)\s*(\d{1,3})(?:\s*(?:-|–|—|a|ate)\s*(\d{1,3}))?"
)

_FULL_DOC_MARKERS = (
    "resumo",
    "resuma",
    "resumir",
    "sintese",
    "sintetize",
    "sintetizar",
    "visao geral",
    "panorama",
    "estrutura",
    "topicos",
    "pontos principais",
    "principais pontos",
    "ideias principais",
    "do que trata",
    "sobre o que trata",
    "o que trata",
    "o que aborda",
    "o que contem",
    "o que tem no",
    "explique o cap",
    "explica o cap",
    "analise o cap",
    "analise do cap",
    "fale sobre o cap",
    "resenha",
    "esquema",
    "guia de estudo",
    "na integra",
    "todo o cap",
    "capitulo inteiro",
)

_FOOTNOTE_INTENT_MARKERS = (
    "nota ", "notas ", "rodape", "referencia", "referencias", "bibliografia", "citacao", "citacoes",
)


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _parse_chapter_num(token: str | None) -> int | None:
    if not token:
        return None
    t = token.strip().lower()
    if t.isdigit():
        val = int(t)
        return val if 1 <= val <= 12 else None
    return _ROMAN_TO_INT.get(t)


def is_footnote_intent(question: str) -> bool:
    q = _norm(question) + " "
    return any(m in q for m in _FOOTNOTE_INTENT_MARKERS)


def is_full_document_intent(question: str) -> bool:
    q = _norm(question)
    if any(marker in q for marker in _FULL_DOC_MARKERS):
        return True
    # Very short bare queries like "capítulo 4" or "conclusão" imply overview
    words = re.findall(r"[a-z0-9]+", q)
    return len(words) <= 4


def detect_target_documents(question: str) -> list[str]:
    """Identifies explicit Compêndio chapters, intro/conclusion, or magisterial documents in `question`."""
    q = _norm(question)
    found: list[str] = []

    def _add(rel: str) -> None:
        if rel not in found:
            found.append(rel)

    for m in _CHAPTER_LIST_RE.finditer(q):
        c1 = _parse_chapter_num(m.group(1))
        c2 = _parse_chapter_num(m.group(2))
        if c1 is not None:
            _add(CHAPTER_FILES[c1])
        if c2 is not None:
            _add(CHAPTER_FILES[c2])

    for m in _ORDINAL_CHAPTER_RE.finditer(q):
        num = _ORDINAL_TO_INT.get(re.sub(r"\s+", " ", m.group(1)))
        if num is not None:
            _add(CHAPTER_FILES[num])

    if re.search(r"\bintroducao\b", q) and (
        is_full_document_intent(question) or "compendio" in q or "humanismo integral" in q
    ):
        _add("notas-tematicas/01-introducao.md")

    if re.search(r"\bconclusao\b", q) and (
        is_full_document_intent(question) or "compendio" in q or "civilizacao do amor" in q
    ):
        _add("notas-tematicas/14-conclusao.md")

    for name, rel in MAGISTERIUM_FILES.items():
        if name in q:
            _add(rel)

    return found


def extract_paragraph_numbers(question: str) -> list[int]:
    """Extracts explicit Compêndio paragraph numbers (1..583) like `§ 186` or `§§ 160-164`."""
    q = _norm(question)
    nums: list[int] = []
    for m in _PARA_RANGE_RE.finditer(q):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else start
        if not (1 <= start <= 583):
            continue
        if end < start or end > 583:
            end = start
        # Cap range expansion to avoid accidentally dumping the whole book
        for n in range(start, min(end, start + 24) + 1):
            if n not in nums:
                nums.append(n)
    return nums


def _strip_frontmatter(raw: str) -> str:
    m = re.match(r"^---\s*\n.*?\n---\s*\n", raw, re.S)
    return raw[m.end():].strip() if m else raw.strip()


def load_full_document_blocks(
    rel_paths: list[str],
    root_dir: Path,
    *,
    max_blocks: int = 9,
    max_total_chars: int = 95000,
) -> list[tuple[Chunk, float]]:
    """Loads full target document(s) cleanly divided into <= `max_blocks` sequential sources.

    Ensures 100% paragraph coverage for any Compêndio chapter (11–75 KB) so summaries never
    miss paragraphs past the first chunk, while keeping clickable `[S1]..[S9]` citations usable.
    """
    docs: list[tuple[str, list[str], int]] = []
    total_chars = 0
    for rel in rel_paths:
        full_path = root_dir / rel
        if not full_path.exists():
            continue
        body = _strip_frontmatter(full_path.read_text(encoding="utf-8"))
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        if not paragraphs:
            continue
        doc_len = sum(len(p) + 2 for p in paragraphs)
        docs.append((rel, paragraphs, doc_len))
        total_chars += doc_len

    if not docs:
        return []

    budget = min(total_chars, max_total_chars)
    target_block_size = max(1800, math.ceil(budget / max(1, max_blocks)))
    results: list[tuple[Chunk, float]] = []

    for rel, paragraphs, doc_len in docs:
        # Proportional budget per document when multiple documents are requested
        doc_budget = int(max_total_chars * (doc_len / max(1, total_chars))) if total_chars > max_total_chars else doc_len
        selected_paragraphs = paragraphs
        if doc_len > doc_budget:
            # Keep opening + evenly spaced coverage across the document when exceeding budget
            kept: list[str] = []
            used = 0
            step = max(1, math.ceil(doc_len / max(1, doc_budget)))
            for idx, p in enumerate(paragraphs):
                if idx < 4 or idx % step == 0 or idx >= len(paragraphs) - 2:
                    if used + len(p) + 2 <= doc_budget:
                        kept.append(p)
                        used += len(p) + 2
            selected_paragraphs = kept

        buf: list[str] = []
        buf_size = 0
        for p in selected_paragraphs:
            if buf and buf_size + len(p) + 2 > target_block_size and len(results) < max_blocks - 1:
                results.append((Chunk(path=rel, text="\n\n".join(buf)), 1.0))
                buf = [p]
                buf_size = len(p)
            else:
                buf.append(p)
                buf_size += len(p) + 2
        if buf:
            results.append((Chunk(path=rel, text="\n\n".join(buf)), 1.0))

    return results[:max_blocks]


def extract_paragraph_chunks(paragraph_nums: list[int], root_dir: Path) -> list[tuple[Chunk, float]]:
    """Locates exact numbered Compêndio paragraphs directly from the chapter Markdown files."""
    if not paragraph_nums:
        return []

    by_file: dict[str, list[int]] = {}
    for num in paragraph_nums:
        for lo, hi, rel in COMPENDIO_PARAGRAPH_RANGES:
            if lo <= num <= hi:
                by_file.setdefault(rel, []).append(num)
                break

    out: list[tuple[Chunk, float]] = []
    for rel, wanted in by_file.items():
        full_path = root_dir / rel
        if not full_path.exists():
            continue
        body = _strip_frontmatter(full_path.read_text(encoding="utf-8"))
        blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]

        # Group contiguous paragraphs under their Compêndio § number
        sections: list[tuple[int | None, list[str]]] = []
        for blk in blocks:
            m = re.match(r"^(\d{1,3})\s+", blk)
            if m and 1 <= int(m.group(1)) <= 583:
                sections.append((int(m.group(1)), [blk]))
            elif sections:
                sections[-1][1].append(blk)

        wanted_set = set(wanted)
        matched_texts = ["\n\n".join(parts) for sec_num, parts in sections if sec_num in wanted_set]
        if matched_texts:
            combined = "\n\n".join(matched_texts)
            # Split into readable blocks if many paragraphs were requested
            if len(combined) <= 4000:
                out.append((Chunk(path=rel, text=combined), 1.0))
            else:
                buf: list[str] = []
                sz = 0
                for mt in matched_texts:
                    if buf and sz + len(mt) > 3600:
                        out.append((Chunk(path=rel, text="\n\n".join(buf)), 1.0))
                        buf, sz = [mt], len(mt)
                    else:
                        buf.append(mt)
                        sz += len(mt) + 2
                if buf:
                    out.append((Chunk(path=rel, text="\n\n".join(buf)), 1.0))
    return out
