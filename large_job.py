"""Streaming desktop detector runs with one validated local model per field."""
from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile

import workspace as ws
from model_store import read_recipe, stage_files, device_for
from pathadinai.protocol import slide_provenance


FORMATS = ("xyxy", "yolo", "softctm")
_LAYOUT = "row-major-centre-ownership/1"


def _stop(cancelled):
    if cancelled is not None and cancelled():
        raise InterruptedError("Model run cancelled. No partial result was saved.")


def _count(bounds, step):
    return math.ceil(bounds[2] / step[0]) * math.ceil(bounds[3] / step[1])


def validate_filter(item):
    """Check a saved V9 filter without opening weights. Older results omit the filter."""
    d = item["details"]
    if "detection_filter" not in d:
        return
    from ready_models import V9_KEY, V9_PRIMARY, V9_SCORE, v9_profile

    record = d["detection_filter"]
    manifest = d["manifest"]
    auxiliary = manifest["labels"][V9_PRIMARY:]
    if not (isinstance(record, dict) and v9_profile(manifest)
            and record.get("profile") == V9_KEY
            and record.get("minimum_score") == V9_SCORE
            and type(record.get("primary_classes")) is int
            and record["primary_classes"] == V9_PRIMARY == item["metrics"]["Classes"]
            and all(type(record.get(key)) is int and record[key] >= 0
                    for key in ("candidates", "below_threshold", "auxiliary"))
            and isinstance(record.get("auxiliary_counts"), dict)
            and set(record["auxiliary_counts"]) == set(auxiliary)
            and all(type(n) is int and n >= 0 for n in record["auxiliary_counts"].values())
            and record["auxiliary"] == sum(record["auxiliary_counts"].values())
            and record["candidates"] == len(item["points"]) + record["below_threshold"] + record["auxiliary"]
            and all(score >= V9_SCORE for score in d["scores"])
            and all(label < V9_PRIMARY for label in d["label_indices"])):
        raise ValueError("Invalid saved TestisAI Pyramid 9 detection filter.")


