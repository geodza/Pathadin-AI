"""Numerical and offscreen desktop tests using temporary images and measured masks."""
import csv
import io
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image
from skimage.measure import perimeter_crofton
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
import morphology as m
import workspace as ws
from analysis_engine import png_layer
from appearance import STYLE
from languages import LANGUAGES, tr
from mask_editor import MaskLayer
from methods import _overlay


def fixture(pixels=None,field='r1',mpp=(.25,.5),rect=(10,20,20,30)):
    if pixels is None:
        pixels=np.zeros((10,10),dtype='uint8')
        pixels[3:5,2:6]=1
    image=Image.fromarray(np.asarray(pixels,dtype='uint8')*255)
    layer=Image.new('RGBA',image.size,(1,150,90,0))
    layer.putalpha(image)
    return dict(id=field+'-test',method='analysis',engine='native/2',time='2026-01-02T03:04:05+00:00',
                details=dict(protocol=dict(mode='segment',name='Grid segmentation',target='Object',output='overlay'),
                             mask_png=png_layer(layer)),region_id=field,region_name='Region '+field,
                slide_name='Slide',slide_id='s',signature='S',info=dict(mpp=list(mpp),coordinate_frame='level0'),
                rect=list(rect),metrics={},points=[])


def field(record):
    return m.measure(m.choices([record])[0])


