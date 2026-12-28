"""Local Pathadin model library. Originals are only opened for reading.

Imports use a private, content-addressed snapshot. Removing an entry hides the
local copy from use, keeping the original files and completed results intact.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import zipfile

from offline import data_root, local_path
import ready_models


DENSE = ("classification", "segmentation")
COLOUR = "colour-centroid"
_MAX_RECIPE = 65536
_DEVICES = {}
PACKAGE = "pathadin-model/1"
PACKAGE_SUFFIX = ".pathadin-model.zip"
_V9_NOTICES = ("NOTICE.txt", "LICENSE-Lunit.txt")


def device_for(model_id):
    """Preferences stay in this process and are never taken from an imported file."""
    return _DEVICES.get(model_id, "cpu")


def cuda_candidate():
    """Listing the runtime providers does not enable CUDA or run a GPU workload."""
    try:
        import onnxruntime as ort
        return "CUDAExecutionProvider" in ort.get_available_providers()
    except (ImportError, OSError, RuntimeError):
        return False


def select_device(model_id, device):
    if device not in ("cpu", "cuda"):
        raise ValueError("Choose CPU or CUDA.")
    if device == "cpu":
        _DEVICES.pop(model_id, None)
        return device
    manifest = _inspect(model_id, True)
    if manifest["format"] == COLOUR:
        raise ValueError("The RGB classifier runs on CPU.")
    from pathadinai.local_runtime import _cuda_works
    if not cuda_candidate() or not _cuda_works():
        raise ValueError("CUDA is unavailable. Check the installed ONNX Runtime and NVIDIA driver or choose CPU.")
    # Validate the selected graph too. Driver checks alone cannot prove this
    # particular model will open and return a compatible output.
    _probe(_directory(model_id), manifest, "cuda")
    _DEVICES[model_id] = "cuda"
    return device


def _root():
    root = data_root() / "models"
    if local_path(root) != root:
        raise ValueError("The model library must be a local directory.")
    root.mkdir(exist_ok=True, parents=True)
    return root


def _child(folder, name):
    path = folder / name
    if local_path(path) != path:
        raise ValueError("Use direct local model files and directories.")
    return path


def _directory(key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{24}", key):
        raise ValueError("Invalid model ID.")
    return _child(_root(), key)


def _colour_spec(recipe):
    from pathadinai.local_models import Detector

    labels = recipe.get("labels")
    name = recipe.get("name")
    if not isinstance(name, str) or not name.strip() or not isinstance(labels, list) or not all(
        isinstance(v, str) and v.strip() for v in labels
    ):
        raise ValueError("Provide a model name and plain class labels.")
    Detector.names(labels)
    Detector.text(name)
    counts, centres = recipe["examples"], recipe["centres"]
    if (not isinstance(name, str) or not name or len(name) > 80 or not isinstance(labels, list)
            or not 2 <= len(labels) <= 32 or not isinstance(counts, list)
            or not isinstance(centres, list) or len(centres) != len(labels)
            or len(counts) != len(labels) or not all(type(c) is int and c > 0 for c in counts)
            or sum(counts) > 256 or not re.fullmatch("[0-9a-f]{64}", recipe["training_digest"])
            or any(not isinstance(row, list) or len(row) != 30 or
                   any(type(v) not in (int, float) or not 0 <= v <= 1 for v in row) for row in centres)):
        raise ValueError("Invalid RGB classifier.")
    spec = dict(format=COLOUR, version="1", name=name, labels=labels, examples=counts,
                centres=centres, training_digest=recipe["training_digest"])
    if spec != recipe:
        raise ValueError("Unrecognised RGB classifier data.")
    return spec


def _spec(recipe):
    from pathadinai import local_models as models

    if not isinstance(recipe, dict):
        raise ValueError("Expected a JSON object with model settings.")
    spec = dict(recipe)
    fmt = spec.get("format")
    if fmt == COLOUR:
        return _colour_spec(spec)
    if fmt == "softctm":
        if spec != models.SOFT and spec != {"format": "softctm"}:
            raise ValueError("Use the original SoftCTM 20× model settings.")
        return dict(models.SOFT)
    if spec.pop("file", "model.onnx") != "model.onnx":
        raise ValueError("Use model.onnx beside the recipe.")
    options = {}
    for key, allowed in (("channel_order", ("RGB", "BGR")), ("layout", ("NCHW", "NHWC"))):
        if key in spec:
            if spec[key] not in allowed:
                raise ValueError(f"Expected {key} in {allowed}.")
            options[key] = spec.pop(key)
    if fmt == "segmentation" and "output_layout" in spec:
        if spec["output_layout"] not in ("NCHW", "NHWC"):
            raise ValueError("Choose NCHW or NHWC for the segmentation output.")
        options["output_layout"] = spec.pop("output_layout")
    if fmt == "yolo" and "objectness" in spec:
        if type(spec["objectness"]) is not bool:
            raise ValueError("Objectness must be true or false.")
        options["objectness"] = spec.pop("objectness")
    if fmt in ("xyxy", "yolo") and "coordinates" in spec:
        if spec["coordinates"] not in ("pixels", "normalized"):
            raise ValueError("Choose input pixels or normalized coordinates.")
        options["coordinates"] = spec.pop("coordinates")
    if fmt in DENSE:
        output = spec.pop("output", "logits")
        if output not in ("logits", "probabilities"):
            raise ValueError("Select logits or probabilities.")
        # Reuse the detector schema for names, calibration, labels and RGB settings.
        spec["format"] = "xyxy"
    normalized = models.Detector.model_validate(spec).model_dump(mode="json")
    if fmt in DENSE:
        n = len(normalized["labels"])
        if n < 2:
            raise ValueError("Enter at least two class names, in output order.")
        if fmt == "segmentation" and n * normalized["edge"] ** 2 > 32_000_000:
            raise ValueError("The segmentation output exceeds 32 million values per tile.")
        normalized.update(format=fmt, output=output)
    # Do not add defaults to pre-existing manifests. Their IDs must not change.
    return dict(normalized, file="model.onnx", **options)


def _json_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate settings in a model manifest.")
    return value


def read_recipe(model_path):
    from pathadinai.local_models import identity

    if not model_path:
        raise ValueError("Select a trusted local model manifest or recipe.")
    path = local_path(model_path)
    if path.is_dir():
        path = _child(path, "manifest.json")
    if path.suffix.lower() != ".json" or not path.is_file() or path.stat().st_size > _MAX_RECIPE:
        raise ValueError("Select a local model recipe up to 64 KiB.")
    raw = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_json_object)
    if not isinstance(raw, dict):
        raise ValueError("Expected a JSON object with model settings.")
    saved = "id" in raw or "sha256" in raw
    if saved and (raw.get("id") != identity(raw) or not isinstance(raw.get("sha256"), dict)):
        raise ValueError("Model settings were altered or are incomplete.")
    spec = _spec({k: v for k, v in raw.items() if k not in ("id", "sha256")})
    if (spec["format"] == COLOUR and not saved) or (saved and dict(
        spec, id=raw["id"], sha256=raw["sha256"]
    ) != raw):
        raise ValueError("The model does not match the saved settings.")
    return path.parent, spec, raw if saved else None


def _files(spec):
    from pathadinai.local_models import SOFT_FILES
    return SOFT_FILES if spec["format"] == "softctm" else (() if spec["format"] == COLOUR else ("model.onnx",))


def _verified(spec, hashes, saved):
    from pathadinai.local_models import identity, SOFT_SHA
    if spec["format"] == "softctm" and hashes != SOFT_SHA:
        raise ValueError("Select the original SoftCTM 20× detector and tissue pair.")
    manifest = dict(spec, sha256=hashes)
    manifest["id"] = identity(manifest)
    if saved is not None and saved != manifest:
        raise ValueError("Model weights or settings differ from the saved manifest.")
    return manifest


def stage_files(folder, spec, saved, stage, source=None):
    """Snapshot before validation. Only fixed filenames can enter the library."""
    from pathadinai import local_models as models
    hashes = {}
    for name in _files(spec):
        path = source if source is not None else _child(folder, name)
        if not path.is_file() or not 0 < path.stat().st_size <= models.LIMIT:
            raise ValueError(f"Provide a nonempty {name} up to 1 GiB.")
        digest = hashlib.sha256()
        with path.open("rb") as src, (stage / name).open("xb") as dst:
            while block := src.read(1024 * 1024):
                if dst.tell() + len(block) > models.LIMIT:
                    raise ValueError("ONNX files must be at most 1 GiB each.")
                digest.update(block)
                dst.write(block)
        hashes[name] = digest.hexdigest()
    manifest = _verified(spec, hashes, saved)
    for name in hashes:
        models.validate_file(stage / name)
    return manifest


def _inspect(key, verify, hidden=False):
    from pathadinai.local_models import sha, LIMIT
    folder = _directory(key)
    if _child(folder, ".hidden").exists() != hidden:
        raise ValueError("This model has been removed.")
    _, spec, saved = read_recipe(folder)
    if not saved or saved["id"] != key:
        raise ValueError("Model file or settings changed. Import it again.")
    hashes = {}
    for name in _files(spec):
        path = _child(folder, name)
        if not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
            raise ValueError("A model file is missing or damaged.")
        hashes[name] = sha(path) if verify else saved["sha256"][name]
    return _verified(spec, hashes, saved)


def resolve(model_id):
    """Verify every model file before returning the selected manifest."""
    _inspect(model_id, True)
    return _directory(model_id) / "manifest.json"


def list_models(*, hidden=False):
    rows = []
    for path in _root().iterdir():
        if not re.fullmatch("[0-9a-f]{24}", path.name):
            continue
        try:
            rows.append(_inspect(path.name, False, hidden))
        except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError):
            continue
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["id"]))


def remove(model_id):
    folder = _directory(model_id)
    if folder.is_dir():
        _child(folder, ".hidden").touch(exist_ok=True)
        _DEVICES.pop(model_id, None)


def restore(model_id):
    """Re-enable only an intact, previously hidden snapshot."""
    manifest = _inspect(model_id, True, hidden=True)
    _child(_directory(model_id), ".hidden").unlink()
    return manifest


def _rename_snapshot(source, target):
    """Windows can briefly lock a newly verified ONNX directory after probing."""
    import time
    for delay in (.05, .1, .2, .4, None):
        try:
            return source.rename(target)
        except PermissionError as exc:
            if (delay is None or getattr(exc, "winerror", None) not in (5, 32, 33)
                    or target.exists()):
                raise
            time.sleep(delay)


def _commit(stage, manifest):
    target = _directory(manifest["id"])
    payload = json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if len(payload) > _MAX_RECIPE:
        raise ValueError("Model settings exceed 64 KiB.")
    (stage / "manifest.json").write_bytes(payload)
    if target.exists():
        _child(target, ".hidden").unlink(missing_ok=True)
        try:
            existing = _inspect(manifest["id"], True)
            # A previously attached bare ONNX can now receive its verified notices.
            if _is_v9(manifest) and (stage / "NOTICE.txt").is_file():
                for name in _V9_NOTICES:
                    notice = _child(target, name)
                    if not notice.exists():
                        with notice.open("xb") as dest:
                            dest.write((stage / name).read_bytes())
                ready_models._notices(target)
            return existing
        except (ValueError, OSError, KeyError, TypeError):
            # Preserve the damaged entry and any unknown files during repair.
            with tempfile.TemporaryDirectory(dir=_root(), prefix="repair-") as tmp:
                backup = Path(tmp).with_name("damaged-" + Path(tmp).name)
                _rename_snapshot(target, backup)
                try:
                    _rename_snapshot(stage, target)
                except OSError:
                    _rename_snapshot(backup, target)
                    raise
    else:
        _rename_snapshot(stage, target)
    return manifest


def _probe(stage, manifest, device="cpu"):
    if manifest["format"] == COLOUR:
        return
    from PIL import Image
    from methods import DenseRuntime, detector_runtime
    factory = DenseRuntime if manifest["format"] in DENSE else detector_runtime
    runner = factory(stage, manifest, device)
    runner.predict(Image.new("RGB", (manifest["edge"],) * 2, "white"))


def attach(path, recipe=None):
    """Import a trusted package, Pathadin manifest, SoftCTM pair or configured ONNX file."""

    source = None
    path = local_path(path)
    if recipe is None and path.suffix.lower() == ".zip":
        return import_package(path)
    if recipe is None and path.name.lower() == "cell_detection_20x.onnx":
        recipe = {"format": "softctm"}
    if recipe is None:
        folder, spec, saved = read_recipe(path)
    else:
        folder, spec, saved = path.parent, _spec(recipe), None
        if spec["format"] == COLOUR or path.suffix.lower() != ".onnx":
            raise ValueError("Select a local ONNX file.")
        if spec["format"] != "softctm":
            source = path
        elif path.name.lower() != "cell_detection_20x.onnx":
            raise ValueError("Select cell_detection_20x.onnx beside tissue_sgm.onnx.")
    with tempfile.TemporaryDirectory(dir=_root(), prefix="import-") as tmp:
        stage = Path(tmp) / "entry"
        stage.mkdir()
        manifest = stage_files(folder, spec, saved, stage, source)
        if _is_v9(manifest) and any(_child(folder, name).exists() for name in _V9_NOTICES):
            # Keep original sidecars when using the generic recipe/ONNX importer.
            for name, data in ready_models._notices(folder).items():
                (stage / name).write_bytes(data)
        _probe(stage, manifest)
        return _commit(stage, manifest)


def _license():
    from pathadinai import local_models
    path = Path(local_models.__file__).resolve().parents[1] / "LICENSE-SoftCTM.txt"
    if not path.is_file() or path.stat().st_size > _MAX_RECIPE:
        raise ValueError("Restore LICENSE-SoftCTM.txt beside the Pathadin engine before packaging SoftCTM.")
    return path.read_text(encoding="utf-8").encode("utf-8")


def _is_v9(manifest):
    # Display names, IDs and recipes can change without altering the weights.
    return manifest["sha256"].get("model.onnx") == ready_models.V9_SHA256


def _verify_notices(notices):
    if not isinstance(notices, dict) or set(notices) != set(_V9_NOTICES):
        raise ValueError("Both TestisAI V9 notices are required.")
    for name in _V9_NOTICES:
        data = notices[name]
        if (not isinstance(data, bytes) or not 0 < len(data) <= _MAX_RECIPE
                or hashlib.sha256(data).hexdigest() != ready_models.V9_NOTICE_HASHES[name]):
            raise ValueError(f"Incorrect TestisAI V9 notice: {name}.")
    return notices


def _export_v9_notices(folder):
    try:
        if any(_child(folder, name).exists() for name in _V9_NOTICES):
            return ready_models._notices(folder)
        return _verify_notices(ready_models.v9_notices())
    except OSError as exc:
        raise ValueError("Restore the original TestisAI V9 notices before exporting.") from exc


def _member(name, size):
    info = zipfile.ZipInfo(name)
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    info.file_size = size
    return info


def _copy_stream(src, dest, length):
    digest = hashlib.sha256()
    remaining = length
    while remaining:
        block = src.read(min(1024 * 1024, remaining))
        if not block:
            raise ValueError("Incomplete package member.")
        remaining -= len(block)
        dest.write(block)
        digest.update(block)
    if src.read(1):
        raise ValueError("A model file changed size.")
    return digest.hexdigest()


def export_package(model_id, destination):
    """Write a versioned uncompressed ZIP using fixed names and no original paths."""
    path = local_path(destination)
    if path.suffix.lower() != ".zip" or path.is_relative_to(_root()):
        raise ValueError("Select a ZIP outside the model library.")
    if path.exists():
        raise ValueError("Choose a new model package filename.")
    manifest = _inspect(model_id, True)
    source = _directory(model_id)
    meta = {"format": PACKAGE, "model_id": model_id}
    text = {"package.json": json.dumps(meta, sort_keys=True).encode(),
            "manifest.json": json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":"), allow_nan=False).encode("utf-8")}
    if manifest["format"] == "softctm":
        text["LICENSE-SoftCTM.txt"] = _license()
    elif _is_v9(manifest):
        text.update(_export_v9_notices(source))
    # Exclusive creation protects existing exports, slides and study files.
    stream = path.open("xb")
    try:
        with stream, zipfile.ZipFile(stream, mode="w", compression=zipfile.ZIP_STORED,
                                     allowZip64=False) as archive:
            for name, payload in text.items():
                archive.writestr(_member(name, len(payload)), payload)
            for name in _files(manifest):
                file = _child(source, name)
                length = file.stat().st_size
                with file.open("rb") as src, archive.open(_member(name, length), "w") as dest:
                    digest = _copy_stream(src, dest, length)
                if digest != manifest["sha256"][name]:
                    raise ValueError("The weights changed during export. Check the original model.")
    except BaseException:
        stream.close()
        path.unlink(missing_ok=True)
        raise
    return path


def _check_archive(stream):
    """Bound ZIP central directory allocation before constructing ZipFile."""
    from pathadinai.local_models import LIMIT

    size = stream.seek(0, os.SEEK_END)
    if not 22 <= size <= 2 * LIMIT + 4 * _MAX_RECIPE:
        raise ValueError("Invalid model package size.")
    stream.seek(-22, os.SEEK_END)
    signature, disk, start, here, total, length, offset, comment = struct.unpack(
        "<4s4H2LH", stream.read(22))
    if (signature != b"PK\x05\x06" or disk or start or comment or total != here or
            not 2 <= total <= 5 or not 46 * total <= length <= 2048 or offset + length + 22 != size):
        raise ValueError("Use an unmodified Pathadin model package.")
    stream.seek(-42, os.SEEK_END)
    if stream.read(4) == b"PK\x06\x07":
        raise ValueError("ZIP64 archives are unsupported.")
    stream.seek(0)


def _members(archive):
    from pathadinai.local_models import LIMIT, SOFT_FILES
    allowed = {"package.json", "manifest.json", "LICENSE-SoftCTM.txt", "model.onnx",
               *SOFT_FILES, *_V9_NOTICES}
    files = {}
    for entry in archive.infolist():
        name = entry.filename
        file_type = stat.S_IFMT(entry.external_attr >> 16)
        if (name not in allowed or entry.orig_filename != name or name in files
                or entry.is_dir() or entry.flag_bits or entry.comment or entry.extra
                or file_type not in (0, stat.S_IFREG) or entry.external_attr & 0x10
                or entry.compress_type != zipfile.ZIP_STORED or entry.compress_size != entry.file_size
                or not 0 < entry.file_size <= (LIMIT if name.endswith(".onnx") else _MAX_RECIPE)):
            raise ValueError("Unexpected entry, size or compression in model package.")
        files[name] = entry
    if not {"package.json", "manifest.json"} <= files.keys():
        raise ValueError("Missing model package settings.")
    return files


def _unpack(archive, stage):
    """No entry path is extracted. Only validated fixed names are materialised."""
    from pathadinai import local_models as models
    files = _members(archive)
    meta = json.loads(archive.read("package.json"), object_pairs_hook=_json_object)
    (stage / "manifest.json").write_bytes(archive.read("manifest.json"))
    _, spec, saved = read_recipe(stage)
    if not saved or meta != {"format": PACKAGE, "model_id": saved["id"]}:
        raise ValueError("Unsupported package version or model ID mismatch.")
    expected = {"manifest.json", "package.json", *_files(spec)}
    if spec["format"] == "softctm":
        expected.add("LICENSE-SoftCTM.txt")
    elif _is_v9(saved):
        expected.update(_V9_NOTICES)
    if set(files) != expected:
        raise ValueError("Package contents do not match the model recipe.")
    if "LICENSE-SoftCTM.txt" in expected and archive.read("LICENSE-SoftCTM.txt") != _license():
        raise ValueError("The SoftCTM license differs from the bundled notice.")
    if "NOTICE.txt" in expected:
        notices = _verify_notices({name: archive.read(name) for name in _V9_NOTICES})
        for name, data in notices.items():
            (stage / name).write_bytes(data)
    hashes = {}
    for name in _files(spec):
        with archive.open(name) as src, (stage / name).open("xb") as dest:
            hashes[name] = _copy_stream(src, dest, files[name].file_size)
    manifest = _verified(spec, hashes, saved)
    for name in hashes:
        models.validate_file(stage / name)
    _probe(stage, manifest, "cpu")
    return manifest


def import_package(path):
    """Validate all settings, hashes and graphs before changing the registry."""
    path = local_path(path)
    if not path.is_file():
        raise ValueError("Select a local Pathadin model package.")
    with tempfile.TemporaryDirectory(dir=_root(), prefix="package-") as tmp:
        stage = Path(tmp) / "entry"
        stage.mkdir()
        try:
            with path.open("rb") as stream:
                _check_archive(stream)
                with zipfile.ZipFile(stream) as archive:
                    manifest = _unpack(archive, stage)
        except (zipfile.BadZipFile, struct.error, UnicodeError, KeyError, TypeError, RecursionError,
                AttributeError, NotImplementedError, OverflowError) as exc:
            raise ValueError("Invalid or damaged Pathadin model package.") from exc
        return _commit(stage, manifest)


def features(slide, rect):
    """Normalised 8-bin RGB histograms, means and standard deviations."""
    import numpy as np
    from pathadinai.fields import render

    w, h = rect[2:]
    scale = min(1., 256 / max(w, h))
    size = [max(1, round(d * scale)) for d in (w, h)]
    ds = max(v for v in slide.downsamples if v <= min(w / size[0], h / size[1]))
    if math.ceil(w / ds) * math.ceil(h / ds) > 16_777_216:
        raise ValueError("Select a smaller region for the colour classifier.")
    rgb = np.asarray(render(slide, rect, size).convert("RGB")).reshape(-1, 3)
    hist = [np.bincount(rgb[:, i] // 32, minlength=8) / len(rgb) for i in range(3)]
    return np.concatenate([*hist, rgb.mean(axis=0) / 255, rgb.std(axis=0) / 255])


def train(name, examples):
    """Fit class prototypes to user-labelled regions, retaining no image pixels."""
    import numpy as np
    import workspace as ws

    rows = list(examples)
    if not 2 <= len(rows) <= 256:
        raise ValueError("Label 2–256 regions in at least two classes.")
    groups, seen, stamps = {}, set(), []
    for card, region, text in rows:
        label = text.strip()
        key = (card["stamp"], card["id"], tuple(region["rect"]))
        if region.get("polygon"):
            raise ValueError("Use rectangular training regions.")
        if key in seen or not label or not any(r == region for r in card["regions"]):
            raise ValueError("Use one class name per distinct region on its source slide.")
        seen.add(key)
        slide = ws.open_registered(card)
        try:
            vector = features(slide, ws.bounds(region["rect"], slide.dimensions))
            ws.check_source(card)
        finally:
            ws.release(slide)
        groups.setdefault(label, []).append(vector)
        stamps.append([card["stamp"], region["rect"], label])
    if not 2 <= len(groups) <= 32:
        raise ValueError("Use 2–32 distinct classes.")
    centres = [np.mean(rows, axis=0).tolist() for rows in groups.values()]
    if len({tuple(c) for c in centres}) != len(centres):
        raise ValueError("Two classes have identical colour features. Choose different examples.")
    spec = _spec(dict(name=name.strip(), format=COLOUR, version="1", labels=list(groups),
                      examples=list(map(len, groups.values())), centres=centres,
                      training_digest=hashlib.sha256(ws.encode(stamps)).hexdigest()))
    with tempfile.TemporaryDirectory(dir=_root(), prefix="train-") as tmp:
        stage = Path(tmp) / "entry"
        stage.mkdir()
        return _commit(stage, _verified(spec, {}, None))
