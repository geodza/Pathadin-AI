"""Persistent IHC study datasets, independent readers and resumable model experiments."""
import asyncio
import copy
import hashlib
import itertools
import json
import math
import random
import re
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import adapters
from .fields import render, output_size
from .protocol import canonical, digest, same_reader, slide_provenance
from .regions import measurements
from .slide import png
from .study_protocol import (VERSION, SYSTEM, GENERIC_SYSTEM, HER2_RUBRIC, Settings, Freeze, Annotation,
                             Prediction, annotation_summary, validate_prediction)

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def active(s): return [f for f in s['fields'] if not f.get('excluded')]
def field_by_id(s, fid):
    f=next((f for f in s['fields'] if f['id']==fid),None)
    if not f: raise ValueError('Unknown field')
    return f

def grid_candidates(source, settings):
    """Random permutation of a randomly offset non-overlapping grid; not hotspot selection."""
    width,height=source['dimensions'];fw,fh=source['field_pixels']
    rng=random.Random(source['sampling_seed'])
    xs=[x for p in source['polygons'] for x,y in p];ys=[y for p in source['polygons'] for x,y in p]
    left,top=math.ceil(min(xs)),math.ceil(min(ys))
    ox=left+rng.randrange(min(fw,max(1,math.floor(max(xs))-left-fw+1)))
    oy=top+rng.randrange(min(fh,max(1,math.floor(max(ys))-top-fh+1)))
    cells=set()
    for p in source['polygons']:
        xs,ys=zip(*p)
        for row in range(max(0,math.floor((min(ys)-oy)/fh)),math.ceil((max(ys)-oy)/fh)):
            for col in range(max(0,math.floor((min(xs)-ox)/fw)),math.ceil((max(xs)-ox)/fw)):
                x,y=ox+col*fw,oy+row*fh
                if x+fw<=width and y+fh<=height: cells.add((row,col))
                if len(cells)>500000: raise ValueError('Too many grid candidates; enlarge fields or reduce the eligible region')
    cells=sorted(cells);rng.shuffle(cells)
    for index,(row,col) in enumerate(cells):
        if index < source['cursor']: continue
        rect=[ox+col*fw,oy+row*fh,fw,fh];x,y,w,h=rect
        rr=[dict(kind='tissue',points=p) for p in source['polygons']]
        rr += [dict(kind='exclusion',points=p) for p in source['exclusions']]
        rr.append(dict(kind='tumour',points=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]))
        area=measurements(rr,[None,None])['tumour_within_tissue_px2']
        if area >= w*h*(1-1e-9): yield index,rect

def frozen_manifest(s):
    return dict(version=VERSION,settings=s['settings'],sources=s['sources'],fields=s['fields'],
                experiment=s['experiment'],protocol=s['protocol_snapshot'])

