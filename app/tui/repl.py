"""Linear REPL fallback and secure interactive setup wizard."""
import getpass
import os
import sys

from app.config import (
    PROVIDERS,
    any_provider_configured,
    apply_fast_mode,
    is_fast_mode,
    is_provider_configured,
    normalize_provider,
    resolve_chat_config,
    upsert_env_file,
)
from app.service import ConsultationService
from app.tui.theme import ICON, paint, print_brand_banner, print_panel


def show_help() -> None:
    print_panel(
        "ATALHOS",
        [
            "Digite uma pergunta e pressione Enter para consultar as fontes indexadas.",
            "? ou /ajuda        abre esta ajuda.",
            "/provedor <nome>   alterna o provedor de IA ativo.",
            "/modelo <nome>     altera o modelo do provedor ativo.",
            "/limpar            redesenha a tela inicial.",
            "/sair              encerra a consulta.",
        ],
        "crimson",
    )


def show_sources(sources: list[dict]) -> None:
    rows = [f"[{s['id']}] {s['file']}   ·   relevância {s['score']:.3f}" for s in sources]
    print_panel("FONTES CARREGADAS", rows, "gold")


def prompt_api_key_if_missing(force: bool = False) -> bool:
    """Prompts for LLM provider and API key interactively (masked via getpass) and updates .env."""
    if not force and any_provider_configured():
        return True
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Nenhuma chave de IA configurada. Copie .env.example para .env e informe sua chave.")
        return False

    print_brand_banner()
    print_panel(
        "CONFIGURAÇÃO INICIAL · PROVEDOR DE IA",
        [
            "Escolha o provedor de IA para responder às consultas sobre a Doutrina Social da Igreja:",
            "  1) Google Gemini (gemini-3.8-flash)        6) OpenRouter",
            "  2) OpenAI / OpenAPI (gpt-4o-mini)          7) Groq (Llama 3.3 70B)",
            "  3) Anthropic Claude (claude-3-7-sonnet)    8) Mistral AI",
            "  4) Moonshot Kimi (kimi-k2-0711-preview)    9) xAI (Grok)",
            "  5) DeepSeek (deepseek-chat)               10) Ollama (Local / Sem chave)",
            "Pressione Enter para Gemini (padrão) ou digite o número/nome do provedor.",
            "Para apenas explorar o acervo offline agora, digite 0.",
        ],
        "gold",
    )
    choice_map = {
        "1": "gemini",
        "2": "openai",
        "3": "claude",
        "4": "kimi",
        "5": "deepseek",
        "6": "openrouter",
        "7": "groq",
        "8": "mistral",
        "9": "xai",
        "10": "ollama",
    }
    try:
        raw_choice = input(paint("gold_bright", f"Provedor [1-10 ou nome] {ICON['pointer']} ", bold=True)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if raw_choice == "0":
        return False

    prov = choice_map.get(raw_choice) or normalize_provider(raw_choice) or "gemini"
    spec = PROVIDERS[prov]
    updates = {"LLM_PROVIDER": prov}
    os.environ["LLM_PROVIDER"] = prov

    if not spec.get("key_optional"):
        try:
            prompt_txt = paint(
                "gold_bright",
                f"{spec['key_env']} ({spec['label']}, entrada oculta) {ICON['pointer']} ",
                bold=True,
            )
            key = getpass.getpass(prompt_txt).strip().strip("\"'")
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if not key:
            return False
        os.environ[spec["key_env"]] = key
        updates[spec["key_env"]] = key

    env_path = upsert_env_file(updates)
    print(paint("good", f"{ICON['done']} Configuração ({spec['label']}) salva em {env_path.name} (permissão 0600)."))
    return True


def run_linear_repl(server, service: ConsultationService, *, stream: bool = True) -> None:
    """Fallback linear REPL for pipes or dumb terminals, with optional streaming output."""
    print_brand_banner()
    cfg = resolve_chat_config()
    print_panel(
        "CONSULTA",
        [
            "Faça uma pergunta sobre a doutrina social da Igreja. A resposta será construída com os arquivos Markdown do acervo.",
            "Cada afirmação deve apontar para seus parágrafos e notas. Quando faltar apoio documental, a consulta deve reconhecer a lacuna.",
            f"Provedor ativo: {cfg.label} ({cfg.model}) · Use /provedor <id> [modelo] para alternar.",
        ],
        "crimson",
    )
    print(paint("muted", f"API local  http://{server.server_address[0]}:{server.server_address[1]}/v1/query"))
    print(paint("muted", "? ajuda   ·   /provedor <nome>   ·   /limpar redesenha   ·   /sair encerra\n"))

    while True:
        try:
            question = input(paint("crimson", f"consulta {ICON['pointer']} ", bold=True)).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in {"/sair", "/quit", "exit"}:
            break
        if question.lower() in {"?", "/ajuda"}:
            show_help()
            continue
        if question.lower().startswith(("/provedor", "/provider", "/modelo", "/model")):
            parts = question.split()
            if len(parts) == 1:
                rows = [
                    f"{pid:10s} · {spec['label']:32s} · padrão: {spec['default_model']} "
                    f"({'OK' if is_provider_configured(pid) else spec['key_env']})"
                    for pid, spec in PROVIDERS.items()
                ]
                print_panel("PROVEDORES DISPONÍVEIS", rows, "gold")
            elif parts[0].lower() in {"/modelo", "/model"} and len(parts) == 2:
                os.environ["LLM_MODEL"] = parts[1].strip()
                cfg = resolve_chat_config()
                print_panel("MODELO ATUALIZADO", [f"{cfg.label} · {cfg.model}"], "good")
            else:
                norm = normalize_provider(parts[1])
                if not norm:
                    print_panel("PROVEDOR INVÁLIDO", [f"Opções: {', '.join(PROVIDERS.keys())}"], "ruby")
                else:
                    os.environ["LLM_PROVIDER"] = norm
                    if len(parts) > 2:
                        os.environ["LLM_MODEL"] = parts[2].strip()
                    else:
                        os.environ.pop("LLM_MODEL", None)
                    cfg = resolve_chat_config()
                    print_panel("PROVEDOR ATUALIZADO", [f"{cfg.label} · {cfg.model}"], "good")
            continue
        if question.lower() in {"/rapido", "/fast"}:
            enable = not is_fast_mode()
            apply_fast_mode(enable)
            msg = (
                "Modo rápido ATIVO (BM25 local 0,2ms · top_k=4 · thinking=0)."
                if enable
                else "Modo completo ATIVO (busca híbrida RRF · top_k=6)."
            )
            print_panel("MODO DE LATÊNCIA", [msg], "good" if enable else "gold")
            continue
        if question.lower() == "/limpar":
            if sys.stdout.isatty():
                print("\033[2J\033[H", end="")
            print_brand_banner()
            print_panel("CONSULTA", ["Digite uma pergunta para pesquisar o acervo.", "Use ? para ver os atalhos."], "crimson")
            continue
        if not question:
            continue

        try:
            if stream and sys.stdout.isatty():
                print_panel("PERGUNTA", [question], "crimson")
                print(paint("gold_bright", "RESPOSTA (streaming):", bold=True))
                result = service.query_stream(
                    question,
                    on_delta=lambda txt: (sys.stdout.write(txt), sys.stdout.flush()),
                )
                print("\n")
                meta = f"{result.provider.upper()} ({result.model}) · {result.retrieval_model} · {result.latency_ms}ms"
                print(paint("muted", meta))
                show_sources([s.to_dict() for s in result.sources])
            else:
                result = service.query(question)
                print_panel("PERGUNTA", [question], "crimson")
                print_panel(
                    f"RESPOSTA · {result.provider.upper()} ({result.model})",
                    result.answer.splitlines(),
                    "gold",
                )
                show_sources([s.to_dict() for s in result.sources])
        except Exception as exc:
            print_panel("CONSULTA NÃO CONCLUÍDA", [str(exc)], "ruby")
