"""Stateless View renderers (MVC View layer) for VaticanTUI."""
import os
import re

from app.catalog import classify_path
from app.config import PROVIDERS, is_provider_configured
from app.service import SOURCE_LINK_RE
from app.tui.theme import (
    ICON,
    center_ansi,
    pad_left,
    pad_right,
    paint,
    render_compact_header_logo,
    render_holy_see_emblem,
    render_panel_lines,
    render_wordmark_lines,
    rule_line,
    truncate_ansi,
    visible_len,
    wrap_rich_text,
)

RAIL_WIDTH = 16

NAV_GROUPS = (
    (
        ("all", "Acervo"),
        ("compendio", "Compêndio"),
        ("magisterio", "Magistério"),
        ("notas", "Notas"),
        ("estudos", "Estudos"),
    ),
    (
        ("resposta", "Resposta"),
        ("fontes", "Fontes"),
        ("historico", "Histórico"),
        ("provedor", "Provedor IA"),
    ),
)

NAV_ITEMS = tuple(item for group in NAV_GROUPS for item in group)

SOURCE_BADGE = {
    "compendio": ("DSI", "gold_bright"),
    "magisterio": ("MAG", "crimson"),
    "notas": ("REF", "silver"),
    "estudos": ("EST", "good"),
}


def render_search_box(
    tui,
    width: int,
    editing: bool,
    placeholder: str = "Pergunte ao Compêndio ou pesquise um tema…",
) -> list[str]:
    accent = "gold_bright" if editing else "rule"
    pointer = paint("crimson", f"{ICON['pointer']} ", bold=True)
    field_w = max(8, width - 7)
    text = tui.search_buf
    if editing:
        cur = max(0, min(tui.search_cursor, len(text)))
        if not text:
            cursor_cell = paint("ivory_bg", paint("ink", placeholder[0] if placeholder else " ", bold=True))
            rest = paint("muted", placeholder[1:] if len(placeholder) > 1 else "")
            content = pointer + truncate_ansi(cursor_cell + rest, field_w)
        else:
            start = max(0, cur - field_w + 4)
            visible = text[start:start + field_w]
            rel_cur = cur - start
            before = paint("white", visible[:rel_cur])
            at_ch = visible[rel_cur] if rel_cur < len(visible) else " "
            cursor_cell = paint("ivory_bg", paint("ink", at_ch, bold=True))
            after = paint("white", visible[rel_cur + 1:]) if rel_cur < len(visible) else ""
            content = pointer + before + cursor_cell + after
    else:
        if text:
            content = pointer + paint("white", truncate_ansi(text, field_w))
        elif tui.last_question:
            content = pointer + paint("alabaster", truncate_ansi(tui.last_question, field_w))
        else:
            content = pointer + paint("muted", truncate_ansi(placeholder, field_w))
    return render_panel_lines("Consulta", [content], width, accent=accent, height=3)


