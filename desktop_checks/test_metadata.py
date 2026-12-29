"""Slide metadata storage, CSV, survival scope and offscreen desktop editing."""
import csv
from copy import deepcopy
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtWidgets import QApplication, QPushButton, QTableView, QWidget
import metadata as md
from appearance import STYLE
from languages import LANGUAGES, tr
import workspace as ws
import stats_tools as st


def doc():
    out=ws.empty()
    out['metadata_fields']=[dict(name='Site',type='text'),dict(name='Group',type='choice',choices=['01','02']),
                            dict(name='Days',type='number'),dict(name='Event',type='number')]
    for i in range(3):
        file=Path(tempfile.gettempdir(),f'test-slide{i}.png')
        values=dict(Site='=1+1' if i==0 else 'Tartu',Group='01' if i==0 else '02',Days=i+2,Event=int(i==1))
        card=dict(id='s'+str(i),path=str(file),name='Area '+str(i),case='c'+str(i),manual=None,stamp='stamp',
                  info=dict(dimensions=[400,400],mpp=[None,None],coordinate_frame='level0',mpp_source='none'),
                  regions=[],metadata=values)
        out['slides'].append(card)
        for j in range(2):
            ws.add_region(card,[40*j,40*j,10,10],'Field')
    return out


class Data(unittest.TestCase):
    def test_workspace_round_trip(self):
        d=doc()
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder,'test.pathadin.json')
            ws.save(f,d)
            self.assertEqual(ws.load(f),d)
        empty=ws.empty()
        self.assertIs(md.validate(empty),empty)
        self.assertFalse(md.result_rows(empty))

    def test_definition_changes(self):
        d=doc()
        draft=md.Draft(d)
        draft.define(dict(name='Group name',type='text'),'Group')
        self.assertTrue(draft.dirty())
        self.assertEqual(draft.rows['s0']['Group name'],'01')
        self.assertEqual(d['slides'][0]['metadata']['Group'],'01')
        draft.define(dict(name='Score',type='number'))
        draft.define(None,'Days')
        draft.commit()
        self.assertFalse(draft.dirty())
        self.assertNotIn('Days',d['slides'][0]['metadata'])
        self.assertIn('Group name',d['slides'][1]['metadata'])
        self.assertIs(ws.validate(d),d)

    def test_schema_errors(self):
        data=doc()
        draft=md.Draft(data)
        for field in [dict(name='slide_id',type='text'),dict(name='sITE',type='text'),
                      dict(name='@foo',type='number'),dict(name='N',type='unknown'),
                      dict(name='Side',type='choice',choices=['One','one'])]:
            with self.assertRaises(ValueError):
                draft.define(field)
        self.assertFalse(draft.dirty())
        for data in [{'Days':False},{'Days':float('nan')},{'Unknown':'x'},{'Group':'Other'},
                     {'Site':'newline\nvalue'},{'Site':10}]:
            source=doc()
            source['slides'][0]['metadata']=data
            with self.assertRaises(ValueError):
                md.validate(source)

    def test_import_stage_and_save(self):
        data=doc()
        draft=md.Draft(data)
        pending=draft.preview(b'slide_id,Days,Site\ns0,-4.25,\ns2,4,Other\n')
        self.assertEqual(len(pending),3)
        self.assertFalse(draft.dirty())
        self.assertEqual(draft.rows['s0']['Days'],2)
        draft.apply(pending)
        self.assertEqual(draft.rows['s0']['Days'],-4.25)
        self.assertNotIn('Site',draft.rows['s0'])
        self.assertEqual(data['slides'][0]['metadata']['Days'],2)
        with self.assertRaises(ValueError):
            draft.apply(pending)
        draft.commit()
        self.assertEqual(data['slides'][0]['metadata']['Days'],-4.25)
        self.assertEqual(data['slides'][1]['metadata']['Site'],'Tartu')

    def test_no_partial_updates(self):
        draft=md.Draft(doc())
        for data in [b'slide_id,Days\ns1,4\nmissing,9',b'slide_id,Days\ns1,4\ns1,9',
                     b'slide_id,Days\ns1,4\ns2,NaN',b'slide_id,Days\ns1,1e999999',
                     b'slide_id,Group\ns1,03',b'slide_id,Days,Days\ns1,1,1',b'slide_id,Any\ns0,3',
                     b'slide_id,Site\ns0',b'slide_id,Days\ns1,1,2']:
            with self.assertRaises(ValueError):
                draft.preview(data)
            self.assertFalse(draft.dirty())

    def test_source_guards(self):
        d=doc()
        draft=md.Draft(d)
        draft.rows['s0']['Days']=123
        with patch.object(ws,'ensure_room',side_effect=ValueError('Full')):
            with self.assertRaises(ValueError):
                draft.commit()
        self.assertEqual(d['slides'][0]['metadata']['Days'],2)
        d['slides'][0]['metadata']['Days']=567
        with self.assertRaises(ValueError):
            draft.commit()
        self.assertEqual(d['slides'][0]['metadata']['Days'],567)

    def test_safe_csv(self):
        draft=md.Draft(doc())
        for text in ['=A1','+1','-text','@SUM','＋3',"'quoted","'=quoted","''aa",'A, B', 'Ää']:
            draft.rows['s1']['Site']=text
            data=draft.csv(['s1'])
            result,=csv.DictReader(io.StringIO(data.decode('utf-8-sig')))
            self.assertEqual(result['slide_id'],'s1')
            self.assertFalse(result['Site'].startswith(('=','+','-','@','＋')))
            self.assertFalse(draft.preview(data))

    def test_results(self):
        source=doc()
        before=deepcopy(source)
        rows=md.result_rows(source)
        self.assertEqual(len(rows),24)
        self.assertEqual(source,before)
        columns=st.columns(rows)
        numbers={k.name:v for k,v in columns.items() if k.kind=='number'}
        self.assertEqual(set(numbers),{'Metadata · Days','Metadata · Event'})
        self.assertEqual(len(st.pair(*numbers.values())),6)
        selected=[ws.snapshot(s,s['regions'][1]) for s in source['slides']]
        subset=md.result_rows(source,fields=selected)
        self.assertEqual(len(subset),12)
        self.assertTrue(all(v['region_id'] in [s['region_id'] for s in selected] for v in subset))

    def test_survival(self):
        source=doc()
        records=md.result_rows(source,survival=True)
        stats=st.survival(st.pair(*st.columns(records).values()))
        self.assertEqual((stats['cases'],stats['events']),(3,1))
        slide=source['slides'][1]
        slide['case']='c0'
        with self.assertRaises(ValueError):
            md.result_rows(source,survival=True)
        slide['metadata'].update(Days=2,Event=0)
        self.assertEqual(len(md.result_rows(source,survival=True)),4)
        only=[ws.snapshot(slide,slide['regions'][1])]
        subset=md.result_rows(source,survival=True,fields=only)
        self.assertEqual(len(subset),2)
        self.assertEqual(subset[0]['region_id'],only[0]['region_id'])


