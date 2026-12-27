"""Independent local cases, snapshots, exports, ranking, and Qt review."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import zipfile
import json
import hashlib
import time
from PIL import Image
import workspace as ws
import label_sets as ls


class Learning(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        env=patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.root/'home'))
        env.start()
        self.addCleanup(env.stop)
        self.doc=ws.empty()
        for i,case in enumerate(('Private 01','Patient B',' patient b ','')):
            path=self.root/f'Secret-{i}.png'
            image=Image.new('RGB',(288,96),'#963061')
            image.paste('#2539c2',(96,0,192,96))
            image.paste('#806892',(192,0,288,96))
            image.save(path)
            c,slide=ws.register(path,[.52,.47])
            ws.release(slide)
            c['case']=case
            for j in range(3):
                ws.add_region(c,[96*j,0,96,96],f'Field {j}')
            self.doc['slides'].append(c)
        self.task=ls.define('Colour',['Rosy','Blue'],['Patient B'])
        ls.append(self.doc,label_sets=[self.task])

    def mark(self,i,j,text):
        c=self.doc['slides'][i]
        return ls.record(self.doc,self.task,c,c['regions'][j],text)

    def test_grouped_split_and_provenance(self):
        a,b=self.mark(0,0,'Rosy'),self.mark(0,1,'Blue')
        self.mark(1,0,'Rosy')
        self.mark(2,1,'Blue')
        with self.assertRaisesRegex(ValueError,'case ID'):
            self.mark(3,0,'Rosy')
        update=ls.learn(self.doc,self.task,'rank')
        self.assertEqual(len(update['results']),1)
        self.assertEqual(update['results'][0]['slide_id'],a['slide_id'])
        ls.append(self.doc,**update)
        test=ls.learn(self.doc,self.task,'test')
        ls.append(self.doc,**test)
        run=test['learning_runs'][0]
        self.assertEqual(run['training'],[a['id'],b['id']])
        self.assertEqual(run['model'],update['learning_runs'][0]['model'])
        report=ls.report(self.doc,run)
        self.assertEqual((report['n_cases'],report['n_fields'],report['accuracy']),(1,2,1.))
        self.assertEqual(report['confusion_rows_reference'],[[1,0],[0,1]])
        path=self.root/'held.pathadin.json'
        ws.save(path,self.doc)
        self.assertEqual(ws.load(path),self.doc)
        self.mark(1,0,'Blue')
        self.assertEqual(ls.report(self.doc,run),report)
        again=ls.learn(self.doc,self.task,'test')
        ls.append(self.doc,**again)
        self.assertEqual(ls.report(self.doc,again['learning_runs'][0])['accuracy'],.5)
        with patch.dict(run,digest='invalid'), self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(run,training=run['references']), self.assertRaises(ValueError):
            ws.validate(self.doc)
        with patch.dict(run,references=list(reversed(run['references']))), self.assertRaises(ValueError):
            ws.validate(self.doc)

    def test_revisions_changed_case_and_training_input(self):
        first=self.mark(0,0,'Blue')
        revision=self.mark(0,0,'Rosy')
        self.assertEqual(revision['details']['previous'],first['id'])
        self.assertIs(self.mark(0,0,'Rosy'),revision)
        self.assertEqual(len(self.doc['results']),2)
        with self.assertRaisesRegex(ValueError,'each class'):
            ls.learn(self.doc,self.task,'rank')
        with patch.dict(revision['details'],previous=None), self.assertRaises(ValueError):
            ws.validate(self.doc)
        self.doc['slides'][0]['case']='Patient B'
        with self.assertRaisesRegex(ValueError,'case changed'):
            ls.learn(self.doc,self.task,'rank')
        self.doc['slides'][0]['case']='Private 01'
        with self.assertRaises(ValueError):
            self.mark(0,1,'Undeclared')
        self.assertEqual(len(self.doc['results']),2)
        self.mark(0,1,'Blue')
        with self.assertRaisesRegex(ValueError,'reserved'):
            ls.learn(self.doc,self.task,'test')

    def test_dataset_opaque_groups_and_source_checks(self):
        self.mark(0,0,'Rosy')
        self.mark(1,0,'Blue')
        self.mark(2,1,'Blue')
        path=self.root/'data.zip'
        self.assertEqual(ls.dataset(self.doc,self.task,path),3)
        with zipfile.ZipFile(path) as archive:
            manifest=archive.read('dataset.json')
            for text in (b'Secret',b'Patient',b'Private',b'patient',b'Field',str(self.root).encode()):
                self.assertNotIn(text,manifest)
            a,b,c=json.loads(manifest)['fields']
            self.assertEqual(b['group'],c['group'])
            self.assertNotEqual(a['group'],c['group'])
            self.assertEqual((a['split'],b['split']),('train','test'))
            self.assertEqual(hashlib.sha256(archive.read(a['image'])).hexdigest(),a['sha256'])
            self.assertEqual(len(archive.namelist()),4)
        with self.assertRaises(ValueError):
            ls.dataset(self.doc,self.task,path)
        Path(self.doc['slides'][1]['path']).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            ls.dataset(self.doc,self.task,self.root/'other.zip')
        self.assertFalse((self.root/'other.zip').exists())

    def test_label_names_groups_conflicts_and_ranking(self):
        for classes in (['A'],['A','a'],['-Bad','A'],['','b']):
            with self.assertRaises(ValueError):
                ls.define('Test',classes)
        with self.assertRaises(ValueError):
            ls.append(self.doc,label_sets=[ls.define('COLOUR',['A','B'])])
        def result(score):
            return dict(metrics=dict(Prediction='A' if score>.5 else 'B'),details=dict(scores=dict(A=score,B=1-score)))
        self.assertLess(ls.priority(result(.93),result(.2)),ls.priority(result(.51)))
        self.assertLess(ls.priority(result(.51)),ls.priority(result(.7)))
        self.assertLess(ls.priority(result(.7)),ls.priority(None))
        self.mark(0,0,'Rosy')
        self.mark(0,1,'Blue')
        self.mark(1,1,'Blue')
        ls.append(self.doc,**ls.learn(self.doc,self.task,'test'))
        self.assertEqual(ls.report(self.doc,self.doc['learning_runs'][0])['per_class'][0]['recall'],None)
        r=ws.add_region(self.doc['slides'][0],[0,0,96,96],'Duplicate')
        with self.assertRaisesRegex(ValueError,'Duplicate rectangles'):
            ls.learn(self.doc,self.task,'rank')

    def test_real_queue(self):
        from desktop_main import Window,application,LANGUAGES
        from review_queue import Queue
        app=application()
        win=Window()
        win.doc=self.doc
        warnings=[]
        win.warn=lambda exc:warnings.append(str(exc))
        extra=ws.add_region(self.doc['slides'][0],[5,5,72,72],'Second target')
        d=Queue(win)
        def wait(predicate):
            for _ in range(350):
                app.processEvents()
                if predicate():
                    return
                time.sleep(.007)
            self.fail(str(warnings))
        try:
            d.show()
            wait(lambda:d.ready)
            self.assertFalse(d.commit.isEnabled())
            d.choice.setCurrentIndex(0)
            d.commit.click()
            wait(lambda:d.ready)
            d.choice.setCurrentIndex(1)
            d.commit.click()
            self.assertEqual(len(ls.latest(win.doc,self.task)),2)
            d.run('rank')
            self.assertEqual(len(win.doc['learning_runs']),1)
            self.assertEqual(d.one.currentIndex(),1)
            self.assertEqual(len(d.shown),0)
            row=next(i for i,r in enumerate(d.rows) if r[3] is extra)
            d.table.setCurrentCell(row,0)
            d.show_models.setChecked(True)
            self.assertEqual(len(d.shown),1)
            self.assertIs(d.rows[d.table.currentRow()][3],extra)
            shown=d.shown[0]['id']
            d.show_models.setChecked(False)
            wait(lambda:d.ready)
            d.choice.setCurrentIndex(0)
            d.commit.click()
            self.assertEqual(ls.latest(win.doc,self.task)[extra['id']]['details']['shown'],[shown])
            d.filters.setCurrentIndex(4)
            self.assertTrue(all(not any(row[-1]) for row in d.rows))
            self.assertEqual(len(d.rows),6)
            self.assertFalse(d.shown)
            with patch.dict(self.doc['slides'][1],case='renamed'):
                d.load_task()
                self.assertFalse(d.show_models.isEnabled())
                self.assertFalse(d.ready)
                self.assertFalse(d.groups)
                self.assertFalse(d.evaluate.isEnabled())
            for lang in LANGUAGES:
                win.lang=lang
                other=Queue(win)
                other.resize(1036,610)
                other.show()
                app.processEvents()
                self.assertLessEqual(other.minimumSizeHint().width(),1044,lang)
                other.release()
                other.close()
                other.deleteLater()
            self.assertFalse(warnings)
        finally:
            d.release()
            d.close()
            win.mark(False)
            win.close()
