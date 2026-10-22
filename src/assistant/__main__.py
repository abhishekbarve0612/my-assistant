"""Command line: `python -m assistant run` starts the API and the worker together."""

import argparse
import logging

import uvicorn

from assistant.app import create_app
from assistant.config import Settings


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="assistant")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="start the API and the background worker (default)")
    sub.add_parser("api", help="start only the API")
    sub.add_parser("worker", help="start only the background worker")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = Settings()
    command = args.command or "run"
    if command == "worker":
        # The durable worker arrives with the job queue (plan Task 5).
        parser.error("the worker is not available yet")
    # Until the job queue exists, "run" and "api" both start only the API.
    uvicorn.run(create_app(settings), host=settings.bind_host, port=settings.port, workers=1)


if __name__ == "__main__":
    main()
