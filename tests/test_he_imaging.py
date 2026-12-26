"""Offline tests of H&E field geometry, transfer envelopes, and immutable PNGs."""
import base64
import copy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from PIL import Image, PngImagePlugin

from pathadinai import he_engine
from pathadinai.he_imaging import (
    PackingError, base64_size, plan_geometry, prepare, verified_images, verify_manifest,
)
from pathadinai.protocol import canonical, digest
from pathadinai.slide import Slide
from pathadinai.tissue_mask import TissueMask


def profile(edge=64, physical=90):
    return {'diagnostic_classes':['group_a','group_b'], 'organ':'Synthetic material',
            'image_plan':{'overlap_fraction':.1, 'edge_padding':'white',
               'grids':{'detail':{'native_px':[edge, edge], 'resolution':'native'},
                        'architecture':{'physical_um':[physical, physical], 'output_mpp':[1.,1.]}},
               'views':{'detail_only':{'grids':['detail']},
                        'architecture_only':{'grids':['architecture'],'locator':True},
                        'combined':{'grids':['detail','architecture'],'locator':True,
                                    'link':'detail_center_in_architecture'}}},
            'inference':{'max_batch_fields':6}}


def mask_for(size, image=None, reviewed=True):
    return TissueMask(image if image is not None else Image.new('L',size,255),
                      dict(slide_dimensions=list(size), reviewed=reviewed, revision='rev1'))


def fake(size, mpp):
    return SimpleNamespace(dimensions=size, mpp=mpp, info=lambda:dict(mpp=mpp, mpp_source='test'))


def fields(manifest, name):
    return [f for f in manifest['fields'].values() if f['grid']==name]


def models():
    return [dict(id=p,provider=p,model='test-'+p) for p in ('openai','gemini','anthropic')]


class Geometry(unittest.TestCase):
    def test_native_footprints_and_common_architecture(self):
        for spacing,um in [(.25,512),(.50,1024)]:
            slide=fake((10_000,9_000),[spacing,spacing])
            mask=mask_for(slide.dimensions,Image.new('L',(100,90),255))
            m=plan_geometry(slide,mask,profile(2048,2000),'private-source-name')
            self.assertEqual(fields(m,'detail')[0]['physical_size_um'],[um,um])
            arch=fields(m,'architecture')[0]
            self.assertEqual(arch['physical_size_um'],[2000,2000])
            self.assertEqual(arch['output_px'],[2000,2000])
            self.assertEqual(arch['mpp'],[1,1])
            self.assertEqual(len(m['links']),len(fields(m,'detail')))
            for child,parent in m['links'].items():
                cx,cy=m['fields'][child]['center_um']
                x,y,w,h=m['fields'][parent]['rect']
                self.assertTrue(x*spacing<=cx<(x+w)*spacing and y*spacing<=cy<(y+h)*spacing)
            self.assertNotIn('private-source-name',canonical(m))
            for g in m['grids'].values():
                self.assertEqual(g['mask_pixels_uncovered'],0)

    def test_fractional_origins_are_not_iteratively_rounded(self):
        s=fake((450_000,40),[.3,.5])
        mask=mask_for(s.dimensions,Image.new('L',(1000,1),255))
        m=plan_geometry(s,mask,profile(2048,2000),'s',['detail_only'])
        self.assertEqual(fields(m,'detail')[100]['rect'][0],184320)
        self.assertEqual(fields(m,'detail')[0]['physical_size_um'],[614.4,20.])
        self.assertEqual(fields(m,'detail')[0]['valid_px'],[2048,40])
        self.assertEqual(m['grids']['detail']['nominal_um'],[614.4,1024.])

    def test_empty_missing_unreviewed_mask_and_bad_calibration(self):
        s=fake((150,90),[1.,1.])
        for mask in [None,mask_for(s.dimensions,reviewed=False),mask_for((7,8)),
                     mask_for(s.dimensions,Image.new('L',(8,5)))]:
            with self.assertRaises(ValueError):
                plan_geometry(s,mask,profile(),'s')
        for mpp in ([None,None],[0,1],[1,float('nan')],[-1,1]):
            with self.assertRaisesRegex(ValueError,'MPP'):
                plan_geometry(fake(s.dimensions,mpp),mask_for(s.dimensions),profile(),'s')
        s.info=lambda:dict(mpp=[1,.5])
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            plan_geometry(s,mask_for(s.dimensions),profile(),'s')

    def test_tiny_disconnected_components_and_extra_context(self):
        s=fake((300,100),[1.,1.])
        support=Image.new('L',s.dimensions)
        support.putpixel((99,1),255)
        support.putpixel((298,99),255)
        mask=mask_for(s.dimensions,support)
        p=profile(100,120)
        together=plan_geometry(s,mask,p,'s')
        alone=plan_geometry(s,mask,p,'s',['architecture_only'])
        self.assertEqual(fields(together,'architecture'),fields(alone,'architecture'))
        self.assertEqual(together['grids']['architecture']['context_fields'],1)
        self.assertEqual(together['fragment_count'],2)
        self.assertTrue(any(f['col']==3 and f['rect'][2]==30 for f in fields(together,'detail')))
        self.assertEqual(len(together['links']),len(fields(together,'detail')))
        self.assertFalse(fields(alone,'detail'))

    def test_equal_distance_resolves_by_stable_field_id(self):
        s=fake((190,100),[1.,1.])
        p=profile(190,100)
        m=plan_geometry(s,mask_for(s.dimensions),p,'s')
        self.assertEqual(len(m['links']),1)
        self.assertEqual(next(iter(m['links'].values())),min(f['id'] for f in fields(m,'architecture')))

    def test_extra_grid_and_per_grid_overlap(self):
        s=fake((240,72),[.25,.5])
        p=profile()
        p['image_plan']['grids']={'my_grid':{'physical_um':[30,60], 'output_mpp':[.5,2], 'overlap_fraction':0}}
        p['image_plan']['views']={'custom':{'grids':['my_grid']}}
        m=plan_geometry(s,mask_for(s.dimensions),p,'s')
        self.assertEqual(len(m['fields']),2)
        tail=fields(m,'my_grid')[-1]
        self.assertEqual(tail['rect'],[120,0,120,72])
        self.assertEqual(tail['output_px'],[60,30])
        self.assertEqual(tail['valid_px'],[60,18])


