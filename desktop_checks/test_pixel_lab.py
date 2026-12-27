"""Exercise the entire reviewed-mask to ONNX native workflow in a private profile."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image,ImageDraw
from PySide6.QtCore import Qt
from desktop_main import Window,application
import workspace as ws
import model_store
import analysis_engine as ae
import pixel_lab
from guided_mask import GuidedLayer


class NativeTrainer(unittest.TestCase):
    def test_from_review_to_registered_model_and_reopen(self):
        app=application()
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=tmp):
            path=Path(tmp)/'colour.png'
            image=Image.new('RGB',(480,128),'#efe1ea')
            draw=ImageDraw.Draw(image)
            for x in (0,160,320):
                draw.rectangle([x+30,30,x+92,97],fill='#732345')
            image.save(path)
            win=Window()
            errors=[]
            win.warn=lambda exc:errors.append(str(exc))
            card,slide=ws.register(path,[.5,.5])
            ws.release(slide)
            win.doc['slides'].append(card)
            win.activate(card)
            for start in (0,160,320):
                win.add_region([start,0,160,128])
                if start<320:
                    layer=GuidedLayer(win.card,win.region,win.slide)
                    layer.add((start+40,40),True)
                    layer.add((start+130,39),False)
                    win.record(layer.record(win.card,''))
            dialog=pixel_lab.Training(win,list(pixel_lab.examples(win.doc)))
            try:
                dialog.show()
                app.processEvents()
                self.assertFalse(dialog.start.isEnabled())
                dialog.table.item(0,0).setCheckState(Qt.Checked)
                dialog.table.item(1,0).setCheckState(Qt.Checked)
                dialog.name.setText('Test field')
                dialog.start.click()
                self.assertFalse(errors,errors)
                key=dialog.output['id']
                self.assertEqual(win.doc['mask_training'][0]['model'],key)
                p=dict(ae.defaults('model'),models=[key])
                result=ae.execute(ae.prepare(win.doc,win.card,win.region,p)[0],p)
                self.assertTrue(3800<result['details']['counts']['Foreground']<4800)
                win.record(result)
                from PySide6.QtWidgets import QComboBox,QSlider
                win.goto(result)
                picker=win.panel_w.findChildren(QComboBox,'class_overlay')[-1]
                picker.setCurrentIndex(2)
                self.assertEqual(win.canvas._overlay.pixelColor(4,4).alpha(),0)
                self.assertGreater(win.canvas._overlay.pixelColor(50,50).alpha(),0)
                win.panel_w.findChildren(QSlider)[-1].setValue(35)
                self.assertAlmostEqual(win.canvas.overlay_strength,.35)
                win.path=str(Path(tmp)/'labels.pathadin.json')
                self.assertTrue(win.save(),errors)
                self.assertEqual(ws.load(win.path),win.doc)
                self.assertEqual(model_store.list_models()[0]['id'],key)
            finally:
                dialog.release()
                dialog.close()
                win.mark(False)
                win.close()
