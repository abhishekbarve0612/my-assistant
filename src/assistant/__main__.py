"""Command line: `python -m assistant run` starts the API and the worker together.

`python -m assistant init` sets the owner passphrase, which any non-loopback bind needs.
`python -m assistant backup` writes a backup; `restore <archive>` puts one back (stop the
app first). See docs/operations/backup-restore.md.
"""

import argparse
import getpass
import logging
import threading
from pathlib import Path

import uvicorn

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.worker import run_worker
from assistant.lifecycle.backup import RestoreError, create_backup, restore_backup


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="assistant")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="start the API and the background worker (default)")
    sub.add_parser("api", help="start only the API")
    sub.add_parser("worker", help="start only the background worker")
    sub.add_parser("init", help="set the owner passphrase (needed for non-loopback binds)")
    sub.add_parser("backup", help="write a backup of the database and files")
    sub.add_parser("telegram-link", help="print a one-time code to link your Telegram chat")
    restore = sub.add_parser("restore", help="restore a backup (stop the app first)")
    restore.add_argument("archive", type=Path)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = Settings()
    command = args.command or "run"
    if command == "init":
        init_owner(settings, parser)
        return
    if command == "telegram-link":
        link_telegram(settings, parser)
        return
    if command == "backup":
        try:
            print(create_backup(settings))
        except FileNotFoundError as exc:
            parser.error(f"{exc}; check ASSISTANT_DATA_DIR")
        return
    if command == "restore":
        try:
            report = restore_backup(settings, args.archive)
        except RestoreError as exc:
            parser.error(f"restore refused, nothing was changed: {exc}")
        print(f"Restored {report['restored']}.")
        if report["previous_backup"]:
            print(f"The data it replaced was backed up to {report['previous_backup']}.")
        print("Calendar access is not part of a backup: reconnect it in settings if needed.")
        return
    if command == "worker":
        run_worker(settings)
        return
    app = create_app(settings)
    stop = threading.Event()
    if command == "run":
        threading.Thread(target=run_worker, args=(settings, stop), daemon=True).start()
    try:
        uvicorn.run(app, host=settings.bind_host, port=settings.port, workers=1)
    finally:
        stop.set()


def link_telegram(settings: Settings, parser: argparse.ArgumentParser) -> None:
    app = create_app(settings.model_copy(update={"bind_host": "127.0.0.1"}))
    services = app.state.services
    if services.telegram_bot is None:
        parser.error("add ASSISTANT_TELEGRAM_BOT_TOKEN to .env first (docs/operations/setup.md)")
    owner = services.identity.ensure_local_owner()
    made = services.telegram_links.new_code(OwnerContext(owner_id=owner, auth_session_id="cli"))
    print(f"Send this to your bot within ten minutes:  {made['send']}")


def init_owner(settings: Settings, parser: argparse.ArgumentParser) -> None:
    passphrase = getpass.getpass("Owner passphrase: ")
    if getpass.getpass("Repeat passphrase: ") != passphrase:
        parser.error("the passphrases do not match")
    # A loopback app is enough to reach the identity service; it never starts serving.
    app = create_app(settings.model_copy(update={"bind_host": "127.0.0.1"}))
    try:
        app.state.services.identity.initialize(passphrase)
    except DomainError as exc:
        parser.error(exc.message)
    print("Owner passphrase saved. Existing sign-ins were ended.")


if __name__ == "__main__":
    main()
