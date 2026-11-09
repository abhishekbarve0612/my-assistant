"""Build a self-contained personal Apple Silicon app from resolved local environments.

Run using the project's Python. No dependency installer or personal configuration is
shipped. The build refuses external runtime links and never copies a checkout wholesale.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACHO = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}


def ignored(_folder: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if name in {"__pycache__", ".DS_Store", ".git", "node_modules", ".venv"}
        or name.endswith((".pyc", ".pth"))
        or name.startswith("__editable__")
    }


def copy_packages(source: Path, target: Path) -> None:
    shutil.copytree(source, target, symlinks=True, ignore=ignored)


def copy_application(source: Path, target: Path) -> None:
    for name in ("src/assistant", "src/chatty", "web/dist", "practice"):
        path = source / name
        if path.exists():
            shutil.copytree(path, target / name, symlinks=True, ignore=ignored)


def check_links(root: Path) -> None:
    root = root.resolve()
    for path in root.rglob("*"):
        if path.is_symlink():
            if os.path.isabs(os.readlink(path)) or not path.resolve().is_relative_to(root):
                raise ValueError(f"Runtime link points outside the app: {path.relative_to(root)}")
            if not path.exists():
                raise ValueError(f"Broken runtime link: {path.relative_to(root)}")


def python_info(python: Path) -> dict:
    code = (
        "import sys,sysconfig,json; print(json.dumps({'base':sys.base_p"
        "refix,'site':sysconfig.get_paths()['purelib'],'version':list(s"
        "ys.version_info[:2])}))"
    )
    return json.loads(subprocess.check_output([str(python), "-I", "-c", code], text=True))


def bundle_codec(source: Path, license_file: Path, resources: Path, name: str = "ffmpeg") -> None:
    """Keep codec discovery independent of Homebrew and the builder's environment."""
    source = source.resolve(strict=True)
    if name not in {"ffmpeg", "ffprobe"}:
        raise ValueError("Unknown codec tool")
    libraries = subprocess.check_output(["otool", "-L", str(source)], text=True)
    dependencies = [line.strip().split(" (", 1)[0] for line in libraries.splitlines()[1:]]
    external = [
        path for path in dependencies if not path.startswith(("/usr/lib/", "/System/Library/"))
    ]
    if external:
        raise ValueError("Audio codec depends on external libraries: " + ", ".join(external))
    target = resources / "bin" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    target.chmod(0o755)
    licenses = resources / "licenses" / name
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copy2(license_file, licenses / "LICENSE")
    terms = subprocess.run([str(target), "-L"], capture_output=True, text=True, check=True)
    (licenses / "FFMPEG-LICENSE.txt").write_text(terms.stdout + terms.stderr)


def sign(bundle: Path, identity: str) -> None:
    signed = 0
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as file:
                header = file.read(4)
            if header in MACHO:
                subprocess.run(
                    ["codesign", "--force", "--sign", identity, "--timestamp=none", str(path)],
                    check=True,
                    capture_output=True,
                )
                signed += 1
    subprocess.run(
        ["codesign", "--force", "--sign", identity, "--timestamp=none", str(bundle)],
        check=True,
        capture_output=True,
    )
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(bundle)], check=True)
    print(f"Signed and verified {signed} native components and the app.", flush=True)


