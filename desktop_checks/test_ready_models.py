"""Catalogue behavior without private slides, weights or a network connection."""
from pathlib import Path
import tempfile
import zipfile
import os
import unittest
from unittest.mock import patch
import ready_models as catalog


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.home/"profile"),
                                      QT_QPA_PLATFORM="offscreen"))
        self.enterContext(patch.object(catalog, "_BUNDLED", self.home / "missing"))

    def test_center_field_clamp_and_anisotropic(self):
        self.assertEqual(catalog.center_rect([1280,1280],[.16,.16]),[0,0,1280,1280])
        self.assertEqual(catalog.center_rect([3000,2000],[.16,.32],[2500,0,.2]),[1720,0,1280,640])
        self.assertEqual(catalog.center_rect([320,1280],[.16,.16]),[0,0,320,1280])
        with self.assertRaises(ValueError):
            catalog.center_rect([3000,2000],[None,.32])

    def test_model_identity_needs_recipe_and_weights(self):
        self.assertFalse(catalog.v9_profile({"name":"TestisAI Pyramid"}))
        self.assertFalse(catalog.v9_profile({"id":catalog.V9_ID, "sha256":{"model.onnx":catalog.V9_SHA256}}))
        with self.assertRaises(ValueError):
            catalog.activate("v9-copy")

    def test_temporary_windows_lock_retries_only_empty_targets(self):
        import model_store
        from unittest.mock import Mock
        error = PermissionError("locked")
        error.winerror = 5
        source, target = Mock(), self.home / "destination"
        source.rename.side_effect = [error, target]
        with patch("time.sleep") as sleep:
            self.assertEqual(model_store._rename_snapshot(source, target), target)
            sleep.assert_called_once()
            target.mkdir()
            source.rename.side_effect = error
            with self.assertRaises(PermissionError):
                model_store._rename_snapshot(source, target)
            sleep.assert_called_once()

    def test_package_extracts_only_the_four_fixed_files(self):
        for prefix in ("TestisAI_Pyramid_9/Pathadin/","TestisAI_V9_Start/V9/"):
            folder = self.home/prefix
            folder.mkdir(parents=True)
            package = self.home/"fixture.zip"
            with zipfile.ZipFile(package, "w") as archive:
                for file in catalog._FILES:
                    archive.writestr(prefix+file,b"invalid")
                archive.writestr(prefix+"../unwanted.py",b"ignored")
                archive.writestr("V9_test.png",b"ignored")
            catalog._from_zip(package, folder)
            self.assertEqual({p.name for p in folder.iterdir()},set(catalog._FILES))
            self.assertFalse((folder.parent/"unwanted.py").exists())
            with patch("model_store._probe") as probe, self.assertRaises(ValueError):
                catalog.activate(catalog.V9_KEY,package)
            probe.assert_not_called()

    def test_missing_files_dont_break_the_model_page(self):
        from PySide6.QtWidgets import QApplication,QMainWindow,QPushButton,QTabWidget
        import model_lab, ready_tab
        app=QApplication.instance() or QApplication(["catalogue"])
        win=QMainWindow()
        win.doc={}
        win.t=str
        win.warn=self.fail
        for code in ("en","et","ru","ka","de","fr","es","it"):
            win.lang=code
            page=model_lab.build_models(win)
            tabs=page.findChild(QTabWidget,"modelTabs")
            self.assertEqual(tabs.count(),2)
            tr=ready_tab.translator(win)
            self.assertEqual(tabs.tabText(0),tr("Ready models"))
            pick=next(b for b in page.findChildren(QPushButton) if b.property("action")=="selectV9")
            self.assertEqual(pick.text().strip(),tr("Choose V9 files"))
            with patch.object(ready_tab.QFileDialog,"getOpenFileName",return_value=("","")), \
                    patch.object(catalog,"activate") as activate:
                pick.click()
            activate.assert_not_called()
            tabs.setCurrentIndex(1)
            self.assertEqual(win.model_tab,1)
            tabs.setCurrentIndex(0)
            page.close()
            page.deleteLater()
        win.close()
        app.processEvents()


if __name__=="__main__":
    unittest.main()
