"""Offline H&E reader acceptance. All slides and responses here are synthetic."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from pathadinai import he_engine as he, he_imaging as im
from pathadinai.he_protocol import templates
from pathadinai.protocol import canonical, digest
from pathadinai.slide import Slide
from pathadinai.tissue_mask import TissueMask


def response(req, label='class_a'):
    data = req['data']
    if req['stage']==he.IMAGE:
        evidence = [{'claim':'Test claim','field_ids':data['field_ids']}]
    else:
        evidence = [e for row in data['reports'] for e in row['evidence']][:1]
    result = dict(explanation='Test result', uncertainty='Test uncertainty', evidence=evidence)
    if req['stage']==he.IMAGE:
        result.update(observations=['Test input'], provisional_class='class_a',
                      assessed_field_ids=data['field_ids'].copy())
    elif req['stage']==he.MERGE:
        result.update(provisional_class='class_b',considered_report_ids=data['report_ids'].copy())
    else:
        result.update(diagnosis=label,morphological_label='')
    return result


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.folder = self.work/'inputs'
        self.protocol = templates()[1]
        self.protocol['organ']='Adrenal gland'
        self.protocol['material']='PRIVATE MATERIAL'
        self.protocol['allowed_metadata']=['organ']
        self.protocol['image_plan']['grids']['detail']['native_px']=[128,128]
        self.models=[dict(id=k,provider=k,model='test-'+k,max_images=5) for k in ('openai','anthropic','gemini')]
        self.model = self.models[0]
        self.view='detail_only'
        self.requests=[]

    def prepare(self,width=100,height=100):
        image = Image.new('RGB',(width,height),(150,100,150))
        filename = self.work/'PRIVATE_FILENAME.png'
        image.save(filename)
        slide = Slide(filename, [.25,.5])
        mask = TissueMask(Image.new('L',image.size,255),
                          {'reviewed':True,'revision':'mask1','slide_dimensions':list(image.size)})
        self.manifest=im.prepare(slide,mask,self.protocol,self.folder,'PRIVATE_SLIDE_KEY',[self.view],self.models)
        self.ids=self.manifest['views'][self.view]['field_ids']

    def run_read(self, transform=None, run='A', **kwargs):
        def transport(req):
            self.requests.append(req)
            default=response(req)
            reply=transform(req,default) if transform is not None else default
            if isinstance(reply,dict) and 'explanation' in reply:
                return canonical(reply)
            return reply
        return he.execute(self.protocol,self.manifest,self.folder,self.view,self.model,
                          self.work/run,transport=transport,**kwargs)

    def test_custom_profile_and_mandatory_final_request(self):
        self.prepare()
        result=self.run_read()
        self.assertEqual('classified',result['status'],result)
        self.assertEqual('class_a',result['diagnosis'])
        self.assertEqual('pending',result['evidence_status'])
        self.assertEqual('ok',result['technical_status'])
        self.assertEqual(3,result['calls'])
        self.assertEqual([he.IMAGE,he.MERGE,he.FINAL],[r['stage'] for r in self.requests])
        self.assertEqual(self.ids,result['coverage']['confirmed'])
        self.assertEqual(self.ids,result['evidence'][0]['valid_field_ids'])
        for r in self.requests:
            self.assertEqual(self.protocol['prompts'][r['stage']],r['system'])
            text=r['user'].lower()+r['system'].lower()
            for word in ('private','endomet','uterine','ah_ein','case_id','reference','institution'):
                self.assertNotIn(word,text)
            self.assertEqual('Adrenal gland',r['data']['context']['organ'])
            self.assertNotIn('material',r['data']['context'])
            self.assertNotIn('stain',r['data']['context'])
        self.assertEqual(self.ids,self.requests[0]['image_ids'])
        self.assertNotIn('detail_to_architecture',self.requests[0]['data'])
        self.assertNotIn('context_map_ids',self.requests[0]['data'])
        self.assertTrue(result['synthetic'])

    def test_corrupt_checkpoint_never_overwrites_existing_reports(self):
        self.prepare()
        self.assertEqual('classified',self.run_read()['status'])
        folder=self.work/'A'
        prior={k:(folder/k).read_bytes() for k in ('reports.json','result.json','attempts.jsonl')}
        (folder/'state.json').write_text('{','utf-8')
        failed=self.run_read()
        self.assertEqual(failed['status'],'technical_failure')
        self.assertFalse(failed['comparable'])
        for name,data in prior.items():
            self.assertEqual(data,(folder/name).read_bytes())
        self.assertEqual(len(self.requests),3)

    def test_pause_while_building_packet_prevents_dispatch(self):
        self.prepare()
        checked=[]
        original=im.verified_images
        def verify(*a):
            checked.append(True)
            return original(*a)
        with patch.object(im,'verified_images',side_effect=verify):
            result=self.run_read(pause=lambda:bool(checked))
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['calls'],0)
        self.assertEqual(self.requests,[])
        self.assertEqual(self.run_read()['status'],'classified')
        self.assertEqual(set(['i000001','a000002','final']),set(json.loads((self.work/'A'/'reports.json').read_text())))

    def test_classifier_and_evidence_independence(self):
        self.prepare()
        for rejected,code in [('fake','unknown_field'),('other-slide-id','other_slide')]:
            def transform(r,a):
                if r['stage']==he.FINAL:
                    a['evidence'][0]['field_ids']=[self.ids[0],rejected]
                return a
            result=self.run_read(transform,rejected,known_foreign_ids={'other-slide-id'})
            self.assertEqual('class_a',result['diagnosis'])
            self.assertEqual('ok',result['technical_status'])
            self.assertTrue(result['invalid_reference'])
            self.assertEqual('fail',result['evidence_status'])
            self.assertEqual([self.ids[0],rejected],result['evidence'][0]['field_ids'])
            self.assertEqual([self.ids[0]],result['evidence'][0]['valid_field_ids'])
            self.assertEqual(code,result['evidence_errors'][0]['code'])
            self.assertEqual(3,result['calls'])

    def test_selection_missing_link_and_empty_claims(self):
        self.prepare()
        def missing(r,a):
            if r['stage']==he.MERGE:
                a['evidence']=[]
            if r['stage']==he.FINAL:
                a['evidence']=[dict(claim='Text', field_ids=self.ids)]
            return a
        result=self.run_read(missing)
        self.assertEqual('missing_child_citation',result['evidence_errors'][0]['code'])
        self.assertEqual([],result['evidence'][0]['valid_field_ids'])
        self.assertEqual('pending',self.run_read(lambda r,a:{**a,'evidence':[]},'B')['evidence_status'])
        item={'claim':'Text','field_ids':self.ids}
        evidence,errors,ids=he.audit_evidence([item],self.manifest,set(),set())
        self.assertFalse(ids)
        self.assertEqual('field_not_shown',errors[0]['code'])
        foreign='eeeeeeeeeeeeeeee-01234567-000000-000000'
        item['field_ids']=[foreign]
        evidence,errors,ids=he.audit_evidence([item],self.manifest,set(),set(),{'eeeeeeeeeeeeeeee'})
        self.assertEqual('other_slide',errors[0]['code'])
        self.assertEqual([],evidence[0]['valid_field_ids'])
        evidence,errors,ids=he.audit_evidence([item],self.manifest,set(),set())
        self.assertEqual('other_slide_token',errors[0]['code'])

    def test_missing_duplicate_unexpected_assessed_ids_and_missing_children(self):
        self.prepare()
        for bad,reason in [([], 'missing_field_id'),(['fake'],'unexpected_field_id'),
                           (self.ids*2,'duplicate_field_id')]:
            result=self.run_read(lambda r,a:{**a,'assessed_field_ids':bad},reason)
            self.assertEqual('technical_failure',result['status'])
            self.assertEqual(reason,result['reason'])
            self.assertEqual(self.ids,result['coverage']['sent'])
            self.assertEqual([],result['coverage']['confirmed'])
            self.assertEqual(1,result['calls'])
        result=self.run_read(lambda r,a:{**a,'considered_report_ids':[]} if r['stage']==he.MERGE else a,'missing')
        self.assertEqual('missing_child_id',result['reason'])
        self.assertEqual(2,result['calls'])

    def test_abstention_schema_and_invalid_class(self):
        self.prepare()
        result=self.run_read(lambda r,a:response(r,'indeterminate'))
        self.assertEqual('indeterminate',result['status'])
        self.assertEqual('Test uncertainty',result['reason'])
        self.assertEqual(3,result['calls'])
        self.assertEqual('ok',result['technical_status'])
        self.assertIsNone(result['evidence_status'])
        result=self.run_read(lambda r,a:response(r,'unexpected'),'bad')
        self.assertEqual('technical_failure',result['status'])
        self.assertEqual('invalid_label',result['reason'])
        self.assertEqual(3,result['calls'])
        self.protocol['abstention']=None
        self.protocol['class_mode']='open'
        he.validate_output(self.protocol,he.FINAL,dict(diagnosis='A new label',uncertainty='',
            explanation='Ordinary',morphological_label='',evidence=[]),[])
        for value in ('pending',' Classified ', 'technical_failure'):
            with self.assertRaisesRegex(he.ReadError,'invalid_label'):
                he.validate_output(self.protocol,he.FINAL,dict(diagnosis=value,uncertainty='',
                    explanation='Ordinary',morphological_label='',evidence=[]),[])
        with self.assertRaisesRegex(he.ReadError,'abstention_disabled'):
            he.validate_output(self.protocol,he.FINAL,dict(diagnosis='indeterminate',uncertainty='Some',
                explanation='Ordinary',morphological_label='',evidence=[]),[])

    def test_claim_count_rejected_without_truncation(self):
        self.prepare()
        def extra(r,a):
            if r['stage']==he.FINAL:
                a['evidence']*=4
            return a
        result=self.run_read(extra)
        self.assertEqual('too_many_claims',result['reason'])
        self.assertEqual('technical_failure',result['status'])
        record=json.loads((self.work/'A'/'reports.json').read_text())
        self.assertEqual(4,len(record['final']['answer']['evidence']))
        self.assertEqual(3,result['calls'])
        self.assertNotIn('enum',he.schemas(self.protocol)[he.FINAL]['properties']['evidence']['items']['properties']['field_ids']['items'])

    def test_format_only_correction_and_unrecoverable_json(self):
        self.prepare()
        def bad(r,a):
            if r['stage']!=he.FINAL:return a
            a['explanation']='quotes ",}" must stay ,] intact'
            a['evidence'][0]['field_ids']=['made-up']
            return chr(96)*3+'json\n'+canonical(a)[:-1]+',}\n'+chr(96)*3
        result=self.run_read(bad)
        self.assertEqual('fail',result['evidence_status'])
        self.assertEqual('quotes ",}" must stay ,] intact',result['explanation'])
        logs=(self.work/'A'/'attempts.jsonl').read_text().splitlines()
        self.assertTrue(json.loads(logs[-1])['raw'].startswith(chr(96)*3))
        record=json.loads((self.work/'A'/'reports.json').read_text())['final']
        self.assertEqual('made-up',json.loads(record['format_repair']['corrected'])['evidence'][0]['field_ids'][0])
        self.assertEqual('invalid_json',self.run_read(lambda r,a:'{"no":','B')['reason'])
        self.assertEqual('duplicate_json_key',self.run_read(lambda r,a:'{"a":1,"a":2}','C')['reason'])

    def test_transport_composition_common_hashes_and_exact_lengths(self):
        self.models[1]['supports_temperature']=True
        self.models[2].update(seed=918,supports_seed=True)
        self.prepare(width=150)
        for model in self.models:
            self.model=model
            result=self.run_read(run=model['provider'])
            log=json.loads((self.work/model['provider']/'attempts.jsonl').read_text().splitlines()[0])
            first=self.manifest['views'][self.view]['batches'][0]
            self.assertEqual(first['request_bytes'][model['id']],log['body_bytes'])
            self.assertEqual(first['image_hashes'],log['image_hashes'])
            self.assertEqual(first['image_ids'],log['image_ids'])
            self.assertEqual(3,result['calls'])
            self.assertEqual(self.ids,result['evidence'][0]['valid_field_ids'])
            self.assertEqual(0 if model.get('supports_temperature') else he.UNKNOWN,log['parameters']['temperature'])
            self.assertEqual(918 if model['provider']=='gemini' else he.UNKNOWN,log['parameters']['seed'])
            self.assertNotIn('authorization',str(log).lower())
            self.assertIsNone(log['billed_cost'])

    def test_resume_replay_repeat_and_budget(self):
        self.prepare()
        first=self.run_read(pause=lambda:len(self.requests)>=1)
        self.assertEqual('paused',first['status'])
        self.assertEqual(1,first['calls'])
        self.assertEqual('classified',self.run_read()['status'])
        self.assertEqual(3,len(self.requests))
        self.assertEqual(3,self.run_read()['calls'])
        self.assertEqual(3,len(self.requests))
        self.assertEqual(3,self.run_read(run='B')['calls'])
        self.assertEqual(6,len(self.requests))
        self.assertEqual('call_budget_exhausted',self.run_read(run='C',max_calls=2)['reason'])
        self.assertEqual(8,len(self.requests))
        old=self.work/'A'/'result.json'
        saved=old.read_bytes()
        self.protocol['organ']='Edited'
        self.assertEqual('plan_changed',self.run_read()['reason'])
        self.assertEqual(saved,old.read_bytes())

    def test_ambiguous_interruption_no_duplicate_dispatch(self):
        self.prepare()
        def interrupt(r,a):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_read(interrupt)
        self.assertTrue((self.work/'A'/'inflight.json').exists())
        result=self.run_read()
        self.assertEqual('ambiguous_delivery',result['reason'])
        self.assertEqual(self.ids,result['coverage']['attempted'])
        self.assertEqual(self.ids,result['coverage']['delivery_unconfirmed'])
        self.assertEqual([],result['coverage']['sent'])
        self.assertEqual([],result['coverage']['confirmed'])
        self.assertEqual(1,result['calls'])
        row=json.loads((self.work/'A'/'attempts.jsonl').read_text(encoding='utf-8'))
        self.assertEqual('delivery_unknown',row['transport_status'])
        self.assertIsNone(row['billed_cost'])
        self.assertEqual(result,self.run_read())
        self.assertEqual(1,len(self.requests))

    def test_interruption_after_receipt_reuses_outcome(self):
        self.prepare()
        original_log=he._log
        def persist_and_stop(path,entry):
            original_log(path,entry)
            raise KeyboardInterrupt
        with patch.object(he,'_log',side_effect=persist_and_stop):
            with self.assertRaises(KeyboardInterrupt):
                self.run_read()
        self.assertTrue((self.work/'A'/'inflight.json').exists())
        result=self.run_read()
        self.assertEqual('classified',result['status'])
        self.assertEqual(self.ids,result['coverage']['confirmed'])
        self.assertEqual(3,result['calls'])
        self.assertEqual([he.IMAGE,he.MERGE,he.FINAL],[q['stage'] for q in self.requests])
        self.assertFalse((self.work/'A'/'inflight.json').exists())

    def test_retry_limit_and_provider_version(self):
        self.prepare()
        def transient(r,a):
            if len(self.requests)<3:raise TimeoutError
            return {'raw':canonical(a),'usage':{'input_tokens':42},'request_id':'recorded',
                    'resolved_model':'R1' if r['stage']==he.IMAGE else 'R2'}
        result=self.run_read(transient)
        self.assertTrue(result['model_version_changed'])
        self.assertEqual(5,result['calls'])
        self.assertEqual('classified',result['status'])
        result=self.run_read(lambda r,a:{'http_status':429,'raw':'rate limited'},'B')
        self.assertEqual(3,result['calls'])
        self.assertEqual('http_429',result['reason'])
        self.assertEqual([],result['coverage']['sent'])
        self.assertEqual([],result['coverage']['confirmed'])
        self.assertEqual(self.ids,result['coverage']['delivery_unconfirmed'])
        self.assertEqual(1,self.run_read(lambda r,a:{'http_status':401,'raw':'denied'},'C')['calls'])
        def timeout(r,a):
            raise TimeoutError
        result=self.run_read(timeout,'D')
        self.assertEqual(3,result['calls'])
        self.assertEqual([],result['coverage']['sent'])
        receipts=[json.loads(line) for line in (self.work/'D'/'attempts.jsonl').read_text().splitlines()]
        self.assertEqual([0,1,2],[r['retry_index'] for r in receipts])
        self.assertTrue(all(r['transport_status']=='failed' and r['usage'] is None for r in receipts))

    def test_integrity_and_offline_gate(self):
        self.prepare()
        with patch.object(he.httpx,'post',side_effect=AssertionError) as spy:
            result=he.execute(self.protocol,self.manifest,self.folder,self.view,self.model,self.work/'NoNet')
            spy.assert_not_called()
        self.assertEqual('network_not_authorized',result['reason'])
        path=self.folder/(self.ids[0]+'.png')
        path.write_bytes(b'changed')
        self.assertEqual('technical_failure',self.run_read()['status'])
        self.assertEqual(0,len(self.requests))
        self.manifest['views'][self.view]['batches'][0]['image_ids'].append('forbidden')
        self.assertEqual('technical_failure',self.run_read(run='B')['status'])
        self.assertEqual(0,len(self.requests))

    def test_incomplete_provider_envelope_preserves_metadata_without_confirmation(self):
        self.prepare()
        envelope=dict(id='resp-03',model='resolved-v3',status='incomplete',usage={'input_tokens':7})
        fake=he.httpx.Response(200,json=envelope)
        with patch.object(he.httpx,'post',return_value=fake):
            receipt=he._network('openai','https://example.invalid/',{},b'{}')
        result=self.run_read(lambda r,a:receipt)
        self.assertEqual('provider_envelope',result['reason'])
        self.assertEqual([],result['coverage']['sent'])
        log=json.loads((self.work/'A'/'attempts.jsonl').read_text(encoding='utf-8'))
        self.assertEqual('resp-03',log['request_id'])
        self.assertEqual('resolved-v3',log['resolved_model'])
        self.assertEqual(7,log['usage']['input_tokens'])
        self.assertEqual(envelope,json.loads(log['raw']))
        result=self.run_read(lambda r,a:'   ','empty')
        self.assertEqual('missing_provider_text',result['reason'])
        self.assertEqual([],result['coverage']['sent'])
        self.assertEqual(1,result['calls'])

    def test_receipt_and_model_tamper_detection(self):
        self.prepare()
        self.model['model']='different'
        self.assertEqual('model_changed',self.run_read()['reason'])
        self.assertEqual(0,len(self.requests))
        self.model['model']='test-openai'
        self.assertEqual('paused',self.run_read(run='B',pause=lambda:len(self.requests)>0)['status'])
        journal=self.work/'B'/'attempts.jsonl'
        journal.write_text(journal.read_text(encoding='utf-8').replace('Test claim','Changed'),encoding='utf-8')
        self.assertEqual('damaged_attempt_journal',self.run_read(run='B')['reason'])
        self.assertEqual(1,len(self.requests))

    def test_context_and_links_reach_aggregation_only_when_enabled(self):
        self.view='combined'
        plan=self.protocol['image_plan']
        plan['grids']['architecture']={'physical_um':[100,100],'output_mpp':[1,1]}
        plan['views'][self.view]={'grids':['detail','architecture'],'locator':True,
                                'link':'detail_center_in_architecture'}
        self.protocol['inference']['max_batch_fields']=1
        self.prepare()
        result=self.run_read()
        self.assertEqual('classified',result['status'],result)
        leaf=[q for q in self.requests if q['stage']==he.IMAGE]
        for req in leaf:
            self.assertEqual(req['image_ids'][0],self.manifest['slide_token']+'-map')
            self.assertNotIn(req['image_ids'][0],req['data']['field_ids'])
        self.assertTrue(any(r['data']['detail_to_architecture'] for r in leaf))
        merger=next(q for q in self.requests if q['stage']==he.MERGE)
        self.assertEqual(self.manifest['links'],merger['data']['detail_to_architecture'])
        self.assertTrue(all(not q['images'] for q in self.requests if q['stage']!=he.IMAGE))

    def test_spatial_hierarchy_by_fragment(self):
        self.protocol['inference']['aggregation_size']=2
        batches=[{'fragment':frag,'center_um':[x,0.],'field_ids':[str(i)]}
                 for i,(frag,x) in enumerate([(1,0),(2,0),(1,100),(1,1),(1,101),(1,200)])]
        fake={'views':{'v':{'batches':batches}}}
        tree=he.report_plan(self.protocol,fake,'v')
        self.assertEqual(len(tree),he.planned_calls(self.protocol,fake,'v'))
        self.assertEqual(['i000001','i000004'],tree[6]['children'])
        self.assertEqual(['i000003','i000005'],tree[7]['children'])
        self.assertEqual(2,len(tree[-1]['children']))
        self.assertEqual(he.FINAL,tree[-1]['stage'])

    def test_multilevel_all_children_must_be_accounted_for(self):
        self.protocol['inference'].update(max_batch_fields=1,aggregation_size=2)
        self.prepare(400,270)
        result=self.run_read()
        self.assertEqual('classified',result['status'],result)
        self.assertEqual(result['calls'],self.manifest['views'][self.view]['planned_calls'])
        self.assertEqual(self.ids,result['coverage']['confirmed'])
        tree=json.loads((self.work/'A'/'reports.json').read_text())
        child_ids=[c for r in tree.values() for c in r['children']]
        self.assertEqual(sorted(child_ids),sorted(set(tree)-{'final'}))
        self.assertEqual(len(child_ids),len(set(child_ids)))
