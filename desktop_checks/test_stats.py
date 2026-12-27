"""Offline descriptive-statistics and native view checks. No slide or model needed."""
import csv
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import stats_tools as st


def reading(i, name, value, points=(), method='observation'):
    return dict(id=str(i)+name, case='C'+str(i), region_name='Region '+str(i), region_id='R'+str(i),
                method=method, metrics={name:value}, points=list(points),
                details=dict(feature=name,value=str(value)), slide_name='Field', slide_id='s',
                signature='source',rect=[0,0,500,500])


class StatsTest(unittest.TestCase):
    def test_numeric(self):
        self.assertEqual(st.scalar('1,250 µm',True),(1.25,'mm'))
        self.assertEqual(st.scalar('50000 µm²',True),(.05,'mm²'))
        self.assertEqual(st.scalar('41.2%'),(41.2,'%'))
        self.assertEqual(st.scalar('3.4e2 /mm²'),(340,'/mm²'))
        self.assertEqual(st.scalar('1+'),('1+',''))
        self.assertEqual(st.scalar('—'),(None,''))
        self.assertEqual(st.scalar('1e400'),(None,''))
        self.assertIsNone(st.pearson([1,1],[1,2]))
        self.assertAlmostEqual(st.pearson([1,2,3],[7,6,5]),-1)

    def test_pair_exact_region_and_latest(self):
        a,b=reading(1,'A',.1),reading(1,'B',.9)
        duplicate=reading(1,'A',.7)
        values=st.columns([a,b,duplicate])
        self.assertEqual(st.pair(*values.values()),[(duplicate,.7,b,.9)])
        for prop,new in [('rect',[0,0,10,10]),('region_id','B'),('slide_id','Other'),('signature','new'),
                         ('polygon',[[1,2],[2,2],[1,1]])]:
            rows=st.columns([a,dict(b,**{prop:new})])
            self.assertEqual(st.pair(*rows.values()),[])
        rows=st.columns([a,reading(1,'A','—')])
        self.assertFalse(rows)

    def test_methods(self):
        sample=reading(1,'Prediction','positive',method='model')
        sample['details']=dict(task='classification',manifest={'name':'M','id':'v1'},scores={'positive':.87})
        rows=st.columns([sample])
        self.assertEqual([(c.name,c.kind) for c in rows],[('Prediction','category'),('Score · positive','number')])
        self.assertEqual(list(rows.values())[1][st.field(sample)][1],.87)
        sample['details'].update(task='segmentation',counts={'C':5})
        self.assertFalse(any(c.kind=='points' for c in st.columns([sample])))
        first=reading(1,'Density','1.2 /mm²',method='analysis')
        first['details']={'protocol':{'name':'Same','cutoff':10}}
        second=dict(first,details={'protocol':{'name':'Same','cutoff':20}})
        self.assertEqual(len(st.columns([first,second])),2)
        source=[reading(i,'Reader',v) for i,v in enumerate(['0','1+','2+'])]
        self.assertEqual(len(st.columns(source,True)),1)

    def test_agreement(self):
        s=st.agreement(['A','B','B','A'],['B','B','B','A'])
        self.assertAlmostEqual(s['agreement'],.75)
        self.assertAlmostEqual(s['kappa'],.5)
        self.assertEqual(len(s['confusion']),3)
        self.assertIsNone(st.agreement(['X'],['X'])['kappa'])

    def test_roc_ties_and_threshold(self):
        scores,points=st.roc([1,0,1,0],[.5,.5,.9,.1],.5)
        self.assertAlmostEqual(scores['auc'],.875)
        self.assertEqual([scores[k] for k in ('TP','TN','FP','FN')],[2,1,1,0])
        self.assertEqual(points,[(0,0),(0,.5),(.5,1),(1,1)])
        self.assertEqual(st.roc([1,0],[.9,.9],.4)[0]['auc'],.5)
        with self.assertRaises(ValueError):
            st.roc([1,1],[.5,.1],.5)

    def test_cases_and_censoring(self):
        rows=[({'case':str(i)},day,{'case':str(i)},event)
              for i,(day,event) in enumerate([(5,1),(5,0),(10,1),(15,0)])]
        result=st.survival(rows)
        self.assertEqual(result['median'],10)
        self.assertEqual([r['risk'] for r in result['table']],[4,2,1])
        self.assertEqual([r['survival'] for r in result['table']],[.75,.375,.375])
        self.assertIsNone(st.survival(rows[-1:])['median'])
        for bad in (rows+[rows[0]], [({'case':'A'},4,{'case':'B'},1)],
                    [({'case':'X'},4,{'case':'X'},3)],[({'case':''},4,{'case':''},0)]):
            with self.assertRaises(ValueError):
                st.survival(bad)

    def test_points(self):
        a=[(2,2),(4,2),(7,8)]
        self.assertEqual(st.point_matches(a,[(3,2),(7,7)],1),[(0,0,1.),(2,1,1.)])
        self.assertEqual(st.point_matches([(0,0)],[(1,0),(-1,0)],1),[(0,0,1.)])
        self.assertEqual(st.point_matches(a,[],5),[])
        with self.assertRaises(ValueError):
            st.point_matches(a,a,0)

    def test_csv_cells(self):
        rows=st.csv_bytes(['id','value'],[[' =formula',-2]]).decode('utf-8-sig')
        self.assertEqual(list(csv.reader(io.StringIO(rows)))[1],["' =formula",'-2'])


