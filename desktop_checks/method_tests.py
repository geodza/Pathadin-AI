"""Offline tests. Add the engine and desktop source directories to PYTHONPATH."""
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from skimage.color import hed2rgb

from methods import measure
from pathadinai.slide import Slide


def graph():
    """Tiny constant detector for verifying XYXY decoding and coordinate mapping."""
    from onnx import TensorProto, helper

    pixel = helper.make_tensor_value_info("in", TensorProto.FLOAT, [1, 3, 128, 128])
    output = helper.make_tensor_value_info("out", TensorProto.FLOAT, [1, 1, 6])
    box = helper.make_tensor("box", TensorProto.FLOAT, [1, 1, 6], [16, 24, 64, 88, .75, 1])
    node = helper.make_node("Constant", [], ["out"], value=box)
    return helper.make_model(helper.make_graph([node], "test", [pixel], [output]),
                             opset_imports=[helper.make_opsetid("", 13)], ir_version=8).SerializeToString()


class MethodTests(unittest.TestCase):
    def setUp(self):
        context = tempfile.TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.folder = Path(context.name)
        self.image = self.folder / "field.png"
        Image.new("RGB", (1152, 384), "white").save(self.image)
        self.manifest = self.folder / "manifest.json"
        self.manifest.write_text(json.dumps(dict(name="Test", format="xyxy", edge=128, mpp=.5,
                                                labels=["Other", "Cell"])), encoding="utf-8")
        for transport in ("HTTPTransport.handle_request", "AsyncHTTPTransport.handle_async_request"):
            guard = patch("httpx." + transport, side_effect=AssertionError("Unexpected network access"))
            self.addCleanup(guard.stop)
            self.addCleanup(guard.start().assert_not_called)

    def test_generic_count_across_two_fields(self):
        stains = np.zeros((384, 1152, 3), dtype=float)
        y, x = np.ogrid[:384, :1152]
        for a in (80, 980, 1024, 1090):
            mask = (x - a)**2 + (y - 128)**2 <= 7**2
            stains[mask, 0] = .2 if a != 1090 else .02
            stains[mask, 2] = 0 if a != 1090 else 2.5
        Image.fromarray(np.clip(hed2rgb(stains / math.log(1e6)) * 255, 0, 255).astype("uint8")).save(self.image)
        result = measure(Slide(self.image, [.5, .5]), (900, 0, 252, 300), "stain")
        self.assertEqual(result["metrics"], {"Nuclei": 3, "DAB positive": 1,
                                             "Positive share": "33.3%", "H-score": 100.0})
        self.assertEqual(result["details"]["intensities"], [0, 0, 3])
        self.assertEqual([int(x) for x, _ in result["points"]], [980, 1024, 1090])
        self.assertEqual(len(result["details"]["fields"]), 2)
        json.dumps(result, allow_nan=False)

    def test_blank_uncalibrated(self):
        result = measure(Slide(self.image), (0, 0, 120, 120), "stain")
        self.assertIsNone(result["details"]["mpp"])
        self.assertIsNone(result["details"]["summary"]["pooled_positive_percent"])
        self.assertEqual(result["metrics"]["Positive share"], "—")
        self.assertEqual(result["points"], [])
        json.dumps(result, allow_nan=False)

    def test_guardrails(self):
        slide = Slide(self.image)
        for area in [(0, 0, 0, 11), (0, 0, 5), (1, 1, 1.1, 1), (-1, 0, 55, 55),
                     (0, True, 44, 44), (0, 0, 1, math.inf), (0, 0, 1, 385)]:
            with self.subTest(area=area), self.assertRaises(ValueError):
                measure(slide, area, "stain")
        with self.assertRaisesRegex(ValueError, "calibrated"):
            measure(slide, (0, 0, 128, 128), "model", self.manifest)
        with self.assertRaisesRegex(ValueError, "at most 16"):
            measure(Slide(self.image, [.5, .5]), (0, 0, 1152, 384), "model", self.manifest)
        with patch.object(slide, "dimensions", (5000, 5000)), self.assertRaisesRegex(ValueError, "source pixels"):
            measure(slide, (0, 0, 2100, 2100), "stain")

    def test_changed_slide_drops_result(self):
        with patch("methods.source_digest", side_effect=["old", "new"]), self.assertRaisesRegex(ValueError, "changed"):
            measure(Slide(self.image), (0, 0, 128, 128), "stain")

    def test_model_calibration_manifest_and_hash(self):
        weights = self.folder / "model.onnx"
        weights.write_bytes(graph())
        slide = Slide(self.image, [.25, .5])
        rect = (500, 60, 256, 128)
        result = measure(slide, rect, "model", self.manifest)
        self.assertEqual(result["points"], [[580., 116.]])
        self.assertEqual(result["details"]["scores"], [.75])
        self.assertEqual(result["details"]["counts"], {"Other": 0, "Cell": 1})
        self.assertEqual(result["details"]["box_sizes"], [[96., 64.]])
        self.assertNotIn(str(self.folder), json.dumps(result, allow_nan=False))
        self.manifest.write_text(json.dumps(result["details"]["manifest"]), encoding="utf-8")
        self.assertEqual(measure(slide, rect, "model", self.folder), result)
        weights.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "weights"):
            measure(slide, rect, "model", self.folder)

    def test_partial_model_windows_and_padding(self):
        (self.folder / "model.onnx").write_bytes(graph())
        slide = Slide(self.image, [.5, .5])
        result = measure(slide, (10, 10, 200, 128), "model", self.manifest)
        self.assertEqual(result["metrics"]["Tiles"], 2)
        self.assertEqual(result["points"], [[42., 66.], [142., 66.]])
        result = measure(slide, (10, 10, 8, 8), "model", self.manifest)
        self.assertEqual(result["points"], [])

    @unittest.skipUnless(os.environ.get("PATHADINAI_TEST_ISYNTAX"), "Optional iSyntax test")
    def test_isyntax(self):
        slide = Slide(os.environ["PATHADINAI_TEST_ISYNTAX"])
        (self.folder / "model.onnx").write_bytes(graph())
        x, y = [size // 2 for size in slide.dimensions]
        for method in ["model", "stain"]:
            result = measure(slide, (x, y, 128, 128), method, self.manifest)
            self.assertEqual(result["details"]["coordinate_frame"], "isyntax_uncropped_level_zero")
            self.assertTrue(all(x <= a < x + 128 and y <= b < y + 128 for a, b in result["points"]))
            json.dumps(result, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
