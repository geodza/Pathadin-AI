"""Mask editor tests use an isolated raster and synthetic geometry."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
import json
import io
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from PySide6.QtWidgets import QApplication,QMainWindow,QFileDialog
from PySide6.QtCore import QTimer,Qt,QPointF
from PySide6.QtTest import QTest

import workspace as ws
import analysis_engine as engine
from appearance import STYLE
from mask_editor import MaskLayer,Editor,supported,edit

def run(root):
    app=QApplication.instance() or QApplication([])
    app.setStyleSheet(STYLE)
    win=QMainWindow()
    win.t=lambda key:key
    errors=[]
    win.warn=errors.append
    win.method='analysis'
    win.doc=ws.empty()
    p=root/'slide.png'
    Image.new('RGB',(800,600),'#ebced8').save(p)
    win.card,win.slide=ws.register(p)
    win.doc['slides'].append(win.card)
    win.region=r=ws.add_region(win.card,[100,100,600,400],'ROI')
    r.update(polygon=[[100,100],[700,100],[700,500],[100,500]],
             holes=[[[300,300],[300,360],[360,360],[360,300]]])
    mask=Image.new('RGBA',(300,200),(0,0,0,0))
    ImageDraw.Draw(mask).rectangle([10,10,19,19],fill=(20,130,80,140))
    source=win.result=dict(id=ws.uid(),time=ws.now(),method='analysis',engine='native/2',
        **ws.snapshot(win.card,r),metrics={'Count':1},points=[[130,130]],details=dict(
        mask_png=engine.png_layer(mask),protocol=engine.defaults('threshold'),sampled_size=[600,400],
        region_id=r['id'],signature=win.card['stamp']))
    win.doc['results'].append(source)
    raw=ws.encode(source)
    ws.validate(win.doc)
    assert supported(source)
    for mode in ('quality','spatial'):
        assert not supported(dict(source,details=dict(source['details'],protocol=engine.defaults(mode))))
    layer=MaskLayer(source,r)
    assert layer.pitch==[2,2]
    assert layer.ratio()[0]==100
    layer.begin()
    layer.mark([325,325],[326,326],5)
    assert layer.ratio()[0]==100
    layer.mark([110,400],[168,400],7)
    assert layer.ratio()[0]>100
    layer.undo()
    assert layer.ratio()[0]==100
    layer.begin()
    layer.mark([130,130],[130,130],21,True)
    assert not layer.ratio()[0]
    layer.undo()
    assert layer.ratio()[0]==100
    item=layer.record(win.card,'Checked')
    assert item['details']['source_id']==source['id']
    assert item['details']['area_fraction']==100/layer.total
    assert MaskLayer(item,r).ratio()==layer.ratio()
    assert item['details']['point_count']==0 and item['points']==[]
    exported=Image.open(io.BytesIO(layer.png()))
    assert exported.mode=='L' and json.loads(exported.info['Pathadin'])['rect']==r['rect']
    model_mask=Image.new('RGBA',(300,200),(0,255,255,150))
    ImageDraw.Draw(model_mask).rectangle([10,10,19,19],fill=(255,0,0,150))
    model=dict(source,method='model',details=dict(task='segmentation',
        mask_png=engine.png_layer(model_mask),manifest={'labels':['one','two']},
        palette=[[0,255,255],[255,0,0]]))
    layer=MaskLayer(model,r)
    assert layer.data is None
    layer.select(1)
    assert layer.ratio()[0]==100
    layer.select(0)
    assert layer.ratio()[0]==layer.total-100
    d=Editor(win)
    d.resize(950,620)
    d.show()
    for _ in range(120):
        if d.canvas.loaded:
            break
        QTest.qWait(20)
    assert d.canvas.loaded
    point=((QPointF(400,200)-d.canvas._center)*d.canvas._zoom+d.canvas._midpoint()).toPoint()
    QTest.mouseClick(d.canvas,Qt.LeftButton,pos=point)
    assert d.layer.ratio()[0]>100
    d.undo.click()
    assert d.layer.ratio()[0]==100
    d.grab()
    with patch.object(QFileDialog,'getSaveFileName',return_value=(str(root/'review.png'),'')):
        d.save_png()
    assert (root/'review.png').exists(),errors
    d.canvas.set_slide(None)
    d.reject()
    win.record=lambda result:win.doc['results'].append(result)
    win.choose=lambda key,result=None:setattr(win,'result',result)
    QTimer.singleShot(100,lambda:app.activeModalWidget().reject())
    edit(win)
    assert len(win.doc['results'])==1
    QTimer.singleShot(100,lambda:app.activeModalWidget().accept())
    edit(win)
    assert len(win.doc['results'])==2,errors
    assert win.result['details']['source_id']==source['id'] and raw==ws.encode(source)
    ws.validate(win.doc)
    assert not errors,errors
    print('PASS • brush • erase • exclusions • undo • per-class masks • metadata • immutable revision')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        run(Path(path))