class StudyStore:
    def __init__(self, root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.running=set();self.cancelled=set()
        for s in self.iter_studies(skip_invalid=True):
            changed=False
            for call in s['calls'].values():
                if call['status']=='running':
                    call['status']='interrupted';call['error']='App restarted; provider completion is unknown';changed=True
            if s.get('run_status')=='running': s['run_status']='paused';changed=True
            if changed:self.save(s)

    def folder(self, sid):
        if len(sid)!=32 or any(c not in '0123456789abcdef' for c in sid): raise ValueError('Invalid study ID')
        return self.root/sid

    def load(self,sid,full=False):
        try:s=json.loads((self.folder(sid)/'study.json').read_text(encoding='utf-8'))
        except FileNotFoundError:raise ValueError('Study not found')
        if full:
            for rid,aa in s['annotations'].items():
                for fid in list(aa):aa[fid]=self.read_annotation(s,rid,fid)
        return s

    def read_annotation(self,s,rid,fid):
        meta=s['annotations'][rid][fid]
        if 'annotation_file' not in meta:return copy.deepcopy(meta)
        sha=meta['annotation_file']
        if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):raise ValueError('Invalid annotation checksum')
        text=(self.folder(s['id'])/'annotations'/(sha+'.json')).read_text(encoding='utf-8')
        a=json.loads(text)
        if digest(a)!=sha:raise ValueError('Manual annotation checksum mismatch')
        return a

    def save(self,s):
        folder=self.folder(s['id']);folder.mkdir(parents=True,exist_ok=True)
        # Cell lists are immutable, content-addressed sidecars. Progress polling / model
        # calls do not repeatedly parse and rewrite millions of manual cell coordinates.
        snapshot={**s,'annotations':{}}
        for rid,aa in s['annotations'].items():
            snapshot['annotations'][rid]={}
            for fid,a in aa.items():
                if 'points' in a:
                    sha=digest(a);directory=folder/'annotations';directory.mkdir(exist_ok=True)
                    dest=directory/(sha+'.json')
                    if not dest.exists():
                        tmp=directory/(sha+'.tmp');tmp.write_text(canonical(a),encoding='utf-8');tmp.replace(dest)
                    snapshot['annotations'][rid][fid]={k:v for k,v in a.items() if k!='points'}
                    snapshot['annotations'][rid][fid]['annotation_file']=sha
                else:snapshot['annotations'][rid][fid]=a
        path=folder/'study.tmp';path.write_text(canonical(snapshot),encoding='utf-8');path.replace(folder/'study.json')

    def event(self,s,event,**details): s['history'].append(dict(time=now(),event=event,**details))

    def create(self, settings):
        settings=Settings.model_validate(settings).model_dump()
        s=dict(id=uid(),created_at=now(),settings=settings,fields=[],sources=[],readers=[],annotations={},
               reference={},reference_locked=False,history=[],calls={},frozen=False,run_status='idle')
        self.event(s,'created');self.save(s);return s

    def iter_studies(self, *, skip_invalid=False):
        for path in sorted(self.root.glob('*/study.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            try:
                s=self.load(path.parent.name)
                if (not isinstance(s,dict) or s.get('id')!=path.parent.name
                        or not isinstance(s.get('calls'),dict)
                        or not all(isinstance(c,dict) and 'status' in c for c in s['calls'].values())
                        or not isinstance(s.get('settings'),dict)
                        or not {'name','dataset_role'} <= s['settings'].keys()
                        or not {'fields','sources','frozen'} <= s.keys()):
                    raise ValueError('Invalid study record')
            except (OSError,ValueError) as exc:
                if skip_invalid:
                    continue
                # Never bypass patient partition checks when another study is unreadable.
                raise ValueError('Cannot verify pilot/test partitions. Restore the damaged study record.') from exc
            yield s

    def list(self):
        return list(self.iter_studies(skip_invalid=True))

    def add_source(self,sid,slide,body,saved_regions):
        with self.lock:
            s=self.load(sid)
            if s['frozen']:raise ValueError('Dataset is frozen; create another study to change inputs')
            patient=body['patient_id'].strip();marker=body['marker']
            if not patient:raise ValueError('Use a pseudonymous patient ID')
            for other in self.iter_studies():
                if other['id']!=sid and other['settings']['dataset_role']!=s['settings']['dataset_role']:
                    if any(x['patient_id']==patient for x in other['sources']):
                        raise ValueError('This patient already belongs to the other pilot/test partition')
            if any(x['slide_id']==body['slide_id'] for x in s['sources']):
                raise ValueError('This slide is already sampled in this study; use Replace for rejected fields')
            if sum(f['patient_id']==patient and f['marker']==marker for f in active(s))+body['count']>s['settings']['patient_marker_cap']:
                raise ValueError('Patient/marker field quota exceeded')
            selected=[r for r in saved_regions['regions'] if r['id'] in body['region_ids']]
            if len(selected)!=len(set(body['region_ids'])) or not selected:
                raise ValueError('Save and select eligible polygons in the IHC slide workspace first')
            if any(r['kind'] not in {'tumour','tissue','hotspot'} for r in selected):
                raise ValueError('Choose tumour, tissue or hotspot polygons and confirm their eligibility')
            if not body['eligibility_confirmed']:raise ValueError('Confirm the eligible population before sampling')
            cfg=s['settings'];info=slide.info();mpp=info['mpp']
            if cfg['units']=='um' and not all(mpp):raise ValueError('Calibrated MPP is required for physical fields')
            fw,fh=[max(1,round(v/(m if cfg['units']=='um' else 1))) for v,m in zip((cfg['width'],cfg['height']),mpp)]
            source=dict(id=uid(),patient_id=patient,case_id=body['case_id'].strip(),slide_id=body['slide_id'],
                        marker=marker,organ=body['organ'].strip(),stratum=body['stratum'].strip(),
                        dimensions=list(slide.dimensions),mpp=mpp,**slide_provenance(info),field_pixels=[fw,fh],
                        region_revision=saved_regions['revision'],polygons=[r['points'] for r in selected],
                        exclusions=[r['points'] for r in saved_regions['regions'] if r['kind'] in {'exclusion','artifact'}],
                        cursor=0,sampling_seed=digest([cfg['seed'],patient,body['case_id'],marker,len(s['sources'])]))
            if slide.path:
                st=Path(slide.path).stat()
                source['source_file_stat']=dict(bytes=st.st_size,mtime_ns=st.st_mtime_ns,
                    note='File metadata, not a whole-WSI content hash. Exact exported image SHA-256 is recorded per field.')
            else:source['source_file_stat']={'note':'Source path unavailable'}
            fields=self.draw(s,source,slide,body['count'])
            s['sources'].append(source);s['fields'].extend(fields)
            self.event(s,'sampled',source=source['id'],fields=[f['id'] for f in fields]);self.save(s);return s

    def draw(self,s,source,slide,count):
        results=[];folder=self.folder(s['id'])/'images';folder.mkdir(exist_ok=True)
        candidates=list(itertools.islice(grid_candidates(source,s['settings']),count))
        if len(candidates)<count:
            raise ValueError(f'Only {len(candidates)} eligible full fields remain; request fewer fields or enlarge the eligible region')
        # Only newly sampled fields are read. Glass filtering / local counting never select these fields.
        for index,rect in candidates:
            size=output_size(rect,s['settings']['output_edge'])
            if max(size)>8192 or size[0]*size[1]>32_000_000:
                raise ValueError('Native field is too large; create a study with a smaller field or output edge')
            data=png(render(slide,rect,size))
            if len(data)>12_000_000:raise ValueError('Field PNG exceeds the study 12 MB limit; reduce output edge before sampling')
            fid=uid();(folder/(fid+'.png')).write_bytes(data)
            mpp=source['mpp']
            results.append(dict(id=fid,source_id=source['id'],patient_id=source['patient_id'],case_id=source['case_id'],
                marker=source['marker'],organ=source['organ'],stratum=source['stratum'],rect=rect,pixels=list(size),
                physical_um=[rect[2]*mpp[0],rect[3]*mpp[1]] if all(mpp) else None,
                output_mpp=[rect[2]*mpp[0]/size[0],rect[3]*mpp[1]/size[1]] if all(mpp) else None,
                sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),excluded=False,grid_index=index))
            source['cursor']=index+1
            if len(results)==count:return results
        return results

    def exclude(self,sid,fid,reason,slide=None):
        with self.lock:
            s=self.load(sid)
            if s['frozen']:raise ValueError('Exclusions must be decided before freezing, without model results')
            if not reason.strip():raise ValueError('Record an exclusion reason')
            f=field_by_id(s,fid)
            if f['excluded']:raise ValueError('Field was already excluded')
            f['excluded']=True;f['exclusion_reason']=reason
            if slide is not None:
                source=next(x for x in s['sources'] if x['id']==f['source_id'])
                if (not same_reader(source,slide) or source['dimensions']!=list(slide.dimensions)
                        or source['mpp']!=slide.info()['mpp']):
                    raise ValueError('Slide dimensions, reader or calibration changed. Sample a new dataset.')
                recorded=source.get('source_file_stat',{})
                if 'mtime_ns' in recorded:
                    current=Path(slide.path).stat()
                    if recorded['mtime_ns']!=current.st_mtime_ns or recorded['bytes']!=current.st_size:
                        raise ValueError('The source file changed. Sample a new dataset.')
                replacement=self.draw(s,source,slide,1)[0];replacement['replaces']=fid;s['fields'].append(replacement)
            self.event(s,'excluded',field=fid,reason=reason,replaced=slide is not None);self.save(s);return s

    def freeze(self,sid,body):
        experiment=Freeze.model_validate(body).model_dump()
        with self.lock:
            s=self.load(sid)
            if s['frozen']:raise ValueError('Study is already frozen')
            if not active(s):raise ValueError('Add fields before freezing')
            if len(active(s))*len(experiment['models'])*experiment['repeats']>20000:
                raise ValueError('Limit this study to 20,000 planned responses')
            for f in s['fields']:self._image(s,f)
            s['experiment']=experiment;s['frozen']=True;s['frozen_at']=now()
            s['protocol_snapshot']=dict(version=VERSION,system=SYSTEM,her2_rubric=HER2_RUBRIC,
                                       response_schema=Prediction.model_json_schema(),
                                       transport='Provider defaults; OpenAI image detail high, store false. No temperature/seed override. Provider image preprocessing may differ.')
            # Freeze every prompt used in this experiment without changing existing snapshots.
            methods = {f['marker'] for f in active(s)}
            if methods == {'Generic'}:
                s['protocol_snapshot'].update(system=GENERIC_SYSTEM,her2_rubric='')
            elif 'Generic' in methods:
                s['protocol_snapshot']['generic_system']=GENERIC_SYSTEM
                if 'HER2' not in methods:
                    s['protocol_snapshot']['her2_rubric']=''
            s['fingerprint']=digest(frozen_manifest(s))
            for mi,model in enumerate(experiment['models']):
                for f in active(s):
                    for repeat in range(1,experiment['repeats']+1):
                        key=f'{mi}-{f["id"]}-{repeat}'
                        s['calls'][key]=dict(id=key,field_id=f['id'],model_index=mi,repeat=repeat,status='pending',attempts=0)
            self.event(s,'frozen',fingerprint=s['fingerprint']);self.save(s);return s

    def image(self,s,fid):
        return self._image(s,field_by_id(s,fid))

    def _image(self,s,f):
        data=(self.folder(s['id'])/'images'/(f['id']+'.png')).read_bytes()
        if hashlib.sha256(data).hexdigest()!=f['sha256']:raise ValueError('Field image checksum mismatch; restore the original file')
        return data

    def add_reader(self,sid,label,role):
        with self.lock:
            s=self.load(sid)
            if not s['frozen'] or s['reference_locked']:raise ValueError('Add readers after freezing and before locking the reference')
            if not label.strip():raise ValueError('Enter a reader code')
            if role=='reference' and any(r['role']=='adjudicator' for r in s['readers']):
                raise ValueError('Independent reader roster is fixed once an adjudicator has been added')
            if any(r['label'].casefold()==label.strip().casefold() for r in s['readers']):raise ValueError('Reader labels must be unique')
            if role not in {'reference','adjudicator'}:raise ValueError('Unknown reader role')
            reader=dict(id=uid(),label=label.strip(),role=role,key=secrets.token_urlsafe(32))
            ids=[f['id'] for f in active(s)];random.Random(digest([s['settings']['seed'],reader['id']])).shuffle(ids)
            reader['order']=ids;s['readers'].append(reader);s['annotations'][reader['id']]={}
            self.event(s,'reader_added',reader=reader['id'],role=role);self.save(s);return reader

    def reader(self,sid,key):
        if not isinstance(key,str) or not key.isascii():raise ValueError('Invalid reader access key')
        s=self.load(sid);r=next((r for r in s['readers'] if secrets.compare_digest(r['key'],key)),None)
        if not r:raise ValueError('Invalid reader access key')
        return s,r

    def references_complete(self,s):
        rr=[r for r in s['readers'] if r['role']=='reference']
        return len(rr)>=2 and all(s['annotations'][r['id']].get(f['id'],{}).get('locked') for r in rr for f in active(s))

    def reader_view(self,s,r):
        fields=[]
        by_id={f['id']:f for f in s['fields']}
        for fid in r['order']:
            if fid not in by_id:raise ValueError('Unknown field')
            f=by_id[fid]
            fields.append({k:f[k] for k in ('id','marker','organ','pixels','physical_um','output_mpp','sha256')})
        view=dict(study_id=s['id'],fingerprint=s['fingerprint'],reader_id=r['id'],role=r['role'],fields=fields,
                  instructions=s['settings']['instructions'],her2_rubric=s['protocol_snapshot']['her2_rubric'],
                  zero_plus=s['settings']['her2_zero_plus'],annotations={fid:self.read_annotation(s,r['id'],fid) for fid in s['annotations'][r['id']]},
                  reference_locked=s['reference_locked'])
        if r['role']=='adjudicator':
            if not self.references_complete(s):raise ValueError('Both independent reference readings must be locked before adjudication')
            view['independent_readings']={rr['id']:{fid:self.read_annotation(s,rr['id'],fid) for fid in s['annotations'][rr['id']]} for rr in s['readers'] if rr['role']=='reference'}
        return view

    def annotate(self,sid,key,fid,body):
        with self.lock:
            s,r=self.reader(sid,key)
            self.apply_annotation(s,r,fid,body);self.save(s);return s['annotations'][r['id']][fid]

    def apply_annotation(self,s,r,fid,body):
        if s['reference_locked']:raise ValueError('Reference is locked')
        if fid not in r['order']:raise ValueError('Field is not assigned to this reader')
        if r['role']=='adjudicator' and not self.references_complete(s):raise ValueError('Finish independent readings before adjudication')
        old=s['annotations'][r['id']].get(fid,dict(revision=0))
        if old.get('locked'):raise ValueError('This reading is locked; it cannot be overwritten')
        a=Annotation.model_validate(body).model_dump()
        if a['revision']!=old['revision']:raise ValueError('Reading changed elsewhere; reload it before editing')
        f=field_by_id(s,fid);a['summary']=annotation_summary(a,f,s['settings']['her2_zero_plus'])
        if r['role']=='adjudicator' and a['locked'] and not a['note'].strip():raise ValueError('Record the adjudication rationale')
        a['revision']+=1;a['saved_at']=now()
        s['annotations'][r['id']][fid]=a
        self.event(s,'reading_locked' if a['locked'] else 'reading_saved',reader=r['id'],field=fid,revision=a['revision'],
                   annotation_sha256=digest(a))

    def import_readings(self,sid,key,packet):
        with self.lock:
            s,r=self.reader(sid,key)
            if packet.get('fingerprint')!=s['fingerprint'] or packet.get('reader_id')!=r['id']:
                raise ValueError('This return file belongs to another study or reader')
            for fid,body in packet['annotations'].items():
                if fid not in r['order']:raise ValueError('Field is not assigned to this reader')
                if not isinstance(body,dict):raise ValueError('Invalid reading in return file')
                # Offline drafts are backups, not submitted readings. Importing them
                # would advance server revisions behind an offline reader's back.
                if not body.get('locked'):continue
                old=self.read_annotation(s,r['id'],fid) if fid in s['annotations'][r['id']] else None
                # Re-importing the same locked reading is idempotent; changing it is not.
                clean={k:v for k,v in body.items() if k in Annotation.model_fields}
                if old and old.get('locked') and all(old.get(k)==v for k,v in clean.items() if k!='revision'):continue
                self.apply_annotation(s,r,fid,clean)
            self.event(s,'reader_file_imported',reader=r['id']);self.save(s)

    def lock_reference(self,sid):
        with self.lock:
            s=self.load(sid)
            if s['reference_locked']:raise ValueError('Reference already locked')
            if not self.references_complete(s):raise ValueError('At least two independent readers must lock every field')
            references=[r for r in s['readers'] if r['role']=='reference']
            for f in active(s):
                fid=f['id'];aa=[s['annotations'][r['id']][fid] for r in references]
                adjudicated=[(r['id'],s['annotations'][r['id']].get(fid)) for r in s['readers'] if r['role']=='adjudicator']
                adjudicated=[(rid,a) for rid,a in adjudicated if a and a['locked']]
                if len(adjudicated)>1:raise ValueError('Use one adjudicator per field')
                if adjudicated:
                    source_reader,chosen=adjudicated[0];method='adjudicated'
                elif all(a['summary']==aa[0]['summary'] for a in aa[1:]):
                    chosen=aa[0];source_reader=references[0]['id'];method='independent_summary_agreement'
                else:raise ValueError(f'Field {fid[:8]} needs adjudication: independent counts/categories disagree')
                s['reference'][fid]=dict(summary=chosen['summary'],method=method,source_reader_id=source_reader,
                    annotation_revision=chosen['revision'],note=chosen['note'])
            s['reference_locked']=True;s['reference_locked_at']=now()
            self.event(s,'reference_locked',sha256=digest(s['reference']));self.save(s);return s

    def task(self,s,f):
        return dict(stage='ihc_study',marker=f['marker'],organ=f['organ'],image_pixels=f['pixels'],
                    physical_um=f['physical_um'],output_mpp=f['output_mpp'],
                    instructions=s['settings']['instructions'],
                    her2_rubric=s['protocol_snapshot']['her2_rubric'] if f['marker']=='HER2' else None,
                    her2_zero_plus=False if f['marker']=='Generic' else s['settings']['her2_zero_plus'],
                    response_schema=s['protocol_snapshot']['response_schema'])

    def begin(self,sid,cap):
        with self.lock:
            s=self.load(sid)
            if not s['frozen']:raise ValueError('Freeze the dataset and protocol before running models')
            if sid in self.running:raise ValueError('Study is already running')
            if digest(frozen_manifest(s))!=s['fingerprint']:raise ValueError('Frozen manifest changed on disk')
            pending=sum(c['status']=='pending' for c in s['calls'].values())
            if not pending:raise ValueError('No pending requests. Completed, failed and interrupted responses are preserved.')
            if cap<pending:raise ValueError(f'Attempt cap must cover at least {pending} pending responses; allow extra for transport retries')
            config=adapters.configured()
            for m in s['experiment']['models']:
                if not config[m['provider']]['configured']:raise ValueError('API key is not configured for '+m['provider'])
            s['run_status']='running'
            s['launch']=dict(cap=cap,attempts=0,started_at=now());self.event(s,'model_run_started',cap=cap);self.save(s)
            self.running.add(sid);self.cancelled.discard(sid)

    async def run(self,sid,concurrency=2,caller=None):
        caller=caller or adapters.call
        try:
            s=self.load(sid);keys=[k for k,c in s['calls'].items() if c['status']=='pending']
            random.Random(digest([s['fingerprint'],'request-order'])).shuffle(keys)
            # Pull one key per worker instead of queuing up to 20,000 tasks.
            queue=iter((k,s['calls'][k]['model_index']) for k in keys)
            blocked_models=set()
            async def worker():
                for key,model_index in queue:
                    if sid in self.cancelled:return
                    if model_index in blocked_models:continue
                    with self.lock:
                        s=self.load(sid)
                        if sid in self.cancelled or s['launch']['attempts']>=s['launch']['cap']:return
                        if s['calls'][key]['status']!='pending':continue
                        c=s['calls'][key];f=field_by_id(s,c['field_id']);m=s['experiment']['models'][c['model_index']]
                        c['status']='running';c['started_at']=now();self.save(s)
                    def attempt():
                        with self.lock:
                            if sid in self.cancelled:raise InterruptedError('Paused before API request')
                            current=self.load(sid)
                            if current['launch']['attempts']>=current['launch']['cap']:raise InterruptedError('Attempt budget exhausted')
                            current['launch']['attempts']+=1;current['calls'][key]['attempts']+=1;self.save(current)
                    try:
                        data=self._image(s,f);user=canonical(self.task(s,f))
                        snapshot=s['protocol_snapshot']
                        system=snapshot.get('generic_system',snapshot['system']) if f['marker']=='Generic' else snapshot['system']
                        result=await caller(m['provider'],m['model'],system,user,[('field',data)],
                            s['experiment']['max_output_tokens'],lambda:sid in self.cancelled,on_attempt=attempt)
                        c.update(result);c['input_sha256']=f['sha256'];c['prompt_sha256']=digest([system,user])
                        if result.get('error'):raise ValueError(result['error'])
                        raw=result['raw'].strip()
                        if raw.startswith('```') and raw.endswith('```'):raw=raw.split('\n',1)[1].rsplit('```',1)[0].strip()
                        c['prediction']=validate_prediction(json.loads(raw),f['marker'],s['settings']['her2_zero_plus'])
                        c['status']='complete'
                    except InterruptedError as exc:c['status']='interrupted';c['error']=str(exc);c['error_kind']='interrupted'
                    except Exception as exc:
                        c['status']='failed';c['error']=str(exc)[:1500]
                        code=re.search(r'HTTP (400|401|403|404)',str(exc))
                        c['error_kind']='invalid_model_output' if 'raw' in c else 'request_or_image_error'
                        if code:
                            c['error_kind']='provider_HTTP_'+code[1];blocked_models.add(c['model_index'])
                    c['finished_at']=now()
                    with self.lock:
                        current=self.load(sid);c['attempts']=current['calls'][key]['attempts']
                        if c['status']=='interrupted' and not c['attempts']:
                            c=current['calls'][key]
                            c['status']='pending'
                            c.pop('started_at',None)
                        current['calls'][key]=c;self.save(current)
            async with asyncio.TaskGroup() as group:
                for _ in range(max(1,min(concurrency,len(keys)))):
                    group.create_task(worker())
        finally:
            with self.lock:
                self.running.discard(sid)
                s=self.load(sid)
                for c in s['calls'].values():
                    if c['status']=='running':
                        if c['attempts']:
                            c.update(status='interrupted',error_kind='interrupted',finished_at=now(),
                                     error='Request interrupted. Provider completion is unknown.')
                        else:
                            c['status']='pending'
                            c.pop('started_at',None)
                s['run_status']='paused' if any(c['status']=='pending' for c in s['calls'].values()) else 'finished'
                self.event(s,'model_run_stopped',status=s['run_status']);self.save(s)

    def public(self,s):
        out=copy.deepcopy({k:v for k,v in s.items() if k not in {'readers','annotations','reference','calls'}})
        out['readers']=[dict(id=r['id'],label=r['label'],role=r['role'],
                            locked=sum(a.get('locked',False) for a in s['annotations'][r['id']].values())) for r in s['readers']]
        out['calls']=[{k:c[k] for k in ('id','field_id','model_index','repeat','status','attempts','error_kind') if k in c} for c in s['calls'].values()]
        out['references_complete']=self.references_complete(s)
        return out
