"""Package safety and numerical adapter tests with local, generated ONNX graphs."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]
import numpy as np
from onnx import TensorProto, helper
from PIL import Image

import model_store as store
import workspace as ws
from method_tests import graph
from test_lab import graph_scores
from methods import validate_model_result


def colour_model(layout="NCHW", pixels=False):
    """Mean logits or a map of logits, directly dependent on actual input channels."""
    dims = [1, 128, 128, 3] if layout == "NHWC" else [1, 3, 128, 128]
    src = helper.make_tensor_value_info("src", TensorProto.FLOAT, dims)
    dest = helper.make_tensor_value_info("dest", TensorProto.FLOAT, dims if pixels else [1, 3])
    node = (helper.make_node("Identity", ["src"], ["dest"]) if pixels else
            helper.make_node("ReduceMean", ["src"], ["dest"],
                             axes=[1, 2] if layout == "NHWC" else [2, 3], keepdims=0))
    return helper.make_model(helper.make_graph([node], "colour", [src], [dest]),
                             opset_imports=[helper.make_opsetid("", 13)], ir_version=8).SerializeToString()


class Models(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="models-offline-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "library"))
        env.start()
        self.addCleanup(env.stop)
        devices = patch.dict(store._DEVICES, {}, clear=True)
        devices.start()
        self.addCleanup(devices.stop)
        self.model = self.root / "private-source.onnx"
        self.model.write_bytes(graph())
        self.archive = self.root / ("transfer" + store.PACKAGE_SUFFIX)
        self.image = self.root / "private-slide.png"
        Image.new("RGB", (128, 128), (255, 0, 0)).save(self.image)
        self.card, slide = ws.register(self.image, [.5, .5])
        ws.release(slide)
        self.field = ws.add_region(self.card, (0, 0, 128, 128), "private-label")
        self.spec = dict(name="Test", version="1", stain="H&E", format="xyxy",
                         labels=["Class A", "Class B"], edge=128, mpp=.5)

    def infer(self, row):
        result = ws.analyze(self.card, self.field, "model", store.resolve(row["id"]))
        validate_model_result(result)
        return result

    def transfer(self, row):
        store.export_package(row["id"], self.archive)
        with self.assertRaises(ValueError):
            store.export_package(row["id"], self.archive)
        os.environ["PATHADIN_WORKSPACE_HOME"] = str(self.root / "recipient")
        self.assertEqual(store.list_models(), [])
        imported = store.attach(self.archive)
        self.assertEqual(imported, row)
        self.assertEqual(store.list_models(), [row])
        return imported

    def test_detector_legacy_id_and_portable_package_without_paths(self):
        from pathadinai.local_models import Detector, identity, sha
        legacy = Detector.model_validate(self.spec).model_dump(mode="json")
        expected = identity(dict(legacy, file="model.onnx", sha256={"model.onnx": sha(self.model)}))
        row = store.attach(self.model, self.spec)
        self.assertEqual(row["id"], expected)
        transferred = self.transfer(row)
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), {"model.onnx", "manifest.json", "package.json"})
            self.assertEqual(z.read("model.onnx"), self.model.read_bytes())
            self.assertNotIn(b"private-", z.read("manifest.json"))
        self.assertEqual(self.infer(transferred)["points"], [[40., 56.]])

    def test_colour_prototypes_round_trip_without_pixels(self):
        path = self.root / "blue.png"
        Image.new("RGB", (128, 128), "blue").save(path)
        other, slide = ws.register(path)
        ws.release(slide)
        region = ws.add_region(other, (0, 0, 128, 128), "Blue sample")
        row = store.train("Colour", [(self.card, self.field, "Red"), (other, region, "Blue")])
        imported = self.transfer(row)
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), {"manifest.json", "package.json"})
        self.assertEqual(self.infer(imported)["metrics"]["Prediction"], "Red")

    def test_reject_extra_missing_duplicate_or_tampered_files(self):
        row = store.attach(self.model, self.spec)
        store.export_package(row["id"], self.archive)
        with zipfile.ZipFile(self.archive) as z:
            original = {name: z.read(name) for name in z.namelist()}
        os.environ["PATHADIN_WORKSPACE_HOME"] = str(self.root / "recipient")
        crafted = self.root / "bad.zip"
        link = zipfile.ZipInfo("model.onnx")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        attacks = [
            [*original.items(), ("../write.txt", b"no")],
            [*original.items(), ("manifest.json", original["manifest.json"])],
            [*original.items(), ("other/stowaway.bin", b"other")],
            [(k, v) for k, v in original.items() if k != "model.onnx"],
            [(k, b"changed" if k == "model.onnx" else v) for k, v in original.items()],
            [(link if k == "model.onnx" else k, v) for k, v in original.items()],
            [(k, b"{}" if k == "package.json" else v) for k, v in original.items()],
        ]
        for number, entries in enumerate(attacks):
            with self.subTest(case=number), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(crafted, "w") as archive:
                    for name, value in entries:
                        archive.writestr(name, value)
                with self.assertRaises(ValueError):
                    store.import_package(crafted)
                self.assertEqual(store.list_models(), [])
        self.assertFalse((self.root / "write.txt").exists())
        with zipfile.ZipFile(crafted, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, payload in original.items():
                z.writestr(name, payload)
        with self.assertRaises(ValueError):
            store.import_package(crafted)
        crafted.write_bytes(self.archive.read_bytes()[:-3])
        with self.assertRaises(ValueError):
            store.import_package(crafted)
        self.assertEqual(store.list_models(), [])

    def test_nhwc_bgr_input_affects_real_class_probabilities(self):
        self.model.write_bytes(colour_model("NHWC"))
        recipe = dict(self.spec, format="classification", labels=["A", "B", "C"], layout="NHWC",
                      mean=[.1, .2, .5], std=[1., 2., .25], channel_order="BGR")
        row = store.attach(self.model, recipe)
        imported = self.transfer(row)
        result = self.infer(imported)
        self.assertEqual(result["details"]["device"], "cpu")
        self.assertEqual(result["metrics"]["Prediction"], "C")
        expected = np.exp([-.1, -.1, 2.])
        expected /= expected.sum()
        np.testing.assert_allclose(list(result["details"]["scores"].values()), expected, atol=.001)
        rgb = store.attach(self.model, dict(recipe, channel_order="RGB"))
        self.assertNotEqual(row["id"], rgb["id"])
        self.assertEqual(self.infer(rgb)["metrics"]["Prediction"], "A")

    def test_nhwc_segmentation_and_mismatched_axes(self):
        self.model.write_bytes(colour_model("NHWC", pixels=True))
        recipe = dict(self.spec, format="segmentation", labels=["A", "B", "C"],
                      layout="NHWC", output_layout="NHWC")
        self.assertEqual(self.infer(store.attach(self.model, recipe))["details"]["counts"],
                         {"A": 128 ** 2, "B": 0, "C": 0})
        for bad in (dict(layout="NCHW"), dict(output_layout="NCHW"), dict(channel_order="bad"),
                    dict(layout="bad"), dict(std=[1, 0, 1]), dict(device="cuda")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.attach(self.model, dict(recipe, **bad))

    def test_objectness_and_normalized_coordinates(self):
        self.model.write_bytes(graph_scores([[[.5, .25, .25, .5, .8, .9, .2]]]))
        row = store.attach(self.model, dict(self.spec, format="yolo", objectness=True,
                                             coordinates="normalized", channel_order="BGR"))
        result = self.infer(row)
        self.assertEqual(result["points"], [[64., 32.]])
        self.assertEqual(result["details"]["box_sizes"], [[32., 64.]])
        self.assertEqual(result["details"]["label_indices"], [0])
        self.assertAlmostEqual(result["details"]["scores"][0], .72, places=5)
        self.model.write_bytes(graph_scores([[[.25, .25, .75, .75, .7, 1]]]))
        xyxy = self.infer(store.attach(self.model, dict(self.spec, coordinates="normalized")))
        self.assertEqual(xyxy["points"], [[64., 64.]])

    def test_cpu_default_no_automatic_acceleration(self):
        with patch("pathadinai.local_runtime._cuda_works", side_effect=AssertionError):
            row = store.attach(self.model, self.spec)
            self.assertEqual(self.infer(row)["details"]["device"], "cpu")
        key = row["id"]
        with patch.object(store, "cuda_candidate", return_value=False), self.assertRaisesRegex(ValueError, "CUDA"):
            store.select_device(key, "cuda")
        self.assertEqual(store.device_for(key), "cpu")
        with self.assertRaises(ValueError):
            store.select_device(key, "remote")

    @unittest.skipUnless(os.environ.get("PATHADIN_TEST_GPU") == "1", "Optional explicit CUDA check")
    def test_opt_in_cuda_on_supported_host(self):
        from pathadinai.local_runtime import _cuda_works
        if not store.cuda_candidate() or not _cuda_works():
            self.skipTest("No working CUDA provider on this build host")
        self.model.write_bytes(colour_model())
        model = store.attach(self.model, dict(self.spec, labels=["A", "B", "C"],
                                              channel_order="BGR", format="classification"))
        key = model["id"]
        self.assertEqual(store.select_device(key, "cuda"), "cuda")
        actual = self.infer(model)
        self.assertEqual(actual["details"]["device"], "cuda")
        self.assertEqual(actual["metrics"]["Prediction"], "C")
        self.assertEqual(store.select_device(key, "cpu"), "cpu")
        self.assertEqual(self.infer(model)["details"]["device"], "cpu")

    def test_configuration_ui_and_device_selection_in_all_languages(self):
        import model_lab
        from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLineEdit, QMainWindow, QPushButton
        app = QApplication.instance() or QApplication(["lab-test"])
        store.attach(self.model, self.spec)
        window = QMainWindow()
        window.lang = "en"
        window.warn = self.fail
        window.t = str
        window.review_queue = lambda: None

        def configure(dialog):
            combos = dialog.findChildren(QComboBox)
            for value in ("objectness", "BGR", "NHWC", "normalized", "imagenet"):
                combo = next(c for c in combos if c.findData(value) >= 0)
                combo.setCurrentIndex(combo.findData(value))
            for line in dialog.findChildren(QLineEdit):
                if not line.text():
                    line.setText("A, B")
            return QDialog.Accepted

        with patch.object(QDialog, "exec", configure):
            config = model_lab._configure(window, self.model)
        self.assertEqual(config["mean"], [.406, .456, .485])
        self.assertTrue(config["objectness"])
        self.assertEqual(config["coordinates"], "normalized")
        self.assertEqual(config["layout"], "NHWC")
        for code in ("en", "et", "ru", "ka", "de", "fr", "it", "es"):
            window.lang = code
            page = model_lab.build_models(window)
            text = {b.text().strip() for b in page.findChildren(QPushButton)}
            self.assertIn("Review queue", text)
            self.assertIn(model_lab._translator(window)("Export package"), text)
            page.close()
        window.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
