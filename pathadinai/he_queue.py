"""A single local worker, with durable per-observation checkpoints and clock injection."""
import hashlib
import json
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import he_engine, he_imaging
from .he_study import TERMINAL, new_id, read, save_json, valid_id, utc
from .protocol import slide_provenance
from .sources import source_digest


def stamp(slide):
    result = dict(signature=source_digest(slide),dimensions=list(slide.dimensions),mpp=list(slide.mpp))
    # Preserve the registration stamp of existing studies. iSyntax is new and
    # requires the same reader and calibration source throughout the study.
    provenance = slide_provenance(slide)
    if provenance['coordinate_frame']=='isyntax_uncropped_level_zero':
        result.update(provenance)
    return result


def result_brief(result):
    keys=['status','diagnosis','evidence_status','technical_status','reason','stage','resolved_model','model_version_changed',
          'invalid_reference','automatic_fail','calls','plan_hash','started_at','finished_at','synthetic']
    return {k:result[k] for k in keys if k in result}


def failure(reason,stage='preparation'):
    return dict(status='technical_failure',technical_status='technical_failure',stage=stage,
                diagnosis=None,evidence_status=None,calls=0,reason=str(reason)[:900],coverage={},evidence=[])


def _saved_attempts(run_dir):
    """Keep the request budget charged even if the image checks fail on resume."""
    journal=run_dir/'attempts.jsonl'
    pending=run_dir/'inflight.json'
    count=0
    last=None
    if journal.exists():
        with journal.open('rb') as stream:
            for count,last in enumerate(stream,1):
                pass
    if pending.exists():
        # A crash can leave the pending record alongside its completed receipt.
        try:
            completed=last and json.loads(last)['attempt_id']==read(pending)['attempt_id']
        except (ValueError,TypeError,KeyError):
            completed=False
        if not completed:count+=1
    return count


