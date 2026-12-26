"""Exercise actual FastAPI startup in disposable, partially damaged workspaces."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from pathadinai.he_protocol import templates
from pathadinai.he_study import ResearchStore
from pathadinai.sources import source_signature


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'PATHADINAI_DATA':str(self.data)}))
        self.registry = self.data/'slides.json'

    def start(self):
        src = Path(__file__).resolve().parents[1]/'pathadinai'/'app.py'
        spec = spec_from_file_location('pathadinai._recovery_test', src)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        client = self.enterContext(TestClient(module.app))
        client.headers['x-pathadinai-token'] = module.TOKEN
        for url in ('/', '/protocols'):
            self.assertEqual(client.get(url).status_code, 200)
        return client

    def test_bad_slide_list_is_recoverable_without_overwriting_original(self):
        image = self.data/'sample.png'
        Image.new('RGB',(90,75),'pink').save(image)
        for payload in (b'', b'{not_json', b'\xff', b'[]', b'{"a":null}'):
            with self.subTest(payload=payload):
                self.registry.write_bytes(payload)
                client = self.start()
                config = client.get('/api/config').json()
                self.assertEqual(config['slides'], [])
                self.assertIn('slides.json', config['registry_warning'])
                catalog = client.get('/api/he/catalog').json()
                self.assertEqual(catalog['registry_warning'], config['registry_warning'])
                self.assertEqual(catalog['slides'], [])
                self.assertEqual(client.get('/api/local/recent').json()['runs'], [])
                response = client.post('/api/slides',json={'path':str(image)})
                self.assertEqual(response.status_code,409)
                self.assertEqual(response.json()['detail'],config['registry_warning'])
                self.assertEqual(self.registry.read_bytes(),payload)
        self.registry.rename(self.data/'slides.json.bak')
        client = self.start()
        self.assertIsNone(client.get('/api/config').json()['registry_warning'])
        result = client.post('/api/slides',json={'path':str(image)})
        self.assertEqual(result.status_code,200)
        self.assertEqual(client.get('/api/he/catalog').json()['slides'][0]['id'],result.json()['id'])

    def test_readable_registrations_survive_a_corrupt_entry(self):
        image = self.data/'one.png'
        Image.new('RGB',(64,64),'white').save(image)
        sid = 'a'*32
        record = dict(path=str(image),name=image.name,source_signature=source_signature(image))
        raw = json.dumps({sid:record,'b'*32:{'name':123}})
        self.registry.write_text(raw,encoding='utf-8')
        client = self.start()
        self.assertEqual(client.get('/api/config').json()['slides'],[dict(id=sid,name=image.name)])
        self.assertEqual(client.post('/api/slides',json={'path':str(image)}).json()['id'],sid)
        self.assertEqual(self.registry.read_text(encoding='utf-8'),raw)

    def test_damaged_records_are_reported_healthy_study_recovers_and_guard_remains(self):
        store = ResearchStore(self.data)
        profile = store.profiles.freeze(templates()[1])
        def create(n):
            return store.create('Private study',profile['hash'],
                [dict(case_id='c'+str(n),patient_id='p'+str(n),source='private',material='sample')],
                [dict(id='alias',provider='openai',model='unused')],
                dict(primary_view='detail_only',readings=1,strata=[]))

        good, bad_def, bad_progress, partial, missing = [create(n) for n in range(5)]
        for sid in (good,bad_def):
            state = store.state(sid)
            state.update(queue='running',current='work')
            store.commit(sid,state)
        broken = {bad_def:('definition.json',b''), bad_progress:('progress.json',b''),
                  partial:('progress.json',b'{"queue":"running"}'), missing:('definition.json',None)}
        backup = {}
        for sid,(name,payload) in broken.items():
            path = store.folder(sid)/name
            backup[path] = path.read_bytes()
            if payload is None:
                path.unlink()
            else:
                path.write_bytes(payload)
        client = self.start()
        for _ in range(2):
            listing = client.get('/api/he/catalog').json()
            self.assertEqual([s['id'] for s in listing['studies']],[good])
            self.assertCountEqual(listing['unavailable_studies'],
                                  [dict(id=sid,file=name) for sid,(name,_) in broken.items()])
        self.assertEqual(store.state(good)['queue'],'interrupted')
        self.assertIsNone(store.state(good)['current'])
        self.assertEqual(store.state(bad_def)['queue'],'running')
        with self.assertRaisesRegex(ValueError,'overlap'):
            create(10)
        for sid,(name,payload) in broken.items():
            path = store.folder(sid)/name
            self.assertEqual(path.read_bytes() if path.exists() else None,payload)
            path.write_bytes(backup[path])
        restored = client.get('/api/he/catalog').json()
        self.assertEqual(restored['unavailable_studies'],[])
        self.assertEqual(len(restored['studies']),5)
