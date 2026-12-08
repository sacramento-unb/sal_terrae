"""Vatican architectural ANSI palette, Unicode layout engine, and panel renderers."""
import os
import re
import shutil
import sys
import textwrap
import unicodedata

from app.service import SOURCE_LINK_RE

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

ANSI = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "white": "\033[38;2;250;246;238m",       # Travertine / Vatican Marble (#faf6ee)
    "alabaster": "\033[38;2;232;224;208m",   # Warm Stone (#e8e0d0)
    "silver": "\033[38;2;208;213;222m",      # Silver Key (#d0d5de)
    "gold_bright": "\033[38;2;245;208;97m",  # Papal Tiara Highlight (#f5d061)
    "gold": "\033[38;2;217;169;56m",         # Papal Gold (#d9a938)
    "gold_shade": "\033[38;2;168;126;34m",   # Bronze / Aged Gold (#a87e22)
    "crimson": "\033[38;2;212;53;53m",       # Pontifical Crimson (#d43535)
    "ruby": "\033[38;2;168;28;28m",          # Cardinal Deep Red (#a81c1c)
    "rule": "\033[38;2;115;104;90m",         # Architectural Rule (#73685a)
    "muted": "\033[38;2;148;138;124m",       # Travertine Shadow (#948a7c)
    "good": "\033[38;2;124;196;138m",        # Olive / Emerald accent
    "ivory_bg": "\033[48;2;247;242;230m",    # Parchment Surface
    "select_bg": "\033[48;2;42;34;26m",      # Subtle warm dark selection row
    "ink": "\033[38;2;88;20;20m",            # Deep Rubric Ink
    "red": "\033[38;2;212;53;53m",
    "ivory": "\033[48;2;247;242;230m",
}

ICON = {
    "pointer": "❯",
    "dot": "·",
    "bar": "▌",
    "done": "✓",
    "error": "✗",
    "cross": "✠",
    "cord": "✣",
    "star": "✦",
}

WORDMARK_LINES = (
    "▄▀▀ ▄▀▄ █     ▀█▀ ██▀ █▀▄ █▀▄ ▄▀▄ ██▀",
    "▄██ █▀█ █▄▄    █  █▄▄ █▀▄ █▀▄ █▀█ █▄▄",
)


def color_enabled() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"


def paint(color: str, value, *, bold: bool = False, dim: bool = False) -> str:
    text = str(value)
    if not color_enabled():
        return text
    prefix = ANSI.get(color, "")
    if bold:
        prefix = ANSI["bold"] + prefix
    if dim:
        prefix = ANSI["dim"] + prefix
    return f"{prefix}{text}{ANSI['reset']}" if prefix else text


def rgb_fg(r: int, g: int, b: int, text, *, bold: bool = False) -> str:
    if not color_enabled():
        return str(text)
    b_code = "\033[1m" if bold else ""
    return f"{b_code}\033[38;2;{r};{g};{b}m{text}\033[0m"


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def _wordmark_sheen_rgb(t: float) -> tuple[int, int, int]:
    white = (252, 248, 240)
    bright = (247, 212, 104)
    gold = (217, 169, 56)
    bronze = (166, 120, 32)
    if t < 0.22:
        return _lerp_rgb(white, bright, t / 0.22)
    if t < 0.62:
        return _lerp_rgb(bright, gold, (t - 0.22) / 0.40)
    return _lerp_rgb(gold, bronze, (t - 0.62) / 0.38)


def render_wordmark_lines() -> list[str]:
    rows = len(WORDMARK_LINES)
    out: list[str] = []
    for r_idx, line in enumerate(WORDMARK_LINES):
        t_y = r_idx / max(1, rows - 1)
        chars = list(line)
        last = max(1, len(chars) - 1)
        buf = []
        for c_idx, ch in enumerate(chars):
            if ch == " ":
                buf.append(" ")
            else:
                t_x = c_idx / last
                r, g, b = _wordmark_sheen_rgb((t_x * 0.65) + (t_y * 0.35))
                buf.append(rgb_fg(r, g, b, ch, bold=True))
        out.append("".join(buf))
    return out


