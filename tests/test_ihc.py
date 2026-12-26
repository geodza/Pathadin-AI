import io
import json
import math
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from skimage.color import hed2rgb

from pathadinai import ihc
from offline_fixtures import fixture_slide
from pathadinai.ihc_api import combine
from pathadinai.slide import Slide


def fixture(membrane=False):
    """16 spatially separated known objects: four cells in each intensity tier."""
    height, width = 256, 384
    stains = np.zeros((height, width, 3), dtype=float)
    yy, xx = np.ogrid[:height, :width]
    expected = []
    for row, y in enumerate((40, 96, 160, 216)):
        for col, x in enumerate((48, 128, 224, 336)):
            radius = (xx-x)**2+(yy-y)**2
            nucleus = radius <= 7**2
            stains[nucleus, 0] = .65
            strength = (0., .17, .36, .80)[col]
            if membrane:
                stains[(radius >= 9**2) & (radius <= 14**2), 2] = strength
            else:
                stains[nucleus, 2] = strength
            expected.append((x+.5, y+.5, col))
    pixels = np.clip(hed2rgb(stains / math.log(1e6))*255, 0, 255).astype('uint8')
    return Image.fromarray(pixels), expected


class IHCCoreTests(unittest.TestCase):
    def test_comma_panel_deduplicates_and_requires_unknown_profile(self):
        self.assertEqual([r['name'] for r in ihc.markers('ER, PR, HER2, er, Новый маркер')], ['ER', 'PR', 'HER2', 'Новый маркер'])
        self.assertIsNone(ihc.markers('CD3')[0]['suggested_profile'])
        self.assertEqual(ihc.markers('HER-2')[0]['suggested_profile'], 'membrane')

    def test_real_instance_masks_match_known_cells_and_intensities(self):
        image, expected = fixture()
        field = {'rect': [0, 0, *image.size], 'core': [0, 0, *image.size], 'pixels': list(image.size), 'effective_mpp': [.5, .5]}
        result, labels, compartments, stain = ihc.quantify(image, field, Image.new('L', image.size, 255), ihc.Settings())
        self.assertEqual(len(result['cells']), 16)
        self.assertEqual(ihc.aggregate(result['cells'], 'nuclear')['class_counts'], [4, 4, 4, 4])
        for x, y, cls in expected:
            cell = min(result['cells'], key=lambda c: math.dist(c['centroid'], [x, y]))
            self.assertLess(math.dist(cell['centroid'], [x, y]), 1)
            self.assertEqual(cell['intensity'], cls)
            self.assertEqual(labels[int(y), int(x)], cell['id'])
        self.assertTrue(np.array_equal(compartments, labels))
        self.assertTrue(np.all((stain == 0) | (stain == compartments)))

    def test_pooled_result_uses_cells_not_mean_of_field_percentages(self):
        def cell(cls):
            return {'intensity': cls, 'mean_dab_od': .2, 'excluded': False}
        a = ihc.aggregate([cell(3)]*10, 'nuclear')
        b = ihc.aggregate([cell(0)]*90, 'nuclear')
        result = combine([a, b], 'nuclear')
        self.assertEqual(result['pooled_positive_percent'], 10)
        self.assertEqual(result['mean_intensity_positive'], 3)
        self.assertEqual(result['h_score'], 30)
        self.assertEqual(combine([], 'nuclear')['pooled_positive_percent'], None)

    def test_calibration_and_subdivision_do_not_invent_resolution(self):
        slide = fixture_slide()
        slide.objective = '40'
        g = ihc.geometry(slide, ihc.Settings(resolution='magnification', magnification=10, field_size=2000))
        self.assertEqual(g['effective_mpp'], [2., 2.])
        g = ihc.geometry(slide, ihc.Settings(resolution='mpp', target_mpp=.1, field_size=2000))
        self.assertEqual(g['effective_mpp'], [.5, .5])
        self.assertTrue(g['subdivided'])
        slide.pixel_only = True
        with self.assertRaisesRegex(ValueError, 'calibration'):
            ihc.geometry(slide, ihc.Settings())
        self.assertIsNone(ihc.geometry(slide, ihc.Settings(field_unit='px'))['effective_mpp'])

    def test_tiled_halos_count_boundary_nuclei_once_and_exclude_artifact(self):
        image, expected = fixture()
        settings = ihc.Settings(scope='tumour', field_unit='px', field_size=128)
        regions = [{'id': 'tumour', 'kind': 'tumour', 'points': [[0, 0], [384, 0], [384, 256], [0, 256]]},
                   {'id': 'artifact', 'kind': 'artifact', 'points': [[320, 200], [352, 200], [352, 232], [320, 232]]}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'image.png';image.save(path)
            slide = Slide(str(path), [.5, .5])
            plan = ihc.plan(slide, settings, regions, None)
            from pathadinai.fields import render
            cells = []
            for field in plan['fields']:
                gate = ihc.gate_for_field(field, slide.dimensions, regions, settings, None)
                result, *_ = ihc.quantify(render(slide, field['rect'], field['pixels']), field, gate, settings)
                cells.extend(result['cells'])
            self.assertEqual(len(cells), 15)
            self.assertEqual(len({tuple(c['centroid']) for c in cells}), 15)
            self.assertEqual(sum(abs(c['centroid'][0]-128.5)<1 for c in cells), 4)

    def test_membrane_measurements_are_not_a_clinical_score(self):
        image, _ = fixture(membrane=True)
        field = {'rect': [0, 0, *image.size], 'core': [0, 0, *image.size], 'pixels': list(image.size), 'effective_mpp': [.5, .5]}
        result, labels, rings, stain = ihc.quantify(image, field, Image.new('L', image.size, 255), ihc.Settings(profile='her2'))
        summary = ihc.aggregate(result['cells'], 'her2')
        self.assertEqual(len(result['cells']), 16)
        self.assertGreater(rings.max(), 0)
        self.assertFalse(np.any((labels > 0) & (rings > 0)))
        self.assertIsNone(summary['her2_score'])
        self.assertIsNone(summary['h_score'])
        self.assertIsNone(summary['mean_intensity_positive'])
        self.assertEqual(summary['class_counts'][0], 4)
        self.assertGreater(summary['class_counts'][3], 0)


class IHCApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_data = None
        if 'pathadinai.app' not in sys.modules:
            cls.temporary_data = tempfile.TemporaryDirectory()
            cls.previous_data = os.environ.get('PATHADINAI_DATA')
            os.environ['PATHADINAI_DATA'] = cls.temporary_data.name
        from fastapi.testclient import TestClient
        from pathadinai.app import app, TOKEN
        cls.client = TestClient(app);cls.client.__enter__()
        cls.headers = {'x-pathadinai-token': TOKEN}

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        if cls.temporary_data:
            # The imported app is shared with other test classes. Its temporary
            # data directory lives until interpreter cleanup, not just this class.
            if cls.previous_data is None:os.environ.pop('PATHADINAI_DATA', None)
            else:os.environ['PATHADINAI_DATA'] = cls.previous_data

    def post(self, path, data):
        r = self.client.post(path, json=data, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_marker_optional_generic_measurements(self):
        with tempfile.TemporaryDirectory() as tmp:
            image,_ = fixture()
            path = Path(tmp)/'generic.png'
            image.save(path)
            sid = self.post('/api/slides', {'path':str(path),'manual_mpp':[.5,.5]})['id']
            settings = dict(scope='whole',field_unit='px',field_size=128,organ='Breast')
            for profile in ('nuclear','membrane','cytoplasmic'):
                data = dict(slide_id=sid,settings=dict(settings,profile=profile,workflow_mode='automatic'))
                run = self.post('/api/ihc/preview',data)
                self.assertEqual((run['marker'],run['panel']),('',[]))
                self.assertEqual(run['settings']['scoring'],'generic')
                self.assertEqual(run['settings']['profile'],profile)
            data['settings'].update(scoring='her2_breast',profile='membrane',workflow_mode='manual')
            self.assertEqual(self.client.post('/api/ihc/preview',json=data,headers=self.headers).status_code,400)

    def test_preview_resume_correction_and_portable_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = fixture();path = Path(tmp)/'ihc-fixture.png';image.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            region = {'id': 'roi', 'name': 'Counted region', 'kind': 'tumour', 'points': [[0, 0], [384, 0], [384, 256], [0, 256]]}
            self.post(f'/api/slides/{sid}/regions', {'regions': [region], 'reference_diagnosis': 'PRIVATE REFERENCE MUST NOT LEAK'})
            body = {'slide_id': sid, 'markers': 'ER, PR, HER2', 'marker': 'ER', 'settings': {'scope': 'tumour', 'field_unit': 'px', 'field_size': 128}}
            missing_mask = dict(body, settings={'scope': 'tissue', 'field_unit': 'px'})
            self.assertEqual(self.client.post('/api/ihc/preview', json=missing_mask, headers=self.headers).status_code, 400)
            run = self.post('/api/ihc/preview', body)
            self.assertEqual(run['slide']['name'], 'ihc-fixture.png')
            self.assertEqual(len(run['completed']), 1)
            rid = run['id']
            response = self.client.get(f'/api/ihc/runs/{rid}/fields/{run["completed"][0]}/instances.tif')
            self.assertEqual(response.status_code, 200)
            original_quantify = ihc.quantify
            calls = []
            def fail_second(*args):
                calls.append(1)
                if len(calls) == 2:raise ValueError('Test interruption')
                return original_quantify(*args)
            with patch('pathadinai.ihc_api.ihc.quantify', side_effect=fail_second):
                self.post(f'/api/ihc/runs/{rid}/start', {})
                for _ in range(150):
                    interrupted = self.client.get(f'/api/ihc/runs/{rid}').json()
                    if interrupted['status'] != 'running':break
                    time.sleep(.04)
                self.assertEqual(interrupted['status'], 'partial')
                self.assertEqual(len(interrupted['completed']), 2)
            self.post(f'/api/ihc/runs/{rid}/start', {})
            for _ in range(150):
                run = self.client.get(f'/api/ihc/runs/{rid}').json()
                if run['status'] != 'running':break
                time.sleep(.04)
            self.assertEqual(run['status'], 'complete', run)
            self.assertEqual(run['summary']['counted_cells'], 16)
            self.assertEqual(run['summary']['pooled_positive_percent'], 75)
            index = run['completed'][0]
            result = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}').json()
            cell = result['cells'][0]
            corrected = self.post(f'/api/ihc/runs/{rid}/fields/{index}/correct', {'revision': 0, 'cell_id': cell['id'], 'intensity': 0, 'excluded': True, 'note': 'lymphocyte'})
            self.assertEqual(corrected['summary']['counted_cells'], 15)
            self.assertEqual(corrected['summary']['excluded_cells'], 1)
            self.assertEqual(self.client.post(f'/api/ihc/runs/{rid}/review', json={'revision': 0}, headers=self.headers).status_code, 409)
            data = self.client.get(f'/api/ihc/runs/{rid}/export')
            self.assertEqual(data.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(data.content)) as z:
                self.assertIsNone(z.testzip())
                saved = json.loads(z.read('run.json'))
                self.assertNotIn('PRIVATE REFERENCE', json.dumps(saved))
                self.assertEqual(saved['summary']['counted_cells'], 15)
                self.assertIn(f'field-{index:06d}/cells.geojson', z.namelist())
                self.assertIn('cells.csv', z.namelist())
                original = json.loads(z.read(f'field-{index:06d}/result.json'))
                self.assertNotIn('excluded', original['cells'][0])
                import tifffile
                original_mask = tifffile.imread(io.BytesIO(z.read(f'field-{index:06d}/instances.tif')))
                counted_mask = tifffile.imread(io.BytesIO(z.read(f'field-{index:06d}/counted-instances.tif')))
                self.assertTrue(np.any(original_mask == cell['id']))
                self.assertFalse(np.any(counted_mask == cell['id']))
            self.post(f'/api/ihc/runs/{rid}/start', {})
            self.assertEqual(self.client.get(f'/api/ihc/runs/{rid}').json()['summary']['counted_cells'], 15)
            body.update(marker='HER2')
            self.assertEqual(self.client.post('/api/ihc/preview', json=body, headers=self.headers).status_code, 400)
            body.update(markers='CD3', marker='CD3')
            self.assertEqual(self.client.post('/api/ihc/preview', json=body, headers=self.headers).status_code, 400)


if __name__ == '__main__':
    unittest.main()
