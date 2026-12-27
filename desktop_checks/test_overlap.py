"""Mask agreement math, zero denominators, class selection and linked UI."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import numpy as np
from PIL import Image
import workspace as ws
import mask_compare as mc
import analysis_engine as ae
from methods import _overlay


class Masks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        file=self.root/'field.png'
        Image.new('RGB',(90,60),'#c3d6c6').save(file)
        self.card,slide=ws.register(file,[.5,2])
        ws.release(slide)
        self.region=ws.add_region(self.card,[10,20,60,30],'One')
        self.doc=ws.empty()
        self.doc['slides']=[self.card]

    def ref(self,pixels):
        arr=np.asarray(pixels,dtype='uint8')
        img=Image.new('RGBA',arr.shape[::-1],(0,255,170,0))
        img.putalpha(Image.fromarray(arr*255))
        item=dict(id=ws.uid(),time=ws.now(),method='analysis',engine='native/2',points=[],
                **ws.snapshot(self.card,self.region),metrics={'Count':0},
                details=dict(region_id=self.region['id'],signature=self.card['stamp'],protocol=ae.defaults(),
                             mask_png=ae.png_layer(img)))
        self.doc['results'].append(item)
        return mc.choices([item])[0]

    def test_overlap_registration_export_and_missing(self):
        a=self.ref([[1,1,1],[0,0,0]])
        b=self.ref([[0,1,0],[0,1,0]])
        data,labels=mc.overlap(a,b)
        self.assertAlmostEqual(data['dice'],.4)
        self.assertAlmostEqual(data['iou'],.25)
        self.assertEqual(data['changed_fraction'],.5)
        self.assertEqual(data['area_per_sample'],300)
        self.assertEqual(data['islands'],3)
        self.assertEqual(data['largest'][0]['rect'],[10,20,20,15])
        self.assertEqual(labels.tolist(),[[2,1,2],[0,3,0]])
        self.assertEqual(mc.layer(labels,only=True).getpixel((1,0))[3],0)
        self.assertEqual(len(mc.candidates(self.doc)),1)
        result=mc.result(self.card,self.region,a,b,(data,labels))
        self.doc['results'].append(result)
        path=self.root/'saved.pathadin.json'
        ws.save(path,self.doc)
        self.assertEqual(ws.load(path),self.doc)
        with patch.dict(result['details'],source_b=a.key[0]),self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(result['metrics'],Dice=.9),self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(result['metrics'],{'A − B':999999}),self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(result['metrics'],Disagreement='99.99%'),self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(a.record,region_id='changed'),self.assertRaises(ValueError):
            mc.overlap(a,b)

    def test_empty_and_mixed_grid(self):
        a=self.ref(np.zeros((10,20)))
        b=self.ref(np.zeros((5,40)))
        data,_=mc.overlap(a,b)
        self.assertIsNone(data['dice'])
        self.assertIsNone(data['iou'])
        self.assertEqual(data['sampled_size'],[20,5])
        self.assertEqual(data['islands'],0)
        with self.assertRaises(ValueError):
            mc.overlap(a,a)
        c=self.ref(np.ones((5,20)))
        self.assertEqual(mc.overlap(a,c)[0]['dice'],0.)

    def test_mask_pair_series_identify_different_methods(self):
        import stats_tools as st
        a=self.ref([[1,0],[0,1]])
        b=self.ref([[0,1],[0,0]])
        c=self.ref([[1,1],[1,1]])
        c.record['details']['protocol']['min_size']=31
        results=[mc.result(self.card,self.region,a,k,mc.overlap(a,k)) for k in (b,c)]
        self.assertEqual(len([s for s in st.columns(results) if s.name=='Dice']),2)
        p=dict(ae.defaults('threshold'),threshold=255,output='heatmap')
        empty=ae.execute(ae.prepare(self.doc,self.card,self.region,p)[0],p)
        self.assertEqual(len(mc.choices([empty])),1)
        self.assertEqual(empty['points'],[])

    def test_class_and_hole(self):
        self.region.update(polygon=[[10,20],[70,20],[70,50],[10,50]],
                           holes=[[[20,25],[50,25],[50,40],[20,40]]])
        a=self.ref(np.ones((30,60)))
        model=dict(a.record,id=ws.uid(),method='model',details=dict(task='segmentation',
            manifest=dict(name='Colour',labels=['A','B']),**_overlay(np.ones((30,60),dtype='uint8'),2)))
        bg,fg=mc.choices([model])
        self.assertEqual(mc.overlap(a,bg)[0]['dice'],0.)
        d=mc.overlap(a,fg)[0]
        self.assertEqual(d['dice'],1.)
        self.assertLess(d['valid'],1800)

    def test_desktop_save_and_open(self):
        from desktop_main import Window,application
        from PySide6.QtCore import QTimer
        app=application()
        win=Window()
        self.ref([[1,0,0],[0,1,0]])
        self.ref([[1,1,0],[0,1,0]])
        win.doc=self.doc
        warnings=[]
        win.warn=lambda msg:warnings.append(str(msg))
        win.activate(self.card)
        win.choose(self.region['id'])
        win.show()
        csv=self.root/'export.csv'
        def select():
            d=app.activeModalWidget()
            d.only.setChecked(True)
            d.table.setCurrentCell(0,0)
            d.export()
            d.save.click()
            if d.isVisible():
                d.reject()
        try:
            with patch('mask_compare.QFileDialog.getSaveFileName',return_value=(str(csv),'CSV')):
                QTimer.singleShot(100,select)
                win.mask_comparison()
            self.assertFalse(warnings)
            self.assertEqual(win.result['engine'],'mask-agreement/1')
            self.assertAlmostEqual(win.result['metrics']['Dice'],.8)
            self.assertIn('source_a',csv.read_text('utf-8-sig'))
            ws.validate(win.doc)
        finally:
            win.mark(False)
            win.close()
