import copy, json, tempfile, unittest, yaml
from pathlib import Path
from pathadinai.he_protocol import defaults, parse_text, templates, validate, ProtocolStore, warnings_for, ResearchProtocol


class Profiles(unittest.TestCase):
    def test_prompts_yaml_and_json(self):
        for p in templates():
            self.assertEqual(p, parse_text(json.dumps(p)))
            self.assertEqual(p, parse_text(yaml.safe_dump(p,allow_unicode=True,sort_keys=False)))
        self.assertEqual(templates()[0]['prompts'],defaults()['prompts'])
        self.assertNotIn('endometri',json.dumps(templates()[1]).lower())
        self.assertIn('properties',ResearchProtocol.model_json_schema())

    def test_immutable_revisions_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=ProtocolStore(tmp)
            p=templates()[0]
            a=lib.freeze(p)
            p['organ']='Lung'
            self.assertTrue(warnings_for(p))
            b=lib.freeze(p)
            self.assertNotEqual(a['hash'],b['hash'])
            self.assertEqual(b['protocol']['version'],'1.0.1')
            self.assertEqual(a,lib.get(a['hash']))
            self.assertEqual(parse_text(json.dumps(b)),b['protocol'])
            f=lib.base/(b['hash']+'.json')
            f.write_text(f.read_text(encoding='utf-8').replace('Lung','Thyroid'),encoding='utf-8')
            with self.assertRaises(ValueError):lib.get(b['hash'])
        for key,value in [('zero_shot',False),('diagnostic_classes',['X','x']),('allowed_metadata',['organ','reference']),('abstention','carcinoma')]:
            with self.assertRaises(ValueError):validate({**p,key:value})
        bad=copy.deepcopy(p)
        bad['image_plan']['grids']['detail']['output_mpp']=[.5,.5]
        with self.assertRaises(ValueError):validate(bad)

    def test_unsafe_yaml(self):
        for value in ('!!python/object/apply:os.system ["echo unsafe"]','id: one\nid: two','a: &k [*k]', '!!set {a: null}'):
            with self.assertRaises(ValueError):parse_text(value)
