"""Downstream coordinate tests with generated pixels and a stand-in slide reader.

These exercise the metadata contract without a scanner file, network or ONNX model.
"""
import csv
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from he_fixtures import exercise
from pathadinai import he_engine, he_imaging, ihc_api, local_jobs, study_api
from pathadinai.he_protocol import templates
from pathadinai.he_queue import stamp
from pathadinai.protocol import geojson, same_reader
from pathadinai.slide import Slide
from pathadinai.tissue_mask import TissueMask


SID = 'a'*32
FRAME = 'isyntax_uncropped_level_zero'
VERSION = 'test-reader-2.0'


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        path=self.root/'generated.isyntax'
        image=Image.new('RGB',(256,192),'white')
        draw=ImageDraw.Draw(image)
        for x in range(24,240,40):
            for y in range(24,180,40):
                draw.ellipse([x-9,y-9,x+9,y+9],fill=(167,161,211))
        # Exercise the actual Slide, adapter and PNG renderer. Only the native
        # decoder's replies are replaced with a generated single-level image.
        path.write_bytes(b'<DataObject ObjectType="DPUfsImport">Test</DataObject>')
        def decode(source,stamp,region=None):
            if region is None:
                return dict(dimensions=[image.size],downsamples=[1],mpp=[.25,.5])
            level,x,y,w,h=region
            self.assertEqual(0,level)
            return image.crop((x,y,x+w,y+h)).convert('RGBA').tobytes()
        self.enterContext(patch('pathadinai.isyntax_reader.reader_status',
                                return_value=dict(available=True,version=VERSION)))
        self.enterContext(patch('pathadinai.isyntax_reader._DECODER.request',side_effect=decode))
        self.slide=Slide(path)
        self.meta=self.slide.info()
        self.assert_provenance(self.meta)
        self.slide.info=lambda:dict(self.meta)
        self.regions=dict(revision='r',regions=[dict(id='roi',kind='tumour',name='ROI',
            points=[[0,0],[256,0],[256,192],[0,192]])])

    def assert_provenance(self,row):
        self.assertEqual(FRAME,row['coordinate_frame'])
        self.assertEqual('pyisyntax',row['reader'])
        self.assertEqual(VERSION,row['reader_version'])
        self.assertEqual('metadata',row['mpp_source'])
        self.assertEqual('Philips iSyntax',row['vendor'])

    def test_legacy_annotations_keep_uncropped_origin_and_old_data_still_opens(self):
        info=dict(self.meta,scanner_bounds=[9,7,130,120],bounds_relative_offset=[9,7])
        manifest=dict(slide=info,tiles=[dict(id='t',rect=[31,29,60,55])])
        result=geojson([('final',dict(regions=[dict(tile_ids=['t'],role='normal',morphology='test')]))],
                       manifest,'model','hash')
        cs=result['coordinate_system']
        self.assertEqual(FRAME,cs['frame'])
        self.assertEqual(VERSION,cs['reader_version'])
        self.assertEqual('pyisyntax',cs['reader'])
        self.assertFalse(cs['crop_applied'])
        self.assertEqual([31,29],result['features'][0]['geometry']['coordinates'][0][0])
        old=dict(dimensions=[500,500],mpp=[1,1])
        self.assertEqual('openslide_uncropped_level_zero',geojson([],dict(slide=old,tiles=[]),'','')['coordinate_system']['frame'])
        self.assertTrue(same_reader(old,object()))
        self.assertFalse(same_reader(old,self.slide))

    def test_registration_stamp_detects_same_file_with_changed_reader_or_calibration(self):
        original=stamp(self.slide)
        self.assert_provenance(original)
        for key,value in [('reader_version','new'),('reader','other'),('mpp_source','manual override'),
                          ('coordinate_frame','different')]:
            with self.subTest(key=key),patch.dict(self.meta,{key:value}):
                self.assertNotEqual(original,stamp(self.slide))
                self.assertFalse(same_reader(original,self.slide))
        self.assertEqual(original,stamp(self.slide))
        with patch.object(self.slide,'info',return_value={}):
            self.assertEqual({'signature','dimensions','mpp'},set(stamp(self.slide)))

    def test_he_metadata_frozen_locally_and_absent_from_provider_inputs(self):
        profile=templates()[1]
        profile['image_plan']['grids']['detail']['native_px']=[128,128]
        mask=TissueMask(Image.new('L',(16,12),255),
                        dict(reviewed=True,slide_dimensions=list(self.slide.dimensions)))
        model=dict(id='test',model='test',provider='openai')
        self.meta['private_field']='SECRET'
        view='detail_only'
        folder=self.root/'png'
        # The actual adapter publishes scanner spacing through these common keys.
        manifest=he_imaging.prepare(self.slide,mask,profile,folder,'test',[view],[model])
        with patch.dict(self.slide.handle.properties,{'openslide.mpp-y':'0.75'}):
            with self.assertRaisesRegex(ValueError,'calibration conflict'):
                he_imaging.plan_geometry(self.slide,mask,profile,'test',[view])
        other=Slide(self.slide.path,manual_mpp=(.3,.4))
        manual=he_imaging.plan_geometry(other,mask,profile,'test',[view])
        self.assertEqual('manual override',manual['slide']['mpp_source'])
        self.assertEqual([.3,.4],manual['slide']['mpp'])
        self.assert_provenance(manifest['slide'])
        self.assertEqual([.25,.5],manifest['slide']['mpp'])
        self.assertNotIn('private_field',manifest['slide'])
        prompts=[]
        reply=exercise(profile)
        def transport(req):
            prompts.append(req['system']+req['user'])
            return reply(req)
        result=he_engine.execute(profile,manifest,folder,view,model,self.root/'run',transport=transport)
        self.assertEqual('classified',result['status'],result)
        self.assertGreaterEqual(len(prompts),3)
        for value in (FRAME,'pyisyntax',VERSION,'Philips iSyntax','SECRET'):
            self.assertNotIn(value,''.join(prompts))
        manifest['slide']['reader_version']='changed'
        with self.assertRaisesRegex(ValueError,'plan changed'):
            he_imaging.verify_manifest(manifest)

    def test_local_reopen_resume_and_exports_use_frozen_reader(self):
        model=dict(name='test',edge=64,mpp=.5,format='xyxy',labels=['object'])
        app=FastAPI()
        local_jobs.register_local_jobs(app,self.root,lambda sid:self.slide,lambda mid:(self.root,model))
        with TestClient(app) as client,patch.object(local_jobs,'_make_model') as factory:
            def wait_for(status):
                for _ in range(250):
                    job=client.get(url).json()
                    if job['status']!='running':
                        self.assertEqual(status,job['status'],job)
                        return
                    time.sleep(.02)
                self.fail('Model worker did not finish')
            factory.side_effect=ValueError('Interrupted before first tile')
            response=client.post('/api/local/jobs',json=dict(slide_id=SID,model_id='test',
                                  scope='preview',center=[150,90]))
            self.assertEqual(200,response.status_code,response.text)
            self.assert_provenance(response.json())
            url='/api/local/jobs/'+response.json()['id']
            wait_for('failed')
            with patch.dict(self.meta,{'reader_version':'different'}):
                self.assertEqual(409,client.get(url+'/slide').status_code)
                self.assertEqual(409,client.post(url+'/resume').status_code)
            factory.side_effect=None
            factory.return_value.predict.return_value=[dict(label=0,x=32,y=32,score=.9)]
            self.assertEqual(200,client.post(url+'/resume').status_code)
            wait_for('complete')
            with patch.dict(self.meta,{'reader_version':'different'}):
                exported=client.get(url+'/export.geojson').json()
                row=next(csv.DictReader(io.StringIO(client.get(url+'/export.csv').text)))
            self.assertEqual(FRAME,exported['coordinate_frame'])
            self.assert_provenance(exported['run'])
            self.assert_provenance(row)
            self.assertEqual([150,90],exported['features'][0]['geometry']['coordinates'])
            self.assertEqual(['0.25','0.5'],[row['slide_mpp_x'],row['slide_mpp_y']])

    def test_ihc_export_and_preflight_after_interruption(self):
        app=FastAPI()
        ihc_api.install(app,self.root,lambda sid:self.slide,None,None)
        folder=self.root/'regions'/SID
        folder.mkdir(parents=True)
        (folder/'latest.json').write_text(json.dumps(self.regions))
        with TestClient(app) as client:
            body=dict(slide_id=SID,markers='ER',marker='ER',settings=dict(scope='tumour',field_unit='px',field_size=128))
            response=client.post('/api/ihc/preview',json=body)
            self.assertEqual(200,response.status_code,response.text)
            run=response.json()
            self.assert_provenance(run['slide'])
            url='/api/ihc/runs/'+run['id']
            with patch.dict(self.meta,{'reader_version':'new'}):
                self.assertEqual(409,client.post(url+'/start').status_code)
                with ZipFile(io.BytesIO(client.get(url+'/export').content)) as z:
                    cells=json.loads(z.read(f"field-{run['completed'][0]:06}/cells.geojson"))
                    self.assert_provenance(cells)
                    self.assert_provenance(next(csv.DictReader(io.StringIO(z.read('cells.csv').decode()))))
                    self.assertEqual([.25,.5],cells['mpp'])
            Path(self.slide.path).write_bytes(b'changed source')
            self.assertEqual(409,client.post(url+'/start').status_code)

    def test_ihc_study_replacements_and_manual_coordinates_by_source(self):
        app=FastAPI()
        study_api.install(app,self.root,lambda sid:self.slide,None,self.root,'test-token')
        store=app.state.study_store
        sid=store.create(dict(name='Test',units='px',width=80,height=80,eligibility='Eligible areas',
                              exclusions='Exclude damaged areas',primary_endpoint='Test error'))['id']
        options=dict(slide_id=SID,patient_id='test',case_id='',marker='ER',organ='',stratum='',
                     region_ids=['roi'],count=1,eligibility_confirmed=True)
        saved=store.add_source(sid,self.slide,options,self.regions)
        self.assert_provenance(saved['sources'][0])
        field=saved['fields'][0]
        with patch.dict(self.meta,{'reader_version':'different'}),self.assertRaisesRegex(ValueError,'reader'):
            store.exclude(sid,field['id'],'Replace',self.slide)
        frozen=store.freeze(sid,dict(models=[dict(provider='openai',model='test')],repeats=1,
                                     max_output_tokens=1000,confirmed=True))
        prompt=json.dumps(store.task(frozen,field))
        for value in (FRAME,VERSION,'pyisyntax','Philips iSyntax'):
            self.assertNotIn(value,prompt)
        for label in ('A','B'):
            reader=store.add_reader(sid,label,'reference')
            store.annotate(sid,reader['key'],field['id'],dict(locked=True,complete_count=True,
                           points=[dict(x=20,y=10,label='negative')]))
        headers={'x-pathadinai-token':'test-token'}
        url='/api/studies/'+sid
        with TestClient(app) as client:
            self.assertEqual(200,client.post(url+'/lock-reference',headers=headers,json={}).status_code)
            with ZipFile(io.BytesIO(client.get(url+'/export',headers=headers).content)) as z:
                collection=json.loads(z.read('manual-cells.geojson'))
                feature=collection['features'][0]
                self.assert_provenance(feature['properties'])
                self.assertEqual(field['source_id'],feature['properties']['source_id'])
                self.assertEqual([field['rect'][0]+20,field['rect'][1]+10],feature['geometry']['coordinates'])
                self.assert_provenance(next(csv.DictReader(io.StringIO(z.read('fields.csv').decode('utf-8-sig')))))
