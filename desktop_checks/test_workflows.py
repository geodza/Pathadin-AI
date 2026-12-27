"""Frozen steps, fresh field dependencies, partial failure, and retry."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw
import analysis_engine as ae
import workflows as wf
import workspace as ws


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        env=patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.root/'home'))
        env.start()
        self.addCleanup(env.stop)
        self.doc=ws.empty()
        p=self.root/'slide.png'
        image=Image.new('RGB',(480,180),'white')
        brush=ImageDraw.Draw(image)
        brush.rectangle([8,8,19,19],fill='#282828')
        brush.rectangle([34,10,52,34],fill='#737373')
        image.save(p)
        self.card,s=ws.register(p,[.25,.25])
        ws.release(s)
        self.doc['slides']=[self.card]
        self.one=ws.add_region(self.card,[0,0,180,180],'Sample')
        self.two=ws.add_region(self.card,[200,0,180,180],'Empty')
        a=wf.step(dict(ae.defaults('threshold'),threshold=120,name='Dark'))
        b=wf.step(dict(ae.defaults('threshold'),threshold=180,name='Very dark'))
        c=wf.step(ae.defaults('spatial'),1,2)
        self.plan=wf.make('Two layers',[a,b,c],'all')

    def test_links_and_empty_field(self):
        tasks=wf.prepare(self.doc,None,None,self.plan)
        self.assertEqual(len(tasks),2)
        for i,task in enumerate(tasks):
            a,b,c=wf.execute(task,self.plan,lambda:False,lambda *_:None)
            self.assertEqual(c['details']['source_id'],a['id'])
            self.assertEqual(c['details']['reference_id'],b['id'])
            self.assertEqual(c['points'],a['points'])
            self.assertEqual(c['metrics']['Count'],2 if not i else 0)
            self.assertEqual(c['details']['workflow']['step'],3)
        with self.assertRaises(InterruptedError):
            wf.execute(tasks[0],self.plan,lambda:True,lambda *_:None)

    def test_reject_unsafe_and_unresolved_steps(self):
        a,b,c=self.plan['steps']
        for steps in ([c,a],[a,dict(c,reference='2')],[dict(a,command='rm'),b],
                      [a,dict(b,mode='manual')],[a],[a]*9,[a,dict(b,source='1')]):
            with self.assertRaises(ValueError):
                wf.make('Invalid',steps)
        missing=wf.step(dict(ae.defaults('model'),models=['nonexistent']))
        with self.assertRaisesRegex(ValueError,'missing'):
            wf.prepare(self.doc,None,None,wf.make('Missing',[a,missing],'all'))

    def test_distinct_workflows_do_not_merge_spatial_columns(self):
        import stats_tools as st
        a,b,_=self.plan['steps']
        outputs=[]
        for parent in (a,b):
            plan=wf.make('Count',[parent,wf.step(ae.defaults('spatial'),1)],'all')
            task=wf.prepare(self.doc,None,None,plan)[0]
            outputs.append(wf.execute(task,plan,lambda:False,lambda *_:None)[-1])
        cols=st.columns(outputs)
        self.assertEqual(sorted(next(iter(rows.values()))[1] for key,rows in cols.items() if key.name=='Count'),[1,2])

    def test_batch_is_atomic_per_field_and_retry_uses_only_failed_fields(self):
        from desktop_main import Window,application
        import batch
        from batch_report import render_report
        app=application()
        win=Window()
        win.doc=self.doc
        warnings=[]
        win.warn=lambda exc:warnings.append(str(exc))
        win.show()
        def wait():
            for _ in range(600):
                app.processEvents()
                if win.job is None:return
                time.sleep(.005)
            self.fail('Background workflow timed out.')
        execute=ae.execute
        def fail_second(task,plan,*args):
            if task['region']['id']==self.two['id'] and plan['mode']=='spatial':
                raise ValueError('No match')
            return execute(task,plan,*args)
        try:
            with patch.object(ae,'execute',fail_second):
                batch.start(win,self.plan,wf.prepare(self.doc,None,None,self.plan))
                wait()
            first=self.doc['runs'][0]
            self.assertEqual(first['status'],'Review errors')
            self.assertEqual(len(first['errors']),1)
            self.assertEqual(len(first['outputs']),3)
            self.assertEqual(first['completed'],2)
            self.assertEqual(len(self.doc['results']),3)
            self.assertIn('No match',first['errors'][0]['message'])
            batch.retry(win,first)
            wait()
            second=self.doc['runs'][1]
            self.assertEqual((second['planned'],second['completed'],second['status']),(1,1,'Finished'))
            self.assertEqual(len(second['outputs']),3)
            self.assertEqual([r['region_id'] for r in self.doc['results']],[self.one['id']]*3+[self.two['id']]*3)
            self.assertTrue(render_report(first,self.doc['results']).startswith(b'%PDF'))
            self.assertFalse(warnings)
            path=self.root/'workspace.pathadin.json'
            ws.save(path,self.doc)
            self.assertEqual(ws.load(path),self.doc)
            with patch.dict(self.doc['results'][-1]['details'],source_id='forged'),self.assertRaises(ValueError):
                ws.validate(self.doc)
        finally:
            win.mark(False)
            win.close()

    def test_designer_preserves_references(self):
        from desktop_main import Window,application,LANGUAGES
        from workflow_ui import Designer
        app=application()
        win=Window()
        win.doc=self.doc
        warnings=[]
        win.warn=lambda exc:warnings.append(str(exc))
        d=Designer(win)
        try:
            d.restore(self.plan)
            d.table.setCurrentCell(0,0)
            d.move(1)
            self.assertEqual(d.plan()['steps'][2]['source'],'2')
            self.assertEqual(d.plan()['steps'][2]['reference'],'1')
            d.remove()
            self.assertEqual(len(warnings),1)
            self.assertEqual(len(d.steps),3)
            d.store()
            self.assertEqual(self.doc['workflows'],[d.plan()])
            for lang in LANGUAGES:
                win.lang=lang
                other=Designer(win)
                other.resize(1036,610)
                other.show()
                other.saved.setCurrentIndex(1)
                other.select()
                app.processEvents()
                self.assertEqual(other.plan(),d.plan())
                self.assertTrue(other.start.isEnabled())
                other.close()
                other.deleteLater()
        finally:
            d.close()
            win.mark(False)
            win.close()
