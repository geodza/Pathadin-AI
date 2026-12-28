"""Curated offline models. The private payload is outside the public source tree."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import zipfile

from offline import local_path

V9_KEY = "testisai-pyramid-9"
V9_ID = "ca68a21d991993e929a1ea4d"
V9_SHA256 = "258fd14ce4722b9e3b2a6242ab81a36c0c2bfa1a27da96b20c4f2c46e5563eb5"
V9_NOTICE_HASHES = {
    "NOTICE.txt": "9c879da4d5353a60a48317e2fdfa6c1dd3d445a4891633d8be92a2a4a2d961bc",
    "LICENSE-Lunit.txt": "8ab2f5880d89ccdfe5373cc9a5b60b2054498abc21b91aa96f9c3b97aac12871",
}
V9_SCORE = 0.36
V9_PRIMARY = 5
V9_COLORS = ("#0678dc", "#dc234c", "#009965", "#d98600", "#7939c7")
V9_LABELS = ("Spermatogonia", "Primary spermatocyte", "Spermatide", "Spermatozoa", "Sertoli cell")
V9_FIELD_UM = 204.8
_FILES = {"model.onnx": 44_991_049, "recipe.json": 65536, "NOTICE.txt": 65536, "LICENSE-Lunit.txt": 65536}
_BUNDLED = Path(__file__).resolve().parent / "ready_models" / V9_KEY


def v9_profile(manifest):
    """Match the weights and complete canonical recipe, never just a display name."""
    from pathadinai.local_models import identity
    return (manifest.get("id") == V9_ID and manifest.get("sha256") == {"model.onnx": V9_SHA256}
            and identity(manifest) == V9_ID)


def _notices(folder):
    import model_store as store
    result = {}
    for name, digest in V9_NOTICE_HASHES.items():
        path = store._child(folder, name)
        if not path.is_file() or path.stat().st_size > _FILES[name]:
            raise ValueError(f"TestisAI V9 · Missing {name}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"TestisAI V9 · Check {name}")
        result[name] = data
    return result


def v9_notices():
    return _notices(local_path(_BUNDLED))


def bundled():
    """Lightweight availability check. Full verification precedes every activation."""
    try:
        folder = local_path(_BUNDLED)
        return all((folder / f).is_file() for f in _FILES)
    except (OSError, ValueError):
        return False


def _from_zip(path, dest):
    """Accept the two original Pyramid archives or Start kit. Never extract other entries."""
    if path.stat().st_size > 256 * 1024**2:
        raise ValueError("Select the original TestisAI V9 ZIP.")
    with zipfile.ZipFile(path) as archive:
        files = archive.namelist()
        prefixes = [p for p in ("TestisAI_Pyramid_9/Pathadin/", "TestisAI_V9_Start/V9/", "V9/", "")
                    if all(files.count(p + name) == 1 for name in _FILES)]
        if len(prefixes) != 1:
            raise ValueError("Select the original TestisAI V9 ZIP or recipe.json.")
        for name, limit in _FILES.items():
            entry = archive.getinfo(prefixes[0] + name)
            if (not 0 < entry.file_size <= limit or entry.flag_bits & 1
                    or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise ValueError(f"Invalid TestisAI V9 file · {name}")
            with archive.open(entry) as stream, (dest / name).open("xb") as out:
                while data := stream.read(1024 * 1024):
                    if out.tell() + len(data) > limit:
                        raise ValueError(f"Oversized file · {name}")
                    out.write(data)


def _install(folder):
    import model_store as store
    # Match the saved settings and pin the checksum before opening the ONNX graph.
    notices = _notices(folder)
    _, spec, _ = store.read_recipe(store._child(folder, "recipe.json"))
    expected = store._verified(spec, {"model.onnx": V9_SHA256}, None)
    if not v9_profile(expected):
        raise ValueError("TestisAI V9 · The recipe does not match Pyramid 9 + V2.")
    if store._child(folder, "model.onnx").stat().st_size != _FILES["model.onnx"]:
        raise ValueError("TestisAI V9 · Check model.onnx")
    with tempfile.TemporaryDirectory(dir=store._root(), prefix="v9-") as tmp:
        stage = Path(tmp) / "entry"
        stage.mkdir()
        manifest = store.stage_files(folder, spec, expected, stage)
        for name, data in notices.items():
            (stage / name).write_bytes(data)
        store._probe(stage, manifest)
        return store._commit(stage, manifest)


def activate(key, source=None):
    """Select a trusted local snapshot or import a checksum-pinned private copy."""
    import model_store as store
    if key != V9_KEY:
        raise ValueError("Unknown catalogue entry.")
    if source is None:
        for hidden in (False, True):
            try:
                entry = store._inspect(V9_ID, True, hidden=hidden)
                if v9_profile(entry):
                    if bundled():
                        try:
                            _notices(store._directory(V9_ID))
                        except (OSError, ValueError):
                            break
                    return store.restore(V9_ID) if hidden else entry
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return _install(local_path(_BUNDLED))
    path = local_path(source)
    if path.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory(prefix="pathadin-v9-") as tmp:
            _from_zip(path, Path(tmp))
            return _install(Path(tmp))
    if path.name.lower() != "recipe.json":
        raise ValueError("Select TestisAI V9 recipe.json or the original ZIP.")
    return _install(path.parent)


def center_rect(dimensions, mpp, view=None):
    """A single detector field about the current viewport centre in level-zero pixels."""
    if not all(mpp):
        raise ValueError("Calibrate both axes first.")
    size = [min(n, max(1, round(V9_FIELD_UM / step))) for n, step in zip(dimensions, mpp)]
    center = view[:2] if view else [n / 2 for n in dimensions]
    return [min(n - span, max(0, round(c - span / 2)))
            for n, span, c in zip(dimensions, size, center)] + size