class Queue:
    def __init__(self,store,get_slide,mask_store,clock=None,engine=None):
        self.db=store
        self.get_slide=get_slide
        self.masks=mask_store
        self.now=clock or (lambda:datetime.now(timezone.utc))
        self.engine=engine or he_engine.execute
        # Only the in-process test suite injects these two dependencies.
        self.test_case=None
        self.test_transport=None
        self.workers={}
        self.cancel={}
        self.serial=threading.Lock()

    def case(self,d,cid):
        row=next((c for c in d['cases'] if c['case_id']==cid and c['cohort']==d['cohort']),None)
        if not row:raise ValueError('Case outside this cohort.')
        return row

    def slide(self,d,cid):
        c=self.case(d,cid)
        if not c.get('slide_id'):raise ValueError('No matching slide registered for '+cid)
        slide=self.get_slide(c['slide_id'])
        if stamp(slide)!=c.get('stamp'):raise ValueError('Slide or calibration changed. Re-register this study.')
        return slide

    def manifest(self,sid,cid,rev=None):
        state=self.db.state(sid)
        pv=state['prepared'].get(cid)
        if not pv:raise ValueError('Prepare this case first.')
        rev=rev or pv['revision']
        entry=next((item for item in pv['history'] if item['revision']==rev),None)
        if not entry:raise ValueError('Unknown image revision.')
        folder=self.db.folder(sid)/'images'/valid_id(rev,'[a-f0-9]{32}')
        m=read(folder/'manifest.json')
        if m['fingerprint']!=entry['fingerprint']:raise ValueError('Manifest fingerprint mismatch.')
        he_imaging.verify_manifest(m)
        return folder,m

    def prepare_one(self,sid,cid,force=False):
        d=self.db.definition(sid);p=d['snapshot']['protocol']
        c=self.case(d,cid);s=self.db.state(sid)
        old=s['prepared'].get(cid)
        if old and not force and cid not in s.get('preparation_errors',{}):return old
        slide=self.slide(d,cid)
        try:mask=self.masks.load(c['slide_id'])
        except FileNotFoundError:raise ValueError('Detect tissue and save a reviewed mask before planning.') from None
        if not mask.metadata['reviewed']:raise ValueError('Review the tissue mask and save it first.')
        views=[d['design']['primary_view'],*d['design'].get('comparison_views',[])]
        plan=self.db.plan(sid)
        if plan:
            required={o['view'] for o in plan['observations'] if o['case_id']==cid}
            if required:views=[v for v in views if v in required]
        rev=new_id()
        folder=self.db.folder(sid)/'images'/rev
        # A rejected field or disk error can occur after writing many PNGs.
        # Keep a partial revision private to this operation and discard on failure.
        folder.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
            staging=Path(temp)/rev
            m=he_imaging.prepare(slide,mask,p,staging,s['codes'][cid],views,d['models'])
            staging.rename(folder)
        summary=dict(revision=rev,mask_revision=mask.metadata['revision'],fingerprint=m['fingerprint'],at=utc(),
                     views={v:dict(fields=len(m['views'][v]['field_ids']),batches=len(m['views'][v]['batches']),
                                   calls=m['views'][v]['planned_calls'],plan_hash=m['views'][v]['plan_hash']) for v in views})
        with self.db.lock:
            st=self.db.state(sid)
            history=st['prepared'].get(cid,{}).get('history',[])
            st['prepared'][cid]=dict(**summary,history=history+[summary])
            st.get('preparation_errors',{}).pop(cid,None)
            self.db.commit(sid,st,'prepared',case_id=cid,revision=rev)
            return st['prepared'][cid]

    def _record_preparation_error(self,sid,cid,exc):
        with self.db.lock:
            st=self.db.state(sid)
            st.setdefault('preparation_errors',{})[cid]=str(getattr(exc,'detail',exc))[:700]
            self.db.commit(sid,st,'preparation_error',case_id=cid)

    def usage(self,d,plan,state):
        estimates={m['id']:m.get('estimate_per_call') for m in d['models']}
        used=pred=missing=0
        billed=forecast=0.
        for r in plan['observations']:
            key=r['run_id']
            n=state['results'].get(key,{}).get('calls',0)
            used+=n
            est=estimates[r['model_id']]
            billed+=n*(est or 0)
            item=state['prepared'].get(r['case_id'],{}).get('views',{}).get(r['view'])
            if item:pred+=item['calls'];forecast+=item['calls']*(est or 0)
            else:missing+=1
        return dict(calls=used,planned_calls=pred,missing_plans=missing,cap=d['max_calls'],
                    estimated_cost=None if None in estimates.values() else billed,
                    forecast_cost=None if None in estimates.values() or missing else forecast,
                    cost_cap=d['cost_cap'])

    def next_due(self,plan,s,interval):
        """Freeze order per case/model across views as well as across rereads."""
        seen={};blocked=set();dates={};first=None
        now=self.now()
        for row in plan['observations']:
            rid=row['run_id'];group=(row['case_id'],row['model_id'])
            if group in blocked:continue
            if s['results'].get(rid,{}).get('status') in TERMINAL:
                when=s['schedule'].get(rid,{}).get('completed')
                if when:seen[group]=datetime.fromisoformat(when)
                continue
            blocked.add(group)
            due=seen[group]+timedelta(hours=interval) if group in seen else now
            if due<=now:
                if first is None:first=row
            else:dates[rid]=due.isoformat()
        return first,dates

    def step(self,sid,*,allow_network=False,pause=None):
        d=self.db.definition(sid)
        if d['synthetic'] and self.test_transport is None:
            raise ValueError('Test records cannot be run in this installation.')
        if not d['synthetic'] and not allow_network:raise ValueError('A live queue needs explicit authorisation.')
        plan=self.db.plan(sid)
        if not plan:raise ValueError('Freeze a plan before running.')
        p=d['snapshot']['protocol']
        s=self.db.state(sid)
        row,dates=self.next_due(plan,s,p['inference']['min_interval_hours'])
        if not row:
            with self.db.lock:
                s=self.db.state(sid)
                s['due']=dates
                s['queue']='waiting' if dates else 'complete'
                self.db.commit(sid,s)
            return 'waiting' if dates else 'complete'
        rid=row['run_id'];cid=row['case_id'];mid=row['model_id']
        model=next(m for m in d['models'] if m['id']==mid)
        usage=self.usage(d,plan,s)
        remaining=d['max_calls']-usage['calls']
        if d['cost_cap'] is not None:
            remaining=min(remaining,math_floor((d['cost_cap']-usage['estimated_cost'])/model['estimate_per_call']))
        previous=s['results'].get(rid,{})
        slot=s['schedule'].get(rid,{})
        saved=s['prepared'].get(cid)
        revision=slot.get('revision') or (saved or {}).get('revision')
        if cid in s.get('preparation_errors',{}) and not slot.get('revision'):
            revision=None
        if not revision and cid not in s.get('preparation_errors',{}):
            raise ValueError('Run local preflight and review the images for every selected case before sending.')
        with self.db.lock:
            s=self.db.state(sid);s['due']=dates
            s['schedule'][rid]=dict(revision=revision,started=slot.get('started') or self.now().isoformat())
            s['current']=rid
            self.db.commit(sid,s,'reading_started',run_id=rid)
        run_dir=self.db.folder(sid)/'runs'/rid
        if not revision:
            result=failure(s['preparation_errors'][cid])
        elif remaining<=0:
            with self.db.lock:
                st=self.db.state(sid);st['queue']='budget exhausted';st['current']=None
                self.db.commit(sid,st,'budget_exhausted')
            return 'budget exhausted'
        else:
            try:
                self.slide(d,cid)
                folder,manifest=self.manifest(sid,cid,revision)
                result=self.engine(p,manifest,folder,row['view'],model,run_dir,
                     transport=self.test_transport(p) if d['synthetic'] else None,allow_network=allow_network and not d['synthetic'],
                     max_calls=remaining+previous.get('calls',0),pause=pause,
                     known_foreign_ids={hashlib.sha256(code.encode()).hexdigest()[:16] for key,code in s['codes'].items() if key!=cid})
            except (OSError,ValueError) as exc:result=failure(str(exc),'integrity')
        if result['status']=='technical_failure':
            result['calls']=max(result.get('calls',0),previous.get('calls',0),_saved_attempts(run_dir))
        result.update(run_id=rid,revision=revision,synthetic=d['synthetic'])
        with self.db.lock:
            state=self.db.state(sid)
            record=state['schedule'][rid]
            if result['status'] in TERMINAL:
                record['completed']=self.now().isoformat()
            entry=result_brief(result)
            entry['revision']=revision
            if result['status']=='classified' and row['primary']:
                entry['evidence']=result.get('evidence',[])
                entry['explanation']=result.get('explanation','')
                entry['uncertainty']=result.get('uncertainty','')
            prior=[state['results'].get(r['run_id'],{}) for r in plan['observations'] if r['model_id']==mid and r['case_id']==cid]
            previous_versions={r.get('resolved_model') for r in prior if r.get('resolved_model')}
            entry['version_deviation']=bool(result.get('model_version_changed') or
               (result.get('resolved_model') and any(v!=result['resolved_model'] for v in previous_versions)))
            entry['revision_deviation']=any(r.get('revision') and r['revision']!=revision for r in prior)
            state['results'][rid]=entry
            state['calls']=sum(r.get('calls',0) for r in state['results'].values())
            state['current']=None
            save_json(run_dir/'reading.json',result)
            self.db.commit(sid,state,'reading_saved',run_id=rid,status=result['status'])
        return result['status']

    def start(self,sid,mode,confirm=False):
        if mode not in ('prepare','run'):raise ValueError('Choose a local preflight or a reading queue.')
        with self.db.lock:
            d=self.db.definition(sid);state=self.db.state(sid)
            if self.active(sid):raise ValueError('This queue is already running.')
            if state['revealed']:raise ValueError('Study already unblinded.')
            if mode=='run' and d['synthetic'] and self.test_transport is None:
                raise ValueError('Test records cannot be run in this installation.')
            if mode=='run':
                if not confirm:raise ValueError('Explicit run confirmation required.')
                plan=self.db.plan(sid)
                if not plan:raise ValueError('Freeze the plan first.')
                if any(c not in state['prepared'] and c not in state.get('preparation_errors',{}) for c in plan['selection']['primary']):
                    raise ValueError('Run local preflight first. Check each selected slide and its reviewed mask.')
                if set(plan['selection']['primary']) & state['prepared'].keys() & state.get('preparation_errors',{}).keys():
                    raise ValueError('A revised preflight failed. Repair it before starting a new reading.')
                if not d['synthetic']:
                    from .adapters import configured
                    if any(not configured()[m['provider']]['configured'] for m in d['models']):
                        raise ValueError('Configure all selected providers before starting a live reading.')
            event=threading.Event()
            state.update(queue='preparing' if mode=='prepare' else 'running',last_error=None,current=None)
            self.db.commit(sid,state,'start_'+mode,external=mode=='run' and not d['synthetic'])
            self.cancel[sid]=event
            worker=threading.Thread(target=self._worker,args=(sid,mode,event),daemon=True)
            self.workers[sid]=worker;worker.start()

    def active(self,sid):
        return sid in self.workers and self.workers[sid].is_alive()

    def pause(self,sid):
        with self.db.lock:
            if sid in self.cancel:self.cancel[sid].set()
            s=self.db.state(sid)
            s['queue']='pausing' if self.active(sid) else 'paused'
            self.db.commit(sid,s,'pause_requested')

    def _worker(self,sid,mode,event):
        status='paused';error=None
        try:
            if mode=='prepare':
                d=self.db.definition(sid);plan=self.db.plan(sid)
                selected=plan['selection']['primary'] if plan else list(self.db.state(sid)['codes'])
                for cid in selected:
                    if event.is_set():break
                    try:
                        with self.serial:self.prepare_one(sid,cid)
                    except Exception as exc:self._record_preparation_error(sid,cid,exc)
                else:status='preflight complete'
            else:
                while not event.is_set():
                    with self.serial:
                        if event.is_set():break
                        status=self.step(sid,allow_network=True,pause=event.is_set)
                    if status=='waiting':
                        if event.wait(30):break
                    elif status in ('complete','paused','budget exhausted'):break
        except Exception as exc:
            status='interrupted';error=str(getattr(exc,'detail',exc))[:700]
        finally:
            with self.db.lock:
                s=self.db.state(sid)
                s.update(queue='paused' if event.is_set() else status,last_error=error,current=None)
                self.db.commit(sid,s,'queue_stopped',status=s['queue'])


def math_floor(v):
    import math
    return math.floor(v+1e-10)
