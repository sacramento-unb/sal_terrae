"""Command-line interface entrypoint for Sal Terrae."""
import argparse
import getpass
import os
import sys
import time

from app.api import create_http_server
from app.config import (
    PROVIDERS,
    any_provider_configured,
    apply_fast_mode,
    detect_default_provider,
    normalize_provider,
    resolve_chat_config,
    resolve_embed_config,
    upsert_env_file,
)
from app.service import ConsultationService
from app.tui import prompt_api_key_if_missing, run_tui
from app.tui.theme import ICON, paint


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="TUI + API HTTP local para consulta fundamentada no Compêndio da Doutrina Social da Igreja."
    )
    parser.add_argument(
        "--index",
        action="store_true",
        help="gera/regera o índice (embeddings ou BM25 local) dos arquivos .md",
    )
    parser.add_argument("--api", action="store_true", help="executa apenas a API HTTP local")
    parser.add_argument(
        "--setup",
        action="store_true",
        help="abre o assistente interativo para configurar provedor e chave de API em .env",
    )
    parser.add_argument(
        "--provider",
        help="define o provedor de IA (gemini, openai, claude, kimi, deepseek, openrouter, groq, mistral, xai, ollama, custom)",
    )
    parser.add_argument(
        "--model",
        help="define o modelo de geração (ex: gemini-3.8-flash, gpt-4o-mini, claude-3-7-sonnet-latest, deepseek-chat)",
    )
    parser.add_argument(
        "--set-key",
        nargs="?",
        const="-",
        help="salva a chave de API do provedor no arquivo .env (omita o valor ou passe '-' para entrada oculta segura)",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="modo de latência mínima (BM25 local 0,2ms sem embedding remoto + top_k=4 + thinkingBudget=0)",
    )
    parser.add_argument("--no-stream", action="store_true", help="desativa streaming progressivo na TUI/REPL")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    if args.fast:
        apply_fast_mode(True)

    if args.provider:
        norm = normalize_provider(args.provider)
        if not norm:
            valid = ", ".join(PROVIDERS.keys())
            parser.error(f"Provedor inválido '{args.provider}'. Opções: {valid}")
        os.environ["LLM_PROVIDER"] = norm
    if args.model:
        os.environ["LLM_MODEL"] = args.model.strip()

    if args.set_key is not None:
        target_prov = normalize_provider(args.provider) or detect_default_provider()
        spec = PROVIDERS.get(target_prov, PROVIDERS["custom"])
        if args.set_key == "-":
            if sys.stdin.isatty():
                raw_key = getpass.getpass(f"{spec['key_env']} ({spec['label']}, entrada oculta): ")
            else:
                raw_key = sys.stdin.read()
        else:
            raw_key = args.set_key
        clean_key = raw_key.strip().strip("\"'")
        if not clean_key:
            parser.error("Chave de API vazia.")
        os.environ[spec["key_env"]] = clean_key
        os.environ["LLM_PROVIDER"] = target_prov
        updates = {spec["key_env"]: clean_key, "LLM_PROVIDER": target_prov}
        if args.model:
            updates[spec["model_env"]] = args.model.strip()
        env_path = upsert_env_file(updates)
        print(paint("good", f"{ICON['done']} Chave {spec['key_env']} ({spec['label']}) salva em {env_path.name} (0600)."))
        return

    if args.setup:
        prompt_api_key_if_missing(force=True)
        return

    service = ConsultationService()

    if args.index:
        if not any_provider_configured():
            prompt_api_key_if_missing()
        count, meta = service.index_library()
        print(f"{count} blocos indexados com {meta['model']} ({meta['provider']}).")
        return

    if not args.api and not service.repository.exists():
        if not any_provider_configured():
            prompt_api_key_if_missing()
        if any_provider_configured():
            embed_cfg = resolve_embed_config()
            print(paint("gold", f"Índice ausente; indexando acervo com {embed_cfg['model']} (primeira execução)…"))
            try:
                count, _meta = service.index_library()
                print(paint("good", f"{ICON['done']} Índice pronto: {count} blocos."))
            except Exception as exc:
                print(paint("crimson", f"Aviso: falha ao gerar embeddings remotos ({exc}). Usando BM25 local…"))
                time.sleep(1.0)

    server = create_http_server(args.host, args.port, service)
    if args.api:
        cfg = resolve_chat_config()
        print(f"API em http://{args.host}:{args.port} · Provedor ativo: {cfg.label} ({cfg.model})")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.shutdown()
    else:
        run_tui(server, service, stream=not args.no_stream)
