"""Train a small binary semantic segmentation network from saved mask reviews."""
from __future__ import annotations

import hashlib
import math
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, __version__ as pillow_version
from scipy import __version__ as scipy_version
from scipy.ndimage import uniform_filter
from scipy.special import expit

import model_store as store
import workspace as ws
from large_dense import _plan


ALGORITHM = "pathadin-pixel-mlp/1"
SEED = 27539
EDGE = 128
MAX_FIELDS = 64
MAX_TILES = 2048
MAX_PER_CLASS = 16384
MIN_PER_CLASS = 32
HIDDEN = 12
EPOCHS = 36
BATCH = 512
RATE = .018
PENALTY = .001


def _review(card, region, review):
    """Check both copies of the provenance and the encoded binary label grid."""
    from analysis_engine import decode_layer, _mask
    from annotations import validate_geometry

    d = review.get("details")
    if (review.get("method") != "observation" or review.get("engine") != "mask-review/1"
            or not isinstance(d, dict) or d.get("binary_mask") is not True
            or d.get("format") != "pathadin-binary-mask/1"
            or not isinstance(review.get("id"), str) or not review["id"]):
        raise ValueError("Choose saved binary mask reviews only.")
    info = card["info"]
    registered = ws.by_id(card["regions"], region["id"])
    rect = ws.bounds(region["rect"], info["dimensions"])
    validate_geometry(region, info["dimensions"])
    ref = ws.snapshot(card, region)
    if (registered is None or any(registered.get(key) != region.get(key)
                                  for key in ("rect", "polygon", "holes"))
            or any(review.get(key) != ref.get(key)
                   for key in ("region_id", "slide_id", "signature", "info", "rect", "polygon", "holes"))
            or any(d.get(key) != ref.get(key)
                   for key in ("region_id", "slide_id", "signature", "rect", "polygon"))
            or d.get("holes") != region.get("holes", [])
            or any(d.get(key) != info[key] for key in ("coordinate_frame", "mpp"))):
        raise ValueError("Review and slide geometry, source or calibration do not match.")
    try:
        layer = decode_layer(d.get("mask_png"))
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid reviewed mask image.") from exc
    pitch = [n / m for n, m in zip(rect[2:], layer.size)]
    alpha = np.asarray(layer.getchannel("A"))
    foreground = alpha == 125  # mask-review/1 stores a translucent foreground.
    valid = np.asarray(_mask(region, layer.size, centres=d.get("region_sampling") == "pixel-centres")) == 255
    count, total = int(foreground.sum()), int(valid.sum())
    if (not total or np.any((alpha != 0) & (~foreground | ~valid))
            or d.get("mask_size") != list(layer.size)
            or d.get("level_zero_pixels_per_mask_pixel") != pitch
            or d.get("foreground_pixels") != count or d.get("valid_pixels") != total
            or d.get("area_fraction") != count / total):
        raise ValueError("The mask image, counts or sampling grid disagree with the review.")
    return foreground, valid


def _axis(length, cells, field, full_valid, last_valid):
    """Pair grid centres only if each maps back to the other, once, on this axis."""
    mapping = np.zeros((cells, 2), dtype=np.int32)
    keep = np.zeros(cells, dtype=bool)
    # Exact half-open bins. Partial final tiles have their own valid footprint.
    for i in range(cells):
        a, b = (2 * i + 1) * length, 2 * cells
        tile = a // (b * field)
        start = tile * field
        size = min(field, length - start)
        valid = last_valid if start + size == length else full_valid
        pixel = (a - b * start) * valid // (b * size)
        back = (2 * start * valid + (2 * pixel + 1) * size) * cells // (2 * valid * length)
        mapping[i] = tile, pixel
        keep[i] = back == i
    return mapping, keep


def _candidates(example, recipe, rng):
    card, region, review = example
    ws.check_source(card)
    foreground, valid = _review(card, region, review)
    mpp = card["info"]["mpp"]
    plan = _plan(region["rect"], mpp, recipe)
    axes = []
    for axis, cells in enumerate(foreground.shape[::-1]):
        mapping, keep = _axis(plan["bounds"][axis + 2], cells, plan["field"][axis],
                              plan["full_valid_size"][axis], plan["final_valid_size"][axis])
        axes.append(mapping)
        valid &= keep if axis == 0 else keep[:, None]
    choices, available = [], []
    for label in (False, True):
        idx = np.flatnonzero(valid & (foreground == label))
        available.append(len(idx))
        if len(idx):
            idx = rng.choice(idx, min(MAX_PER_CLASS, len(idx)), replace=False)
        y, x = np.unravel_index(idx, valid.shape)
        col, tx = axes[0][x].T
        row, ty = axes[1][y].T
        choices.append(np.column_stack((row * plan["grid"][0] + col, ty, tx)))
    if not sum(available):
        raise ValueError("No mask samples remain at this pixel size. Choose a finer MPP.")
    summary = dict(slide_id=card["id"], region_id=region["id"], review_id=review["id"],
                   signature=card["stamp"], source_mpp=list(mpp), rect=plan["bounds"],
                   mask_size=list(valid.shape[::-1]), valid_pixels=review["details"]["valid_pixels"],
                   mask_sha256=hashlib.sha256(foreground.tobytes()).hexdigest(),
                   available=available, sampled=[0, 0])
    return card, plan, choices, summary


