"""Command line: `python -m assistant run` starts the API and the worker together.

`python -m assistant init` sets the owner passphrase, which any non-loopback bind needs.
`python -m assistant backup` writes a backup; `restore <archive>` puts one back (stop the
app first). See docs/operations/backup-restore.md. `python -m assistant leetcode-check 485`
checks that LeetCode problems can be fetched from this computer, without saving anything.
`python -m assistant autostart install [--speech]` starts it with the Mac (see
lifecycle/autostart.py).
"""

import argparse
import asyncio
import getpass
import logging
import sys
import threading
from pathlib import Path

import uvicorn

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.worker import run_worker
from assistant.lifecycle.autostart import Autostart, AutostartError
from assistant.lifecycle.backup import RestoreError, create_backup, restore_backup


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="assistant")
    sub = parser.add_subparsers(dest="command")
    run_p = sub.add_parser("run", help="start the API and the background worker (default)")
    run_p.add_argument("--host", default=None, help="host to bind to (e.g. 0.0.0.0)")
    run_p.add_argument("--port", type=int, default=None, help="port to listen on")
    api_p = sub.add_parser("api", help="start only the API")
    api_p.add_argument("--host", default=None, help="host to bind to (e.g. 0.0.0.0)")
    api_p.add_argument("--port", type=int, default=None, help="port to listen on")
    sub.add_parser("worker", help="start only the background worker")
    init_p = sub.add_parser("init", help="set the owner passphrase (needed for non-loopback binds)")
    init_p.add_argument("--passphrase", default=None, help="owner passphrase (non-interactive)")
    sub.add_parser("backup", help="write a backup of the database and files")
    sub.add_parser("telegram-link", help="print a one-time code to link your Telegram chat")
    traces = sub.add_parser("trace-review", help="write the last chat turns to a file to read")
    traces.add_argument("--last", type=int, default=20, help="how many turns (default 20)")
    traces.add_argument("--days", type=int, default=14, help="how far back (default 14 days)")
    replay_p = sub.add_parser(
        "replay",
        help="send a stored chat or Study Coach call again to a model of your choice (no changes)",
    )
    replay_p.add_argument("turn", nargs="?", help="a turn id; leave out to list recent turns")
    replay_p.add_argument("--round", type=int, default=0, help="which call of the turn")
    replay_p.add_argument("--model", default=None, help="a model id or provider:model")
    replay_p.add_argument("--stable-file", type=Path, help="use this text as the stable prompt")
    replay_p.add_argument("--allow-paid", action="store_true", help="allow a paid model")
    replay_p.add_argument(
        "--study", action="store_true", help="replay a Study Coach run (its id in place of turn)"
    )
    models_p = sub.add_parser("models", help="check the configured models")
    models_p.add_argument("action", choices=["check"])
    models_p.add_argument("--model", action="append", help="a model to check (repeatable)")
    models_p.add_argument(
        "--max-context", type=int, default=8000, help="largest prompt to try, in tokens"
    )
    models_p.add_argument("--allow-paid", action="store_true", help="also check paid models")
    check = sub.add_parser("leetcode-check", help="check that LeetCode problems can be fetched")
    check.add_argument("problem", nargs="?", default="485")
    sub.add_parser("practice-check", help="check every project task still fits its code")
    sub.add_parser("practice-stamp", help="record that project tasks fit their code as it is now")
    notes = sub.add_parser(
        "notes-check", help="make a note from each source in a folder and check it"
    )
    notes.add_argument("folder", nargs="?", type=Path, help="defaults to the built-in check set")
    notes.add_argument("--out", type=Path, default=Path("notes-check"))
    notes.add_argument(
        "--live", action="store_true", help="use the configured models (costs money)"
    )
    notes.add_argument("--budget", type=float, default=2.0, help="dollars the live run may spend")
    restore = sub.add_parser("restore", help="restore a backup (stop the app first)")
    restore.add_argument("archive", type=Path)
    auto = sub.add_parser("autostart", help="start with the Mac and restart after a crash")
    auto.add_argument("action", choices=["install", "status", "start", "stop", "remove"])
    auto.add_argument("--speech", action="store_true", help="also run the mlx-audio server")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = Settings()
    command = args.command or "run"
    if getattr(args, "host", None):
        settings.bind_host = args.host
    if getattr(args, "port", None):
        settings.port = args.port
    if command == "init":
        init_owner(settings, parser, passphrase=getattr(args, "passphrase", None))
        return
    if command == "telegram-link":
        link_telegram(settings, parser)
        return
    if command == "trace-review":
        print(trace_review(settings, args.last, args.days))
        return
    if command == "replay":
        from assistant.agent import replay as replay_tool

        db, store = replay_tool.open_traces(settings)
        if args.study:
            from assistant.core.clock import SystemClock
            from assistant.study_coach import traces as study_traces
            from assistant.study_coach.service import StudyCoachService

            with db.read() as conn:
                owner = conn.execute("SELECT id FROM owners LIMIT 1").fetchone()
            if owner is None:
                parser.error("there is no owner in this data folder")
            if not args.turn:
                for row in study_traces.recent_runs(db, owner["id"]):
                    print(f"{row['run_id']}  {row['at'][:16]}  {row['kind']}  {row['stages']}")
                return
            vault = StudyCoachService(db, SystemClock()).vault
            store = study_traces.StudyTraceStore(db, vault, owner["id"])
        elif not args.turn:
            for row in replay_tool.recent(db):
                print(f"{row['turn_id']}  {row['at'][:16]}  {row['models']}  {row['asked'][:60]!r}")
            return
        try:
            result = asyncio.run(
                replay_tool.replay(
                    settings,
                    store,
                    args.turn,
                    round_no=args.round,
                    model_name=args.model,
                    stable_file=args.stable_file,
                    allow_paid=args.allow_paid,
                )
            )
        except replay_tool.ReplayError as exc:
            parser.error(str(exc))
        print(replay_tool.format_result(result))
        return
    if command == "models":
        from assistant.agent import model_check

        asyncio.run(
            model_check.run(
                settings,
                args.model,
                allow_paid=args.allow_paid,
                max_context=args.max_context,
            )
        )
        return
    if command == "notes-check":
        from assistant.notes import check as notes_check

        folder = args.folder or notes_check.DEFAULT_SET
        found = notes_check.run(folder, args.out, live=args.live, budget_usd=args.budget)
        print((args.out / "report.md").read_text())
        raise SystemExit(1 if any(r.get("problems") for r in found) else 0)
    if command in ("practice-check", "practice-stamp"):
        raise SystemExit(practice_catalog(settings, stamp=command == "practice-stamp"))
    if command == "leetcode-check":
        raise SystemExit(asyncio.run(leetcode_check(args.problem)))
    if command == "backup":
        try:
            print(create_backup(settings))
        except FileNotFoundError as exc:
            parser.error(f"{exc}; check ASSISTANT_DATA_DIR")
        return
    if command == "autostart":
        try:
            autostart(Autostart(settings), args.action, speech=args.speech)
        except AutostartError as exc:
            parser.error(str(exc))
        return
    if command == "restore":
        # A running assistant would keep writing to the database being replaced.
        auto = Autostart(settings)
        running = sys.platform == "darwin" and any(
            state.startswith("running") for state in auto.status().values()
        )
        if running:
            auto.stop()
        if running:
            print("Stopped the assistant for the restore; it starts again afterwards.")
        try:
            report = restore_backup(settings, args.archive)
        except RestoreError as exc:
            if running:
                auto.start()
            parser.error(f"restore refused, nothing was changed: {exc}")
        if running:
            auto.start()
        print(f"Restored {report['restored']}.")
        if report["previous_backup"]:
            print(f"The data it replaced was backed up to {report['previous_backup']}.")
        print("Calendar access is not part of a backup: reconnect it in settings if needed.")
        return
    from assistant.desktop import data_lock

    with data_lock(settings.data_dir):
        serve(settings, command)


