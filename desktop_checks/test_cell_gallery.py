"""Regression coverage for stable point identities, revisions and bounded Qt pages."""
import csv
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
import zipfile

from PIL import Image,ImageDraw
from PySide6.QtWidgets import QMainWindow
from PySide6.QtCore import QEvent

import cell_gallery as cg
import workspace as ws
from appearance import STYLE


class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from desktop_main import application
        cls.app = application()
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.home/"profile"),
                                      PATHADINAI_DATA=str(self.home/"data")))
        self.path = self.home/"field.png"
        image = Image.new("RGB",(640,512),"#dbc5df")
        draw = ImageDraw.Draw(image)
        points = [[0,0],[10,10],[10,10],[639.95,511.9]]
        for x in range(60,550,70):
            for y in range(40,460,80):
                draw.ellipse([x-3,y-3,x+3,y+3],fill="#74285c")
                points.append([x,y])
        image.save(self.path)
        self.card,self.slide = ws.register(self.path,[.25,.5])
        self.addCleanup(ws.release,self.slide)
        self.region = ws.add_region(self.card,[0,0,640,512],"Field A")
        self.labels = ["Alpha","Beta","=cmd"]*(len(points)//3+1)
        self.source = dict(id=ws.uid(),time=ws.now(),method="observation",engine="manual/1",
                           **ws.snapshot(self.card,self.region),points=points,metrics={"Cells":len(points)},
                           details=dict(feature="Cells",point_count=len(points),labels=self.labels[:len(points)]))
        self.doc = ws.empty()
        self.doc["slides"].append(self.card)
        self.doc["results"].append(self.source)
        ws.validate(self.doc)

    def test_duplicates_and_immutable_revisions(self):
        raw = ws.encode(self.source)
        layer = cg.GalleryLayer(self.source)
        self.assertTrue(layer.change_many([2,4,0],"exclude"))
        self.assertNotIn(2,[row.source for row in layer.rows])
        self.assertIn(1,[row.source for row in layer.rows])
        layer.undo()
        self.assertEqual(len(layer.rows),len(self.source["points"]))
        layer.change_many([0],"confirm")
        layer.change_many([2],"relabel","New")
        layer.change_many([4],"exclude")
        a = layer.record(self.card,self.region)
        self.doc["results"].append(a)
        ws.validate(self.doc)
        warm = cg.GalleryLayer(self.source,a)
        self.assertEqual([warm.state(i) for i in [0,1,2,4]],["Confirmed","Pending","Relabelled","Excluded"])
        warm.change_many([4],"confirm")
        warm.change_many([12,23,2],"exclude")
        b = warm.record(self.card,self.region)
        self.doc["results"].append(b)
        path = self.home/"review.pathadin.json"
        ws.save(path,self.doc)
        doc = ws.load(path)
        self.assertEqual(doc["results"][-1]["details"]["gallery"]["parent_id"],a["id"])
        self.assertEqual(b["details"]["source_id"],self.source["id"])
        self.assertEqual(ws.encode(self.source),raw)
        self.assertTrue(cg.available(b))
        self.assertEqual(cg.GalleryLayer(self.source,b).labels[2],"New")

    def test_invalid_revision_rejected(self):
        layer = cg.GalleryLayer(self.source)
        layer.change_many([1],"exclude")
        layer.change_many([3],"relabel","Third")
        self.doc["results"].append(layer.record(self.card,self.region))
        for mutate in [
            lambda r:r["points"][0].__setitem__(0,13),
            lambda r:r["details"]["gallery"].update(confirmed_indices=[1]),
            lambda r:r["details"].update(removed_source_indices=[]),
            lambda r:r["details"]["gallery"].update(parent_id=r["id"]),
            lambda r:r["details"]["source_indices"].reverse(),
            lambda r:r["details"]["gallery"].update(version=True),
        ]:
            doc=deepcopy(self.doc)
            mutate(doc["results"][-1])
            with self.assertRaises((ValueError,KeyError)):
                ws.validate(doc)

    def test_confidence_and_exports(self):
        points=self.source["points"][:4]
        model = dict(self.source,method="model",points=points,details=dict(
            manifest={"labels":["m", "n"]},label_indices=[1,1,0,0],scores=[.8,.15,.15,.93]))
        layer=cg.GalleryLayer(model)
        self.assertEqual(layer.order(),[1,2,0,3])
        self.assertEqual(layer.order(sort="high"),[3,0,1,2])
        layer.change_many([0,2],"confirm")
        layer.change_many([1],"exclude")
        with self.assertRaises(ValueError):
            layer.export(self.slide,"zip")
        layer.change_many([3],"relabel","=cmd")
        self.assertEqual(layer.order("Confirmed"),[2,0])
        blob = layer.export(self.slide,"zip")
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            rows = list(csv.DictReader(io.StringIO(archive.read("decisions.csv").decode("utf-8-sig"))))
            self.assertEqual([r["status"] for r in rows],["confirmed","excluded","confirmed","relabeled"])
            self.assertEqual(rows[1]["model_score"],"0.15")
            self.assertEqual(rows[3]["class"],"'=cmd")
            self.assertEqual(len(json.loads(archive.read("points.geojson"))["features"]),3)
            self.assertEqual(json.loads(archive.read("provenance.json"))["removed"][0]["source_index"],1)
        self.assertEqual(len(layer.rows),3)
        layer.change_many(range(4),"exclude")
        with self.assertRaises(ValueError):
            layer.export(self.slide,"zip")
        revision=layer.record(self.card,self.region)
        self.assertTrue(cg.available(revision))
        restored=cg.GalleryLayer(model,revision)
        restored.change_many([3],"confirm")
        self.assertEqual(restored.labels[3],"=cmd")

    def test_thumbnail_bounds(self):
        self.assertEqual(cg.crop_box(self.source,0),[-48,-24,96,48])
        crop=cg.thumbnail(self.slide,cg.crop_box(self.source,0))
        self.assertEqual(crop.width(),128)
        self.assertEqual(crop.pixelColor(20,20).name(),"#ffffff")
        self.assertEqual(crop.pixelColor(100,100).name(),"#dbc5df")
        edge=cg.thumbnail(self.slide,cg.crop_box(self.source,3))
        self.assertEqual(edge.pixelColor(110,110).name(),"#ffffff")

    def shell(self):
        win=QMainWindow()
        win.doc,win.card,win.slide = self.doc,self.card,self.slide
        win.result,win.region,win.method = self.source,self.region,"observation"
        win.t=str
        win.warn=self.fail
        win.confirm=lambda msg:True
        win.record=lambda result:self.doc["results"].append(result)
        win.choose=lambda key,result=None:setattr(win,"result",result)
        win.page=Mock()
        win.canvas=Mock()
        self.addCleanup(win.close)
        return win

    def wait(self,dlg):
        deadline = time.monotonic()+10
        while not dlg.ready and time.monotonic()<deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(dlg.ready,dlg.message.text())

    def test_native_gallery(self):
        win=self.shell()
        dlg=cg.Gallery(win)
        self.addCleanup(dlg.reject)
        dlg.show()
        self.wait(dlg)
        self.assertEqual(len(dlg.indices),cg.PAGE)
        self.assertTrue(all(not b.icon().isNull() for b in dlg.tiles))
        dlg.tiles[0].click()
        dlg.class_buttons["Beta"].click()
        self.wait(dlg)
        self.assertEqual(dlg.layer.labels[0],"Beta")
        dlg.pick_all()
        dlg.exclude.click()
        self.wait(dlg)
        self.assertEqual(len(dlg.layer.excluded),cg.PAGE)
        dlg.undo_last()
        self.wait(dlg)
        self.assertFalse(dlg.layer.excluded)
        dlg.move_page(1)
        dlg.move_page(1)
        self.wait(dlg)
        self.assertEqual(dlg.indices[0],25)
        dlg.save.click()
        self.assertTrue(dlg.saved)
        ws.validate(self.doc)
        self.assertNotEqual(win.result["id"],self.source["id"])
        dlg=cg.Gallery(win)
        self.addCleanup(dlg.reject)
        dlg.show()
        self.wait(dlg)
        self.assertEqual(dlg.layer.state(0),"Relabelled")
        dlg.tiles[2].click()
        dlg.jump.click()
        win.canvas.focus_rect.assert_called_once()

    def test_no_stale_slide(self):
        win=self.shell()
        self.path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            cg.Gallery(win)

    @unittest.skipUnless(os.environ.get("PATHADINAI_TEST_ISYNTAX"), "Optional iSyntax test")
    def test_isyntax_gallery(self):
        card,slide=ws.register(os.environ["PATHADINAI_TEST_ISYNTAX"])
        self.addCleanup(ws.release,slide)
        w,h=slide.dimensions
        region=ws.add_region(card,[0,0,w,h],"Section")
        source=dict(self.source,**ws.snapshot(card,region),points=[[w//2,h//2],[0,0],[w-1,h-1]],
                    details=dict(feature="Cells",point_count=3),metrics={"Cells":3})
        win=self.shell()
        win.card,win.slide,win.region,win.result=card,slide,region,source
        win.doc=ws.empty()
        win.doc["slides"].append(card)
        win.doc["results"].append(source)
        ws.validate(win.doc)
        dlg=cg.Gallery(win)
        self.addCleanup(dlg.reject)
        dlg.show()
        self.wait(dlg)
        self.assertEqual(len(dlg.cache),3)
        self.assertEqual(dlg.cache[1].pixelColor(20,20).name(),"#ffffff")
        self.assertEqual(dlg.cache[2].pixelColor(108,108).name(),"#ffffff")
        dlg.wide.click()
        self.wait(dlg)
        self.assertEqual(dlg.cache[0].width(),128)

    def test_languages(self):
        win=self.shell()
        for code in ("en","et","ru","ka","de","fr","es","it"):
            win.lang=code
            dlg=cg.Gallery(win)
            try:
                dlg.show()
                self.wait(dlg)
                self.assertEqual(dlg.windowTitle(),dlg.t("Cell gallery"))
                self.assertLessEqual(dlg.minimumSizeHint().width(),1080)
                dlg.grab()
            finally:
                dlg.reject()
                dlg.deleteLater()
                self.app.sendPostedEvents(None,QEvent.DeferredDelete)


if __name__=="__main__":
    unittest.main()
