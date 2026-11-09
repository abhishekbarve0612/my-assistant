"""Run actual native focus lifecycle tests against a disposable local task server."""

import http.server
import json
import subprocess
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="assistant-focus-test-") as temporary:
        root = Path(temporary)
        state = {"task": "accepted"}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/complete":
                    state["task"] = "completed"
                payload = (
                    {"instance": "test-instance"}
                    if self.path == "/desktop-ready"
                    else {
                        "items": [
                            {
                                "id": "one",
                                "title": "Disposable test task",
                                "state": state["task"],
                                "finish_condition": "Test it",
                            }
                        ]
                    }
                )
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(
                [
                    "swiftc",
                    "-swift-version",
                    "5",
                    "-module-cache-path",
                    str(root / "cache"),
                    str(ROOT / "macos/Core.swift"),
                    str(ROOT / "macos/FocusCore.swift"),
                    str(ROOT / "macos/Focus.swift"),
                    str(ROOT / "macos/FocusControllerTests.swift"),
                    "-o",
                    str(root / "focus-tests"),
                ],
                check=True,
            )
            subprocess.run([str(root / "focus-tests"), str(server.server_port)], check=True)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
