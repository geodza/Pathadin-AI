import io
import math
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from skimage.color import hed2rgb
from test_ihc import fixture
import test_ihc_extended as review_tests
from pathadinai.ihc_workflow import protocol, hormone_estimate, sample_cells, field_distance


class ProtocolAndSamplingTests(unittest.TestCase):
    def test_protocol_requires_marker_and_organ_not_just_marker(self):
        self.assertEqual(protocol('ER', 'Breast')['rule'], 'er_breast_2020')
        self.assertEqual(protocol('HER-2', 'молочная железа')['rule'], 'her2_breast_2026')
        self.assertEqual(protocol('HER2', 'Uterus')['rule'], 'generic')
        self.assertEqual(protocol('p53', 'Breast')['sampling'], 'all')
        self.assertEqual(protocol('PR', 'Breast')['sampling'], 'all')
        self.assertEqual(protocol('ER', '')['rule'], 'generic')
        self.assertEqual(protocol('Custom', '')['sampling'], 'all')

    def test_er_pr_boundary_rules_and_controls(self):
        def score(pos, n=1000, rule='er_breast_2020', eligible=True):
            return hormone_estimate({'counted_cells': n, 'positive_cells': pos}, rule, eligible)['value']
        self.assertEqual(score(9), 'Negative')
        self.assertEqual(score(10), 'ER low positive')
        self.assertEqual(score(100), 'ER low positive')
        self.assertEqual(score(101), 'Positive')
        self.assertEqual(score(10, rule='pr_breast_2020'), 'Positive')
        self.assertIsNone(score(101, eligible=False))
        self.assertIsNone(score(0, n=0))

    def test_hotspot_selects_by_location_including_negative_cells(self):
        cells = [{'id': i+1, 'centroid': [i, 0], 'intensity': 0 if i < 1000 else 3} for i in range(1200)]
        sample = sample_cells({0: {'cells': cells}}, [0, 0], [1, 1])
        self.assertEqual(sample['selected_cells'], 1000)
        self.assertEqual(sample['selected']['0'], list(range(1, 1001)))
        self.assertEqual(sample['radius_squared'], 999**2)
        self.assertEqual(field_distance({'core': [1001, 0, 20, 20]}, [0, 0], [1, 1]), 1001**2)