def render_holy_see_emblem() -> list[str]:
    c = paint
    return [
        c("gold_shade", "╭── ") + c("crimson", "✠", bold=True) + c("gold_shade", " ──╮"),
        c("gold_bright", "◉", bold=True)
        + c("gold", "╲ ")
        + c("white", "╱▲╲", bold=True)
        + c("silver", " ╱")
        + c("silver", "◉", bold=True),
        "  "
        + c("gold", "╲")
        + c("white", "╱", bold=True)
        + c("gold_bright", "╳", bold=True)
        + c("white", "╲", bold=True)
        + c("silver", "╱")
        + "  ",
        "  " + c("gold", "─┘") + c("crimson", "✣", bold=True) + c("silver", "└─") + "  ",
    ]


def render_compact_header_logo() -> list[str]:
    c = paint
    wm = render_wordmark_lines()
    crest_0 = (
        c("gold_bright", "◉", bold=True)
        + c("gold", "╲ ")
        + c("crimson", "✠", bold=True)
        + c("silver", " ╱")
        + c("silver", "◉", bold=True)
    )
    crest_1 = " " + c("gold", "╲ ") + c("gold_bright", "╳", bold=True) + c("silver", " ╱") + " "
    crest_2 = " " + c("gold", "─┘") + c("crimson", "✣", bold=True) + c("silver", "└─") + " "
    sub = (
        c("crimson", "DOCTRINA SOCIALIS ECCLESIAE", bold=True)
        + c("muted", f"  {ICON['dot']}  ")
        + c("alabaster", "SANTA SÉ · MMIV")
    )
    return [
        f" {crest_0}   {wm[0]}",
        f" {crest_1}   {wm[1]}",
        f" {crest_2}   {sub}",
    ]


def strip_ansi(s) -> str:
    return ANSI_RE.sub("", str(s))


def char_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    eaw = unicodedata.east_asian_width(ch)
    return 2 if eaw in ("W", "F") else 1


def visible_len(s) -> int:
    clean = strip_ansi(s)
    return sum(char_width(ch) for ch in clean)


def truncate_ansi(s, max_w: int, ellipsis: str = "…") -> str:
    if max_w <= 0:
        return ""
    if visible_len(s) <= max_w:
        return str(s)
    ell_w = visible_len(ellipsis)
    target = max(0, max_w - ell_w)
    out = []
    width = 0
    i = 0
    text = str(s)
    has_ansi = False
    while i < len(text):
        m = ANSI_RE.match(text, i)
        if m:
            out.append(m.group(0))
            has_ansi = True
            i = m.end()
            continue
        ch = text[i]
        cw = char_width(ch)
        if width + cw > target:
            break
        out.append(ch)
        width += cw
        i += 1
    if target < max_w:
        out.append(ellipsis)
    if has_ansi and color_enabled():
        out.append(ANSI["reset"])
    return "".join(out)


def pad_right(s, width: int) -> str:
    s_trunc = truncate_ansi(s, width)
    pad = max(0, width - visible_len(s_trunc))
    return s_trunc + (" " * pad)


def pad_left(s, width: int) -> str:
    s_trunc = truncate_ansi(s, width)
    pad = max(0, width - visible_len(s_trunc))
    return (" " * pad) + s_trunc


def center_ansi(s, width: int) -> str:
    s_trunc = truncate_ansi(s, width)
    vis = visible_len(s_trunc)
    if vis >= width:
        return s_trunc
    left = (width - vis) // 2
    right = width - vis - left
    return (" " * left) + s_trunc + (" " * right)


def layout_width() -> int:
    return max(50, min(shutil.get_terminal_size((96, 28)).columns, 108))


def rule_line(width: int, color: str = "rule", emblem: str | None = None) -> str:
    w = max(4, width)
    if not emblem:
        return paint(color, "─" * w)
    emb_vis = visible_len(emblem)
    if w <= emb_vis + 4:
        return paint(color, "─" * w)
    left = (w - emb_vis - 2) // 2
    right = w - emb_vis - 2 - left
    return paint(color, "─" * left + " ") + emblem + paint(color, " " + "─" * right)


