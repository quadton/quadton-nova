"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import sys

from nova import APP_NAME, __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nova", description=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Run the local API server")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--reload", action="store_true")

    sub.add_parser("desktop", help="Launch the PySide6 desktop interface")
    sub.add_parser("init-db", help="Create the SQLite database and tables")
    sub.add_parser("doctor", help="Check configuration, providers and platform capabilities")

    chat = sub.add_parser("chat", help="Ask NOVA one question in the terminal")
    chat.add_argument("message", nargs="+")
    chat.add_argument("--agent", default=None)

    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    if args.command == "desktop":
        return _desktop()
    if args.command == "init-db":
        return asyncio.run(_init_db())
    if args.command == "doctor":
        return asyncio.run(_doctor())
    if args.command == "chat":
        return asyncio.run(_chat(" ".join(args.message), args.agent))
    parser.print_help()
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from nova.core.config import get_settings

    settings = get_settings()
    host = args.host or settings.api_host
    port = args.port or settings.api_port
    if host not in ("127.0.0.1", "localhost", "::1") and not settings.remote_enabled:
        print("Refusing to bind to a public interface without NOVA_REMOTE_ENABLED=true.", file=sys.stderr)
        return 2
    uvicorn.run("nova.api.app:app", host=host, port=port, reload=args.reload)
    return 0


def _desktop() -> int:
    try:
        from apps.desktop.main import main as desktop_main
    except ImportError as exc:
        print(f"Desktop UI needs PySide6: pip install 'quadton-nova[desktop]'. ({exc})", file=sys.stderr)
        return 1
    return desktop_main()


async def _init_db() -> int:
    from nova.core.services import build_services

    services = await build_services()
    print(f"Database ready: {services.settings.database_url}")
    await services.close()
    return 0


async def _doctor() -> int:
    from nova.core.services import build_services

    services = await build_services()
    settings = services.settings
    print(f"{APP_NAME} {__version__}")
    print(f"Platform      : {services.monitor.snapshot()['platform']}")
    print(f"Data dir      : {settings.data_dir.resolve()}")
    print(f"Database      : {settings.database_url}")
    print(f"Permission    : {services.policy.mode}")
    print(f"Allowed roots : {', '.join(str(p) for p in settings.root_paths)}")
    print(f"Tools         : {len(services.tools.names())}")
    print(f"Agents        : {', '.join(services.agents.names())}")
    print(f"Automation    : {services.automation.backend_name} {services.automation.capabilities()}")
    print(f"Voice         : {services.voice.status()}")
    print("\nProviders:")
    for row in services.providers.status():
        key = "key set" if row["has_key"] else f"no key ({row['key_env'] or 'n/a'})"
        print(f"  {row['id']:<12} enabled={row['enabled']!s:<5} {key} models={len(row['models'])}")
    try:
        provider, model = services.providers.resolve(None)
        print(f"\nDefault model : {provider}/{model}")
    except Exception as exc:  # noqa: BLE001
        print(f"\nDefault model : NOT CONFIGURED ({exc})")
    await services.close()
    return 0


async def _chat(message: str, agent: str | None) -> int:
    from nova.core.orchestrator import ChatInput
    from nova.core.services import build_services

    services = await build_services()

    async def on_event(event) -> None:
        if event.type == "assistant.delta":
            print(event.data.get("text", ""), end="", flush=True)
        elif event.type == "task.finished":
            print()

    services.bus.subscribe("assistant.delta", on_event)
    services.bus.subscribe("task.finished", on_event)
    try:
        task = await services.core.chat(ChatInput(message=message, agent=agent))
        if task.get("status") != "completed":
            print(f"\n[{task.get('status')}] {task.get('error')}", file=sys.stderr)
            return 1
    finally:
        await services.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