class Descriptors(unittest.TestCase):
    def test_crofton_shapes(self):
        radius=80
        y,x=np.ogrid[-82:83,-82:83]
        circle=x*x+y*y<=radius**2
        square=np.maximum(abs(x),abs(y))<=radius
        diamond=abs(x)+abs(y)<=radius
        objects=[]
        for mask in (circle,square,diamond):
            obj,=field(fixture(mask,rect=(0,0,165,165),mpp=(1,1)))
            self.assertAlmostEqual(obj.perimeter,perimeter_crofton(mask,directions=4))
            self.assertAlmostEqual(obj.circularity,4*math.pi*obj.area/obj.perimeter**2)
            objects.append(obj)
        disk,straight,rotated=objects
        self.assertAlmostEqual(disk.circularity,1,delta=.02)
        self.assertAlmostEqual(straight.circularity,rotated.circularity,delta=.01)
        self.assertGreater(disk.circularity,max(straight.circularity,rotated.circularity))

    def test_crofton_rectangular_pixels(self):
        # A physical circle sampled on a grid with twice as many columns as rows.
        y,x=np.ogrid[-42:43,-82:83]
        mask=x*x+(2*y)**2<=80**2
        obj,=field(fixture(mask,rect=(0,0,330,170),mpp=(.25,.5)))
        transposed,=field(fixture(mask.T,rect=(0,0,170,330),mpp=(.5,.25)))
        self.assertAlmostEqual(obj.perimeter,2*math.pi*40,delta=2)
        self.assertAlmostEqual(obj.circularity,1,delta=.02)
        self.assertAlmostEqual(obj.perimeter,transposed.perimeter)
        self.assertAlmostEqual(obj.circularity,transposed.circularity)

    def test_anisotropy(self):
        o,=field(fixture())
        self.assertEqual((o.x,o.y),(18,32))
        self.assertEqual(o.rect,(14,29,8,6))
        self.assertEqual(o.pixels,8)
        self.assertEqual(o.area,6)
        # 2 horizontal, 4 vertical and 5 runs per diagonal on a 0.5 × 1.5 grid.
        expected=3*math.atan(3)+2*math.atan(1/3)+10*.75/math.hypot(.5,1.5)*math.pi/4
        self.assertAlmostEqual(o.perimeter,expected)
        self.assertEqual(o.extent,1)
        self.assertAlmostEqual(o.circularity,4*math.pi*6/expected**2)
        self.assertAlmostEqual(o.major,4*3/math.sqrt(12))
        self.assertAlmostEqual(o.minor,4*2/math.sqrt(12))
        self.assertAlmostEqual(o.eccentricity,math.sqrt(5/9))
        self.assertAlmostEqual(o.diameter,math.sqrt(24/math.pi))
        self.assertFalse(o.edge)

    def test_single_grid_cell(self):
        o,=field(fixture([[1]],rect=[0,0,1,1],mpp=[None,None]))
        self.assertEqual((o.source.unit,o.area,o.edge),('px',1,True))
        self.assertAlmostEqual(o.perimeter,perimeter_crofton(np.ones((1,1))))
        self.assertEqual(o.eccentricity,0)
        self.assertAlmostEqual(o.circularity,4*math.pi/o.perimeter**2)
        self.assertAlmostEqual(o.major,4/math.sqrt(12))
        o,=field(fixture(mpp=(None,.25)))
        self.assertEqual((o.source.unit,o.area),('px',48))
        expected=6*math.atan(3/2)+8*math.atan(2/3)+10*6/math.hypot(2,3)*math.pi/4
        self.assertAlmostEqual(o.perimeter,expected)

    def test_components_and_holes(self):
        data=np.eye(5)
        objects=field(fixture(data,rect=(0,0,5,5),mpp=(1,1)))
        self.assertEqual(len(objects),5)
        self.assertEqual([o.edge for o in objects],[True,False,False,False,True])
        for obj in objects:
            self.assertAlmostEqual(obj.perimeter,perimeter_crofton(np.ones((1,1))))
        data=np.zeros((5,5)); data[1:4,1:4]=1; data[2,2]=0
        ring,=field(fixture(data,rect=(0,0,5,5),mpp=(1,1)))
        self.assertEqual((ring.area,ring.extent),(8,8/9))
        self.assertAlmostEqual(ring.perimeter,perimeter_crofton(data))
        self.assertEqual(field(fixture(np.zeros((3,3)))),[])

    def test_polygon_mask_and_limit(self):
        r=fixture(np.ones((10,10)),rect=(0,0,10,10),mpp=(1,1))
        r['polygon']=[[0,0],[10,0],[10,10],[0,10]]
        r['holes']=[[[4,4],[5,4],[5,5],[4,5]]]
        o,=field(r)
        self.assertEqual((o.area,o.edge),(96,True))
        mask=np.ones((10,10)); mask[4:6,4:6]=0
        self.assertAlmostEqual(o.perimeter,perimeter_crofton(mask))
        with self.assertRaises(ValueError):
            m.measure(m.choices([fixture(np.eye(3))])[0],limit=2)

    def test_density_overlay_never_treated_as_foreground(self):
        rec=fixture()
        d=rec['details']
        d['protocol']['output']='heatmap'
        self.assertFalse(m.choices([rec]))
        d['object_mask_png']=d['mask_png']
        d['mask_png']=png_layer(Image.new('RGBA',(10,10),(25,40,120,255)))
        self.assertEqual(field(rec)[0].pixels,8)
        for mode in ('quality','spatial','manual'):
            d['protocol']['mode']=mode
            self.assertFalse(m.choices([rec]))

    def test_segmentation_classes(self):
        r=fixture()
        r.update(method='model',details=dict(task='segmentation',
                 manifest={'labels':['T','B'],'name':'Local'},
                 **_overlay(np.array([[0,1],[0,0]]),2)))
        a,b=m.choices([r])
        self.assertEqual((m.measure(a)[0].pixels,m.measure(b)[0].pixels),(3,1))
        self.assertNotEqual(a.key,b.key)
        r['details']['palette'][1]=r['details']['palette'][0]
        with self.assertRaises(ValueError):
            m.measure(b)

    def test_reviewed_mask(self):
        r=fixture()
        card=dict(id='s',stamp='S',info=r['info'],name='Slide',case='')
        region=dict(id='r1',name='Region',rect=r['rect'])
        layer=MaskLayer(r,region)
        layer.mark((15.,30.),(15.,30.),1,True)
        corrected=layer.record(card,'Change')
        self.assertEqual(field(r)[0].pixels,8)
        self.assertEqual(field(corrected)[0].pixels,7)
        self.assertEqual(field(corrected)[0].source.record['details']['source_id'],r['id'])

    def test_similarity(self):
        q,=field(fixture())
        clone,=field(fixture(field='other'))
        scaled,=field(fixture(field='bigger',mpp=(.5,1.)))
        raw,=field(fixture(field='raw',mpp=(None,None)))
        other_raw,=field(fixture(field='raw2',mpp=(None,None),rect=(200,100,40,60)))
        matches=m.nearest(q,[q,scaled,raw,clone])
        self.assertEqual(matches[0],(clone,0))
        self.assertEqual(matches[1],(scaled,1))
        self.assertEqual(len(matches),2)
        self.assertAlmostEqual(m.nearest(raw,[q,other_raw])[0][1],0)

    def test_csv(self):
        q,=field(fixture())
        rec=fixture(field='r2')
        rec['slide_name']='  =formula'
        row,=field(rec)
        data=m.export_csv([row],q,{row.key:.33})
        item,=list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
        self.assertEqual(item['slide_name'],"'  =formula")
        self.assertEqual(item['area_unit'],'µm²')
        self.assertEqual(item['perimeter_method'],'crofton_4')
        self.assertAlmostEqual(float(item['grid_perimeter']),row.perimeter)
        self.assertAlmostEqual(float(item['circularity']),row.circularity)
        self.assertEqual(item['query_result'],q.source.record['id'])
        self.assertEqual(item['distance'],'0.33')
        self.assertEqual(item['bbox_x_px'],'14.0')
        self.assertNotIn(None,item)