class Host:
    lang='en'
    path=None
    def __init__(self):
        results=[reading(i,k,v,[[30+i,40],[100,130 if k=='Event' else 210]]) for i in range(6)
                 for k,v in [('Event',i%2),('Time',i+1),('Reader',int(i>=3))]]
        self.doc=dict(slides=[],results=results,studies=[dict(id='D',name='Draft',fields=[results[0]])])
        self.warnings=[]

    def warn(self,error): self.warnings.append(str(error))
    def t(self,text):
        from languages import tr
        return tr(self.lang,text)
    def goto(self,record): self.source=record
    def details(self,name,info): self.info=info
    def page(self,number): self.view=number


class NativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QFontDatabase,QFont
        from appearance import STYLE
        cls.app=QApplication.instance() or QApplication([])
        for font in ['segoeui','seguisb','segoeuib']:
            file=Path('C:/Windows/Fonts',font+'.ttf')
            if file.exists():
                QFontDatabase.addApplicationFont(str(file))
                cls.app.setFont(QFont('Segoe UI',11))
        cls.app.setStyleSheet(STYLE)

    def create(self,w):
        from results import build_results
        page=build_results(w)
        page.resize(1100,580)
        page.show()
        self.addCleanup(page.close)
        self.app.processEvents()
        return page.controller

    def test_empty(self):
        win=Host()
        win.doc=dict(results=[],studies=[])
        view=self.create(win)
        for k in range(6):
            view.mode.setCurrentIndex(k)
            self.assertFalse(view.csv.isEnabled())
            self.assertFalse(view.open_a.isEnabled())

    def test_modes(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from results import QFileDialog
        win=Host()
        view=self.create(win)
        for mode,a,b in [(0,1,None),(1,1,0),(2,0,2),(3,0,1),(4,1,0),(5,0,1)]:
            view.mode.setCurrentIndex(mode)
            view.a.setCurrentIndex(a)
            if b is not None:
                view.b.setCurrentIndex(b)
            self.app.processEvents()
            self.assertTrue(view.csv.isEnabled(),view.plot.message)
            self.assertEqual(len(view.rows),6)
            self.assertGreater(view.plot.grab().width(),0)
            view.more.click()
            self.assertEqual(win.info['unpaired'],0)
            rows=list(csv.reader(io.StringIO(view.csv_data().decode('utf-8-sig'))))
            self.assertGreater(len(rows),1)
            self.assertTrue(all(len(r)==len(rows[0]) for r in rows))
            view.table.cellActivated.emit(3,2)
            self.assertIs(win.source,view.rows[3][0])
            if mode in (0,1):
                point,row=view.plot.hits[0]
                QTest.mouseClick(view.plot,Qt.LeftButton,Qt.NoModifier,point.toPoint())
                self.assertIs(win.source,view.rows[row][0])
            if mode==5:
                self.assertAlmostEqual(view.stats['f1'],.5)
                view.table.setCurrentCell(1,0)
                view.open_b.click()
                self.assertIs(win.source,view.rows[1][2])
                view.limit.setValue(100)
                self.assertEqual(view.stats['f1'],1)
        with tempfile.TemporaryDirectory() as folder:
            for kind in ('png','csv'):
                path=Path(folder,'test.'+kind)
                with patch.object(QFileDialog,'getSaveFileName',return_value=(str(path),'')):
                    view.save(kind)
                self.assertEqual(win.warnings,[])
                self.assertTrue(path.read_bytes().startswith(b'\x89PNG' if kind=='png' else b'\xef\xbb\xbf'))
        view.scope.setCurrentIndex(1)
        self.assertEqual(len(view.rows),1)
        view.scope.setCurrentIndex(0)
        self.assertEqual(len(view.rows),6)

    def test_languages(self):
        from languages import LANGUAGES
        for lang in LANGUAGES:
            win=Host()
            win.lang=lang
            view=self.create(win)
            for k in range(6):
                view.mode.setCurrentIndex(k)
                self.app.processEvents()
                self.assertGreater(view.plot.width(),0)
                self.assertGreater(view.table.width(),0)
            view.page.close()


if __name__=='__main__':
    unittest.main()
