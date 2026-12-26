"""Model library integration tests using generated graphs and real multipart uploads.

All weights are small test constants, never a downloaded pathology model.
"""
import hashlib
import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from offline_fixtures import fixture_slide
from pathadinai.local_models import Library, register_local_models
from pathadinai.local_jobs import register_local_jobs
from pathadinai.local_runtime import LocalRuntime

ENDPOINT = '/api/local/models'
RECIPE = dict(name='Fixture 20×', format='xyxy', edge=128, mpp=.5, labels=['Other', 'Cell'])


def detector(*, values=(16, 24, 64, 88, .75, 1), yolo=False, external=False, custom=False):
    """Produce a serialized NCHW ONNX detector in memory for form submission."""
    from onnx import TensorProto, helper
    dims = [1, len(values), 1] if yolo else [1, 1, len(values)]
    pixels = helper.make_tensor_value_info('input', TensorProto.FLOAT, [1, 3, 128, 128])
    output = helper.make_tensor_value_info('output', TensorProto.FLOAT, dims)
    box = helper.make_tensor('detection', TensorProto.FLOAT, dims, values)
    if external:
        box.ClearField('float_data')
        box.data_location = TensorProto.EXTERNAL
        box.external_data.add(key='location', value='test-weights.dat')
    node = helper.make_node('Constant', [], ['output'], value=box,
                            domain='unsupported.example' if custom else '')
    model = helper.make_model(helper.make_graph([node], 'fixture', [pixels], [output]),
                              opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
    return model.SerializeToString()


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ('onnx', 'onnxruntime', 'python_multipart')),
                     'Local ONNX and form-upload packages required')
class ModelLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        app = FastAPI()
        self.library = register_local_models(app, self.root)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.weights = detector()

    def upload(self, recipe=RECIPE, weights=None, expected=200, name='fixture.onnx'):
        data = {'recipe': recipe if isinstance(recipe, str) else json.dumps(recipe)}
        files = {'model': (name, self.weights if weights is None else weights, 'application/octet-stream')}
        response = self.client.post(ENDPOINT, data=data, files=files)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def listed(self):
        # Exercise the route independent of GPU discovery on the test machine.
        with patch('pathadinai.local_models.devices', return_value=[dict(id='cpu', name='CPU')]):
            response = self.client.get(ENDPOINT)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['devices'][0]['id'], 'cpu')
        return response.json()['models']

    def test_import_persist_list_and_execute(self):
        self.assertEqual(self.listed(), [])
        entry = self.upload()
        self.assertEqual(entry['sha256'], {'model.onnx':hashlib.sha256(self.weights).hexdigest()})
        self.assertRegex(entry['id'], '^[a-f0-9]{24}$')
        self.assertEqual(self.listed(), [entry])
        # A new library instance must load exactly the same recipe and files.
        folder, saved = Library(self.library.base).resolve(entry['id'])
        self.assertEqual(saved, entry)
        self.assertEqual((folder/'model.onnx').read_bytes(), self.weights)
        model = LocalRuntime(folder, saved, 'cpu')
        self.assertEqual(model.predict(Image.new('RGB', (128, 128))),
                         [dict(x=40., y=56., w=48., h=64., label=1, score=.75)])

    def test_yolo_channels_first(self):
        weights = detector(values=[55, 62, 16, 18, .875, .125], yolo=True)
        record = self.upload(dict(RECIPE, format='yolo'), weights=weights)
        folder, spec = self.library.resolve(record['id'])
        runtime = LocalRuntime(folder, spec, 'cpu')
        self.assertEqual(runtime.predict(Image.new('RGB', (128, 128))),
                         [dict(x=55., y=62., w=16., h=18., label=0, score=.875)])

    def test_import_to_slide_preview_and_review(self):
        slide = fixture_slide()
        register_local_jobs(self.client.app, self.root, lambda sid: slide, self.library.resolve)
        record = self.upload()
        endpoint = '/api/local/jobs'
        response = self.client.post(endpoint, json={
            'slide_id': 'a'*32, 'model_id': record['id'], 'scope': 'preview',
            'device':'cpu', 'center':[1024, 1024]})
        self.assertEqual(response.status_code, 200, response.text)
        path = endpoint+'/'+response.json()['id']
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            job = self.client.get(path).json()
            if job['status'] != 'running':
                break
            time.sleep(.025)
        self.assertEqual(job['status'], 'complete', job)
        self.assertEqual(job['model_id'], record['id'])
        self.assertEqual(job['raw_counts'], [0, 1])
        points = self.client.get(path+'/points', params=dict(x=960,y=960,w=128,h=128)).json()['points']
        self.assertEqual(len(points), 1)
        p = points[0]
        self.assertEqual([p['x'], p['y'], p['score'], p['label']], [1000, 1016, .75, 1])
        result = self.client.post(path+'/review', json={
            'id':p['id'], 'revision':p['revision'], 'label':0, 'excluded':False})
        self.assertEqual(result.json()['counts'], [1, 0])
        report = self.client.get(path+'/export.geojson').json()
        props = report['features'][0]['properties']
        self.assertEqual((props['original_label'], props['reviewed_label']), ('Cell', 'Other'))

    def test_exact_duplicate_is_idempotent_but_distinct_recipe_or_weights_are_retained(self):
        original = self.upload()
        with patch('pathadinai.local_models.validate_file') as validate:
            same = self.upload(dict(reversed(list(RECIPE.items()))), name='another-name.onnx')
            validate.assert_not_called()
        self.assertEqual(original, same)
        self.assertEqual(self.listed(), [original])
        changed_recipe = self.upload(dict(RECIPE, mpp=.25))
        changed_weights = self.upload(weights=detector(values=[10, 10, 40, 40, .9, 0]))
        expected = {entry['id'] for entry in (original, changed_recipe, changed_weights)}
        self.assertEqual(len(expected), 3)
        self.assertEqual({entry['id'] for entry in self.listed()}, expected)
        self.assertEqual(self.library.resolve(original['id'])[1], original)

    def test_invalid_uploads_are_atomic(self):
        valid = self.upload()
        for weights in (b'', b'invalid test data', detector(values=[1, 2, 3]),
                        detector(values=[5, 6, 8, 11, .8, 7])):
            with self.subTest(length=len(weights)):
                self.upload(weights=weights, expected=400)
        self.upload(dict(RECIPE, edge=256), expected=400)  # Recipe valid, input tensor incompatible.
        self.assertEqual(self.listed(), [valid])
        self.assertEqual([p.name for p in self.library.base.iterdir()], [valid['id']])

    def test_non_self_contained_and_custom_ops_are_rejected_before_runtime(self):
        with patch('pathadinai.local_models.LocalRuntime') as runtime:
            for payload, fragment in ((detector(external=True), 'self-contained'),
                                      (detector(custom=True), 'custom operators')):
                response = self.upload(weights=payload, expected=400)
                self.assertIn(fragment, response['detail'])
            runtime.assert_not_called()
        self.assertEqual(self.listed(), [])

    def test_missing_files_and_incomplete_softctm_pair(self):
        r = self.client.post(ENDPOINT, data={'recipe': json.dumps(RECIPE)})
        self.assertEqual(r.status_code, 422)
        self.upload({'format':'softctm'}, expected=400)
        # Two arbitrary valid graphs are not the supported pretrained pair.
        pair = {'model':('cell_detection_20x.onnx', self.weights),
                'tissue':('tissue_sgm.onnx', self.weights)}
        with patch('pathadinai.local_models.LocalRuntime') as runtime:
            response = self.client.post(ENDPOINT, data={'recipe':'{"format":"softctm"}'}, files=pair)
            self.assertEqual(response.status_code, 400)
            self.assertIn('SoftCTM', response.json()['detail'])
            runtime.assert_not_called()
        self.assertEqual(self.listed(), [])

    def test_invalid_settings_and_unknown_format(self):
        for text in ('[', '[]', 'null', ' '*16385):
            with self.subTest(text=text[:12]):
                self.upload(text, expected=400)
        for settings in ({'format':'other'}, {'edge':127}, {'edge':2049}, {'edge':'128'},
                         {'name':'  '}, {'labels':[]}, {'labels':['  ']}, {'labels':['A',' a ']},
                         {'labels':['=formula']}, {'labels':['x'*65]}, {'mpp':0}, {'mpp':26},
                         {'std':[1, 0, 1]}, {'scale':0}, {'mean':[1,2]}, {'unexpected':True}):
            with self.subTest(settings=settings):
                self.upload({**RECIPE, **settings}, expected=422)
        self.assertEqual(self.listed(), [])

    def test_model_bytes_checked_before_reuse(self):
        item = self.upload()
        path = self.library.base/item['id']/'model.onnx'
        path.write_bytes(detector(values=[10,20,30,40,.75,1]))
        with self.assertRaises(ValueError):
            self.library.resolve(item['id'])
        self.assertEqual(self.upload(), item)
        self.assertEqual(path.read_bytes(), self.weights)

    def test_reimport_recovers_corrupt_or_missing_manifest_and_weights(self):
        item = self.upload()
        folder, _ = self.library.resolve(item['id'])
        for i, damage in enumerate(('corrupt manifest', 'missing manifest', 'missing weights'), 1):
            with self.subTest(damage=damage):
                if damage == 'corrupt manifest':
                    (folder/'manifest.json').write_text('[]', encoding='utf-8')
                elif damage == 'missing manifest':
                    (folder/'manifest.json').unlink()
                else:
                    (folder/'model.onnx').unlink()
                self.assertEqual(self.listed(), [])
                self.assertEqual(self.upload(), item)
                self.assertEqual(self.listed(), [item])
                self.assertEqual(self.library.resolve(item['id'])[1], item)
                self.assertEqual((folder/'model.onnx').read_bytes(), self.weights)
                self.assertEqual(len(list(self.library.base.glob('damaged-*'))), i)

    def test_failed_reimport_preserves_current_folder(self):
        item = self.upload()
        folder, _ = self.library.resolve(item['id'])
        (folder/'model.onnx').write_bytes(b'damaged fixture')
        with patch('pathadinai.local_models.LocalRuntime', side_effect=ValueError('load failed')):
            self.upload(expected=400)
        self.assertEqual((folder/'model.onnx').read_bytes(), b'damaged fixture')
        self.assertEqual(list(self.library.base.iterdir()), [folder])
        self.assertEqual(self.upload(), item)

    def test_manifest_changes_and_missing_files_are_rejected(self):
        item = self.upload()
        folder, metadata = self.library.resolve(item['id'])
        path = folder/'manifest.json'
        path.write_text(json.dumps({**metadata, 'mpp':.25}), encoding='utf-8')
        with self.assertRaises(ValueError):
            self.library.resolve(item['id'])
        self.assertEqual(self.listed(), [])
        path.write_text(json.dumps(metadata), encoding='utf-8')
        (folder/'model.onnx').unlink()
        with self.assertRaises(ValueError):
            self.library.resolve(item['id'])
        self.assertEqual(self.listed(), [])

    def test_one_corrupt_entry_does_not_hide_the_rest_of_the_library(self):
        valid = self.upload()
        damaged = self.library.base/('a'*24)
        damaged.mkdir()
        for value in ('{', '[]', 'null', '{}'):
            with self.subTest(manifest=value):
                (damaged/'manifest.json').write_text(value, encoding='utf-8')
                self.assertEqual(self.listed(), [valid])
        for key in ('unknown', 'b'*24, 'A'*24, ' '):
            with self.assertRaises(ValueError):
                self.library.resolve(key)


if __name__ == '__main__':
    unittest.main()
