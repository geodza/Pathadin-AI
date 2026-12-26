"""Left-joined study outcomes and deliberately distinct internal and shareable packages."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import secrets
import zipfile

from . import he_analysis
from .he_study import save_json, read
from .protocol import digest


def _rating(group,index):
    return group.get('reads',{}).get(str(index),{}).get('rating')


def rows(d,s,plan,mapping=None):
    if not plan:raise ValueError('Freeze a sampling plan before requesting analysis.')
    mapped={}
    if mapping:
        selected=next((x for x in s['mappings'] if x['version']==mapping),None)
        if not selected:raise ValueError('Unknown mapping version.')
        mapped=selected['table']
    cases={c['case_id']:c for c in d['cases']}
    profile=d['snapshot']['protocol']
    result=[]
    for o in plan['observations']:
        cid=o['case_id'];rid=o['run_id']
        saved=s['results'].get(rid,{})
        ref=s['references'].get(cid,{}) if s['revealed'] else {}
        review=s['evidence'].get(rid,{}) if s['revealed'] else {}
        status=saved.get('status','pending')
        invalid=bool(saved.get('invalid_reference'))
        evidence=('fail' if invalid else review.get('locked') or 'pending') if status=='classified' else None
        original=saved.get('diagnosis')
        recode=lambda code:mapped.get(code,code)
        dx=recode(original) if status=='classified' else original
        gold=recode(ref.get('locked'))
        agreement='not applicable'
        if gold and status=='classified':agreement='correct' if dx==gold else 'incorrect'
        result.append(dict(**o,protocol_hash=d['snapshot']['hash'],synthetic=d['synthetic'],
                source=cases[cid]['source'],material=cases[cid]['material'],
                reference=gold,original_reference=ref.get('locked'),ref1=recode(_rating(ref,1)),ref2=recode(_rating(ref,2)),
                status=status,diagnosis=dx,original_diagnosis=original,mapping_version=mapping,
                rating1=_rating(review,1),rating2=_rating(review,2),human_evidence=review.get('locked'),
                evidence_status=evidence,invalid_reference=invalid,reference_agreement=agreement,
                technical_status=saved.get('technical_status','pending'),reason=saved.get('reason'),
                stage=saved.get('stage'),calls=saved.get('calls',0),revision=saved.get('revision'),
                comparable=not (saved.get('revision_deviation') or saved.get('version_deviation')),
                version_deviation=saved.get('version_deviation',False),resolved_model=saved.get('resolved_model'),
                due=s.get('due',{}).get(rid),label_mode=profile['class_mode']))
    return result


def analysis_input(d,s,plan,mapping=None):
    records=rows(d,s,plan,mapping)
    profile=d['snapshot']['protocol']
    codes=profile['diagnostic_classes'] if profile['class_mode']=='closed' else []
    if mapping:
        table=next(x['table'] for x in s['mappings'] if x['version']==mapping)
        codes=list(dict.fromkeys(table.get(c,c) for c in codes))
    return dict(rows=records,classes=codes,draws=profile['analysis']['bootstrap_draws'],seed=plan['design']['seed'])


def public_input(inputs):
    # Stable order-preserving codes keep the same strata and sort order for the bootstrap.
    allowed=('status','primary','readings','repeat_index','view','evidence_status','invalid_reference',
             'rating1','rating2','comparable','synthetic','technical_status','arm','calls','version_deviation')
    def codes(column,prefix):
        return {key:prefix+str(i+1).zfill(6) for i,key in enumerate(sorted(set(r[column] for r in inputs['rows'])))}
    ids={col:codes(col,prefix) for col,prefix in [('case_id','C'),('source','S'),('material','T'),('model_id','M')]}
    rows=[]
    label_keys=['diagnosis','reference','ref1','ref2']
    labels=sorted(set(v for r in inputs['rows'] for k in label_keys if (v:=r.get(k))))
    labels=sorted(set(labels+inputs['classes']))
    relabel={k:'L'+str(n+1).zfill(5) for n,k in enumerate(labels)} if not inputs['classes'] or any(r['mapping_version'] for r in inputs['rows']) else {}
    for r in inputs['rows']:
        row={key:r[key] for key in allowed}
        row.update({k:ids[k][r[k]] for k in ids})
        row.update({k:relabel.get(r.get(k),r.get(k)) for k in label_keys})
        row['study_id']='analysis'
        rows.append(row)
    return dict(classes=[relabel.get(k,k) for k in inputs['classes']],draws=inputs['draws'],seed=inputs['seed'],rows=rows)


def archive(db,sid,private=False,mapping=None):
    with db.lock:
        d=db.definition(sid);s=db.state(sid);plan=db.plan(sid)
        if s['queue'] in ('preparing','running','pausing'):raise ValueError('Pause the queue before export.')
    if not plan:raise ValueError('Freeze a study plan first.')
    inputs=analysis_input(d,s,plan,mapping)
    if not private:inputs=public_input(inputs)
    profile=d['snapshot']['protocol']
    study=db.folder(sid)
    dest=study/('audit-' if private else 'deidentified-')
    dest=dest.with_name(dest.name+secrets.token_hex(8)+'.zip')
    try:
        with TemporaryDirectory(dir=study) as tmp:
            work=Path(tmp);tables=work/'tables';tables.mkdir()
            save_json(work/'analysis_input.json',inputs)
            report=he_analysis.analysis(**inputs)
            he_analysis.write_tables(report,tables)
            save_json(work/'summary.json',dict(app_version=d['app_version'],format=d['format_version'],
                     protocol_hash=d['snapshot']['hash'],plan_hash=digest(plan),analysis_input_hash=digest(inputs),
                     synthetic=d['synthetic'],complete=report['complete'],protected=private,
                     source_disclosed=s['revealed'],mapping_applied=bool(mapping)))
            (work/'README.txt').write_text(
                'Pathadin AI • '+('SYNTHETIC SOFTWARE TEST' if d['synthetic'] else 'Research data')+'\n'
                +('CONFIDENTIAL. Contains images, private records and raw model text. Restrict access.\n' if private else
                  'Analysis-only export. Source, patient and model keys are omitted. Inspect rare strata before sharing.\n')
                +'Run from the Pathadin source directory using the same installed version.\n'
                +'python he-recalculate.py path/to/archive.zip --output tables\n'
                +'All tables derive from analysis_input.json. Unresolved rates remain unavailable.\n',encoding='utf-8')
            if private:
                save_json(work/'protocol.json',d['snapshot'])
                save_json(work/'plan.json',plan)
                save_json(work/'registry.json',d['cases'])
                save_json(work/'review.json',{k:s[k] for k in ('references','evidence','mappings','log','prepared','schedule','results')})
            digest_index={}
            with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_DEFLATED,allowZip64=True) as z:
                def add(file,name):
                    if file.is_symlink():raise ValueError('Links cannot be included in an archive.')
                    # Checksum the same stream written into the archive. Compressed PNGs
                    # need no second compression pass or separate full-file read.
                    info = zipfile.ZipInfo.from_file(file,name)
                    info.compress_type = zipfile.ZIP_STORED if file.suffix=='.png' else zipfile.ZIP_DEFLATED
                    checksum=hashlib.sha256()
                    with file.open('rb') as source, z.open(info,'w') as target:
                        while block := source.read(1024*1024):
                            checksum.update(block)
                            target.write(block)
                    digest_index[name]=checksum.hexdigest()
                for file in sorted(work.rglob('*')):
                    if not file.is_file():continue
                    if file.parent==tables and not private and file.suffix[1:] not in profile['analysis']['exports']:continue
                    add(file,file.relative_to(work).as_posix())
                if private:
                    for item in s['prepared'].values():
                        for history in item['history']:
                            folder=study/'images'/history['revision']
                            manifest=read(folder/'manifest.json')
                            if (manifest.get('fingerprint')!=history['fingerprint'] or
                                    digest({k:v for k,v in manifest.items() if k!='fingerprint'})!=history['fingerprint']):
                                raise ValueError('Manifest integrity error during export.')
                            for name in ['manifest.json','tissue-mask.png']+[k+'.png' for k in manifest['fields']]:
                                f=folder/name
                                add(f,f.relative_to(study).as_posix())
                                if name.endswith('.png'):
                                    expected=manifest['mask']['sha256'] if name=='tissue-mask.png' else manifest['fields'][name[:-4]]['sha256']
                                    if digest_index[f.relative_to(study).as_posix()]!=expected:
                                        raise ValueError('PNG integrity error during export.')
                    for obs in plan['observations']:
                        folder=study/'runs'/obs['run_id']
                        for fn in ('attempts.jsonl','reports.json','state.json','result.json','reading.json'):
                            f=folder/fn
                            if f.is_file():add(f,f.relative_to(study).as_posix())
                z.writestr('SHA256.json',json.dumps(digest_index,sort_keys=True,indent=2))
        return dest
    except Exception:
        dest.unlink(missing_ok=True)
        raise
