"""Private registry, immutable plan and independent blinded reads for H&E."""
from __future__ import annotations

import csv
import io
import json
import re
import secrets
import threading
import uuid
from pathlib import Path

from . import he_analysis
from .he_protocol import ModelSpec, ProtocolStore, FORMAT, VERSION, save_json, utc
from .protocol import digest

TERMINAL={'classified','indeterminate','technical_failure'}
ROLES=('reference','evidence')
COLUMNS=['case_id','patient_id','source','material','scanner','file_key','mpp_x','mpp_y','calibration_source',
         'selection_reason','exclusion_reason','cohort','stratum','protocol_id','slide_id']
ID_RE=r'[A-Za-z0-9][A-Za-z0-9_.-]{0,80}'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def new_id():
    return uuid.uuid4().hex


def valid_id(value,pattern=ID_RE):
    if not isinstance(value,str) or not re.fullmatch(pattern,value):
        raise ValueError('Use short pseudonymous identifiers without spaces or path separators.')
    return value


def parse_csv(text,columns,required):
    if not text or len(text)>12_000_000:raise ValueError('Select a nonempty CSV under 12 MB.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True)
    names=reader.fieldnames or []
    if len(set(names))!=len(names) or not set(required)<=set(names) or set(names)-set(columns):
        raise ValueError('Check CSV headers. Allowed columns are '+', '.join(columns))
    rows=[]
    for row in reader:
        if None in row or any(v is None or len(v)>4096 for v in row.values()):
            raise ValueError(f'Check the column count on CSV row {reader.line_num}.')
        rows.append({k:v.strip() for k,v in row.items()})
    return rows


def registry_rows(rows, pilot_patients=()):
    if not rows or len(rows)>10000:raise ValueError('Supply between 1 and 10,000 registry rows.')
    cases=set(); patients=set(); slide_ids=set(); links=set(); result=[]
    pilots={v.casefold() for v in pilot_patients}
    for r in rows:
        if not isinstance(r,dict) or set(r)-set(COLUMNS):raise ValueError('Unexpected registry fields.')
        row={k:str(v or '').strip() for k,v in r.items()}
        for k in ('case_id','patient_id'):
            valid_id(row.get(k))
        cid=row['case_id'].casefold(); pid=row['patient_id'].casefold()
        cohort=row.get('cohort') or 'main'
        if cohort not in ('main','pilot','excluded'):raise ValueError('Cohort must be main, pilot or excluded.')
        if cid in cases or pid in patients:raise ValueError('Repeated case or patient in registry, including pilot overlap.')
        if cohort=='main' and pid in pilots:raise ValueError('An enrolled patient already belongs to a pilot.')
        cases.add(cid);patients.add(pid)
        if row.get('exclusion_reason'):cohort='excluded'
        if cohort=='excluded' and not row.get('exclusion_reason'):raise ValueError('Document exclusions.')
        row['cohort']=cohort
        if not row.get('source') or not row.get('material'):raise ValueError('Source and material are required.')
        if row.get('slide_id'):
            sid=valid_id(row['slide_id'],'[a-f0-9]{32}')
            if sid in slide_ids:raise ValueError('One slide cannot represent more than one case.')
            slide_ids.add(sid)
        if row.get('file_key'):
            key=valid_id(row['file_key'])
            if key.casefold() in links:raise ValueError('Duplicate slide file key.')
            links.add(key.casefold())
        if row.get('mpp_x') or row.get('mpp_y'):
            try:mpp=[float(row.get(k,'')) for k in ('mpp_x','mpp_y')]
            except (TypeError,ValueError):raise ValueError('Supply both measured MPP values.') from None
            if not all(.001<=v<=100 for v in mpp) or not row.get('calibration_source'):
                raise ValueError('Both MPP values and their calibration source are required.')
            row['mpp_x'],row['mpp_y']=mpp
        result.append(row)
    if not any(r['cohort']!='excluded' for r in result):raise ValueError('No eligible cases.')
    return result


def selection_input(cases, decisions,cohort):
    return [dict(row,reference=decisions.get(row['case_id'],{}).get('locked'))
            for row in cases if row['cohort']==cohort]


def validate_design(protocol, design, models):
    if not isinstance(design,dict):raise ValueError('A sampling design is required.')
    if set(design)-{'primary_view','comparison_views','seed','readings','strata','quotas','fixed'}:
        raise ValueError('Unexpected sampling settings.')
    views=protocol['image_plan']['views']
    if not isinstance(design.get('comparison_views',[]),list) or not {design.get('primary_view'),*design.get('comparison_views',[])}<=views.keys():
        raise ValueError('Only views defined by this protocol can be scheduled.')
    if type(design.get('readings',1))!=int or not 1<=design.get('readings',1)<=protocol['inference']['total_readings_for_repeatability']:
        raise ValueError('Reading count exceeds the frozen protocol.')
    if not isinstance(models,list) or not 1<=len(models)<=16:raise ValueError('Choose 1–16 distinct models.')
    parsed=[ModelSpec.model_validate(m).model_dump(mode='json',exclude_none=True) for m in models]
    if len({m['id'].lower() for m in parsed})!=len(parsed) or len({(m['provider'],m['model']) for m in parsed})!=len(parsed):
        raise ValueError('Duplicate model alias or provider and model ID.')
    return parsed


def initial_state():
    return dict(masks={},prepared={},references={},evidence={},schedule={},results={},log=[],codes={},
                mappings=[],revealed=False,readers={},queue='stopped',calls=0)


class ResearchStore:
    def __init__(self, base):
        self.base=Path(base)/'he-research'
        self.base.mkdir(exist_ok=True,parents=True)
        self.profiles=ProtocolStore(self.base)
        self.lock=threading.RLock()

    def folder(self,sid):
        return self.base/valid_id(sid,'[a-f0-9]{32}')

    def study_ids(self):
        return sorted({p.parent.name for name in ('definition.json','progress.json')
                       for p in self.base.glob('*/'+name)})

    def studies(self):
        # Enrollment must still check every definition for pilot/main overlap.
        for sid in self.study_ids():
            try:
                definition = self.definition(sid)
            except (OSError,ValueError,TypeError,KeyError,RecursionError) as exc:
                raise ValueError('Restore the damaged study definition before checking cohort overlap.') from exc
            yield definition

    def catalog(self, *, restart=False):
        """Isolate damaged records during discovery. Never reset unreadable progress."""
        studies, unavailable = [], []
        for sid in self.study_ids():
            filename = 'definition.json'
            try:
                definition = self.definition(sid)
                item = {k:definition[k] for k in ('id','name','created_at','synthetic','cohort')}
                filename = 'progress.json'
                state = self.state(sid)
                if (not isinstance(state,dict) or
                        any(type(state.get(k)) is not type(v) for k,v in initial_state().items())):
                    raise ValueError('Invalid study progress')
                if restart and state['queue'] in ('waiting','running','preparing','pausing'):
                    state.update(queue='interrupted',current=None)
                    self.commit(sid,state,'restart_requires_explicit_resume')
            except (OSError,ValueError,TypeError,KeyError,RecursionError):
                # Only expose opaque IDs and the file to restore, never clinical data or paths.
                unavailable.append(dict(id=sid if re.fullmatch('[a-f0-9]{32}',sid) else None,file=filename))
                continue
            studies.append(item)
        return sorted(studies,key=lambda x:x['created_at'],reverse=True), unavailable

    def definition(self,sid):
        obj=read(self.folder(sid)/'definition.json')
        if (obj['definition']['id']!=sid or not isinstance(obj['definition']['created_at'],str)
                or digest(obj['definition'])!=obj['hash'] or digest(obj['definition']['snapshot']['protocol'])!=obj['definition']['snapshot']['hash']):
            raise ValueError('Study definition or frozen protocol was modified.')
        return obj['definition']

    def state(self,sid):
        return read(self.folder(sid)/'progress.json')

    def commit(self,sid,state,event=None,**meta):
        if event:state['log'].append(dict(at=utc(),event=event,**meta))
        save_json(self.folder(sid)/'progress.json',state)

    def plan(self,sid):
        path=self.folder(sid)/'plan.json'
        if not path.exists():return None
        obj=read(path)
        if obj['hash']!=digest(obj['plan']):raise ValueError('Study plan integrity check failed.')
        return obj['plan']

    def create(self,name,profile_hash,cases,models,design,*,cohort='main',synthetic=False,max_calls=1000,cost_cap=None,stamps=None):
        with self.lock:
            if cohort not in ('main','pilot'):raise ValueError('Choose main or pilot.')
            snapshot=self.profiles.get(profile_hash)
            protocol=snapshot['protocol']
            models=validate_design(protocol,design,models)
            if not name.strip() or len(name)>140:raise ValueError('Enter a short study name.')
            if type(max_calls)!=int or not 1<=max_calls<=10_000_000:raise ValueError('Invalid study call cap.')
            if cost_cap is not None:
                if not isinstance(cost_cap,(float,int)) or not 0<cost_cap<1e9 or any(m.get('estimate_per_call',0)<=0 for m in models):
                    raise ValueError('A cost cap requires a positive cost estimate for every model.')
            previous={'pilot':set(),'main':set()}
            for study in self.studies():
                if study['synthetic']!=synthetic:continue
                for c in study['cases']:
                    if c['cohort'] in previous:previous[c['cohort']].add(c['patient_id'].casefold())
            cases=registry_rows(cases,previous['pilot'])
            for case in cases:
                if stamps and case['case_id'] in stamps:
                    case['stamp']=stamps[case['case_id']]
            if any(c['cohort']=='pilot' and c['patient_id'].casefold() in previous['main'] for c in cases):
                raise ValueError('Pilot patient already belongs to a main registry.')
            if not any(c['cohort']==cohort for c in cases):raise ValueError('No cases in the chosen cohort.')
            if any(c.get('protocol_id') and c['protocol_id'] not in (protocol['id'],profile_hash) for c in cases):
                raise ValueError('Registry protocol differs from the frozen protocol.')
            sid=new_id()
            definition=dict(id=sid,name=name.strip(),created_at=utc(),snapshot=snapshot,cases=cases,models=models,
                            design=design,cohort=cohort,synthetic=synthetic,max_calls=max_calls,cost_cap=cost_cap,
                            app_version=VERSION,format_version=FORMAT)
            state=initial_state()
            for row in cases:
                if row['cohort']==cohort:
                    state['codes'][row['case_id']]=secrets.token_hex(7)
            self.commit(sid,state,'study_created')
            save_json(self.folder(sid)/'definition.json',dict(definition=definition,hash=digest(definition)))
            return sid

    def freeze_plan(self,sid):
        with self.lock:
            saved=self.plan(sid)
            if saved:return saved
            d=self.definition(sid);s=self.state(sid)
            cases=selection_input(d['cases'],s['references'],d['cohort'])
            if d['cohort']=='main' and not d['synthetic'] and any(not c.get('reference') for c in cases):
                raise ValueError('Lock independent reference diagnoses before freezing a main study.')
            preview=he_analysis.make_plan(sid,cases,d['models'],d['design'],count_only=True)
            if preview['counts']['total']>50000:
                raise ValueError('Split this design into smaller studies. A local study supports 50,000 planned readings.')
            plan=he_analysis.make_plan(sid,cases,d['models'],d['design'])
            plan.update(profile_hash=d['snapshot']['hash'],models=d['models'],created_at=utc(),definition_hash=digest(d),
                        max_calls=d['max_calls'],cost_cap=d['cost_cap'],synthetic=d['synthetic'])
            for row in plan['observations']:
                row['run_id']=new_id()
                row['blind_code']=secrets.token_hex(9)
            save_json(self.folder(sid)/'plan.json',dict(plan=plan,hash=digest(plan)))
            self.commit(sid,s,'plan_frozen',observations=plan['counts']['total'])
            return plan

    def issue(self,sid,task,slot,reader):
        if task not in ROLES or slot not in (1,2,3):raise ValueError('Unknown independent review slot.')
        valid_id(reader)
        with self.lock:
            s=self.state(sid)
            if s['revealed']:raise ValueError('Review is closed after unblinding.')
            if any(v['reader'].casefold()==reader.casefold() and v['slot']!=slot and v['task']==task for v in s['readers'].values()):
                raise ValueError('The two readers and adjudicator must be distinct.')
            key=task+str(slot)
            if key in s['readers'] and s['readers'][key]['reader']!=reader:
                raise ValueError('This slot is assigned to another reader.')
            token=secrets.token_hex(32)
            s['readers'][key]=dict(reader=reader,task=task,slot=slot,capability=digest(token))
            self.commit(sid,s,'reader_link_issued',task=task,slot=slot,reader=reader)
            return token

    def authorize(self,sid,token):
        valid_id(token,'[a-f0-9]{64}')
        state=self.state(sid)
        if not state['revealed']:
            for record in state['readers'].values():
                if secrets.compare_digest(record['capability'],digest(token)):
                    return record
        raise ValueError('Invalid, replaced or closed reader link.')

    def tasks(self,sid,reader):
        d=self.definition(sid);s=self.state(sid)
        task=reader['task'];slot=reader['slot']
        if task=='reference':
            items=[(c['case_id'],s['codes'][c['case_id']]) for c in d['cases'] if c['cohort']==d['cohort']]
            decisions=s['references']
        else:
            plan=self.plan(sid)
            items=[(r['run_id'],r['blind_code']) for r in (plan or {}).get('observations',[])
                   if r['primary'] and s['results'].get(r['run_id'],{}).get('status')=='classified']
            decisions=s['evidence']
        out={}
        for key,code in items:
            entry=decisions.get(key,{})
            if str(slot) in entry.get('reads',{}):continue
            if slot==3 and not entry.get('dispute'):continue
            if entry.get('locked') is not None:continue
            out[code]=key
        return dict(sorted(out.items()))

    def reader_card(self,sid,reader,code):
        key=self.tasks(sid,reader).get(code)
        if not key:raise ValueError('This review is unavailable or already locked.')
        d=self.definition(sid);s=self.state(sid);p=d['snapshot']['protocol']
        base=dict(code=code,task=reader['task'],adjudication=reader['slot']==3,
                  synthetic=d['synthetic'],instructions=p['review']['instructions'],require_comments=p['review']['require_comments'])
        if reader['task']=='reference':
            return dict(base,classes=p['diagnostic_classes'],rules=p['class_rules'],class_mode=p['class_mode'],
                        details=p['class_details'],organ=p['organ'],stain=p['stain'])
        out=s['results'][key]
        # Only the report and resolved original field IDs. No paths, model metadata, scores or prior reviews.
        return dict(base,diagnosis=out['diagnosis'],explanation=out.get('explanation',''),
                    uncertainty=out.get('uncertainty',''),rubric=p['review']['rubric'],
                    evidence=[dict(claim=e['claim'],field_ids=e['field_ids'],
                                   valid_field_ids=e.get('valid_field_ids',[])) for e in out.get('evidence',[])])

    def review(self,sid,token,code,body):
        with self.lock:
            reader=self.authorize(sid,token)
            key=self.tasks(sid,reader).get(code)
            if not key:raise ValueError('This review is unavailable or already locked.')
            s=self.state(sid);p=self.definition(sid)['snapshot']['protocol']
            task=reader['task'];slot=str(reader['slot'])
            label=body.get('rating')
            if not isinstance(label,str) or not label.strip() or label!=label.strip() or len(label)>240:
                raise ValueError('Select a valid diagnosis or rating.')
            checks=[]
            if task=='reference':
                reserved={'indeterminate','technical_failure','technical_error','failed','classified','pending',(p['abstention'] or '').casefold()}
                if (p['class_mode']=='closed' and label not in p['diagnostic_classes']) or label.casefold() in reserved:
                    raise ValueError('Choose a reference class.')
            else:
                if label not in ('pass','fail'):raise ValueError('Select pass or fail.')
                claims=s['results'][key].get('evidence',[])
                checks=body.get('claims',[])
                if not isinstance(checks,list) or len(checks)!=len(claims):
                    raise ValueError('Complete the rubric for every claim.')
                if label=='pass' and not claims:raise ValueError('Empty evidence cannot pass.')
                rubric=p['review']['rubric']
                for check in checks:
                    if not isinstance(check,dict) or set(check)!=set(rubric):raise ValueError('Incomplete evidence assessment.')
                    for name,options in rubric.items():
                        v=check[name]
                        if not isinstance(v,str) or len(v)>2000 or (options!='free_text' and v not in options):
                            raise ValueError('Check the claim rating for '+name)
                        if options=='free_text' and p['review']['require_comments'] and not v.strip():
                            raise ValueError('A comment is required for every claim.')
            group=s['references' if task=='reference' else 'evidence']
            entry=group.setdefault(key,{'reads':{},'locked':None,'dispute':False})
            note=body.get('comment','')
            if not isinstance(note,str) or len(note)>3000:raise ValueError('Comment must be under 3000 characters.')
            entry['reads'][slot]=dict(reader=reader['reader'],at=utc(),rating=label,claims=checks,comment=note)
            if slot=='3':
                entry['locked']=label;entry['dispute']=False;entry['adjudicated']=True
            elif len(entry['reads'])==2:
                if entry['reads']['1']['rating']==entry['reads']['2']['rating']:
                    entry['locked']=label
                else:entry['dispute']=True
            self.commit(sid,s,'signed_review',task=task,key=key,slot=slot,reader=reader['reader'])
            return {'submitted':True}

    def recode(self,sid,version,table):
        valid_id(version)
        if not isinstance(table,dict) or not table or not all(isinstance(k,str) and k.strip() and isinstance(v,str)
                and v.strip() and len(k)<=240 and len(v)<=240 for k,v in table.items()):
            raise ValueError('Supply a mapping of original labels to recoded labels.')
        profile=self.definition(sid)['snapshot']['protocol']
        reserved={'pending','classified','technical_failure','technical_error','failed','indeterminate',(profile['abstention'] or '').casefold()}
        if any(k!=k.strip() or v!=v.strip() or k.casefold() in reserved or v.casefold() in reserved or not v.isprintable()
               or v[0] in '=+-@' for k,v in table.items()):
            raise ValueError('Use plain diagnostic labels. Do not recode technical statuses or abstentions.')
        if profile['class_mode']=='closed' and set(table)-set(profile['diagnostic_classes']):
            raise ValueError('Only existing diagnostic categories can be recoded.')
        with self.lock:
            s=self.state(sid)
            if any(t['version']==version for t in s['mappings']):raise ValueError('Mapping version already exists.')
            s['mappings'].append(dict(version=version,table=table,at=utc()))
            self.commit(sid,s,'recode_added',version=version)

    def unblind(self,sid):
        with self.lock:
            s=self.state(sid)
            plan=self.plan(sid)
            if not plan:raise ValueError('Freeze a study plan first.')
            for row in plan['observations']:
                result=s['results'].get(row['run_id'],{})
                if not s['references'].get(row['case_id'],{}).get('locked'):
                    raise ValueError('Complete independent reference review and resolve disagreements.')
                if result.get('status') not in TERMINAL:raise ValueError('Complete outstanding readings before disclosure.')
                if row['primary'] and result.get('status')=='classified' and not s['evidence'].get(row['run_id'],{}).get('locked'):
                    raise ValueError('Complete both evidence reviews and resolve disagreements, including invalid links.')
            s['revealed']=True
            self.commit(sid,s,'reference_revealed')
