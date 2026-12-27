"""Isolated generated rasters and actual CPU inference. No model downloads."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]

import numpy as np
from PIL import Image

import analysis_engine as ae
from mask_editor import MaskLayer
from methods import DenseRuntime
import model_store as store
import pixel_training as pt
import workspace as ws


class Training(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pixels-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"))
        env.start()
        self.addCleanup(env.stop)
        self.labels = ["Background", "Red"]

    def example(self, size=(128, 128), mpp=(.5, .5), grid=None, polygon=False, invert=False):
        file = self.root / (ws.uid() + ".png")
        colors = ["blue", "red"]
        if invert:
            colors.reverse()
        ox, oy = 9, 7
        w, h = size
        image = Image.new("RGB", (w + 20, h + 18), "white")
        image.paste(colors[0], (ox, oy, ox + w // 2, oy + h))
        image.paste(colors[1], (ox + w // 2, oy, ox + w, oy + h))
        image.save(file)
        card, slide = ws.register(file, list(mpp) if mpp else None)
        ws.release(slide)
        region = ws.add_region(card, [ox, oy, w, h], "Field")
        if polygon:
            region.update(polygon=[[ox, oy], [ox+w, oy], [ox+w, oy+h], [ox, oy+h]],
                          holes=[[[20, 20], [20, 30], [30, 30], [30, 20]]])
        overlay = Image.new("RGBA", grid or size)
        gx, gy = overlay.size
        overlay.paste((50, 180, 95, 140), (0 if invert else gx//2, 0, gx//2 if invert else gx, gy))
        source = dict(id=ws.uid(), time=ws.now(), method="analysis", engine="native/2",
                      **ws.snapshot(card, region), metrics={"Count": 1}, points=[],
                      details=dict(mask_png=ae.png_layer(overlay), protocol=ae.defaults("threshold"),
                                   sampled_size=[w, h], signature=card["stamp"], region_id=region["id"]))
        return card, region, MaskLayer(source, region).record(card, "Manual check")

    def fit(self, examples, mpp=.5):
        return pt.train("Local segmentation", self.labels, mpp, examples)

    def test_learn_and_portable_inference_on_a_different_field(self):
        card, region, review = self.example()
        original = deepcopy(review)
        manifest, info = self.fit([(card, region, review)])
        self.assertEqual(original, review)
        self.assertEqual(json.loads(ws.encode(info)), info)
        self.assertEqual(info["example_ids"], [review["id"]])
        self.assertEqual(info["counts"], dict.fromkeys(self.labels, 8192))
        self.assertEqual(info["training_pixels"], 16384)
        self.assertEqual(info["tile_count"], 1)
        self.assertEqual(manifest["id"], info["model_id"])
        self.assertEqual(manifest["format"], "segmentation")
        self.assertEqual(manifest["output"], "logits")
        self.assertEqual(manifest["sha256"]["model.onnx"], info["model_sha256"])
        package = store.export_package(manifest["id"], self.root / "network.pathadin-model.zip")
        with zipfile.ZipFile(package) as archive:
            self.assertEqual(set(archive.namelist()), {"manifest.json", "model.onnx", "package.json"})
            data = b"".join(archive.read(k) for k in archive.namelist())
            for value in (review["id"], card["name"], card["path"], region["id"], info["sample_sha256"]):
                self.assertNotIn(value.encode(), data)
        target, field, _ = self.example((166, 139), invert=True)
        with patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "other")):
            self.assertEqual(store.list_models(), [])
            self.assertEqual(store.attach(package), manifest)
            result = ws.analyze(target, field, "model", store.resolve(manifest["id"]))
            d = result["details"]
            self.assertEqual(result["metrics"]["Tiles"], 4)
            self.assertLess(abs(d["counts"]["Red"] - 83 * 139), 200)
            img = ae.decode_layer(d["mask_png"])
            self.assertEqual(img.getpixel((40, 100))[:3], tuple(d["palette"][1]))
            self.assertEqual(img.getpixel((140, 50))[:3], tuple(d["palette"][0]))
            doc = dict(ws.empty(), slides=[target], results=[result])
            path = self.root / "saved.json"
            ws.save(path, doc)
            self.assertEqual(ws.load(path), doc)

    def test_mixed_mpp_polygon_exclusion_and_reproducibility(self):
        a = self.example((256, 128), (.25, .5), grid=(256, 128))
        b = self.example(polygon=True)
        manifest, audit = self.fit([a, b])
        self.assertEqual((manifest, audit), self.fit([b, a]))
        rows = {r["review_id"]:r for r in audit["examples"]}
        self.assertEqual(rows[a[2]["id"]]["available"], [8192, 8192])
        self.assertEqual(rows[b[2]["id"]]["available"], [8192 - 121, 8192])
        self.assertEqual(audit["training_pixels"], (16384 - 121) * 2)
        self.assertEqual(audit["tile_count"], 2)
        self.assertEqual(len(store.list_models()), 1)

    def test_partial_tiles_coarse_mask_does_not_repeat_labels(self):
        item = self.example((282, 275), mpp=(.5, .5), grid=(24, 21))
        _, info = self.fit([item])
        self.assertEqual(info["training_pixels"], 24 * 21)
        self.assertEqual(info["tile_count"], 9)
        self.assertEqual(info["examples"][0]["sampled"], [252, 252])

    def test_guided_review_drives_foreground_and_sampling_cap(self):
        from guided_mask import GuidedLayer

        card, field, _ = self.example((256, 256))
        slide = ws.open_registered(card)
        try:
            layer = GuidedLayer(card, field, slide)
            self.assertTrue(layer.add((60, 130), True))
            self.assertTrue(layer.add((185, 130), False))
            reviewed = layer.record(card, "")
        finally:
            ws.release(slide)
        self.labels = ["Background", "Blue"]
        row, info = self.fit([(card, field, reviewed)])
        self.assertEqual(info["training_pixels"], 2 * pt.MAX_PER_CLASS)
        detail = ws.analyze(card, field, "model", store.resolve(row["id"]))["details"]
        image = ae.decode_layer(detail["mask_png"])
        self.assertEqual(image.getpixel((51, 45))[:3], tuple(detail["palette"][1]))
        self.assertEqual(image.getpixel((180, 90))[:3], tuple(detail["palette"][0]))

    def test_numpy_onnx_context_and_logits_match_even_at_tile_edges(self):
        rng = np.random.default_rng(42)
        image = Image.fromarray(rng.integers(0, 256, (128, 128, 3), dtype=np.uint8))
        x = pt._features(image)
        w, b, out, c = params = tuple(rng.normal(size=dim).astype(np.float32)
                                      for dim in ((6, 12), 12, 12, 1))
        expected = np.maximum(0, x @ w + b) @ out + c
        (self.root / "model.onnx").write_bytes(pt._network(params))
        spec = dict(edge=128, format="segmentation", output="logits", labels=self.labels)
        observed = DenseRuntime(self.root, spec)._output(image)[0, 0]
        np.testing.assert_allclose(observed, expected, atol=1e-5, rtol=2e-6)

    def test_reject_stale_source_or_stale_geometry(self):
        card, field, review = self.example()
        other = deepcopy(field)
        other["rect"][0] += 1
        with self.assertRaisesRegex(ValueError, "geometry"):
            self.fit([(card, other, review)])
        for group, key, wrong in (("details", "mpp", [.25, .25]), ("details", "mask_size", [10, 10]),
                                  ("details", "mask_png", "broken"), ("details", "foreground_pixels", 0),
                                  ("info", "coordinate_frame", "different")):
            changed = deepcopy(review)
            changed[group][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.fit([(card, field, changed)])
        with open(card["path"], "ab") as stream:
            stream.write(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.fit([(card, field, review)])
        self.assertEqual(store.list_models(), [])

    def test_only_saved_reviews_one_per_field_and_sufficient_data(self):
        card, field, review = item = self.example()
        copy = dict(review, id=ws.uid())
        for batch in ([], [item, (card, field, copy)], [(card, field, dict(review, engine="native/2"))],
                      [self.example(mpp=None)], [self.example(grid=(2, 2))]):
            with self.assertRaises(ValueError):
                self.fit(batch)
        layer = MaskLayer(review, field)
        layer.data.paste(0, (0, 0, 128, 128))
        with self.assertRaisesRegex(ValueError, "per class"):
            self.fit([(card, field, layer.record(card, ""))])
        for labels in (["Blue"], ["Blue", "Blue"], ["X", "Y", "Z"]):
            with self.assertRaises(ValueError):
                pt.train("Test", labels, .5, [item])
        for mpp in (True, 0, float("nan"), 30):
            with self.assertRaises(ValueError):
                self.fit([item], mpp)
        self.assertEqual(store.list_models(), [])

    def test_limits_apply_before_reading_any_training_tiles(self):
        example = self.example((256, 256))
        with patch.object(pt, "MAX_TILES", 3), patch.object(pt, "_sample") as sample:
            with self.assertRaisesRegex(ValueError, "tiles"):
                self.fit([example])
            sample.assert_not_called()
        self.assertEqual(store.list_models(), [])

    def test_no_registration_when_source_changes_while_fitting(self):
        item = self.example()
        original = pt._fit

        def alter_file(*args):
            with open(item[0]["path"], "ab") as stream:
                stream.write(b"changed")
            return original(*args)

        with patch.object(pt, "_fit", side_effect=alter_file), self.assertRaisesRegex(ValueError, "changed"):
            self.fit([item])
        self.assertEqual(store.list_models(), [])

    def test_constant_inputs_do_not_produce_a_model(self):
        with self.assertRaisesRegex(ValueError, "variation"):
            pt._fit(np.ones((64, 6), dtype=np.float32), np.repeat([0, 1], 32))
        self.assertEqual(store.list_models(), [])


if __name__ == "__main__":
    unittest.main()
