"""Local workspace document. Slide data stays in place. All geometry is level zero."""
import csv
import io
import json
import math
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from copy import deepcopy
from offline import local_path

from pathadinai.slide import Slide
from pathadinai.sources import EXTENSIONS, source_signature, path_key
from pathadinai.protocol import digest

FORMAT = 'pathadin-workspace/1'
LIMIT = 128 * 1024 * 1024


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def empty():
    return dict(format=FORMAT, id=uid(), slides=[], studies=[], results=[])


def check_source(card):
    path = local_path(card['path'])
    if digest(source_signature(path)) != card['stamp']:
        raise ValueError('The slide has changed. Open the original file.')


def open_registered(card):
    check_source(card)
    slide = Slide(card['path'], card['manual'])
    info = slide.info()
    # Scanner library upgrades may change a frame or calibration.
    for key in ('dimensions', 'mpp', 'coordinate_frame'):
        if info[key] != card['info'][key]:
            release(slide)
            raise ValueError('The slide has changed. Open the original file.')
    return slide


def release(slide):
    close = getattr(getattr(slide, 'handle', None), 'close', None)
    if close:
        close()


def register(path, manual=None):
    path = local_path(path)
    if path.suffix.lower() not in EXTENSIONS:
        raise ValueError(f'Unsupported slide type {path.suffix}')
    stamp = digest(source_signature(path))
    slide = Slide(path, manual)
    try:
        info = slide.info()
        card = dict(id=uid(), name=path.stem, path=str(path), stamp=stamp, info=info,
                    manual=manual, case='', regions=[])
        check_source(card)
        return card, slide
    except Exception:
        release(slide)
        raise


def by_id(seq, key):
    return next((s for s in seq if s['id'] == key), None)


def source_key(card):
    return path_key(card['path'])


def bounds(rect, size):
    if len(rect) != 4 or any(type(v) is not int for v in rect):
        raise ValueError('Invalid rectangle')
    x, y, w, h = rect
    if min(x, y) < 0 or min(w, h) <= 0 or x + w > size[0] or y + h > size[1]:
        raise ValueError('Region outside of slide')
    return list(rect)


def add_region(card, rect, name):
    r = dict(id=uid(), name=name[:100], rect=bounds(rect, card['info']['dimensions']))
    card['regions'].append(r)
    return r


def pixel_area(region):
    def area(ring):
        return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1])))/2
    if region.get('polygon'):
        return area(region['polygon'])-sum(area(r) for r in region.get('holes',[]))
    return region['rect'][2]*region['rect'][3]


def size_labels(card, region):
    _, _, w, h = region['rect']
    x, y = card['info']['mpp']
    if not (x and y):
        return {'Width':f'{w:,} px', 'Height':f'{h:,} px', 'Area':f'{pixel_area(region):,} px²'}
    def length(n):
        return f'{n/1000:,.3f} mm' if n >= 1000 else f'{n:,.4g} µm'
    area = x*y*pixel_area(region)
    return {'Width':length(w*x), 'Height':length(h*y),
            'Area': f'{area/1e6:,.4f} mm²' if area >= 10000 else f'{area:,.5g} µm²'}


def snapshot(card, region):
    return dict(slide_id=card['id'], slide_name=card['name'], case=card['case'],
                signature=card['stamp'], region_id=region['id'], region_name=region['name'],
                rect=list(region['rect']), info=card['info'].copy(),
                **{k:deepcopy(region[k]) for k in ('polygon','holes','label','color','revision_of','registration') if k in region})


def analyze(card, region, method, model):
    # A private handle means the viewport and an ongoing measurement have
    # independent lifetimes. No global session or service is started here.
    item = dict(id=uid(), time=now(), method=method, engine='5.2.1', **snapshot(card, region))
    slide = open_registered(card)
    try:
        if method == 'geometry':
            data = dict(metrics=size_labels(card, region), points=[], details={'rect_px':region['rect']})
        else:
            from methods import measure
            data = measure(slide, tuple(region['rect']), method, local_path(model) if model else None,
                           **({'region':region} if region.get('polygon') else {}))
        check_source(card)
        item.update(data)
        encode(item)
        return item
    finally:
        release(slide)


