"""Offline integration of versioned H&E profiles, registration, queue and blind readers.

All inputs are test-only. No tests use a live transport or patient data.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from pathadinai.he_protocol import templates
from pathadinai.he_queue import Queue, stamp
from he_fixtures import exercise, install_fixtures
from pathadinai.he_study import ResearchStore, read, registry_rows
from pathadinai.slide import Slide
from pathadinai.tissue_mask import MaskStore


CASE='private-case'
SLIDE='a'*32
ALIAS='masked_alias'


class ProtocolIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.now=datetime(2025,5,1,7,0,tzinfo=timezone.utc)
        self.network=self.enterContext(patch('pathadinai.he_engine.httpx.post',side_effect=AssertionError))
        self.store=ResearchStore(self.root)
        self.masks=MaskStore(self.root/'masks')
        self.image=self.root/'PRIVATE_FILENAME.png'
        Image.new('RGB',(90,93),(200,140,160)).save(self.image)
        self.slide=Slide(self.image,manual_mpp=(.5,.4))
        self.masks.save(SLIDE,Image.new('L',self.slide.dimensions,255),self.slide.dimensions,reviewed=True)
        self.cases=[dict(case_id=CASE,patient_id='private-patient',scanner='private-scanner',
            source='private-source',file_key='private-link',material='private-material',slide_id=SLIDE)]
        self.models=[dict(id=ALIAS,provider='openai',model='private-model',estimate_per_call=.1)]
        self.p=templates()[1]
        self.p['organ']='Adrenal gland'
        self.p['image_plan']['grids']['detail']['native_px']=[128,128]
        self.q=self.queue()

    def queue(self):
        queue=Queue(self.store,lambda sid:self.slide,self.masks,clock=lambda:self.now)
        queue.test_transport=exercise
        return queue

    def tearDown(self):
        self.network.assert_not_called()

    def create(self,readings=1,synthetic=True,**kwargs):
        self.p['inference']['total_readings_for_repeatability']=readings
        snapshot=self.store.profiles.freeze(self.p)
        self.sid=self.store.create('Private setup',snapshot['hash'],self.cases,self.models,
            dict(primary_view='detail_only',readings=readings,strata=[]),
            synthetic=synthetic,stamps={CASE:stamp(self.slide)},**kwargs)
        return self.sid

    def prepare(self,**kwargs):
        sid=self.create(**kwargs)
        plan=self.store.freeze_plan(sid)
        self.obs=plan['observations']
        self.ids=[row['run_id'] for row in self.obs]
        self.q.prepare_one(sid,CASE)
        return sid

    def traces(self,rid):
        path=self.store.folder(self.sid)/'runs'/rid/'attempts.jsonl'
        return [json.loads(row) for row in path.read_text(encoding='utf-8').splitlines()]

    def test_primary_reused_then_wait_restart_and_fresh_reads(self):
        sid=self.prepare(readings=3,max_calls=9,cost_cap=.90)
        self.assertEqual(len(set(self.ids)),3)
        self.assertEqual(self.q.step(sid),'classified')
        self.assertEqual(self.q.step(sid),'waiting')
        self.now+=timedelta(hours=24,seconds=-1)
        self.store=ResearchStore(self.root)
        self.q=self.queue()
        self.assertEqual(self.q.step(sid),'waiting')
        self.assertIn(self.ids[1],self.store.state(sid)['due'])
        self.assertEqual(3,self.store.state(sid)['calls'])
        self.now+=timedelta(seconds=1)
        self.assertEqual(self.q.step(sid),'classified')
        self.now+=timedelta(days=1)
        self.assertEqual(self.q.step(sid),'classified')
        self.assertEqual(self.q.step(sid),'complete')
        calls=[self.traces(rid) for rid in self.ids]
        self.assertEqual(len({x['attempt_id'] for group in calls for x in group}),9)
        self.assertEqual(len({x['request_id'] for group in calls for x in group}),9)
        self.assertTrue(all(g[0]['image_hashes']==calls[0][0]['image_hashes'] for g in calls))
        self.assertEqual(9,self.store.state(sid)['calls'])
        for group in calls:
            for receipt in group:
                self.assertTrue(receipt['synthetic'])
                for leak in ('private','endomet','uterine','ah_ein',SLIDE,ALIAS):
                    self.assertNotIn(leak,(receipt['system']+receipt['user']).lower())

    def test_resume_from_first_receipt_and_distinguish_new_reading(self):
        sid=self.prepare(readings=2,max_calls=6)
        rid=self.ids[0]
        journal=self.store.folder(sid)/'runs'/rid/'attempts.jsonl'
        self.assertEqual('paused',self.q.step(sid,pause=journal.exists))
        original=self.traces(rid)
        self.assertEqual(1,len(original))
        self.q=self.queue()
        self.assertEqual('classified',self.q.step(sid))
        self.assertEqual(3,self.store.state(sid)['calls'])
        self.assertEqual(original[0],self.traces(rid)[0])
        self.assertEqual('waiting',self.q.step(sid))
        self.now+=timedelta(hours=24)
        self.assertEqual('classified',self.q.step(sid))
        self.assertNotEqual(original[0]['request_id'],self.traces(self.ids[1])[0]['request_id'])

    def test_completed_attempts_survive_interruption_before_queue_commit(self):
        sid=self.prepare()
        commit=self.store.commit
        def fail_on_completion(study,state,event,*a,**kw):
            if event=='reading_saved':raise RuntimeError('interrupted')
            return commit(study,state,event,*a,**kw)
        with patch.object(self.store,'commit',fail_on_completion):
            with self.assertRaises(RuntimeError):self.q.step(sid)
        original=self.traces(self.ids[0])
        self.store=ResearchStore(self.root)
        self.assertEqual('classified',self.queue().step(sid))
        self.assertEqual(original,self.traces(self.ids[0]))
        self.assertEqual(3,self.store.state(sid)['calls'])

    def test_budget_and_estimate_caps_are_not_observations(self):
        sid=self.prepare(readings=2,max_calls=6,cost_cap=.30)
        self.assertEqual('classified',self.q.step(sid))
        self.now+=timedelta(days=1)
        self.assertEqual('budget exhausted',self.q.step(sid))
        self.assertEqual(1,len(self.store.state(sid)['results']))
        self.assertEqual(3,self.store.state(sid)['calls'])
        self.assertEqual(2,len(self.store.plan(sid)['observations']))

    def test_incomplete_delivery_is_recorded_once(self):
        sid=self.prepare(max_calls=2)
        self.assertEqual('technical_failure',self.q.step(sid))
        state=self.store.state(sid)
        self.assertEqual('call_budget_exhausted',state['results'][self.ids[0]]['reason'])
        self.assertEqual(2,state['calls'])
        self.assertEqual('complete',self.q.step(sid))
        self.assertEqual(2,len(self.traces(self.ids[0])))

    def test_interrupted_read_still_charged_when_source_changes(self):
        sid=self.prepare(readings=2,max_calls=1)
        run=self.store.folder(sid)/'runs'/self.ids[0]
        self.assertEqual(self.q.step(sid,pause=(run/'attempts.jsonl').exists),'paused')
        # Also cover a crash after a receipt but before the progress file was saved.
        state=self.store.state(sid)
        state['results'].clear()
        state['calls']=0
        self.store.commit(sid,state)
        self.image.write_bytes(self.image.read_bytes()+b'changed')
        self.assertEqual(self.q.step(sid),'technical_failure')
        self.assertEqual(self.store.state(sid)['calls'],1)
        self.now+=timedelta(days=1)
        self.assertEqual(self.q.step(sid),'budget exhausted')
        self.assertFalse((run.parent/self.ids[1]/'attempts.jsonl').exists())

    def test_failed_preflight_removes_only_the_unpublished_revision(self):
        sid=self.prepare()
        root=self.store.folder(sid)/'images'
        original={p.name for p in root.iterdir()}
        def partial(slide,mask,protocol,folder,*args):
            folder.mkdir()
            (folder/'partial.png').write_bytes(b'partial')
            raise ValueError('image too large')
        with patch('pathadinai.he_imaging.prepare',side_effect=partial):
            with self.assertRaisesRegex(ValueError,'image too large'):
                self.q.prepare_one(sid,CASE,force=True)
        self.assertEqual({p.name for p in root.iterdir()},original)
        self.assertIn(self.q.manifest(sid,CASE)[0].name,original)

    def test_manual_authorization_and_preflight(self):
        sid=self.create(synthetic=False)
        with self.assertRaises(ValueError):self.store.freeze_plan(sid)
        with self.assertRaises(ValueError):self.q.step(sid)
        with self.assertRaises(ValueError):self.q.start(sid,'run',False)
        self.q.prepare_one(sid,CASE)
        self.assertEqual(0,self.store.state(sid)['calls'])

    def test_stamped_file_change_prevents_calls(self):
        sid=self.prepare()
        self.image.write_bytes(self.image.read_bytes()+b'changed')
        self.assertEqual('technical_failure',self.q.step(sid))
        self.assertEqual(0,self.store.state(sid)['calls'])

    def test_worker_preflight_and_execution(self):
        sid=self.create()
        self.store.freeze_plan(sid)
        with self.assertRaises(ValueError):self.q.start(sid,'run',True)
        self.q.start(sid,'prepare')
        self.q.workers[sid].join(timeout=15)
        self.assertFalse(self.q.active(sid))
        self.assertEqual('preflight complete',self.store.state(sid)['queue'])
        self.assertEqual(0,self.store.state(sid)['calls'])
        self.q.start(sid,'run',True)
        self.q.workers[sid].join(timeout=15)
        self.assertFalse(self.q.active(sid))
        self.assertEqual('complete',self.store.state(sid)['queue'])
        self.assertEqual(3,self.store.state(sid)['calls'])

    def test_revisions_and_version_change_are_preserved(self):
        sid=self.prepare(readings=2)
        self.assertEqual('classified',self.q.step(sid))
        self.now+=timedelta(hours=24)
        self.q.prepare_one(sid,CASE,force=True)
        def new_version(p):
            first=exercise(p)
            return lambda req:{**first(req),'resolved_model':'changed-version'}
        with patch.object(self.q,'test_transport',new_version):
            self.assertEqual('classified',self.q.step(sid))
        state=self.store.state(sid)
        self.assertTrue(state['results'][self.ids[1]]['version_deviation'])
        self.assertTrue(state['results'][self.ids[1]]['revision_deviation'])
        self.assertEqual(2,len(state['prepared'][CASE]['history']))
        for rid in self.ids:
            rev=state['results'][rid]['revision']
            self.assertEqual(self.q.manifest(sid,CASE,rev)[1]['views']['detail_only']['plan_hash'],
                             state['results'][rid]['plan_hash'])

    def test_independent_tasks_unblinding_and_arbiter(self):
        sid=self.prepare()
        self.assertEqual('classified',self.q.step(sid))
        with self.assertRaises(ValueError):self.store.unblind(sid)
        for task in ('reference','evidence'):
            tokens=[self.store.issue(sid,task,i,'reader'+str(i)) for i in (1,2,3)]
            rev=[self.store.authorize(sid,t) for t in tokens]
            self.assertEqual({},self.store.tasks(sid,rev[2]))
            code=next(iter(self.store.tasks(sid,rev[0])))
            with self.assertRaises(ValueError):self.store.issue(sid,task,2,'reader1')
            card=self.store.reader_card(sid,rev[0],code)
            for leak in ('private','reader1','locked','offline-fixture',CASE,ALIAS,self.ids[0],SLIDE):
                self.assertNotIn(leak,json.dumps(card).lower())
            if task=='reference':
                self.assertNotIn('diagnosis',card)
                bodies=[dict(rating=r,comment='Private first opinion') for r in ('class_b','class_a','class_b')]
            else:
                self.assertEqual('class_a',card['diagnosis'])
                check={'reference_resolves':'yes','finding_visible':'unassessable',
                       'relevant_to_diagnosis':'no','major_unsupported_assertion':'absent',
                       'reason_for_uncertainty':'Private first opinion'}
                bodies=[dict(rating=r,claims=[check]) for r in ('pass','fail','fail')]
            self.store.review(sid,tokens[0],code,bodies[0])
            self.assertEqual({},self.store.tasks(sid,rev[0]))
            with self.assertRaises(ValueError):self.store.review(sid,tokens[0],code,bodies[0])
            self.assertEqual(card,self.store.reader_card(sid,rev[1],code))
            self.store.review(sid,tokens[1],code,bodies[1])
            self.assertIn(code,self.store.tasks(sid,rev[2]))
            self.assertNotIn('Private first opinion',json.dumps(self.store.reader_card(sid,rev[2],code)))
            with self.assertRaises(ValueError):self.store.unblind(sid)
            self.store.review(sid,tokens[2],code,bodies[2])
            record=self.store.state(sid)['references' if task=='reference' else 'evidence'][CASE if task=='reference' else self.ids[0]]
            self.assertEqual(bodies[-1]['rating'],record['locked'])
            self.assertEqual([x['rating'] for x in bodies],[record['reads'][k]['rating'] for k in ('1','2','3')])
        self.store.unblind(sid)
        self.assertTrue(self.store.state(sid)['revealed'])
        with self.assertRaises(ValueError):self.store.authorize(sid,tokens[0])

    def test_invalid_link_is_separate_from_human_read(self):
        sid=self.prepare()
        def invalid_response(protocol):
            transport=exercise(protocol)
            def injected(req):
                reply=transport(req)
                if req['stage']=='final_slide':
                    answer=json.loads(reply['raw'])
                    answer['evidence'][0]['field_ids']=['nonexistent']
                    reply['raw']=json.dumps(answer)
                return reply
            return injected
        with patch.object(self.q,'test_transport',invalid_response):
            self.assertEqual('classified',self.q.step(sid))
        state=self.store.state(sid)
        self.assertEqual('fail',state['results'][self.ids[0]]['evidence_status'])
        self.assertEqual({},state['evidence'])
        token=self.store.issue(sid,'evidence',1,'r1')
        reviewer=self.store.authorize(sid,token)
        code=next(iter(self.store.tasks(sid,reviewer)))
        card=self.store.reader_card(sid,reviewer,code)
        self.assertEqual(['nonexistent'],card['evidence'][0]['field_ids'])
        self.assertEqual([],card['evidence'][0]['valid_field_ids'])

    def test_pilot_overlap_and_duplicate_patient_guard(self):
        self.cases[0]['cohort']='pilot'
        self.create(cohort='pilot')
        self.cases[0]['cohort']='main'
        with self.assertRaises(ValueError):self.create()
        with self.assertRaises(ValueError):
            registry_rows(self.cases+[dict(self.cases[0],case_id='other',slide_id='e'*32)])



class CoordinatorApiTests(unittest.TestCase):
    """Use a fresh module so no existing user's data or prior app singleton is touched."""

    def setUp(self):
        import importlib.util
        import os
        from fastapi.testclient import TestClient
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.temp=Path(folder.name)
        self.root=Path(__file__).resolve().parents[1]
        self.enterContext(patch.dict(os.environ,{'PATHADINAI_DATA':str(self.temp/'private')}))
        self.network=self.enterContext(patch('pathadinai.he_engine.httpx.post',side_effect=AssertionError))
        spec=importlib.util.spec_from_file_location('pathadinai._he_test_app',self.root/'pathadinai'/'app.py')
        self.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.app=self.module.app
        install_fixtures(self.app)
        self.client=self.enterContext(TestClient(self.app))
        self.headers={'x-pathadinai-token':self.module.TOKEN}

    def tearDown(self):
        self.network.assert_not_called()

    def request(self,url,body=None,expected=200,admin=True):
        response=self.client.request('GET' if body is None else 'POST',url,
                                     headers=self.headers if admin else {},json=body)
        self.assertIn(response.status_code,(expected,) if isinstance(expected,int) else expected,str(response.content[:180]))
        if 'application/json' in response.headers['content-type']:return response.json()
        return response.content

    def custom(self):
        p=self.request('/api/he/catalog')['templates'][1]
        p.update(organ='Adrenal gland',diagnostic_classes=['A','B'],
                 class_rules={'A':'Category A','B':'Category B','priority':['A','B']},class_details={})
        p['image_plan']['grids']['detail']['native_px']=[800,800]
        p['analysis']['bootstrap_draws']=5
        obj=self.request('/api/he/protocol',dict(protocol=p,action='freeze'))
        self.assertNotIn('endomet',json.dumps(obj['protocol']).lower())
        return obj

    def create(self,**params):
        body=dict(profile_hash=self.custom()['hash'],mode='synthetic',name='PRIVATE_STUDY',
                  design=dict(primary_view='detail_only',strata=[],readings=1),
                  models=[dict(id='PRIVATE_ID',provider='openai',model='PRIVATE_MODEL')],max_calls=100)
        body.update(params)
        return self.request('/api/he/studies',body)['id']

    def test_api_protocol_roundtrip_and_offline_planning(self):
        self.request('/api/he/catalog',expected=403,admin=False)
        self.request('/api/he/protocol',dict(action='validate',protocol={}),expected=403,admin=False)
        profile=self.request('/api/he/catalog')['templates'][0]
        for fmt in ('json','yaml'):
            exported=self.request('/api/he/protocol',dict(action='export',format=fmt,protocol=profile))['text']
            new=self.request('/api/he/protocol',dict(action='import',text=exported))
            self.assertEqual(profile,new['protocol'])
            self.assertEqual(set(profile['prompts']),set(new['schemas']))
        self.request('/api/he/protocol',dict(action='import',text='x: !!python/object/new:object {}'),400)
        check=self.request('/api/he/design',dict(model_count=3))
        self.assertEqual({'primary':2109,'comparison':1080,'repeatability':540,'total':3729},check['counts'])
        self.assertEqual(0,check['calls'])

    def test_preflight_controlled_registry_and_calibration(self):
        # The registry mode uses a file generated inside this isolated test tree.
        image=self.temp/'fixture.png'
        Image.new('RGB',(90,90),(190,110,120)).save(image)
        csv='case_id,patient_id,source,material,file_key,mpp_x,mpp_y,calibration_source\nc1,p1,S,T,L,.5,.5,bench'
        links='file_key,path\nL,"'+str(image)+'"'
        sid=self.create(mode='registry',cohort='main',registry=csv,links=links)
        url='/api/he/studies/'+sid
        record=self.request(url)
        self.assertEqual([.5,.5],record['cases'][0]['mpp'])
        self.assertEqual('bench',record['cases'][0]['calibration'])
        self.request(url+'/actions',dict(action='run',confirmed=True),400)
        self.request(url+'/actions',dict(action='freeze'),400)
        self.request(url+'/actions',dict(action='preview',case_id='c1'),(400,404))
        self.assertEqual(0,self.app.state.he_store.state(sid)['calls'])
        duplicate=self.request('/api/he/studies',dict(profile_hash=record['snapshot']['hash'],mode='registry',
                    registry=csv+'\nc2,p1,S,T,Z,.5,.5,bench',links=links),400)
        self.assertRegex(duplicate['detail'].lower(),'duplicate|repeated')

    def test_public_catalog_and_study_creation_accept_only_real_inputs(self):
        queue=self.app.state.he_queue
        queue.test_case=None
        queue.test_transport=None
        self.assertNotIn('test_fixture',self.request('/api/he/catalog'))
        self.request('/api/he/studies',dict(mode='synthetic',test_fixture=True,
                     profile_hash=self.custom()['hash']),400)
        self.assertEqual(self.request('/api/he/catalog')['studies'],[])

    def test_test_slides_segregated(self):
        sid=self.create()
        slide_id=self.request('/api/he/studies/'+sid)['cases'][0]['slide_id']
        self.assertNotIn(slide_id,[r['id'] for r in self.request('/api/he/catalog')['slides']])
        self.assertNotIn(slide_id,[r['id'] for r in self.request('/api/config')['slides']])
        self.request('/api/prepare',dict(slide_id=slide_id),400)

    def test_versioned_recoding_preserves_originals(self):
        from pathadinai.he_export import analysis_input, public_input
        sid=self.create()
        store=self.app.state.he_store
        plan=store.freeze_plan(sid)
        key=plan['observations'][0]['run_id']
        store.recode(sid,'v1',{'A':'grouped','B':'grouped'})
        with self.assertRaisesRegex(ValueError,'already exists'):
            store.recode(sid,'v1',{'A':'different'})
        with self.assertRaisesRegex(ValueError,'statuses'):
            store.recode(sid,'v2',{'A':'PENDING'})
        d=store.definition(sid)
        s=store.state(sid)
        s['results'][key]=dict(diagnosis='A',status='classified')
        s['references'][plan['observations'][0]['case_id']]=dict(locked='B')
        s['revealed']=True
        raw=analysis_input(d,s,plan)
        converted=analysis_input(d,s,plan,'v1')
        row=converted['rows'][0]
        self.assertEqual('incorrect',raw['rows'][0]['reference_agreement'])
        self.assertEqual(('A','B','grouped','grouped','v1','correct'),tuple(row[k] for k in
            ('original_diagnosis','original_reference','diagnosis','reference','mapping_version','reference_agreement')))
        self.assertEqual(raw,analysis_input(d,s,plan))
        self.assertNotIn('grouped',json.dumps(public_input(converted)))

    def test_api_cards_exact_fields_privacy_and_archive_replay(self):
        import hashlib
        import io
        import runpy
        import zipfile
        sid=self.create()
        url='/api/he/studies/'+sid
        operations=url+'/actions'
        self.request(url,expected=403,admin=False)
        before=self.request(url)
        self.assertTrue(before['synthetic'])
        self.assertEqual('pilot',before['cohort'])
        cid=before['cases'][0]['case_id']
        self.request(operations,dict(action='freeze'))
        self.request(operations,dict(action='preview',case_id=cid))
        manifest=self.request(url+'/manifest/'+cid)
        self.request(operations,dict(action='run',confirmed=False),400)
        self.request(operations,dict(action='run',confirmed=True))
        self.app.state.he_queue.workers[sid].join(20)
        state=self.request(url)
        self.assertEqual('complete',state['queue'],state['error'])
        self.assertEqual(1,len(state['records']))
        row=state['records'][0]
        self.assertEqual('classified',row['status'])
        self.assertEqual('not applicable',row['reference_agreement'])
        self.assertNotIn('rating1',row)
        self.assertNotIn('ref1',row)
        self.assertIsNone(row.get('reference'))
        rid=row['run_id']
        details=self.request(url+'/result/'+rid)
        self.assertEqual(manifest['views']['detail_only']['field_ids'],details['coverage']['confirmed'])
        self.assertEqual('pending',details['evidence_status'])
        self.assertEqual(row['calls'],len(details['attempts']))
        self.assertNotIn('raw',details['attempts'][0])
        self.request(url+'/result/'+rid,expected=403,admin=False)
        for task in ('reference','evidence'):
            for slot in (1,2):
                invite=self.request(operations,dict(action='reader',task=task,slot=slot,reader='Hidden'+str(slot)))
                endpoint='/api'+invite['url']+'/tasks'
                tasks=self.request(endpoint,admin=False)
                self.assertEqual(1,len(tasks['codes']))
                card_path=endpoint+'/'+tasks['codes'][0]
                card=self.request(card_path,admin=False)
                for secret in ('PRIVATE_MODEL','PRIVATE_STUDY','PRIVATE_ID','Hidden1','First note',
                               'offline-fixture',rid,before['cases'][0]['slide_id'],self.module.TOKEN):
                    self.assertNotIn(secret,json.dumps([tasks,card]))
                if task=='reference':
                    self.assertNotIn('diagnosis',card)
                    self.assertIn(b'Image',self.request(card_path+'/slide.dzi',admin=False))
                    self.request(card_path+'/images/forbidden.png',expected=404,admin=False)
                    response={'rating':'A','comment':'First note'}
                else:
                    self.request(card_path+'/slide.dzi',expected=404,admin=False)
                    claim=card['evidence'][0]
                    target=claim['valid_field_ids'][0]
                    image=self.request(card_path+'/images/'+target+'.png',admin=False)
                    self.assertEqual(hashlib.sha256(image).hexdigest(),manifest['fields'][target]['sha256'])
                    self.assertEqual(image,self.request(url+'/field/'+cid+'/'+target))
                    other=next(f for f in manifest['fields'] if f not in claim['valid_field_ids'])
                    self.request(card_path+'/images/'+other+'.png',expected=404,admin=False)
                    rubric={'reference_resolves':'yes','finding_visible':'yes','relevant_to_diagnosis':'yes',
                            'major_unsupported_assertion':'absent','reason_for_uncertainty':''}
                    response={'rating':'pass','claims':[rubric for _ in card['evidence']]}
                self.request(card_path,response,admin=False)
                self.request(card_path,expected=404,admin=False)
                if slot==1:self.request(operations,dict(action='unblind'),400)
        self.assertIsNone(self.request(url)['cases'][0]['reference'])
        self.request(operations,dict(action='unblind'))
        self.request(endpoint,expected=404,admin=False)
        self.assertEqual('correct',self.request(url)['records'][0]['reference_agreement'])
        self.request(url+'/export',dict(private=True),400)
        self.request(url+'/export',dict(private=True,confirmed=True),403,admin=False)
        for private in (False,True):
            data=self.request(url+'/export',dict(private=private,confirmed=private))
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                files=archive.namelist()
                index=json.loads(archive.read('SHA256.json'))
                for name,expected in index.items():
                    self.assertEqual(expected,hashlib.sha256(archive.read(name)).hexdigest())
                self.assertEqual(private,'registry.json' in files)
                self.assertEqual(private,any(k.endswith('.png') for k in files))
                self.assertEqual(private,any(k.endswith('attempts.jsonl') for k in files))
                self.assertNotIn(self.module.TOKEN.encode(),b''.join(archive.read(k) for k in files))
                if not private:
                    payload=b''.join(archive.read(k) for k in files)
                    for text in (sid,rid,'Hidden1','PRIVATE_MODEL','PRIVATE_ID','PRIVATE_STUDY','First note'):
                        self.assertNotIn(text.encode(),payload)
                filename=self.temp/'archive.zip'
                filename.write_bytes(data)
                recalc=runpy.run_path(str(self.root/'he-recalculate.py'))
                report=recalc['analysis'](**recalc['read_input'](filename))
                self.assertTrue(report['complete'])
                target=self.temp/('audit' if private else 'public')
                recalc['write_tables'](report,target)
                for path in target.iterdir():
                    self.assertEqual(archive.read('tables/'+path.name),path.read_bytes())
