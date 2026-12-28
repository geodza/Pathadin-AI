"""Keyboard navigation, localized search and workspace bookmarks."""
from pathlib import Path
import copy, os, tempfile, unittest
from unittest.mock import patch
from PIL import Image
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
import desktop_main
import quick_find as find
import workspace as ws


class QuickFind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=desktop_main.application()

    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.home/"profile")))
        w=self.win=desktop_main.Window()
        w.warn=self.fail
        w.show()
        for name in ("Amber","Blue"):
            path=self.home/(name+".png")
            Image.new("RGB",(1024,940),"white").save(path)
            w.add_files([str(path)])
        self.first,self.second=w.doc["slides"]
        w.activate(self.first)
        self.app.processEvents()
        w.input=lambda *_:"North edge"
        w.confirm=lambda *_:True

    def tearDown(self):
        self.win.mark(False)
        self.win.close()
        self.app.processEvents()

    def test_bookmark_jump_remove_validation_and_fit(self):
        w=self.win
        w.canvas.restore_view([615,450,4.0])
        w.bookmark_view()
        self.assertTrue(w.dirty)
        marks=self.first["bookmarks"]
        self.assertEqual(marks[0]["view"],[615,450,4.0])
        path=self.home/"project.pathadin.json"
        ws.save(path,w.doc)
        self.assertEqual(ws.load(path),w.doc)
        for view in ([1,1,0],[1,1,True],[1,1,17],[1,1,float("nan")],[-1,0,1],[0,941,1],"bad"):
            trial=copy.deepcopy(w.doc)
            trial["slides"][0]["bookmarks"][0]["view"]=view
            with self.assertRaises(ValueError):
                ws.validate(trial)
        w.activate(self.second)
        d=find.Palette(w)
        d.query.setText("North AMBer")
        self.assertEqual(len(d.matches),1)
        d.launch()
        d.action()
        self.assertIs(w.card,self.first)
        self.assertEqual(w.canvas.viewpoint(),[615,450,4.0])
        d.delete_bookmark()
        self.assertNotIn("bookmarks",self.first)
        w.canvas.fit()
        w.bookmark_view()
        self.assertIsNone(self.first["bookmarks"][0]["view"])
        w.canvas.zoom_by(4.)
        find.visit(w,w.card,w.card["bookmarks"][0])
        self.assertIsNone(w.canvas.viewpoint())

    def test_languages_and_commands(self):
        w=self.win
        self.assertEqual(w.lang,"en")
        for code in desktop_main.LANGUAGES:
            w.set_language(code)
            d=find.Palette(w)
            d.show()
            d.query.setText(w.t("Layer manager"))
            self.assertTrue(d.matches)
            d.query.clear()
            event=QKeyEvent(QEvent.KeyPress,Qt.Key_Down,Qt.NoModifier)
            self.app.sendEvent(d.query,event)
            self.assertEqual(d.list.currentRow(),1)
            d.query.setText("cell gallery")
            self.assertIn(w.t("Cell gallery"),d.list.item(0).text())
            d.query.setText("no_such_command")
            self.assertFalse(d.matches)
            d.launch()
            self.assertIsNone(d.action)
            d.reject()
            d.deleteLater()
        d=find.Palette(w)
        d.query.setText("Ready models")
        d.launch()
        d.action()
        self.assertEqual(w.model_tab,0)
        self.assertEqual(w.pages.currentIndex(),3)

    def test_region_and_result(self):
        w=self.win
        region=ws.add_region(w.card,[0,0,220,220],"Upper section")
        w.activate(self.second)
        d=find.Palette(w)
        d.query.setText("UPPER amber")
        d.launch()
        d.action()
        self.assertEqual(w.region,region)
        result=ws.analyze(w.card,region,"geometry",None)
        w.record(result)
        w.activate(self.second)
        d=find.Palette(w)
        d.query.setText("results upper")
        d.launch()
        d.action()
        self.assertEqual(w.result,result)
        self.assertIs(w.card,self.first)


if __name__=="__main__":
    unittest.main()