def _select(fields):
    """Balance classes and share each class budget across the contributing fields."""
    quota = min(MAX_PER_CLASS, *(sum(len(f[2][k]) for f in fields) for k in (0, 1)))
    if quota < MIN_PER_CLASS:
        raise ValueError(f"At least {MIN_PER_CLASS} distinct mask pixels per class are needed at this MPP.")
    for label in (0, 1):
        ordered = sorted((f for f in fields if len(f[2][label])), key=lambda f: len(f[2][label]))
        if len(ordered) > quota:
            raise ValueError("Add more pixels of the minority class so each field can contribute.")
        remaining = quota
        for i, (_, _, choices, summary) in enumerate(ordered):
            n = min(len(choices[label]), remaining // (len(ordered) - i))
            choices[label] = choices[label][:n]
            summary["sampled"][label] = n
            remaining -= n
    tiles = 0
    for _, _, choices, summary in fields:
        summary["tile_count"] = len(np.unique(np.concatenate(choices)[:, 0]))
        tiles += summary["tile_count"]
    if tiles > MAX_TILES:
        raise ValueError(f"Selected samples span {tiles:,} tiles. Use fewer fields or coarser MPP "
                         f"to stay within {MAX_TILES:,} tiles.")
    return quota, tiles


def _features(image):
    """RGB and 5×5 local RGB mean, matching ONNX AveragePool at all four edges."""
    rgb = np.asarray(image, dtype=np.float32) * np.float32(1 / 255)
    local = uniform_filter(rgb, (5, 5, 1), mode="constant")
    width = np.ones(EDGE, dtype=np.float32)
    width[0] = width[-1] = 3 / 5
    width[1] = width[-2] = 4 / 5
    local /= (width[:, None] * width[None, :])[:, :, None]
    return np.concatenate([rgb, local], axis=2)


def _sample(field, recipe):
    card, plan, choices, summary = field
    x, y, w, h = plan["bounds"]
    fw, fh = plan["field"]
    cols, rows = plan["grid"]
    selected = np.concatenate(choices)
    features = np.empty((len(selected), 6), dtype=np.float32)
    labels = np.repeat([0, 1], summary["sampled"])
    order = np.argsort(selected[:, 0], kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(selected[order, 0])) + 1)
    slide = ws.open_registered(card)
    try:
        level = slide.level_for_mpp(recipe["mpp"])
        ds = slide.downsamples[level]
        if math.ceil(min(w, fw) / ds) * math.ceil(min(h, fh) / ds) > 16_000_000:
            raise ValueError("A training tile exceeds 16 million source pixels. Use a finer MPP.")
        for group in groups:
            row, col = divmod(int(selected[group[0], 0]), cols)
            dx, dy = col * fw, row * fh
            rect = [x + dx, y + dy, min(fw, w - dx), min(fh, h - dy)]
            image, valid, _ = slide.tile(rect, recipe["mpp"], EDGE)
            expected = [plan["final_valid_size" if last else "full_valid_size"][axis]
                        for axis, last in enumerate((col == cols - 1, row == rows - 1))]
            if list(valid) != expected or image.size != (EDGE, EDGE):
                raise ValueError("Unexpected slide tile dimensions.")
            features[group] = _features(image)[selected[group, 1], selected[group, 2]]
        ws.check_source(card)
        return features, labels
    finally:
        ws.release(slide)


def _fit(x, y):
    """Train on a balanced sample, with seeded shuffling and minibatch Adam."""
    rng = np.random.default_rng(SEED)
    if np.ptp(x, axis=0).max() < 1e-5:
        raise ValueError("The sampled pixels have no colour or context variation.")
    mean = x.mean(axis=0, dtype=np.float64)
    std = np.maximum(.04, x.std(axis=0, dtype=np.float64))
    x = (x - mean) / std
    params = [rng.normal(0, math.sqrt(2 / 6), (6, HIDDEN)), np.zeros(HIDDEN),
              rng.normal(0, 1 / math.sqrt(HIDDEN), HIDDEN), np.zeros(1)]
    w, b, out, bias = params
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step = 0
    for _ in range(EPOCHS):
        order = rng.permutation(len(y))
        for start in range(0, len(y), BATCH):
            idx = order[start:start + BATCH]
            batch = x[idx]
            hidden = np.maximum(0., batch @ w + b)
            delta = (expit(hidden @ out + bias) - y[idx]) / len(idx)
            grad = delta[:, None] * out * (hidden > 0)
            grads = [batch.T @ grad + PENALTY * w, grad.sum(axis=0),
                     hidden.T @ delta + PENALTY * out, delta.sum()]
            step += 1
            for p, m, v, g in zip(params, first, second, grads):
                m[:] = .9 * m + .1 * g
                v[:] = .999 * v + .001 * g * g
                p -= RATE * (m / (1 - .9 ** step)) / (np.sqrt(v / (1 - .999 ** step)) + 1e-8)
    logits = np.maximum(0., x @ w + b) @ out + bias
    if not np.all(np.isfinite(logits)) or not (logits.min() < 0 < logits.max()):
        raise ValueError("The fit predicts a single class. Check the masks or add more varied fields.")
    # Fold standardization into the first 1×1 convolution.
    weights = (w / std[:, None], b - (mean / std) @ w, out, bias)
    return tuple(p.astype(np.float32) for p in weights)