def build(args) -> Path:
    if sys.platform != "darwin" or os.uname().machine != "arm64":
        raise SystemExit("Build this personal artifact on an Apple Silicon Mac.")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / "Personal Assistant.app"
    if bundle.exists():
        raise SystemExit(f"Output already exists: {bundle}. Choose a fresh output directory.")
    backend_info, speech_info = python_info(args.backend_python), python_info(args.speech_python)
    if backend_info["version"] != speech_info["version"]:
        raise SystemExit("Backend and speech environments must use the same Python minor version.")
    base = Path(backend_info["base"]).resolve()
    if not (base / "lib").is_dir() or base == Path("/usr"):
        raise SystemExit("A relocatable uv-managed standalone Python is required.")
    resources = bundle / "Contents/Resources"
    binary = bundle / "Contents/MacOS/PersonalAssistant"
    binary.parent.mkdir(parents=True)
    resources.mkdir()
    bundle_codec(args.ffmpeg_binary, args.ffmpeg_license, resources)
    bundle_codec(args.ffprobe_binary, args.ffprobe_license, resources, name="ffprobe")
    print("Copying standalone Python and resolved application/speech dependencies…", flush=True)
    shutil.copytree(base, resources / "python", symlinks=True, ignore=ignored)
    # A clean stdlib site-packages prevents inherited source .pth files from taking effect.
    for site in (resources / "python/lib").glob("python*/site-packages"):
        shutil.rmtree(site)
        site.mkdir()
    copy_packages(Path(backend_info["site"]), resources / "backend-site")
    copy_packages(Path(speech_info["site"]), resources / "speech-site")
    copy_application(ROOT, resources / "app")
    if not (resources / "app/web/dist/index.html").is_file():
        raise SystemExit("Build the web client first: npm --prefix web run build")
    environment = {
        "PATH": f"{resources / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(Path.home()),
        "PYTHONHOME": str(resources / "python"),
        "PYTHONPATH": f"{resources / 'app/src'}:{resources / 'backend-site'}",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    python = resources / "python/bin/python3"
    settings_schema = subprocess.check_output(
        [str(python), "-m", "assistant.desktop", "schema"], env=environment
    )
    (resources / "settings-schema.json").write_bytes(settings_schema)
    # Licenses travel with each dependency's .dist-info and the Python distribution.
    notices = resources / "THIRD-PARTY-NOTICES.txt"
    notices.write_text(
        "Personal Assistant uses Python, React, MLX Audio, MLX, Misaki,"
        " spaCy and their dependencies. Python licensing is under pytho"
        "n/. Package licenses and metadata are included in backend-site"
        "/ and speech-site/ (.dist-info directories). Web font licenses"
        " are included under app/web/dist/fonts/. Voice model licenses "
        "accompany their separately downloaded Hugging Face repositorie"
        "s. This local build is not notarized and is not an App Store r"
        "elease.\n"
        "FFmpeg is bundled under bin/ with its license/version information under licenses/ffmpeg/. "
        "The standalone binary is supplied by the imageio-ffmpeg wheel on PyPI.\n"
        "FFprobe is built from the official FFmpeg n9.0 source with static libraries; "
        "its LGPL terms and version information are under licenses/ffprobe/.\n"
    )
    (resources / "build-info.json").write_text(
        json.dumps(
            {
                "commit": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                ).strip(),
                "source_dirty": bool(
                    subprocess.check_output(
                        ["git", "status", "--porcelain"],
                        cwd=ROOT,
                        text=True,
                    ).strip()
                ),
                "desktop_sources_sha256": {
                    name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                    for name in (
                        "src/assistant/desktop.py",
                        "macos/Core.swift",
                        "macos/FocusCore.swift",
                        "macos/Focus.swift",
                        "macos/App.swift",
                        "macos/WindowChrome.swift",
                    )
                },
                "python": backend_info["version"],
                "architecture": "arm64",
                "minimum_macos": "26.0",
                "signing": "ad-hoc" if args.sign_identity == "-" else "custom",
            },
            indent=2,
        )
    )
    info = {
        "CFBundleIdentifier": "com.personal-assistant.desktop",
        "CFBundleName": "Personal Assistant",
        "CFBundleDisplayName": "Personal Assistant",
        "CFBundleExecutable": "PersonalAssistant",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "0.1.1",
        "CFBundleVersion": "2",
        "LSMinimumSystemVersion": "26.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": (
            "Personal Assistant uses the microphone when you choose push-to-talk or live voice. "
            "Local speech is processed on this Mac."
        ),
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "NSHumanReadableCopyright": "Personal Assistant — personal local build",
    }
    with (bundle / "Contents/Info.plist").open("wb") as file:
        plistlib.dump(info, file)
    icon = ROOT / "web/public/icons/icon-512.png"
    if icon.exists():
        iconset = output / "Assistant.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(
                    [
                        "sips",
                        "-z",
                        str(size * scale),
                        str(size * scale),
                        str(icon),
                        "--out",
                        str(iconset / name),
                    ],
                    check=True,
                    capture_output=True,
                )
        subprocess.run(
            [
                "iconutil",
                "-c",
                "icns",
                str(iconset),
                "-o",
                str(resources / "Assistant.icns"),
            ],
            check=True,
        )
        info["CFBundleIconFile"] = "Assistant.icns"
        info["LSApplicationCategoryType"] = "public.app-category.education"
        with (bundle / "Contents/Info.plist").open("wb") as file:
            plistlib.dump(info, file)
    print("Compiling native Mac controller…", flush=True)
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-O",
            "-target",
            "arm64-apple-macos26.0",
            "-module-cache-path",
            str(output / "swift-cache"),
            str(ROOT / "macos/Core.swift"),
            str(ROOT / "macos/FocusCore.swift"),
            str(ROOT / "macos/Focus.swift"),
            str(ROOT / "macos/WindowChrome.swift"),
            str(ROOT / "macos/App.swift"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    check_links(bundle)
    sign(bundle, args.sign_identity)
    archive = output / "Personal-Assistant-arm64.zip"
    print("Creating installation archive…", flush=True)
    subprocess.run(
        ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(bundle), str(archive)],
        check=True,
    )
    print(f"App: {bundle}\nArchive: {archive}", flush=True)
    return bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-python", type=Path, default=ROOT / ".venv/bin/python")
    parser.add_argument(
        "--speech-python",
        type=Path,
        default=Path.home() / ".local/share/uv/tools/mlx-audio/bin/python",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--ffmpeg-binary",
        type=Path,
        required=True,
        help="Portable arm64 FFmpeg executable (system-library dependencies only)",
    )
    parser.add_argument(
        "--ffmpeg-license",
        type=Path,
        required=True,
        help="License accompanying the source codec distribution",
    )
    parser.add_argument(
        "--sign-identity", default="-", help="Default: local ad-hoc signature, not notarization"
    )
    parser.add_argument(
        "--ffprobe-binary",
        type=Path,
        required=True,
        help="Portable arm64 FFprobe executable (system-library dependencies only)",
    )
    parser.add_argument(
        "--ffprobe-license",
        type=Path,
        required=True,
        help="License accompanying the probe distribution",
    )
    build(parser.parse_args())


if __name__ == "__main__":
    main()
