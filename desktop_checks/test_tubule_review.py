"""Field geometry and offline review contract. Private V9 weights are optional."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication, QMainWindow

import model_store
import ready_models
from slide_canvas import contains
import tubule_review as tr
import workspace as ws


def sample_maps():
    maps = np.zeros((2, 160, 160), np.float32)
    maps[0, 20:60, 40:90] = .9
    maps[1, 35:45, 55:75] = .9
    return maps


class GeometryTests(unittest.TestCase):
    def extract(self, maps, channel="wall", threshold=50):
        return tr.proposals(maps, channel, threshold, [100, 200, 1280, 640], [1600, 1000])

    def test_axes_holes_and_mapping(self):
        maps = sample_maps()
        drafts, skipped = self.extract(maps)
        self.assertEqual((len(drafts), skipped), (1, 0))
        draft = drafts[0]
        self.assertFalse(draft["partial"])
        self.assertTrue(contains(draft,*draft["anchor"]))
        self.assertEqual(draft["grid_cells"], 1800)
        self.assertEqual(draft["rect"], [420, 280, 400, 160])
        self.assertEqual(len(draft["holes"]), 1)
        self.assertTrue(contains(draft, 500, 300))
        self.assertFalse(contains(draft, 600, 360))
        self.assertEqual(self.extract(maps, "inner")[0][0]["rect"], [540, 340, 160, 40])
        self.assertEqual(self.extract(maps, threshold=95), ([], 0))
        image = tr.heatmap(maps, "wall")
        self.assertGreater(image.pixelColor(42, 22).alpha(), 220)
        self.assertEqual(image.pixelColor(22, 42).alpha(), 0)
        self.assertEqual(image.pixelColor(60, 40).alpha(), 0)

    def test_fragment_warning_and_limits(self):
        maps = sample_maps()
        maps[0, :20, 40:55] = .9
        maps[0, 140:142, 1:3] = 1
        drafts, _ = self.extract(maps)
        self.assertEqual(len(drafts), 1)
        self.assertTrue(drafts[0]["partial"])
        self.assertEqual(self.extract(np.ones_like(maps), "outer"), ([], 1))
        self.assertEqual(self.extract(np.zeros_like(maps)), ([], 0))
        for value in (np.nan, np.inf, -1, 2):
            maps[0, 0, 0] = value
            with self.assertRaises(ValueError):
                self.extract(maps)
        with self.assertRaises(ValueError):
            self.extract(maps[:, :, :-1])
        with self.assertRaises(ValueError):
            self.extract(sample_maps(), threshold=0)

    def test_eligibility(self):
        field = dict(method="model", metrics={"Tiles": 1}, info={"mpp": [.16, .32]},
                     rect=[100, 200, 1280, 640], details={"field": [1280, 640], "manifest": {}})
        self.assertFalse(tr.available(field))
        self.assertFalse(tr.available(None))
        with patch.object(ready_models, "v9_profile", return_value=True):
            self.assertTrue(tr.available(field))
            self.assertFalse(tr.available(dict(field, polygon=[[0, 0], [1, 1], [1, 0]])))
            self.assertFalse(tr.available(dict(field, rect=[100, 200, 1280, 639])))
            self.assertFalse(tr.available(dict(field, metrics={"Tiles": 2})))
            self.assertFalse(tr.available(dict(field, info={"mpp": None})))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root), PATHADINAI_DATA=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.app = QApplication.instance() or QApplication([])
        self.win = QMainWindow()
        self.addCleanup(self.win.deleteLater)
        self.win.t = str
        self.win.warn = self.fail
        self.win.confirm = lambda text: False
        self.win.doc = ws.empty()

    def attach(self, path):
        win = self.win
        win.card, win.slide = ws.register(path, [.16, .16])
        self.addCleanup(ws.release, win.slide)
        win.region = ws.add_region(win.card, [0, 0, 1280, 1280], "V9 field")
        win.doc["slides"].append(win.card)

    def dialog(self, maps):
        dlg = tr.TubuleDialog(self.win, maps)
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.canvas.set_slide, None)
        self.addCleanup(dlg.close)
        dlg.show()
        self.app.processEvents()
        return dlg

    def test_review_is_opt_in(self):
        raster = self.root / "example.png"
        Image.new("RGB", (1280, 1280), "white").save(raster)
        self.attach(raster)
        self.win.result = dict(rect=list(self.win.region["rect"]))
        maps = sample_maps()
        maps[0, :20, 40:55] = .9
        for line in tr._TEXT.strip().splitlines():
            self.assertEqual(len(line.split("|")), 8)
        for lang in ("en", "et", "ru", "ka", "de", "fr", "es", "it"):
            self.win.lang = lang
            dlg = self.dialog(maps)
            self.assertEqual(dlg.list.count(), 1)
            self.assertTrue(contains(dlg.drafts[0],*dlg.canvas.label_anchors["0"]))
            self.assertFalse(dlg.save.isEnabled())
            dlg.toggle("0")
            self.assertTrue(dlg.save.isEnabled())
            with patch.object(tr, "add_selected") as save:
                dlg.commit()
                save.assert_not_called()
            dlg.channel.setCurrentIndex(2)
            self.assertEqual(dlg.selected(), [])
            dlg.toggle("0")
            dlg.opacity.setValue(0)
            self.assertEqual(dlg.selected(), [0])
            dlg.threshold.setValue(98)
            self.assertEqual(dlg.selected(), [])
            self.assertFalse(dlg.save.isEnabled())
            dlg.trace()
            self.assertTrue(dlg.manual)
            dlg.canvas.set_slide(None)
        self.assertEqual(len(self.win.card["regions"]), 1)

    @unittest.skipUnless(os.environ.get("PATHADIN_TEST_V9_FIELD") and ready_models.bundled(),
                         "Requires private V9 weights and PATHADIN_TEST_V9_FIELD")
    def test_native_model_and_workspace_roundtrip(self):
        model = ready_models.activate(ready_models.V9_KEY)
        self.attach(os.environ["PATHADIN_TEST_V9_FIELD"])
        win = self.win
        result = win.result = ws.analyze(win.card, win.region, "model", model_store.resolve(model["id"]))
        win.doc["results"].append(result)
        self.assertTrue(tr.available(result))
        maps = tr.infer(win.card, result)
        self.assertEqual(maps.shape, (2, 160, 160))
        self.assertTrue(np.all(np.ptp(maps, axis=(1, 2)) > 0))
        dlg = self.dialog(maps)
        for index in range(3):
            dlg.channel.setCurrentIndex(index)
            self.assertTrue(dlg.drafts)
        dlg.toggle("0")
        chosen = [dlg.drafts[0]]
        with patch.object(ws, "ensure_room", side_effect=ValueError("Capacity")):
            with self.assertRaisesRegex(ValueError, "Capacity"):
                tr.add_selected(win.doc, win.card, result, chosen, "wall", 50, "cpu")
        self.assertEqual(len(win.card["regions"]), 1)
        win.confirm = lambda text: True
        dlg.commit()
        self.assertEqual(len(dlg.saved), 1)
        self.assertEqual(len(win.card["regions"]), 2)
        self.assertEqual(tr.add_selected(win.doc, win.card, result, chosen, "wall", 50, "cpu"), [])
        target = self.root / "test.pathadin.json"
        ws.save(target, win.doc)
        self.assertEqual(ws.load(target), win.doc)
        altered = deepcopy(dlg.saved[0])
        altered["polygon"][0][0] += 1
        with self.assertRaises(ValueError):
            tr.validate_metadata(altered, win.card)
        altered = deepcopy(dlg.saved[0])
        altered["tubule"]["partial"] = not altered["tubule"]["partial"]
        with self.assertRaises(ValueError):
            tr.validate_metadata(altered, win.card)
        result["signature"] = "stale"
        with self.assertRaises(ValueError):
            tr.add_selected(win.doc, win.card, result, chosen, "wall", 50, "cpu")


if __name__ == "__main__":
    unittest.main()
