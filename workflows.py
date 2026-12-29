"""Reusable ordered protocols with explicit, per-field point dependencies."""
from copy import deepcopy
from hashlib import sha256
import json
import analysis_engine as ae
import workspace as ws

VERSION='pathadin-workflow/1'
POINT_MODES={'segment','threshold','stain','model'}


def make(name, steps, scope='selection', label='', study=''):
    plan=dict(format=VERSION,mode='workflow',name=name.strip(),steps=deepcopy(steps),scope=scope,
              label=label,study=study,output='report')
    return validate(plan)


def step(protocol, source=None, reference=None):
    """Regions come exclusively from the workflow. Step inputs are 1-based positions."""
    p=deepcopy(ae.validate_protocol(protocol))
    p.update(scope='selection',label='',study='',source='',reference='')
    if p['mode']=='spatial':
        p.update(source=str(source or ''),reference=str(reference or ''))
    if p['mode']!='model':
        p['models']=[]
    return p


def validate(plan):
    def require(ok,message='Invalid workflow.'):
        if not ok:
            raise ValueError(message)
    require(isinstance(plan,dict) and set(plan)=={'format','mode','name','steps','scope','label','study','output'}
            and plan['format']==VERSION and plan['mode']=='workflow' and plan['output']=='report')
    require(all(isinstance(plan[k],str) and len(plan[k])<=200 and '\x00' not in plan[k]
                for k in ('name','label','study')) and plan['name'].strip() and plan['scope'] in ae.SCOPES)
    steps=plan['steps']
    require(isinstance(steps,list) and 2<=len(steps)<=8,'Select two to eight steps. Each region uses the same steps.')
    providers=set()
    for i,p in enumerate(steps,1):
        ae.validate_protocol(p)
        mode=p['mode']
        require(p['scope']=='selection' and not p['study'] and not p['label'] and mode!='manual')
        require(len(p['models'])==int(mode=='model'),'Select one model per step.')
        if mode=='spatial':
            require(p['source'] in providers and (not p['reference'] or p['reference'] in providers),
                    'Choose an earlier detection step as the point layer.')
            require(p['reference']!=p['source'],'Choose Same population for distances within one layer.')
        else:
            require(not p['source'] and not p['reference'])
        if mode in POINT_MODES:
            providers.add(str(i))
    return plan


def fingerprint(plan):
    return sha256(json.dumps(plan,sort_keys=True,allow_nan=False).encode()).hexdigest()


def prepare(doc,card,region,plan,*,retry=None):
    validate(plan)
    pairs=retry if retry is not None else ae.regions(doc,card,region,plan)
    if not pairs:
        raise ValueError('No matching fields. Select a region or change scope.')
    steps=plan['steps']
    if len(pairs)*len(steps)>512:
        raise ValueError('Split this run into batches of up to 512 fields and models.')
    if len({r['id'] for _,r in pairs})!=len(pairs):
        raise ValueError('Duplicate field in workflow.')
    for p in steps:
        if p['mode'] in ae.OBJECT_MODES:
            for c,r in pairs:
                ae.object_plan(c,r,p)
    if any(p['mode']=='model' for p in steps):
        from model_store import list_models,COLOUR,DENSE
        by_key={m['id']:m for m in list_models()}
        for p in steps:
            if p['mode']=='model' and p['models'][0] not in by_key:
                raise ValueError('A saved model is missing. Attach the original weights.')
            if p['mode']=='spatial':
                for source in (p['source'],p['reference']):
                    if not source:continue
                    parent=steps[int(source)-1]
                    if parent['mode']=='model' and by_key[parent['models'][0]]['format'] in (*DENSE,COLOUR):
                        raise ValueError('Choose a detector for the point layer.')
    return [dict(card=deepcopy({k:v for k,v in c.items() if k!='regions'}),region=deepcopy(r),model=None)
            for c,r in pairs]


def execute(task,plan,cancelled,progress):
    """Return all steps for the same field together, or publish nothing from that field."""
    validate(plan)
    outputs=[]
    revision=fingerprint(plan)
    for i,p in enumerate(plan['steps'],1):
        if cancelled():
            raise InterruptedError()
        inputs=dict(task,model=p['models'][0] if p['models'] else None)
        if p['mode']=='spatial':
            for key in ('source','reference'):
                if p[key]:
                    inputs[key]=outputs[int(p[key])-1]
        try:
            row=ae.execute(inputs,p,cancelled,progress)
            row['details']['workflow']=dict(name=plan['name'],revision=revision,step=i)
            outputs.append(row)
        except InterruptedError:
            raise
        except Exception as exc:
            raise ValueError(f"{i} · {p['name']} · {exc}") from exc
    return outputs


def validate_run(state,history):
    plan=validate(state['protocol'])
    revision=fingerprint(plan)
    output=state['outputs']
    size=len(plan['steps'])
    if len(output)%size or len(output)>size*state['planned'] or state['planned']*size>512:
        raise ValueError('Invalid workflow result count.')
    if len(set(output))!=len(output):
        raise ValueError('Duplicate workflow result.')
    expected=[r['region'] for r in state['inputs'][:state['completed']] ]
    failed={err['index'] for err in state['errors']}
    expected=[region for i,region in enumerate(expected) if i not in failed]
    if len(expected)*size!=len(output):
        raise ValueError('Inconsistent workflow field count.')
    for j,key in enumerate(output):
        r=history[key]
        i=j%size
        p=plan['steps'][i]
        d=r['details']
        if (d.get('workflow')!=dict(name=plan['name'],revision=revision,step=i+1) or
                r.get('batch_id')!=state['id'] or d['protocol']!=p or r['region_id']!=expected[j//size]):
            raise ValueError('Inconsistent workflow result.')
        if p['mode']=='model' and d['manifest']['id']!=p['models'][0]:
            raise ValueError('Inconsistent workflow model.')
        if p['mode']=='spatial':
            for name in ('source','reference'):
                target=output[j-i+int(p[name])-1] if p[name] else None
                if d.get(name+'_id')!=target:
                    raise ValueError('Inconsistent point layer link.')