def render_splash(tui, cols: int, rows: int) -> list[str]:
    lines: list[str] = []
    emblem = render_holy_see_emblem()
    wm = render_wordmark_lines()
    bar_w = max(36, min(cols - 6, 70))
    search_box = render_search_box(
        tui,
        bar_w,
        editing=True,
        placeholder="Digite uma questão doutrinária (ou Enter para explorar o acervo)…",
    )
    categories = (
        paint("crimson", "compêndio", bold=True)
        + paint("muted", f"  {ICON['dot']}  ")
        + paint("gold", "encíclicas sociais")
        + paint("muted", f"  {ICON['dot']}  ")
        + paint("alabaster", "1.232 notas")
        + paint("muted", f"  {ICON['dot']}  ")
        + paint("muted", f"{tui.chunks_count} blocos indexados")
    )
    hints = (
        paint("gold_bright", "↵", bold=True) + paint("muted", " consultar")
        + paint("muted", f"   {ICON['dot']}   ")
        + paint("gold_bright", "⇥", bold=True) + paint("muted", " explorar acervo")
        + paint("muted", f"   {ICON['dot']}   ")
        + paint("gold_bright", "?", bold=True) + paint("muted", " atalhos")
        + paint("muted", f"   {ICON['dot']}   ")
        + paint("crimson", "^c", bold=True) + paint("muted", " sair")
    )
    content_block = [
        *[center_ansi(l, cols) for l in emblem],
        "",
        *[center_ansi(l, cols) for l in wm],
        "",
        center_ansi(paint("white", "Biblioteca e Consulta Fundamentada na Doutrina Social da Igreja", bold=True), cols),
        center_ansi(categories, cols),
        "",
        *[center_ansi(l, cols) for l in search_box],
        "",
        center_ansi(hints, cols),
    ]
    top_pad = max(1, (rows - len(content_block) - 1) // 2)
    lines.extend([""] * top_pad)
    lines.extend(content_block)
    while len(lines) < rows - 1:
        lines.append("")
    status_line = center_ansi(
        paint(
            "muted",
            f"SANCTA SEDES  {ICON['dot']}  API http://{tui.host}:{tui.port}/v1/query  "
            f"{ICON['dot']}  {tui.active_provider.upper()} · {tui.active_model}",
        ),
        cols,
    )
    lines.append(status_line)
    return lines[:rows]


def render_sidebar(tui, height: int) -> list[str]:
    focused = tui.region == "sidebar" and tui.mode == "list" and not tui.show_help
    out: list[str] = []
    for g_idx, group in enumerate(NAV_GROUPS):
        if g_idx > 0:
            out.append(" " * RAIL_WIDTH)
        for key, label in group:
            selected = key == tui.section
            if selected:
                bar_color = "crimson" if focused else "gold"
                gutter = paint(bar_color, ICON["bar"], bold=focused) + " "
                lbl_color = "gold_bright" if focused else "white"
                lbl = paint(lbl_color, label, bold=True)
            else:
                gutter = "  "
                lbl = paint("muted", label)

            badge = ""
            if key == "fontes" and tui.current_sources:
                badge = paint("gold", f" ({len(tui.current_sources)})")
            elif key == "historico" and tui.history:
                badge = paint("muted", f" ({len(tui.history)})")
            elif key == "resposta" and tui.loading:
                sp = tui.SPINNER_FRAMES[tui.spinner_idx]
                badge = paint("crimson", f" {sp}", bold=True)
            elif key == "resposta" and tui.current_answer:
                badge = paint("good", f" {ICON['dot']}")

            out.append(pad_right(gutter + lbl + badge, RAIL_WIDTH))
    while len(out) < height:
        out.append(" " * RAIL_WIDTH)
    return out[:height]


def render_catalog_panel(tui, width: int, height: int) -> list[str]:
    items = tui._filtered_catalog()
    panel_focused = tui.region == "content" and tui.mode in {"list", "filter"}
    accent = "gold" if panel_focused else "rule"

    titles = {
        "all": "Acervo Completo",
        "compendio": "Compêndio da Doutrina Social",
        "magisterio": "Documentos do Magistério",
        "notas": "Aparato de Notas (1–1232)",
        "estudos": "Estudos Acadêmicos",
    }
    subtitles = {
        "all": "capítulos do Compêndio, encíclicas papais, notas e estudos indexados",
        "compendio": "Pontifício Conselho Justiça e Paz (2004) · §§ 1–583",
        "magisterio": "cartas encíclicas, constituições conciliares e exortações apostólicas",
        "notas": "referências bibliográficas e patrísticas extraídas da edição oficial",
        "estudos": "artigos científicos em acesso aberto sobre ecologia integral e paz",
    }
    title = titles.get(tui.section, "Acervo")
    count = f"({len(items)})"
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)

    body: list[str] = []
    sub_text = paint("muted", subtitles.get(tui.section, ""))
    if tui.filter_buf or tui.mode == "filter":
        flt_label = paint("gold_bright", f"filtro: {tui.filter_buf or '…'}", bold=True)
        body.append(pad_right(sub_text + paint("muted", f"  {ICON['dot']}  ") + flt_label, inner_w))
    else:
        body.append(pad_right(sub_text, inner_w))
    body.append("")

    num_w = 3
    tag_w = 4
    size_w = 7
    scope_w = 12 if inner_w >= 58 else 0
    gaps = 2 + 1 + (2 if scope_w else 0) + 2 + 2
    title_w = max(12, inner_w - num_w - tag_w - size_w - scope_w - gaps)

    hdr = (
        "  "
        + pad_left(paint("muted", "#", bold=True), num_w)
        + " "
        + pad_right(paint("muted", "Documento", bold=True), title_w)
    )
    if scope_w:
        hdr += "  " + pad_left(paint("muted", "Escopo", bold=True), scope_w)
    hdr += (
        "  "
        + pad_left(paint("muted", "Tam.", bold=True), size_w)
        + "  "
        + pad_left(paint("muted", "Tipo", bold=True), tag_w)
    )
    body.append(pad_right(hdr, inner_w))

    footer_reserve = 2 if (tui.mode == "filter" or tui.filter_buf) else 0
    list_rows = max(1, inner_h - len(body) - footer_reserve)

    if not items:
        body.append("")
        body.append(paint("muted", "  Nenhum documento corresponde ao filtro atual."))
    else:
        tui.list_cursor = max(0, min(tui.list_cursor, len(items) - 1))
        if tui.list_cursor < tui.list_scroll:
            tui.list_scroll = tui.list_cursor
        elif tui.list_cursor >= tui.list_scroll + list_rows:
            tui.list_scroll = tui.list_cursor - list_rows + 1
        tui.list_scroll = max(0, min(tui.list_scroll, max(0, len(items) - list_rows)))

        for idx_offset, item in enumerate(items[tui.list_scroll:tui.list_scroll + list_rows]):
            abs_idx = tui.list_scroll + idx_offset
            is_sel = abs_idx == tui.list_cursor and panel_focused
            ptr = paint("crimson", ICON["pointer"], bold=True) + " " if is_sel else "  "
            num_str = pad_left(paint("gold_bright" if is_sel else "muted", str(abs_idx + 1)), num_w)
            t_color = "gold_bright" if is_sel else "white"
            t_str = pad_right(paint(t_color, item["title"], bold=is_sel), title_w)
            row_str = f"{ptr}{num_str} {t_str}"
            if scope_w:
                sc_color = "alabaster" if is_sel else "muted"
                row_str += "  " + pad_left(paint(sc_color, item["scope"]), scope_w)
            sz_str = pad_left(paint("muted", item["size_str"]), size_w)
            badge_tag, badge_col = SOURCE_BADGE.get(item["category"], ("DOC", "gold"))
            tag_str = pad_left(paint(badge_col, badge_tag, bold=is_sel), tag_w)
            row_str += f"  {sz_str}  {tag_str}"
            body.append(pad_right(row_str, inner_w))

    while len(body) < inner_h - footer_reserve:
        body.append("")

    if footer_reserve:
        body.append(rule_line(inner_w, "rule"))
        if tui.mode == "filter":
            cur_cell = paint("ivory_bg", paint("ink", " ", bold=True))
            body.append(
                paint("gold_bright", "/ ", bold=True)
                + paint("white", tui.filter_buf)
                + cur_cell
                + paint("muted", "   (Enter confirma · Esc limpa)")
            )
        else:
            body.append(
                paint("gold", "/ ", bold=True)
                + paint("alabaster", tui.filter_buf)
                + paint("muted", "   (/ editar · Esc limpar)")
            )

    return render_panel_lines(title, body, width, accent=accent, count=count, height=height)


