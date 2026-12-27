"""Exercise the local review tasks using only disposable in-memory records."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QFontDatabase, QFont
from appearance import STYLE
from assistant_panel import Assistant, TASKS, describe, match_task, plan_evidence, show_assistant
from languages import LANGUAGES, tr


def record(region,model,metrics=None,labels=('A','B')):
    return dict(id=str(region)+'_'+model,method='model',time='2026-01-02T03:04:05+00:00',
                slide_id='s',slide_name='Slide',region_name='Region '+str(region),region_id='r'+str(region),
                case='',signature='s1',rect=[0,0,500,500],points=[],metrics=metrics or {'Prediction':'A'},
                details=dict(manifest={'id':model,'name':model,'labels':list(labels)},notes='private note'))


def examples():
    return [record(1,'Red'),record(1,'Blue',{'Prediction':'B'}),record(1,'Green'),
            record(2,'Red'),record(2,'Blue'),record(3,'Green')]


class Calculations(unittest.TestCase):
    def test_keywords(self):
        queries=['Summarize selected measurements','Where do models disagree?','Compare counts',
                 'which fields have quality flags?', 'Find missing fields']
        for index,query in enumerate(queries):
            self.assertEqual(match_task(query),index)
            self.assertEqual(match_task(TASKS[index]),index)
        self.assertEqual(match_task('Leia puuduvad väljad'),4)
        self.assertIsNone(match_task('Which missing counts have flags?'))
        self.assertIsNone(match_task('Do something else'))

    def test_ranking(self):
        group=examples()
        out=plan_evidence(1,group)
        self.assertEqual([e['score'] for e in out['lines']],[2/3,0])
        self.assertIs(out['lines'][0]['target'],group[0])
        group.append(record(1,'Blue'))
        out=plan_evidence(1,group)
        self.assertEqual([e['score'] for e in out['lines']],[0,0])
        self.assertFalse(plan_evidence(1,[group[0],record(1,'Other',labels=('C','D'))])['lines'])
        self.assertFalse(plan_evidence(1,[group[0],dict(group[1],signature='X')])['lines'])

    def test_counts(self):
        evidence=[record(i,model,{'Detections':n}) for i,model,n in [(1,'A',4),(1,'B',1),(2,'A',2),(2,'B',13)]]
        evidence.append(record(2,'Skip'))
        out=plan_evidence(2,evidence)
        self.assertEqual([e['score'] for e in out['lines']],[11,3])
        self.assertEqual(out['lines'][0]['target']['region_id'],'r2')

    def test_flags(self):
        metrics=[(6,10),(9,20),(0,10),(1,0),(2,1)]
        evidence=[dict(record(i,'QC',{'Reviewed tiles':total,'Flagged tiles':flag}),method='analysis',
                       details={'protocol':{'name':'QC'},'quality_grid':[{'flags':['Low detail']}]})
                  for i,(flag,total) in enumerate(metrics)]
        out=plan_evidence(3,evidence)
        self.assertEqual([r['score'] for r in out['lines']],[.6,.45])
        self.assertIn('Low detail',out['lines'][0]['text'])

    def test_summary_and_missing(self):
        selected=examples()
        fresh=dict(record(4,'Other'))
        del fresh['method'],fresh['details'],fresh['metrics']
        result=plan_evidence(4,selected,[fresh])
        self.assertEqual([r['score'] for r in result['lines']],[3,2,1])
        self.assertIs(result['lines'][0]['target'],fresh)
        summary=describe(plan_evidence(0,selected[:1]))
        self.assertIn('$0',summary)
        self.assertIn('1_Red',summary)
        self.assertNotIn('private note',summary)
        self.assertNotIn('1_Blue',summary)
        with self.assertRaises(ValueError):
            plan_evidence(0,[])


class Host(QWidget):
    lang='en'
    def __init__(self):
        super().__init__()
        self.doc={'results':examples(),'slides':[]}
        self.warnings=[]

    def warn(self,text): self.warnings.append(text)
    def t(self,text): return tr(self.lang,text)
    def safe_export(self,path,data): self.exported=path,data
    def goto(self,location): self.target=location


class Interface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        for font in ['segoeui','seguisb','segoeuib']:
            file=Path('C:/Windows/Fonts',font+'.ttf')
            if file.exists():
                QFontDatabase.addApplicationFont(str(file))
                cls.app.setFont(QFont('Segoe UI',11))
        cls.app.setStyleSheet(STYLE)

    def test_dialog(self):
        win=Host()
        self.addCleanup(win.close)
        for lang in LANGUAGES:
            win.lang=lang
            ui=Assistant(win)
            ui.resize(960,590)
            ui.show()
            self.app.processEvents()
            self.assertFalse(ui.run.isEnabled())
            self.assertIsNone(ui.plan)
            ui.check_all(True)
            self.assertEqual(len(ui.selected()),6)
            ui.search_task('which models disagree')
            ui.run.click()
            self.assertEqual(ui.output.rowCount(),2)
            self.assertIn('1_Red',ui.detail.toPlainText())
            ui.search_task('not supported')
            self.assertFalse(ui.run.isEnabled())
            self.assertFalse(ui.export.isEnabled())
            ui.search_task('Find missing fields')
            ui.run.click()
            self.assertEqual(ui.output.rowCount(),2)
            with tempfile.TemporaryDirectory() as d:
                with patch('assistant_panel.QFileDialog.getSaveFileName',return_value=(str(Path(d,'review.txt')),'')):
                    ui.export.click()
                    self.assertIn(b'1_Red',win.exported[1])
            ui.check_all(False)
            ui.search.setText('Blue')
            ui.check_all(True)
            self.assertEqual([r['id'] for r in ui.selected()],['1_Blue','2_Blue'])
            ui.search_task('overview')
            ui.run.click()
            ui.go.click()
            self.assertIn(ui.destination,ui.selected())
            self.assertFalse(win.warnings)
            ui.deleteLater()

    def test_open_result(self):
        win=Host()
        self.addCleanup(win.close)
        from PySide6.QtCore import QTimer
        def steps():
            dialog=QApplication.activeModalWidget()
            dialog.check_all(True)
            dialog.run.click()
            dialog.open_result()
        QTimer.singleShot(40,steps)
        show_assistant(win)
        self.assertEqual(win.target['region_id'],'r1')


if __name__=='__main__':
    unittest.main()
