"""H&E coordinator routes. Reviewer links use a separate response contract."""
from pathlib import Path
import csv
import hashlib
import io
import json
import re
import threading
from functools import wraps

import yaml
from fastapi import HTTPException, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import ValidationError
from starlette.background import BackgroundTask

from . import he_analysis, he_engine, he_export
from .he_protocol import (ResearchProtocol, STAGES, parse_text, validate, templates, warnings_for,
                          VERSION)
from .he_queue import Queue, stamp
from .he_study import ResearchStore, COLUMNS, registry_rows, parse_csv, valid_id, read, TERMINAL
from .protocol import digest


def checked(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        try:return fn(*args,**kwargs)
        except ValidationError as exc:
            fields=exc.errors(include_input=False,include_url=False)
            raise HTTPException(422,' • '.join('.'.join(map(str,e['loc']))+' '+e['msg'] for e in fields[:5])) from exc
        except (FileNotFoundError,PermissionError) as exc:
            raise HTTPException(404,'Required local file is unavailable. Check the slide, saved mask and file links.') from exc
        except (ValueError,TypeError,KeyError,IndexError,csv.Error) as exc:
            raise HTTPException(400,str(exc)[:800]) from exc
    return wrapped


def _reader_guard(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        try:return fn(*args,**kwargs)
        except (OSError,ValueError,HTTPException,KeyError,TypeError,IndexError) as exc:
            if isinstance(exc,ValueError) and str(exc).startswith(('Select a valid','Choose a reference','Select pass','Complete the rubric','Empty evidence','Incomplete evidence','Check the claim','A comment','Comment must')):
                raise HTTPException(422,str(exc)) from exc
            raise HTTPException(404,'Review or requested field unavailable.') from exc
    return wrapped


def image_response(folder,manifest,fid):
    valid_id(fid)
    record=manifest['fields'].get(fid)
    if not record:raise ValueError('Field not found.')
    raw=(folder/(fid+'.png')).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError('Image integrity check failed.')
    return Response(content=raw,media_type='image/png')


def install(app, data, base, token, get_slide, open_slide, OpenInput, masks, provider_config, evict=None):
    db=ResearchStore(data)
    def study_slide(sid):
        slide=get_slide(sid)
        if evict:evict(sid)
        return slide
    q=Queue(db,study_slide,masks)
    app.state.he_store=db;app.state.he_queue=q
    for study in db.studies():
        sid=study['id'];s=db.state(sid)
        if s['queue'] in ('waiting','running','preparing','pausing'):
            s['queue']='interrupted';s['current']=None
            db.commit(sid,s,'restart_requires_explicit_resume')

    @app.get('/protocols',response_class=HTMLResponse)
    def protocols():
        return (base/'static/he.html').read_text(encoding='utf-8').replace('__SESSION_TOKEN__',token)

    @app.get('/api/he/catalog')
    @checked
    def catalog():
        studies=[{k:d[k] for k in ('id','name','created_at','synthetic','cohort')} for d in db.studies()]
        registry=read(Path(data)/'slides.json') if (Path(data)/'slides.json').is_file() else {}
        fixtures=(db.base/'fixtures').resolve()
        slides=[dict(id=k,name=v['name']) for k,v in registry.items() if v.get('path') and not Path(v['path']).resolve().is_relative_to(fixtures)]
        options={'test_fixture':True} if q.test_case and q.test_transport else {}
        return dict(**options,templates=templates(),frozen=db.profiles.all(),studies=sorted(studies,key=lambda x:x['created_at'],reverse=True),
                    columns=COLUMNS,slides=slides,providers=provider_config(),design=he_analysis.example_design(),
                    protocol_schema=ResearchProtocol.model_json_schema(),app_version=VERSION)

    @app.post('/api/he/protocol')
    @checked
    def protocol(body:dict):
        action=body['action']
        p=parse_text(body['text']) if action=='import' else validate(body['protocol'])
        warnings=warnings_for(p,body.get('previous'))
        if action=='freeze':
            if warnings and not body.get('confirm_warnings'):raise ValueError('Check prompt labels first. '+' '.join(warnings))
            if p['organ']=='Specify organ':raise ValueError('Enter the study organ before freezing.')
            return db.profiles.freeze(p)
        if action=='export':
            if body.get('format')=='yaml':return dict(text=yaml.safe_dump(p,allow_unicode=True,sort_keys=False))
            return dict(text=json.dumps(p,ensure_ascii=False,indent=2))
        if action not in ('import','validate'):raise ValueError('Unknown protocol action.')
        return dict(protocol=p,hash=digest(p),warnings=warnings,schemas=he_engine.schemas(p))

    @app.post('/api/he/design')
    @checked
    def design_check(body:dict):
        design=body.get('design') or he_analysis.example_design()
        quota=design.get('quotas',{}).get('primary',{})
        if not isinstance(quota,dict) or not quota or any(type(n)!=int or not 0<=n<=10000 for n in quota.values()) or sum(quota.values())>10000:
            raise ValueError('Specify nonnegative primary quotas for up to 10,000 cases.')
        cases=[]
        for key,n in quota.items():
            cols=design.get('strata') or ['reference']
            parts=key.split('|')
            if len(cols)!=len(parts):raise ValueError('Quota keys must match the chosen strata.')
            if type(n)!=int or n<0:raise ValueError('Expected nonnegative quota counts.')
            for i in range(n):cases.append(dict(case_id='test'+str(len(cases)),**dict(zip(cols,parts))))
        count=body.get('model_count',3)
        if type(count)!=int or not 1<=count<=16:raise ValueError('Choose 1–16 models.')
        plan=he_analysis.make_plan('synthetic-plan',cases,[{'id':'m'+str(i)} for i in range(count)],design,count_only=True)
        return dict(synthetic=True,counts=plan['counts'],overlap=plan['selection']['overlap_count'],
                    calls=0,generator=plan['selection'].get('generator_version'))

    def create_cases(body):
        stamps={}
        mode=body['mode']
        if mode=='synthetic':
            if q.test_case is None or q.test_transport is None:
                raise ValueError('Choose a registered slide or CSV registry.')
            rows=q.test_case(db,open_slide,OpenInput,get_slide,masks,body)
        elif mode=='single':
            rows=[body['case']]
        elif mode=='registry':
            rows=parse_csv(body['registry'],COLUMNS,['case_id','patient_id','source','material'])
        else:raise ValueError('Unknown registry mode.')
        rows=registry_rows(rows)
        links={};seen=set()
        if body.get('links') and mode=='registry':
            for entry in parse_csv(body['links'],['file_key','path'],['file_key','path']):
                key=valid_id(entry['file_key'])
                if key in links:raise ValueError('Repeated file key in linkage table.')
                links[key]=entry['path']
        for c in rows:
            if c['cohort']!=body['cohort']:continue
            if c.get('slide_id') and c.get('file_key'):raise ValueError('Specify a slide_id or file_key, not both.')
            override=[c['mpp_x'],c['mpp_y']] if c.get('mpp_x') else None
            if not c.get('slide_id'):
                if c.get('file_key') not in links:raise ValueError('Missing local file link for '+c['case_id'])
                file=Path(links[c['file_key']]).resolve()
                if file.is_relative_to((db.base/'fixtures').resolve()):raise ValueError('Test images cannot enter research studies.')
                c['slide_id']=open_slide(OpenInput(path=str(file),manual_mpp=override))['id']
            sid=c['slide_id'];obj=get_slide(sid)
            if mode!='synthetic' and Path(obj.path).resolve().is_relative_to((db.base/'fixtures').resolve()):
                raise ValueError('Test images cannot enter real studies.')
            identity=Path(obj.path).resolve()
            if identity in seen:raise ValueError('One source file was assigned to multiple cases.')
            seen.add(identity)
            if obj.pixel_only or not all(obj.mpp):
                raise ValueError('Missing physical calibration. Enter verified X and Y spacings and reopen the slide.')
            if override and any(abs(a-b)>max(a,b)*.001 for a,b in zip(override,obj.mpp)):
                raise ValueError('Registry and slide calibration disagree. Reopen with checked MPP values.')
            if obj.mpp_source=='manual override' and not c.get('calibration_source'):
                raise ValueError('Document the source of the manual calibration for '+c['case_id'])
            c['calibration_source']=c.get('calibration_source') or obj.mpp_source
            c['mpp_x'],c['mpp_y']=obj.mpp
            stamps[c['case_id']]=stamp(obj)
            if evict and mode=='registry':evict(sid)
        return rows,stamps

    @app.post('/api/he/studies')
    @checked
    def create(body:dict):
        body.setdefault('cohort','pilot' if body['mode']=='synthetic' else 'main')
        snap=db.profiles.get(body['profile_hash'])
        if body['mode']=='synthetic':
            if q.test_case is None or q.test_transport is None:
                raise ValueError('Choose a registered slide or CSV registry.')
            body['cohort']='pilot'
            if not body.get('models'):
                body['models']=[dict(id='offline',provider='openai',model='offline-transport')]
        else:
            if any(m.get('model')=='offline-transport' for m in body.get('models',[])):
                raise ValueError('Choose a real model identifier for a slide study.')
        rows,stamps=create_cases(body)
        sid=db.create(body['name'],snap['hash'],rows,body['models'],body['design'],cohort=body['cohort'],
                      synthetic=body['mode']=='synthetic',max_calls=body['max_calls'],cost_cap=body.get('cost_cap'),stamps=stamps)
        return dict(id=sid)

    @app.get('/api/he/studies/{sid}')
    @checked
    def status(sid:str):
        with db.lock:
            d=db.definition(sid);s=db.state(sid);plan=db.plan(sid)
        authorized=s['revealed']
        cases=[]
        for c in d['cases']:
            cid=c['case_id']
            if c['cohort']!=d['cohort']:continue
            key=c['slide_id'];ref=s['references'].get(cid,{})
            prepared=s['prepared'].get(cid)
            try:
                directory=masks.folder(key)
                rev=valid_id(read(directory/'latest.json')['revision'],'[a-f0-9]{32}')
                meta=read(directory/(rev+'.json'))
                mask_info=dict(reviewed=meta['reviewed'],revision=meta['revision'],fraction=meta['selected_fraction'])
            except (OSError,ValueError):mask_info=None
            cases.append(dict(case_id=cid,slide_id=key,mask=mask_info,source=c['source'],material=c['material'],
                              mpp=[c['mpp_x'],c['mpp_y']],calibration=c['calibration_source'],
                              reference=ref.get('locked') if authorized else None,reference_locked=bool(ref.get('locked')),
                              initial_readings=len(ref.get('reads',{})),dispute=ref.get('dispute',False),
                              prepared=prepared,preparation_error=s.get('preparation_errors',{}).get(cid)))
        records=he_export.rows(d,s,plan) if plan else []
        for record in records:
            record.pop('blind_code',None)
            rid=record['run_id'];ev=s['evidence'].get(rid,{})
            record.update(review_count=len(ev.get('reads',{})),dispute=ev.get('dispute',False),
                          current=rid==s.get('current'))
            if not authorized:
                for k in ('rating1','rating2','ref1','ref2','human_evidence'):record.pop(k,None)
        return dict(id=sid,name=d['name'],snapshot=d['snapshot'],design=d['design'],models=d['models'],synthetic=d['synthetic'],
                    cohort=d['cohort'],cases=cases,queue=s['queue'],active=q.active(sid),error=s.get('last_error'),
                    counts=plan['counts'] if plan else None,overlap=plan['selection']['overlap_count'] if plan else None,
                    usage=q.usage(d,plan,s) if plan else None,records=records,revealed=authorized,
                    assigned={k:v['reader'] for k,v in s['readers'].items()},mappings=s['mappings'],
                    excluded=len(d['cases'])-len(cases),call_cap=d['max_calls'])

    @app.post('/api/he/studies/{sid}/actions')
    @checked
    def action(sid:str,body:dict):
        d=db.definition(sid);op=body['action']
        if op=='pause':q.pause(sid)
        elif op=='reader':
            uid=db.issue(sid,body['task'],body['slot'],body['reader'])
            return dict(url='/he-reader/'+sid+'/'+uid)
        elif op in ('prepare','run'):
            if op=='run' and not d['synthetic'] and body.get('permission')!='SEND APPROVED IMAGES':
                raise ValueError('Verify the exact plan and authorise external image processing explicitly.')
            q.start(sid,op,body.get('confirmed') is True)
        elif op=='freeze':
            plan=db.freeze_plan(sid)
            return dict(counts=plan['counts'],overlap=plan['selection']['overlap_count'],hash=digest(plan))
        elif op=='preview':
            if q.active(sid) or db.state(sid)['revealed']:raise ValueError('Pause active jobs before preparing a new revision.')
            cid=body['case_id']
            q.case(d,cid)
            try:
                with q.serial:return q.prepare_one(sid,cid,force=bool(body.get('new_revision')))
            except Exception as exc:
                q._record_preparation_error(sid,cid,exc)
                raise
        elif op=='unblind':db.unblind(sid)
        elif op=='recode':db.recode(sid,body['version'],body['table'])
        elif op=='analyse':
            inputs=he_export.analysis_input(d,db.state(sid),db.plan(sid),body.get('mapping') or None)
            return he_analysis.analysis(**inputs)
        else:raise ValueError('Unknown study operation.')
        return {'ok':True}

    @app.get('/api/he/studies/{sid}/manifest/{cid}')
    @checked
    def manifest(sid:str,cid:str,revision:str|None=None):
        d=db.definition(sid);q.slide(d,cid)
        return q.manifest(sid,cid,revision)[1]

    @app.get('/api/he/studies/{sid}/field/{cid}/{fid}')
    @checked
    def image(sid:str,cid:str,fid:str,revision:str|None=None):
        folder,m=q.manifest(sid,cid,revision)
        return image_response(folder,m,fid)

    @app.get('/api/he/studies/{sid}/result/{rid}')
    @checked
    def result(sid:str,rid:str):
        valid_id(rid,'[a-f0-9]{32}')
        directory=db.folder(sid)/'runs'/rid
        result=read(directory/'reading.json')
        if (directory/'reports.json').exists():result['reports']=read(directory/'reports.json')
        if (directory/'attempts.jsonl').exists():
            result['attempts']=[{k:v for k,v in json.loads(line).items() if k not in ('raw','system','user','prompt','provider_body')}
                                 for line in (directory/'attempts.jsonl').read_text(encoding='utf-8').splitlines()]
        return result

    @app.post('/api/he/studies/{sid}/export')
    @checked
    def export(sid:str,body:dict):
        private=body.get('private') is True
        if private and body.get('confirmed') is not True:raise ValueError('Confirm private export with images.')
        if q.active(sid):raise ValueError('Pause the study before exporting a snapshot.')
        path=he_export.archive(db,sid,private,body.get('mapping') or None)
        return FileResponse(path,media_type='application/zip',filename=path.name,background=BackgroundTask(path.unlink,missing_ok=True))

    @app.get('/he-reader/{sid}/{cap}',response_class=HTMLResponse)
    @_reader_guard
    def reader(sid:str,cap:str):
        db.authorize(sid,cap)
        return (base/'static/he_reader.html').read_text(encoding='utf-8')

    prefix='/api/he-reader/{sid}/{cap}/tasks'

    @app.get(prefix)
    @_reader_guard
    def tasks(sid:str,cap:str):
        user=db.authorize(sid,cap)
        return dict(task=user['task'],adjudication=user['slot']==3,codes=list(db.tasks(sid,user)),synthetic=db.definition(sid)['synthetic'])

    @app.get(prefix+'/{code}')
    @_reader_guard
    def card(sid:str,cap:str,code:str):
        return db.reader_card(sid,db.authorize(sid,cap),code)

    @app.post(prefix+'/{code}')
    @_reader_guard
    def submit(sid:str,cap:str,code:str,body:dict):
        return db.review(sid,cap,code,body)

    def blind_slide(sid,cap,code):
        user=db.authorize(sid,cap)
        if user['task']!='reference':raise ValueError('Forbidden.')
        cid=db.tasks(sid,user).get(code)
        if not cid:raise ValueError('Forbidden.')
        d=db.definition(sid)
        # Deep Zoom requests many tiles on the same slide. Retain the active viewer handle.
        case=q.case(d,cid)
        obj=get_slide(case['slide_id'])
        if stamp(obj)!=case['stamp']:raise ValueError('Slide changed.')
        return obj

    @app.get(prefix+'/{code}/slide.dzi')
    @_reader_guard
    def reader_dzi(sid:str,cap:str,code:str):
        return Response(blind_slide(sid,cap,code).dzi(),media_type='application/xml')

    @app.get(prefix+'/{code}/slide_files/{level}/{coord}.jpeg')
    @_reader_guard
    def reader_tile(sid:str,cap:str,code:str,level:int,coord:str):
        col,row=map(int,coord.split('_'))
        slide=blind_slide(sid,cap,code)
        if min(level,col,row)<0 or level>max(slide.dimensions).bit_length():raise ValueError('Invalid tile.')
        buffer=io.BytesIO()
        slide.deepzoom_tile(level,col,row).convert('RGB').save(buffer,'JPEG',quality=90)
        return Response(buffer.getvalue(),media_type='image/jpeg')

    @app.get(prefix+'/{code}/images/{fid}.png')
    @_reader_guard
    def reader_image(sid:str,cap:str,code:str,fid:str):
        user=db.authorize(sid,cap)
        if user['task']!='evidence':raise ValueError('Forbidden.')
        rid=db.tasks(sid,user).get(code)
        if not rid:raise ValueError('Forbidden.')
        answer=db.state(sid)['results'][rid]
        if not any(fid in item.get('valid_field_ids',[]) for item in answer['evidence']):raise ValueError('Forbidden.')
        obs=next(r for r in db.plan(sid)['observations'] if r['run_id']==rid)
        folder,m=q.manifest(sid,obs['case_id'],answer['revision'])
        return image_response(folder,m,fid)
