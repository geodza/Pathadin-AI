"""End-to-end offline workspace regression coverage."""
import os
import unittest
import copy
from pathlib import Path
import tempfile
from unittest.mock import patch
import time,sys,json
import numpy as np
from PIL import Image,ImageDraw
from offline import local_path,enable,status
import workspace as ws
import analysis_engine as ae

os.environ['QT_QPA_PLATFORM']='offscreen'


class Research(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        env=patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.root/'home'))
        env.start()
        self.addCleanup(env.stop)
        self.path=self.root/'field.png'
        image=Image.new('RGB',(320,240),'white')
        brush=ImageDraw.Draw(image)
        brush.rectangle((10,20,19,29),fill='#202020')
        brush.rectangle((80,20,89,29),fill='#808080')
        brush.rectangle((151,20,160,29),fill='#202020')
        image.save(self.path)
        self.doc=ws.empty()
        self.c,s=ws.register(self.path,[.5,1.])
        ws.release(s)
        self.doc['slides'].append(self.c)
        self.r=ws.add_region(self.c,[0,0,180,90],'A')
        self.p=dict(ae.defaults('threshold'),threshold=100,classes=[[130,'weak'],[255,'dark']],radius=36)
    def run_protocol(self,p):
        task=ae.prepare(self.doc,self.c,self.r,p)[0]
        result=ae.execute(task,p)
        self.doc['results'].append(result)
        ws.validate(self.doc)
        return result

    def test_auto_and_colour(self):
        out=self.run_protocol(self.p)
        self.assertEqual(len(out['points']),3)
        self.assertEqual(out['details']['class_counts'],{'weak':1,'dark':2})
        self.assertEqual(out['metrics']['Largest group'],3)
        self.assertEqual(out['metrics']['Median nearest'],'35 µm')
        self.assertEqual(out['metrics']['Area fraction'],'1.852%')
        self.assertEqual(ae.decode_layer(out['details']['mask_png']).size,(180,90))
        auto=self.run_protocol(ae.defaults('segment'))
        self.assertGreater(auto['metrics']['Count'],0)

    def test_holes_and_exclusion(self):
        self.r.update(polygon=[[0,0],[180,0],[180,90],[0,90]],holes=[[[72,10],[100,10],[100,40],[72,40]]],label='Dense')
        self.assertEqual(ws.pixel_area(self.r),180*90-28*30)
        self.assertEqual(self.run_protocol(self.p)['metrics']['Count'],2)
        self.assertEqual(len(json.loads(ws.regions_geojson(self.c))['features'][0]['geometry']['coordinates']),2)
        self.assertEqual(len(ae.regions(self.doc,self.c,self.r,dict(self.p,scope='class',label='Dense'))),1)
        self.assertEqual(ae.regions(self.doc,self.c,self.r,dict(self.p,scope='class',label='Clear')),[])
        self.r['holes']=[]
        with self.assertRaises(ValueError):ws.validate(self.doc)

    def test_quality_grid(self):
        out=self.run_protocol(ae.defaults('quality'))
        self.assertEqual(out['metrics']['Reviewed tiles'],144)
        self.assertGreater(out['metrics']['Empty'],90)
        self.assertEqual(len(out['details']['quality_grid']),144)
        self.assertEqual(ae.decode_layer(out['details']['mask_png']).size,(12,12))

    def test_spatial_cross_layer(self):
        for name,points in [('source',[[5,5],[5,11]]),('ref',[[13,8]])]:
            v=dict(**ws.snapshot(self.c,self.r),id=ws.uid(),time=ws.now(),method='observation',engine='manual/1',
                   points=points,metrics={name:len(points)},details=dict(feature=name,point_count=len(points),value=str(len(points))))
            self.doc['results'].append(v)
        r=self.run_protocol(dict(ae.defaults('spatial'),source='source',reference='ref'))
        self.assertEqual(r['details']['nearest'],[5.,5.])
        self.assertEqual(r['details']['area_unit'],'mm²')
        self.assertEqual(r['metrics']['Largest group'],2)
        self.assertEqual(sum(sum(row) for row in r['details']['grid']),2)
        self.assertIn('mask_png',r['details'])
        for coords,groups in [([[1.,2.],[1,2]],1),([[0.,0.],[10,10]],2),([[0.,0.],[10,10],[11,10],[12,10]],2)]:
            self.assertEqual(len(set(ae.clusters(np.array(coords),2))),groups)

    def test_untrusted_recipe_and_empty_scope(self):
        for arg in [dict(threshold=-1),dict(classes=[[255,'A'],[12,'B']]),dict(models=['../network']),dict(edge=123456),dict(command='bad')]:
            with self.assertRaises(ValueError):ae.validate_protocol(dict(self.p,**arg))
        with self.assertRaises(ValueError):ae.prepare(self.doc,self.c,None,self.p)
        with self.assertRaises(ValueError):ae.prepare(self.doc,self.c,None,dict(self.p,scope='case'))
        self.assertEqual(ae.prepare(self.doc,self.c,self.r,dict(self.p,scope='cohort'))[0]['region']['rect'],[0,0,320,240])

    def test_offline_policy(self):
        for p in (r'\\fileserver\shared\path.svs','//fileserver/path','https://invalid','s3://bucket/model.onnx','file://remote/doc'):
            with self.assertRaises(ValueError):local_path(p)
        enable()
        import socket
        with self.assertRaises(PermissionError):socket.getaddrinfo('localhost',80)
        with socket.socket() as sock:
            with self.assertRaises(PermissionError):sock.connect(('127.0.0.1',0))
        self.assertTrue(status()['network_guard'])
        self.assertGreaterEqual(status()['blocked_requests'],2)

    def test_models_on_identical_input(self):
        from method_tests import graph
        from model_store import attach
        self.r['rect']=[0,0,128,64]
        ids=[]
        f=self.root/'test.onnx'
        f.write_bytes(graph())
        for name in ('Detector A','Detector B'):
            ids.append(attach(f,dict(name=name,format='xyxy',edge=128,mpp=.5,labels=['A','B']))['id'])
        f.unlink()
        p=dict(ae.defaults('model'),models=ids)
        tasks=ae.prepare(self.doc,self.c,self.r,p)
        self.assertEqual(len(tasks),2)
        self.doc['results']=[ae.execute(t,p) for t in tasks]
        first,second=self.doc['results']
        self.assertEqual(first['points'],second['points'])
        self.assertNotEqual(first['details']['manifest']['id'],second['details']['manifest']['id'])
        ws.validate(self.doc)

    def test_batch_and_recovery(self):
        from desktop_main import Window,application
        import batch
        from batch_report import render_report
        app=application()
        w=Window()
        errors=[]
        w.warn=lambda e:errors.append(str(e))
        w.doc=self.doc
        w.show()
        w.activate(self.c)
        w.choose(self.r['id'])
        w.page(5)
        builder=w.records[4].itemAt(0).widget().controller
        builder.fill(dict(self.p,output='report'))
        builder.store()
        builder=w.records[4].itemAt(0).widget().controller
        self.assertEqual(builder.values(),dict(self.p,output='report'))
        builder.start()
        for i in range(1200):
            app.processEvents()
            if w.job is None:break
            time.sleep(.005)
        self.assertIsNone(w.job)
        self.assertFalse(errors,errors)
        state=w.doc['runs'][-1]
        self.assertFalse(state['errors'],state)
        self.assertEqual(len(state['outputs']),1)
        self.assertTrue(render_report(state,w.doc['results']).startswith(b'%PDF'))
        w.autosave()
        recovered=w._recovery
        self.assertEqual(ws.load(recovered)['runs'],w.doc['runs'])
        w.goto(w.doc['results'][-1])
        self.assertIsNotNone(w.canvas._overlay)
        w.toggle_points(False)
        self.assertIsNone(w.canvas._overlay)
        w.path=str(self.root/'field.pathadin.json')
        self.assertTrue(w.save())
        self.assertFalse(recovered.exists())
        w.close()

    def test_native_panels_and_masked_export(self):
        from desktop_main import Window,application
        app=application()
        w=Window()
        errors=[]
        w.warn=lambda e:errors.append(str(e))
        w.doc=self.doc
        w.show()
        w.activate(self.c)
        w.arrange(True)
        first=w.docks[0]
        first.setFloating(True)
        app.processEvents()
        self.assertTrue(first.isFloating())
        w.page(2)
        self.assertFalse(first.isVisible())
        w.page(0)
        w.arrange(False)
        self.assertFalse(first.isFloating())
        w.toggle_panels()
        self.assertFalse(first.isVisible())
        w.toggle_panels()
        self.assertTrue(first.isVisible())
        self.r.update(polygon=[[0,0],[180,0],[180,90],[0,90]],holes=[[[72,10],[100,10],[100,40],[72,40]]])
        w.choose(self.r['id'])
        path=self.root/'safe.png'
        with patch('actions.QFileDialog.getSaveFileName',return_value=(str(path),'PNG')):
            w.export('image')
        self.assertFalse(errors,errors)
        with Image.open(path) as output:
            self.assertEqual(output.getpixel((85,24)),(255,255,255,0))
            self.assertEqual(output.getpixel((14,24)),(32,32,32,255))
        w.mark(False)
        w.close()

if __name__=='__main__':unittest.main()
