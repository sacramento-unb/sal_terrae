# Sal Terrae

Biblioteca de pesquisa e consulta fundamentada no *Compêndio da Doutrina Social da Igreja*, com interface de terminal interativa (TUI) e API HTTP local.

Zero dependências externas: requer apenas **Python 3.10+** (biblioteca padrão) e funciona nativamente em **Linux**, **macOS** e **Windows**.

Suporta múltiplos provedores de IA: **Google Gemini**, **OpenAI / OpenAPI (ChatGPT)**, **Anthropic Claude**, **Moonshot Kimi**, **DeepSeek**, **OpenRouter**, **Groq**, **Mistral**, **xAI (Grok)** e **Ollama (local/offline)**, além de qualquer endpoint compatível com OpenAPI/OpenAI.

---

## Início Rápido (Mínimo de Etapas)

Na primeira execução, se você ainda não tiver criado o arquivo `.env`, o próprio **Sal Terrae** perguntará qual provedor de IA deseja utilizar (Gemini, OpenAI, Claude, Kimi, DeepSeek, Ollama, etc.), solicitará a chave correspondente, salvará o `.env` localmente e preparará o índice antes de abrir a interface.

### 1. Clonar o repositório

```bash
git clone https://github.com/sacramento-unb/sal_terrae.git sal_terrae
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

> **Dica:** Você também pode abrir o sistema sem chave de API (digitando `0` no assistente inicial) para navegar e ler offline todos os 96 documentos do acervo na TUI.

---

## Provedores de IA Suportados (Gemini, OpenAI, Claude, Kimi, DeepSeek e outros)

O Sal Terrae possui um motor multi-provedor integrado (usando apenas a biblioteca padrão do Python) e recuperação híbrida (**Vetorial + BM25 Lexical Local**). Mesmo quando você usa provedores que não fornecem endpoint próprio de embeddings (como Claude, Kimi ou DeepSeek), o sistema realiza a recuperação documental via índice vetorial existente ou ranking lexical **BM25 em português** sem exigir chaves extras.

| Provedor (`--provider`) | Variável de Chave em `.env` | Modelo Padrão (`*_MODEL`) | Suporte a Embeddings |
|---|---|---|---|
| `gemini` | `GEMINI_API_KEY` | `gemini-3.8-flash` | Sim (`gemini-embedding-001`) |
| `openai` / `openapi` | `OPENAI_API_KEY` | `gpt-4o-mini` | Sim (`text-embedding-3-small`) |
| `claude` | `ANTHROPIC_API_KEY` | `claude-3-7-sonnet-latest` | Híbrido / BM25 Local |
| `kimi` | `KIMI_API_KEY` *(ou `MOONSHOT_API_KEY`)* | `kimi-k2-0711-preview` | Híbrido / BM25 Local |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-chat` | Híbrido / BM25 Local |
| `openrouter` | `OPENROUTER_API_KEY` | `google/gemini-2.5-flash` | Híbrido / BM25 Local |
| `groq` | `GROQ_API_KEY` | `llama-3.3-70b-versatile` | Híbrido / BM25 Local |
| `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` | Sim (`mistral-embed`) |
| `xai` | `XAI_API_KEY` | `grok-2-latest` | Híbrido / BM25 Local |
| `ollama` | *(Não requer chave)* | `llama3.2` | Sim (`nomic-embed-text` / BM25) |
| `custom` | `LLM_API_KEY` + `LLM_BASE_URL` | Configurável em `LLM_MODEL` | Híbrido / BM25 Local |

### Como inserir a chave de API e alternar de Provedor ou Modelo

Você pode configurar ou trocar a chave de qualquer provedor de **4 maneiras simples**:

1. **Diretamente dentro da interface (TUI)**:
   - Pressione `m` (ou selecione **Provedor IA** na barra lateral).
   - Escolha o provedor com `↑↓` e pressione `c` (ou `Enter` em um provedor ainda sem chave): um campo seguro aparecerá no rodapé do painel para você colar a chave e salvar automaticamente no `.env`.
   - Ou digite diretamente na barra de consulta (`/`):
     - `/chave claude sk-ant-...`
     - `/chave kimi sk-...`
     - `/chave deepseek sk-...`
     - `/chave openai sk-...`
     - `/chave gemini AIza...`
2. **Pelo assistente interativo no terminal (`--setup`)**:
   ```bash
   ./sal_terrae --setup
   ```
3. **Por comando direto no terminal (`--set-key`)**:
   ```bash
   ./sal_terrae --provider claude --set-key "sk-ant-..."
   ./sal_terrae --provider deepseek --set-key "sk-..."
   ./sal_terrae --provider kimi --set-key "sk-..."
   ./sal_terrae --provider openai --set-key "sk-..."
   ```
