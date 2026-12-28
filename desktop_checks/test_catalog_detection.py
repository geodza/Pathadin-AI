"""V9 postprocessing in native preview, expanded analysis and point exports."""
from copy import deepcopy
import csv
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]
from method_tests import graph
from methods import validate_model_result
from pathadinai import local_jobs
import large_job
import model_store
import ready_models
import workspace as ws


LABELS = ["Spermatogonia", "Primary spermatocyte", "Spermatide", "Spermatozoa",
          "Sertoli cell", "Garbage", "Leydig cell"]


class CatalogDetection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="catalog-detection-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"),
                         PATHADINAI_DATA=str(self.root / "scratch"))
        env.start()
        self.addCleanup(env.stop)
        image = self.root / "field.png"
        Image.new("RGB", (256, 128), "white").save(image)
        self.card, slide = ws.register(image, [.5, .5])
        ws.release(slide)
        self.region = ws.add_region(self.card, [0, 0, 128, 128], "Field")
        self.region.update(polygon=[[0, 0], [128, 0], [128, 128], [0, 128]],
                           holes=[[[100, 10], [115, 10], [115, 30], [100, 30]]])
        # A namesake with different weights must retain ordinary detector behaviour.
        path = self.root / "model.onnx"
        path.write_bytes(graph())
        self.manifest = model_store.attach(path, dict(
            name="TestisAI Pyramid", version="9.0 non-commercial research", format="xyxy",
            edge=128, mpp=.5, labels=LABELS))
        self.path = model_store.resolve(self.manifest["id"])
        self.rows = [(0, x, 20., 4., 8., score, label, label) for x, score, label in [
            (12., .36, 0), (24., .359999, 1), (45., .81, 4), (66., .9, 5),
            (79., .64, 6), (86., .1, 6), (105., .77, 5), (109., .11, 0), (110., .8, 4)]]

    def pair(self):
        with patch.object(local_jobs, "_infer", return_value=self.rows):
            return (ws.analyze(self.card, self.region, "model", self.path),
                    large_job.run(self.card, self.region, self.path))

    def roundtrip(self, results):
        doc = ws.empty()
        doc["slides"].append(self.card)
        doc["results"].extend(results)
        path = self.root / "results.pathadin.json"
        ws.save(path, doc)
        self.assertEqual(ws.load(path), doc)

    def test_primary_threshold_holes_and_exports(self):
        from review import Layer, export_bytes
        with patch.object(ready_models, "v9_profile", return_value=True):
            results = self.pair()
            self.roundtrip(results)
            for item in results:
                details = item["details"]
                self.assertEqual(item["metrics"], {"Detections": 2, "Classes": 5, "Tiles": 1})
                self.assertEqual(item["points"], [[12., 20.], [45., 20.]])
                self.assertEqual(details["manifest"], self.manifest)
                self.assertEqual(details["scores"], [.36, .81])
                self.assertEqual(details["label_indices"], [0, 4])
                self.assertEqual(details["box_sizes"], [[4., 8.], [4., 8.]])
                self.assertEqual(details["counts"], dict(zip(LABELS, [1, 0, 0, 0, 1, 0, 0])))
                self.assertEqual(details["detection_filter"], dict(
                    profile="testisai-pyramid-9", minimum_score=.36, primary_classes=5,
                    candidates=6, below_threshold=2, auxiliary=2,
                    auxiliary_counts={"Garbage": 1, "Leydig cell": 1}))
                layer = Layer(item)
                rows = list(csv.DictReader(io.StringIO(export_bytes(layer, None, "csv").decode("utf-8-sig"))))
                self.assertEqual([r["source_class"] for r in rows], [LABELS[0], LABELS[4]])
                self.assertEqual([float(r["model_score"]) for r in rows], [.36, .81])
                geo = json.loads(export_bytes(layer, None, "geojson"))
                self.assertEqual([f["geometry"]["coordinates"] for f in geo["features"]], item["points"])

    def test_namesake_and_legacy_results_keep_original_data(self):
        self.assertFalse(ready_models.v9_profile(self.manifest))
        results = self.pair()
        for item in results:
            self.assertNotIn("detection_filter", item["details"])
            self.assertEqual(item["details"]["label_indices"], [0, 1, 4, 5, 6, 6])
            self.assertEqual(item["metrics"]["Classes"], 7)
            self.assertEqual(item["metrics"]["Detections"], 6)
        # Historical results have no filter and include low and auxiliary scores.
        with patch.object(ready_models, "v9_profile", return_value=True):
            self.roundtrip(results)

    def test_saved_filter_consistency(self):
        with patch.object(ready_models, "v9_profile", return_value=True):
            results = self.pair()
            for item in results:
                record = item["details"]["detection_filter"]
                for key, value in [("minimum_score", .35), ("primary_classes", 6),
                                   ("profile", "other"), ("below_threshold", -1),
                                   ("candidates", 8), ("auxiliary", True),
                                   ("auxiliary_counts", {"Garbage": 2})]:
                    with self.subTest(key=key), patch.dict(record, {key: value}), self.assertRaises(ValueError):
                        validate_model_result(item)
                with patch.dict(item["details"], scores=[.35, .81]), self.assertRaises(ValueError):
                    validate_model_result(item)
                with patch.dict(item["metrics"], Classes=7), self.assertRaises(ValueError):
                    validate_model_result(item)
                altered = deepcopy(item)
                altered["details"]["label_indices"][0] = 5
                altered["details"]["counts"].update({LABELS[0]: 0, LABELS[5]: 1})
                with self.assertRaises(ValueError):
                    validate_model_result(altered)
        for item in results:
            with self.assertRaises(ValueError):
                validate_model_result(item)

    def test_multiple_tiles_and_empty_filtered_field(self):
        region = ws.add_region(self.card, [0, 0, 256, 128], "Multiple tiles")
        def below(slide, model, job, plan, mask, tile, cache):
            i, x, y, w, h = tile
            return [(i, x + 1., y + 1., 1., 1., .25, 1, 1)] * 17000

        with patch.object(ready_models, "v9_profile", return_value=True), \
                patch.object(local_jobs, "_infer", side_effect=below):
            item = large_job.run(self.card, region, self.path)
            self.assertEqual(item["metrics"], {"Detections": 0, "Classes": 5, "Tiles": 3})
            self.assertEqual(item["details"]["detection_filter"]["below_threshold"], 51000)
            self.assertEqual(item["points"], [])
            self.roundtrip([item])

    @unittest.skipUnless(os.environ.get("PATHADIN_TEST_V9_FIELD"), "Supply the original V9 reference PNG")
    def test_reference_v9_field_cpu(self):
        model = ready_models.activate("testisai-pyramid-9")
        self.assertTrue(ready_models.v9_profile(model))
        self.assertEqual(model["labels"], LABELS)
        self.path = model_store.resolve(model["id"])
        self.assertEqual(model_store.device_for(model["id"]), "cpu")
        self.card, slide = ws.register(os.environ["PATHADIN_TEST_V9_FIELD"], [.16, .16])
        ws.release(slide)
        self.assertEqual(self.card["info"]["dimensions"], [1280, 1280])
        self.region = ws.add_region(self.card, [0, 0, 1280, 1280], "Reference")
        preview = ws.analyze(self.card, self.region, "model", self.path)
        expanded = large_job.run(self.card, self.region, self.path)
        self.roundtrip([preview, expanded])
        for result in (preview, expanded):
            self.assertEqual(result["metrics"], {"Detections": 155, "Classes": 5, "Tiles": 1})
            self.assertEqual(result["details"]["counts"], dict(zip(LABELS, [23, 35, 49, 31, 17, 0, 0])))
            audit = result["details"]["detection_filter"]
            self.assertEqual((audit["candidates"], audit["below_threshold"], audit["auxiliary"]),
                             (263, 108, 0))
        self.assertEqual(preview["points"], expanded["points"])


if __name__ == "__main__":
    unittest.main()
