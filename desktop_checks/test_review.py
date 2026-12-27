"""Exercise point edits, source preservation, observation save and training export."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import csv
import json
import io
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication,QMainWindow,QFileDialog,QDialog
from PySide6.QtTest import QTest
from PySide6.QtCore import QTimer
from PIL import Image
import workspace as ws
import review
from appearance import STYLE

def run(root):
    app=QApplication.instance() or QApplication([])
    app.setStyleSheet(STYLE)
    win=QMainWindow()
    win.t=lambda x:x
    errors=[]
    win.warn=errors.append
    win.method='observation'
    win.doc=ws.empty()
    p=root/'specimen.png'
    Image.new('RGB',(800,600),'#ebced8').save(p)
    card,slide=ws.register(p)
    win.doc['slides'].append(card)
    win.card,win.slide=card,slide
    region=win.region=ws.add_region(card,[100,100,600,400],'ROI')
    region.update(polygon=[[100,100],[700,100],[700,500],[100,500]],
                  holes=[[[300,300],[300,360],[360,360],[360,300]]])
    source=win.result=dict(id=ws.uid(),time=ws.now(),method='observation',engine='manual/1',
        **ws.snapshot(card,region),metrics={'object':3},points=[[190,240],[271,209],[434,448]],
        details={'feature':'object','point_count':3,'value':'3'})
    win.doc['results'].append(source)
    raw=ws.encode(source)
    ws.validate(win.doc)
    model=dict(**{k:v for k,v in source.items() if k not in ('details','method')},method='model',
               details=dict(manifest=dict(labels=['A','B']),label_indices=[1,0,1],scores=[.96,.97,.99]))
    layer=review.Layer(model)
    empty=review.Layer(dict(model,points=[],details=dict(manifest=dict(labels=['A','B']),label_indices=[],scores=[])))
    assert empty.change('add',250,180,'A',9)
    assert empty.rows[0].source is None
    assert layer.original==['B','A','B']
    assert review.labels_for(dict(model,method='stain',details=dict(intensities=[0,1,3])))[0]==['0','1','3']
    assert review.labels_for(dict(model,method='analysis',details=dict(labels=['a','b','a'])))[0]==['a','b','a']
    assert not layer.change('add',320,320,'cell',10)
    assert layer.change('remove',192,242,'',10)
    layer.undo()
    assert len(layer.rows)==3
    assert layer.change('remove',190,240,'',10)
    assert layer.change('relabel',271,209,'new',10)
    assert layer.change('add',186.5,210,'=cmd',10)
    result=layer.record(card,region,'note')
    assert result['details']['source_indices']==[1,2,None]
    assert result['details']['removed_source_indices']==[0]
    assert result['details']['labels']==['new','B','=cmd']
    z=zipfile.ZipFile(io.BytesIO(review.export_bytes(layer,slide,'zip')))
    rows=list(csv.DictReader(io.StringIO(z.read('points.csv').decode('utf-8-sig'))))
    assert rows[-1]['class']=="'=cmd"
    assert rows[0]['source_class']=='A' and rows[0]['model_score']=='0.97'
    assert rows[0]['status']=='relabeled' and rows[0]['crop_x_px']=='171'
    assert len(json.loads(z.read('points.geojson'))['features'])==3
    meta=json.loads(z.read('provenance.json'))
    assert meta['removed'][0]['label']=='B'
    image=Image.open(io.BytesIO(z.read('region.png')))
    assert image.size==(600,400) and image.getpixel((219,222))[-1]==0
    d=review.Review(win)
    d.resize(950,620)
    d.show()
    for _ in range(120):
        if d.ready:
            break
        QTest.qWait(20)
    assert d.ready
    d.click(190,240)
    assert len(d.layer.rows)==2
    d.undo.click()
    d.mode.setCurrentIndex(0)
    d.category.setEditText('Field')
    d.click(281.5,241.5)
    assert len(d.layer.rows)==4
    d.grab()
    with patch.object(QFileDialog,'getSaveFileName',return_value=(str(root/'result.zip'),'')):
        d.export()
    assert (root/'result.zip').is_file(),errors
    d.canvas.set_slide(None)
    d.reject()
    win.record=lambda item:win.doc['results'].append(item)
    win.choose=lambda key,result=None:setattr(win,'result',result)
    QTimer.singleShot(100,lambda:app.activeModalWidget().reject())
    review.edit(win)
    assert len(win.doc['results'])==1
    QTimer.singleShot(100,lambda:app.activeModalWidget().accept())
    review.edit(win)
    assert len(win.doc['results'])==2,errors
    assert win.result['details']['source_id']==source['id'] and raw==ws.encode(source)
    ws.validate(win.doc)
    assert not errors,errors
    print('PASS • labels • add/remove/relabel • undo • immutable parent • PNG, CSV and GeoJSON')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        run(Path(path))
