"""Exercise the shipped runtimes under a clean environment and disposable demo data."""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(port: int, token: str, process: subprocess.Popen, timeout: int = 45) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end and process.poll() is None:
        try:
            with urlopen(f"http://127.0.0.1:{port}/desktop-ready", timeout=1) as response:
                if json.load(response) == {"instance": token}:
                    return
        except (URLError, OSError, ValueError):
            pass
        time.sleep(0.2)
    raise AssertionError("Packaged service did not become ready; inspect the smoke log.")


def smoke(bundle: Path, voice: bool) -> None:
    resources = bundle.resolve() / "Contents/Resources"
    python = resources / "python/bin/python3"
    app_source = resources / "app/src"
    backend_site = resources / "backend-site"
    with tempfile.TemporaryDirectory(prefix="assistant-packaged-smoke-") as work:
        root = Path(work)
        environment = {
            "PATH": str(resources / "bin") + ":/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(Path.home()),
            "PYTHONHOME": str(resources / "python"),
            "PYTHONPATH": f"{app_source}:{backend_site}",
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HOME": str(Path.home() / ".cache/huggingface"),
            "TOKENIZERS_PARALLELISM": "false",
            "LANG": "en_US.UTF-8",
        }
        port = free_port()
        payload = {
            "settings": {
                "data_dir": str(root / "data"),
                "port": port,
                "provider_mode": "demo",
                "embeddings_model": "off",
            },
            "resources": str(resources / "app"),
            "token": "packaged-instance",
        }
        with (root / "backend.log").open("wb") as log:
            for attempt in range(2):
                process = subprocess.Popen(
                    [str(python), "-m", "assistant.desktop", "supervise", "backend"],
                    env=environment,
                    cwd=root,
                    stdin=subprocess.PIPE,
                    stdout=log,
                    stderr=log,
                )
                try:
                    process.stdin.write(json.dumps(payload).encode())
                    process.stdin.close()
                    wait_ready(port, "packaged-instance", process)
                    with urlopen(f"http://127.0.0.1:{port}/", timeout=3) as response:
                        assert b"<!doctype html>" in response.read().lower()
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    connection.request("GET", "/api/v1/health")
                    assert json.loads(connection.getresponse().read())["provider_mode"] == "demo"
                    process.terminate()
                    process.wait(timeout=12)
                    connection.close()
                finally:
                    if process.poll() is None:
                        process.terminate()
                        process.wait(timeout=12)
                print(f"Packaged backend startup/restart {attempt + 1} passed", flush=True)
            # A native controller that crashes cannot run graceful child cleanup.
            code = (
                "import subprocess,sys,time,json; payload=sys.stdin.read(); "
                "p=subprocess.Popen([sys.executable,'-m','assistant.desktop','supervise',"
                "'backend'],stdin=subprocess.PIPE,stdout=sys.stderr,stderr=sys.stderr); "
                "p.stdin.write(payload.encode());p.stdin.close(); "
                "print(p.pid,flush=True);time.sleep(90)"
            )
            parent = subprocess.Popen(
                [str(python), "-c", code],
                env=environment,
                cwd=root,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            )
            parent.stdin.write(json.dumps(payload))
            parent.stdin.close()
            supervisor_pid = int(parent.stdout.readline())
            try:
                wait_ready(port, "packaged-instance", parent)
                parent.kill()
                parent.wait(timeout=5)
                end = time.monotonic() + 12
                while time.monotonic() < end:
                    try:
                        os.kill(supervisor_pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.2)
                else:
                    raise AssertionError("Supervisor survived native-controller death")
                print("Abrupt controller-death cleanup passed", flush=True)
            finally:
                if parent.poll() is None:
                    parent.kill()
                    parent.wait()
                with contextlib.suppress(ProcessLookupError):
                    os.kill(supervisor_pid, 15)
        backend_environment = environment.copy()
        if voice:
            environment["PYTHONPATH"] = f"{app_source}:{resources / 'speech-site'}:{backend_site}"
            subprocess.run(
                [
                    str(python),
                    "-c",
                    "from misaki.en import G2P; import en_core_web_sm; "
                    "g=G2P(); assert g('Hello from the Mac app')[0]; "
                    "print('Bundled English speech tokenizer and language model passed')",
                ],
                env=environment,
                cwd=root,
                check=True,
            )
            speech_port = free_port()
            with (root / "speech.log").open("wb") as log:
                process = subprocess.Popen(
                    [str(python), "-m", "assistant.desktop", "supervise", "speech"],
                    env=environment,
                    cwd=root,
                    stdin=subprocess.PIPE,
                    stdout=log,
                    stderr=log,
                )
                try:
                    process.stdin.write(
                        json.dumps({"port": speech_port, "token": "speech-instance"}).encode()
                    )
                    process.stdin.close()
                    wait_ready(speech_port, "speech-instance", process, timeout=90)
                    payload["settings"].update(
                        {
                            "speech": "local",
                            "speech_url": f"http://127.0.0.1:{speech_port}/v1",
                        }
                    )
                    proxy = subprocess.Popen(
                        [str(python), "-m", "assistant.desktop", "supervise", "backend"],
                        env=backend_environment,
                        cwd=root,
                        stdin=subprocess.PIPE,
                        stdout=log,
                        stderr=log,
                    )
                    try:
                        proxy.stdin.write(json.dumps(payload).encode())
                        proxy.stdin.close()
                        wait_ready(port, "packaged-instance", proxy)
                        # Exercise the exact public route and MP3 default used by the UI.
                        request = Request(
                            f"http://127.0.0.1:{port}/api/v1/voice/speak",
                            data=json.dumps(
                                {
                                    "text": "The Mac application audio is ready.",
                                    "voice": "af_heart",
                                    "format": "mp3",
                                }
                            ).encode(),
                            headers={
                                "Content-Type": "application/json",
                                "X-Assistant-Request": "1",
                            },
                        )
                        with urlopen(request, timeout=180) as response:
                            assert response.headers.get_content_type() == "audio/mpeg"
                            audio = response.read()
                            assert len(audio) > 1000
                        codec = resources / "bin/ffmpeg"
                        decoded = subprocess.run(
                            [
                                str(codec),
                                "-v",
                                "error",
                                "-i",
                                "pipe:0",
                                "-f",
                                "s16le",
                                "-ar",
                                "16000",
                                "-ac",
                                "1",
                                "pipe:1",
                            ],
                            input=audio,
                            capture_output=True,
                            check=True,
                            env=environment,
                        )
                        assert len(decoded.stdout) > 1600
                        for suffix, encoding in [
                            ("webm", ["-c:a", "libopus", "-f", "webm"]),
                            (
                                "m4a",
                                [
                                    "-c:a",
                                    "aac",
                                    "-f",
                                    "mp4",
                                    "-movflags",
                                    "frag_keyframe+empty_moov",
                                ],
                            ),
                        ]:
                            encoded = subprocess.run(
                                [str(codec), "-v", "error", "-i", "pipe:0", *encoding, "pipe:1"],
                                input=audio,
                                capture_output=True,
                                check=True,
                                env=environment,
                            )
                            fixture = root / f"browser-recording.{suffix}"
                            fixture.write_bytes(encoded.stdout)
                            subprocess.run(
                                [
                                    str(python),
                                    "-c",
                                    "import sys; from mlx_audio.audio_io import read; "
                                    "samples,rate=read(sys.argv[1]); "
                                    "assert samples.size>0 and rate>0",
                                    str(fixture),
                                ],
                                env=environment,
                                cwd=root,
                                check=True,
                            )
                        print(
                            "Packaged UI-route MP3 synthesis/playback decoding "
                            "and browser WebM/M4A decoding passed",
                            flush=True,
                        )
                    except Exception:
                        log.flush()
                        print(
                            (root / "speech.log").read_text(errors="replace")[-8000:],
                            file=sys.stderr,
                        )
                        raise
                    finally:
                        if proxy.poll() is None:
                            proxy.terminate()
                        proxy.wait(timeout=12)
                finally:
                    if process.poll() is None:
                        process.terminate()
                    process.wait(timeout=12)
    print("Packaged acceptance checks passed; no personal data or paid models used.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--voice", action="store_true", help="Also exercise local Kokoro speech")
    args = parser.parse_args()
    smoke(args.bundle, args.voice)


if __name__ == "__main__":
    main()
