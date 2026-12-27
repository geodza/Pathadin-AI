"""Disposable offline verification of import, inference, training and the native library."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]
import numpy as np
from PIL import Image
from onnx import TensorProto, helper, numpy_helper

from method_tests import graph
from methods import measure, validate_model_result
import model_store as store
import workspace as ws


def graph_scores(values):
    """Build a tiny deterministic class or pixel output for a 128 × 128 RGB input."""
    values = np.asarray(values, dtype="float32")
    source = helper.make_tensor_value_info("in", TensorProto.FLOAT, [1, 3, 128, 128])
    output = helper.make_tensor_value_info("out", TensorProto.FLOAT, list(values.shape))
    node = helper.make_node("Constant", [], ["out"], value=numpy_helper.from_array(values))
    return helper.make_model(helper.make_graph([node], "test", [source], [output]),
                             opset_imports=[helper.make_opsetid("", 13)], ir_version=8).SerializeToString()


class Lab(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="model-lab-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        isolate = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"))
        isolate.start()
        self.addCleanup(isolate.stop)
        self.file = self.root / "detector.onnx"
        self.path = self.root / "field.png"
        image = Image.new("RGB", (256, 128), "#d63026")
        image.paste("#217ac3", (128, 0, 256, 128))
        image.save(self.path)
        self.card, slide = ws.register(self.path, [.5, .5])
        ws.release(slide)
        self.region = ws.add_region(self.card, (0, 0, 128, 128), "Sample")
        self.spec = dict(name="Test", format="xyxy", labels=["A", "B"], edge=128, mpp=.5)
        self.assertEqual(store.list_models(), [])

    def save_result(self, card, region, row):
        path = store.resolve(row["id"])
        result = ws.analyze(card, region, "model", path)
        validate_model_result(result)
        doc = ws.empty()
        doc["slides"].append(card)
        doc["results"].append(result)
        file = self.root / "saved.pathadin.json"
        ws.save(file, doc)
        self.assertEqual(ws.load(file), doc)
        return result

    def test_detector_persistence_polygon_and_source_untouched(self):
        original = graph()
        self.file.write_bytes(original)
        model = store.attach(self.file, self.spec)
        self.assertEqual(store.list_models(), [model])
        self.assertEqual(store.attach(self.file, self.spec), model)
        result = self.save_result(self.card, self.region, model)
        self.assertEqual(result["points"], [[40., 56.]])
        region = dict(self.region, polygon=[[0, 0], [128, 0], [128, 128], [0, 128]],
                      holes=[[[20, 20], [80, 20], [80, 80], [20, 80]]])
        masked = ws.analyze(self.card, region, "model", store.resolve(model["id"]))
        self.assertEqual(masked["points"], [])
        self.assertEqual(masked["details"]["counts"], {"A": 0, "B": 0})
        store.remove(model["id"])
        self.assertEqual(store.list_models(), [])
        with self.assertRaises(ValueError):
            store.resolve(model["id"])
        self.assertEqual(self.file.read_bytes(), original)
        self.assertEqual(store.attach(self.file, self.spec), model)
        self.assertEqual(store.list_models(), [model])

    def test_recipe_identity_damaged_copy_and_repair(self):
        (self.root / "model.onnx").write_bytes(graph())
        path = self.root / "recipe.json"
        path.write_text(json.dumps(self.spec), encoding="utf-8")
        model = store.attach(path)
        key = model["id"]
        path.write_text(json.dumps(model), encoding="utf-8")
        self.assertEqual(store.attach(path), model)
        copy = store.resolve(key).with_name("model.onnx")
        copy.write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            store.resolve(key)
        self.assertEqual(store.attach(path), model)
        self.assertEqual(copy.read_bytes(), graph())
        path.write_text(json.dumps(dict(model, name="changed")), encoding="utf-8")
        with self.assertRaises(ValueError):
            store.attach(path)

    def test_incompatible_graph_rejected_before_registration(self):
        self.file.write_bytes(graph_scores([[.2, .5, .3]]))
        with self.assertRaises(ValueError):
            store.attach(self.file, dict(self.spec, format="classification"))
        self.file.write_bytes(graph_scores([[.9, .8]]))
        with self.assertRaises(ValueError):
            store.attach(self.file, dict(self.spec, format="classification", output="probabilities"))
        with self.assertRaises(ValueError):
            store.attach(self.file, dict(self.spec, format="classification", edge=224))
        self.assertEqual(store.list_models(), [])

    def test_classifier_weighted_predictions_and_polygon_rejection(self):
        self.file.write_bytes(graph_scores([[.25, .75]]))
        model = store.attach(self.file, dict(self.spec, format="classification", output="probabilities"))
        self.file.unlink()
        self.region["rect"] = [4, 8, 217, 96]
        result = self.save_result(self.card, self.region, model)
        self.assertEqual(result["metrics"], {"Classes": 2, "Tiles": 2, "Prediction": "B"})
        self.assertEqual(result["details"]["scores"], {"A": .25, "B": .75})
        self.assertAlmostEqual(result["details"]["mean_uncertainty"],.25)
        from analysis_engine import decode_layer
        self.assertEqual(decode_layer(result["details"]["uncertainty_png"]).size,(217,96))
        self.assertEqual(result["details"]["valid_sizes"], [[128, 96], [89, 96]])
        with self.assertRaises(ValueError):
            ws.analyze(self.card, dict(self.region, polygon=[[4, 8], [221, 8], [221, 104]]),
                       "model", store.resolve(model["id"]))
        result["metrics"]["Prediction"] = "A"
        with self.assertRaises(ValueError):
            validate_model_result(result)

    def test_segmentation_crops_padding_and_stores_preview(self):
        predictions = np.full((1, 1, 128, 128), -6., dtype=np.float32)
        predictions[:, :, :, 64:] = 6.
        self.file.write_bytes(graph_scores(predictions))
        model = store.attach(self.file, dict(self.spec, format="segmentation"))
        self.region["rect"] = [4, 8, 150, 100]
        result = self.save_result(self.card, self.region, model)
        self.assertEqual(result["metrics"], {"Classes": 2, "Tiles": 2, "Pixels": 15000})
        self.assertEqual(result["details"]["counts"], {"A": 8600, "B": 6400})
        self.assertLess(result["details"]["mean_uncertainty"],.003)
        with Image.open(io.BytesIO(base64.b64decode(result["details"]["mask_png"]))) as mask:
            self.assertEqual(mask.size, (150, 100))
            self.assertEqual(mask.mode, "RGBA")
            self.assertNotEqual(mask.getpixel((1, 2)), mask.getpixel((80, 2)))
            self.assertEqual(mask.getpixel((1, 2)), mask.getpixel((135, 2)))
        result["details"]["mask_png"] = "broken"
        with self.assertRaises(ValueError):
            validate_model_result(result)

    def test_train_region_colour_classifier_and_reopen(self):
        card, slide = ws.register(self.path)
        ws.release(slide)
        sample_a = ws.add_region(card, (0, 0, 72, 32), "Red")
        sample_b = ws.add_region(card, (128, 0, 72, 32), "Blue")
        test_b = ws.add_region(card, (172, 64, 80, 48), "New field")
        model = store.train("Colour", [(card, sample_a, "Red"), (card, sample_b, "Blue")])
        self.assertEqual(model["examples"], [1, 1])
        self.assertNotIn(str(self.root), json.dumps(model))
        result = self.save_result(card, test_b, model)
        self.assertEqual(result["metrics"]["Prediction"], "Blue")
        self.assertGreater(result["details"]["scores"]["Blue"], result["details"]["scores"]["Red"])
        with self.assertRaises(ValueError):
            store.train("Test", [(card, sample_a, "Red"), (card, sample_b, "Red")])
        with self.assertRaises(ValueError):
            store.train("Test", [(card, sample_a, "Red"), (card, sample_a, "Blue")])

    def test_offline_registry_boundaries(self):
        for key in ["../other", "", None, 3, "A" * 24]:
            with self.assertRaises(ValueError):
                store.resolve(key)
        for path in ["https://example.invalid/fixture.onnx", r"\\server\share\field.onnx"]:
            with self.assertRaises(ValueError):
                store.attach(path, self.spec)
        (self.root / "cell_detection_20x.onnx").write_bytes(graph())
        (self.root / "tissue_sgm.onnx").write_bytes(graph())
        with self.assertRaisesRegex(ValueError, "original SoftCTM"):
            store.attach(self.root / "cell_detection_20x.onnx")

    def test_native_selection_with_all_languages(self):
        import model_lab
        from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton
        app = QApplication.instance() or QApplication(["lab-test"])
        self.file.write_bytes(graph())
        model = store.attach(self.file, self.spec)
        win = QMainWindow()
        win.model_id = None
        win.doc = ws.empty()
        win.t = str
        win.warn = self.fail
        actions = []
        win.page = actions.append
        win.select_method = actions.append
        for code in ("en", "et", "ru", "ka", "de", "fr", "it", "es"):
            win.lang = code
            page = model_lab.build_models(win)
            self.assertTrue(page.findChildren(QPushButton))
        win.lang = "en"
        page = model_lab.build_models(win)
        activate = next(button for button in page.findChildren(QPushButton)
                        if button.text().strip() == "Use model")
        activate.click()
        self.assertEqual(win.model_id, model["id"])
        self.assertEqual(actions, [0, "model"])
        page.close()
        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