def used(doc, region):
    return any(s['region_id'] == region['id'] for s in
               doc['results'] + [r for p in doc['studies']+doc.get('reader_sets',[]) for r in p['fields']])


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def ensure_room(doc):
    if len(encode(doc))>LIMIT-2*1024*1024:
        raise ValueError('This result would exceed the workspace capacity. Save your data and start a new workspace.')


def write(path, data, doc):
    path = local_path(path)
    for c in doc['slides']:
        original = local_path(c['path'])
        if original == path or (original.suffix.lower() == '.mrxs' and
                                path.is_relative_to(original.with_suffix(''))):
            raise ValueError('Choose a different file to protect the source slide.')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(tmp, path)
        finally:
            stream.close()
            tmp.unlink(missing_ok=True)


def validate(d):
    def require(test):
        if not test:
            raise ValueError('Invalid workspace or unsupported format')
    def string(s):
        return isinstance(s, str) and len(s) <= 8192 and '\x00' not in s
    def pair(values, integer=False, allow_missing=False):
        return isinstance(values, list) and len(values)==2 and all(
            (v is None and allow_missing) or
            (type(v) in ((int,) if integer else (int, float)) and 0<v<2**31) for v in values)
    def collection(key, obj):
        require(isinstance(obj[key], list))
        for item in obj[key]:
            ident = item['id']
            require(string(ident) and ident and ident not in ids)
            ids.add(ident)
            yield item
    require(d['format'] == FORMAT and string(d['id']))
    ids = {d['id']}
    refs = {}
    seen = set()
    for c in collection('slides', d):
        require(all(string(c[k]) for k in ('path','name','case','stamp')))
        p = Path(c['path'])
        local_path(p)
        require(p.is_absolute() and p.suffix.lower() in EXTENSIONS and source_key(c) not in seen)
        seen.add(source_key(c))
        require(c['manual'] is None or pair(c['manual']))
        info = c['info']
        require(pair(info['dimensions'], True) and pair(info['mpp'], allow_missing=True))
        require(string(info['coordinate_frame']) and string(info['mpp_source']))
        if 'bookmarks' in c:
            require(isinstance(c['bookmarks'],list) and len(c['bookmarks'])<=200)
            for b in collection('bookmarks',c):
                require(string(b['name']) and b['name'].strip() and len(b['name'])<=100)
                v=b['view']
                if v is not None:
                    require(isinstance(v,list) and len(v)==3 and
                            all(type(x) in (float,int) and 0<=x<=n for x,n in zip(v,info['dimensions']+[16]))
                            and v[2]>0)
        for r in collection('regions', c):
            require(string(r['name']))
            bounds(r['rect'], info['dimensions'])
            if 'polygon' in r or 'holes' in r:
                from annotations import validate_geometry
                validate_geometry(r,info['dimensions'])
                require(pixel_area(r)>0)
            if 'tubule' in r:
                from tubule_review import validate_metadata
                validate_metadata(r,c)
            refs[r['id']] = snapshot(c, r)
    def check_ref(v):
        ref = refs[v['region_id']]
        require(all(v[k] == ref[k] for k in ('rect','signature','slide_id','info')))
        require(all(v.get(k)==ref.get(k) for k in ('polygon','holes')))
        require(all(string(v[k]) for k in ('slide_name','region_name','case')))
    for p in collection('studies', d):
        require(string(p['name']) and string(p['question']) and string(p['time']))
        require(isinstance(p['fields'], list) and p['fields'])
        for field in p['fields']:
            check_ref(field)
            require(set(field) == set(refs[field['region_id']]))
    history = {}
    for r in collection('results', d):
        check_ref(r)
        require(string(r['time']) and r['method'] in ('geometry','observation','stain','model','analysis'))
        metrics, details, points = r['metrics'], r['details'], r['points']
        require(isinstance(metrics, dict) and 1 <= len(metrics) <= 96 and isinstance(details, dict))
        require(string(r.get('engine','')))
        if 'workflow' in details:
            step=details['workflow']
            require(isinstance(step,dict) and string(step['name']) and string(step['revision']) and
                    type(step['step']) is int and 1<=step['step']<=8 and 'batch_id' in r)
        if 'protocol' in details:
            from analysis_engine import validate_protocol
            validate_protocol(details['protocol'])
        for key in ('mask_png','uncertainty_png','object_mask_png'):
            if key in details:
                require(isinstance(details[key],str) and len(details[key])<=8_000_000)
        require(all(string(k) and (string(v) or type(v) in (float,int)) for k,v in metrics.items()))
        x,y,w,h = r['rect']
        require(isinstance(points,list) and len(points)<=50000 and all(
            isinstance(a,list) and len(a)==2 and all(type(n) in (float,int) and math.isfinite(n) for n in a)
            and x <= a[0] < x+w and y <= a[1] < y+h for a in points))
        if r.get('polygon') and points:
            from slide_canvas import contains
            require(all(contains(r,*a) for a in points))
        if r['method']=='analysis':
            require('protocol' in details)
            require(details['region_id']==r['region_id'] and details['signature']==r['signature'])
        elif r['method']=='geometry':
            require(not points and metrics==size_labels(r,r) and details['rect_px']==r['rect'])
        elif r['method']=='observation':
            require(details['point_count']==len(points) and details['feature'] in metrics)
            if r.get('engine')=='mask-agreement/1':
                from mask_compare import validate_links
                validate_links(r,history)
            if 'gallery' in details:
                from cell_gallery import validate_revision
                validate_revision(r,history)
            if r.get('engine')=='compartments/1':
                from compartments import validate_links
                validate_links(r,history)
        else:
            require(details['method']==r['method'] and list(details['rect'])==r['rect'])
            require(details['source_signature_digest']==r['signature'])
            require(list(details['dimensions'])==r['info']['dimensions'])
            require(details['coordinate_frame']==r['info']['coordinate_frame'])
            mpp = r['info']['mpp']
            require(details['mpp']==(mpp if all(mpp) else None))
            if r['method']=='stain':
                require(metrics['Nuclei']==len(points)==len(details['intensities']))
                require(metrics['DAB positive']==details['summary']['positive_cells'])
                require(metrics['Nuclei']==details['summary']['counted_cells'])
            else:
                from methods import validate_model_result
                validate_model_result(r)
        history[r['id']] = r
    for card in d['slides']:
        if 'layers' in card:
            from layer_stack import validate_layers
            validate_layers(card,history)
    if 'metadata_fields' in d or any('metadata' in card for card in d['slides']):
        from metadata import validate as validate_metadata
        validate_metadata(d)
    if 'mask_training' in d:
        for event in collection('mask_training',d):
            require(string(event['time']) and string(event['model']) and len(event['model'])==24
                    and isinstance(event['summary'],dict) and isinstance(event['inputs'],list) and event['inputs']
                    and event['summary']['model_id']==event['model']
                    and event['summary']['example_ids']==event['inputs']
                    and len(set(event['inputs']))==len(event['inputs'])
                    and all(history[key].get('engine')=='mask-review/1' for key in event['inputs']))
    if 'label_sets' in d or 'learning_runs' in d or 'reserved_slides' in d or any(r.get('engine')=='reference-label/1' for r in d['results']):
        from label_sets import validate as validate_labels
        for key in ('label_sets','learning_runs'):
            if key in d:
                list(collection(key,d))
        validate_labels(d)
    if 'protocols' in d:
        from analysis_engine import validate_protocol
        require(isinstance(d['protocols'],list))
        for protocol in d['protocols']:
            validate_protocol(protocol)
    if d.get('reader_sets'):
        from readers import validate_sets
        validate_sets(d)
    if 'workflows' in d:
        from workflows import validate as validate_workflow
        require(isinstance(d['workflows'],list))
        for workflow in d['workflows']:
            validate_workflow(workflow)
    if 'runs' in d:
        from analysis_engine import validate_protocol
        results={s['id'] for s in d['results']}
        for state in collection('runs',d):
            if state['protocol']['mode']=='workflow':
                from workflows import validate_run
                validate_run(state,history)
            else:
                validate_protocol(state['protocol'])
            require(string(state['name']) and string(state['status']) and string(state['time']))
            require(type(state['planned'])==type(state['completed'])==int)
            require(0<=state['completed']<=state['planned']<=512)
            require(isinstance(state['inputs'],list) and len(state['inputs'])==state['planned'])
            require(all(isinstance(row,dict) and string(row['region']) and string(row['slide']) and
                   (row['model'] is None or row['model'] in state['protocol'].get('models',[])) for row in state['inputs']))
            require(isinstance(state['outputs'],list) and set(state['outputs']).issubset(results))
            require(isinstance(state['errors'],list) and all(0<=e['index']<state['planned'] and
                    all(string(e[key]) for key in ('slide','region','message')) for e in state['errors']))
    return d