class Host(QWidget):
    lang='en'
    result=None
    def __init__(self):
        super().__init__()
        self.doc=ws.empty()
        self.warned=[]

    def warn(self,value): self.warned.append(value)
    def t(self,text): return tr(self.lang,text)
    def goto(self,item): self.visited=item
    def safe_export(self,path,data): self.exported=path,data


class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        for font in ['segoeui','seguisb','segoeuib']:
            file=Path('C:/Windows/Fonts',font+'.ttf')
            if file.exists():
                QFontDatabase.addApplicationFont(str(file))
                cls.app.setFont(QFont('Segoe UI',11))
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.host=Host()
        self.addCleanup(self.host.close)
        self.path=Path(self.temp.name,'test.png')
        Image.new('RGB',(800,480),(240,233,228)).save(self.path)
        card,slide=ws.register(self.path)
        ws.release(slide)
        self.host.doc['slides']=[card]
        mask=np.zeros((80,80));mask[5:20,10:30]=1;mask[55:71,50:60]=1
        for i in [0,1]:
            reg=ws.add_region(card,[20+i*300,100,240,240],'Area '+str(i))
            result=fixture(mask,str(i))
            result.update(ws.snapshot(card,reg))
            self.host.doc['results'].append(result)
        self.refs=m.choices(self.host.doc['results'])

    def launch(self):
        dialog=m.Explorer(self.host,self.refs)
        self.addCleanup(dialog.detach)
        self.addCleanup(dialog.close)
        dialog.resize(1080,620)
        dialog.show()
        dialog.start(self.refs)
        for _ in range(100):
            QTest.qWait(20)
            if dialog.worker is None:
                break
        self.assertIsNone(dialog.worker)
        self.assertFalse(self.host.warned)
        self.assertEqual(dialog.model.rowCount(),4)
        return dialog

    def test_view(self):
        dialog=self.launch()
        self.assertIsNotNone(dialog.current)
        self.assertIsNotNone(dialog.handle)
        self.assertIsNotNone(dialog.canvas._overlay)
        dialog.fit()
        for _ in range(120):
            self.app.processEvents()
            if dialog.canvas._frame is not None:
                break
            time.sleep(.015)
        self.assertIsNotNone(dialog.canvas._frame)
        dialog.hit(320+55*3,100+60*3)
        self.assertEqual(dialog.current.number,2)
        dialog.sort(2)
        self.assertEqual(dialog.current.number,2)
        query=dialog.current
        dialog.search.click()
        self.assertEqual(dialog.model.rowCount(),2)
        self.assertNotEqual(dialog.current.source.field,query.source.field)
        self.assertEqual(dialog.current.number,2)
        self.assertEqual(dialog.model.distances[dialog.current.key],0)
        self.assertTrue(dialog.go.isEnabled())
        self.assertTrue(dialog.canvas.current is dialog.current)
        self.assertFalse(dialog.grab().isNull())
        dialog.mask.click()
        self.assertIsNone(dialog.canvas._overlay)
        with patch.object(m.QFileDialog,'getSaveFileName',return_value=(str(Path(self.temp.name,'test.csv')),'')):
            dialog.export.click()
        self.assertIn(b'query_result',self.host.exported[1])
        dialog.clear.click()
        self.assertIs(dialog.current,query)
        self.assertEqual(dialog.model.rowCount(),4)
        dialog.go.click()
        self.assertIs(dialog.visit,query.source.record)

    def test_missing_source(self):
        self.path.unlink()
        dialog=self.launch()
        self.assertIsNone(dialog.handle)
        self.assertFalse(dialog.go.isEnabled())
        self.assertTrue(dialog.export.isEnabled())

    def test_languages(self):
        for row in m.TEXT.strip().splitlines():
            self.assertEqual(len(row.split('|')),8)
            self.assertTrue(all(row.split('|')))
        for lang in LANGUAGES:
            self.host.lang=lang
            ui=m.Picker(self.host,self.refs,[],m.translator(self.host,m.TEXT))
            ui.show()
            self.app.processEvents()
            self.assertFalse(ui.submit.isEnabled())
            ui.filter.setText('Area 1')
            ui.check(True)
            self.assertEqual(ui.picked,[self.refs[0]])
            ui.close()
            ui.deleteLater()


if __name__=='__main__':
    unittest.main()
