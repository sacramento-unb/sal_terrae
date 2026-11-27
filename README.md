# Sal Terrae

Biblioteca de pesquisa e consulta fundamentada no *Compêndio da Doutrina Social da Igreja*, com interface de terminal interativa (TUI) e API HTTP local.

Zero dependências externas: requer apenas **Python 3.10+** (biblioteca padrão) e uma chave da API Gemini ([Google AI Studio](https://aistudio.google.com/apikey)). Funciona nativamente em **Linux**, **macOS** e **Windows**.

---

## Início Rápido (Mínimo de Etapas)

Na primeira execução, se você ainda não tiver criado o arquivo `.env` nem gerado o índice vetorial, o próprio **Sal Terrae** solicitará sua `GEMINI_API_KEY`, salvará o `.env` localmente e construirá o índice automaticamente antes de abrir a interface.

### 1. Clonar o repositório

```bash
git clone <URL_DO_REPOSITORIO> sal_terrae
cd sal_terrae
```

### 2. Executar no seu sistema operacional

#### Linux
```bash
./sal_terrae
```
*(Opcional — instalar comando global `sal_terrae` no seu usuário)*:
```bash
mkdir -p ~/.local/bin && ln -sf "$PWD/sal_terrae" ~/.local/bin/sal_terrae
```

#### macOS
Pelo terminal:
```bash
./sal_terrae
```
Ou pelo **Finder**: dê duplo-clique no arquivo [`sal_terrae.command`](sal_terrae.command).
*(Opcional — instalar comando global)*:
```bash
mkdir -p ~/.local/bin && ln -sf "$PWD/sal_terrae" ~/.local/bin/sal_terrae
```

#### Windows (PowerShell, Terminal ou Explorador de Arquivos)
No **PowerShell**:
```powershell
.\sal_terrae.ps1
```
No **Prompt de Comando (CMD)** ou por **duplo-clique no Windows Explorer**:
```cmd
sal_terrae.bat
```

> **Dica:** Você também pode abrir o sistema sem chave de API (pressionando `Enter` em branco no prompt inicial) para navegar e ler offline todos os 96 documentos do acervo na TUI.

---

## Configuração Manual (Opcional)

Se preferir configurar a chave antes de iniciar ou personalizar os modelos:

1. Copie o arquivo de exemplo `.env.example` para `.env`:
   - **Linux / macOS:** `cp .env.example .env`
   - **Windows (PowerShell):** `Copy-Item .env.example .env`
   - **Windows (CMD):** `copy .env.example .env`
2. Edite `.env` e informe sua `GEMINI_API_KEY`:
   ```env
   GEMINI_API_KEY=sua_chave_aqui
   GEMINI_MODEL=gemini-3.8-flash
   GEMINI_EMBED_MODEL=gemini-embedding-001
   ```
3. Comandos diretos disponíveis em todos os sistemas (`./sal_terrae`, `sal_terrae.bat` ou `python app/consulta.py`):
   - `--index` : Gera ou atualiza manualmente a base vetorial (`indice/vetores.json`).
   - `--api` : Inicia apenas o servidor HTTP local (`127.0.0.1:8765`) sem abrir a TUI.
   - `--host` / `--port` : Altera o endereço ou porta da API local.

---

## Como Usar a Interface Interativa (TUI)

A TUI segue uma organização visual inspirada em `baairon/torlink` com estética arquitetônica do Vaticano (branco travertino, dourado papal, prata e carmesim pontifício), trazendo o emblema heráldico da Santa Sé e o wordmark em gradiente dourado:

- **Splash Screen centralizada**: emblema da Santa Sé, wordmark `SAL TERRAE`, barra de consulta em foco (`╭─ Consulta ───╮`) e dicas rápidas (`↵ consultar · ⇥ explorar acervo · ? atalhos · ^c sair`).
- **Workspace em duas colunas**: cabeçalho compacto, régua ornamental (`─── ✠ ───`), barra lateral de navegação com indicador `▌` (`Acervo`, `Compêndio`, `Magistério`, `Notas`, `Estudos`, `Resposta`, `Fontes`, `Histórico`), barra de consulta persistente e painel principal com leitor documental completo.
- **Atalhos principais**:
  - `↑↓←→` ou `hjkl` : Navegam pelas listas, seções e textos.
  - `Tab` : Alterna foco entre menu lateral e painel principal.
  - `/` ou `c` : Foca a barra de consulta Gemini de qualquer tela.
  - `f` : Filtra documentos do catálogo ou exibe as fontes recuperadas com barras de afinidade.
  - `1`–`4` e `r` : Atalhos rápidos para `Acervo Completo`, `Compêndio`, `Magistério`, `Notas` e `Resposta`.
  - `?` : Abre o cartão de ajuda em duas colunas.
  - `/limpar` : Retorna à capa (Splash Screen).
  - `q`, `Ctrl+C` ou `/sair` : Encerra o sistema.
- **Citações interativas (`[S1]`, `[S2]`, …)**: clique numa citação com o mouse (ou pressione `1`–`9` na tela de resposta) para abrir **lado a lado** o trecho original recuperado e o parágrafo da resposta ligado a ele. `Esc` retorna; `↑↓` percorrem as fontes.

---

## API Local

Ao abrir a TUI (ou executando com `--api`), o serviço HTTP local responde em `http://127.0.0.1:8765`:

- `GET /health` — Status do serviço, modelos ativos e contagem de blocos indexados.
- `POST /v1/query` — Recebe `{"question": "...", "top_k": 7}` e retorna a resposta fundamentada com citações Markdown (`[S1](salterrae://source/S1)`), arquivos-fonte, similaridade cosseno e trechos utilizados.
- `POST /v1/reindex` — Recalcula os vetores a partir dos arquivos Markdown em `notas-tematicas/`.

Exemplo de chamada via `curl`:
```bash
curl -s http://127.0.0.1:8765/v1/query \
  -H "Content-Type: application/json" \
  -d '{"question": "O que ensina o Compêndio sobre o princípio da subsidiariedade?"}'
```

O harness está embutido em [`app/consulta.py`](app/consulta.py): conduz a pesquisa com prudência pastoral e clareza de um sacerdote experiente, sem alegar identidade clerical; exige respostas em português, estritamente limitadas ao material recuperado; exige referências a parágrafos e notas; e instrui o modelo a declarar quando a base não sustenta uma resposta.

---

## Estrutura do Repositório e Acervo

```text
sal_terrae/
├── sal_terrae                  # Launcher Unix (Linux e macOS)
├── sal_terrae.command          # Launcher duplo-clique para macOS (Finder)
├── sal_terrae.bat              # Launcher para Windows (CMD e Explorer)
├── sal_terrae.ps1              # Launcher para Windows PowerShell
├── pyproject.toml              # Empacotamento Python padrão (pip / pipx / uv)
├── .env.example                # Modelo de configuração de ambiente
├── app/
│   └── consulta.py             # Motor de indexação, RAG, API HTTP e TUI multiplataforma
├── doc_original/
│   └── compendio-doutrina-social-da-igreja-2004.pdf  # Edição portuguesa oficial (2004)
├── notas-tematicas/            # 96 arquivos Markdown indexáveis (Compêndio, Magistério, Notas, Estudos)
├── referencias/
│   ├── fontes-oficiais/        # HTML oficial da Santa Sé (Compêndio + 18 documentos magisteriais)
│   └── estudos-abertos/        # Artigos acadêmicos em PDF e manifest.json
├── indice/                     # Diretório do índice vetorial local (vetores.json)
└── scripts/
    └── preparar_biblioteca.py  # Gerador das notas temáticas e referências a partir do HTML/PDF
```

### Documento analisado e biblioteca de referências

- **PDF de origem ([`doc_original/compendio-doutrina-social-da-igreja-2004.pdf`](doc_original/compendio-doutrina-social-da-igreja-2004.pdf))**: edição portuguesa do Compêndio preparada pelo Pontifício Conselho Justiça e Paz (2004), com 12 capítulos em três partes, conclusão *"Por uma civilização do amor"*, 583 parágrafos e 1.232 notas numeradas.
- **[Notas temáticas](notas-tematicas/)**: geradas a partir do HTML oficial da Santa Sé e do aparato de notas do PDF, preservando números de parágrafo e nota para verificação imediata.
- **[Fontes oficiais](referencias/fontes-oficiais/README.md)**: texto do Compêndio e 18 documentos magisteriais estruturantes (*Rerum novarum*, *Quadragesimo anno*, *Mater et magistra*, *Pacem in terris*, *Gaudium et spes*, *Populorum progressio*, *Laborem exercens*, *Centesimus annus*, entre outros) em HTML e convertidos em [`notas-tematicas/fontes-oficiais/`](notas-tematicas/fontes-oficiais/).
- **[Estudos em acesso aberto](referencias/estudos-abertos/README.md)**: artigos científicos em PDF sobre ecologia integral, bem comum, guerra e doutrina social, selecionados pelo fluxo bibliográfico `/research-lit` (metodologia ARIS / OpenAlex).
- **[Notas bibliográficas](notas-tematicas/referencias/)**: 1.232 entradas do aparato de referências do Compêndio, organizadas em blocos numéricos de 50 e reagrupadas por capítulo em [`notas-tematicas/referencias/por-tema/`](notas-tematicas/referencias/por-tema/).

---

## Privacidade e Segurança

- A chave `GEMINI_API_KEY` fica exclusivamente no arquivo local `.env` (ou variável de ambiente do sistema), ignorado pelo Git em [`.gitignore`](.gitignore).
- O processo de indexação e consulta envia apenas os blocos de texto Markdown selecionados e a pergunta à API Gemini para geração de embeddings e respostas; os PDFs brutos não são transmitidos.
- O servidor HTTP escuta apenas em `127.0.0.1` (loopback local) por padrão.
