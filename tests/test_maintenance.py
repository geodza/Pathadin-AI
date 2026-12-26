"""Cross-workspace regressions for slide identity, planning and saved results."""
import base64
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image,ImageDraw,ImageFilter

from pathadinai import fields, workspace
from pathadinai.engine import Engine
from pathadinai.protocol import digest
from pathadinai.queue import scan_folder
from pathadinai.regions import measurements
from pathadinai.slide import Slide
from pathadinai.sources import source_digest,source_signature
from pathadinai.tissue_mask import MaskConflict,MaskStore,TissueMask,detect


SETTINGS=dict(mode='relative',size=50,output_edge=256,detail=True,batch_size=2)


class SlideCases(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.root/'field.png'
        Image.new('RGB',(800,600),'pink').save(self.path)
        self.slide=Slide(self.path,(.25,.25))

    def test_native_rgb_preserves_pixels_without_transmitting_source_metadata(self):
        source=Image.new('RGB',(42,28),(91,92,93))
        source.save(self.path,icc_profile=b'example-only')
        slide=Slide(self.path)
        field=dict(id='rgb',rect=[0,0,42,28],content_pixels=[42,28])
        [(name,data)]=fields.field_images(slide,field)
        with Image.open(BytesIO(data)) as decoded:
            self.assertEqual(decoded.tobytes(),source.tobytes())
            self.assertNotIn('icc_profile',decoded.info)
        source.save(self.path,transparency=(91,92,93))
        self.assertEqual(Slide(self.path).image.getpixel((0,0)),(255,255,255))

    def test_server_plan_is_reused_and_tampering_is_rejected(self):
        original=fields.plan(self.slide,SETTINGS)
        with patch.object(fields,'plan',side_effect=AssertionError):
            output=fields.prepare_fields(self.slide,self.root/'good',SETTINGS,None,
                lambda *args:None,lambda:False,planned=original)
        self.assertEqual(output['plan_hash'],original['plan_hash'])
        self.assertNotIn('sha256',original['fields'][0])
        original['fields'][0]['rect'][0]+=1
        with self.assertRaisesRegex(ValueError,'preview plan'):
            fields.prepare_fields(self.slide,self.root/'bad',SETTINGS,None,
                lambda *args:None,lambda:False,planned=original)

    def test_preview_reads_overview_once_and_writes_only_final_locators(self):
        folder=self.root/'images'
        with patch.object(self.slide,'overview',wraps=self.slide.overview) as calls, \
                patch('pathadinai.packing.locator',wraps=fields.locator) as locators:
            m=fields.prepare_fields(self.slide,folder,SETTINGS,None,lambda *a:None,lambda:False)
        self.assertEqual(len(m['batches']),2)
        self.assertEqual(calls.call_count,1)
        self.assertEqual(locators.call_count,2)
        self.assertEqual(json.loads((folder/'manifest.json').read_text()),m)
        original=self.slide.overview()
        original.paste('blue',(0,0,50,50))
        self.assertEqual(self.slide.overview().getpixel((0,0)),(255,192,203))

    def test_overlap_stops_at_boundary_and_preserves_every_pixel(self):
        for size in (20,33,50,95,100):
            for overlap in (0,.1,.3):
                result=fields.plan(self.slide,dict(SETTINGS,size=size,overlap=overlap))
                seen=set()
                covered=Image.new('L',self.slide.dimensions)
                for entry in result['fields']:
                    x,y,w,h=entry['rect']
                    self.assertNotIn((x,y,w,h),seen)
                    seen.add((x,y,w,h))
                    covered.paste(255,(x,y,x+w,y+h))
                self.assertEqual(covered.getextrema(),(255,255))
                if size==100:
                    self.assertEqual(len(seen),1)
        with self.assertRaises(ValueError):
            fields.plan(self.slide,dict(SETTINGS,size=101))

    def test_exact_native_detail_is_not_attached_twice(self):
        p=fields.plan(self.slide,dict(SETTINGS,output_edge=512))
        self.assertNotIn('detail_rect',p['fields'][0])
        self.assertEqual(len(fields.field_images(self.slide,p['fields'][0])),1)
        downsampled=fields.plan(self.slide,SETTINGS)['fields'][0]
        self.assertEqual(len(fields.field_images(self.slide,downsampled)),2)

    def test_relative_fields_work_when_a_scanner_axis_is_missing(self):
        self.slide.mpp=[None,.5]
        for field in fields.plan(self.slide,SETTINGS)['fields']:
            self.assertIsNone(field['physical_size_um'])
            self.assertIsNone(field['effective_mpp'])
        with self.assertRaises(ValueError):
            fields.plan(self.slide,dict(SETTINGS,mode='physical'))

    def test_components_are_eight_connected_and_scale_to_exact_bounds(self):
        image=Image.new('L',(7,6))
        for point in ((0,0),(1,1),(3,0),(6,5)):
            image.putpixel(point,255)
        mask=TissueMask(image,dict(slide_dimensions=[101,65],revision='checked'))
        self.assertEqual(fields.fragment_bounds(mask),[[0,0,29,22],[43,0,15,11],[86,54,15,11]])
        self.slide.objective=40
        self.slide.dimensions=(101,65)
        with patch.object(fields,'fragment_bounds',wraps=fields.fragment_bounds) as components:
            fields.plan(self.slide,dict(SETTINGS,second_pass=10),mask)
        self.assertEqual(components.call_count,1)

    def test_mask_margin_matches_original_operation_including_edges(self):
        mask=Image.new('L',(67,91))
        draw=ImageDraw.Draw(mask)
        draw.polygon([(0,3),(1,89),(20,40)],fill=255)
        draw.point([(66,90),(50,1),(0,0),(15,82)],fill=255)
        im=Image.new('RGB',mask.size,'white')
        im.paste('black',mask=mask)
        self.assertEqual(detect(im).tobytes(),mask.filter(ImageFilter.MaxFilter(7)).tobytes())

    def test_stale_review_and_background_detection_do_not_erase_newer_masks(self):
        store=MaskStore(self.root/'masks')
        sid='b'*32
        initial=store.generate(sid,self.slide)
        encoded=base64.b64encode(initial.display_png()).decode()
        latest=store.review(sid,initial.metadata['revision'],encoded)
        with self.assertRaises(MaskConflict):
            store.review(sid,initial.metadata['revision'],encoded)
        self.assertEqual(store.latest_revision(sid),latest.metadata['revision'])
        def intervening_save(edge):
            store.save(sid,latest.image,self.slide.dimensions,reviewed=True)
            return self.slide.image
        with patch.object(self.slide,'overview',side_effect=intervening_save),self.assertRaises(MaskConflict):
            store.generate(sid,self.slide)
        self.assertTrue(store.load(sid).metadata['reviewed'])

    def test_context_center_rounds_once_and_reuses_equal_views(self):
        images={}
        points=[(301,201),(500,201),(500,400),(301,400)]
        with patch.object(workspace,'render',wraps=fields.render) as render:
            a=workspace.context_manifest(self.slide,points,['native'],self.root/'a',images=images)
            b=workspace.context_manifest(self.slide,points,['500','native'],self.root/'b',images=images)
        self.assertEqual(render.call_count,2)
        self.assertEqual(a['tiles'][0]['content_pixels'],[512,512])
        self.assertEqual(a['tiles'][0]['sha256'],b['tiles'][1]['sha256'])

    def test_measurement_sweep_keeps_subtraction_and_nested_boundaries(self):
        rows=[dict(kind='tissue',points=[(0,0),(12,0),(12,9),(0,9)]),
              dict(kind='tumour',points=[(0,0),(12,0),(0,9)]),
              dict(kind='exclusion',points=[(1,1),(3,1),(3,3),(1,3)]),
              dict(kind='tumour',points=[(0,0),(12,0),(12,9)])]
        result=measurements(rows,[.25,.5])
        self.assertAlmostEqual(result['tumour_within_tissue_px2'],77)
        self.assertAlmostEqual(result['tissue_area_px2'],104)
        self.assertAlmostEqual(result['tumour_area_percent'],100*77/104)

    def test_empty_folder_is_not_the_application_directory(self):
        with self.assertRaises(ValueError):
            scan_folder('  ""  ')

    def test_signature_includes_mirax_companions_in_stable_json_order(self):
        p=self.root/'scan.MRXS'
        p.write_bytes(b'header')
        parts=p.with_suffix('')
        parts.mkdir()
        (parts/'b.dat').write_bytes(b'b')
        (parts/'a.dat').write_bytes(b'a')
        before=source_signature(p)
        self.assertEqual(before,json.loads(json.dumps(before)))
        self.assertEqual([row[0] for row in before[2]],['a.dat','b.dat'])
        self.slide.path=str(p)
        self.assertEqual(source_digest(self.slide),digest(before))
        (parts/'a.dat').write_bytes(b'replaced')
        self.assertNotEqual(source_signature(p),before)


class RegistryCases(unittest.TestCase):
    def setUp(self):
        from pathadinai import app as api
        self.api=api
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.root/'field.png'
        Image.new('RGB',(80,60),'pink').save(self.path)
        self.enterContext(patch.multiple(api,slides=OrderedDict(),registry={},
            registry_file=self.root/'slides.json',engine=Engine(self.root/'runs')))
        self.body=api.OpenInput(path=str(self.path))

    def test_parallel_reopens_share_decode_and_do_not_rewrite_registry(self):
        with patch.object(self.api,'Slide',wraps=Slide) as reader:
            with ThreadPoolExecutor(max_workers=5) as pool:
                ids=list(pool.map(lambda i:self.api.open_slide(self.body)['id'],range(10)))
            self.assertEqual(len(set(ids)),1)
            self.assertEqual(reader.call_count,1)
        with patch.object(Path,'replace',side_effect=AssertionError):
            self.assertEqual(self.api.open_slide(self.body)['id'],ids[0])
        manual=self.api.OpenInput(path=str(self.path),manual_mpp=(.5,.5))
        self.assertNotEqual(self.api.open_slide(manual)['id'],ids[0])

    def test_eviction_preserves_active_references_and_reloads_known_id(self):
        with patch.object(self.api,'MAX_OPEN_SLIDES',1):
            first=self.api.open_slide(self.body)['id']
            active=self.api.get_slide(first)
            other=self.api.OpenInput(path=str(self.path),manual_mpp=(.25,.25))
            second=self.api.open_slide(other)['id']
            self.assertEqual(list(self.api.slides),[second])
            self.assertEqual(active.overview().size,(80,60))
            self.assertEqual(self.api.get_slide(first).info(),active.info())
            self.assertEqual(list(self.api.slides),[first])

    def test_replaced_raster_cannot_back_an_old_slide_id(self):
        sid=self.api.open_slide(self.body)['id']
        Image.new('RGB',(240,240),'navy').save(self.path)
        with self.assertRaises(HTTPException) as error:
            self.api.get_slide(sid,tile=True)
        self.assertEqual(error.exception.status_code,409)
        self.assertNotEqual(self.api.open_slide(self.body)['id'],sid)

    def test_disk_failure_does_not_publish_phantom_registration(self):
        with patch.object(Path,'replace',side_effect=OSError('disk unavailable')),self.assertRaises(OSError):
            self.api.open_slide(self.body)
        self.assertFalse(self.api.registry)
        self.assertFalse(self.api.slides)

    def test_status_omits_raw_history_and_reuses_only_matching_manifest(self):
        engine=self.api.engine
        jid=engine.new('a'*32,'','open','native',4,False)
        job=engine.jobs[jid]
        job.update(manifest={'fingerprint':'b'*64,'tiles':[]},context_history=[{'private':'x'}],
                   models=[dict(calls={'sample':dict(read={'ok':1},usage={'tokens':12})},previous_runs=[1],
                                failed_call_history=[2],geojson={'hidden':1})])
        client=self.enterContext(TestClient(self.api.app))
        url='/api/runs/'+jid
        unchanged=client.get(url,params={'known_manifest':'b'*64}).json()
        self.assertEqual(unchanged['unchanged_manifest'],'b'*64)
        self.assertNotIn('manifest',unchanged)
        self.assertEqual(unchanged['previous_context_count'],1)
        self.assertEqual(unchanged['models'],[dict(call_count=1,completed_calls=1,usage=[{'tokens':12}])])
        for arg in ({},{'known_manifest':'c'*64}):
            self.assertEqual(client.get(url,params=arg).json()['manifest'],job['manifest'])
        self.assertEqual(client.get(url+'/export').json()['models'],job['models'])

    def test_cleared_images_are_reported_before_copy_or_export(self):
        engine=self.api.engine
        jid=engine.new('a'*32,'','open','native',4,False)
        engine.jobs[jid].update(status='complete',manifest={'field_settings':SETTINGS},cache_cleared=True)
        for action,args in [(self.api.export_tiles,()),(self.api.preview_saved,(0,)),(self.api.repair_batches,())]:
            with self.assertRaises(HTTPException) as error:
                action(jid,*args)
            self.assertEqual(error.exception.status_code,409)
        self.assertEqual(len(engine.jobs),1)

    def test_folder_queue_reuses_only_an_unchanged_reviewed_mask(self):
        from fastapi import FastAPI
        from pathadinai.queue import install
        api=self.api
        engine=api.engine
        sid=api.open_slide(self.body)['id']
        store=MaskStore(self.root/'masks')
        mask=store.save(sid,Image.new('L',(8,6),255),(80,60),reviewed=True)
        jid=engine.new(sid,'','open','native',4,False)
        engine.jobs[jid].update(status='complete',manifest=dict(tissue_mask=mask.metadata))
        app=FastAPI()
        install(app,engine,self.root,api.open_slide,api.OpenInput,api.get_slide,store,
                api.FieldSettings,api.ModelInput,lambda:{})
        c=self.enterContext(TestClient(app))
        entry=dict(path=str(self.path),organ='A')
        body=dict(entries=[entry,entry],fields=SETTINGS,models=[dict(provider='openai',model='test')])
        url='/api/queues'
        q=c.post(url,json=body).json()
        self.assertEqual(len(q['entries']),1)
        self.assertEqual(c.post(url,json=dict(body,entries=[entry,dict(entry,organ='B')])).status_code,400)
        q['entries'][0].update(slide_id=sid,run_id=jid,status='complete')
        q['status']='complete'
        (self.root/'queues'/(q['id']+'.json')).write_text(json.dumps(q),encoding='utf-8')
        reopened=FastAPI()
        install(reopened,engine,self.root,api.open_slide,api.OpenInput,api.get_slide,store,
                api.FieldSettings,api.ModelInput,lambda:{})
        c=self.enterContext(TestClient(reopened))
        self.assertEqual(c.post(url,json=body).json()['id'],q['id'])
        store.save(sid,Image.new('L',(8,6),255),(80,60),reviewed=True)
        self.assertNotEqual(c.post(url,json=body).json()['id'],q['id'])
        self.assertEqual(c.get(url+'/'+q['id']).json()['status'],'complete')
