"""Launch Pathadin on macOS or build a local Finder bundle using this venv."""
from __future__ import annotations

import argparse
import ast
import importlib
from pathlib import Path
import os
import platform
import plistlib
import runpy
import shlex
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
APP = "Pathadin Workspace"
LAUNCHER = "PathadinWorkspace"
CORE = ("PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtSvg",
        "PIL.Image", "numpy", "scipy", "skimage", "pydantic", "fastapi", "httpx")
EXTENSIONS = {"OpenSlide": ("openslide",), "Philips iSyntax": ("isyntax",),
              "ONNX inference": ("onnx", "onnxruntime")}
HELP = "Use a macOS virtual environment with matching local wheels. See mac/README.md."


def host():
    if sys.platform != "darwin":
        raise RuntimeError("Run this command on the Mac that will use Pathadin.")
    if sys.version_info < (3, 11) or sys.prefix == sys.base_prefix:
        raise RuntimeError("Run with a Python 3.11+ virtual environment. " + HELP)
    if not (ROOT / "desktop_main.py").is_file() or not (ROOT / "pathadinai" / "slide.py").is_file():
        raise RuntimeError("Keep the mac folder beside desktop_main.py and the pathadinai package.")
    print("macOS", platform.mac_ver()[0], platform.machine(), "Python", platform.python_version())


def check(full=False, quick=False):
    """Report optional capabilities separately, without opening any slides."""
    for module in CORE[:4] if quick else CORE:
        try:
            importlib.import_module(module)
        except Exception as exc:
            raise RuntimeError(f"Cannot load {module}. {HELP}\n{exc}") from exc
    from PySide6.QtCore import QLibraryInfo
    qt = Path(QLibraryInfo.path(QLibraryInfo.PluginsPath))
    if not (qt / "platforms" / "libqcocoa.dylib").is_file():
        raise RuntimeError("The Qt Cocoa platform plugin is missing. " + HELP)
    if quick:
        return
    unavailable = []
    for name, modules in EXTENSIONS.items():
        try:
            for module in modules:
                importlib.import_module(module)
            if name == "Philips iSyntax":
                from isyntax import ISyntax
            if name == "ONNX inference":
                from onnxruntime import get_available_providers
                if "CPUExecutionProvider" not in get_available_providers():
                    raise RuntimeError("CPU execution provider missing.")
            print("Available", name)
        except Exception as exc:
            unavailable.append(name)
            print("Unavailable", name, str(exc), file=sys.stderr)
    if full and unavailable:
        raise RuntimeError("Missing requested capabilities. " + HELP)
    try:
        # Import as a module, without entering main() or opening the app.
        importlib.import_module("desktop_main")
    except Exception as exc:
        raise RuntimeError(f"Desktop import failed. {HELP}\n{exc}") from exc


def source_files(root):
    """Follow local Python imports and include the worker and engine resources."""
    pending = ["desktop_main", "offline"]
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        path = root / (name + ".py")
        if not path.is_file():
            raise FileNotFoundError(path)
        yield path
        tree = ast.parse(path.read_bytes(), filename=str(path))
        for node in ast.walk(tree):
            modules = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                       else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for module in modules:
                key = module.split(".", 1)[0]
                if key not in sys.stdlib_module_names and (root / (key + ".py")).is_file():
                    pending.append(key)
    yield from (root / "pathadinai").glob("*.py")
    yield from (root / "pathadinai" / "profiles").glob("*.yaml")
    yield root / "mac" / "pathadin.py"
    # Private builds include only the curated payload, never training data or slides.
    model = root / "ready_models" / "testisai-pyramid-9"
    if model.is_dir():
        for name in ("model.onnx", "recipe.json", "model.sha256", "NOTICE.txt", "LICENSE-Lunit.txt"):
            yield model / name
    for extra in ("LICENSE-SoftCTM.txt", "VERSION.txt", "NOTICES.txt", "mac/README.md"):
        path = root / extra
        if path.is_file():
            yield path


def shell(interpreter):
    # Preserve the virtual environment path rather than dereferencing its Python symlink.
    return """#!/bin/sh
set -eu
PY=""" + shlex.quote(interpreter) + """
APP_RESOURCES=$(CDPATH= cd -P "$(dirname "$0")/../Resources" && pwd)
if [ ! -x "$PY" ]; then
    /usr/bin/osascript -e 'display alert "Pathadin Workspace" message "The local Python environment is missing. Rebuild the app with mac/pathadin.py."'
    exit 1
fi
unset PYTHONHOME PYTHONPATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
exec "$PY" -I -B "$APP_RESOURCES/app/mac/pathadin.py" run "$@"
"""


def assemble(root, bundle, interpreter):
    contents = bundle / "Contents"
    mac = contents / "MacOS"
    payload = contents / "Resources" / "app"
    mac.mkdir(parents=True)
    for source in source_files(root):
        if source.resolve() != source or not source.is_file():
            raise RuntimeError(f"Use regular files from the unpacked source archive. Check {source.name}.")
        target = payload / source.relative_to(root)
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, target)
    binary = mac / LAUNCHER
    binary.write_text(shell(interpreter), encoding="utf-8", newline="\n")
    binary.chmod(0o755)
    info = dict(CFBundleExecutable=LAUNCHER, CFBundleName=APP, CFBundleDisplayName=APP,
                CFBundlePackageType="APPL", CFBundleIdentifier="local.pathadin.workspace",
                CFBundleInfoDictionaryVersion="6.0", CFBundleShortVersionString="0.5.1",
                CFBundleVersion="6", NSHighResolutionCapable=True)
    with (contents / "Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)


def build(destination):
    target = destination.expanduser().absolute()
    if target.suffix != ".app" or target.exists() or target.is_symlink():
        raise RuntimeError("Choose a new, unused output path ending in .app.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pathadin-build-") as tmp:
        stage = Path(tmp) / target.name
        assemble(ROOT, stage, os.path.abspath(sys.executable))
        if target.exists() or target.is_symlink():
            raise RuntimeError("Output path is already occupied.")
        stage.rename(target)
    print("Created local app", target)
    print("Keep this virtual environment in place", sys.prefix)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "build"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--full", action="store_true", help="Require OpenSlide, iSyntax and ONNX.")
        if name == "build":
            cmd.add_argument("--output", type=Path, default=ROOT / "build" / (APP + ".app"))
    launch = commands.add_parser("run")
    launch.add_argument("files", nargs="*")
    commands.add_parser("test")
    args = parser.parse_args()
    host()
    sys.path.insert(0, str(ROOT))
    import offline
    offline.enable()
    if args.command in ("run", "test"):
        check(quick=True)
        entry = ROOT / "desktop_main.py"
        sys.argv = [str(entry)] + (["--self-test"] if args.command == "test" else args.files)
        runpy.run_path(str(entry), run_name="__main__")
    else:
        check(args.full)
        if args.command == "build":
            build(args.output)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ImportError, OSError) as exc:
        sys.exit(f"Pathadin Workspace\n{exc}")
