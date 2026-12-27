"""Local document and native history regression tests. No sample data required."""
import csv
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image

import workspace as ws


class Fixture(unittest.TestCase):
    def setUp(self):
        context = tempfile.TemporaryDirectory(prefix="workspace-test-")
        self.addCleanup(context.cleanup)
        self.root = Path(context.name)
        self.path = self.root / "töö.pathadin.json"
        self.doc = ws.empty()

    def register(self, folder="a", mpp=None):
        path = self.root / folder / "field.png"
        path.parent.mkdir()
        Image.new("RGB", (192, 128), "white").save(path)
        card, slide = ws.register(path, mpp)
        ws.release(slide)
        self.doc["slides"].append(card)
        region = ws.add_region(card, (16, 8, 80, 60), "Üks")
        return card, region

    def measure(self, card, region):
        result = ws.analyze(card, region, "geometry", None)
        self.doc["results"].append(result)
        return result


class WorkspaceTests(Fixture):
    def test_pixel_dimensions_and_no_assumed_mpp(self):
        card, region = self.register()
        item = self.measure(card, region)
        self.assertEqual(item["metrics"], {"Width": "80 px", "Height": "60 px", "Area": "4,800 px²"})
        self.assertEqual(item["info"]["mpp"], [None, None])
        rows = csv.DictReader(io.StringIO(ws.results_csv(self.doc).decode("utf-8-sig")))
        self.assertEqual({(r["mpp_x"], r["mpp_y"]) for r in rows}, {("", "")})
        with self.assertRaisesRegex(ValueError, "calibrat"):
            ws.analyze(card, region, "model", None)

    def test_anisotropic_calibration_and_region_coordinates(self):
        card, region = self.register(mpp=[.25, .5])
        self.assertEqual(self.measure(card, region)["metrics"],
                         {"Width": "20 µm", "Height": "30 µm", "Area": "600 µm²"})
        feature, = json.loads(ws.regions_geojson(card))["features"]
        self.assertEqual(feature["geometry"]["coordinates"],
                         [[[16, 8], [96, 8], [96, 68], [16, 68], [16, 8]]])
        self.assertEqual(feature["properties"]["region_id"], region["id"])
        self.assertEqual(feature["properties"]["info"]["mpp"], [.25, .5])

    def test_pixel_only_stain_round_trip_and_payload_integrity(self):
        card, region = self.register()
        item = ws.analyze(card, region, "stain", None)
        self.doc["results"].append(item)
        ws.save(self.path, self.doc)
        self.assertEqual(ws.load(self.path), self.doc)
        self.assertEqual(item["metrics"]["Nuclei"], 0)
        for key, value in [("source_signature_digest", "changed"), ("rect", [1, 2, 3, 4]),
                           ("mpp", [.5, .5]), ("intensities", [1])]:
            with self.subTest(key=key), patch.dict(item["details"], {key: value}):
                with self.assertRaises(ValueError):
                    ws.validate(self.doc)

    def test_draft_rejects_fields_disguised_as_results(self):
        card, region = self.register()
        field = ws.snapshot(card, region)
        self.doc["studies"].append(dict(id=ws.uid(), name="Study", time=ws.now(),
                                        question="", fields=[field]))
        ws.validate(self.doc)
        field["method"] = "geometry"
        with self.assertRaises(ValueError):
            ws.validate(self.doc)

    def test_same_basename_across_slides_and_snapshot_names(self):
        a, one = self.register("a")
        b, two = self.register("b", [.5, .5])
        a["case"] = b["case"] = "Case 01"
        one["name"] = " =formula"
        self.measure(a, one)
        self.doc["studies"].append(dict(id=ws.uid(), name="Study", time=ws.now(), question="",
                                        fields=[ws.snapshot(a, one), ws.snapshot(b, two)]))
        one["name"] = "Renamed"
        a["case"] = "Case 02"
        ws.save(self.path, self.doc)
        saved = ws.load(self.path)
        self.assertEqual(saved, self.doc)
        self.assertTrue(ws.used(saved, one))
        self.assertTrue(ws.used(saved, two))
        self.assertEqual(saved["results"][0]["case"], "Case 01")
        self.assertEqual(saved["slides"][0]["case"], "Case 02")
        self.assertEqual([f["slide_id"] for f in saved["studies"][0]["fields"]], [a["id"], b["id"]])
        rows = csv.DictReader(io.StringIO(ws.results_csv(saved).decode("utf-8-sig")))
        self.assertEqual({r["region"] for r in rows}, {"' =formula"})

    def test_replaced_slide_blocks_new_measurements_and_retains_history(self):
        card, region = self.register()
        original = self.measure(card, region)
        ws.save(self.path, self.doc)
        Image.new("RGB", (256, 200), "blue").save(card["path"])
        saved = ws.load(self.path)
        self.assertEqual(saved["results"], [original])
        with self.assertRaises(ValueError):
            ws.open_registered(saved["slides"][0])
        with self.assertRaises(ValueError):
            ws.analyze(card, region, "geometry", None)

    def test_save_and_export_protect_slide(self):
        card, _ = self.register()
        path = Path(card["path"])
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            ws.save(path, self.doc)
        with self.assertRaises(ValueError):
            ws.write(path, b"example export", self.doc)
        self.assertEqual(path.read_bytes(), before)

    def test_export_protects_mirax_companions(self):
        root = self.root / "Specimen"
        companion = root / "level" / "data.dat"
        companion.parent.mkdir(parents=True)
        companion.write_bytes(b"untouched")
        # Exercise only the writer's path guard. No scanner decoder is needed.
        self.doc["slides"].append({"path": str(root.with_suffix(".mrxs"))})
        with self.assertRaises(ValueError):
            ws.write(companion, b"example export", self.doc)
        self.assertEqual(companion.read_bytes(), b"untouched")

    def test_failed_replace_and_over_limit_keep_previous_save(self):
        card, _ = self.register()
        ws.save(self.path, self.doc)
        previous = self.path.read_bytes()
        entries = set(self.root.iterdir())
        card["name"] = "Edited"
        with patch.object(ws.os, "replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                ws.save(self.path, self.doc)
        with patch.object(ws, "LIMIT", 16):
            with self.assertRaises(ValueError):
                ws.save(self.path, self.doc)
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(set(self.root.iterdir()), entries)

    def test_invalid_format_damaged_json_and_mismatched_results(self):
        card, region = self.register()
        result = self.measure(card, region)
        for field, value in [("slide_id", ws.uid()), ("signature", "changed"),
                             ("rect", [1, 2, 3, 4]), ("method", "unknown"), ("id", region["id"])]:
            with self.subTest(field=field), patch.dict(result, {field: value}):
                self.path.write_bytes(ws.encode(self.doc))
                with self.assertRaises(ValueError):
                    ws.load(self.path)
        for raw in [b"", b'{"format":', ws.encode(dict(self.doc, format="unknown/2"))]:
            with self.subTest(raw=raw[:12]):
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    ws.load(self.path)


class NativeHistoryTests(Fixture):
    @classmethod
    def setUpClass(cls):
        from desktop_main import application
        cls.app = application()

    def setUp(self):
        super().setUp()
        from desktop_main import Window
        self.win = Window()
        self.warnings = []
        self.win.warn = self.warnings.append
        self.addCleanup(self.close_window)

    def close_window(self):
        self.win.mark(False)
        self.win.close()
        self.app.processEvents()

    def test_open_specific_earlier_result_on_second_slide(self):
        first, _ = self.register("a")
        second, region = self.register("b", [.5, .5])
        earlier = self.measure(second, region)
        latest = self.measure(second, region)
        ws.save(self.path, self.doc)
        self.win.open_doc(self.path)
        self.assertEqual(self.win.card["id"], first["id"])
        self.win.page(2)
        self.win.goto(self.win.doc["results"][0])
        self.assertEqual(self.win.card["id"], second["id"])
        self.assertEqual(self.win.region["id"], region["id"])
        self.assertEqual(self.win.result["id"], earlier["id"])
        self.win.choose(region["id"])
        self.assertEqual(self.win.result["id"], latest["id"])
        self.assertEqual(self.warnings, [])

    def test_failed_save_keeps_dirty_and_failed_open_keeps_document(self):
        card, _ = self.register()
        ws.save(self.path, self.doc)
        self.win.open_doc(self.path)
        damaged = self.root / "bad.pathadin.json"
        damaged.write_bytes(b"")
        self.win.open_doc(damaged)
        self.assertEqual(self.win.card["id"], card["id"])
        self.assertEqual(self.win.path, self.path)
        self.win.mark()
        # Fail at the shared atomic write boundary, including guarded saves.
        with patch.object(ws, "write", side_effect=PermissionError("locked")):
            self.assertFalse(self.win.save())
        self.assertTrue(self.win.dirty)
        self.assertEqual(len(self.warnings), 2)

    def test_results_filter_supplies_extension_without_overwriting(self):
        self.measure(*self.register())
        ws.save(self.path, self.doc)
        self.win.open_doc(self.path)
        dest = self.root / "table"
        with patch("actions.QFileDialog.getSaveFileName", return_value=(str(dest), "JSON (*.json)")):
            self.win.export("results")
            output = dest.with_suffix(".json")
            self.assertEqual(json.loads(output.read_bytes()), self.doc["results"])
            output.write_bytes(b"existing file")
            self.win.export("results")
            self.assertEqual(output.read_bytes(), b"existing file")
            self.assertEqual(len(self.warnings), 1)


if __name__ == "__main__":
    unittest.main()
