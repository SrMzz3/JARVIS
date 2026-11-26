from __future__ import annotations

import argparse

from openjarvis.jarvis_core.assemble import build_jarvis, build_router
from openjarvis.jarvis_core.core import Jarvis
from openjarvis.jarvis_core.permissions import TerminalApprover
from openjarvis.jarvis_core.runtime import open_runtime
from openjarvis.jarvis_core.settings import load_settings

EXIT_WORDS = {"sair", "exit", "quit"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jarvis-core")
    parser.add_argument("-c", "--command", help="executa um pedido e sai")
    parser.add_argument("--resume", action="store_true", help="retoma tarefas interrompidas")
    parser.add_argument("--providers", action="store_true", help="mostra o estado dos provedores")
    args = parser.parse_args(argv)

    settings = load_settings()
    for folder in settings.allowed_dirs:
        folder.mkdir(parents=True, exist_ok=True)
    runtime = open_runtime(settings, approver=TerminalApprover())
    jarvis = build_jarvis(runtime)
    try:
        if args.providers:
            return _providers(runtime)
        if args.resume:
            return _show(jarvis.resume())
        if args.command:
            print(jarvis.handle(args.command).text)
            return 0
        return _repl(jarvis)
    finally:
        runtime.close()


def _providers(runtime) -> int:
    statuses = build_router(runtime).status()
    if not statuses:
        print("Nenhum provedor configurado (veja providers.toml).")
    for st in statuses:
        limit = f"/{st.daily_limit}" if st.daily_limit is not None else ""
        state = f"em pausa: {st.blocked_reason} ({int(st.blocked_for)}s)" if st.blocked_reason else "disponível"
        print(f"{st.name}: {st.used_today}{limit} usos hoje, {state}")
    print(f"Consultas externas: {'ativadas' if runtime.settings.consult_enabled else 'desativadas'}")
    return 0


def _show(responses) -> int:
    if not responses:
        print("Não há tarefas para retomar.")
    for response in responses:
        print(response.text)
    return 0


def _repl(jarvis: Jarvis) -> int:
    print("Jarvis pronto. Digite 'sair' para encerrar.")
    while True:
        try:
            text = input("você> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text.casefold() in EXIT_WORDS:
            return 0
        if text:
            print(f"jarvis> {jarvis.handle(text).text}")


if __name__ == "__main__":
    raise SystemExit(main())
