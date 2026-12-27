"""Offscreen interaction tests. Put src, PySide6 and Pathadin on PYTHONPATH."""
import io
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtWidgets import QApplication,QMainWindow,QMessageBox
from PySide6.QtGui import QFontDatabase,QFont,QImage,QColor
from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from PIL import Image,ImageDraw
from appearance import STYLE
from annotations import Editor, read_geojson, geojson, geometry,validate_geometry
from comparison import Compare, align, projected
from slide_canvas import SlideCanvas,contains
import workspace as ws

def wait(fn):
    deadline=time.monotonic()+10
    while not fn() and time.monotonic()<deadline:
        QTest.qWait(20)
    assert fn()

def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError('Expected invalid shape or alignment')

def run(root):
    errors=[]
    sys.excepthook=lambda *exc: (errors.append(exc),sys.__excepthook__(*exc))
    app=QApplication.instance() or QApplication([])
    for font in ['segoeui','seguisb','segoeuib']:
        QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font+'.ttf')
    app.setFont(QFont('Segoe UI',10))
    app.setStyleSheet(STYLE)
    win=QMainWindow()
    win.t=lambda x:x
    win.mark=win.redraw=lambda:None
    win.warn=errors.append
    win.doc=ws.empty()
    win.canvas=SlideCanvas()
    for i in range(4):
        path=root/f'Slide {i+1}.png'
        image=Image.new('RGB',(960,760),'#f4f3ef')
        draw=ImageDraw.Draw(image)
        for x,y in [(300,300),(650,300),(500,510)]:
            x+=10*i
            y+=5*i
            draw.ellipse((x-30,y-30,x+30,y+30),fill=['#af7590','#839fad','#828291','#acefdd'][i])
        image.save(path)
        card,slide=ws.register(path)
        if i==0:
            win.slide=slide
            win.card=card
        else:
            ws.release(slide)
        win.doc['slides'].append(card)
    win.region=None
    e=Editor(win)
    e.resize(1012,656)
    e.show()
    wait(lambda:e.canvas._frame is not None)
    for x,y in [(145,113),(508,114),(415,400),(201,355)]:
        QTest.mouseClick(e.canvas,Qt.LeftButton,pos=QPoint(x,y))
    assert e.finish.isEnabled()
    e.finish.click()
    assert not e.open,errors
    e.exclude.click()
    for x,y in [(222,172),(268,187),(232,246),(276,251)]:
        QTest.mouseClick(e.canvas,Qt.LeftButton,pos=QPoint(x,y))
    e.undo.click()
    e.finish.click()
    assert not e.open,errors
    e.cls.setText('Test')
    e.save.click()
    assert e.saved,errors
    e.canvas.set_slide(None)
    win.region=win.card['regions'][0]
    region=win.region
    assert len(region['holes'][0])==3
    assert not contains(region,*[sum(axis)/3 for axis in zip(*region['holes'][0])])
    assert read_geojson(geojson(win.card),win.card)[0]['polygon']==region['polygon']
    assert read_geojson(geojson(win.card),win.card)[0]['holes']==region['holes']
    rejects(lambda:geometry([[[5,5],[0,9],[8,0],[1,1]]],[10,10]))
    rejects(lambda:geometry([[[0,0],[5,0],[5,5],[0,5]],[[4,4],[7,4],[5,7]]],[10,10]))
    rejects(lambda:geometry([[[1,1],[2,2],[3,3]]],[10,10]))
    assert align([[0,0],[100,0],[0,100]],[[50,50],[50,250],[-150,50]]).map([30,5])==[40,110]
    bad=align([[0,0],[100,0],[0,100]],[[50,50],[50,250],[10,10]])
    assert not bad.passed
    rejects(lambda:projected(region,bad,[960,760]))
    win.doc['results'].append(ws.analyze(win.card,region,'geometry',None))
    ws.validate(win.doc)
    e=Editor(win)
    e.edit_selected()
    e.cls.setText('New label')
    e.commit()
    assert len(win.card['regions'])==2 and win.card['regions'][1]['revision_of']==region['id']
    assert region['label']=='Test'
    e.canvas.set_slide(None)
    e=Editor(win)
    e.resize(1012,656)
    e.show()
    wait(lambda:e.canvas._frame is not None)
    e.mode.setCurrentIndex(1)
    QTest.mousePress(e.canvas,Qt.LeftButton,pos=QPoint(160,170))
    for pos in [(205,165),(300,161),(397,221),(338,308),(201,305)]:
        QTest.mouseMove(e.canvas,QPoint(*pos))
    QTest.mouseRelease(e.canvas,Qt.LeftButton,pos=QPoint(160,200))
    assert len(e.rings[0])>=5
    e.finish.click()
    assert not e.open,errors
    e.reject()
    e.canvas.set_slide(None)
    dialog=Compare(win)
    dialog.resize(1080,655)
    dialog.show()
    wait(lambda:all(p.loaded for p in dialog.views[:2]))
    a,b=dialog.views[:2]
    dialog.layout_count.setCurrentIndex(1)
    wait(lambda:all(p.loaded for p in dialog.views))
    a.zoom_by(1.5)
    wait(lambda:all(p.loaded for p in dialog.views))
    assert a.viewpoint()==b.viewpoint()
    dialog.layout_count.setCurrentIndex(0)
    wait(lambda:a.loaded and b.loaded)
    dialog.begin()
    QTest.qWait(150)
    wait(lambda:a.loaded and b.loaded)
    for x,y in [(300,300),(650,300),(500,510)]:
        dialog.capture(0,x,y)
        dialog.capture(1,x+10,y+5)
    wait(lambda:a.loaded and b.loaded)
    assert dialog.fit.passed and not dialog.copy.isEnabled()
    dialog.link.setChecked(False)
    dialog.link.setChecked(True)
    wait(lambda:a.loaded and b.loaded)
    dialog.checked.setChecked(True)
    assert dialog.copy.isEnabled()
    dialog.grab()
    with patch.object(QMessageBox,'question',return_value=QMessageBox.Cancel):
        dialog.transfer()
    assert not dialog.current[1]['regions']
    with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
        dialog.transfer()
    wait(lambda:b.loaded and a.loaded)
    new=dialog.current[1]['regions'][0]
    assert new['registration']['error_px']==0
    assert new['polygon'][0][0]-region['polygon'][0][0]==10
    assert new['holes'][0][0][1]-region['holes'][0][0][1]==5
    assert not dialog.copy.isEnabled()
    heat=QImage(100,100,QImage.Format_ARGB32)
    heat.fill(QColor(80,100,170,120))
    a.set_overlay(heat,region['rect'])
    a.grab()
    ws.validate(win.doc)
    dialog.close()
    for i in range(4):
        dialog.drop(i)
    assert a._overlay is None
    assert not errors,errors
    print('PASS • annotations • exclusion • revision • QuPath roundtrip • 4-up sync • registration • transfer')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        run(Path(path))