class Host(QWidget):
    lang='en'
    def __init__(self):
        super().__init__()
        self.doc=doc()
        self.changed=False
        self.errors=[]
    def warn(self,value): self.errors.append(value)
    def confirm(self,_): return True
    def mark(self): self.changed=True
    def t(self,text): return tr(self.lang,text)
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
        self.host=Host()
        self.addCleanup(self.host.close)
        self.form=md.Metadata(self.host)
        self.addCleanup(self.form.close)
        self.form.show()
        self.app.processEvents()

    def test_edit_and_filter(self):
        form=self.form
        self.assertEqual(len(form.visible()),3)
        self.assertTrue(form.model.setData(form.model.index(0,5),'21'))
        self.assertEqual(form.draft.rows['s0']['Days'],21)
        self.assertFalse(form.model.setData(form.model.index(0,4),'invalid'))
        self.assertEqual(form.draft.rows['s0']['Group'],'01')
        form.proxy.sort(5,Qt.DescendingOrder)
        self.assertEqual(form.visible(),['s0','s2','s1'])
        form.filter.setText('Tartu')
        self.assertEqual(form.visible(),['s2','s1'])
        form.filter.setText('')
        form.field.setCurrentText('Group')
        form.model.setData(form.model.index(0,4),'')
        form.missing.setChecked(True)
        self.assertEqual(form.visible(),['s0'])
        form.save.click()
        self.assertTrue(self.host.changed)
        self.assertEqual(self.host.doc['slides'][0]['metadata']['Days'],21)
        self.assertNotIn('Group',self.host.doc['slides'][0]['metadata'])

    def test_preview_confirmation(self):
        def import_and_choose(action):
            preview=[]
            def choose():
                dialog=self.app.activeModalWidget()
                if dialog is None:
                    return
                try:
                    model=dialog.findChild(QTableView).model()
                    rows=[[model.index(row,col).data() for col in range(model.columnCount())]
                          for row in range(model.rowCount())]
                    for button in dialog.findChildren(QPushButton):
                        if button.text().strip()==action:
                            button.click()
                            if not dialog.isVisible():
                                preview.extend(rows)
                            break
                finally:
                    if dialog.isVisible():
                        dialog.reject()
            QTimer.singleShot(0,choose)
            self.form.read()
            self.assertEqual(preview,[['Area 1','Days','3','24','s1']])

        before=deepcopy(self.host.doc)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d,'test.csv')
            path.write_bytes(b'slide_id,Days\ns1,24\n')
            with patch.object(md.QFileDialog,'getOpenFileName',return_value=(str(path),'')):
                import_and_choose('Cancel')
                self.assertFalse(self.form.draft.dirty())
                self.assertEqual(self.host.doc,before)
                self.assertFalse(self.form.save.isEnabled())
                import_and_choose('Apply to table')
                self.assertTrue(self.form.draft.dirty())
                self.assertTrue(self.form.save.isEnabled())
                self.assertEqual(self.form.draft.rows['s1']['Days'],24)
                self.assertEqual(self.host.doc,before)
                with patch.object(md.QFileDialog,'getSaveFileName',return_value=(str(path),'')):
                    self.form.filter.setText('Area 1')
                    self.form.write()
                    row,=csv.DictReader(io.StringIO(self.host.exported[1].decode('utf-8-sig')))
                    self.assertEqual((row['slide_id'],row['Days']),('s1','24'))
                self.form.save.click()
                self.assertEqual(self.host.doc['slides'][1]['metadata']['Days'],24)
            self.assertFalse(self.host.errors)

    def test_locales(self):
        for row in md.LABELS.strip().splitlines():
            self.assertEqual(len(row.split('|')),8)
            self.assertTrue(all(row.split('|')))
        for lang in LANGUAGES:
            self.host.lang=lang
            form=md.Metadata(self.host)
            form.resize(940,530)
            form.show()
            self.app.processEvents()
            self.assertEqual(len(form.visible()),3)
            form.close()
            form.deleteLater()


if __name__=='__main__':
    unittest.main()