def render_answer_panel(tui, width: int, height: int) -> list[str]:
    panel_focused = tui.region == "content" and tui.mode == "list"
    accent = "crimson" if tui.loading else ("gold" if panel_focused else "rule")
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)
    body: list[str] = []

    if tui.loading and not tui.current_answer:
        sp = tui.SPINNER_FRAMES[tui.spinner_idx]
        body.append(paint("crimson", f"{sp} Consultando {tui.active_label} ({tui.active_model})…", bold=True))
        body.append(paint("muted", f"Pergunta: {tui.loading_question}"))
        body.append(rule_line(inner_w, "rule", emblem=paint("gold", ICON["cross"])))
        body.append("")
        if tui.current_sources:
            body.append(
                paint(
                    "good",
                    f"{ICON['done']} {len(tui.current_sources)} fontes recuperadas via {tui.current_retrieval_mode} — aguardando primeiros tokens…",
                )
            )
            body.append("")
            for src in tui.current_sources[:4]:
                body.append(paint("gold", f"  [{src['id']}] ") + paint("alabaster", f"{src['file']} ({src['score']:.3f})"))
        else:
            body.append(paint("alabaster", "Recuperando os parágrafos mais pertinentes (busca híbrida RRF / BM25)…"))
        return render_panel_lines("Discernimento & Síntese", body, width, accent="crimson", height=height)

    if not tui.current_answer:
        body.append(paint("muted", "Nenhuma consulta realizada nesta sessão."))
        body.append("")
        body.append(paint("white", "Sugestões de pesquisa no Compêndio:", bold=True))
        suggestions = [
            "Qual é a relação entre dimensão subjetiva e objetiva do trabalho humano?",
            "Como a Rerum Novarum fundamenta o direito à propriedade privada e sua função social?",
            "O que ensina a Doutrina Social sobre o princípio da subsidiariedade e da solidariedade?",
            "Quais são os critérios morais sobre a paz e a comunidade internacional?",
        ]
        for s in suggestions:
            body.append(paint("crimson", f"  {ICON['pointer']} ", bold=True) + paint("alabaster", s))
        body.append("")
        body.append(paint("muted", f"Pressione / para consultar via {tui.active_label} ou explore os textos no Acervo."))
        return render_panel_lines("Resposta Fundamentada", body, width, accent=accent, height=height)

    q_prefix = f"{tui.SPINNER_FRAMES[tui.spinner_idx]} " if tui.loading else ""
    q_line = paint("crimson", f"{q_prefix}Pergunta: ", bold=True) + paint("white", tui.last_question, bold=True)
    body.append(pad_right(q_line, inner_w))
    body.append(rule_line(inner_w, "rule", emblem=paint("gold", ICON["cross"])))

    rich_lines = wrap_rich_text(tui.current_answer, inner_w)
    avail_rows = max(1, inner_h - len(body) - 2)
    max_scroll = max(0, len(rich_lines) - avail_rows)
    if tui.loading and tui.answer_scroll >= max(0, max_scroll - 2):
        tui.answer_scroll = max_scroll
    else:
        tui.answer_scroll = max(0, min(tui.answer_scroll, max_scroll))

    body.extend(rich_lines[tui.answer_scroll:tui.answer_scroll + avail_rows])
    while len(body) < inner_h - 2:
        body.append("")

    body.append(rule_line(inner_w, "rule"))
    scroll_info = f"Linhas {tui.answer_scroll + 1}–{min(len(rich_lines), tui.answer_scroll + avail_rows)} de {len(rich_lines)}"
    if tui.loading:
        foot = (
            paint("crimson", f"{tui.SPINNER_FRAMES[tui.spinner_idx]} streaming ao vivo", bold=True)
            + paint("muted", f"  {ICON['dot']}  {len(tui.current_sources)} fontes  {ICON['dot']}  {scroll_info}")
        )
    else:
        timing = "cache" if tui.current_cached else f"{tui.current_latency_ms / 1000:.1f}s"
        foot = (
            paint("gold_bright", "f", bold=True)
            + paint("white", f" ver {len(tui.current_sources)} fontes")
            + paint("muted", f"  {ICON['dot']}  {scroll_info}  {ICON['dot']}  {timing}")
        )
        if tui.current_sources:
            foot += paint("muted", "  ·  clique [S#] ou 1–9")
    body.append(pad_right(foot, inner_w))

    panel_title = "Discernimento (Streaming)" if tui.loading else "Resposta Fundamentada"
    count_str = f"({len(tui.current_sources)} fontes)" if tui.current_sources else None
    return render_panel_lines(panel_title, body, width, accent=accent, count=count_str, height=height)