def serve(settings: Settings, command: str) -> None:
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


def practice_catalog(settings: Settings, stamp: bool) -> int:
    """practice-check lists every task that no longer applies or was written for older code;
    after reading those tasks again, practice-stamp records the code they now fit."""
    from assistant.practice import catalog

    root = settings.practice_catalog or catalog.DEFAULT_ROOT
    if stamp:
        changed = catalog.stamp(root)
        print(f"Stamped {len(changed)} task(s)." + "".join(f"\n  {t}" for t in changed))
    problems = catalog.check(catalog.load(root))
    tasks = len(catalog.load(root).tasks())
    if not problems:
        print(f"All {tasks} project tasks fit their code.")
        return 0
    print("\n".join(problems))
    return 1


async def leetcode_check(ref: str) -> int:
    """Fetch the problem list and one problem the way the app does, and say what came back."""
    from assistant.dsa.budget import budget, render
    from assistant.dsa.leetcode import LeetCodeClient, LeetCodeError, parse_ref

    client = LeetCodeClient()
    try:
        wanted = parse_ref(ref)
        entries = await client.index()
        print(f"Problem list: {len(entries):,} problems.")
        entry = next(
            (e for e in entries if e.number == wanted.number or e.slug == wanted.slug), None
        )
        if entry is None:
            print(f"{ref} is not in the list.")
            return 1
        print(f"{entry.number}. {entry.title} ({entry.difficulty}) -> {entry.slug}")
        if entry.premium:
            print("Premium: the app will ask you to capture it from Chrome or paste it.")
            return 0
        problem = await client.problem(entry.slug)
    except LeetCodeError as exc:
        print(f"Failed ({exc.reason}): {exc.message}")
        return 1
    print(
        f"Statement: {len(problem.statement):,} characters, {len(problem.examples)} examples,"
        f" {len(problem.constraints)} constraint lines, tags {', '.join(problem.tags) or 'none'}."
    )
    for line in problem.constraints:
        print(f"  {line}")
    print("Budget: " + render(budget(problem.constraints)))
    return 0


