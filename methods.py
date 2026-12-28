"""Offline, single-rectangle previews using the Pathadin 5.2.1 engines.

The caller owns the slide. Run measure() in a worker and keep the slide open
until it returns. No server, persistent model registry or job store is used.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

from model_store import read_recipe, COLOUR, DENSE

from pathadinai.protocol import slide_provenance
from pathadinai.sources import source_digest


_MAX_TILES = 16
_MAX_OBJECTS = 50_000


def _rectangle(rect, dimensions):
    if not isinstance(rect, (tuple, list)) or len(rect) != 4 or any(
        type(n) not in (int, float) or (isinstance(n, float) and not n.is_integer())
        for n in rect
    ):
        raise ValueError("Select a rectangle in whole source pixels.")
    x, y, w, h = map(int, rect)
    if min(x, y) < 0 or min(w, h) < 1 or x + w > dimensions[0] or y + h > dimensions[1]:
        raise ValueError("Select a nonempty rectangle inside the slide.")
    return [x, y, w, h]


def _region(rect, *, inclusive=False):
    x, y, w, h = rect
    # PIL polygon fills include the last pixel. Model centres use half-open cores.
    r, b = x + w - int(inclusive), y + h - int(inclusive)
    return dict(id="selection", kind="tissue", points=[[x, y], [r, y], [r, b], [x, b]])


def _stain(slide, rect, region=None):
    x, y, w, h = rect
    if w * h > 4_194_304 or max(w, h) > 4096:
        raise ValueError("Select up to 4,194,304 source pixels, at most 4,096 per side.")
    from pathadinai import ihc
    from pathadinai.fields import render

    settings = ihc.Settings(
        scope="region", region_id="selection", profile="nuclear", scoring="generic",
        resolution="native", field_unit="px", field_size=1024,
    )
    regions = [_region(rect, inclusive=True)]
    plan = ihc.plan(slide, settings, regions, None)
    cells, fields = [], []
    for field in plan["fields"]:
        a, b, cw, ch = field["core"]
        if a >= x + w or b >= y + h or a + cw <= x or b + ch <= y:
            continue
        image = render(slide, field["rect"], field["pixels"])
        gate = ihc.gate_for_field(field, slide.dimensions, regions, settings, None)
        result = ihc.quantify(image, field, gate, settings)[0]
        # A discrete mask accepts an entire pixel. Apply the exact half-open
        # rectangle to the reported subpixel centres before aggregation too.
        included = [c for c in result["cells"] if x <= c["centroid"][0] < x+w
                    and y <= c["centroid"][1] < y+h and _inside(region, *c["centroid"])]
        fields.append(dict(field=field, detection=result["detection"], rejected=result["rejected"],
                           outside_rectangle=len(result["cells"])-len(included), count=len(included)))
        # The contours and per-pixel masks are available in full counting runs.
        # Keep only values used by aggregate() and the aligned preview points.
        cells.extend({k: cell[k] for k in ("centroid", "intensity", "mean_dab_od",
                                         "measurement_pixels", "stained_pixels")}
                     for cell in included)
        if len(cells) > _MAX_OBJECTS:
            raise ValueError("Too many nuclei for a preview. Select a smaller area.")
    if not fields:
        raise ValueError("The region did not cover a counting field. Enlarge the rectangle.")
    summary = ihc.aggregate(cells, settings.profile)
    percent, score = summary["pooled_positive_percent"], summary["h_score"]
    return dict(
        metrics={
            "Nuclei": summary["counted_cells"], "DAB positive": summary["positive_cells"],
            "Positive share": f"{percent:.1f}%" if percent is not None else "—",
            "H-score": round(score, 1) if score is not None else "—",
        },
        details=dict(algorithm=ihc.ALGORITHM, settings=settings.model_dump(mode="json"),
                     geometry=plan["geometry"], fields=fields, summary=summary,
                     intensities=[cell["intensity"] for cell in cells]),
        # skimage centroids can retain NumPy scalars. The desktop workspace
        # accepts only built-in numeric types on both save and reload.
        points=[[float(v) for v in cell["centroid"]] for cell in cells],
    )


def _inside(region, x, y):
    if region is None:
        return True
    from slide_canvas import contains
    return contains(region, x, y)


class _ImageRuntime:
    """Single-image float32 input in the layout declared by the local recipe."""
    def __init__(self, folder, spec, device="cpu"):
        from pathadinai.local_runtime import _session, _normalization
        self.spec = spec
        self.device = device
        self.session = _session(str(folder / "model.onnx"), device)
        inputs = self.session.get_inputs()
        layout = spec.get("layout", "NCHW")
        edge = spec["edge"]
        expected = [1, 3, edge, edge] if layout == "NCHW" else [1, edge, edge, 3]
        if len(inputs) != 1 or inputs[0].type != "tensor(float)":
            raise ValueError(f"Expected one float32 {layout} input tensor.")
        dims = inputs[0].shape
        if not dims or len(dims) != 4 or any(
                isinstance(d, int) and d != required for d, required in zip(dims, expected)):
            raise ValueError(f"Expected {layout} input dimensions {expected}. Got {dims}.")
        if len(self.session.get_outputs()) != 1:
            raise ValueError("Select an ONNX network with exactly one output tensor.")
        self.scale, self.mean, self.std = _normalization(spec)

    def _output(self, image):
        import numpy as np
        from pathadinai.local_runtime import _run
        spec = self.spec
        if image.size != (spec["edge"],) * 2:
            raise ValueError("Input tile does not match model dimensions.")
        pixels = np.asarray(image.convert("RGB"), dtype=np.float32)
        if spec.get("channel_order", "RGB") == "BGR":
            pixels = pixels[:, :, ::-1]
        pixels = (pixels * self.scale - self.mean) / self.std
        if not np.isfinite(pixels).all():
            raise ValueError("Check the input normalisation settings.")
        if spec.get("layout", "NCHW") == "NCHW":
            pixels = pixels.transpose(2, 0, 1)
        return _run(self.session, pixels)


class _DetectorAdapter(_ImageRuntime):
    def predict(self, image):
        import numpy as np
        from pathadinai.local_runtime import _boxes

        spec = self.spec
        output = self._output(image)
        fmt, n, edge = spec["format"], len(spec["labels"]), spec["edge"]
        if output.ndim == 3 and output.shape[0] == 1:
            output = output[0]
        if output.ndim != 2:
            raise ValueError("Expected one detection matrix for a single image.")
        if fmt == "yolo" and spec.get("objectness"):
            if output.shape[1] != 5 + n and output.shape[0] == 5 + n:
                output = output.T
            if output.shape[1] != 5 + n:
                raise ValueError("YOLO objectness needs four coordinates, objectness and one score per class.")
            if np.any((output[:, 4:] < 0) | (output[:, 4:] > 1)):
                raise ValueError("Expected objectness and class probabilities between zero and one.")
            class_ids = np.argmax(output[:, 5:], axis=1)
            scores = output[:, 4] * np.max(output[:, 5:], axis=1)
            xy, half = output[:, :2], output[:, 2:4] * .5
            output = np.column_stack((xy - half, xy + half, scores, class_ids))
            fmt = "xyxy"
        if spec.get("coordinates") == "normalized":
            output = output.copy()
            if fmt == "yolo" and output.shape[0] == 4 + n:
                output[:4, :] *= edge
            else:
                output[:, :4] *= edge
            if not np.isfinite(output).all():
                raise ValueError("Normalized detection coordinates exceed the supported range.")
        return _boxes(output, fmt, edge, n)


def detector_runtime(folder, spec, device="cpu"):
    from pathadinai.local_runtime import LocalRuntime
    if (spec.get("layout", "NCHW") == "NCHW" and spec.get("channel_order", "RGB") == "RGB"
            and not spec.get("objectness") and spec.get("coordinates", "pixels") == "pixels"):
        return LocalRuntime(folder, spec, device)
    return _DetectorAdapter(folder, spec, device)


class DenseRuntime(_ImageRuntime):
    """Class vectors or full-resolution class maps in the selected output layout."""
    def predict(self, image):
        import numpy as np
        from scipy.special import expit, softmax

        spec = self.spec
        output = self._output(image)
        if spec.get("output_layout") == "NHWC" and output.ndim == 4:
            output = output.transpose(0, 3, 1, 2)
        n = len(spec["labels"])
        tail = () if spec["format"] == "classification" else (spec["edge"],) * 2
        if output.shape != (1, n, *tail) and not (n == 2 and output.shape == (1, 1, *tail)):
            raise ValueError(f"Expected shape {(1, n, *tail)} or one channel for binary output. Got {output.shape}.")
        values = output[0]
        binary = values.shape[0] == 1
        if spec["output"] == "logits":
            values = expit(values) if binary else softmax(values, axis=0)
        if binary:
            values = np.concatenate((1 - values, values), axis=0)
        if (not np.isfinite(values).all() or values.min() < 0 or values.max() > 1
                or not np.allclose(values.sum(axis=0), 1, atol=1e-4)):
            raise ValueError("Select logits if model scores are not normalised class probabilities.")
        return values


def _classification(manifest, tiles, scores, device="cpu", **extra):
    labels = manifest["labels"]
    return dict(metrics={"Prediction": labels[max(range(len(labels)), key=scores.__getitem__)],
                         "Classes": len(labels), "Tiles": len(tiles)},
                details=dict(manifest=manifest, device=device, task="classification", tiles=tiles,
                             scores=dict(zip(labels, map(float, scores))), **extra),
                points=[])


def _colour(slide, rect, manifest):
    import numpy as np
    from model_store import features
    if manifest is None or manifest.get("sha256") != {}:
        raise ValueError("Invalid local classifier.")
    vector = features(slide, rect)
    distances = np.linalg.norm(np.asarray(manifest["centres"]) - vector, axis=1)
    return _classification(manifest, [[0, *rect]], 1 / (1 + distances),
                           score_type="1 / (1 + RGB feature distance)",
                           training_examples=manifest["examples"])


def _overlay(mask, classes):
    import base64
    import colorsys
    import io
    import numpy as np
    from PIL import Image

    palette = [[round(255 * c) for c in colorsys.hsv_to_rgb((.48 + i * .61803399) % 1, .82, .88)]
               for i in range(classes)]
    rgb = np.asarray(palette, dtype=np.uint8)[np.asarray(mask)]
    image = Image.fromarray(rgb)
    image.putalpha(140)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return dict(mask_png=base64.b64encode(out.getvalue()).decode("ascii"),
                mask_size=list(image.size), palette=palette)


def _dense(slide, rect, folder, recipe, saved, stage):
    import numpy as np
    from PIL import Image
    from model_store import stage_files, device_for

    x, y, w, h = rect
    edge, mpp = recipe["edge"], recipe["mpp"]
    fw, fh = [round(edge * mpp / value) for value in slide.mpp]
    if min(fw, fh) < 1:
        raise ValueError("Check the model and slide resolution.")
    if math.ceil(w / fw) * math.ceil(h / fh) > _MAX_TILES:
        raise ValueError(f"Select a smaller region covering at most {_MAX_TILES} model tiles.")
    level = slide.level_for_mpp(mpp)
    ds = slide.downsamples[level]
    if math.ceil(min(w, fw) / ds) * math.ceil(min(h, fh) / ds) > 64_000_000:
        raise ValueError("A model tile exceeds the 64 million source pixel limit.")
    manifest = stage_files(folder, recipe, saved, stage)
    runtime = DenseRuntime(stage, manifest, device_for(manifest["id"]))
    n = len(manifest["labels"])
    classify = manifest["format"] == "classification"
    totals, pixels = np.zeros(n, dtype=np.float64), 0
    tiles, valid_sizes, tile_scores = [], [], []
    zoom = min(1024 / max(w, h), max(slide.mpp) / mpp, 1.)
    width, height = max(1, round(w * zoom)), max(1, round(h * zoom))
    mask = Image.new("L", (width, height))
    uncertainty=Image.new("L",mask.size)
    sum_uncertainty=0.
    for top in range(y, y + h, fh):
        for left in range(x, x + w, fw):
            rw, rh = min(fw, x + w - left), min(fh, y + h - top)
            tile = [left, top, rw, rh]
            image, (tw, th), _ = slide.tile(tile, mpp, edge)
            values = runtime.predict(image)
            tiles.append([len(tiles), *tile])
            valid_sizes.append([tw, th])
            pixels += tw * th
            a,b=[round(pos * width / w) for pos in (left-x,left-x+rw)]
            c,d=[round(pos * height / h) for pos in (top-y,top-y+rh)]
            if classify:
                diff=1.-float(values.max())
                sum_uncertainty+=diff*tw*th
                if b>a and d>c:
                    uncertainty.paste(round(diff*255),(a,c,b,d))
            else:
                diff=1.-values[:,:th,:tw].max(axis=0)
                sum_uncertainty+=float(diff.sum(dtype=np.float64))
                if b>a and d>c:
                    tile_u=Image.fromarray(np.rint(diff*255).astype(np.uint8))
                    uncertainty.paste(tile_u.resize((b-a,d-c),Image.Resampling.BOX),(a,c))
            if classify:
                totals += np.asarray(values, dtype=float) * tw * th
                tile_scores.append(values.tolist())
            else:
                winners = values[:, :th, :tw].argmax(axis=0).astype(np.uint8)
                totals += np.bincount(winners.ravel(), minlength=n)
                a, b = [round(pos * width / w) for pos in (left - x, left - x + rw)]
                c, d = [round(pos * height / h) for pos in (top - y, top - y + rh)]
                if b > a and d > c:
                    preview = Image.fromarray(winners).resize((b - a, d - c), Image.Resampling.NEAREST)
                    mask.paste(preview, (a, c))
    from analysis_engine import png_layer,_grid_color
    risk=np.asarray(uncertainty,dtype=float)/255
    extra=dict(uncertainty_png=png_layer(_grid_color(risk,np.ones_like(risk,dtype=bool))),
               mean_uncertainty=sum_uncertainty/pixels,
               uncertainty_measure="1 - highest class probability, not calibrated error risk")
    if classify:
        return _classification(manifest, tiles, totals / pixels, device=runtime.device,
                               score_type="Mean class probability weighted by valid input pixels",
                               tile_scores=tile_scores, valid_sizes=valid_sizes, padding="white",**extra)
    return dict(metrics={"Pixels": pixels, "Classes": n, "Tiles": len(tiles)}, points=[],
                details=dict(manifest=manifest, device=runtime.device, task="segmentation", tiles=tiles,
                             counts=dict(zip(manifest["labels"], map(int, totals))),
                             valid_sizes=valid_sizes, padding="white", units="model output pixels",
                             **_overlay(mask, n),**extra))


def _model(slide, rect, model_path, region=None):
    folder, recipe, saved = read_recipe(model_path)
    if region is not None and recipe["format"] in (*DENSE, COLOUR):
        raise ValueError("Use a rectangular region for classification or semantic segmentation.")
    if recipe["format"] == COLOUR:
        return _colour(slide, rect, saved)
    if not all(slide.info()["mpp"]):
        raise ValueError("Local ONNX models require calibrated slide resolution on both axes.")
    if recipe["format"] in DENSE:
        with tempfile.TemporaryDirectory(prefix="pathadin-preview-") as tmp:
            return _dense(slide, rect, folder, recipe, saved, Path(tmp))
    from large_job import detect
    return detect(slide, rect, (folder, recipe, saved), region, preview=True)


def validate_model_result(item):
    """Check saved inference consistency without loading the local weights."""
    import base64
    import io
    from PIL import Image
    from pathadinai.local_models import identity
    from model_store import COLOUR, DENSE

    def require(ok):
        if not ok:
            raise ValueError("Invalid saved model result.")

    def number(v):
        return type(v) in (float, int) and math.isfinite(v)

    try:
        details, metrics, points = item["details"], item["metrics"], item["points"]
        manifest = details["manifest"]
        labels, fmt = manifest["labels"], manifest["format"]
        require(manifest["id"] == identity(manifest))
        require(isinstance(labels, list) and 1 <= len(labels) <= 128 and
                all(isinstance(v, str) and v for v in labels) and len(set(labels)) == len(labels))
        if "detection_filter" in details:
            require(fmt in ("xyxy", "yolo", "softctm"))
        else:
            require(metrics["Classes"] == len(labels))
        if "palette" in details:
            palette=details["palette"]
            require(fmt in DENSE and isinstance(palette,list) and len(palette)==len(labels)
                    and all(isinstance(row,list) and len(row)==3 and
                            all(type(v) is int and 0<=v<=255 for v in row) for row in palette)
                    and len(set(map(tuple,palette)))==len(palette))
        if "uncertainty_png" in details:
            require(number(details["mean_uncertainty"]) and 0<=details["mean_uncertainty"]<=1)
        if "tile_plan" in details:
            if fmt in DENSE:
                from large_dense import validate
                return validate(item)
            from large_job import validate_plan
            validate_plan(item)
        else:
            tiles = details["tiles"]
            require(isinstance(tiles, list) and 1 <= metrics["Tiles"] == len(tiles) <= _MAX_TILES)
        if fmt in (*DENSE, COLOUR):
            require(not points)
            if fmt in DENSE:
                valid = details["valid_sizes"]
                require(len(valid) == len(tiles) and all(
                    len(v) == 2 and all(type(n) is int and 0 < n <= manifest["edge"] for n in v)
                    for v in valid))
            if fmt != "segmentation":
                scores = details["scores"]
                require(details["task"] == "classification" and set(scores) == set(labels))
                require(all(number(s) and 0 <= s <= 1 for s in scores.values()))
                if fmt == "classification":
                    require(abs(sum(scores.values()) - 1.) <= .001)
                require(metrics["Prediction"] == max(labels, key=scores.__getitem__))
                return
            require(details["task"] == "segmentation")
            require(metrics["Pixels"] == sum(w * h for w, h in valid))
            data = details["mask_png"]
            require(isinstance(data, str) and len(data) <= 6_000_000)
            with Image.open(io.BytesIO(base64.b64decode(data, validate=True)), formats=["PNG"]) as overlay:
                require(overlay.mode == "RGBA" and max(overlay.size) <= 1024 and
                        list(overlay.size) == details["mask_size"])
                overlay.verify()
            require(len(details["palette"]) == len(labels))
            require(set(labels) == set(details["counts"]) and
                    all(type(c) is int and c >= 0 for c in details["counts"].values()) and
                    metrics["Pixels"] == sum(details["counts"].values()))
        else:
            require(fmt in ("xyxy", "yolo", "softctm"))
            require(metrics["Detections"] == len(points))
            require(all(len(details[k]) == len(points) for k in ("scores", "box_sizes", "label_indices")))
            require(all(number(v) and 0 <= v <= 1 for v in details["scores"]))
            require(all(len(pair) == 2 and all(number(v) and v >= 0 for v in pair)
                        for pair in details["box_sizes"]))
            counts = dict.fromkeys(labels, 0)
            for index in details["label_indices"]:
                require(type(index) is int and 0 <= index < len(labels))
                counts[labels[index]] += 1
            require(counts == details["counts"])
            if "detection_filter" in details:
                from large_job import validate_filter
                validate_filter(item)
    except (TypeError, KeyError, AttributeError, OSError, IndexError, OverflowError, ZeroDivisionError,
            Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Invalid saved model result.") from exc


def measure(slide, rect, method, model_path=None, region=None):
    """Return display metrics, audit details and aligned level-zero centres.

    Select 'stain' for generic nuclear DAB, or 'model' for a trusted Pathadin
    model folder, manifest.json or detector recipe beside its ONNX file(s).
    """
    rect = _rectangle(rect, slide.dimensions)
    info = slide.info()
    mpp = info.get("mpp")
    calibrated = bool(mpp and len(mpp) == 2 and all(
        v is not None and math.isfinite(v) and v > 0 for v in mpp
    ))
    if method not in ("stain", "model"):
        raise ValueError("Choose stain measurement or a local model.")
    if method == "model" and not calibrated and not model_path:
        raise ValueError("Local models require calibrated slide resolution on both axes.")
    if mpp and any(v is not None and (not math.isfinite(v) or v <= 0) for v in mpp):
        raise ValueError("Check slide calibration. Expected positive finite MPP values.")
    source = source_digest(slide)
    result = _stain(slide, rect, region) if method == "stain" else _model(slide, rect, model_path, region)
    if source_digest(slide) != source:
        raise ValueError("The slide changed during analysis. Reopen it and try again.")
    result["details"].update(method=method, rect=rect, dimensions=list(slide.dimensions),
                             source_signature_digest=source, mpp=list(mpp) if calibrated else None,
                             **slide_provenance(info))
    return result
