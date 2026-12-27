"""Stream calibrated ONNX classification and semantic segmentation for Analysis.

One region, one model session and at most one current tile of network output.
The saved grid reconstructs every tile without a per-tile probability table.
"""
from __future__ import annotations

import base64
import io
import math
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image

import model_store
import workspace as ws
from pathadinai.protocol import slide_provenance


MAX_TILES = 4096
MAX_EDGE = 1024
_LAYOUT = "dense-row-major/1"


def _stop(cancelled):
    if cancelled and cancelled():
        raise InterruptedError("Model run cancelled. No partial result was saved.")


def _plan(rect, calibration, manifest):
    if (not calibration or len(calibration) != 2 or not all(
            type(n) in (float, int) and math.isfinite(n) and n > 0 for n in calibration)):
        raise ValueError("Both slide axes need a calibrated pixel size.")
    edge, pitch = manifest["edge"], manifest["mpp"]
    if (type(edge) is not int or not 128 <= edge <= 2048 or
            type(pitch) not in (float, int) or not .01 <= pitch <= 25):
        raise ValueError("Check model pixel size and tile dimensions.")
    _, _, w, h = rect
    field = [round(edge * pitch / n) for n in calibration]
    if min(field) < 1:
        raise ValueError("The slide resolution is too coarse for this model.")
    grid = [(size + step - 1) // step for size, step in zip((w, h), field)]
    count = math.prod(grid)
    if not 1 <= count <= MAX_TILES:
        raise ValueError(f"This field needs {count:,} tiles. Split it into rectangular fields of up to "
                         f"{MAX_TILES:,} tiles each.")
    final = [size - (tiles - 1) * step for size, tiles, step in zip((w, h), grid, field)]

    def valid(widths):
        # Match Slide.tile's axis-specific resampling and padding exactly.
        return [max(1, min(edge, round(size * mpp / pitch))) for size, mpp in zip(widths, calibration)]

    full, last = valid(field), valid(final)
    valid_pixels = math.prod((tiles - 1) * a + b for tiles, a, b in zip(grid, full, last))
    zoom = min(MAX_EDGE / max(w, h), max(calibration) / pitch, 1.)
    return dict(layout=_LAYOUT, bounds=list(rect), field=field, grid=grid, final_field=final,
                full_valid_size=full, final_valid_size=last, valid_pixels=valid_pixels,
                source_pixels=w * h, preview_size=[max(1, round(n * zoom)) for n in (w, h)])


def _axis(start, length, extent, slots, count):
    """Project a tile to overview bins, preserving fractional boundary coverage."""
    low = start * slots // extent
    high = ((start + length) * slots + extent - 1) // extent
    steps = np.arange(low, high + 1, dtype=np.float64) * extent - start * slots
    edges = np.clip(steps * count / (length * slots), 0, count)
    scale = length * slots / (extent * count)
    # A categorical map samples the class at each bin's centre. Integer tests
    # assign centres exactly on a tile boundary to the next half-open tile.
    bins = np.arange(low, high)
    middle = (2 * bins + 1) * extent - 2 * start * slots
    keep = (middle >= 0) & (middle < 2 * length * slots)
    positions = middle[keep] * count // (2 * length * slots)
    return slice(low, high), edges, scale, bins[keep], positions


def _integrate(values, axis, projection):
    """Integrate piecewise-constant pixel values into the touched overview bins."""
    _, edges, scale, _, _ = projection
    rows = np.moveaxis(values, axis, -1)
    prefix = np.empty((*rows.shape[:-1], rows.shape[-1] + 1), dtype=np.float64)
    prefix[..., 0] = 0
    np.cumsum(rows, axis=-1, dtype=np.float64, out=prefix[..., 1:])
    index = np.minimum(edges.astype(np.int64), rows.shape[-1] - 1)
    samples = np.take(prefix, index, axis=-1)
    samples += np.take(rows, index, axis=-1) * (edges - index)
    return np.moveaxis(np.diff(samples, axis=-1) * scale, -1, axis)


def _stream(slide, plan, runtime, manifest, cancelled, progress):
    """Accumulate model pixels at full precision and two bounded display layers."""
    from analysis_engine import _grid_color, png_layer
    from methods import _overlay

    x, y, w, h = plan["bounds"]
    cols, rows = plan["grid"]
    fw, fh = plan["field"]
    width, height = plan["preview_size"]
    labels = manifest["labels"]
    classify = manifest["format"] == "classification"
    totals = np.zeros(len(labels), dtype=np.float64 if classify else np.int64)
    classes = np.full((height, width), 255, dtype=np.uint8)
    uncertainty = np.zeros((height, width), dtype=np.float64)
    seen = valid_pixels = source_pixels = 0
    uncertainty_sum = 0.
    for row in range(rows):
        for col in range(cols):
            _stop(cancelled)
            dx, dy = col * fw, row * fh
            rw, rh = min(fw, w - dx), min(fh, h - dy)
            image, (tw, th), _ = slide.tile([x + dx, y + dy, rw, rh], manifest["mpp"], manifest["edge"])
            expected = [plan["final_valid_size" if last else "full_valid_size"][axis]
                        for axis, last in enumerate((col == cols - 1, row == rows - 1))]
            if [tw, th] != expected:
                raise ValueError("The slide reader returned an unexpected tile size.")
            _stop(cancelled)
            values = runtime.predict(image)
            _stop(cancelled)
            horizontal = _axis(dx, rw, w, width, tw)
            vertical = _axis(dy, rh, h, height, th)
            dest = np.ix_(vertical[3], horizontal[3])
            layer = uncertainty[vertical[0], horizontal[0]]
            area = tw * th
            if classify:
                totals += np.asarray(values, dtype=np.float64) * area
                risk = 1. - float(values.max())
                uncertainty_sum += risk * area
                layer += risk * np.outer(np.diff(vertical[1]) * vertical[2],
                                         np.diff(horizontal[1]) * horizontal[2])
                classes[dest] = int(np.argmax(values))
            else:
                # Avoid a class-by-slide tensor or a second full output tensor.
                best = values[0, :th, :tw].copy()
                winner = np.zeros((th, tw), dtype=np.uint8)
                for index in range(1, len(labels)):
                    plane = values[index, :th, :tw]
                    winner[plane > best] = index
                    np.maximum(best, plane, out=best)
                del plane
                totals += np.bincount(winner.ravel(), minlength=len(labels))
                classes[dest] = winner[np.ix_(vertical[4], horizontal[4])]
                np.subtract(1., best, out=best)
                uncertainty_sum += best.sum(dtype=np.float64).item()
                layer += _integrate(_integrate(best, 1, horizontal), 0, vertical)
                del best, winner
            del values, image
            source_pixels += rw * rh
            valid_pixels += area
            seen += 1
            if progress is not None:
                progress(seen, rows * cols)
    _stop(cancelled)
    if (seen != rows * cols or valid_pixels != plan["valid_pixels"]
            or source_pixels != plan["source_pixels"] or np.any(classes == 255)):
        raise ValueError("Incomplete tile coverage. No partial result was saved.")
    details = dict(manifest=manifest, device=runtime.device, task=manifest["format"],
                   tile_count=seen, tile_plan=plan, padding="white",
                   uncertainty_png=png_layer(_grid_color(uncertainty, np.ones_like(classes, dtype=bool))),
                   mean_uncertainty=uncertainty_sum / valid_pixels,
                   uncertainty_measure="1 - highest class probability, weighted by valid model pixels",
                   display_sampling="Class at preview pixel centre, spatial mean uncertainty",
                   **_overlay(Image.fromarray(classes), len(labels)))
    metrics = {"Classes": len(labels), "Tiles": seen}
    if classify:
        details.update(scores=dict(zip(labels, map(float, totals / valid_pixels))),
                       score_type="Mean class probability weighted by valid input pixels")
        metrics["Prediction"] = labels[int(np.argmax(totals))]
    else:
        details.update(counts=dict(zip(labels, map(int, totals))), units="model output pixels")
        metrics["Pixels"] = valid_pixels
    return dict(points=[], metrics=metrics, details=details)


def run(card, region, path, cancelled=None, progress=None):
    """Return one complete new result, leaving document writes to the caller."""
    from methods import DenseRuntime, validate_model_result

    _stop(cancelled)
    if region.get("polygon") or region.get("holes"):
        raise ValueError("Use a rectangular region for classification or semantic segmentation.")
    folder, recipe, saved = model_store.read_recipe(path)
    if recipe["format"] not in model_store.DENSE:
        raise ValueError("Select an ONNX classifier or semantic segmentation model.")
    item = dict(id=ws.uid(), time=ws.now(), method="model", engine="5.2.1",
                **ws.snapshot(card, region))
    slide = ws.open_registered(card)
    try:
        info = slide.info()
        rect = ws.bounds(region["rect"], slide.dimensions)
        plan = _plan(rect, info["mpp"], recipe)
        level = slide.level_for_mpp(recipe["mpp"])
        ds = slide.downsamples[level]
        if math.prod(math.ceil(min(size, step) / ds)
                     for size, step in zip(rect[2:], plan["field"])) > 64_000_000:
            raise ValueError("A model tile exceeds the 64 million source pixel limit.")
        _stop(cancelled)
        with tempfile.TemporaryDirectory(prefix="pathadin-dense-") as tmp:
            stage = Path(tmp)
            manifest = model_store.stage_files(folder, recipe, saved, stage)
            _stop(cancelled)
            runtime = DenseRuntime(stage, manifest, model_store.device_for(manifest["id"]))
            data = _stream(slide, plan, runtime, manifest, cancelled, progress)
            del runtime
        data["details"].update(method="model", rect=rect, dimensions=list(slide.dimensions),
                               mpp=list(info["mpp"]), source_signature_digest=card["stamp"],
                               source_level=level, **slide_provenance(info))
        item.update(data)
        validate_model_result(item)
        ws.encode(item)
        ws.check_source(card)
        _stop(cancelled)
        return item
    finally:
        ws.release(slide)


def validate(item):
    """Verify compact coverage and summaries without reading the source slide."""
    def require(ok):
        if not ok:
            raise ValueError("Invalid saved classification or segmentation run.")

    d, metrics = item["details"], item["metrics"]
    manifest = d["manifest"]
    require(not item["points"] and not item.get("polygon") and not item.get("holes"))
    require(d["task"] == manifest["format"] and d["padding"] == "white")
    require(d["device"] in ("cpu", "cuda") and d["rect"] == item["rect"])
    require(type(d["source_level"]) is int and 0 <= d["source_level"] < item["info"]["levels"])
    require(d["mpp"] == item["info"]["mpp"])
    plan = _plan(item["rect"], d["mpp"], manifest)
    require(d["tile_plan"] == plan and type(d["tile_count"]) is int
            and d["tile_count"] == math.prod(plan["grid"]) == metrics["Tiles"])
    require(not any(k in d for k in ("tiles", "valid_sizes", "tile_scores")))
    labels = manifest["labels"]
    require(2 <= len(labels) <= 128 and len(d["palette"]) == len(labels))
    require(all(len(c) == 3 and all(type(v) is int and 0 <= v <= 255 for v in c)
                for c in d["palette"]))
    require(type(d["mean_uncertainty"]) in (int, float) and 0 <= d["mean_uncertainty"] <= 1)
    require(d["mask_size"] == plan["preview_size"])
    for key in ("mask_png", "uncertainty_png"):
        encoded = d[key]
        require(isinstance(encoded, str) and len(encoded) <= 6_000_000)
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG"]) as image:
            require(image.mode == "RGBA" and list(image.size) == plan["preview_size"])
            image.verify()
    if d["task"] == "classification":
        scores = d["scores"]
        require(set(scores) == set(labels) and all(type(v) in (float, int) and 0 <= v <= 1
                                                   for v in scores.values()))
        require(abs(sum(scores.values()) - 1.) <= .001)
        require(metrics["Prediction"] == max(labels, key=scores.__getitem__))
    else:
        require(set(d["counts"]) == set(labels)
                and all(type(v) is int and v >= 0 for v in d["counts"].values()))
        require(metrics["Pixels"] == plan["valid_pixels"] == sum(d["counts"].values()))
