"""Build the offline x64 installer. Run with a Windows Python with pip and Git."""
import argparse
import hashlib
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
PYTHON = "python-3.13.17-embed-amd64.zip"
INNO = "tools.innosetup.7.1.1.zip"
LOCK = HERE / "requirements-win.lock.txt"
APP_FILES = ["pathadinai", "static", "launch.py", "VERSION.txt", "LICENSE-SoftCTM.txt", ".env.example"]


def run(*cmd, **kwargs):
    subprocess.run(cmd, check=True, **kwargs)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def acquire(path, url, expected, offline):
    if not path.exists():
        if offline:
            raise FileNotFoundError(path)
        print("Downloading", path.name, flush=True)
        with urlopen(url, timeout=120) as response, path.open("xb") as target:
            shutil.copyfileobj(response, target)
    if sha(path) != expected:
        raise ValueError(f"Unexpected SHA-256 for {path}. Remove the cached file and retry.")
    return path


def dependencies(cache, temp, runtime, offline):
    source = acquire(cache / PYTHON, f"https://www.python.org/ftp/python/3.13.17/{PYTHON}",
                     "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38", offline)
    with zipfile.ZipFile(source) as bundle:
        bundle.extractall(runtime)
    (runtime / "python313._pth").write_text("python313.zip\n.\nLib/site-packages\n../app\nimport site\n",
                                           encoding="ascii")
    wheels = cache.parent / "wheels"
    wheels.mkdir(exist_ok=True)
    spec = ["--only-binary=:all:", "--no-deps", "--require-hashes", "--platform=win_amd64",
            "--implementation=cp", "--python-version=3.13", "--abi=cp313", "-r", LOCK]
    pip = [sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check"]
    if not offline:
        run(*pip, "download", "--dest", wheels, *spec)
    packages = temp / "packages"
    run(*pip, "install", "--no-compile", "--no-index", "--no-warn-script-location",
        "--find-links", wheels, "--target", packages, *spec)
    # App-local runtime DLLs. Keep the two VCRUNTIME files from the Python distribution.
    for name in ("msvcp140.dll", "msvcp140_1.dll"):
        shutil.copy2(packages / name, runtime)

    def skip(path, names):
        rel = Path(path).relative_to(packages)
        excluded = {"__pycache__", "tests", "test", "benchmarks"}
        if not rel.parts:
            excluded.update({"Scripts", "bin", "Include", "share"})
            excluded.update(name for name in names if name.lower().endswith((".dll", ".whl")))
        if rel.as_posix() == "onnxruntime":
            excluded.add("datasets")
        if rel.as_posix() == "skimage/data":
            excluded.update(name for name in names if not name.endswith((".py", ".pyi", ".txt")))
        excluded.update(name for name in names if name.endswith((".lib", ".pdb", ".onnx")))
        return excluded

    shutil.copytree(packages, runtime / "Lib/site-packages", ignore=skip)


def stage_app(temp, stage):
    # Archive only committed application assets. Never walk the working data directory.
    archive = temp / "application.zip"
    run("git", "archive", "--format=zip", "-o", archive, "HEAD", "--", *APP_FILES, cwd=REPO)
    app = stage / "app"
    with zipfile.ZipFile(archive) as source:
        for item in source.namelist():
            if item.endswith("/") or item in APP_FILES:
                continue
            if not (item.startswith(("pathadinai/", "static/")) and
                    Path(item).suffix in {".py", ".yaml", ".html", ".js", ".css", ".txt"}):
                raise ValueError(f"Unexpected application file {item}")
        source.extractall(app)
    template = app / ".env.example"
    settings = template.read_text(encoding="utf-8").split("# Optional location for saved data")[0]
    if any(line.partition("=")[2].strip() for line in settings.splitlines() if not line.startswith("#")):
        raise ValueError("The settings template must have empty values")
    template.write_text("# Restart Pathadin AI after editing this file.\n" + settings, encoding="utf-8")
    shutil.copy2(HERE / "launcher/desktop.py", app)
    shutil.copy2(HERE / "NOTICES.txt", stage)
    version = (app / "VERSION.txt").read_text(encoding="ascii").strip()
    if f'AssemblyFileVersion("{version}.0")' not in (HERE / "launcher/Pathadin.cs").read_text(encoding="utf-8"):
        raise ValueError("Update the C# launcher version to match VERSION.txt")
    return version


def build(work, output, offline, qa):
    cache = work / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    inno = acquire(cache / INNO,
                   "https://api.nuget.org/v3-flatcontainer/tools.innosetup/7.1.1/tools.innosetup.7.1.1.nupkg",
                   "116cc1548c861f2f9bb9aef9b3017ed834e49804b6435853a8b6ba2e8f76ba67", offline)
    with tempfile.TemporaryDirectory(prefix="pack-", dir=work) as sandbox:
        temp = Path(sandbox)
        art, stage = temp / "art", temp / "stage"
        with zipfile.ZipFile(inno) as tools:
            tools.extractall(temp / "inno")
        compiler = temp / "inno/tools/ISCC.exe"
        version = stage_app(temp, stage)
        dependencies(cache, temp, stage / "runtime", offline)
        csc = [CSC, "/nologo", "/codepage:65001", "/platform:x64", "/r:System.Drawing.dll"]
        run(*csc, "/target:exe", f"/out:{temp / 'Branding.exe'}", HERE / "Branding.cs")
        run(temp / "Branding.exe", art)
        launcher = stage / "Pathadin AI.exe"
        run(*csc, "/target:winexe", "/r:System.Windows.Forms.dll", f"/win32icon:{art / 'Pathadin.ico'}",
            f"/out:{launcher}", HERE / "launcher/Pathadin.cs")
        run(launcher, "--self-test", timeout=140)
        options = [compiler, "--quiet", "--no-ide-signtools", f"--define=Stage={stage}",
                   f"--define=Art={art}", f"--define=Release={version}"]
        if qa:
            # Exercise the same staged files without altering the user's profile.
            run(*options, "--define=Testing", "--no-compression", f"--output-dir={temp}",
                "--output-filename=TestSetup", HERE / "Pathadin.iss")
            run(sys.executable, HERE / "verify.py", temp / "TestSetup.exe", stage)
        print("Compressing installer", flush=True)
        run(*options, f"--output-dir={output}", HERE / "Pathadin.iss")
        setup = output / f"Pathadin-AI-{version}-Setup-x64.exe"
        setup.with_suffix(".exe.sha256").write_text(f"{sha(setup)}  {setup.name}\n", encoding="ascii")
        print(setup, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "PathadinBuild")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="Use only verified cached downloads")
    parser.add_argument("--qa", action="store_true", help="Test install, reinstall, launch and uninstall")
    args = parser.parse_args()
    build(args.work.resolve(), args.output.resolve(), args.offline, args.qa)
