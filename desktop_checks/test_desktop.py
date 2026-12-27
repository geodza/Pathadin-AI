"""Native workflow checks. Desktop tests use the full Qt developer wheel."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
from PIL import Image
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QLineEdit,QPlainTextEdit,QPushButton
from desktop_main import Window,application,ws,LANGUAGES,Choice


class NativeFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=application()

    def setUp(self):
        fixture=tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root=Path(fixture.name)
        self.files=[]
        for i in [1,2]:
            path=self.root/f'{i}.png'
            Image.new('RGB',(1400,900),'#f4deef').save(path)
            self.files.append(str(path.resolve()))
        self.w=Window()
        self.addCleanup(self.cleanup)
        self.errors=[]
        self.w.warn=lambda msg:self.errors.append(str(msg))
        self.w.show()
        self.w.add_files(self.files)
        self.wait(lambda:self.w.canvas._frame is not None)

    def cleanup(self):
        self.w.mark(False)
        self.w.close()
        self.assertFalse(self.errors)

    def wait(self,condition):
        for _ in range(500):
            QApplication.processEvents()
            if condition():
                return
            time.sleep(.01)
        self.fail('UI action timed out')

    def test_return_to_field_and_manual_counts(self):
        w=self.w
        file=str(self.root/'Review.pathadin.json')
        w.path=file
        QTest.mouseClick(w.draw_btn,Qt.LeftButton)
        canvas=w.canvas
        QTest.mousePress(canvas,Qt.LeftButton,pos=QPoint(320,270))
        QTest.mouseMove(canvas,QPoint(560,470))
        QTest.mouseRelease(canvas,Qt.LeftButton,pos=QPoint(560,470))
        self.assertIsNotNone(w.region)
        r=w.region['id']
        canvas.focus_rect(w.region['rect'])
        view=canvas.viewpoint()
        QApplication.processEvents()
        target=next(c for c in w.findChildren(Choice) if c.isVisible() and c.accessibleName()=='Manual observation')
        QTest.mouseClick(target,Qt.LeftButton)
        self.assertEqual(w.method,'observation')
        def fill():
            d=QApplication.activeModalWidget()
            d.feature.setText('Structures')
            d.notes.setPlainText('Local review')
            def mark():
                p=d.canvas.rect().center()
                QTest.mouseClick(d.canvas,Qt.LeftButton,pos=p)
                QTest.mouseClick(d.canvas,Qt.LeftButton,pos=p+QPoint(20,0))
                d.undo.click()
                d.save.click()
                if d.isVisible():
                    d.reject()
            if d.ready:
                mark()
            else:
                d.canvas.imageLoaded.connect(mark)
        QTimer.singleShot(60,fill)
        w.runbtn.click()
        self.assertEqual(w.result['metrics'],{'Structures':'1'})
        self.assertEqual(len(w.result['points']),1)
        w.toggle_points(False)
        p=w.slides.visualItemRect(w.slides.item(1)).center()
        QTest.mouseClick(w.slides.viewport(),Qt.LeftButton,pos=p)
        self.assertEqual(w.card['path'],self.files[1])
        self.assertIsNone(w.region)
        w.add_region([30,20,110,120])
        w.select_method('geometry')
        w.runbtn.click()
        self.wait(lambda:w.job is None)
        self.assertEqual(len(w.doc['results']),2)
        w.activate(w.doc['slides'][0])
        self.assertEqual(w.region['id'],r)
        self.assertEqual(w.canvas.viewpoint(),view)
        self.assertEqual(w.method,'observation')
        self.assertFalse(w.points)
        self.assertTrue(w.save())
        w.open_doc(new=True)
        w.open_doc(file)
        self.assertEqual(w.region['id'],r)
        self.assertEqual(w.result['details']['notes'],'Local review')
        self.assertEqual(w.canvas.viewpoint(),view)
        w.goto(w.doc['results'][1])
        self.assertEqual(w.card['path'],self.files[1])
        self.assertEqual(w.method,'geometry')

    def test_study_and_exports(self):
        w=self.w
        w.add_region([55,66,120,125])
        def fill():
            d=QApplication.activeModalWidget()
            d.findChild(QLineEdit).setText('Field sample')
            d.findChild(QPlainTextEdit).setPlainText('Describe the sample.')
            d.accept()
        QTimer.singleShot(40,fill)
        w.study()
        plan=w.doc['studies'][0]
        self.assertEqual(w.pages.currentIndex(),1)
        self.assertEqual(plan['fields'][0]['rect'],[55,66,120,125])
        for kind,suffix in [('study','json'),('image','png'),('regions','geojson')]:
            path=self.root/(kind+'.'+suffix)
            with patch('actions.QFileDialog.getSaveFileName',return_value=(str(path),'')):
                w.export(kind,plan)
            self.assertTrue(path.exists())
            if kind=='image':
                with Image.open(path) as im:
                    self.assertEqual(im.size,(120,125))
            else:
                json.loads(path.read_bytes())
        doc=ws.encode(w.doc)
        for lang in LANGUAGES:
            w.set_language(lang)
            for i in [2,0,1]:
                w.page(i)
                QApplication.processEvents()
            self.assertEqual(doc,ws.encode(w.doc))

if __name__=='__main__':
    unittest.main()
