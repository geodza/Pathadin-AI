"""Repartition prepared image groups without altering their image pixels."""
import copy,hashlib,io
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from .fields import locator
from .protocol import digest,canonical

LIMIT=18_000_000

def encoded_size(size):
    return 4*((size+2)//3)

def repack(folder,manifest,limit=LIMIT,cancelled=lambda:False):
    folder=Path(folder);m=copy.deepcopy(manifest)
    if not m.get('field_settings'):raise ValueError('Automatic splitting is available for architectural-field runs')
    byid={t['id']:t for t in m['tiles']};aux=m.get('auxiliary_images',[])
    sizes={};details=Counter()
    for item in [m['overview']]+m['tiles']+aux:
        if cancelled():raise InterruptedError('Preparation cancelled')
        data=(folder/(item['id']+'.png')).read_bytes()
        if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('Cached image hash mismatch: '+item['id'])
        sizes[item['id']]=encoded_size(len(data))
        if item is m['overview']:
            with Image.open(io.BytesIO(data)) as source:overview=source.convert('RGB')
        if 'parent_tile_id' in item:
            details[item['parent_tile_id']]+=sizes[item['id']]
    slide=SimpleNamespace(dimensions=m['slide']['dimensions'])
    batches=[];locators=[]
    def add(ids):
        if cancelled():raise InterruptedError('Preparation cancelled')
        data=locator(slide,[byid[t] for t in ids],overview)
        total=sizes['overview']+encoded_size(len(data))+sum(sizes[t]+details[t] for t in ids)
        if total>limit:
            if len(ids)==1:raise ValueError('One field plus context exceeds the image limit. Choose a smaller architectural output size and preview again.')
            mid=len(ids)//2;add(ids[:mid]);add(ids[mid:]);return
        tid=f'locator-{len(batches):06d}';(folder/(tid+'.png')).write_bytes(data)
        batches.append(ids);locators.append({'id':tid,'sha256':hashlib.sha256(data).hexdigest(),'encoded_image_bytes':total})
    for ids in m['batches']:add(ids)
    m['batches']=batches;m['batch_locators']=locators
    if m.get('passes'):
        counts=Counter(byid[ids[0]]['pass'] for ids in batches)
        for item in m['passes']:item['batch_count']=counts[item['id']]
    m['packing']={'method':'split-oversized-only-v1','image_limit_bytes':limit,'original_batch_count':len(manifest['batches']),'actual_batch_count':len(batches)}
    m.pop('fingerprint',None);m['fingerprint']=digest(m)
    (folder/'manifest.json').write_text(canonical(m),encoding='utf-8')
    return m