def render_source_split(tui, width: int, height: int) -> list[str]:
    """Shows the complete retrieved chunk with vertical scrolling beside the linked answer passage."""
    source = next((s for s in tui.current_sources if s.get("id") == tui.source_split_id), None)
    if not source:
        tui.source_split_id = None
        return render_answer_panel(tui, width, height)

    gap = 1
    left_w = max(14, (width - gap) // 2)
    right_w = max(14, width - gap - left_w)
    inner_h = max(4, height - 2)

    answer_paragraph = ""
    for paragraph in re.split(r"\n\s*\n", tui.current_answer):
        if re.search(
            rf"\[{re.escape(tui.source_split_id)}\](?:\(salterrae://source/{re.escape(tui.source_split_id)}\))?",
            paragraph,
        ):
            answer_paragraph = paragraph.strip()
            break
    answer_paragraph = SOURCE_LINK_RE.sub(lambda m: f"[{m.group(1)}]", answer_paragraph)
    answer_paragraph = re.sub(r"\*\*([^*]+)\*\*", r"\1", answer_paragraph)

    full_left = wrap_rich_text(source.get("text") or source.get("excerpt", ""), max(16, left_w - 4))
    avail_left = max(1, inner_h - 2)
    max_scroll = max(0, len(full_left) - avail_left)
    tui.source_split_scroll = max(0, min(tui.source_split_scroll, max_scroll))
    left_visible = full_left[tui.source_split_scroll:tui.source_split_scroll + avail_left]
    while len(left_visible) < avail_left:
        left_visible.append("")
    left_visible.append(rule_line(max(8, left_w - 4), "rule"))
    left_visible.append(
        paint(
            "muted",
            f"Linhas {tui.source_split_scroll + 1}–{min(len(full_left), tui.source_split_scroll + avail_left)} de {len(full_left)} · ↑↓ rolar",
        )
    )

    href = source.get("href") or f"salterrae://source/{source['id']}"
    right_body = [
        paint("crimson", f"Pergunta: {tui.last_question}", bold=True),
        "",
        *wrap_rich_text(
            answer_paragraph or "O parágrafo da resposta ligado a esta fonte não foi localizado.",
            max(16, right_w - 4),
        ),
        "",
        paint("gold_bright", f"Hyperlink: {href}", bold=True),
        paint("muted", f"Destino: {source['file']} · relevância {source.get('score', 0):.4f}"),
    ]
    left_lines = render_panel_lines(f"Texto Original · {source['id']}", left_visible, left_w, accent="gold", height=height)
    right_lines = render_panel_lines("Trecho Citado", right_body, right_w, accent="crimson", height=height)
    return [l_line + " " + r_line for l_line, r_line in zip(left_lines, right_lines)]


def render_sources_panel(tui, width: int, height: int) -> list[str]:
    panel_focused = tui.region == "content" and tui.mode == "list"
    accent = "gold" if panel_focused else "rule"
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)
    sources = tui.current_sources
    body: list[str] = []

    if not sources:
        body.append(paint("muted", "As fontes recuperadas aparecerão aqui após uma consulta."))
        body.append("")
        body.append(paint("alabaster", f"Pressione / para consultar o acervo via {tui.active_label}."))
        return render_panel_lines("Fontes Carregadas", body, width, accent=accent, count="(0)", height=height)

    mode_label = tui.current_retrieval_mode or "híbrido"
    body.append(paint("muted", f"Trechos recuperados ({mode_label}) para: \"{tui.last_question}\""))
    body.append("")

    num_w = 3
    score_w = 8
    bar_w = 10 if inner_w >= 58 else 0
    tag_w = 4
    gaps = 2 + 1 + (2 if bar_w else 0) + 2 + 2
    file_w = max(14, inner_w - num_w - score_w - bar_w - tag_w - gaps)

    hdr = (
        "  "
        + pad_left(paint("muted", "#", bold=True), num_w)
        + " "
        + pad_right(paint("muted", "Arquivo / Documento", bold=True), file_w)
    )
    if bar_w:
        hdr += "  " + pad_right(paint("muted", "Afinidade", bold=True), bar_w)
    hdr += (
        "  "
        + pad_left(paint("muted", "Score", bold=True), score_w)
        + "  "
        + pad_left(paint("muted", "Tipo", bold=True), tag_w)
    )
    body.append(pad_right(hdr, inner_w))

    tui.source_cursor = max(0, min(tui.source_cursor, len(sources) - 1))
    list_rows = max(1, min(len(sources), max(3, inner_h - 10)))
    if tui.source_cursor < tui.source_scroll:
        tui.source_scroll = tui.source_cursor
    elif tui.source_cursor >= tui.source_scroll + list_rows:
        tui.source_scroll = tui.source_cursor - list_rows + 1

    for idx_off, src in enumerate(sources[tui.source_scroll:tui.source_scroll + list_rows]):
        abs_idx = tui.source_scroll + idx_off
        is_sel = abs_idx == tui.source_cursor and panel_focused
        ptr = paint("crimson", ICON["pointer"], bold=True) + " " if is_sel else "  "
        num_s = pad_left(paint("gold_bright" if is_sel else "muted", str(abs_idx + 1)), num_w)
        cat = classify_path(src["file"])
        badge_tag, badge_col = SOURCE_BADGE.get(cat, ("DOC", "gold"))
        f_col = "gold_bright" if is_sel else "white"
        f_str = pad_right(paint(f_col, src["file"], bold=is_sel), file_w)
        row = f"{ptr}{num_s} {f_str}"
        score_val = float(src.get("score", 0.0))
        if bar_w:
            filled = max(1, min(bar_w, int(round(score_val * bar_w))))
            bar_str = paint("gold_bright" if is_sel else "gold", "█" * filled) + paint("rule", "░" * (bar_w - filled))
            row += f"  {bar_str}"
        sc_str = pad_left(paint("good" if score_val >= 0.65 else "alabaster", f"{score_val:.4f}", bold=is_sel), score_w)
        tg_str = pad_left(paint(badge_col, badge_tag, bold=is_sel), tag_w)
        row += f"  {sc_str}  {tg_str}"
        body.append(pad_right(row, inner_w))

    if len(body) < inner_h - 3:
        body.append("")
        sel_src = sources[tui.source_cursor]
        body.append(
            rule_line(
                inner_w,
                "rule",
                emblem=paint("gold", f"Trecho #{tui.source_cursor + 1} · {sel_src['file'].split('/')[-1]}"),
            )
        )
        rem = max(1, inner_h - len(body))
        body.extend(wrap_rich_text(sel_src.get("excerpt", ""), inner_w)[:rem])

    return render_panel_lines("Fontes Carregadas", body, width, accent=accent, count=f"({len(sources)})", height=height)


