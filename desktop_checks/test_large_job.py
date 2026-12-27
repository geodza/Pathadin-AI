"""Offline integration checks for streamed, calibrated detector runs."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]
from PIL import Image

from method_tests import graph
from pathadinai import local_jobs, local_runtime
import large_job
import model_store
import workspace as ws


class StreamedDetection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="detector-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        isolate = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"))
        isolate.start()
        self.addCleanup(isolate.stop)
        self.source = self.root / "field.png"
        Image.new("RGB", (560, 560), "white").save(self.source)
        self.card, slide = ws.register(self.source, [.5, .5])
        ws.release(slide)
        self.region = ws.add_region(self.card, (0, 0, 560, 560), "Whole")
        (self.root / "model.onnx").write_bytes(graph())
        recipe = self.root / "detector.json"
        recipe.write_text(json.dumps(dict(name="Test", format="xyxy", edge=128, mpp=.5,
                                          labels=["Other", "Cell"])), encoding="utf-8")
        self.path = model_store.resolve(model_store.attach(recipe)["id"])

    def test_one_model_load_and_twenty_five_tiles_without_materialization(self):
        progress = []
        tiles = local_jobs._tiles

        def streamed(plan, mask):
            for i, tile in enumerate(tiles(plan, mask)):
                self.assertEqual(len(progress), i, "tile iterator consumed ahead of inference")
                yield tile

        with patch.object(local_runtime, "LocalRuntime", wraps=local_runtime.LocalRuntime) as runtime, \
                patch.object(local_jobs, "_tiles", side_effect=streamed):
            result = large_job.run(self.card, self.region, self.path,
                                   lambda: False, lambda i, n: progress.append((i, n)))
            runtime.assert_called_once()
        self.assertEqual(progress, [(i, 25) for i in range(1, 26)])
        self.assertEqual(result["metrics"], {"Detections": 25, "Classes": 2, "Tiles": 25})
        self.assertEqual(len(set(map(tuple, result["points"]))), 25)
        self.assertEqual(result["details"]["counts"], {"Other": 0, "Cell": 25})
        self.assertEqual(result["details"]["tile_count"], 25)
        self.assertNotIn("tiles", result["details"])
        self.assertEqual(result["details"]["tile_plan"]["step"], [112, 112])
        doc = ws.empty()
        doc["slides"].append(self.card)
        doc["results"].append(result)
        path = self.root / "workspace.pathadin.json"
        ws.save(path, doc)
        self.assertEqual(ws.load(path), doc)
        with patch.dict(result["details"], tile_count=24), self.assertRaises(ValueError):
            ws.validate(doc)
        with self.assertRaisesRegex(ValueError, "at most 16"):
            ws.analyze(self.card, self.region, "model", self.path)

    def test_small_scope_preserves_detector_values_and_polygon_holes(self):
        region = dict(self.region, rect=[0, 0, 224, 224],
                      polygon=[[0, 0], [224, 0], [224, 224], [0, 224]],
                      holes=[[[20, 20], [80, 20], [80, 80], [20, 80]]])
        preview = ws.analyze(self.card, region, "model", self.path)
        result = large_job.run(self.card, region, self.path)
        self.assertEqual(result["metrics"], preview["metrics"])
        self.assertEqual(result["points"], preview["points"])
        self.assertEqual(len(result["points"]), 3)
        self.assertNotIn([40., 56.], result["points"])

    def test_cancellation_mid_run_and_after_last_tile(self):
        for stop in (0, 7, 25):
            completed = []
            with self.subTest(stop=stop), self.assertRaises(InterruptedError):
                large_job.run(self.card, self.region, self.path, lambda: len(completed) >= stop,
                              lambda i, total: completed.append(i))
            self.assertEqual(len(completed), stop)

    def test_reject_excess_or_incomplete_coverage(self):
        many = [(0, 10., 10., 1., 1., .5, 0, 0)] * 50_001
        with patch.object(local_jobs, "_infer", return_value=many), self.assertRaisesRegex(ValueError, "50,000"):
            large_job.run(self.card, self.region, self.path)
        with patch.object(local_jobs, "_tiles", return_value=iter(())), self.assertRaisesRegex(ValueError, "incomplete"):
            large_job.run(self.card, self.region, self.path)

    def test_slide_change_during_run_discards_result(self):
        def changed(i, total):
            if i == 2:
                Image.new("RGB", (128, 128), "red").save(self.source)

        with self.assertRaisesRegex(ValueError, "slide has changed"):
            large_job.run(self.card, self.region, self.path, lambda: False, changed)


if __name__ == "__main__":
    unittest.main()
