"""Offscreen figure tests with synthetic raster fixtures, no personal data."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import io
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,PngImagePlugin
from PySide6.QtWidgets import QApplication,QMainWindow,QFileDialog
from PySide6.QtGui import QFontDatabase,QFont
from PySide6.QtTest import QTest
from PySide6.QtCore import QTimer
from appearance import STYLE
from analysis_engine import png_layer
from languages import tr,LANGUAGES
import workspace as ws
from figures import Composer,Panel,compose,encode_figure,render_field,scale_bar,show_figures,DPI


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
    win.doc=ws.empty()
    win.warn=errors.append
    win.safe_export=lambda path,data:ws.write(path,data,win.doc)
    for i,manual in enumerate(([.25,.25],None)):
        path=root/f'PrivateIdentifier_{i}.png'
        meta=PngImagePlugin.PngInfo()
        meta.add_text('source','PrivateIdentifier')
        Image.new('RGB',(800,600),'#ebced8').save(path,pnginfo=meta)
        card,slide=ws.register(path,manual)
        ws.release(slide)
        card['case']='PrivateIdentifier'
        win.doc['slides'].append(card)
        region=ws.add_region(card,[100,100,600,400],'PrivateIdentifier')
        region.update(polygon=[[100,100],[700,100],[700,500],[100,500]],
                      holes=[[[300,300],[300,360],[360,360],[360,300]]])
        ws.add_region(card,[30,60,130,460],'Narrow')
    win.card=card=win.doc['slides'][0]
    win.region=r=card['regions'][0]
    mask=Image.new('RGBA',(300,200),(0,0,0,0))
    ImageDraw.Draw(mask).rectangle([10,10,50,50],fill=(20,130,80,240))
    result=win.result=dict(id=ws.uid(),time=ws.now(),method='observation',engine='manual/1',
        **ws.snapshot(card,r),metrics={'Custom':1},points=[[130,130]],details=dict(
        mask_png=png_layer(mask),notes='PrivateIdentifier',feature='Custom',point_count=1,value='1'))
    win.doc['results'].append(result)
    ws.validate(win.doc)
    initial=ws.encode(win.doc)
    a=Panel(card,r,'A')
    b=Panel(card,r,'B',result=result,overlay=True)
    raw=render_field(a,{})
    over=render_field(b,{})
    assert raw.pixelColor(220,220).name()=='#ffffff'
    assert over.pixelColor(220,220).name()=='#ffffff'
    assert raw.pixelColor(64,64)!=over.pixelColor(64,64)
    assert raw.pixelColor(64,64).name()=='#ebced8'
    assert scale_bar(a,1200)==(160,'20 µm')
    other=win.doc['slides'][1]
    c=Panel(other,other['regions'][0],'C')
    assert scale_bar(c,1200)==(200,'100 px')
    for count in (1,2,3,4):
        image=compose([a,b,c,a][:count])
        png=encode_figure(image,'png')
        pdf=encode_figure(image,'pdf')
        assert b'PrivateIdentifier' not in png and b'PrivateIdentifier' not in pdf
        pic=Image.open(io.BytesIO(png))
        assert not pic.text and abs(pic.info['dpi'][0]-DPI)<.1
        assert pdf.startswith(b'%PDF-') and b'%%EOF' in pdf
        media=re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)',pdf)
        if media:
            assert abs(float(media.group(1))-image.width()*72/DPI)<2
            assert abs(float(media.group(2))-image.height()*72/DPI)<2
    dialog=Composer(win)
    dialog.resize(1010,658)
    dialog.show()
    QTest.qWait(250)
    assert dialog.preview.image and len(dialog.panels)==2,(dialog.status.text(),errors)
    assert not dialog.panels[0].overlay and dialog.panels[1].overlay
    assert not dialog.panels[1].metric and not dialog.panels[1].caption
    dialog.tabs[1].click()
    dialog.letter.setText('B2')
    dialog.caption.setText('Selected field')
    dialog.metric_box.setCurrentIndex(1)
    assert dialog.panels[1].metric=='Custom'
    dialog.overlay.click()
    assert not dialog.panels[1].overlay
    dialog.add.click()
    dialog.slide.setCurrentIndex(1)
    assert dialog.current.card is other and not dialog.current.result
    dialog.field.setCurrentIndex(1)
    assert dialog.current.region is other['regions'][1]
    dialog.add.click()
    dialog.scale.click()
    dialog.render_preview()
    assert len(dialog.panels)==4 and not dialog.add.isEnabled()
    dialog.grab()
    dialog.remove.click()
    dialog.remove.click()
    dialog.render_preview()
    assert len(dialog.panels)==2 and dialog.current.caption=='Selected field'
    for fmt in ('png','pdf'):
        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(root/f'figure.{fmt}'),'')):
            dialog.export(fmt)
        assert (root/f'figure.{fmt}').stat().st_size>1000,errors
    dialog.close()
    assert initial==ws.encode(win.doc)
    for lang in LANGUAGES:
        win.lang=lang
        QTimer.singleShot(40,lambda:app.activeModalWidget().reject())
        show_figures(win)
    Path(card['path']).write_bytes(b'changed test fixture')
    try:
        compose([a,b])
        raise AssertionError('Changed source unexpectedly accepted')
    except ValueError:
        pass
    assert not errors,errors
    print('PASS • PNG/PDF • 1–4 panels • masked pixels • metadata • calibrated and pixel rulers • eight locales')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        run(Path(path))