def render_history_panel(tui, width: int, height: int) -> list[str]:
    panel_focused = tui.region == "content" and tui.mode == "list"
    accent = "gold" if panel_focused else "rule"
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)
    body: list[str] = []

    if not tui.history:
        body.append(paint("muted", "Ainda não há consultas registradas nesta sessão."))
        return render_panel_lines("Histórico de Consultas", body, width, accent=accent, count="(0)", height=height)

    body.append(paint("muted", "Selecione uma consulta anterior e pressione Enter para restaurá-la"))
    body.append("")
    tui.history_cursor = max(0, min(tui.history_cursor, len(tui.history) - 1))
    for idx, entry in enumerate(tui.history[: max(1, inner_h - 3)]):
        is_sel = idx == tui.history_cursor and panel_focused
        ptr = paint("crimson", ICON["pointer"], bold=True) + " " if is_sel else "  "
        q_col = "gold_bright" if is_sel else "white"
        meta = f"{entry['time']} · {len(entry['sources'])} fontes"
        q_w = max(12, inner_w - len(meta) - 8)
        row = (
            f"{ptr}{pad_left(paint('muted', str(idx + 1)), 2)} "
            + pad_right(paint(q_col, entry["question"], bold=is_sel), q_w)
            + "  "
            + paint("gold" if is_sel else "muted", meta)
        )
        body.append(pad_right(row, inner_w))

    return render_panel_lines("Histórico de Consultas", body, width, accent=accent, count=f"({len(tui.history)})", height=height)