class ImagesAndPacking(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        path=self.base/'private-name.png'
        meta=PngImagePlugin.PngInfo()
        meta.add_text('Comment','PRIVATE_METADATA')
        self.shape=(180,64)
        Image.new('RGB',self.shape,'#cc9977').save(path,pnginfo=meta)
        self.slide=Slide(path,[1.,1.])
        self.mask=mask_for(self.shape)
        self.profile=profile()
        self.models=models()
        self.iteration=0

    def run_plan(self,views=None,protocol=None):
        self.iteration+=1
        self.folder=self.base/str(self.iteration)
        return prepare(self.slide,self.mask,protocol or self.profile,self.folder,
                       'private-name',views,self.models)

    def test_saved_mask_is_validated_and_encoded_once(self):
        from pathadinai.tissue_mask import encode
        from unittest.mock import patch
        content=encode(self.mask.image)
        self.mask.metadata['sha256']=sha256(content).hexdigest()
        with patch('pathadinai.he_imaging.encode',wraps=encode) as writer:
            manifest=self.run_plan()
            writer.assert_called_once_with(self.mask.image)
        self.assertEqual((self.folder/'tissue-mask.png').read_bytes(),content)
        self.assertEqual(manifest['mask']['sha256'],self.mask.metadata['sha256'])
        self.mask.image.putpixel((0,0),0)
        with self.assertRaisesRegex(ValueError,'no longer matches'):
            self.run_plan()

    def test_preflight_sizing_uses_only_the_frozen_stage_schema(self):
        from unittest.mock import patch
        with patch('pathadinai.adapters.response_schema',side_effect=AssertionError):
            manifest=self.run_plan()
        self.assertTrue(all(b['request_bytes'] for v in manifest['views'].values() for b in v['batches']))

    def test_one_map_and_same_bytes_in_all_modes_no_source_info(self):
        m=self.run_plan()
        self.assertEqual(json.loads((self.folder/'manifest.json').read_text(encoding='utf-8')),m)
        self.assertEqual(len(fields(m,'locator')),1)
        self.assertEqual(len(list(self.folder.glob('*.png'))),len(m['fields'])+1)
        self.assertNotIn('private-name',canonical(m))
        both=m['views']['combined']
        self.assertEqual(set(both['field_ids']),set(m['views']['detail_only']['field_ids']+
                                                  m['views']['architecture_only']['field_ids']))
        for key,v in m['views'].items():
            for batch in v['batches']:
                images=verified_images(m,self.folder,batch)
                self.assertTrue(all(b'PRIVATE_METADATA' not in b for _,b in images))
                self.assertEqual([sha256(b).hexdigest() for _,b in images],batch['image_hashes'])
                if key=='detail_only':
                    self.assertEqual(batch['image_ids'],batch['field_ids'])
                else:
                    self.assertEqual(batch['image_ids'][0],m['slide_token']+'-map')
                for model in self.models:
                    request=he_engine._image_request(self.profile,model,m,key,batch)
                    _,_,body=he_engine._payload(request,he_engine._parameters(self.profile,model),images)
                    encoded=canonical(body).encode()
                    self.assertEqual(len(encoded),batch['request_bytes'][model['id']])
                    cursor=0
                    for fid, data in images:
                        chunk=base64.b64encode(data)
                        marker=encoded.index(('Image ID: '+fid).encode(),cursor)
                        cursor=encoded.index(chunk,marker)+len(chunk)
                    if key=='detail_only':
                        self.assertNotIn((m['slide_token']+'-map').encode(),encoded)
                        self.assertNotIn(b'detail_to_architecture',encoded)
        self.assertTrue(verify_manifest(m))

    def test_native_edge_content_and_explicit_clip(self):
        m=self.run_plan(['detail_only'])
        last=fields(m,'detail')[-1]
        with Image.open(self.folder/(last['id']+'.png')) as im:
            self.assertEqual(im.size,(64,64))
            self.assertEqual(im.getpixel((last['valid_px'][0]-1,0)),(204,153,119))
            self.assertEqual(im.getpixel((last['valid_px'][0],0)),(255,255,255))
        self.profile['image_plan']['edge_padding']='clip'
        clipped=self.run_plan(['detail_only'])
        field=fields(clipped,'detail')[-1]
        self.assertEqual(field['valid_px'],field['output_px'])
        self.assertNotEqual(field['id'],last['id'])

    def test_exact_limit_and_one_byte_over_for_image_and_batch(self):
        for raw in range(13):
            self.assertEqual(base64_size(raw),len(base64.b64encode(bytes(raw))))
        key='architecture_only'
        self.profile['inference']['max_batch_fields']=1
        m=self.run_plan([key])
        for limit,max_bytes in [
            ('max_image_base64_bytes',max(f['base64_bytes'] for f in m['fields'].values())),
            ('max_batch_base64_bytes',max(b['base64_bytes'] for b in m['views'][key]['batches'])),
            ('max_request_bytes',max(max(b['request_bytes'].values()) for b in m['views'][key]['batches']))]:
            modified=copy.deepcopy(self.profile)
            modified['inference'][limit]=max_bytes
            self.run_plan([key],modified)
            modified['inference'][limit]=max_bytes-1
            with self.assertRaisesRegex(PackingError,'bytes'):
                self.run_plan([key],modified)
            self.assertFalse((self.folder/'manifest.json').exists())

    def test_strictest_model_splits_common_plan_and_detects_tampering(self):
        self.models[-1]['max_images']=2
        m=self.run_plan()
        for v in m['views'].values():
            self.assertTrue(all(len(b['image_ids'])<=2 for b in v['batches']))
            self.assertEqual(len(v['field_ids']),len(set(v['field_ids'])))
        batch=m['views']['combined']['batches'][0]
        self.assertEqual(len(batch['image_ids']),2)
        self.assertEqual(len(batch['request_bytes']),3)
        (self.folder/(batch['image_ids'][0]+'.png')).write_bytes(b'damaged')
        with self.assertRaisesRegex(ValueError,'hash'):
            verified_images(m,self.folder,batch)
        batch['image_ids'].reverse()
        with self.assertRaises(ValueError):
            verified_images(m,self.folder,batch)
        with self.assertRaises(ValueError):
            verify_manifest(m)
        self.models[-1]['max_images']=1
        with self.assertRaisesRegex(PackingError,'single field'):
            self.run_plan(['combined'])

    def test_missing_coverage_even_after_rehash(self):
        m=self.run_plan()
        v=m['views']['combined']
        v['field_ids'].pop()
        del v['plan_hash']
        v['plan_hash']=digest(v)
        del m['fingerprint']
        m['fingerprint']=digest(m)
        with self.assertRaisesRegex(ValueError,'missing'):
            verify_manifest(m)
