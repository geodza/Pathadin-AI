from pathlib import Path
import os,copy,tempfile,unittest,time
from unittest.mock import patch
from PIL import Image,ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog
import analysis_engine as ae
import desktop_main
import layer_stack as ls
import workspace as ws


class LayerStack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=desktop_main.application()

    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.home/'profile')))
        self.img=self.home/'Image.png'
        image=Image.new("RGB",(450,300),"white")
        d=ImageDraw.Draw(image)
        d.ellipse((35,30,80,70),fill='#212121')
        d.ellipse((137,201,156,246),fill='#21161a')
        image.save(self.img)
        self.dialog=None
        win=self.win=desktop_main.Window()
        win.warn=self.fail
        win.show()
        win.add_files([str(self.img)])
        self.card=win.card
        region=ws.add_region(self.card,[0,0,350,260],"Field")
        p=ae.defaults("threshold")
        p.update(threshold=90,min_size=5)
        self.a=ae.execute(ae.prepare(win.doc,win.card,region,p)[0],p)
        self.b=copy.deepcopy(self.a)
        self.b["id"]=ws.uid()
        win.doc["results"]+=[self.a,self.b]
        ws.validate(win.doc)
        win.goto(self.a)
        self.assertIn("mask_png",list(ls.components(self.a)))
        self.assertTrue(self.a["points"])
        self.assertTrue(self.a["details"]["mask_png"])
        self.history={r["id"]:r for r in win.doc['results']}

    def tearDown(self):
        if self.dialog is not None:self.dialog.reject()
        self.win.mark(False)
        self.win.close()
        self.app.processEvents()

    def test_validate_references_and_reject_duplicates(self):
        item=ls.entry(self.a,"points")
        items=[item,ls.entry(self.a,"mask_png")]
        ls.validate_layers(dict(self.card,layers=items),self.history)
        for bad in [{"color":"red"},{"visible":1},{"opacity":True},{"opacity":101},
                    {"kind":"uncertainty_png"},{"result":"missing"},{"username":42}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ls.validate_layers(dict(self.card,layers=[dict(item,**bad)]),self.history)
        with self.assertRaises(ValueError):
            ls.validate_layers(dict(self.card,layers=[item,item]),self.history)
        with self.assertRaises(ValueError):
            ls.validate_layers(dict(self.card,layers=items,stamp="stale"),self.history)
        with self.assertRaises(ValueError):
            ls.validate_layers(dict(self.card,layers=items,id="other"),self.history)
        with self.assertRaises(ValueError):
            ls.validate_layers(dict(self.card,layers=items*5),self.history)

    def test_layers_and_active_result_no_double_paint(self):
        win=self.win
        self.card['layers']=[ls.entry(self.a,"points"),ls.entry(self.a,"mask_png")]
        win.overlays()
        self.assertEqual(len(win.canvas._layers),2)
        self.assertIsNone(win.canvas._overlay)
        self.assertFalse(win.canvas._points)
        cached=win.canvas._layers[0].image
        self.card['layers'][1]['opacity']=52
        win.overlays()
        self.assertIs(win.canvas._layers[0].image,cached)
        self.assertAlmostEqual(win.canvas._layers[0].alpha,.52)
        win.toggle_points(False)
        self.assertFalse(win.canvas._layers)
        win.toggle_points(True)
        win.goto(self.b)
        self.assertEqual(len(win.canvas._layers),2)
        self.assertTrue(win.canvas._points)
        self.assertIsNotNone(win.canvas._overlay)
        win.canvas.set_slide(None)
        self.assertFalse(win.canvas._layers or win.canvas._layer_cache)

    def test_manager_cancellation_and_persistence(self):
        win=self.win
        backup=copy.deepcopy(win.doc)
        d=self.dialog=ls.LayerManager(win)
        d.show()
        self.app.processEvents()
        self.assertEqual(len(d.layers),1)
        d.tint("#ff0044")
        d.reject()
        self.assertEqual(win.doc,backup)
        d=self.dialog=ls.LayerManager(win)
        d.show()
        self.app.processEvents()
        i=next(i for i in range(d.source.count()) if tuple(d.source.itemData(i))==(self.b['id'],"mask_png"))
        d.source.setCurrentIndex(i)
        d.add_current()
        self.assertEqual(len(d.layers),2)
        d.tint("#ff0044")
        d.opacity.setValue(67)
        d.list.currentItem().setCheckState(Qt.Unchecked)
        self.assertEqual(len(d.canvas._layers),1)
        d.list.currentItem().setCheckState(Qt.Checked)
        self.assertEqual(len(d.canvas._layers),2)
        d.move(1)
        d.jump(d.list.currentItem())
        self.assertEqual(d.layers[1]["result"],self.b["id"])
        deadline=time.monotonic()+8
        while d.canvas._frame is None and time.monotonic()<deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertIsNotNone(d.canvas._frame)
        output=self.home/'view.png'
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(output),"PNG")):
            d.export()
        self.assertTrue(output.read_bytes().startswith(b'\x89PNG'))
        d.commit()
        self.assertEqual(self.card["layers"][1]["opacity"],67)
        self.assertEqual(self.card["layers"][1]["color"],"#ff0044")
        self.assertEqual(win.doc["results"],backup["results"])
        path=self.home/'layers.pathadin.json'
        ws.save(path,win.doc)
        self.assertEqual(ws.load(path),win.doc)
        d=self.dialog=ls.LayerManager(win)
        d.remove_selected()
        d.remove_selected()
        d.commit()
        self.assertNotIn("layers",self.card)
        self.assertFalse(win.canvas._layers)


if __name__=="__main__":
    unittest.main()