def render_provider_panel(tui, width: int, height: int) -> list[str]:
    panel_focused = tui.region == "content" and tui.mode in {"list", "apikey"}
    accent = "gold" if panel_focused else "rule"
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)
    body = [paint("muted", "Selecione o provedor (Enter ativa · tecla c insere/edita a chave em .env):"), ""]
    entries = list(PROVIDERS.items())
    tui.provider_cursor = max(0, min(tui.provider_cursor, len(entries) - 1))

    reserve_bottom = 3 if tui.mode == "apikey" else 2
    for idx, (pid, spec) in enumerate(entries[: max(1, inner_h - reserve_bottom - 2)]):
        is_sel = idx == tui.provider_cursor and panel_focused
        is_active = pid == tui.active_provider
        configured = is_provider_configured(pid)
        ptr = paint("crimson", ICON["pointer"], bold=True) + " " if is_sel else "  "
        active_mark = paint("good", f"{ICON['done']} ", bold=True) if is_active else "  "
        name_col = "gold_bright" if is_sel else ("white" if is_active else "alabaster")
        model_shown = tui.active_model if is_active else (os.getenv(spec["model_env"], "").strip() or spec["default_model"])
        if configured:
            key_badge = paint("good", "Pronto" if spec.get("key_optional") else "Chave OK", bold=is_sel)
        elif spec.get("key_optional"):
            key_badge = paint("alabaster" if is_sel else "muted", "Local (Enter ativa)")
        else:
            key_badge = paint("crimson" if is_sel else "muted", f"Falta {spec['key_env']} (tecle c)")
        prov_title = f"{pid} · {spec['label']}"
        left_part = f"{ptr}{active_mark}{pad_right(paint(name_col, prov_title, bold=(is_sel or is_active)), 34)}"
        mid_part = pad_right(paint("gold" if is_active else "muted", model_shown), max(12, inner_w - 58))
        body.append(pad_right(f"{left_part}  {mid_part}  {key_badge}", inner_w))

    while len(body) < inner_h - reserve_bottom:
        body.append("")
    body.append(rule_line(inner_w, "rule"))
    if tui.mode == "apikey":
        t_prov = tui.key_target_provider or entries[tui.provider_cursor][0]
        t_spec = PROVIDERS.get(t_prov, PROVIDERS["custom"])
        masked_preview = (
            (tui.key_buf[:4] + "•" * max(0, len(tui.key_buf) - 8) + tui.key_buf[-4:])
            if len(tui.key_buf) > 8
            else ("•" * len(tui.key_buf))
        )
        cur_cell = paint("ivory_bg", paint("ink", " ", bold=True))
        body.append(
            pad_right(
                paint("crimson", f"Inserir {t_spec['key_env']}: ", bold=True) + paint("white", masked_preview) + cur_cell,
                inner_w,
            )
        )
        body.append(
            pad_right(
                paint("muted", "Cole ou digite sua chave · ")
                + paint("gold_bright", "Enter", bold=True)
                + paint("white", " salvar em .env")
                + paint("muted", " · ")
                + paint("crimson", "Esc", bold=True)
                + paint("muted", " cancelar"),
                inner_w,
            )
        )
    else:
        body.append(
            pad_right(
                paint("gold_bright", "Enter", bold=True)
                + paint("white", " ativar / inserir chave")
                + paint("muted", f"  {ICON['dot']}  ")
                + paint("gold_bright", "c", bold=True)
                + paint("white", " configurar chave")
                + paint("muted", f"  {ICON['dot']}  ")
                + paint("gold_bright", "/chave <prov> <key>", bold=True)
                + paint("muted", f"  {ICON['dot']}  ")
                + paint("alabaster", f"Ativo: {tui.active_provider.upper()}"),
                inner_w,
            )
        )
    return render_panel_lines("Provedores de IA & Modelos", body, width, accent=accent, count=f"({len(entries)})", height=height)


