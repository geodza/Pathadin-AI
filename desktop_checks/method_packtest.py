"""Verify two methods against one saved region in the actual desktop workspace."""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

qa = Path(__file__).resolve().parent
sys.path[:0] = [str(qa.parent), str(qa)]

import numpy as np
from PIL import Image
from skimage.color import hed2rgb

import workspace
from method_tests import graph


class WorkspaceMethods(unittest.TestCase):
    def test_analysis_save_reopen_export(self):
        with tempfile.TemporaryDirectory(prefix="pathadin-packtest-") as tmp:
            root = Path(tmp)
            source = root / "töö.png"
            stains = np.zeros((192, 192, 3), dtype=float)
            y, x = np.ogrid[:192, :192]
            for a, b in [(72, 88), (124, 88), (72, 132), (124, 132), (15, 15)]:
                mask = (x - a)**2 + (y - b)**2 <= 7**2
                stains[mask, 0] = .2 if a == 72 else .02
                stains[mask, 2] = 0 if a == 72 else 2.5
            pixels = np.clip(hed2rgb(stains / math.log(1e6)) * 255, 0, 255).astype("uint8")
            Image.fromarray(pixels).save(source)
            recipe = root / "recipe.json"
            recipe.write_text(json.dumps(dict(name="Test", format="xyxy", edge=128, mpp=.5,
                                               labels=["Other", "Cell"])), encoding="utf-8")
            weights = root / "model.onnx"
            weights.write_bytes(graph())
            checksum = hashlib.sha256(weights.read_bytes()).hexdigest()

            doc = workspace.empty()
            card, slide = workspace.register(source, [.5, .5])
            workspace.release(slide)
            doc["slides"].append(card)
            region = workspace.add_region(card, [32, 32, 128, 128], "Üks")
            doc["results"].append(workspace.analyze(card, region, "model", recipe))
            doc["results"].append(workspace.analyze(card, region, "stain", None))
            weights.unlink()
            recipe.unlink()
            path = root / "workspace.json"
            workspace.save(path, doc)
            restored = workspace.load(path)
            self.assertEqual(restored, doc)
            self.assertTrue(workspace.used(restored, region))
            model, stain = restored["results"]
            for item in (model, stain):
                self.assertEqual(item["region_id"], region["id"])
                self.assertEqual(item["signature"], card["stamp"])
                self.assertEqual(item["details"]["source_signature_digest"], card["stamp"])
                self.assertEqual(item["details"]["mpp"], [.5, .5])
                self.assertEqual(item["rect"], [32, 32, 128, 128])
                self.assertEqual(item["region_name"], "Üks")
            self.assertEqual(model["points"], [[72., 88.]])
            self.assertEqual(model["details"]["counts"], {"Other": 0, "Cell": 1})
            self.assertEqual(model["details"]["manifest"]["sha256"]["model.onnx"], checksum)
            self.assertEqual(model["metrics"], {"Detections": 1, "Classes": 2, "Tiles": 1})
            self.assertEqual(stain["metrics"], {"Nuclei": 4, "DAB positive": 2,
                                               "Positive share": "50.0%", "H-score": 150.0})
            self.assertEqual(stain["details"]["summary"]["class_counts"], [2, 0, 0, 2])
            self.assertEqual(len(stain["points"]), 4)
            export = workspace.results_csv(restored).decode("utf-8-sig")
            rows = list(csv.DictReader(io.StringIO(export)))
            self.assertEqual({r["result_id"] for r in rows}, {model["id"], stain["id"]})
            self.assertEqual({r["region_id"] for r in rows}, {region["id"]})
            self.assertEqual(len(rows), len(model["metrics"]) + len(stain["metrics"]))
        self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
