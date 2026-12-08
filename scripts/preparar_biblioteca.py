from html.parser import HTMLParser
from pathlib import Path
import json
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "referencias/fontes-oficiais/compendio.html"
OUT = ROOT / "notas-tematicas"

CHAPTERS = [
    ("01-introducao.md", "Introdução — humanismo integral e solidário", None),
    ("02-designio-de-deus.md", "Capítulo I — o desígnio de amor de Deus", "CAPÍTULO I"),
    ("03-missao-da-igreja.md", "Capítulo II — missão da Igreja e doutrina social", "CAPÍTULO II"),
    ("04-pessoa-e-direitos.md", "Capítulo III — a pessoa e seus direitos", "CAPÍTULO III"),
    ("05-principios-sociais.md", "Capítulo IV — princípios da doutrina social", "CAPÍTULO IV"),
    ("06-familia.md", "Capítulo V — família", "CAPÍTULO V"),
    ("07-trabalho.md", "Capítulo VI — trabalho humano", "CAPÍTULO VI"),
    ("08-vida-economica.md", "Capítulo VII — vida econômica", "CAPÍTULO VII"),
    ("09-comunidade-politica.md", "Capítulo VIII — comunidade política", "CAPÍTULO VIII"),
    ("10-comunidade-internacional.md", "Capítulo IX — comunidade internacional", "CAPÍTULO IX"),
    ("11-ambiente.md", "Capítulo X — ambiente", "CAPÍTULO X"),
    ("12-paz.md", "Capítulo XI — paz", "CAPÍTULO XI"),
    ("13-acao-eclesial.md", "Capítulo XII — ação eclesial", "CAPÍTULO XII"),
    ("14-conclusao.md", "Conclusão — civilização do amor", "CONCLUSÃO"),
]
OFFICIAL_SOURCES = {
    "rerum-novarum": ("Rerum novarum (1891)", "https://www.vatican.va/content/leo-xiii/pt/encyclicals/documents/hf_l-xiii_enc_15051891_rerum-novarum.html"),
    "quadragesimo-anno": ("Quadragesimo anno (1931)", "https://www.vatican.va/content/pius-xi/pt/encyclicals/documents/hf_p-xi_enc_19310515_quadragesimo-anno.html"),
    "mater-et-magistra": ("Mater et magistra (1961)", "https://www.vatican.va/content/john-xxiii/pt/encyclicals/documents/hf_j-xxiii_enc_15051961_mater.html"),
    "pacem-in-terris": ("Pacem in terris (1963)", "https://www.vatican.va/content/john-xxiii/pt/encyclicals/documents/hf_j-xxiii_enc_11041963_pacem.html"),
    "populorum-progressio": ("Populorum progressio (1967)", "https://www.vatican.va/content/paul-vi/pt/encyclicals/documents/hf_p-vi_enc_26031967_populorum.html"),
    "octogesima-adveniens": ("Octogesima adveniens (1971)", "https://www.vatican.va/content/paul-vi/pt/apost_letters/documents/hf_p-vi_apl_19710514_octogesima-adveniens.html"),
    "laborem-exercens": ("Laborem exercens (1981)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_14091981_laborem-exercens.html"),
    "sollicitudo-rei-socialis": ("Sollicitudo rei socialis (1987)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_30121987_sollicitudo-rei-socialis.html"),
    "centesimus-annus": ("Centesimus annus (1991)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_01051991_centesimus-annus.html"),
    "gaudium-et-spes": ("Gaudium et spes (1965)", "https://www.vatican.va/archive/hist_councils/ii_vatican_council/documents/vat-ii_const_19651207_gaudium-et-spes_po.html"),
    "lumen-gentium": ("Lumen gentium (1964)", "https://www.vatican.va/archive/hist_councils/ii_vatican_council/documents/vat-ii_const_19641121_lumen-gentium_po.html"),
    "evangelium-vitae": ("Evangelium vitae (1995)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_25031995_evangelium-vitae.html"),
    "veritatis-splendor": ("Veritatis splendor (1993)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_06081993_veritatis-splendor.html"),
    "redemptor-hominis": ("Redemptor hominis (1979)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_04031979_redemptor-hominis.html"),
    "dives-in-misericordia": ("Dives in misericordia (1980)", "https://www.vatican.va/content/john-paul-ii/pt/encyclicals/documents/hf_jp-ii_enc_30111980_dives-in-misericordia.html"),
    "evangelii-nuntiandi": ("Evangelii nuntiandi (1975)", "https://www.vatican.va/content/paul-vi/pt/apost_exhortations/documents/hf_p-vi_exh_19751208_evangelii-nuntiandi.html"),
    "familiaris-consortio": ("Familiaris consortio (1981)", "https://www.vatican.va/content/john-paul-ii/pt/apost_exhortations/documents/hf_jp-ii_exh_19811122_familiaris-consortio.html"),
    "novo-millennio-ineunte": ("Novo millennio ineunte (2001)", "https://www.vatican.va/content/john-paul-ii/pt/apost_letters/2001/documents/hf_jp-ii_apl_20010106_novo-millennio-ineunte.html"),
}


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_content = False
        self.main_content = False
        self.depth = 0
        self.buf = []
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_content = True
            self.main_content = True
        if tag == "div" and dict(attrs).get("id") == "corpo":
            self.in_content = True
        if self.in_content and tag == "p":
            self.depth += 1
            self.buf = []
        if self.in_content and tag == "br" and self.depth:
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag == "main" and self.main_content:
            self.in_content = False
        if self.in_content and tag == "p" and self.depth:
            value = " ".join("".join(self.buf).split())
            if value:
                self.items.append(value)
            self.depth -= 1

    def handle_data(self, data):
        if self.in_content and self.depth:
            self.buf.append(data)


