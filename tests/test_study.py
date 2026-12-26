import asyncio
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pathadinai import adapters
from offline_fixtures import fixture_slide
from pathadinai.slide import Slide
from pathadinai.study import StudyStore, grid_candidates, active, frozen_manifest
from pathadinai.study_protocol import Annotation, Prediction, validate_prediction, annotation_summary
from pathadinai.study_stats import evaluate, cluster_ci
from pathadinai.study_api import install
from pathadinai.protocol import digest


class StudyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        path=self.root/'private-patient-filename.png';Image.new('RGB',(900,700),(190,150,100)).save(path)
        self.slide=Slide(str(path),manual_mpp=(.25,.5));self.store=StudyStore(self.root/'studies')
        self.cfg=dict(name='Test study',units='px',width=100,height=100,output_edge=0,seed=37,patient_marker_cap=8,
            eligibility='Reviewed invasive tumour only',exclusions='Blurred, folded or insufficient fields',primary_endpoint='Absolute percentage point error')
        self.regions=dict(revision='region-1',regions=[dict(id='eligible',kind='tumour',name='PRIVATE DIAGNOSIS',points=[[20,20],[860,20],[860,660],[20,660]]),
            dict(id='excluded',kind='exclusion',name='Fold',points=[[300,200],[500,200],[500,450],[300,450]])])
        self.body=dict(slide_id='slide1',patient_id='PATIENT-SECRET',case_id='CASE-SECRET',marker='ER',organ='',stratum='REFERENCE-SECRET',region_ids=['eligible'],count=2,eligibility_confirmed=True)
        self.s=self.store.create(self.cfg)
        self.s=self.store.add_source(self.s['id'],self.slide,self.body,self.regions)

    def tearDown(self):self.tmp.cleanup()

    def freeze(self,repeats=1):
        self.s=self.store.freeze(self.s['id'],dict(models=[dict(provider='openai',model='test-model')],repeats=repeats,max_output_tokens=1000,confirmed=True));return self.s

    def annotation(self,locked=True,labels=('negative','weak')):
        return Annotation(locked=locked,complete_count=True,points=[dict(x=10+i*10,y=10,label=l) for i,l in enumerate(labels)]).model_dump()

    def reference(self,disagree=False):
        readers=[self.store.add_reader(self.s['id'],'Reader '+str(i),'reference') for i in range(2)]
        for i,r in enumerate(readers):
            for f in active(self.s):self.store.annotate(self.s['id'],r['key'],f['id'],self.annotation(labels=('negative','strong') if disagree and i else ('negative','weak')))
        return readers

    def test_random_grid_is_reproducible_full_inside_exclusions_and_nonoverlapping(self):
        a=self.s['sources'][0].copy();a['cursor']=0
        x=list(grid_candidates(a,self.cfg));y=list(grid_candidates(a,self.cfg));self.assertEqual(x,y)
        self.assertGreater(len(x),5)
        for _,(px,py,w,h) in x:
            self.assertGreaterEqual(px,20);self.assertGreaterEqual(py,20);self.assertLessEqual(px+w,860);self.assertLessEqual(py+h,660)
            self.assertFalse(px<500 and px+w>300 and py<450 and py+h>200)
        for f in self.s['fields']:self.assertEqual(self.store.image(self.s,f['id'])[:8],b'\x89PNG\r\n\x1a\n')
        self.assertEqual(self.s['fields'][0]['physical_um'],[25,50])

    def test_sampling_repeat_new_study_matches_seed_and_replacement_advances(self):
        other=self.store.create(self.cfg);other=self.store.add_source(other['id'],self.slide,self.body,self.regions)
        self.assertEqual([f['rect'] for f in other['fields']],[f['rect'] for f in self.s['fields']])
        fid=self.s['fields'][0]['id'];s=self.store.exclude(self.s['id'],fid,'Fold prespecified exclusion',self.slide)
        self.assertTrue(s['fields'][0]['excluded']);self.assertEqual(len(active(s)),2)
        self.assertEqual(s['fields'][-1]['replaces'],fid)
        self.assertNotIn(s['fields'][-1]['rect'],[f['rect'] for f in s['fields'][:-1]])

    def test_one_exact_field_fits_small_eligible_rectangle(self):
        s=self.store.create(self.cfg)
        regions=dict(revision='one-field',regions=[dict(id='eligible',kind='tumour',points=[[20,30],[120,30],[120,130],[20,130]])])
        s=self.store.add_source(s['id'],self.slide,{**self.body,'count':1},regions)
        self.assertEqual(s['fields'][0]['rect'],[20,30,100,100])

    def test_quota_duplicate_source_and_patient_partition(self):
        with self.assertRaisesRegex(ValueError,'already sampled'):self.store.add_source(self.s['id'],self.slide,self.body,self.regions)
        with self.assertRaisesRegex(ValueError,'quota'):self.store.add_source(self.s['id'],self.slide,{**self.body,'slide_id':'slide2','count':7},self.regions)
        test=self.store.create({**self.cfg,'dataset_role':'test'})
        with self.assertRaisesRegex(ValueError,'partition'):self.store.add_source(test['id'],self.slide,self.body,self.regions)

    def test_calibrated_fields_and_output_scale(self):
        s=self.store.create({**self.cfg,'units':'um','width':100,'height':100,'output_edge':512})
        whole=dict(revision='whole',regions=[dict(id='eligible',kind='tumour',points=[[0,0],[900,0],[900,700],[0,700]])])
        s=self.store.add_source(s['id'],self.slide,{**self.body,'count':1},whole)
        self.assertEqual(s['fields'][0]['rect'][2:],[400,200]);self.assertEqual(s['fields'][0]['pixels'],[400,200])
        self.assertEqual(s['fields'][0]['output_mpp'],[.25,.5])
        uncal=Slide(str(self.root/'private-patient-filename.png'))
        with self.assertRaisesRegex(ValueError,'Calibrated'):self.store.add_source(s['id'],uncal,{**self.body,'slide_id':'uncal'},self.regions)

    def test_freeze_checksum_and_exclusion_guard(self):
        self.freeze();self.assertEqual(digest(frozen_manifest(self.s)),self.s['fingerprint'])
        with self.assertRaisesRegex(ValueError,'frozen'):self.store.add_source(self.s['id'],self.slide,self.body,self.regions)
        with self.assertRaisesRegex(ValueError,'before freezing'):self.store.exclude(self.s['id'],self.s['fields'][0]['id'],'new reason')
        p=self.store.folder(self.s['id'])/'images'/(self.s['fields'][0]['id']+'.png');p.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'checksum'):self.store.image(self.s,self.s['fields'][0]['id'])

    def test_manual_negative_denominator_and_no_autodetection(self):
        a=self.annotation(labels=('negative','negative','weak','strong','exclude'))
        result=annotation_summary(a,self.s['fields'][0]);self.assertEqual(result['total'],4)
        self.assertEqual(result['negative'],2);self.assertEqual(result['positive_percent'],50);self.assertEqual(result['mean_positive_intensity'],2)
        a['complete_count']=False
        with self.assertRaisesRegex(ValueError,'ALL|all'):annotation_summary(a,self.s['fields'][0])
        a['complete_count']=True;a['points'][0]['x']=100
        with self.assertRaisesRegex(ValueError,'outside'):annotation_summary(a,self.s['fields'][0])

    def test_reader_blinding_revision_lock_and_reference_gate(self):
        self.freeze();r=self.store.add_reader(self.s['id'],'A','reference');f=active(self.s)[0]
        view=self.store.reader_view(self.store.load(self.s['id']),r);text=json.dumps(view)
        for secret in ('PATIENT-SECRET','CASE-SECRET','REFERENCE-SECRET','PRIVATE DIAGNOSIS','private-patient-filename','rect','calls'):
            self.assertNotIn(secret,text)
        first=self.store.annotate(self.s['id'],r['key'],f['id'],self.annotation(False));self.assertEqual(first['revision'],1)
        with self.assertRaisesRegex(ValueError,'changed elsewhere'):self.store.annotate(self.s['id'],r['key'],f['id'],self.annotation())
        a=self.annotation();a['revision']=1;self.store.annotate(self.s['id'],r['key'],f['id'],a)
        with self.assertRaisesRegex(ValueError,'locked'):self.store.annotate(self.s['id'],r['key'],f['id'],a)
        with self.assertRaisesRegex(ValueError,'two'):self.store.lock_reference(self.s['id'])
        with self.assertRaisesRegex(ValueError,'Lock'):evaluate(self.store.load(self.s['id']))

    def test_disagreement_requires_adjudication_then_reference_immutable(self):
        self.freeze();self.reference(True)
        with self.assertRaisesRegex(ValueError,'adjudication'):self.store.lock_reference(self.s['id'])
        r=self.store.add_reader(self.s['id'],'C','adjudicator');view=self.store.reader_view(self.store.load(self.s['id']),r)
        self.assertEqual(len(view['independent_readings']),2);self.assertNotIn('calls',view)
        for f in active(self.s):
            a=self.annotation();a['note']='Recounted both positive and negative nuclei';self.store.annotate(self.s['id'],r['key'],f['id'],a)
        s=self.store.lock_reference(self.s['id']);self.assertTrue(s['reference_locked'])
        with self.assertRaisesRegex(ValueError,'locked'):self.store.annotate(self.s['id'],r['key'],active(self.s)[0]['id'],self.annotation())

    def test_import_wrong_reader_and_transactional_validation(self):
        self.freeze();r=self.store.add_reader(self.s['id'],'A','reference')
        p=dict(fingerprint=self.s['fingerprint'],reader_id=r['id'],annotations={active(self.s)[0]['id']:self.annotation(),'wrong':self.annotation()})
        with self.assertRaisesRegex(ValueError,'assigned'):self.store.import_readings(self.s['id'],r['key'],p)
        self.assertEqual(self.store.load(self.s['id'])['annotations'][r['id']],{})
        p['annotations'].pop('wrong');self.store.import_readings(self.s['id'],r['key'],p);self.store.import_readings(self.s['id'],r['key'],p)
        self.assertEqual(len(self.store.load(self.s['id'])['annotations'][r['id']]),1)

    def test_bad_reader_return_preserves_prior_state(self):
        self.freeze()
        r=self.store.add_reader(self.s['id'],'A','reference')
        packet=dict(fingerprint=self.s['fingerprint'],reader_id=r['id'],
                    annotations={active(self.s)[0]['id']:None})
        for key in (None,'not-ascii-ä',r['key']):
            with self.assertRaises(ValueError):
                self.store.import_readings(self.s['id'],key,packet)
        self.assertEqual(self.store.load(self.s['id'])['annotations'][r['id']],{})

    def test_empty_manual_export_retains_valid_empty_collection(self):
        from pathadinai.study_api import write_manual_cells
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as archive:
            write_manual_cells(archive,dict(fields=[],annotations={}),{})
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(archive.read('manual-cells.csv').decode('utf-8-sig'),'')
            self.assertEqual(json.loads(archive.read('manual-cells.geojson'))['features'],[])

    def test_partial_offline_return_does_not_invalidate_later_final_reading(self):
        self.freeze();r=self.store.add_reader(self.s['id'],'A','reference');fid=active(self.s)[0]['id']
        p=dict(fingerprint=self.s['fingerprint'],reader_id=r['id'],annotations={fid:self.annotation(False)})
        self.store.import_readings(self.s['id'],r['key'],p)
        self.assertNotIn(fid,self.store.load(self.s['id'])['annotations'][r['id']])
        p['annotations'][fid]['locked']=True
        self.store.import_readings(self.s['id'],r['key'],p)
        self.assertTrue(self.store.load(self.s['id'])['annotations'][r['id']][fid]['locked'])

    async def test_generic_and_mixed_studies_freeze_distinct_prompts_and_compare_percentages(self):
        from pathadinai.study_api import Sample
        from pathadinai.study_protocol import GENERIC_SYSTEM, SYSTEM
        body = {k:v for k,v in self.body.items() if k!='marker'}
        body.update(slide_id='anonymous',patient_id='private-id',count=1)
        generic = Sample.model_validate(body).model_dump()
        self.assertEqual(generic['marker'],'Generic')
        for mixed in (False,True):
            with self.subTest(mixed=mixed):
                sid = self.store.create(dict(self.cfg,instructions='Count all eligible nuclei.'))['id']
                self.s = self.store.add_source(sid,self.slide,generic,self.regions)
                if mixed:
                    self.s = self.store.add_source(sid,self.slide,self.body,self.regions)
                self.freeze()
                if not mixed:
                    self.assertEqual(self.s['protocol_snapshot']['system'],GENERIC_SYSTEM)
                self.assertEqual(self.s['protocol_snapshot']['her2_rubric'],'')
                self.reference()
                self.store.lock_reference(sid)
                prompts = {}
                async def caller(provider,model,system,user,images,max_tokens,cancelled,**kw):
                    kw['on_attempt']()
                    task=json.loads(user)
                    prompts[task['marker']]=system
                    self.assertNotIn('private-id',user)
                    self.assertIsNone(task['her2_rubric'])
                    self.assertEqual(task['instructions'],'Count all eligible nuclei.')
                    intensity=2 if task['marker']=='ER' else None
                    return dict(raw=json.dumps(dict(status='assessed',positive_percent=60,
                        mean_positive_intensity=intensity,her2_category=None,membrane_pattern='',
                        explanation='Visible staining',limitations=[])))
                with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):
                    self.store.begin(sid,10)
                await self.store.run(sid,1,caller)
                self.assertEqual(prompts['Generic'],GENERIC_SYSTEM)
                if mixed:
                    self.assertEqual(prompts['ER'],SYSTEM)
                rows = evaluate(self.store.load(sid))['summary']
                group = next(r for r in rows if r['marker']=='Generic')
                self.assertEqual(group['mae_pp'],10)
                self.assertEqual(group['intensity_valid_pairs'],0)

    async def test_independent_model_repeats_no_labels_no_synthesis_preserves_bad_response(self):
        self.freeze(2);seen=[]
        async def caller(provider,model,system,user,images,max_tokens,cancelled,**kw):
            kw['on_attempt']();seen.append((system,json.loads(user),images[0][1]))
            if len(seen)==1:return {'raw':'broken JSON','usage':{},'latency_s':.1}
            return dict(raw=json.dumps(dict(status='assessed',positive_percent=60,mean_positive_intensity=2,her2_category=None,membrane_pattern='',explanation='Visible nuclear staining',limitations=[])),usage={'input_tokens':20,'output_tokens':20},latency_s=.1,resolved_model='resolved-test')
        with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):self.store.begin(self.s['id'],10)
        await self.store.run(self.s['id'],2,caller)
        self.assertEqual(len(seen),4)
        for system,task,pixels in seen:
            self.assertEqual(task['stage'],'ihc_study');self.assertNotIn('PATIENT-SECRET',json.dumps(task));self.assertNotIn('REFERENCE-SECRET',json.dumps(task))
        self.assertEqual(len({(json.dumps(t,sort_keys=True),p) for _,t,p in seen}),1)  # same size + fixture pixels, no repeat label
        s=self.store.load(self.s['id']);self.assertEqual(sum(c['status']=='failed' for c in s['calls'].values()),1)
        self.assertEqual(sum(c['attempts'] for c in s['calls'].values()),4)
        self.reference();s=self.store.lock_reference(self.s['id']);stats=evaluate(s)
        self.assertEqual(sum(r['failed'] for r in stats['summary']),1)
        self.assertTrue(any(r.get('mae_pp')==10 for r in stats['summary']))
        with self.assertRaisesRegex(ValueError,'No pending'):self.store.begin(self.s['id'],10)

    async def test_dropped_connection_completes_same_study_reading(self):
        import httpx
        import os
        self.freeze()
        sid = self.s['id']
        sends = []
        def respond(request):
            sends.append(request.content)
            if len(sends) == 1:
                raise httpx.RemoteProtocolError('Server disconnected', request=request)
            answer = dict(status='assessed', positive_percent=60, mean_positive_intensity=2,
                          her2_category=None, membrane_pattern='', explanation='Test field', limitations=[])
            content = [dict(type='output_text',text=json.dumps(answer))]
            return httpx.Response(200,json=dict(status='completed',output=[dict(content=content)]))
        async def caller(*args,**kwargs):
            return await adapters.call(*args,transport=httpx.MockTransport(respond),**kwargs)
        with patch.dict(os.environ, {'OPENAI_API_KEY':'offline-test'}), patch('pathadinai.adapters.asyncio.sleep'):
            self.store.begin(sid,3)
            await self.store.run(sid,1,caller)
        calls = self.store.load(sid)['calls'].values()
        self.assertEqual(sorted((c['status'],c['attempts']) for c in calls),[('complete',1),('complete',2)])
        self.assertEqual(len(sends),3)
        self.assertEqual(sends[0],sends[1])

    async def test_cancel_and_resume_preserve_pending_and_attempt_cap(self):
        self.freeze(2)
        with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):self.store.begin(self.s['id'],4)
        self.store.cancelled.add(self.s['id']);await self.store.run(self.s['id'])
        self.assertTrue(all(c['status']=='pending' for c in self.store.load(self.s['id'])['calls'].values()))
        with self.assertRaisesRegex(ValueError,'at least'):self.store.begin(self.s['id'],1)

    async def test_unsent_work_remains_pending_when_attempt_budget_runs_out(self):
        self.freeze()
        sid=self.s['id']
        gate=asyncio.Event()
        async def caller(*args,**kw):
            if not gate.is_set():
                gate.set()
                await asyncio.sleep(.01)
                kw['on_attempt']()
            else:
                kw['on_attempt']()
                kw['on_attempt']()
            return dict(raw='broken',usage={})
        with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):
            self.store.begin(sid,2)
        await self.store.run(sid,2,caller)
        result=self.store.load(sid)
        self.assertEqual(result['run_status'],'paused')
        self.assertEqual(sorted((c['attempts'],c['status']) for c in result['calls'].values()),
                         [(0,'pending'),(2,'failed')])

    async def test_task_cancel_separates_sent_and_unsent_work(self):
        self.freeze(2)
        sid=self.s['id']
        ready=asyncio.Event()
        async def caller(*args,**kw):
            kw['on_attempt']()
            ready.set()
            await asyncio.sleep(30)
        with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):
            self.store.begin(sid,4)
        task=asyncio.create_task(self.store.run(sid,1,caller))
        await asyncio.wait_for(ready.wait(),3)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        result=self.store.load(sid)
        self.assertEqual(result['run_status'],'paused')
        self.assertEqual(sorted(c['status'] for c in result['calls'].values()),
                         ['interrupted','pending','pending','pending'])
        self.assertNotIn(sid,self.store.running)

    def test_bad_study_allows_startup_but_preserves_partition_guard(self):
        damaged=self.store.root/('b'*32)
        damaged.mkdir()
        (damaged/'study.json').write_text('malformed')
        reopened=StudyStore(self.store.root)
        self.assertEqual([s['id'] for s in reopened.list()],[self.s['id']])
        target=reopened.create(self.cfg)
        with self.assertRaisesRegex(ValueError,'partitions'):
            reopened.add_source(target['id'],self.slide,self.body,self.regions)
        self.assertEqual((damaged/'study.json').read_text(),'malformed')

    def test_batched_patient_sampling_preserves_full_seeded_draws(self):
        import numpy as np
        patients=[str(i%503) for i in range(1576)]
        values=np.random.default_rng(1).normal(size=len(patients))
        ordered=sorted(set(patients))
        sums=np.array([sum(v for p,v in zip(patients,values) if p==g) for g in ordered])
        counts=np.array([patients.count(g) for g in ordered])
        draw=np.random.default_rng(2026).integers(0,len(ordered),size=(2048,len(ordered)))
        expected=np.quantile(sums[draw].sum(axis=1)/counts[draw].sum(axis=1),[.025,.975])
        self.assertEqual(cluster_ci(values,patients,n=2048),list(expected))

    def test_restart_marks_unknown_inflight_without_reusing_result(self):
        self.freeze();s=self.store.load(self.s['id']);key=next(iter(s['calls']));s['calls'][key]['status']='running';s['run_status']='running';self.store.save(s)
        reopened=StudyStore(self.root/'studies').load(s['id']);self.assertEqual(reopened['calls'][key]['status'],'interrupted');self.assertEqual(reopened['run_status'],'paused')

    def test_her2_and_abstention_validation(self):
        p=dict(status='assessed',positive_percent=None,mean_positive_intensity=None,her2_category='2+',membrane_pattern='Weak complete membranes',explanation='Field pattern',limitations=[])
        self.assertEqual(validate_prediction(p,'HER2')['her2_category'],'2+')
        with self.assertRaisesRegex(ValueError,'not enabled'):validate_prediction({**p,'her2_category':'0+'},'HER2')
        with self.assertRaisesRegex(ValueError,'null'):validate_prediction({**p,'status':'unable_to_assess'},'HER2')
        self.assertEqual(validate_prediction({**p,'status':'unable_to_assess','her2_category':None},'HER2')['status'],'unable_to_assess')
        a=self.annotation();a.update(her2_category='1+',membrane_pattern='Faint incomplete >10%')
        self.assertEqual(annotation_summary(a,{**self.s['fields'][0],'marker':'HER2'})['her2_category'],'1+')

    def test_provider_schema_routed_without_breaking_he(self):
        self.assertEqual(adapters.response_schema('{"stage":"ihc_study"}'),Prediction.model_json_schema())
        self.assertIn('primary_dx',adapters.response_schema('{}')['properties'])
        _,_,p=adapters.payload('openai','test','system','{"stage":"ihc_study"}',[('field',b'png')],1000)
        self.assertIn('positive_percent',p['text']['format']['schema']['properties']);self.assertFalse(p['store'])

    def test_cluster_ci_uses_patients(self):
        self.assertIsNone(cluster_ci([1,2],['same','same']))
        self.assertEqual(cluster_ci([5,5],['a','b']),[5,5])

    def test_cell_sidecars_are_immutable_and_integrity_checked(self):
        self.freeze();r=self.store.add_reader(self.s['id'],'A','reference');f=active(self.s)[0]
        first=self.store.annotate(self.s['id'],r['key'],f['id'],self.annotation(False))
        s=self.store.load(self.s['id']);meta=s['annotations'][r['id']][f['id']]
        self.assertNotIn('points',meta);old_hash=meta['annotation_file']
        a=self.annotation();a['revision']=first['revision'];self.store.annotate(self.s['id'],r['key'],f['id'],a)
        self.assertTrue((self.store.folder(self.s['id'])/'annotations'/(old_hash+'.json')).exists())
        loaded=self.store.load(self.s['id'],full=True);self.assertEqual(len(loaded['annotations'][r['id']][f['id']]['points']),2)
        s=self.store.load(self.s['id']);sha=s['annotations'][r['id']][f['id']]['annotation_file']
        (self.store.folder(self.s['id'])/'annotations'/(sha+'.json')).write_text('{}')
        with self.assertRaisesRegex(ValueError,'checksum'):self.store.reader_view(s,r)

    async def test_provider_rejection_pauses_unsent_calls_and_preserves_failed_attempt(self):
        self.freeze(2)
        async def caller(*args,**kw):kw['on_attempt']();raise ValueError('openai: HTTP 401: unauthorized')
        with patch.object(adapters,'configured',return_value={'openai':{'configured':True}}):self.store.begin(self.s['id'],10)
        await self.store.run(self.s['id'],1,caller)
        s=self.store.load(self.s['id']);self.assertEqual(s['run_status'],'paused')
        self.assertEqual(sum(c['status']=='pending' for c in s['calls'].values()),3)
        self.assertEqual(sum(c['status']=='failed' for c in s['calls'].values()),1)
        public=self.store.public(s);self.assertEqual(next(c for c in public['calls'] if c['status']=='failed')['error_kind'],'provider_HTTP_401')
        self.assertNotIn('unauthorized',json.dumps(public))

    def test_her2_confusion_repeatability_and_paired_model_difference(self):
        s=self.store.load(self.s['id'])
        for i,f in enumerate(s['fields']):f['marker']='HER2';f['patient_id']='P'+str(i)
        self.store.save(s)
        s=self.store.freeze(s['id'],dict(models=[dict(provider='openai',model='A'),dict(provider='openai',model='B')],repeats=2,max_output_tokens=1000,confirmed=True))
        s['reference_locked']=True
        for i,f in enumerate(active(s)):
            s['reference'][f['id']]=dict(summary=dict(status='assessed',her2_category=['0','3+'][i],positive_percent=None,mean_positive_intensity=None))
        for c in s['calls'].values():
            category=s['reference'][c['field_id']]['summary']['her2_category'] if c['model_index']==0 else '2+'
            c.update(status='complete',prediction=dict(status='assessed',her2_category=category))
        stats=evaluate(s)
        self.assertEqual(stats['summary'][0]['exact_agreement'],1)
        self.assertEqual(stats['summary'][0]['quadratic_weighted_kappa'],1)
        self.assertEqual(stats['paired_comparisons'][0]['difference'],1)
        self.assertTrue(all(r['value']==1 for r in stats['repeatability']))


class StudyApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.data=Path(self.tmp.name)
        self.app=FastAPI();base=Path(__file__).resolve().parents[1]
        self.slide=fixture_slide()
        def get_slide(sid):
            if sid!='test-slide':raise ValueError('unknown slide')
            return self.slide
        install(self.app,self.data,get_slide,lambda c:asyncio.create_task(c),base,'coordinator-token')
        self.store=self.app.state.study_store;self.c=TestClient(self.app);self.h={'x-pathadinai-token':'coordinator-token'}
        self.s=self.store.create(dict(name='API fixture',units='px',width=128,height=128,eligibility='Reviewed eligible region',exclusions='Exclude unreadable fields',primary_endpoint='Percentage point error'))
        self.s=self.store.add_source(self.s['id'],self.slide,dict(slide_id='test-slide',patient_id='PRIVATE-PATIENT',case_id='',marker='Ki-67',organ='',stratum='PRIVATE-STRATUM',region_ids=['r'],count=1,eligibility_confirmed=True),dict(revision='1',regions=[dict(id='r',kind='tumour',points=[[0,0],[1000,0],[1000,1000],[0,1000]])]))
        self.s=self.store.freeze(self.s['id'],dict(models=[dict(provider='openai',model='fixture')],repeats=1,max_output_tokens=1000,confirmed=True))

    def tearDown(self):self.c.close();self.tmp.cleanup()

    def test_auth_reader_package_and_no_reference_leak(self):
        prefix='/api/studies/'+self.s['id']
        self.assertEqual(self.c.get(prefix).status_code,403)
        r=self.c.post(prefix+'/readers',headers=self.h,json={'label':'A'}).json()
        self.assertEqual(self.c.get('/api/study-reader/'+self.s['id']).status_code,403)
        view=self.c.get('/api/study-reader/'+self.s['id'],headers={'x-study-key':r['key']});self.assertEqual(view.status_code,200)
        self.assertNotIn('PRIVATE-PATIENT',view.text);self.assertNotIn('PRIVATE-STRATUM',view.text)
        self.assertEqual(self.c.get(prefix+'/comparison',headers=self.h).status_code,400)
        response=self.c.get(prefix+'/readers/'+r['id']+'/package',headers=self.h);self.assertEqual(response.status_code,200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            html=z.read('START READING.html').decode();self.assertNotIn('PRIVATE-PATIENT',html);self.assertNotIn('PRIVATE-STRATUM',html)
            self.assertIn('window.STUDY_PACKET=',html);self.assertEqual(len([n for n in z.namelist() if n.startswith('images/')]),1)
            self.assertNotIn('coordinator-token',html)

    def test_reader_post_and_final_export_with_negatives(self):
        sid=self.s['id'];fid=active(self.s)[0]['id'];prefix='/api/studies/'+sid
        a=Annotation(locked=True,complete_count=True,points=[dict(x=20,y=20,label='negative'),dict(x=40,y=40,label='weak')]).model_dump()
        for label in ('A','B'):
            r=self.store.add_reader(sid,label,'reference')
            res=self.c.post('/api/study-reader/'+sid+'/fields/'+fid,headers={'x-study-key':r['key']},json=a)
            self.assertEqual(res.status_code,200,res.text);self.assertEqual(res.json()['summary']['positive_percent'],50)
        res=self.c.post(prefix+'/lock-reference',headers=self.h,json={});self.assertEqual(res.status_code,200,res.text)
        export=self.c.get(prefix+'/export',headers=self.h);self.assertEqual(export.status_code,200,export.text[:100] if export.status_code!=200 else '')
        with zipfile.ZipFile(io.BytesIO(export.content)) as z:
            self.assertIn('manual-cells.geojson',z.namelist());self.assertIn(b'negative',z.read('manual-cells.csv'))
            data=json.loads(z.read('study.json'));self.assertNotIn('key',data['readers'][0]);self.assertIn('protocol_snapshot',data)
            self.assertEqual(len(json.loads(z.read('manual-cells.geojson'))['features']),4)
