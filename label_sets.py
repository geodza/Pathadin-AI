"""Versioned reference classifications. The split is made before collecting labels."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import io
import os
import tempfile
import zipfile

from offline import local_path, data_root
import workspace as ws

ENGINE = 'reference-label/1'


def case_key(text):
    return text.strip().casefold()


def role(task, card):
    key = case_key(card['case'])
    if task['holdout'] and not key:
        return 'unassigned'
    return 'test' if key in task['holdout'] else 'train'


def define(name, classes, holdout=()):
    from pathadinai.local_models import Detector
    title = name.strip()
    names = [c.strip() for c in classes]
    cases = sorted({case_key(c) for c in holdout})
    if not 1 <= len(title) <= 64 or not 2 <= len(names) <= 32 or '' in cases:
        raise ValueError('Enter a unique name and 2–32 classes. Use named cases for testing.')
    Detector.text(title)
    Detector.names(names)
    return dict(id=ws.uid(), time=ws.now(), name=title, classes=names, holdout=cases)


def feature(task):
    return 'Reference · ' + task['name']


def _check(ok):
    if not ok:
        raise ValueError('Inconsistent label set, split or reference history.')


def validate(doc):
    tasks, names = {}, set()
    for task in doc.get('label_sets', []):
        template = define(task['name'], task['classes'], task['holdout'])
        key = task['id']
        _check(isinstance(key,str) and len(key)==32 and key.isalnum() and key not in tasks
               and isinstance(task['time'],str) and task['name'].casefold() not in names)
        _check(task == dict(template,id=key,time=task['time']))
        tasks[key] = task
        names.add(task['name'].casefold())
    _check(isinstance(doc.get('reserved_slides',{}),dict))
    for tid, groups in doc.get('reserved_slides',{}).items():
        _check(tid in tasks and isinstance(groups,dict) and
               all(isinstance(sid,str) and case in tasks[tid]['holdout'] for sid,case in groups.items()))
    latest, by_id = {}, {}
    for item in doc['results']:
        d = item['details']
        if item.get('engine') == ENGINE:
            task = tasks[d['label_set']]
            pair = task['id'], item['region_id']
            _check(item['method']=='observation' and not item['points'] and not item.get('polygon')
                   and d['feature']==feature(task) and d['value'] in task['classes']
                   and d['split'] in ('train','test') and d['split']==role(task,item)
                   and item['metrics']=={feature(task):d['value']} and d['previous']==latest.get(pair))
            for key in d['shown']:
                result = by_id[key]
                _check(result['method']=='model' and result['region_id']==item['region_id']
                       and result['details'].get('task')=='classification')
            _check(isinstance(d['shown'],list) and len(d['shown'])==len(set(d['shown']))
                   and not (d['split']=='test' and d['shown']))
            latest[pair] = item['id']
        by_id[item['id']] = item
    for run in doc.get('learning_runs', []):
        task = tasks[run['label_set']]
        _check(isinstance(run['id'],str) and isinstance(run['time'],str) and run['mode'] in ('rank','test'))
        train = [by_id[i] for i in run['training']]
        _check(2<=len(train)<=256 and len({r['region_id'] for r in train})==len(train))
        _check(all(r['engine']==ENGINE and r['details']['label_set']==task['id']
                   and r['details']['split']=='train' for r in train))
        _check(run['digest']==training_digest(train))
        _check(len(run['outputs'])<=512 and len(set(run['outputs']))==len(run['outputs']))
        for key in run['outputs']:
            pred = by_id[key]
            m = pred['details']['manifest']
            _check(pred['method']=='model' and m['format']=='colour-centroid' and m['id']==run['model']
                   and m['training_digest']==run['digest'] and role(task,pred)==('test' if run['mode']=='test' else 'train'))
        if run['mode']=='test':
            _check(run['outputs'] and len(run['references'])==len(run['outputs']))
            for a,b in zip(run['references'],run['outputs']):
                ref,pred=by_id[a],by_id[b]
                _check(ref['engine']==ENGINE and ref['details']['label_set']==task['id'] and
                       ref['details']['split']=='test' and ref['region_id']==pred['region_id']
                       and case_key(ref['case'])==case_key(pred['case']))
        else:
            _check(not run['references'])


def latest(doc, task):
    return {r['region_id']:r for r in doc['results'] if r.get('engine')==ENGINE and
            r['details']['label_set']==task['id']}


def fields(doc, task):
    labels = latest(doc, task)
    for c in doc['slides']:
        for r in c['regions']:
            if not r.get('polygon'):
                yield c, r, labels.get(r['id'])


def check_cases(doc, task):
    """Preserve historical split membership even after later metadata edits."""
    for c in doc['slides']:
        if c['id'] in doc.get('reserved_slides',{}).get(task['id'],{}) and (
                case_key(c['case'])!=doc['reserved_slides'][task['id']][c['id']]):
            raise ValueError('A test case changed. Restore its original case ID or start a new label set.')
    for card, _, ref in fields(doc,task):
        if ref and (role(task,card)!=ref['details']['split'] or
                    (task['holdout'] and case_key(card['case'])!=case_key(ref['case']))):
            raise ValueError('A reviewed case changed. Restore its original case ID or start a new label set.')


def append(doc, **updates):
    candidate = dict(doc)
    for k, entries in updates.items():
        candidate[k] = doc.get(k, []) + entries
    if updates.get('label_sets'):
        reserved=dict(doc.get('reserved_slides',{}))
        for task in updates['label_sets']:
            reserved[task['id']]={c['id']:case_key(c['case']) for c in doc['slides'] if role(task,c)=='test'}
        candidate['reserved_slides']=reserved
    ws.validate(candidate)
    ws.ensure_room(candidate)
    doc.update(candidate)


def record(doc, task, card, region, text, shown=()):
    check_cases(doc,task)
    ws.check_source(card)
    split = role(task,card)
    if split=='unassigned':
        raise ValueError('Assign the slide a case ID in Library first.')
    previous = latest(doc,task).get(region['id'])
    if previous and previous['details']['value']==text:
        return previous
    item = dict(id=ws.uid(),time=ws.now(),engine=ENGINE,method='observation',points=[],
                metrics={feature(task):text},**ws.snapshot(card,region),
                details=dict(feature=feature(task),value=text,unit='',point_count=0,split=split,
                             label_set=task['id'],previous=previous['id'] if previous else None,
                             shown=[p['id'] for p in shown]))
    append(doc,results=[item])
    return item


def predictions(doc, task):
    groups = defaultdict(dict)
    for item in doc['results']:
        d = item['details']
        if item['method']=='model' and d.get('task')=='classification' and set(d['scores'])==set(task['classes']):
            groups[d['manifest']['id']][item['region_id']] = item
    return groups


def priority(first, second=None):
    """Disagreement first, then a smaller top-two gap on the selected first model."""
    if not first:
        return 2, 0.
    scores = sorted(first['details']['scores'].values(),reverse=True)
    disagree = bool(second and first['metrics']['Prediction']!=second['metrics']['Prediction'])
    return (0 if disagree else 1), scores[0]-scores[1]


def training_digest(records):
    stamps = [[r['signature'],r['rect'],r['details']['value']] for r in records]
    return hashlib.sha256(ws.encode(stamps)).hexdigest()


def learn(doc, task, mode):
    """Fit only reviewed training rectangles. Return an all-or-nothing workspace update."""
    import model_store
    check_cases(doc,task)
    if mode not in ('rank','test'):
        raise ValueError('Unknown learning task.')
    train, targets, references = [], [], []
    seen = set()
    for c,r,ref in fields(doc,task):
        split = role(task,c)
        if split=='train' and ref:
            train.append((c,r,ref))
        elif mode=='test' and split=='test' and ref:
            targets.append((c,r))
            references.append(ref['id'])
        elif mode=='rank' and split=='train' and not ref:
            targets.append((c,r))
        else:
            continue
        key = c['id'],tuple(r['rect'])
        if key in seen:
            raise ValueError('Duplicate rectangles detected. Use a single region for each field.')
        seen.add(key)
    if mode=='test' and not targets:
        raise ValueError('Label fields from a reserved test case first.')
    if len(targets)>512:
        raise ValueError('Select a workspace with at most 512 target regions per run.')
    examples = [(c,r,ref['details']['value']) for c,r,ref in train]
    if set(task['classes'])!={x[2] for x in examples}:
        raise ValueError('Label at least one training field for each class.')
    for c,_ in targets:
        ws.check_source(c)
    model = model_store.train(task['name']+' · RGB',examples)
    path = model_store.resolve(model['id'])
    output = [ws.analyze(c,r,'model',path) for c,r in targets]
    run = dict(id=ws.uid(),time=ws.now(),label_set=task['id'],model=model['id'],mode=mode,
               training=[ref['id'] for _,_,ref in train],digest=model['training_digest'],
               references=references,outputs=[r['id'] for r in output])
    return dict(results=output,learning_runs=[run])


def report(doc, run):
    task = ws.by_id(doc['label_sets'],run['label_set'])
    if run['mode']!='test':
        raise ValueError('Select an evaluation run.')
    records = {r['id']:r for r in doc['results']}
    pairs = [(records[i],records[j]) for i,j in zip(run['references'],run['outputs'])]
    classes = task['classes']
    matrix = [[0 for _ in classes] for _ in classes]
    cases = Counter()
    rows = []
    for ref, pred in pairs:
        actual,guess = ref['details']['value'],pred['metrics']['Prediction']
        matrix[classes.index(actual)][classes.index(guess)] += 1
        cases[case_key(ref['case'])] += 1
        rows.append(dict(region=ref['region_id'],reference_id=ref['id'],prediction_id=pred['id'],
                         expected=actual,predicted=guess))
    measures = []
    for i, name in enumerate(classes):
        n = sum(matrix[i])
        predicted = sum(row[i] for row in matrix)
        tp = matrix[i][i]
        measures.append(dict(label=name,support=n,predicted=predicted,
                             precision=tp/predicted if predicted else None,recall=tp/n if n else None,
                             f1=2*tp/(n+predicted) if n+predicted else None))
    return dict(format='pathadin-label-test/1',run=run,classes=classes,n_cases=len(cases),n_fields=len(rows),
                accuracy=sum(matrix[i][i] for i in range(len(classes)))/len(rows),
                confusion_rows_reference=matrix,per_class=measures,fields=rows)


def dataset(doc,task,path):
    """Write opt-in annotated field images, opaque group IDs and splits. No source paths."""
    from pathadinai.fields import render
    check_cases(doc,task)
    path = local_path(path)
    if path.suffix.lower()!='.zip' or path.is_relative_to(data_root()/'models') or path.exists():
        raise ValueError('Choose a new .zip file outside the model library.')
    rows = [(c,r,label) for c,r,label in fields(doc,task) if label]
    if not rows or len(rows)>512:
        raise ValueError('Export 1–512 labelled rectangles.')
    total = 0
    for c,r,_ in rows:
        w,h = r['rect'][2:]
        total += w*h
        if max(w,h)>8192 or w*h>16_777_216 or total>128_000_000:
            raise ValueError('Choose smaller fields. Export limit is 128 million pixels in total.')
        source = local_path(c['path'])
        if source.suffix.lower()=='.mrxs' and path.is_relative_to(source.with_suffix('')):
            raise ValueError('Choose a folder outside the slide files.')
    manifest = dict(format='pathadin-field-dataset/1',classes=task['classes'],fields=[])
    groups = {}
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)/'fields.zip'
        with zipfile.ZipFile(stage,'w',zipfile.ZIP_STORED) as z:
            for c,r,label in rows:
                slide = ws.open_registered(c)
                try:
                    crop = render(slide,tuple(r['rect']),r['rect'][2:]).convert('RGB')
                    crop.info.clear()
                    buf = io.BytesIO()
                    crop.save(buf,format='PNG')
                    ws.check_source(c)
                finally:
                    ws.release(slide)
                data = buf.getvalue()
                member = 'images/'+ws.uid()+'.png'
                z.writestr(member,data)
                group = ('case',case_key(c['case'])) if case_key(c['case']) else ('slide',c['id'])
                manifest['fields'].append(dict(image=member,group=groups.setdefault(group,ws.uid()),
                    split=label['details']['split'],label=label['details']['value'],mpp=c['info']['mpp'],
                    sha256=hashlib.sha256(data).hexdigest()))
            z.writestr('dataset.json',ws.encode(manifest))
        if path.exists():
            raise ValueError('Choose a new export name.')
        os.rename(stage,path)
    return len(rows)