def _network(weights):
    """Export only fitted parameters. No slide, review or workspace identifiers."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    w, b, out, bias = weights
    initializers = [numpy_helper.from_array(array, name) for name, array in (
        ("w", w.T[:, :, None, None]), ("b", b), ("v", out[None, :, None, None]), ("c", bias))]
    nodes = [
        helper.make_node("AveragePool", ["rgb"], ["local"], kernel_shape=[5, 5],
                         pads=[2, 2, 2, 2], count_include_pad=0),
        helper.make_node("Concat", ["rgb", "local"], ["features"], axis=1),
        helper.make_node("Conv", ["features", "w", "b"], ["hidden"]),
        helper.make_node("Relu", ["hidden"], ["activated"]),
        helper.make_node("Conv", ["activated", "v", "c"], ["logits"])]
    graph = helper.make_graph(nodes, ALGORITHM,
                              [helper.make_tensor_value_info("rgb", TensorProto.FLOAT, [1, 3, EDGE, EDGE])],
                              [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 1, EDGE, EDGE])],
                              initializer=initializers)
    model = helper.make_model(graph, ir_version=8, opset_imports=[helper.make_opsetid("", 13)])
    onnx.checker.check_model(model)
    return model.SerializeToString(deterministic=True)


def train(name, labels, mpp, examples):
    """Return a registered local ONNX manifest and a JSON-compatible training record."""
    if not isinstance(examples, (list, tuple)) or not 1 <= len(examples) <= MAX_FIELDS:
        raise ValueError(f"Choose between 1 and {MAX_FIELDS} saved mask reviews.")
    if not isinstance(labels, (list, tuple)) or len(labels) != 2:
        raise ValueError("Enter two labels in background, foreground order.")
    if type(mpp) not in (int, float) or not .01 <= mpp <= 25:
        raise ValueError("Choose an MPP between 0.01 and 25.")
    recipe = store._spec(dict(name=name, version=ALGORITHM, format="segmentation", stain="Any",
                              labels=list(labels), edge=EDGE, mpp=float(mpp), output="logits"))
    seen = set()
    for example in examples:
        if (not isinstance(example, (list, tuple)) or len(example) != 3
                or not all(isinstance(item, dict) for item in example)):
            raise ValueError("Each example needs a slide, region and reviewed mask.")
        card, region, review = example
        if (not all(isinstance(obj.get("id"), str) and obj["id"] for obj in example)
                or not isinstance(card.get("path"), str) or not isinstance(card.get("info"), dict)
                or not isinstance(card.get("regions"), list) or not isinstance(region.get("rect"), list)):
            raise ValueError("Choose a registered slide, its saved region and a saved review.")
        ws.bounds(region["rect"], card["info"]["dimensions"])
        keys = {("field", region["id"]), ("review", review["id"]),
                ("area", ws.source_key(card), tuple(region["rect"]))}
        if seen & keys:
            raise ValueError("Choose only one reviewed mask per field.")
        seen.update(keys)
    rng = np.random.default_rng(SEED)
    fields = [_candidates(e, recipe, rng) for e in sorted(examples, key=lambda e: e[2]["id"])]
    n, tiles = _select(fields)
    x, y = (np.concatenate(parts) for parts in zip(*(_sample(f, recipe) for f in fields)))
    model = _network(_fit(x, y))
    for card, _, _, _ in fields:
        ws.check_source(card)
    rows = [f[3] for f in fields]
    summary = dict(algorithm=ALGORITHM, seed=SEED, labels=recipe["labels"], mpp=recipe["mpp"],
                   example_ids=[r["review_id"] for r in rows], examples=rows,
                   counts=dict.fromkeys(recipe["labels"], n), training_pixels=len(y), tile_count=tiles,
                   edge=EDGE, features="RGB + 5x5 mean RGB", hidden_units=HIDDEN,
                   optimizer="Adam", epochs=EPOCHS, batch_size=BATCH, learning_rate=RATE,
                   l2=PENALTY, numpy_version=np.__version__, pillow_version=pillow_version,
                   scipy_version=scipy_version,
                   sample_sha256=hashlib.sha256(x.astype("<f4").tobytes() + y.astype("u1").tobytes()).hexdigest())
    ws.encode(summary)
    with tempfile.TemporaryDirectory(dir=store._root(), prefix="pixel-train-") as tmp:
        path = Path(tmp) / "model.onnx"
        path.write_bytes(model)
        manifest = store.attach(path, recipe)
    summary.update(model_id=manifest["id"], model_sha256=manifest["sha256"]["model.onnx"])
    return manifest, summary