def trace_review(settings: Settings, last: int, days: int) -> Path:
    """The last chat turns as Markdown under the data folder, for reading and marking."""
    from assistant.usage.review import review

    app = create_app(settings.model_copy(update={"bind_host": "127.0.0.1"}))
    services = app.state.services
    owner = services.identity.ensure_local_owner()
    now = services.workspaces.clock.now()
    with services.workspaces.db.read() as conn:
        text = review(conn, owner, now, limit=max(1, min(last, 200)), days=max(1, days))
    out = settings.data_dir / "reviews" / f"trace-review-{now.date().isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return out


def link_telegram(settings: Settings, parser: argparse.ArgumentParser) -> None:
    app = create_app(settings.model_copy(update={"bind_host": "127.0.0.1"}))
    services = app.state.services
    if services.telegram_bot is None:
        parser.error("add ASSISTANT_TELEGRAM_BOT_TOKEN to .env first (docs/operations/setup.md)")
    owner = services.identity.ensure_local_owner()
    made = services.telegram_links.new_code(OwnerContext(owner_id=owner, auth_session_id="cli"))
    print(f"Send this to your bot within ten minutes:  {made['send']}")


def autostart(auto: Autostart, action: str, *, speech: bool) -> None:
    if action == "install":
        for path in auto.install(speech=speech):
            print(f"Installed and started {path}")
        print(f"It now starts at login and after a crash. Logs: {auto.settings.data_dir}/logs/")
    elif action == "status":
        found = auto.status()
        for label, state in found.items():
            print(f"{label}: {state}")
        if not found:
            print("Not installed.")
    elif action == "start":
        print("Started " + ", ".join(auto.start()))
    elif action == "stop":
        stopped = auto.stop()
        print("Stopped " + ", ".join(stopped) if stopped else "Not installed.")
        print("It starts again at the next login, or with `autostart start`.")
    else:
        removed = auto.remove()
        print("Removed " + ", ".join(removed) if removed else "Not installed.")


def init_owner(
    settings: Settings, parser: argparse.ArgumentParser, passphrase: str | None = None
) -> None:
    if not passphrase:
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