class WorkflowApiTests(unittest.TestCase):
    # Reuse only the test client lifecycle, not the inherited tests.
    setUpClass = classmethod(review_tests.ReviewableIhcTests.setUpClass.__func__)
    tearDownClass = classmethod(review_tests.ReviewableIhcTests.tearDownClass.__func__)
    post = review_tests.ReviewableIhcTests.post

    def test_negative_counts_overlay_and_older_run_recount_guard(self):
        from test_ihc_detection import mixed_nuclei
        from pathadinai.app import DATA
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = mixed_nuclei();path = Path(tmp)/'weak-negative-nuclei.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            body = {'slide_id': sid, 'markers': 'ER', 'marker': 'ER', 'settings': {'scope': 'whole', 'field_unit': 'px', 'field_size': 1000}}
            run = self.post('/api/ihc/preview', body)
            self.assertFalse(run['needs_recount'])
            self.assertEqual(run['summary']['class_counts'], [12, 0, 0, 4])
            rid = run['id'];index = run['completed'][0]
            response = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}/overlay.png?layer=negative')
            self.assertEqual(response.status_code, 200)
            rgba = np.asarray(Image.open(io.BytesIO(response.content)))
            self.assertGreater(rgba[40, 48, 3], 0)
            self.assertEqual(rgba[40, 336, 3], 0)
            field = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}').json()
            self.assertEqual(field['summary']['counted_cells'], 16)
            self.assertIn('hematoxylin', field['detection']['thresholds'])
            stored = DATA/'ihc'/rid/'run.json'
            record = json.loads(stored.read_text(encoding='utf-8'))
            record['algorithm'] = 'ihc-compartments-v2'
            stored.write_text(json.dumps(record), encoding='utf-8')
            original = stored.read_bytes()
            archived = self.client.get(f'/api/ihc/runs/{rid}').json()
            self.assertTrue(archived['needs_recount'])
            self.assertIn('negative nuclei', archived['recount_note'])
            blocked = self.client.post(f'/api/ihc/runs/{rid}/start', json={}, headers=self.headers)
            self.assertEqual(blocked.status_code, 409)
            self.assertEqual(stored.read_bytes(), original, 'Viewing/rejecting resume must preserve the archived result')
            fresh = self.post('/api/ihc/preview', body)
            self.assertNotEqual(fresh['id'], rid)
            self.assertFalse(fresh['needs_recount'])

    def complete(self, rid):
        self.post(f'/api/ihc/runs/{rid}/start', {})
        for _ in range(400):
            r = self.client.get(f'/api/ihc/runs/{rid}').json()
            if r['status'] != 'running':break
            time.sleep(.025)
        self.assertEqual(r['status'], 'complete', r.get('error'))
        return r

    def test_mask_is_loaded_once_per_worker_and_checked_on_resume(self):
        from pathadinai.app import DATA,mask_store
        from pathadinai import ihc_api
        with tempfile.TemporaryDirectory() as tmp:
            image,_=fixture()
            path=Path(tmp)/'mask-recovery.png'
            image.save(path)
            sid=self.post('/api/slides',dict(path=str(path),manual_mpp=[.5,.5]))['id']
            mask_store.save(sid,Image.new('L',image.size,255),image.size,reviewed=True)
            run=self.post('/api/ihc/preview',dict(slide_id=sid,markers='ER',marker='ER',
                settings=dict(scope='tissue',field_unit='px',field_size=128)))
            rid=run['id']
            url='/api/ihc/runs/'+rid
            frozen=DATA/'ihc'/rid/'tissue-mask.png'
            data=frozen.read_bytes()
            frozen.write_bytes(b'changed')
            self.post(url+'/start',{})
            for _ in range(100):
                interrupted=self.client.get(url).json()
                if interrupted['status']!='running':break
                time.sleep(.025)
            self.assertEqual(interrupted['status'],'partial')
            self.assertIn('mask changed',interrupted['error'])
            self.assertEqual(interrupted['completed'],run['completed'])
            frozen.write_bytes(data)
            with patch.object(ihc_api,'_read_tissue',wraps=ihc_api._read_tissue) as read:
                complete=self.complete(rid)
                self.assertEqual(read.call_count,1)
            self.assertGreater(len(complete['completed']),2)
            self.assertEqual(len(set(complete['completed'])),len(complete['plan']['fields']))
            self.assertEqual(complete['summary'],complete['automatic_summary'])

    def test_recover_committed_field_without_repeating_count(self):
        from pathadinai.app import DATA
        with tempfile.TemporaryDirectory() as tmp:
            image,_=fixture()
            path=Path(tmp)/'recover.png'
            image.save(path)
            sid=self.post('/api/slides',dict(path=str(path),manual_mpp=[.5,.5]))['id']
            with patch('scipy.ndimage.uniform_filter',side_effect=AssertionError('unused hotspot')):
                run=self.post('/api/ihc/preview',dict(slide_id=sid,markers='ER',marker='ER',
                    settings=dict(scope='whole',field_unit='px',field_size=128)))
            rid=run['id']
            url='/api/ihc/runs/'+rid
            index=run['completed'][0]
            persisted=DATA/'ihc'/rid/'run.json'
            record=json.loads(persisted.read_text(encoding='utf-8'))
            record.update(completed=[],field_summaries={},automatic_field_summaries={})
            persisted.write_text(json.dumps(record),encoding='utf-8')
            field=url+'/fields/'+str(index)
            self.assertEqual(self.client.get(field).status_code,404)
            with patch('pathadinai.ihc.quantify',side_effect=AssertionError('counted twice')):
                restored=self.post(field+'/preview',{})
            self.assertEqual(restored['summary'],run['summary'])
            self.assertEqual(restored['completed'],[index])
            self.assertEqual(self.client.get(field).status_code,200)

    def test_preview_prevents_concurrent_review_overwrite(self):
        from pathadinai import ihc
        with tempfile.TemporaryDirectory() as tmp:
            image,_=fixture()
            path=Path(tmp)/'preview-race.png'
            image.save(path)
            sid=self.post('/api/slides',dict(path=str(path),manual_mpp=[.5,.5]))['id']
            quantify=ihc.quantify
            def while_processing(*args):
                [pending]=self.client.get('/api/ihc/runs',params={'slide_id':sid}).json()
                response=self.client.post('/api/ihc/runs/'+pending['id']+'/review',
                                          json=dict(revision=0,note='early'),headers=self.headers)
                self.assertEqual(response.status_code,409)
                return quantify(*args)
            with patch.object(ihc,'quantify',side_effect=while_processing):
                run=self.post('/api/ihc/preview',dict(slide_id=sid,markers='ER',marker='ER',
                    settings=dict(scope='whole',field_unit='px',field_size=128)))
            reviewed=self.post('/api/ihc/runs/'+run['id']+'/review',dict(revision=0,note='saved'))
            self.assertEqual(reviewed['review']['note'],'saved')

    def test_saved_area_pages_thumbnails_and_corrected_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'area-navigation.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            run = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'ER', 'marker': 'ER',
                                              'settings': {'scope': 'whole', 'field_unit': 'px', 'field_size': 128}})
            run = self.complete(run['id']);rid = run['id']
            first = self.client.get(f'/api/ihc/runs/{rid}/areas?page=0&limit=2').json()
            second = self.client.get(f'/api/ihc/runs/{rid}/areas?page=1&limit=2').json()
            self.assertEqual(first['total'], len(run['completed']))
            self.assertEqual(first['offset'], 0);self.assertEqual(second['offset'], 2)
            self.assertFalse({f['index'] for f in first['items']} & {f['index'] for f in second['items']})
            index = first['items'][0]['index']
            self.assertEqual(first['items'][0]['core'], run['plan']['fields'][index]['core'])
            thumb = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}/thumbnail.jpg')
            self.assertEqual(thumb.status_code, 200);self.assertEqual(thumb.headers['content-type'], 'image/jpeg')
            with Image.open(io.BytesIO(thumb.content)) as preview:
                self.assertLessEqual(preview.width, 180);self.assertLessEqual(preview.height, 140)
            invalid = self.client.get(f'/api/ihc/runs/{rid}/areas?limit=10000')
            self.assertEqual(invalid.status_code, 422)
            blank = self.client.get(f'/api/ihc/runs/{rid}/areas?page=1000').json()
            self.assertEqual(blank['items'], [])
            field = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}').json()
            cell = field['cells'][0]
            run = self.post(f'/api/ihc/runs/{rid}/fields/{index}/correct', {'revision': run['revision'], 'cell_id': cell['id'], 'intensity': cell['intensity'], 'excluded': True})
            updated = self.client.get(f'/api/ihc/runs/{rid}/areas?limit=2').json()['items'][0]
            self.assertEqual(updated['counted'], first['items'][0]['counted']-1)
            self.assertEqual(updated['negative']+updated['positive'], updated['counted'])

    def test_selected_area_counts_all_1225_cells_with_optional_organ(self):
        with tempfile.TemporaryDirectory() as tmp:
            width = 720
            stains = np.zeros((width, width, 3), dtype=np.float32)
            yy, xx = np.ogrid[:width, :width]
            for row in range(35):
                for col in range(35):
                    mask = (xx-(20+col*20))**2+(yy-(20+row*20))**2 <= 7**2
                    stains[mask, 0] = .65
                    stains[mask, 2] = (0, .17, .36, .8)[col % 4]
            path = Path(tmp)/'manufactured-1225-nuclei.png'
            Image.fromarray(np.clip(hed2rgb(stains/math.log(1e6))*255, 0, 255).astype('uint8')).save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            # Opening has no generated tissue mask.
            self.assertEqual(self.client.get(f'/api/slides/{sid}/mask').status_code, 404)
            self.post(f'/api/slides/{sid}/regions', {'revision': None, 'regions': [
                {'id': 'all-nuclei', 'name': 'Selected area', 'kind': 'hotspot',
                 'points': [[10, 10], [710, 10], [710, 710], [10, 710]]}]})
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'Custom', 'marker': 'Custom', 'custom_profile_confirmed': True,
                                             'settings': {'workflow_mode': 'automatic', 'scope': 'region', 'region_id': 'all-nuclei', 'sampling': 'hotspot_1000', 'field_unit': 'px', 'field_size': 256}})
            self.assertEqual(r['settings']['sampling'], 'all')
            self.assertEqual(r['settings']['organ'], '')
            self.assertIsNone(r['hotspot'])
            rid = r['id'];r = self.complete(rid)
            self.assertEqual(r['summary']['counted_cells'], 1225)
            self.assertEqual(r['summary']['class_counts'][0], 315)
            self.assertEqual(r['summary']['positive_cells'], 910)
            self.assertNotIn('sample', r)
            self.assertEqual(len(r['completed']), len(r['plan']['fields']))
            index = r['completed'][0]
            cid = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}').json()['cells'][0]['id']
            r = self.post(f'/api/ihc/runs/{rid}/fields/{index}/correct', {'revision': r['revision'], 'cell_id': cid, 'intensity': 0, 'excluded': True})
            self.assertEqual(r['summary']['counted_cells'], 1224)
            self.assertEqual(r['automatic_summary']['counted_cells'], 1225)
            with zipfile.ZipFile(io.BytesIO(self.client.get(f'/api/ihc/runs/{rid}/export').content)) as archive:
                self.assertIn('outside_hotspot_sample', archive.read('cells.csv').decode().splitlines()[0])

    def test_protocol_confirmation_reinterprets_without_recounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'manufactured-er.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'ER', 'marker': 'ER', 'settings': {'workflow_mode': 'automatic', 'organ': 'Breast', 'scope': 'whole', 'field_unit': 'px', 'field_size': 1000}})
            self.assertEqual(r['settings']['sampling'], 'all')
            self.assertIsNone(r['protocol_estimates']['after_corrections']['value'])
            rid = r['id'];r = self.complete(rid)
            with patch('pathadinai.ihc.quantify', side_effect=AssertionError('Should not recount')):
                r = self.post(f'/api/ihc/runs/{rid}/population-review', {'revision': r['revision'], 'confirmed': True})
            self.assertEqual(r['protocol_estimates']['after_corrections']['value'], 'Positive')
            self.assertEqual(r['summary']['counted_cells'], 16)

    def test_small_area_reports_actual_count_without_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'small-hotspot.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'Ki-67', 'marker': 'Ki-67', 'settings': {'workflow_mode': 'automatic', 'organ': 'Breast', 'scope': 'whole', 'field_unit': 'px', 'field_size': 1000}})
            r = self.complete(r['id'])
            self.assertEqual(r['summary']['counted_cells'], 16)
            self.assertNotIn('sample', r)
            self.assertEqual(r['settings']['sampling'], 'all')
            self.assertIsNone(r['her2_estimates'])

    def test_manual_scoring_does_not_require_matching_organ_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'optional-organ.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            for organ in ['', 'Mamma specimen; see clinical notes']:
                run = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'ER', 'marker': 'ER',
                    'settings': {'workflow_mode': 'manual', 'organ': organ, 'scoring': 'er_breast_2020',
                                 'scope': 'whole', 'field_unit': 'px', 'field_size': 1000}})
                self.assertEqual(run['summary']['counted_cells'], 16)
                self.assertIsNone(run['protocol_estimates']['after_corrections']['value'])
                self.assertIn('Confirm', run['protocol_estimates']['after_corrections']['reason'])

    def test_archived_limited_plan_stays_readable_but_requires_full_area_preview(self):
        from pathadinai.app import DATA
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'archived-sample.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            run = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'ER', 'marker': 'ER',
                'settings': {'scope': 'whole', 'field_unit': 'px', 'field_size': 1000}})
            rid = run['id'];stored = DATA/'ihc'/rid/'run.json'
            record = json.loads(stored.read_text(encoding='utf-8'))
            record['settings']['sampling'] = 'hotspot_1000'
            stored.write_text(json.dumps(record), encoding='utf-8');original = stored.read_bytes()
            archived = self.client.get(f'/api/ihc/runs/{rid}').json()
            self.assertTrue(archived['needs_full_area_preview'])
            self.assertFalse(archived['needs_recount'])
            rejected = self.client.post(f'/api/ihc/runs/{rid}/start', json={}, headers=self.headers)
            self.assertEqual(rejected.status_code, 409)
            self.assertEqual(stored.read_bytes(), original)


if __name__ == '__main__':unittest.main()