4. **Editando o arquivo `.env`**:
   - **Linux / macOS:** `cp .env.example .env`
   - **Windows (PowerShell):** `Copy-Item .env.example .env`
   - **Windows (CMD):** `copy .env.example .env`
   - Abra o arquivo `.env` e cole sua chave na linha do provedor desejado (ex: `GEMINI_API_KEY=...`, `OPENAI_API_KEY=...`, `ANTHROPIC_API_KEY=...`, `KIMI_API_KEY=...`, `DEEPSEEK_API_KEY=...`). Veja todos os exemplos em [`.env.example`](.env.example).

---

## Como Usar a Interface Interativa (TUI)

A TUI segue uma organização visual inspirada em `baairon/torlink` com estética arquitetônica do Vaticano (branco travertino, dourado papal, prata e carmesim pontifício), trazendo o emblema heráldico da Santa Sé e o wordmark em gradiente dourado:

- **Splash Screen centralizada**: emblema da Santa Sé, wordmark `SAL TERRAE`, barra de consulta em foco (`╭─ Consulta ───╮`), dicas rápidas e indicador do provedor/modelo ativo no rodapé.
- **Workspace em duas colunas**: cabeçalho compacto, régua ornamental (`─── ✠ ───`), barra lateral de navegação com indicador `▌` (`Acervo`, `Compêndio`, `Magistério`, `Notas`, `Estudos`, `Resposta`, `Fontes`, `Histórico`, `Provedor IA`), barra de consulta persistente e painel principal com leitor documental completo.
- **Atalhos principais**:
  - `↑↓←→` ou `hjkl` : Navegam pelas listas, seções e textos.
  - `Tab` : Alterna foco entre menu lateral e painel principal.
  - `/` ou `c` : Foca a barra de consulta de qualquer tela.
  - `m` : Abre o seletor interativo de **Provedor de IA & Modelo**.
  - `f` : Filtra documentos do catálogo ou exibe as fontes recuperadas com barras de afinidade.
  - `1`–`4` e `r` : Atalhos rápidos para `Acervo Completo`, `Compêndio`, `Magistério`, `Notas` e `Resposta`.
  - `?` : Abre o cartão de ajuda em duas colunas.
  - `/limpar` : Retorna à capa (Splash Screen).
  - `q`, `Ctrl+C` ou `/sair` : Encerra o sistema.
- **Citações interativas (`[S1]`, `[S2]`, …)**: clique numa citação com o mouse (ou pressione `1`–`9` na tela de resposta) para abrir **lado a lado** o trecho original recuperado e o parágrafo da resposta ligado a ele. `Esc` retorna; `↑↓` percorrem as fontes.

---

## API Local

Ao abrir a TUI (ou executando com `--api`), o serviço HTTP local responde em `http://127.0.0.1:8765`:

- `GET /health` — Status do serviço, provedor e modelos ativos e contagem de blocos indexados.
- `GET /v1/providers` — Lista todos os provedores suportados, modelos padrão e quais estão com chave configurada.
- `POST /v1/query` — Recebe `{"question": "...", "top_k": 7, "provider": "claude", "model": "..."}` (`provider` e `model` são opcionais por requisição) e retorna a resposta fundamentada com citações Markdown (`[S1](salterrae://source/S1)`), arquivos-fonte, score de relevância e trechos utilizados.
- `POST /v1/reindex` — Recalcula o índice a partir dos arquivos Markdown em `notas-tematicas/`.

Exemplo de chamada via `curl` (escolhendo o provedor na requisição):
```bash
curl -s http://127.0.0.1:8765/v1/query \
  -H "Content-Type: application/json" \
  -d '{"question": "O que ensina o Compêndio sobre o princípio da subsidiariedade?", "provider": "deepseek"}'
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
├── .env.example                # Modelo de configuração multi-provedor (Gemini, OpenAI, Claude, Kimi, DeepSeek…)
├── app/
│   └── consulta.py             # Motor multi-LLM, RAG (Vetorial + BM25), API HTTP e TUI multiplataforma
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

- As chaves de API (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `KIMI_API_KEY`, `DEEPSEEK_API_KEY`, etc.) ficam exclusivamente no arquivo local `.env` (ou variáveis de ambiente do sistema), ignorado pelo Git em [`.gitignore`](.gitignore).
- O processo de consulta envia apenas os blocos de texto Markdown selecionados e a pergunta ao provedor escolhido; os PDFs brutos não são transmitidos.
- O servidor HTTP escuta apenas em `127.0.0.1` (loopback local) por padrão.