def split_body(items):
    start = next(i for i, s in enumerate(items) if re.match(r"^1\s+A Igreja, povo peregrino", s))
    end = next(i for i in range(start + 1, len(items)) if items[i].startswith("© Copyright"))
    body = items[start:end]
    markers = []
    for i, item in enumerate(body):
        match = re.match(r"^(CAPÍTULO (?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)|CONCLUSÃO)(?:\s|$)", item)
        if match:
            markers.append((i, match.group(1)))
    intro_end = markers[0][0] if markers and markers[0][1] == "CAPÍTULO I" else len(body)
    result = [(CHAPTERS[0], body[:intro_end])]
    for j, (position, marker) in enumerate(markers):
        k = next((n for n, (_, _, tag) in enumerate(CHAPTERS) if tag == marker), None)
        if k is None:
            continue
        next_position = markers[j + 1][0] if j + 1 < len(markers) else len(body)
        result.append((CHAPTERS[k], body[position:next_position]))
    return result, []


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    official_dir = OUT / "fontes-oficiais"
    official_dir.mkdir(exist_ok=True)
    for stem, (title, url) in OFFICIAL_SOURCES.items():
        source_path = ROOT / f"referencias/fontes-oficiais/{stem}.html"
        raw = source_path.read_bytes()
        charset = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", raw[:2000], re.I)
        encoding = charset.group(1).decode("ascii", "ignore") if charset else "utf-8"
        parser = Paragraphs()
        parser.feed(raw.decode(encoding, errors="replace"))
        body = [item for item in parser.items if len(item) > 25]
        if body:
            (official_dir / f"{stem}.md").write_text(
                f"---\ntitle: {title}\nsource: {url}\n---\n\n# {title}\n\n"
                f"Fonte: [texto oficial da Santa Sé]({url}).\n\n"
                + "\n\n".join(body) + "\n", encoding="utf-8"
            )
    parser = Paragraphs()
    parser.feed(SOURCE.read_text(encoding="latin1"))
    sections, _ = split_body(parser.items)
    for (filename, title, _), paragraphs in sections:
        if not paragraphs:
            continue
        numbers = [int(m.group(1)) for p in paragraphs if (m := re.match(r"^(\d+)[.\s]", p))]
        range_text = f" §§ {min(numbers)}–{max(numbers)}" if numbers else ""
        content = "\n\n".join(paragraphs)
        (OUT / filename).write_text(
            f"---\ntitle: {title}\nsource: Pontifício Conselho Justiça e Paz, Compêndio (2004)\nparagraphs: {range_text.strip()}\n---\n\n"
            f"# {title}\n\nFonte: [texto integral oficial](../referencias/fontes-oficiais/compendio.html). "
            "Os números entre colchetes remetem às notas do Compêndio.\n\n" + content + "\n",
            encoding="utf-8",
        )
    refdir = OUT / "referencias"
    refdir.mkdir(exist_ok=True)
    for old in refdir.glob("notas-*.md"):
        old.unlink()
    pdf_path = ROOT / "doc_original/compendio-doutrina-social-da-igreja-2004.pdf"
    if not pdf_path.exists():
        pdf_path = ROOT / "compendio-doutrina-social-da-igreja-2004.pdf"
    if not shutil.which("pdftotext"):
        raise RuntimeError(
            "Binário 'pdftotext' não encontrado. Instale o pacote 'poppler-utils' "
            "(Linux), 'poppler' (macOS/Homebrew) ou Poppler para Windows."
        )
    pdf_text = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        check=True, capture_output=True, text=True,
    ).stdout
    lines = pdf_text.splitlines()
    note_start = next(i for i, line in enumerate(lines) if re.match(r"^\[1\]", line.strip()))
    entries = []
    current = []
    for line in lines[note_start:]:
        line = " ".join(line.replace("\f", " ").split())
        stop_after = "© Copyright" in line
        line = line.split("© Copyright", 1)[0].strip()
        line = re.sub(r"<{2,}\s*\d+", "", line)
        line = re.sub(r">{2,}", "", line)
        if not line:
            if stop_after:
                break
            continue
        match = re.match(r"^\[(\d+)\]", line)
        if match and int(match.group(1)) <= 1232:
            if current:
                entries.append(" ".join(current))
            current = [line]
        elif current:
            current.append(line)
        if stop_after:
            break
    if current:
        entries.append(" ".join(current))
    entries = [
        re.sub(r"\s+", " ", re.sub(r"<{2,}\s*\d+(?:\s*>{1,})?", "", entry)).strip()
        for entry in entries
    ]
    for offset in range(0, len(entries), 50):
        group = entries[offset:offset + 50]
        first_num = re.match(r"^\[(\d+)\]", group[0]).group(1)
        last_num = re.match(r"^\[(\d+)\]", group[-1]).group(1)
        name = f"notas-{int(first_num):04d}-{int(last_num):04d}.md"
        text = "\n\n".join(group)
        (refdir / name).write_text(
            f"# Referências citadas no Compêndio — notas {first_num}–{last_num}\n\n"
            "Transcrição das referências de rodapé da edição oficial; pontuação e quebras foram normalizadas.\n\n"
            + text + "\n", encoding="utf-8"
        )
    note_map = {
        int(match.group(1)): entry
        for entry in entries
        if (match := re.match(r"^\[(\d+)\]", entry))
    }
    themed = refdir / "por-tema"
    themed.mkdir(exist_ok=True)
    for old in themed.glob("tema-*.md"):
        old.unlink()
    for (filename, title, _), paragraphs in sections:
        used_ids = sorted({
            int(n) for paragraph in paragraphs
            for n in re.findall(r"\[(\d+)\]", paragraph)
            if int(n) in note_map
        })
        stem = Path(filename).stem
        for offset in range(0, len(used_ids), 40):
            ids = used_ids[offset:offset + 40]
            citation_text = "\n\n".join(note_map[n] for n in ids)
            name = f"tema-{stem}-{ids[0]:04d}-{ids[-1]:04d}.md"
            (themed / name).write_text(
                f"# Referências citadas — {title}\n\n"
                f"Agrupadas pelo capítulo em que aparecem; os números entre colchetes são as notas originais do Compêndio.\n\n"
                f"{citation_text}\n", encoding="utf-8"
            )
    manifest = json.loads((ROOT / "referencias/estudos-abertos/manifest.json").read_text(encoding="utf-8"))
    summaries = {
        "https://doi.org/10.1007/s11625-019-00691-y": (
            "Examina como o bem comum na doutrina social católica e a ecologia integral podem contribuir para valores e práticas em transições de sustentabilidade. "
            "Relaciona esse quadro a gestão comunitária de bens comuns e a princípios de desenho associados a Elinor Ostrom. (Resumo do artigo, pp. 1343–1354.)"
        ),
        "https://doi.org/10.55221/2693-2229.2519": (
            "Compara os critérios para avaliar guerra e uso da força no Compêndio católico e no documento social da Igreja Ortodoxa Russa, com atenção ao contexto da guerra contra a Ucrânia. "
            "A autora destaca diferenças na avaliação moral dos combatentes e no papel das organizações internacionais. (Resumo do artigo, p. 12 e seguintes.)"
        ),
        "https://doi.org/10.5507/sth.2019.014": (
            "Estuda o desenvolvimento da dimensão ambiental da doutrina social católica nos pontificados de João Paulo II, Bento XVI e Francisco. "
            "O texto enquadra a ecologia humana e a responsabilidade pela criação numa tradição que inclui o Compêndio de 2004. (Introdução do artigo.)"
        ),
    }
    study_notes = []
    for ref in manifest:
        authors = ", ".join(ref.get("authors", [])) or "Autoria não informada pelo índice"
        summary = summaries.get(ref.get("doi"), "Resumo crítico ainda não preparado; consulte o PDF local antes de usar este estudo como evidência.")
        study_notes.append(
            f"## {ref['title']}\n\n{authors} ({ref.get('year', 's.d.')}). {ref.get('venue') or ''}.\n\n"
            f"Arquivo local: `../../{ref['file']}`. DOI: {ref.get('doi') or 'não informado'}.\n\n"
            f"Síntese: {summary}\n"
        )
    if study_notes:
        (refdir / "estudos-relacionados.md").write_text(
            "# Estudos acadêmicos relacionados\n\nMetadados e resumos recuperados via OpenAlex no fluxo bibliográfico documentado pelo ARIS. "
            "O texto integral está nos PDFs locais; não substitua este resumo pela leitura do artigo.\n\n"
            + "\n".join(study_notes), encoding="utf-8"
        )
    print(f"{len(sections)} arquivos temáticos; {len(entries)} referências de rodapé; {len(manifest)} PDFs acadêmicos.")


if __name__ == "__main__":
    main()
