"""Generated test images and detectors. No external slides, keys or network required."""
import csv
import importlib.util
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from offline_fixtures import fixture_slide
from pathadinai.local_jobs import register_local_jobs
from pathadinai.slide import Slide
from pathadinai.tissue_mask import MaskStore


SID = 'a'*32
PREFIX = '/api/local/jobs'
MARKERS = [(0, 0), (60, 30), (111, 111), (112, 111), (111, 112),
           (112, 112), (116, 117), (240, 150), (259, 189)]


class Markers:
    """Every red pixel is one cell. Duplicates appear in overlapping inputs."""
    def predict(self, tile):
        assert tile.mode == 'RGB' and tile.size == (128, 128)
        y, x = np.where(np.all(np.asarray(tile) == [255, 0, 0], axis=2))
        return [dict(x=a+.5, y=b+.5, label=0, score=.29, w=8, h=10) for a, b in zip(x, y)]


class LocalJobTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.manifest = dict(name='Test markers', mpp=.5, edge=128, labels=['Red', 'Other'],
                             format='xyxy', file='model.onnx')
        self.slide = self.sample()
        self.fake = patch('pathadinai.local_jobs._make_model', return_value=Markers())
        self.factory = self.fake.start()
        self.addCleanup(self.fake.stop)
        self.client = self.app()

    def sample(self, size=(260, 190), mpp=(.5, .5)):
        image = Image.new('RGB', size, 'white')
        for x, y in MARKERS:
            if x < size[0] and y < size[1]:
                image.putpixel((x, y), (255, 0, 0))
        image.save(self.data/'generated.png')
        return Slide(self.data/'generated.png', manual_mpp=mpp)

    def app(self):
        app = FastAPI()
        register_local_jobs(app, self.data, lambda sid: self.slide, lambda mid: (self.data, self.manifest))
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def request(self, scope='whole', status=200, **extra):
        r = self.client.post(PREFIX, json=dict(slide_id=SID, model_id='model', scope=scope, **extra))
        self.assertEqual(status, r.status_code, r.text)
        if status == 200:
            self.path = PREFIX+'/'+r.json()['id']
        return r.json()

    def wait(self, expected='complete', timeout=15):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            job = self.client.get(self.path).json()
            if job['status'] in {'paused', 'failed', 'complete'}:
                self.assertEqual(job['status'], expected, job)
                return job
            time.sleep(.025)
        self.fail('Model worker did not finish in time.')

    def test_recent_reopens_only_matching_slide(self):
        job = self.request()
        self.wait()
        (self.data/'slides.json').write_text(json.dumps({SID: {'name':'generated.png'}}))
        reopened = self.app()
        self.assertEqual(job['id'], reopened.get('/api/local/recent').json()['runs'][0]['id'])
        self.assertEqual('generated.png', reopened.get(self.path+'/slide').json()['name'])
        self.slide.mpp = [1., 1.]
        self.assertEqual(409, reopened.get(self.path+'/slide').status_code)

    def test_bad_history_entry_does_not_hide_valid_jobs(self):
        created = self.request()
        self.wait()
        broken = self.data/'local_runs'/('b'*32+'.sqlite')
        broken.write_bytes(b'broken database')
        (self.data/'slides.json').write_text(json.dumps({SID: {'name':'generated.png'}}))
        history = self.client.get(PREFIX,params={'slide_id':SID}).json()['jobs']
        recent = self.client.get('/api/local/recent').json()['runs']
        self.assertEqual([j['id'] for j in history],[created['id']])
        self.assertEqual([j['id'] for j in recent],[created['id']])
        self.assertEqual(broken.read_bytes(),b'broken database')

    def test_edge_window_is_inferred_once_and_centres_keep_one_owner(self):
        # Width 225 leaves a single-pixel final core. The last two inputs
        # both start at 97, but the cores own distinct detections.
        self.slide = self.sample((225,128))
        model = self.factory.return_value
        model.predict = lambda tile:[dict(x=x+.5,y=50,label=0,score=.9)
                                     for x in (0,15,126,127)]
        with patch.object(model,'predict',wraps=model.predict) as predict:
            self.request()
            job = self.wait()
        self.assertEqual(job['done'],3)
        self.assertEqual(predict.call_count,2)
        self.assertEqual([p['x'] for p in self.viewport()['points']],[.5,15.5,112.5,223.5,224.5])

    def viewport(self, **kw):
        params = dict(x=0, y=0, w=self.slide.dimensions[0], h=self.slide.dimensions[1])
        params.update(kw)
        v = self.client.get(self.path+'/points', params=params)
        self.assertEqual(v.status_code, 200, v.text[:300])
        return v.json()

    def save_regions(self, rows):
        folder = self.data/'regions'/SID
        folder.mkdir(parents=True, exist_ok=True)
        (folder/'latest.json').write_text(json.dumps(dict(regions=rows, revision='saved',
                reference_diagnosis='forbidden-value', slide_dimensions=self.slide.dimensions)))

    def test_overlap_ownership_and_review_exports(self):
        self.request()
        job = self.wait()
        self.assertEqual((job['total'], job['done']), (6, 6))
        self.assertEqual(job['counts'], [len(MARKERS), 0])
        points = self.viewport()['points']
        self.assertEqual(sorted((p['x']-.5, p['y']-.5) for p in points), sorted(MARKERS))
        self.assertEqual(len(self.viewport(x=112, y=111, w=1, h=1)['points']), 1)
        self.assertFalse(self.viewport(threshold=.30)['points'])
        self.assertEqual(len(self.viewport(threshold=.29)['points']), len(points))
        p = points[0]
        body = dict(id=p['id'], revision=p['revision'], label=1, excluded=False)
        endpoint = self.path+'/review'
        result = self.client.post(endpoint, json=body).json()
        self.assertEqual(result['counts'], [len(points)-1, 1])
        self.assertEqual(result['raw_counts'], job['counts'])
        self.assertEqual(self.client.post(endpoint, json=body).status_code, 409)
        self.assertEqual(self.client.post(endpoint, json={**body, 'label':2}).status_code, 400)
        body.update(revision=1, excluded=True)
        result = self.client.post(endpoint, json=body).json()
        self.assertEqual((result['counts'], result['excluded']), ([len(points)-1, 0], 1))
        self.assertEqual(len(self.viewport()['points']), len(points)-1)
        overlay = self.viewport(excluded=True)['points'][0]
        self.assertEqual((overlay['label'], overlay['original'], overlay['revision']), (1, 0, 2))
        features = self.client.get(self.path+'/export.geojson').json()['features']
        self.assertTrue(features[0]['properties']['excluded'])
        self.assertEqual(features[0]['geometry']['coordinates'], [.5, .5])
        rows = list(csv.DictReader(io.StringIO(self.client.get(self.path+'/export.csv').text)))
        self.assertEqual(len(rows), len(points))
        self.assertEqual((rows[0]['original_label'], rows[0]['reviewed_label']), ('Red', 'Other'))
        self.assertEqual(rows[0]['excluded'], '1')
        body.update(revision=2, label=0, excluded=False)
        result = self.client.post(endpoint, json=body).json()
        self.assertEqual(result['counts'], job['counts'])
        self.assertEqual(result['excluded'], 0)
        self.assertEqual(self.client.get(PREFIX, params={'slide_id':SID}).json()['jobs'], [result])

    def test_preview_calibration_and_padding(self):
        self.request('preview', status=400)
        self.request('preview', status=400, center=[-5, 65])
        self.request('preview', center=[259, 189])
        j = self.wait()
        self.assertEqual(j['bounds'], [132, 62, 128, 128])
        self.assertEqual(j['done'], 1)
        self.assertEqual(j['counts'], [2, 0])
        self.slide = self.sample((64, 32))
        self.factory.return_value.predict = lambda image: [
            dict(x=5, y=5, label=1, score=.8), dict(x=64, y=5, label=1, score=.8),
            dict(x=6, y=32, label=1, score=.8)]
        self.request('preview', center=[31, 15])
        self.assertEqual(self.wait()['counts'], [0, 1])
        self.slide = self.sample(mpp=None)
        self.request(status=400)
        self.slide = self.sample((800, 700), (.25, .125))
        self.factory.return_value.predict = lambda image: [dict(x=64, y=64, label=1, score=.8, w=4, h=6)]
        self.request('preview', center=[300, 400])
        job = self.wait()
        self.assertEqual(job['bounds'], [172, 144, 256, 512])
        point = self.viewport()['points'][0]
        self.assertEqual([point[k] for k in ('x', 'y', 'w', 'h')], [300, 400, 8, 24])

    def test_polygon_exclusions_and_reviewed_masks(self):
        rows = [dict(kind='tumour', id='roi', points=[[0, 0], [200, 0], [200, 120], [0, 120]]),
                dict(kind='artifact', id='a', points=[[0, 0], [5, 0], [5, 5], [0, 5]]),
                dict(kind='exclusion', id='b', points=[[110, 110], [115, 110], [115, 115], [110, 115]])]
        self.save_regions(rows)
        self.request('region', status=400, region_id='b')
        self.request('region', status=400, region_id='roi', region_revision='stale')
        self.request('region', region_id='roi', region_revision='saved')
        self.assertEqual(self.wait()['counts'], [2, 0])
        self.assertNotIn('forbidden-value', self.client.get(self.path+'/export.geojson').text)
        self.request('tissue', status=400)
        masks = MaskStore(self.data/'masks')
        image = Image.new('L', (26,19))
        image.putpixel((6, 3), 255)
        image.putpixel((11, 11), 255)
        image.putpixel((25, 18), 255)
        masks.save(SID, image, self.slide.dimensions)
        self.request('tissue', status=400)
        mask = masks.save(SID, image, self.slide.dimensions, reviewed=True)
        self.request('tissue', status=400, mask_revision='invalid')
        self.request('tissue', mask_revision=mask.metadata['revision'])
        self.assertEqual(self.wait()['counts'], [3, 0])
        self.assertEqual(sorted(p['x'] for p in self.viewport()['points']), [60.5,116.5,259.5])

    def test_pause_resume_and_frozen_manifest(self):
        entered, release = threading.Event(), threading.Event()

        class Slow(Markers):
            def predict(self, image):
                entered.set()
                if not release.wait(5):
                    raise AssertionError('Timed out waiting for pause')
                return super().predict(image)
        self.factory.return_value = Slow()
        self.request()
        try:
            self.assertTrue(entered.wait(5))
            self.request(status=409)
            self.assertEqual(self.client.post(self.path+'/pause').json()['status'], 'pausing')
        finally:
            release.set()
        job = self.wait('paused')
        self.assertEqual(job['done'], 1)
        self.manifest.update(name='changed')
        self.assertEqual(self.client.post(self.path+'/resume').status_code, 409)
        self.manifest.update(name='Test markers')
        # Exercise restart with a lost worker process and changed regions.
        db = self.data/'local_runs'/(job['id']+'.sqlite')
        conn = sqlite3.connect(db)
        with conn:
            conn.execute('UPDATE run SET summary=?', (json.dumps({**job, 'status':'running'}),))
        conn.close()
        self.save_regions([dict(id='new',kind='exclusion',points=[[1,1],[259,1],[259,189],[1,189]])])
        self.client = self.app()
        self.assertEqual(self.client.get(self.path).json()['status'], 'paused')
        self.assertEqual(self.client.post(self.path+'/resume').status_code, 200)
        self.assertEqual(self.wait()['counts'], [len(MARKERS), 0])
        self.assertEqual(self.client.post(self.path+'/resume').status_code, 409)

    def test_worker_failure_retries_without_mixing_changed_source(self):
        self.factory.side_effect = ValueError('model load failed')
        self.request()
        failed = self.wait('failed')
        self.assertIn('model load failed', failed['error'])
        self.assertEqual(failed['done'], 0)
        self.factory.side_effect = None
        self.sample((190, 120))
        self.assertEqual(self.client.post(self.path+'/resume').status_code, 409)

    def test_overview_histogram_and_empty_view(self):
        self.slide = self.sample((1024, 1024))
        self.factory.return_value.predict = lambda image: [
            dict(x=i, y=j, label=1, score=.29) for i in range(0,128,12) for j in range(0,128,12)]
        self.request()
        job = self.wait()
        total = sum(job['counts'])
        self.assertGreater(total, 5000)
        result = self.viewport(threshold=.29)
        self.assertTrue(result['density'])
        self.assertEqual(sum(sum(b['counts']) for b in result['bins']), total)
        self.assertFalse(self.viewport(density=True, threshold=.30)['bins'])
        initial = self.viewport(w=51,h=48)['points'][0]
        for revision,(label,excluded) in enumerate(((0,False),(0,True),(1,True),(1,False))):
            reviewed = self.client.post(self.path+'/review',json={
                'id':initial['id'],'revision':revision,'label':label,'excluded':excluded}).json()
            bins = self.viewport(density=True,threshold=.29)['bins']
            self.assertEqual([sum(b['counts'][i] for b in bins) for i in range(2)],reviewed['counts'])
            self.assertEqual(sum(sum(b['counts']) for b in self.viewport(
                density=True,threshold=.29,excluded=True)['bins']),total)
        self.assertEqual(len(self.client.get(self.path+'/export.geojson').json()['features']), total)
        self.assertFalse(self.viewport(x=1300, y=1400)['points'])
        points = self.viewport(w=51, h=48)['points']
        bins = self.viewport(w=51, h=48, density=True)['bins']
        self.assertEqual(len(points), sum(sum(b['counts']) for b in bins))

    @unittest.skipUnless(importlib.util.find_spec('onnx') and importlib.util.find_spec('onnxruntime'),
                         'Optional local ONNX runtime not installed')
    def test_real_onnx_preview_on_generated_slide(self):
        import onnx
        from onnx import TensorProto, helper
        from pathadinai.local_runtime import LocalRuntime
        self.factory.side_effect = LocalRuntime
        self.slide = fixture_slide()
        # A constant matrix tests ONNX execution, geometry and persistence only.
        x = helper.make_tensor_value_info('input', TensorProto.FLOAT, [1,3,128,128])
        y = helper.make_tensor_value_info('output', TensorProto.FLOAT, [1,1,6])
        value = helper.make_tensor('box', TensorProto.FLOAT, [1,1,6], [32,48,96,80,.95,1])
        node = helper.make_node('Constant', [], ['output'], value=value)
        graph = helper.make_graph([node], 'test', [x], [y])
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
        onnx.save(model, self.data/'model.onnx')
        self.request('preview', center=[845, 945])
        self.assertEqual(self.wait()['counts'], [0, 1])
        p = self.viewport()['points'][0]
        self.assertEqual([p[k] for k in ('x', 'y', 'w', 'h')], [845,945,64,32])


if __name__ == '__main__':
    unittest.main()