def render_panel_lines(
    title: str,
    body_lines,
    width: int,
    accent: str = "gold",
    count: str | None = None,
    height: int | None = None,
    bold_title: bool = True,
) -> list[str]:
    w = max(14, width)
    inner = w - 4
    label = f"{title} {count}".strip() if count else str(title)
    label_trunc = truncate_ansi(label, max(4, w - 7))
    label_vis = visible_len(label_trunc)
    fill = max(0, w - 5 - label_vis)

    top = (
        paint(accent, "╭─ ")
        + paint(accent, label_trunc, bold=bold_title)
        + paint(accent, " " + ("─" * fill) + "╮")
    )
    rows = list(body_lines)
    if height is not None:
        inner_h = max(1, height - 2)
        rows = rows[:inner_h]
        while len(rows) < inner_h:
            rows.append("")

    out = [top]
    border_ch = paint(accent, "│")
    for line in rows:
        out.append(f"{border_ch} {pad_right(line, inner)} {border_ch}")
    out.append(paint(accent, "╰" + ("─" * (w - 2)) + "╯"))
    return out


def wrap_rich_text(text: str, width: int) -> list[str]:
    w = max(16, width)
    out: list[str] = []
    for raw_line in str(text).splitlines():
        if not raw_line.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw_line.strip())
        clean = SOURCE_LINK_RE.sub(lambda m: f"[{m.group(1)}]", clean)
        is_bullet = clean.startswith(("- ", "* ", "• "))
        is_heading = clean.startswith("#")
        if is_heading:
            for wl in textwrap.wrap(clean.lstrip("#").strip(), width=w) or [""]:
                out.append(paint("gold_bright", wl, bold=True))
            continue
        indent = "    " if is_bullet else ""
        body_clean = clean.lstrip("-*• ").strip() if is_bullet else clean
        wrapped = textwrap.wrap(
            body_clean,
            width=max(10, w - len(indent)),
            break_long_words=True,
            break_on_hyphens=False,
        ) or [""]
        for idx, wl in enumerate(wrapped):
            prefix = (paint("crimson", "  ✦ ", bold=True) if idx == 0 else "    ") if is_bullet else ""
            colored = re.sub(
                r"(\[[^\[\]\n]{1,64}\]|§§?\s*\d+(?:[–-]\d+)?)",
                lambda m: ("\033[4m" + paint("gold_bright", m.group(0), bold=True) + "\033[24m")
                if re.fullmatch(r"\[S\d+\]", m.group(0))
                else paint("gold_bright", m.group(0), bold=True),
                wl,
            )
            out.append(prefix + paint("white", colored))
    return out or [paint("muted", "Nenhum conteúdo carregado.")]


def print_brand_banner() -> None:
    width = layout_width()
    inner = width - 4
    emblem = render_holy_see_emblem()
    wm = render_wordmark_lines()
    body = [
        "",
        *[center_ansi(line, inner) for line in emblem],
        "",
        *[center_ansi(line, inner) for line in wm],
        center_ansi(paint("white", "BIBLIOTECA DE DOUTRINA SOCIAL DA IGREJA", bold=True), inner),
        center_ansi(
            paint("crimson", "FONTES", bold=True)
            + paint("muted", f"  {ICON['dot']}  ")
            + paint("gold", "PARÁGRAFOS", bold=True)
            + paint("muted", f"  {ICON['dot']}  ")
            + paint("white", "DISCERNIMENTO"),
            inner,
        ),
        "",
    ]
    for line in render_panel_lines("SANCTA SEDES · SAL TERRAE", body, width, accent="gold"):
        print(line)


def print_panel(title: str, body, accent: str = "gold") -> None:
    width = layout_width()
    inner = width - 4
    wrapped: list[str] = []
    for paragraph in body:
        if not paragraph:
            wrapped.append("")
            continue
        raw = str(paragraph)
        if ANSI_RE.search(raw):
            wrapped.append(truncate_ansi(raw, inner))
        else:
            lines = textwrap.wrap(raw, width=inner, break_long_words=True, break_on_hyphens=False) or [""]
            wrapped.extend(lines)
    for line in render_panel_lines(title, wrapped, width, accent=accent):
        print(line)
