"""V9 packages must retain both immutable notices, even in a second library."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_store as store
import ready_models
from method_tests import graph


class V9Packages(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="v9-package-")))
        self.enterContext(patch.dict(os.environ,
                                     PATHADIN_WORKSPACE_HOME=str(self.root / "sender"),
                                     PATHADINAI_DATA=str(self.root / "data"),
                                     PYTHON_DOTENV_DISABLED="1"))
        self.path = self.root / "private-original.onnx"
        self.path.write_bytes(graph())
        self.recipe = dict(format="xyxy", name="Renamed", labels=["A", "B"], edge=128, mpp=.5)
        self.package = self.root / "example.pathadin-model.zip"
        self.notices = {"NOTICE.txt": b"Test notice\n", "LICENSE-Lunit.txt": b"Test license\n"}
        # Exercise the real package path without requiring the private model.
        self.enterContext(patch.multiple(
            ready_models,
            V9_SHA256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
            V9_NOTICE_HASHES={k: hashlib.sha256(v).hexdigest() for k, v in self.notices.items()},
            v9_notices=Mock(return_value=self.notices),
            _BUNDLED=self.root / "no-private-models",
        ))

    def export(self):
        row = store.attach(self.path, self.recipe)
        store.export_package(row["id"], self.package)
        return row

    def test_round_trip_with_no_private_files_on_the_recipient(self):
        row = self.export()
        with zipfile.ZipFile(self.package) as z:
            self.assertEqual(set(z.namelist()),
                             {"package.json", "manifest.json", "model.onnx", *self.notices})
            for name, data in self.notices.items():
                self.assertEqual(z.read(name), data)
            self.assertNotIn(b"private-original", z.read("manifest.json"))
            self.assertNotIn(str(self.root).encode(), self.package.read_bytes())
        ready_models.v9_notices.side_effect = AssertionError("Used local V9 files on the recipient")
        for existing in (False, True):
            with self.subTest(previously_attached=existing):
                os.environ["PATHADIN_WORKSPACE_HOME"] = str(self.root / f"recipient-{existing}")
                if existing:
                    store.attach(self.path, self.recipe)
                self.assertEqual(store.import_package(self.package), row)
                copy = self.root / f"copy-{existing}.zip"
                store.export_package(row["id"], copy)
                self.assertEqual(copy.read_bytes(), self.package.read_bytes())
                folder = store.resolve(row["id"]).parent
                (folder / "NOTICE.txt").write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    store.export_package(row["id"], self.root / "invalid.zip")
                self.assertFalse((self.root / "invalid.zip").exists())

    def test_invalid_export_material_creates_no_file(self):
        row = store.attach(self.path, self.recipe)
        for contents in ({}, {"NOTICE.txt": b"only"}, dict(self.notices, other=b"private"),
                         {**self.notices, "LICENSE-Lunit.txt": b"altered"}):
            with self.subTest(files=list(contents)), self.assertRaises(ValueError):
                ready_models.v9_notices.return_value = contents
                store.export_package(row["id"], self.package)
            self.assertFalse(self.package.exists())
        ready_models.v9_notices.side_effect = FileNotFoundError()
        with self.assertRaises(ValueError):
            store.export_package(row["id"], self.package)
        self.assertFalse(self.package.exists())

    def test_missing_modified_or_substituted_notices_are_rejected(self):
        self.export()
        with zipfile.ZipFile(self.package) as z:
            contents = {name: z.read(name) for name in z.namelist()}
        os.environ["PATHADIN_WORKSPACE_HOME"] = str(self.root / "recipient")
        cases = [{k: v for k, v in contents.items() if k not in self.notices}]
        for name in self.notices:
            others = {k: v for k, v in contents.items() if k != name}
            cases.extend([others, {**others, name: b"tampered"},
                          {**others, "LICENSE-SoftCTM.txt": contents[name]}])
        for i, case in enumerate(cases):
            with self.subTest(case=i):
                with zipfile.ZipFile(self.package, "w") as z:
                    for name, data in case.items():
                        z.writestr(name, data)
                with self.assertRaises(ValueError):
                    store.import_package(self.package)
                self.assertEqual(store.list_models(), [])

    def test_generic_package_does_not_read_or_accept_v9_notices(self):
        ready_models.V9_SHA256 = "0" * 64
        ready_models.v9_notices.side_effect = AssertionError("Requested files for another model")
        row = self.export()
        os.environ["PATHADIN_WORKSPACE_HOME"] = str(self.root / "recipient")
        self.assertEqual(store.import_package(self.package), row)
        with zipfile.ZipFile(self.package, "a") as z:
            for name, data in self.notices.items():
                z.writestr(name, data)
        with self.assertRaises(ValueError):
            store.import_package(self.package)

    def test_generic_recipe_keeps_sidecars_without_private_payload(self):
        ready_models.v9_notices.side_effect = AssertionError("Tried local private catalogue")
        self.path.rename(self.root / "model.onnx")
        recipe = self.root / "recipe.json"
        recipe.write_text(json.dumps(self.recipe), encoding="utf-8")
        (self.root / "NOTICE.txt").write_bytes(self.notices["NOTICE.txt"])
        with self.assertRaises(ValueError):
            store.attach(recipe)
        self.assertEqual(store.list_models(), [])
        (self.root / "LICENSE-Lunit.txt").write_bytes(self.notices["LICENSE-Lunit.txt"])
        row = store.attach(recipe)
        for name in self.notices:
            (self.root / name).unlink()
        store.export_package(row["id"], self.package)
        with zipfile.ZipFile(self.package) as z:
            for name, data in self.notices.items():
                self.assertEqual(z.read(name), data)


if __name__ == "__main__":
    unittest.main()