def render_detail_panel(tui, width: int, height: int) -> list[str]:
    target = tui.detail_target or {}
    inner_w = max(20, width - 4)
    inner_h = max(4, height - 2)
    title = target.get("title", "Documento")
    badge_tag, badge_col = SOURCE_BADGE.get(target.get("category", "compendio"), ("DOC", "gold"))

    hdr_left = paint("white", title, bold=True)
    hdr_right = paint(badge_col, badge_tag, bold=True)
    left_w = max(10, inner_w - visible_len(hdr_right) - 2)
    header_row = pad_right(hdr_left, left_w) + "  " + hdr_right
    meta_str = (
        paint("muted", "Arquivo: ")
        + paint("alabaster", target.get("path", ""))
        + paint("muted", f"   {ICON['dot']}   Escopo: ")
        + paint("gold", target.get("scope", ""))
    )

    body = [header_row, pad_right(meta_str, inner_w), rule_line(inner_w, "rule", emblem=paint("gold", ICON["cross"]))]
    rich_lines = wrap_rich_text(target.get("body", ""), inner_w)
    avail = max(1, inner_h - len(body) - 2)
    max_scroll = max(0, len(rich_lines) - avail)
    tui.detail_scroll = max(0, min(tui.detail_scroll, max_scroll))
    body.extend(rich_lines[tui.detail_scroll:tui.detail_scroll + avail])
    while len(body) < inner_h - 2:
        body.append("")

    body.append(rule_line(inner_w, "rule"))
    actions = (
        paint("gold_bright", "↑↓/PgUp/PgDn", bold=True)
        + paint("white", " rolar")
        + paint("muted", f"  {ICON['dot']}  ")
        + paint("gold_bright", "/", bold=True)
        + paint("white", " consultar sobre este tema")
        + paint("muted", f"  {ICON['dot']}  ")
        + paint("crimson", "esc", bold=True)
        + paint("muted", " voltar")
    )
    body.append(pad_right(actions, inner_w))
    return render_panel_lines("Leitura Documental", body, width, accent="gold_bright", height=height)


def render_help_overlay(tui, width: int, _height: int) -> list[str]:
    card_w = min(width, 94)
    inner_w = card_w - 4
    col_w = (inner_w - 4) // 2

    left_group = [
        paint("gold_bright", "Navegação Geral", bold=True),
        pad_right(paint("gold", "↑↓ / j k   ") + paint("alabaster", "Mover cursor / rolar texto"), col_w),
        pad_right(paint("gold", "←→ / h l   ") + paint("alabaster", "Alternar menu e painel"), col_w),
        pad_right(paint("gold", "Tab        ") + paint("alabaster", "Trocar foco (Menu ⇄ Painel)"), col_w),
        pad_right(paint("gold", "Enter      ") + paint("alabaster", "Abrir documento ou ativar IA"), col_w),
        pad_right(paint("gold", "Esc        ") + paint("alabaster", "Voltar / Tela inicial"), col_w),
        "",
        paint("gold_bright", "Pesquisa & Provedores IA", bold=True),
        pad_right(paint("crimson", "/ ou c     ") + paint("alabaster", "Focar barra de consulta"), col_w),
        pad_right(paint("crimson", "m          ") + paint("alabaster", "Escolher Provedor / Modelo IA"), col_w),
        pad_right(paint("crimson", "f          ") + paint("alabaster", "Filtrar lista ou ver Fontes"), col_w),
        pad_right(paint("gold", "[S#] / 1-9 ") + paint("alabaster", "Abrir citação dividida (rolável)"), col_w),
    ]
    right_group = [
        paint("gold_bright", "Vistas Rápidas", bold=True),
        pad_right(paint("gold", "1          ") + paint("alabaster", "Acervo Completo (96 docs)"), col_w),
        pad_right(paint("gold", "2          ") + paint("alabaster", "Compêndio (Caps. I–XII)"), col_w),
        pad_right(paint("gold", "3          ") + paint("alabaster", "Magistério Pontifício (18)"), col_w),
        pad_right(paint("gold", "4          ") + paint("alabaster", "Notas Bibliográficas (1232)"), col_w),
        pad_right(paint("gold", "r          ") + paint("alabaster", "Ver Resposta Fundamentada"), col_w),
        "",
        paint("gold_bright", "Comandos & Sessão", bold=True),
        pad_right(paint("gold", "/provedor  ") + paint("alabaster", "gemini|openai|claude|kimi|deepseek…"), col_w),
        pad_right(paint("crimson", "?          ") + paint("alabaster", "Abrir / fechar este cartão"), col_w),
        pad_right(paint("crimson", "q / /sair  ") + paint("alabaster", "Encerrar o Sal Terrae"), col_w),
    ]

    body = [paint("crimson", "ATALHOS DE TECLADO · SAL TERRAE", bold=True), rule_line(inner_w, "rule", emblem=paint("gold", ICON["cross"]))]
    for l_row, r_row in zip(left_group, right_group):
        body.append(pad_right(l_row, col_w) + "    " + pad_right(r_row, col_w))
    body.append("")
    body.append(rule_line(inner_w, "rule"))
    body.append(paint("muted", f"API local: http://{tui.host}:{tui.port}/v1/query  {ICON['dot']}  Pressione ? ou Esc para fechar"))
    return render_panel_lines("Ajuda & Arquitetura", body, card_w, accent="crimson")


