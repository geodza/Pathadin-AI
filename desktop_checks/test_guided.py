"""Offscreen interaction, persistence and geometry tests for guided segmentation."""
import io
import json
import os
import sys
import time
import tempfile
from pathlib import Path
from copy import deepcopy

os.environ['QT_QPA_PLATFORM']='offscreen'
from PIL import Image,ImageDraw
from PySide6.QtCore import Qt,QPointF,QTimer
from PySide6.QtGui import QFontDatabase,QFont
from PySide6.QtWidgets import QApplication,QMainWindow
from PySide6.QtTest import QTest

from appearance import STYLE
from guided_mask import GuidedLayer,segment
from mask_editor import Editor,open_guided_mask,edit
from languages import tr,LANGUAGES
import workspace as ws


def wait(test):
    deadline=time.monotonic()+10
    while not test() and time.monotonic()<deadline:
        QTest.qWait(20)
    assert test()


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError('Expected invalid data')


def paint_source(path):
    img=Image.new('RGB',(960,640),'#fafafa')
    draw=ImageDraw.Draw(img)
    draw.ellipse((185,155,395,365),fill='#b7739c')
    draw.ellipse((485,160,675,350),fill='#b7739c')
    img.save(path)


def run(root):
    errors=[]
    sys.excepthook=lambda *exc:(errors.append(exc),sys.__excepthook__(*exc))
    app=QApplication.instance() or QApplication([])
    for font in ['segoeui','seguisb','segoeuib']:
        QFontDatabase.addApplicationFont(f'C:/Windows/Fonts/{font}.ttf')
    app.setFont(QFont('Segoe UI',10))
    app.setStyleSheet(STYLE)
    win=QMainWindow()
    win.t=lambda key:tr(win.lang,key)
    win.lang='en'
    win.method='geometry'
    win.result=None
    win.warn=errors.append
    win.doc=ws.empty()
    p=root/'slide.png'
    paint_source(p)
    win.card,win.slide=ws.register(p)
    win.doc['slides'].append(win.card)
    win.region=r=ws.add_region(win.card,[100,60,700,460],'ROI')
    r.update(polygon=[[100,60],[800,60],[800,520],[100,520]],
             holes=[[[300,300],[300,360],[360,360],[360,300]]])
    plain=ws.encode(win.doc)
    layer=GuidedLayer(win.card,r,win.slide)
    assert layer.data is None
    assert not layer.add([320,320],True) and not layer.add([2,10],False)
    assert layer.add([260,220],True) and layer.data is None
    assert layer.add([160,360],False)
    assert layer.data.getpixel((160,160))==255
    assert layer.data.getpixel((220,260))==0
    assert layer.data.getpixel((480,190))==0
    n=layer.ratio()[0]
    assert 30000<n<35100,n
    assert layer.add([580,250],True)
    assert layer.data.getpixel((480,190))==255
    assert layer.ratio()[0]>n+26000
    layer.undo()
    assert n==layer.ratio()[0]
    layer.begin()
    layer.mark([221,246],[246,253],13,True)
    assert layer.data.getpixel((121,186))==0
    assert layer.add([580,250],True)
    assert layer.data.getpixel((121,186))==0
    layer.begin()
    layer.mark([133,111],[158,112],9)
    layer.mark([321,326],[326,328],9)
    assert layer.data.getpixel((33,51))==255 and layer.data.getpixel((221,266))==0
    expected=layer.data.tobytes()
    saved=layer.record(win.card,'Checked')
    ws.validate(dict(win.doc,results=[saved]))
    assert saved['details']['source_id'] is None
    encoded=ws.encode(saved)
    reopened=GuidedLayer(win.card,r,win.slide,saved)
    assert reopened.data.tobytes()==expected and reopened.seeds==layer.seeds
    reopened.add([160,360],False)
    assert reopened.data.tobytes()==expected
    reopened.add([700,475],False)
    child=reopened.record(win.card,'Next')
    assert child['details']['source_id']==saved['id']
    assert ws.encode(saved)==encoded and ws.encode(win.doc)==plain
    png=Image.open(io.BytesIO(reopened.png()))
    info=json.loads(png.info['Pathadin'])
    assert info['guidance']['foreground']==[[260,220],[580,250]]
    assert png.tobytes()==reopened.data.tobytes()
    invalid=deepcopy(saved)
    invalid['details']['guidance']['foreground'][0]=[326,320]
    reject(lambda:GuidedLayer(win.card,r,win.slide,invalid))
    reject(lambda:GuidedLayer(win.card,dict(r,holes=[],polygon=None,rect=[0,0,1,1]),win.slide))
    one=Image.new('RGB',(110,1),'white')
    flat=segment(one,Image.new('L',one.size,255),{(10,0):True,(90,0):False})
    assert flat.getpixel((10,0))==255 and flat.getpixel((90,0))==0

    def click(d,point,button=Qt.LeftButton):
        wait(lambda:d.canvas.loaded)
        pos=(QPointF(*point)-d.canvas._center)*d.canvas._zoom+d.canvas._midpoint()
        QTest.mouseClick(d.canvas,button,pos=pos.toPoint())

    d=Editor(win,guided=True)
    d.resize(995,640)
    d.show()
    wait(lambda:d.canvas.loaded)
    assert d.mode.currentIndex()==3 and not d.save.isEnabled()
    click(d,[320,330])
    assert not d.layer.seeds
    click(d,[260,220])
    assert len(d.layer.seeds)==1 and not d.save.isEnabled() and d.mode.currentIndex()==4
    click(d,[158,400])
    assert d.save.isEnabled() and len(d.layer.seeds)==2
    before=d.layer.ratio()[0]
    d.tools[3].click()
    click(d,[580,250])
    assert d.layer.ratio()[0]>before
    click(d,[710,370],Qt.RightButton)
    assert len(d.layer.seeds)==4
    d.tools[1].click()
    click(d,[221,251])
    assert d.layer.data.getpixel((121,191))==0
    d.undo.click()
    assert d.layer.data.getpixel((121,191))==255
    d.show_mask.click()
    assert d.canvas._overlay is None
    d.show_mask.click()
    assert d.canvas._overlay is not None
    d.reset.click()
    assert not d.save.isEnabled() and d.canvas._overlay is None and d.layer.data is None
    d.undo.click()
    assert d.layer.data is not None and d.save.isEnabled()
    d.grab()
    d.reject()
    d.canvas.set_slide(None)
    assert ws.encode(win.doc)==plain

    def record(item):
        ws.validate(dict(win.doc,results=win.doc['results']+[item]))
        win.doc['results'].append(item)
    win.record=record
    win.choose=lambda key,result=None:setattr(win,'result',result)
    def accept():
        d=app.activeModalWidget()
        try:
            d.seed([260,220],True)
            d.seed([150,430],False)
            d.target.setText('Custom target')
            d.save.click()
        except Exception as exc:
            errors.append(exc)
            d.reject()
    QTimer.singleShot(100,accept)
    open_guided_mask(win)
    assert len(win.doc['results'])==1 and win.result['details']['class_name']=='Custom target',errors
    existing=ws.encode(win.result)
    QTimer.singleShot(80,lambda:app.activeModalWidget().reject())
    open_guided_mask(win)
    assert len(win.doc['results'])==1 and ws.encode(win.result)==existing
    QTimer.singleShot(80,lambda:app.activeModalWidget().save.click())
    edit(win)
    assert len(win.doc['results'])==2 and ws.encode(win.doc['results'][0])==existing
    assert win.result['details']['source_id']==win.doc['results'][0]['id']
    ws.save(root/'test.pathadin.json',win.doc)
    assert ws.load(root/'test.pathadin.json')==win.doc
    for lang in LANGUAGES:
        win.lang=lang
        d=Editor(win,guided=True)
        d.resize(864,537)
        d.show()
        app.processEvents()
        assert d.save.width()>=d.save.sizeHint().width(),(lang,d.save.width(),d.save.sizeHint())
        d.grab()
        d.canvas.set_slide(None)
        d.close()

    large=root/'large.png'
    Image.new('RGB',(2640,1587),'#f8f8f8').save(large)
    big,slide=ws.register(large)
    a=ws.add_region(big,[0,0,2640,1587],'Full')
    l=GuidedLayer(big,a,slide)
    assert max(l.size)==1024 and all(s>1 for s in l.pitch)
    l.add([2100,1400],False)
    l.add([350,500],True)
    result=l.record(big,'')
    assert result['details']['downsampled']
    assert result['details']['guidance']['foreground']==[[350,500]]
    ws.release(slide)
    p.write_bytes(b'changed test fixture')
    reject(lambda:GuidedLayer(win.card,r,win.slide))
    ws.release(win.slide)
    assert not errors,errors
    print('PASS • guided Qt • click/brush • holes • independent islands • undo • revision • eight locales • scaled masks')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        run(Path(path))
