"""Exercise the isolated test build created by build.py --qa."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def verify(setup, stage):
    root = setup.parent
    if setup.name != "TestSetup.exe" or stage != root / "stage" or not root.name.startswith("pack-"):
        raise ValueError("Expected the temporary QA installer")
    home = root / "User"
    target = home / "Programs" / "Стёкла Pathadin AI"
    data = home / "Pathadin AI" / "data"
    data.mkdir(parents=True)
    env = dict(os.environ, LOCALAPPDATA=str(home), PATHADINAI_DATA=str(data),
               TEMP=str(root), TMP=str(root), PYTHON_DOTENV_DISABLED="1")
    sentinel = data / "keep.txt"
    sentinel.write_bytes(b"saved study")
    common = ["/SP-", "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]

    def invoke(exe, name, *args):
        log = root / (name + ".log")
        print(name, flush=True)
        try:
            subprocess.run([exe, *common, f"/LOG={log}", *args], cwd=root,
                           env=env, check=True, timeout=300)
        except subprocess.SubprocessError:
            if log.exists():
                print(log.read_text(encoding="utf-8-sig", errors="replace")[-2000:])
            raise

    invoke(setup, "Install", f"/DIR={target}", "/LANG=russian", "/TASKS=desktopicon")
    launcher = target / "Pathadin AI.exe"
    links = target / "TestLinks"
    if not (links / "Desktop/Pathadin AI.lnk").exists() or len(list((links / "Programs").rglob("*.lnk"))) != 2:
        raise RuntimeError("Shortcut check failed")
    # Prove a reinstall restores a missing application file and preserves unmanaged files.
    marker = target / "keep.txt"
    marker.write_bytes(b"local")
    (target / "app/static/index.html").unlink()
    invoke(setup, "Reinstall", f"/DIR={target}", "/LANG=russian", "/TASKS=desktopicon")
    for item in stage.rglob("*"):
        if item.is_file() and digest(item) != digest(target / item.relative_to(stage)):
            raise RuntimeError(f"Payload mismatch for {item}")
    print("Checking installed backend", flush=True)
    subprocess.run([launcher, "--self-test"], env=env, check=True, timeout=140)
    subprocess.run([target / "runtime/python.exe", "-B", "-c", """
import numpy as np
from onnx import helper, TensorProto
from pathadinai.local_runtime import _session
from scipy import ndimage
from skimage import measure
v = lambda k: helper.make_tensor_value_info(k, TensorProto.FLOAT, [2])
graph = helper.make_graph([helper.make_node('Relu', ['x'], ['y'])], 'cpu', [v('x')], [v('y')])
model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
session = _session(model.SerializeToString(), 'cpu')
out = session.run(None, {'x': np.array([-1, 1], np.float32)})[0]
np.testing.assert_equal(out, [0, 1])
"""], env=env, check=True, timeout=90)
    invoke(target / "unins000.exe", "Uninstall")
    deadline = time.monotonic() + 40
    while (target / "unins000.exe").exists() and time.monotonic() < deadline:
        time.sleep(0.25)
    if sentinel.read_bytes() != b"saved study" or marker.read_bytes() != b"local":
        raise RuntimeError("Unmanaged files were changed")
    remaining = [p for p in target.rglob("*") if p.is_file() and p != marker]
    if remaining:
        raise RuntimeError(f"Installed files left behind: {remaining[:5]}")
    print("Install, repair, launch, ONNX and uninstall passed", flush=True)


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
