import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from offline_fixtures import fixture_slide
from pathadinai.fields import prepare_fields
from pathadinai.packing import repack
from pathadinai.bundle import verify_images
class PackingTests(unittest.TestCase):
 def test_index_preserves_detail_order_and_exact_base64_padding(self):
  import hashlib
  from pathadinai.bundle import BundleIndex
  with tempfile.TemporaryDirectory() as tmp:
   def item(key,**extra):
    (Path(tmp)/(key+'.png')).write_bytes(b'x')
    return dict(id=key,sha256=hashlib.sha256(b'x').hexdigest(),**extra)
   m=dict(tiles=[item('a'),item('b')],batches=[['a'],['b']],overview=item('overview'),
          auxiliary_images=[item('bd',parent_tile_id='b'),item('ad',parent_tile_id='a')],
          batch_locators=[item('l0'),item('l1')])
   index=BundleIndex(m)
   valid=dict(read={'assessed_tile_ids':['a']},image_ids=index.ordered_ids(['a']))
   stale=dict(read={'assessed_tile_ids':['a']},image_ids=index.ordered_ids(['a']))
   calls={'batch-000000':valid,'batch-000001':stale,'synthesis-000-000000':valid}
   self.assertEqual(index.reusable_batches(calls),{'batch-000000':valid})
   with self.assertRaisesRegex(ValueError,'duplicated field'):
    BundleIndex(dict(m,batches=[['a'],['a','b']]))
   with patch('pathadinai.packing.LIMIT',16):
    self.assertEqual([k for k,_ in index.verify(tmp,['b'])],['overview','l1','b','bd'])
   with patch('pathadinai.packing.LIMIT',15),self.assertRaisesRegex(ValueError,'encoded-image'):
    index.verify(tmp,['a'])
   (Path(tmp)/'ad.png').write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'hash mismatch'):
    index.verify(tmp,['a'])
   m['tiles'].append(m['tiles'][0])
   with self.assertRaisesRegex(ValueError,'Duplicate field'):
    BundleIndex(m)

 def test_split_preserves_fields_pixels_and_safe_batches(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=fixture_slide();m=prepare_fields(s,tmp,{'mode':'physical','size':500,'output_edge':1024,'detail':True,'batch_size':4},None,lambda *a:None,lambda:False)
   before={t['id']:(Path(tmp)/(t['id']+'.png')).read_bytes() for t in m['tiles']}
   original=len(m['batches']);maxsize=max(l['encoded_image_bytes'] for l in m['batch_locators'])
   # Use an artificial smaller guard to exercise the same production splitter.
   import copy
   singles=copy.deepcopy(m);singles['batches']=[[t['id']] for t in m['tiles']]
   single=repack(tmp,singles)
   limit=max(l['encoded_image_bytes'] for l in single['batch_locators'])+100
   self.assertLess(limit,maxsize)
   m['passes']=[dict(id='primary',field_count=len(m['tiles']),batch_count=original)]
   for field in m['tiles']:field['pass']='primary'
   packed=repack(tmp,m,limit=limit)
   self.assertEqual(len(packed['batches']),packed['passes'][0]['batch_count'])
   self.assertGreater(len(packed['batches']),original)
   self.assertEqual([t for ids in packed['batches'] for t in ids],[t for ids in m['batches'] for t in ids])
   for t,b in before.items():self.assertEqual((Path(tmp)/(t+'.png')).read_bytes(),b)
   for item in packed['batch_locators']:self.assertLessEqual(item['encoded_image_bytes'],limit)
   for ids in packed['batches']:verify_images(tmp,packed,ids)
 def test_single_field_guard(self):
  with tempfile.TemporaryDirectory() as tmp:
   m=prepare_fields(fixture_slide(),tmp,{'mode':'relative','size':100,'output_edge':1024,'detail':False,'batch_size':1},None,lambda *a:None,lambda:False)
   with self.assertRaisesRegex(ValueError,'One field'):repack(tmp,m,limit=1)
