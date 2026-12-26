import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image
from test_ihc import fixture
from pathadinai import ihc
from pathadinai.ihc_scoring import PATTERNS, candidate, membrane_pattern


class GenericMarkerTests(unittest.TestCase):
    def test_nuclear_membrane_cytoplasmic_compartments(self):
        for profile in ('nuclear', 'membrane', 'cytoplasmic'):
            with self.subTest(profile=profile):
                im, _ = fixture(membrane=profile!='nuclear')
                f = {'rect': [0, 0, *im.size], 'core': [0, 0, *im.size], 'pixels': list(im.size), 'effective_mpp': [.5, .5]}
                r, nuclei, compartments, stain = ihc.quantify(im, f, Image.new('L', im.size, 255), ihc.Settings(profile=profile))
                self.assertEqual(len(r['cells']), 16)
                self.assertGreater(np.count_nonzero(stain), 0)
                self.assertTrue(np.all((stain == 0) | (stain == compartments)))
                if profile != 'nuclear':self.assertFalse(np.any((nuclei > 0) & (compartments > 0)))
                summary = ihc.aggregate(r['cells'], profile)
                self.assertIsNotNone(summary['stained_area_percent'])
                self.assertNotIn('her2_estimates', summary)

    def test_her2_cutoffs_unknowns_and_no_arithmetic_average(self):
        def score(**patterns):
            rows = {k: 0 for k in PATTERNS};rows.update(patterns)
            return candidate({'counted_cells': sum(rows.values()), 'membrane_patterns': rows})['value']
        self.assertEqual(score(none=90, complete_strong=10), '2+')
        self.assertEqual(score(none=89, complete_strong=11), '3+')
        self.assertEqual(score(none=89, complete_weak_moderate=11), '2+')
        self.assertEqual(score(none=90, incomplete_faint=10), '0')
        self.assertEqual(score(none=89, incomplete_faint=11), '1+')
        self.assertEqual(score(none=99, incomplete_moderate_strong=1), '2+')
        self.assertIsNone(score(none=99, unassessable=1))
        self.assertEqual(membrane_pattern(0, None), 'unassessable')
        self.assertEqual(membrane_pattern(0, False), 'none')
        self.assertIsNone(score())
        self.assertIsNone(candidate({'counted_cells': 10, 'membrane_patterns': {'complete_strong': 10}}, eligible=False)['value'])


class ReviewableIhcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = None
        if 'pathadinai.app' not in sys.modules:
            cls.tmp = tempfile.TemporaryDirectory()
            cls.old = os.environ.get('PATHADINAI_DATA')
            os.environ['PATHADINAI_DATA'] = cls.tmp.name
        from fastapi.testclient import TestClient
        from pathadinai.app import app, TOKEN
        cls.client = TestClient(app);cls.client.__enter__()
        cls.headers = {'x-pathadinai-token': TOKEN}

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        if cls.tmp:
            if cls.old is None:os.environ.pop('PATHADINAI_DATA', None)
            else:os.environ['PATHADINAI_DATA'] = cls.old

    def post(self, url, body):
        r = self.client.post(url, json=body, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_auto_her2_mask_correction_recalculates_and_preserves_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            im, _ = fixture(membrane=True);path = Path(tmp)/'manufactured-dab.png';im.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            self.post(f'/api/slides/{sid}/regions', {'regions': [{'id': 'r', 'name': 'Manufactured ROI', 'kind': 'tumour', 'points': [[0, 0], [384, 0], [384, 256], [0, 256]]}]})
            settings = {'profile': 'membrane', 'scoring': 'her2_breast', 'her2_context_confirmed': True, 'scope': 'tumour', 'field_unit': 'px', 'field_size': 1000}
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'HER2, Любой маркер', 'marker': 'HER2', 'settings': settings})
            rid = r['id'];index = r['completed'][0]
            self.assertEqual(r['her2_estimates']['automatic']['value'], '3+')
            self.assertEqual(r['her2_estimates']['automatic']['coverage'], 'partial')
            self.post(f'/api/ihc/runs/{rid}/start', {})
            for _ in range(100):
                r = self.client.get(f'/api/ihc/runs/{rid}').json()
                if r['status'] != 'running':break
                time.sleep(.02)
            self.assertEqual(r['status'], 'complete')
            self.assertEqual(r['her2_estimates']['automatic']['coverage'], 'complete')
            r = self.post(f'/api/ihc/runs/{rid}/review', {'revision': r['revision'], 'her2_score': '3+', 'note': 'Generated software test only'})
            self.assertFalse(r['review_stale'])
            original = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}/stain-mask.tif').content
            field = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}').json()
            strong = [c for c in field['cells'] if c['intensity'] == 3]
            self.assertEqual(len(strong), 4)
            for c in strong:
                r = self.post(f'/api/ihc/runs/{rid}/fields/{index}/mask-edit', {'revision': r['revision'], 'cell_id': c['id'], 'strokes': [{'mode': 'erase', 'points': [c['centroid']], 'radius_px': 30}]})
            self.assertEqual(r['her2_estimates']['automatic']['value'], '3+')
            self.assertEqual(r['her2_estimates']['after_corrections']['value'], '2+')
            self.assertTrue(r['review_stale'])
            self.assertEqual(self.client.get(f'/api/ihc/runs/{rid}/fields/{index}/stain-mask.tif').content, original)
            reviewed = self.client.get(f'/api/ihc/runs/{rid}/fields/{index}/reviewed-stain-mask.tif').content
            self.assertLess(np.count_nonzero(tifffile.imread(io.BytesIO(reviewed))), np.count_nonzero(tifffile.imread(io.BytesIO(original))))
            r = self.post(f'/api/ihc/runs/{rid}/fields/{index}/correct', {'revision': r['revision'], 'cell_id': strong[0]['id'], 'intensity': 3, 'membrane_complete': True})
            self.assertEqual(r['summary']['membrane_patterns']['complete_strong'], 1)
            r = self.post(f'/api/ihc/runs/{rid}/fields/{index}/mask-edit', {'revision': r['revision'], 'cell_id': strong[0]['id'], 'reset': True})
            self.assertEqual(r['summary']['membrane_patterns']['complete_strong'], 1)
            from pathadinai import ihc_measure
            with patch.object(ihc_measure,'apply_mask_edits',wraps=ihc_measure.apply_mask_edits) as remeasure:
                exported = self.client.get(f'/api/ihc/runs/{rid}/export')
                self.assertEqual(remeasure.call_count,1)
            with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
                self.assertIn(f'field-{index:06d}/reviewed-stain-mask.tif', archive.namelist())
                saved = json.loads(archive.read('run.json'))
                self.assertEqual(saved['automatic_summary']['class_counts'], [4, 4, 4, 4])
                self.assertTrue(saved['history'])
            invalid = self.client.post(f'/api/ihc/runs/{rid}/fields/{index}/mask-edit', headers=self.headers, json={'revision': r['revision'], 'cell_id': strong[0]['id'], 'strokes': [{'mode': 'paint', 'points': [[-1, 0]], 'radius_px': 4}]})
            self.assertEqual(invalid.status_code, 400)
            # Any marker can use a generic compartment, without inheriting HER2 rules.
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'Любой маркер', 'marker': 'Любой маркер', 'custom_profile_confirmed': True, 'settings': {'profile': 'cytoplasmic', 'scope': 'tumour', 'field_unit': 'px', 'field_size': 1000}})
            self.assertIsNone(r['her2_estimates'])
            self.assertEqual(r['summary']['counted_cells'], 16)

    def test_marker_presets_do_not_carry_slide_specific_confirmation(self):
        preset = self.post('/api/ihc/presets', {'marker': 'Свой маркер', 'morphology_units': 'physical', 'settings': {'profile': 'membrane', 'scoring': 'her2_breast', 'her2_context_confirmed': True, 'region_id': 'old-region'}})
        self.assertFalse(preset['settings']['her2_context_confirmed'])
        self.assertIsNone(preset['settings']['region_id'])
        self.assertEqual(preset['morphology_units'], 'physical')
        saved = self.client.get('/api/ihc/presets').json()
        self.assertEqual(saved['свой маркер']['settings']['profile'], 'membrane')

    def test_review_of_partial_result_is_stale_when_more_fields_are_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            im, _ = fixture(membrane=True);path = Path(tmp)/'partial-review.png';im.save(path)
            sid = self.post('/api/slides', {'path': str(path), 'manual_mpp': [.5, .5]})['id']
            self.post(f'/api/slides/{sid}/regions', {'regions': [{'id': 'r', 'name': 'Manufactured ROI', 'kind': 'tumour', 'points': [[0, 0], [384, 0], [384, 256], [0, 256]]}]})
            r = self.post('/api/ihc/preview', {'slide_id': sid, 'markers': 'HER2', 'marker': 'HER2', 'settings': {'profile': 'membrane', 'scoring': 'her2_breast', 'her2_context_confirmed': True, 'field_unit': 'px', 'field_size': 128}})
            rid = r['id'];initial_fields = len(r['completed'])
            r = self.post(f'/api/ihc/runs/{rid}/review', {'revision': r['revision'], 'her2_score': '2+', 'note': 'Partial fixture review'})
            self.assertFalse(r['review_stale'])
            self.post(f'/api/ihc/runs/{rid}/start', {})
            for _ in range(150):
                r = self.client.get(f'/api/ihc/runs/{rid}').json()
                if r['status'] != 'running':break
                time.sleep(.02)
            self.assertEqual(r['status'], 'complete')
            self.assertGreater(len(r['completed']), initial_fields)
            self.assertTrue(r['review_stale'])
            self.assertEqual(r['review']['her2_score'], '2+')


if __name__ == '__main__':unittest.main()
