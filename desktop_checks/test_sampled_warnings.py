"""Historical object counts stay intact and visibly separate from native measurements."""
import csv
import io
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PIL import Image
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication,QLabel,QTableWidget,QVBoxLayout,QWidget
import analysis_engine as ae
import batch_report
import desktop_tools
import records
import stats_tools as st
import workspace as ws


def capture_text(module,lines):
    """Keep the real PDF writer and inspect the strings passed to the painter."""
    class Painter(QPainter):
        def drawText(self,*args):
            lines.append(args[-1])
            return super().drawText(*args)
    return patch.object(module,'QPainter',Painter)


class Sampling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name,'field.png')
        image=Image.new('RGB',(256,192),'white')
        image.paste('black',(4,4,10,10))
        image.save(self.path)
        self.card,self.slide=ws.register(self.path,[.5,1.])
        self.addCleanup(ws.release,self.slide)
        self.region=ws.add_region(self.card,[0,0,256,192],'Field')
        # A recorded v1 protocol, including the original sample-pixel cutoff.
        protocol=dict(format='pathadin-analysis/1',name='Dark',target='Objects',mode='threshold',
                      scope='selection',label='',channel='dark',threshold=128,min_size=20,classes=[],
                      measure=['Count'],output='table',models=[],source='',reference='',radius=50.,
                      edge=128,study='')
        info=dict(protocol=protocol,region_id=self.region['id'],signature=self.card['stamp'],
                  sampled_size=[128,96],downsampled=True,point_count=0)
        self.old=dict(**ws.snapshot(self.card,self.region),id=ws.uid(),time=ws.now(),method='analysis',
                      engine='native/2',details=info,metrics={'Count':0},points=[])

    def test_csv_and_series(self):
        small=ws.add_region(self.card,[128,0,128,96],'Small')
        ordinary=ae.execute(dict(card=self.card,region=small),self.old['details']['protocol'])
        doc=dict(ws.empty(),slides=[self.card],results=[self.old,ordinary])
        before=deepcopy(doc)
        ws.validate(doc)
        rows=list(csv.DictReader(io.StringIO(ws.results_csv(doc).decode('utf-8-sig'))))
        self.assertEqual([(r['result_id'],r['value']) for r in rows if r['metric']=='Count'],
                         [(self.old['id'],'0'),(ordinary['id'],'0')])
        warning,=[r for r in rows if r['metric']=='Sampling warning']
        self.assertEqual(warning['result_id'],self.old['id'])
        self.assertEqual(warning['value'],ae.sampling_label(self.old))
        self.assertTrue(warning['value'])
        self.assertEqual(len([c for c in st.columns(doc['results']) if c.name=='Count']),2)
        self.assertEqual(doc,before)
        workflow=deepcopy(doc['results'])
        for item in workflow:
            item['details']['workflow']=dict(name='Run',revision='rev',step=1)
        columns=[col for col in st.columns(workflow) if col.name=='Count']
        self.assertEqual(len(columns),2)
        self.assertIn('Downsampled',columns[0].source)
        self.assertEqual(columns[1].source,'Run · 1 · Dark')

    def test_activity_inspector_and_field_report(self):
        before=deepcopy(self.old)
        notice=ae.sampling_label(self.old)
        win=SimpleNamespace(t=str,job=None,doc=dict(results=[self.old]),result=self.old)
        page=records.build_records(win,2)
        self.addCleanup(page.close)
        cell=page.findChild(QTableWidget).item(0,4)
        self.assertIn('Count  0',cell.text())
        self.assertIn('Recheck count',cell.text())
        self.assertEqual(cell.toolTip(),notice)
        panel=QWidget()
        self.addCleanup(panel.close)
        desktop_tools.Workbench.result_tools(win,QVBoxLayout(panel))
        self.assertIn(notice,[label.text() for label in panel.findChildren(QLabel)])
        lines=[]
        win.card,win.slide=self.card,self.slide
        win.warn,win.scale_text=self.fail,lambda:'px'
        output={}
        win.safe_export=output.__setitem__
        path=str(self.path.with_suffix('.pdf'))
        with patch.object(desktop_tools.QFileDialog,'getSaveFileName',return_value=(path,'')), \
                capture_text(desktop_tools,lines):
            desktop_tools.Workbench.report(win,self.old)
        self.assertTrue(output[path].startswith(b'%PDF'))
        self.assertIn(notice,lines)
        self.assertEqual(self.old,before)

    def batch_lines(self,*items):
        steps=[item['details']['protocol'] for item in items]
        protocol=steps[0]
        if len(steps)>1:
            protocol=dict(mode='workflow',steps=steps)
            items=deepcopy(items)
            for step,item in enumerate(items,1):
                item['details']['workflow']=dict(name='Run',revision='rev',step=step)
        state=dict(outputs=[item['id'] for item in items],protocol=protocol,name='Run',
                   id='batch',time=ws.now(),planned=1,errors=[])
        lines=[]
        with capture_text(batch_report,lines):
            self.assertTrue(batch_report.render_report(state,items).startswith(b'%PDF'))
        return '\n'.join(lines)

    def test_batch_labels_follow_sampling(self):
        for mode in ('segment','threshold'):
            self.old['details']['protocol']['mode']=mode
            text=self.batch_lines(self.old)
            self.assertIn(ae.sampling_label(self.old),text)
            self.assertIn('Min. size (sample px)',text)
        task=dict(card=self.card,region=self.region)
        native=ae.execute(task,ae.defaults('threshold'))
        text=self.batch_lines(native)
        self.assertTrue(ae.sampling_label(native))
        self.assertIn(ae.sampling_label(native),text)
        self.assertIn('20 px²',text)
        self.assertNotIn('sample px',text)
        self.assertNotIn('Overview screening',text)
        quality=ae.execute(task,dict(ae.defaults('quality'),edge=128))
        self.assertIn('Overview screening',self.batch_lines(quality))
        self.assertFalse(ae.legacy_sampled(quality))
        calibrated=ae.execute(task,ae.defaults('threshold',calibrated=True))
        mixed=self.batch_lines(self.old,calibrated,quality)
        self.assertEqual(mixed.count('Overview screening'),1)
        self.assertEqual(mixed.count(ae.sampling_label(self.old)),1)
        self.assertIn('20 µm²',mixed)
        self.assertIn('40 px²',mixed)