def validate_plan(item):
    """The compact plan describes the entire rectangular tiling, including margins."""
    d = item["details"]
    plan = d["tile_plan"]
    if not (isinstance(plan, dict) and plan.get("layout") == _LAYOUT
            and d["manifest"]["format"] in FORMATS and "tiles" not in d
            and plan["bounds"] == item["rect"] == d["rect"]
            and plan["field"] == d["field"] and plan["step"] == d["step"]
            and len(d["field"]) == len(d["step"]) == 2
            and all(type(n) is int and n > 0 for pair in (d["field"], d["step"]) for n in pair)):
        raise ValueError("Invalid saved detector plan.")
    expected_field = [round(d["manifest"]["edge"] * d["manifest"]["mpp"] / mpp)
                      for mpp in d["mpp"]]
    expected_step = [f if size <= f else f - 2 * (f // 16)
                     for f, size in zip(expected_field, item["rect"][2:])]
    total = _count(plan["bounds"], plan["step"])
    if not (expected_field == d["field"] and expected_step == d["step"]
            and type(d["tile_count"]) is int and
            1 <= d["tile_count"] == total == item["metrics"]["Tiles"] <= 1_000_000):
        raise ValueError("Saved detector coverage is incomplete.")


def detect(slide, rect, source, region, *, preview, cancelled=None, progress=None):
    """Read one tile at a time. Never expose a partly accumulated result."""
    from methods import _region, _inside, _MAX_OBJECTS, _MAX_TILES, detector_runtime
    from pathadinai import local_jobs
    from ready_models import V9_KEY, V9_PRIMARY, V9_SCORE, v9_profile

    folder, recipe, saved = source
    if recipe["format"] not in FORMATS:
        raise ValueError("Select an XYXY, YOLO or SoftCTM detector for an expanded run.")
    if not all(slide.info()["mpp"]):
        raise ValueError("ONNX detectors require calibrated slide resolution on both axes.")
    _stop(cancelled)
    with tempfile.TemporaryDirectory(prefix="pathadin-detector-") as tmp:
        stage = Path(tmp)
        # Plan on the bounding rectangle. Polygon and hole membership are applied
        # to exact centres. Every bounding tile therefore has one known owner.
        request = local_jobs.RequestRun(slide_id="0" * 32, model_id="local",
                                        scope="region", region_id="selection")
        regions = stage / "regions" / request.slide_id
        regions.mkdir(parents=True)
        (regions / "latest.json").write_text(json.dumps({"regions": [_region(rect)]}), encoding="utf-8")
        plan, mask = local_jobs._plan(stage, request, slide, recipe)
        total = _count(plan["bounds"], plan["step"])
        if preview and total > _MAX_TILES:
            raise ValueError(f"Select a smaller region covering at most {_MAX_TILES} model tiles.")
        _stop(cancelled)
        manifest = stage_files(folder, recipe, saved, stage)
        _stop(cancelled)
        device = device_for(manifest["id"])
        runtime = detector_runtime(stage, manifest, device)
        seen, cache, tiles = 0, {}, []
        labels = manifest["labels"]
        counts = dict.fromkeys(labels, 0)
        filter_v9 = v9_profile(manifest)
        if filter_v9:
            below_threshold = 0
            auxiliary_counts = dict.fromkeys(labels[V9_PRIMARY:], 0)
        points, indices, scores, sizes = [], [], [], []
        for tile in local_jobs._tiles(plan, mask):
            _stop(cancelled)
            batch = local_jobs._infer(slide, runtime, manifest, plan, mask, tile, cache)
            _stop(cancelled)
            for _, x, y, width, height, score, label, _ in batch:
                if not _inside(region, x, y):
                    continue
                # Count only owned, in-region candidates. Rejection categories
                # are disjoint, with the score threshold applied first.
                if filter_v9:
                    if score < V9_SCORE:
                        below_threshold += 1
                        continue
                    if label >= V9_PRIMARY:
                        auxiliary_counts[labels[label]] += 1
                        continue
                if len(points) >= _MAX_OBJECTS:
                    raise ValueError("Over 50,000 detections. Split this field into smaller regions. "
                                     "No partial result was saved.")
                counts[labels[label]] += 1
                points.append([x, y])
                indices.append(label)
                scores.append(score)
                sizes.append([width, height])
            if preview:
                tiles.append(list(tile))
            seen += 1
            if progress is not None:
                progress(seen, total)
        del runtime
        _stop(cancelled)
        if seen != total or not seen:
            raise ValueError("Detector coverage is incomplete. No partial result was saved.")
    details = dict(manifest=manifest, device=device, counts=counts, field=plan["field"],
                   step=plan["step"], label_indices=indices, scores=scores, box_sizes=sizes)
    if filter_v9:
        auxiliary = sum(auxiliary_counts.values())
        details["detection_filter"] = dict(
            profile=V9_KEY, minimum_score=V9_SCORE, primary_classes=V9_PRIMARY,
            candidates=len(points) + below_threshold + auxiliary, below_threshold=below_threshold,
            auxiliary=auxiliary, auxiliary_counts=auxiliary_counts,
        )
    if preview:
        details["tiles"] = tiles
    else:
        details.update(tile_count=seen, tile_plan=dict(layout=_LAYOUT, bounds=plan["bounds"],
                                                       field=plan["field"], step=plan["step"]))
    classes = V9_PRIMARY if filter_v9 else len(counts)
    return dict(metrics={"Detections": len(points), "Classes": classes, "Tiles": seen},
                details=details, points=points)


def run(card, region, path, cancelled=None, progress=None):
    """Return one complete workspace result. Caller decides whether to persist it."""
    from methods import validate_model_result

    _stop(cancelled)
    item = dict(id=ws.uid(), time=ws.now(), method="model", engine="5.2.1",
                **ws.snapshot(card, region))
    slide = ws.open_registered(card)
    try:
        info = slide.info()
        rect = ws.bounds(region["rect"], slide.dimensions)
        data = detect(slide, rect, read_recipe(path), region if region.get("polygon") else None,
                      preview=False, cancelled=cancelled, progress=progress)
        data["details"].update(method="model", rect=rect, dimensions=list(slide.dimensions),
                               mpp=list(info["mpp"]), source_signature_digest=card["stamp"],
                               **slide_provenance(info))
        item.update(data)
        validate_model_result(item)
        ws.encode(item)
        ws.check_source(card)
        _stop(cancelled)
        return item
    finally:
        ws.release(slide)
