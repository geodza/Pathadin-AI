"""Offline tests for crop-only packages, blinded UI and atomic response imports."""
import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, PngImagePlugin
from PySide6.QtWidgets import QApplication, QMainWindow

import readers as reader
import workspace as ws


class Readings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["readers-test"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reader-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.root / "private"))
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / "PRIVATE_FILENAME.png"
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Author", "PRIVATE_AUTHOR")
        Image.new("RGB", (1360, 340), "#d02e33").save(self.source, pnginfo=meta)
        self.card, slide = ws.register(self.source)
        ws.release(slide)
        self.card["case"] = "PRIVATE_CASE"
        a = ws.add_region(self.card, (0, 0, 100, 100), "PRIVATE_REGION1")
        a.update(polygon=[[0, 0], [100, 0], [0, 100]], holes=[[[10, 10], [20, 10], [20, 20], [10, 20]]],
                 label="PRIVATE_LABEL")
        b = ws.add_region(self.card, (110, 0, 1250, 340), "PRIVATE_REGION2")
        self.plan = dict(id=ws.uid(), name="PRIVATE_STUDY", time=ws.now(), question="What do you see?",
                         fields=[ws.snapshot(self.card, r) for r in (a, b)])
        self.doc = ws.empty()
        self.doc["slides"].append(self.card)
        self.doc["studies"].append(self.plan)
        self.file = self.root / "reader.json"
        self.responses = self.root / "responses.json"

    def prepare(self):
        payload, record = reader.create_set(self.doc, self.plan)
        self.doc["reader_sets"] = [record]
        self.file.write_bytes(payload)
        return reader.load_set(self.file), record

    def test_only_opaque_keys_question_and_clean_masked_rgb(self):
        package, record = self.prepare()
        self.assertEqual(set(package), {"question", "fields"})
        self.assertNotIn("PRIVATE_", self.file.read_text(encoding="utf-8"))
        self.assertNotIn(self.card["id"], self.file.read_text(encoding="utf-8"))
        self.assertNotEqual(record["keys"], reader.create_set(self.doc, self.plan)[1]["keys"])
        for row, snapshot in zip(package["fields"], record["fields"]):
            self.assertEqual(set(row), {"key", "png"})
            image = reader._png(row["png"])
            self.assertEqual(image.info, {})
            if "polygon" in snapshot:
                self.assertEqual(image.getpixel((90, 90)), (255, 255, 255))
                self.assertEqual(image.getpixel((15, 15)), (255, 255, 255))
                self.assertNotEqual(image.getpixel((50, 20)), (255, 255, 255))
            else:
                self.assertEqual(max(image.size), 1024)

    def test_snapshot_survives_draft_edit_and_imports_independent_answers(self):
        package, record = self.prepare()
        self.plan["fields"].pop()
        self.plan["question"] = "A revised question"
        saved = self.root / "study.pathadin.json"
        ws.save(saved, self.doc)
        doc = ws.load(saved)
        self.assertTrue(ws.used(doc, self.card["regions"][1]))
        self.assertEqual(doc["reader_sets"][0]["question"], package["question"])
        for code in ("R1", "R2"):
            self.responses.write_bytes(reader.answers(package, code, ["Yes", "No"]))
            self.assertEqual(reader.receive(doc, self.plan, self.responses), 2)
            with self.assertRaises(ValueError):
                reader.receive(doc, self.plan, self.responses)
        self.assertEqual(len(doc["results"]), 4)
        self.assertEqual(doc["results"][0]["region_id"], record["fields"][0]["region_id"])
        self.assertEqual(doc["results"][0]["metrics"], {"Reader · R1": "Yes"})
        self.assertEqual(doc["results"][3]["metrics"], {"Reader · R2": "No"})
        ws.save(saved, doc)
        self.assertEqual(ws.load(saved), doc)

    def test_damaged_and_wrong_files_rejected_without_partial_import(self):
        package, record = self.prepare()
        with self.assertRaises(ValueError):
            reader.answers(package, "R1", ["ok", " "])
        data = json.loads(reader.answers(package, "R1", ["Full", "Empty"]))
        other = deepcopy(data)
        other["answers"][record["keys"][0]] = "Changed"
        self.responses.write_bytes(ws.encode(other))
        with self.assertRaises(ValueError):
            reader.receive(self.doc, self.plan, self.responses)
        for key, value in [("set_digest", "0" * 64), ("answers", {"missing": "item"})]:
            changed = dict(data, **{key: value})
            changed["response_digest"] = reader._digest({k: v for k, v in changed.items() if k != "response_digest"})
            self.responses.write_bytes(ws.encode(changed))
            with self.assertRaises(ValueError):
                reader.receive(self.doc, self.plan, self.responses)
        record["keys"].reverse()
        self.responses.write_bytes(ws.encode(data))
        with self.assertRaises(ValueError):
            reader.receive(self.doc, self.plan, self.responses)
        self.assertEqual(self.doc["results"], [])

    def test_duplicate_keys_oversized_images_and_metadata_rejected(self):
        package, _ = self.prepare()
        self.file.write_bytes(b'{"question":"a","question":"b","fields":[]}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            reader.load_set(self.file)
        self.file.write_bytes(ws.encode(dict(package, filename="forbidden")))
        with self.assertRaises(ValueError):
            reader.load_set(self.file)
        raw = bytearray(base64.b64decode(package["fields"][0]["png"]))
        struct.pack_into(">I", raw, 16, 100000)
        package["fields"][0]["png"] = base64.b64encode(raw).decode("ascii")
        self.file.write_bytes(ws.encode(package))
        with patch.object(reader.Image, "open", side_effect=AssertionError), self.assertRaises(ValueError):
            reader.load_set(self.file)
        with patch.object(reader, "MAX_BYTES", 24), self.assertRaises(ValueError):
            reader.create_set(self.doc, self.plan)

    def test_save_before_export_and_cancel_rolls_back(self):
        win = Mock(doc=self.doc, dirty=False)
        win.t = str
        win.save.return_value = False
        with patch.object(reader, "_save_path", return_value=self.file):
            reader.export_set(win, self.plan)
            win.confirm.assert_called_once_with(reader.WARNING)
            win.safe_export.assert_not_called()
            self.assertNotIn("reader_sets", self.doc)
            events = []
            win.save.side_effect = lambda: events.append("coordinator") or True
            win.safe_export.side_effect = lambda path, data: events.append("package")
            reader.export_set(win, self.plan)
            self.assertEqual(events, ["coordinator", "package"])
            win.warn.assert_not_called()

    def test_reader_surface_keeps_answers_across_navigation_and_saves(self):
        package, _ = self.prepare()
        dialog = reader.Reader(package, str)
        self.assertIsNone(dialog.parent())
        dialog.code.setText("R3")
        dialog.answer.setText("One")
        dialog.go(1)
        dialog.answer.setText("Two")
        dialog.go(0)
        self.assertEqual(dialog.answer.text(), "One")
        with patch.object(reader, "_save_path", return_value=self.responses):
            dialog.submit()
        self.assertEqual(reader.receive(self.doc, self.plan, self.responses), 2)
        window = QMainWindow()
        window.lang = "en"
        window.t = str
        window.warn = self.fail
        window.idle = lambda: True
        window.show()
        with patch.object(reader.QFileDialog, "getOpenFileName", return_value=(str(self.file), "JSON")), \
                patch.object(reader.Reader, "exec", side_effect=lambda: self.assertFalse(window.isVisible())):
            reader.open_set(window)
        self.assertTrue(window.isVisible())
        window.close()


if __name__ == "__main__":
    unittest.main()
