"""Numerical, offline analysis checks with input-dependent ONNX networks."""
from copy import deepcopy
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]
import numpy as np
from PIL import Image

import analysis_engine as ae
import large_dense
import methods
import model_store as store
import workspace as ws
from test_model_packages import colour_model


class DenseAnalysis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dense-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"))
        env.start()
        self.addCleanup(env.stop)
        self.image = self.root / "image.png"

    def setup_field(self, image, mode, mpp=(8., 8.)):
        image.save(self.image)
        self.card, slide = ws.register(self.image, list(mpp))
        ws.release(slide)
        self.field = ws.add_region(self.card, (0, 0, *image.size), "Area")
        self.doc = ws.empty()
        self.doc["slides"].append(self.card)
        file = self.root / "network.onnx"
        file.write_bytes(colour_model(pixels=mode == "segmentation"))
        row = store.attach(file, dict(name="Colour scores", format=mode, edge=128, mpp=.5,
                                      labels=["Red", "Green", "Blue"]))
        self.path = store.resolve(row["id"])
        self.task = dict(card=self.card, region=self.field, model=row["id"])
        self.protocol = dict(ae.defaults("model"), models=[row["id"]])

    def round_trip(self, result):
        self.doc["results"].append(result)
        path = self.root / "workspace.pathadin.json"
        ws.save(path, self.doc)
        self.assertEqual(ws.load(path), self.doc)

    def test_analysis_4096_tiles_single_load_and_weighted_uncertainty(self):
        image = Image.new("RGB", (512, 512), "red")
        image.paste("white", (256, 0, 512, 512))
        self.setup_field(image, "classification")
        calls = []
        with patch.object(methods, "DenseRuntime", wraps=methods.DenseRuntime) as runtime:
            result = ae.execute(self.task, self.protocol, progress=lambda i, n: calls.append((i, n)))
            runtime.assert_called_once()
        self.assertEqual(calls, [(n, 4096) for n in range(1, 4097)])
        d = result["details"]
        self.assertEqual(result["metrics"], {"Prediction": "Red", "Tiles": 4096, "Classes": 3})
        self.assertEqual(d["tile_plan"]["grid"], [64, 64])
        self.assertEqual(d["tile_plan"]["valid_pixels"], 4096 * 128**2)
        self.assertFalse({"tiles", "valid_sizes", "tile_scores"} & d.keys())
        self.assertLess(len(ws.encode(result)), 65_536)
        red_score = math.e / (math.e + 2)
        self.assertAlmostEqual(d["scores"]["Red"], (red_score + 1/3)/2, places=5)
        self.assertAlmostEqual(d["mean_uncertainty"], 1 - (red_score + 1/3)/2, places=5)
        risk = ae.decode_layer(d["uncertainty_png"])
        self.assertLess(risk.getpixel((40, 100))[0], risk.getpixel((450, 100))[0])
        self.round_trip(result)
        with self.assertRaisesRegex(ValueError, "at most 16"):
            ws.analyze(self.card, self.field, "model", self.path)

    def test_semantic_full_counts_and_crop_edge_tiles(self):
        image = Image.new("RGB", (129, 131), "red")
        image.paste("blue", (64, 0, 129, 131))
        self.setup_field(image, "segmentation")
        result = ae.execute(self.task, self.protocol)
        d = result["details"]
        self.assertEqual(result["metrics"]["Tiles"], 17 * 17)
        self.assertEqual(d["tile_plan"]["final_field"], [1, 3])
        self.assertEqual(d["tile_plan"]["final_valid_size"], [16, 48])
        self.assertEqual(result["metrics"]["Pixels"], 129 * 131 * 16**2)
        self.assertEqual(d["counts"], {"Red": 64 * 131 * 16**2, "Green": 0, "Blue": 65 * 131 * 16**2})
        overlay = ae.decode_layer(d["mask_png"])
        self.assertEqual(overlay.getpixel((63, 130)), (*d["palette"][0], 140))
        self.assertEqual(overlay.getpixel((64, 130)), (*d["palette"][2], 140))
        self.assertAlmostEqual(d["mean_uncertainty"], 2/(math.e + 2), places=5)
        self.round_trip(result)

    def test_small_preview_and_analysis_agree_with_anisotropic_edges(self):
        image = Image.new("RGB", (207, 165), "red")
        image.paste("blue", (128, 0, 207, 165))
        for mode in ("classification", "segmentation"):
            self.setup_field(image, mode, (.5, .75))
            preview = ws.analyze(self.card, self.field, "model", self.path)
            batch = large_dense.run(self.card, self.field, self.path)
            self.assertEqual(preview["metrics"], batch["metrics"])
            metric = "scores" if mode == "classification" else "counts"
            self.assertEqual(preview["details"][metric], batch["details"][metric])
            self.assertAlmostEqual(preview["details"]["mean_uncertainty"],
                                   batch["details"]["mean_uncertainty"], places=6)
            self.doc["results"].append(preview)
            self.round_trip(batch)

    def test_cancel_before_during_and_after_last_tile(self):
        self.setup_field(Image.new("RGB", (40, 40), "red"), "classification")
        for cutoff in (0, 6, 25):
            completed = []
            with self.subTest(cutoff=cutoff), self.assertRaises(InterruptedError):
                large_dense.run(self.card, self.field, self.path,
                                lambda: len(completed) >= cutoff, lambda i, n: completed.append(i))
            self.assertEqual(len(completed), cutoff)
        self.assertEqual(self.doc["results"], [])

    def test_invalid_scope_and_tile_limit_block_runtime(self):
        self.setup_field(Image.new("RGB", (513, 512), "red"), "classification")
        with patch.object(methods, "DenseRuntime", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "4,096"):
                large_dense.run(self.card, self.field, self.path)
            with self.assertRaisesRegex(ValueError, "rectangular"):
                large_dense.run(self.card, dict(self.field, polygon=[[1, 1], [4, 1], [4, 4]]), self.path)

    def test_corrupt_plan_counts_and_masks_are_rejected(self):
        self.setup_field(Image.new("RGB", (24, 24), "red"), "segmentation")
        result = large_dense.run(self.card, self.field, self.path)
        for key, value in [("tile_count", 8), ("valid_sizes", []), ("mask_png", "bad"),
                            ("uncertainty_png", "bad"), ("mean_uncertainty", 2),
                            ("counts", {"Red": 2, "Green": 0, "Blue": 0})]:
            with self.subTest(key=key), patch.dict(result["details"], {key: value}):
                with self.assertRaises(ValueError):
                    methods.validate_model_result(result)
        damaged = deepcopy(result)
        damaged["details"]["tile_plan"]["bounds"] = [5, 1, 2, 1]
        with self.assertRaises(ValueError):
            methods.validate_model_result(damaged)

    def test_stale_source_never_returns_completed_result(self):
        self.setup_field(Image.new("RGB", (24, 24), "red"), "classification")
        def changed(i, n):
            if i == n:
                Image.new("RGB", (18, 19), "blue").save(self.image)
        with self.assertRaisesRegex(ValueError, "slide has changed"):
            large_dense.run(self.card, self.field, self.path, progress=changed)

    def test_fractional_area_projection_conserves_source_mean(self):
        values = np.array([[0., .5, 1.], [.2, .4, .8]])
        risk = np.zeros((1, 2))
        vertical = large_dense._axis(0, 2, 2, 1, 2)
        # Three source tile columns projected into two display pixels.
        for start in range(3):
            horizontal = large_dense._axis(start, 1, 3, 2, 1)
            part = large_dense._integrate(values[:, start:start+1], 1, horizontal)
            risk[:, horizontal[0]] += large_dense._integrate(part, 0, vertical)
        self.assertAlmostEqual(risk.mean(), values.mean())
        self.assertLess(risk[0, 0], risk[0, 1])


if __name__ == "__main__":
    unittest.main()