def render_footer(tui, width: int) -> str:
    if tui.source_split_id:
        return pad_right(
            paint("gold_bright", "↑↓/PgUp/PgDn", bold=True)
            + paint("muted", " rolar trecho   ")
            + paint("gold_bright", "←→ / [ ]", bold=True)
            + paint("muted", " outra fonte   ")
            + paint("gold_bright", "Esc", bold=True)
            + paint("muted", " voltar à resposta   ")
            + paint("gold_bright", "q", bold=True)
            + paint("muted", " sair"),
            width,
        )
    prov_short = tui.active_provider.upper()
    if tui.mode == "search":
        pairs = [("↵", f"consultar {prov_short}"), ("↓", "explorar painel"), ("esc", "cancelar edição")]
    elif tui.mode == "filter":
        pairs = [("↵", "aplicar filtro"), ("esc", "limpar filtro")]
    elif tui.mode == "detail":
        pairs = [("↑↓", "rolar leitura"), ("PgUp/PgDn", "página"), ("/", "nova consulta"), ("esc", "voltar"), ("?", "ajuda")]
    elif tui.region == "sidebar":
        pairs = [("↑↓", "seção"), ("↵/→", "entrar"), ("/", "consultar"), ("?", "ajuda"), ("esc", "capa"), ("q", "sair")]
    elif tui.section == "resposta":
        pairs = [("↑↓", "rolar resposta"), ("/", "nova consulta"), ("f", "ver fontes"), ("←/⇥", "menu"), ("?", "ajuda"), ("q", "sair")]
    else:
        pairs = [("↑↓←→", "navegar"), ("↵", "ler documento"), ("/", f"consultar {prov_short}"), ("f", "filtrar"), ("r", "resposta"), ("m", "provedor"), ("?", "ajuda"), ("q", "sair")]

    parts = []
    for idx, (k, lbl) in enumerate(pairs):
        if idx > 0:
            parts.append(paint("muted", "   "))
        parts.append(paint("gold_bright", k, bold=True) + paint("muted", f" {lbl}"))
    return pad_right("".join(parts), width)


def render_browser(tui, cols: int, rows: int) -> list[str]:
    pad_x = 1
    usable_w = max(46, cols - (pad_x * 2))
    margin = " " * pad_x
    out: list[str] = []

    compact_header = render_compact_header_logo()
    right_status_0 = paint(tui.notice_kind, tui.notice, bold=(tui.notice_kind != "muted"))
    right_status_1 = paint("muted", f"{tui.chunks_count} blocos · {tui.active_provider.upper()} ({tui.active_model})")
    right_status_2 = paint("gold_shade", f"http://{tui.host}:{tui.port}")
    right_lines = [right_status_0, right_status_1, right_status_2]

    if rows >= 20:
        for idx, h_line in enumerate(compact_header):
            r_info = right_lines[idx] if idx < len(right_lines) else ""
            l_vis = visible_len(h_line)
            avail_r = max(0, usable_w - l_vis - 2)
            r_padded = pad_left(r_info, avail_r) if avail_r >= 14 else ""
            out.append(margin + pad_right(h_line + ("  " + r_padded if r_padded else ""), usable_w))
        out.append(margin + rule_line(usable_w, "rule", emblem=paint("gold", ICON["cross"])))
    else:
        hdr = paint("crimson", f"{ICON['cross']} ", bold=True) + paint("gold_bright", "SAL TERRAE", bold=True)
        avail_r = max(0, usable_w - visible_len(hdr) - 2)
        out.append(margin + pad_right(hdr + "  " + pad_left(right_status_0, avail_r), usable_w))

    body_h = max(6, rows - len(out) - 1)
    if tui.show_help:
        help_lines = render_help_overlay(tui, usable_w, body_h)
        out.append("")
        for hl in help_lines[: max(1, body_h - 1)]:
            out.append(margin + pad_right(hl, usable_w))
        while len(out) < rows - 1:
            out.append("")
        out.append(margin + render_footer(tui, usable_w))
        return out[:rows]

    sidebar_lines = render_sidebar(tui, body_h)
    content_w = max(28, usable_w - RAIL_WIDTH - 2)
    search_lines = render_search_box(tui, content_w, editing=(tui.mode == "search"))
    panel_h = max(5, body_h - len(search_lines))

    if tui.mode == "detail" and tui.detail_target:
        main_panel = render_detail_panel(tui, content_w, panel_h)
    elif tui.source_split_id:
        main_panel = render_source_split(tui, content_w, panel_h)
    elif tui.section == "resposta":
        main_panel = render_answer_panel(tui, content_w, panel_h)
    elif tui.section == "fontes":
        main_panel = render_sources_panel(tui, content_w, panel_h)
    elif tui.section == "historico":
        main_panel = render_history_panel(tui, content_w, panel_h)
    elif tui.section == "provedor":
        main_panel = render_provider_panel(tui, content_w, panel_h)
    else:
        main_panel = render_catalog_panel(tui, content_w, panel_h)

    right_col = search_lines + main_panel
    while len(right_col) < body_h:
        right_col.append(" " * content_w)

    for s_line, c_line in zip(sidebar_lines[:body_h], right_col[:body_h]):
        out.append(margin + s_line + "  " + pad_right(c_line, content_w))

    out.append(margin + render_footer(tui, usable_w))
    return out[:rows]