def save(path, doc):
    data = encode(validate(doc))
    if len(data) > LIMIT:
        raise ValueError('Workspace exceeds 128 MiB. Export results before continuing.')
    write(path, data, doc)


def load(path):
    path = local_path(path)
    if Path(path).stat().st_size > LIMIT:
        raise ValueError('Workspace exceeds 128 MiB')
    doc = json.loads(Path(path).read_bytes())
    encode(doc)
    return validate(doc)


def regions_geojson(card):
    items = []
    for r in card['regions']:
        x,y,w,h = r['rect']
        corners = [[x,y],[x+w,y],[x+w,y+h],[x,y+h],[x,y]]
        rings=[corners]
        if r.get('polygon'):
            rings=[ring+[ring[0]] for ring in [r['polygon'],*r.get('holes',[])]]
        props=snapshot(card,r)
        props.update(name=r['name'],objectType='annotation')
        if r.get('label'):
            props['classification']={'name':r['label']}
        items.append(dict(type='Feature', id=r['id'], properties=props,
                          geometry={'type':'Polygon', 'coordinates':rings}))
    return encode({'type':'FeatureCollection','features':items})


def results_csv(doc):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['result_id','time_utc','method','case','slide','slide_id','signature',
                     'region','region_id','x_px','y_px','width_px','height_px','mpp_x','mpp_y',
                     'coordinate_frame','metric','value'])
    def safe(x):
        if isinstance(x,str) and x.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + x
        return x
    for v in doc['results']:
        metrics = dict(v['metrics'])
        if v['method']=='analysis':
            from analysis_engine import legacy_sampled, sampling_label
            if legacy_sampled(v):
                metrics['Sampling warning']=sampling_label(v)
        if v['method']=='model' and v['details'].get('detection_filter',{}).get('profile')=='testisai-pyramid-9':
            from ready_models import V9_LABELS
            metrics.update({k:v['details']['counts'][k] for k in V9_LABELS})
            metrics['Minimum score']=v['details']['detection_filter']['minimum_score']
        for metric, val in metrics.items():
            writer.writerow(map(safe,[v['id'], v['time'], v['method'], v['case'], v['slide_name'],
                                     v['slide_id'], v['signature'], v['region_name'], v['region_id'],
                                     *v['rect'], *v['info']['mpp'], v['info']['coordinate_frame'], metric, val]))
    return output.getvalue().encode('utf-8-sig')
