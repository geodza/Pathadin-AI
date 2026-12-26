"""Descriptive field accuracy with patient-cluster bootstrap; no clinical claims."""
import itertools
from collections import defaultdict
import numpy as np
from .study import active

def cluster_ci(values,patients,seed=2026,n=1000):
    groups=sorted(set(patients))
    if len(groups)<2:return None
    values=np.asarray(values,dtype=float)
    positions={patient:i for i,patient in enumerate(groups)}
    ids=np.fromiter((positions[p] for p in patients),dtype=np.intp,count=len(patients))
    sums=np.bincount(ids,weights=values)
    counts=np.bincount(ids)
    # Keep the original patient order, RNG sequence and full replicate sums,
    # while bounding each index matrix to roughly one million elements.
    rng=np.random.default_rng(seed)
    means=np.empty(n)
    batch=max(1,1_000_000//len(groups))
    for pos in range(0,n,batch):
        size=min(batch,n-pos)
        draw=rng.integers(0,len(groups),size=(size,len(groups)))
        means[pos:pos+size]=sums[draw].sum(axis=1)/counts[draw].sum(axis=1)
    return [float(v) for v in np.quantile(means,[.025,.975])]

def evaluate(s):
    if not s['reference_locked']:raise ValueError('Lock the independent reference before revealing model comparisons')
    fields={f['id']:f for f in active(s)};rows=[];summaries=[]
    models=s['experiment']['models'];replicates=s['experiment']['repeats']
    for c in s['calls'].values():
        f=fields[c['field_id']];ref=s['reference'][f['id']]['summary'];p=c.get('prediction',{})
        m=models[c['model_index']];u=c.get('usage') or {}
        inp=u.get('input_tokens',u.get('promptTokenCount'));out=u.get('output_tokens',u.get('candidatesTokenCount'))
        # Gemini reports thought tokens separately from response candidates.
        if m['provider']=='gemini' and 'output_tokens' not in u and u.get('thoughtsTokenCount'):
            out=(out or 0)+u['thoughtsTokenCount']
        cost=(inp*m['input_price']+out*m['output_price'])/1e6 if inp is not None and out is not None and m['input_price'] is not None and m['output_price'] is not None else None
        rows.append(dict(patient_id=f['patient_id'],case_id=f['case_id'],field_id=f['id'],marker=f['marker'],
                         stratum=f['stratum'],model=models[c['model_index']]['provider']+':'+models[c['model_index']]['model'],
                         repeat=c['repeat'],request_status=c['status'],prediction_status=p.get('status'),reference_status=ref['status'],
                         reference_percent=ref.get('positive_percent'),predicted_percent=p.get('positive_percent'),
                         reference_total_cells=ref.get('total'),reference_positive_cells=ref.get('positive'),reference_negative_cells=ref.get('negative'),
                         reference_intensity=ref.get('mean_positive_intensity'),predicted_intensity=p.get('mean_positive_intensity'),
                         reference_category=ref.get('her2_category'),predicted_category=p.get('her2_category'),
                         latency_s=c.get('latency_s'),attempts=c['attempts'],resolved_model=c.get('resolved_model'),
                         input_tokens=inp,output_tokens=out,estimated_cost_usd=cost,error=c.get('error','')))
    by_repeat=defaultdict(list)
    by_field=defaultdict(list)
    paired_fields=defaultdict(dict)
    for r in rows:
        by_repeat[r['model'],r['marker'],r['repeat']].append(r)
        if r['request_status']=='complete' and r['prediction_status']=='assessed':
            by_field[r['model'],r['field_id']].append(r)
            if r['repeat']==1 and r['reference_status']=='assessed':
                paired_fields[r['model'],r['marker']][r['field_id']]=r
    for (model,marker,rep),group in sorted(by_repeat.items()):
        valid=[r for r in group if r['request_status']=='complete' and r['prediction_status']=='assessed' and r['reference_status']=='assessed']
        out=dict(model=model,marker=marker,repeat=rep,planned=len(group),valid_pairs=len(valid),
                 patients=len({r['patient_id'] for r in valid}),
                 failed=sum(r['request_status']=='failed' for r in group),
                 interrupted=sum(r['request_status']=='interrupted' for r in group),
                 pending=sum(r['request_status'] in {'pending','running'} for r in group),
                 model_unassessable=sum(r['prediction_status']=='unable_to_assess' for r in group),
                 reference_unassessable=sum(r['reference_status']=='unable_to_assess' for r in group))
        if valid:
            patients=[r['patient_id'] for r in valid]
            if marker=='HER2':
                classes=['0','0+','1+','2+','3+'] if s['settings']['her2_zero_plus'] else ['0','1+','2+','3+']
                cm=np.zeros((len(classes),len(classes)),dtype=int)
                for r in valid:cm[classes.index(r['reference_category']),classes.index(r['predicted_category'])]+=1
                hit=[int(r['reference_category']==r['predicted_category']) for r in valid]
                support=cm.sum(0)+cm.sum(1);f1=np.divide(2*cm.diagonal(),support,out=np.zeros(len(classes)),where=support>0)
                weights=(np.arange(len(classes))[:,None]-np.arange(len(classes))[None,:])**2/(len(classes)-1)**2
                expected=np.outer(cm.sum(1),cm.sum(0))/cm.sum();den=float((weights*expected).sum())
                out.update(exact_agreement=float(np.mean(hit)),agreement_ci95=cluster_ci(hit,patients),
                           classes=classes,confusion=cm.tolist(),macro_f1_present_classes=float(f1[support>0].mean()),
                           quadratic_weighted_kappa=float(1-(weights*cm).sum()/den) if den else None)
            else:
                errors=[r['predicted_percent']-r['reference_percent'] for r in valid]
                bias=float(np.mean(errors));sd=float(np.std(errors,ddof=1)) if len(errors)>1 else None
                intensity=[abs(r['predicted_intensity']-r['reference_intensity']) for r in valid if r['predicted_intensity'] is not None and r['reference_intensity'] is not None]
                out.update(mae_pp=float(np.mean(np.abs(errors))),mae_ci95=cluster_ci(np.abs(errors),patients),
                           bias_pp=bias,bias_ci95=cluster_ci(errors,patients),
                           descriptive_limits_of_agreement=[bias-1.96*sd,bias+1.96*sd] if sd is not None else None,
                           intensity_valid_pairs=len(intensity),intensity_mae=float(np.mean(intensity)) if intensity else None)
        summaries.append(out)
    paired=[]
    for marker in sorted({r['marker'] for r in rows}):
        for a,b in itertools.combinations(sorted({r['model'] for r in rows}),2):
            lookup={model:paired_fields[model,marker] for model in (a,b)}
            ids=sorted(lookup[a].keys() & lookup[b].keys());diff=[]
            for fid in ids:
                ra,rb=lookup[a][fid],lookup[b][fid]
                if marker=='HER2':diff.append(int(ra['predicted_category']==ra['reference_category'])-int(rb['predicted_category']==rb['reference_category']))
                else:diff.append(abs(ra['predicted_percent']-ra['reference_percent'])-abs(rb['predicted_percent']-rb['reference_percent']))
            if ids:paired.append(dict(marker=marker,model_a=a,model_b=b,repeat=1,paired_fields=len(ids),
                metric='agreement_A_minus_B' if marker=='HER2' else 'MAE_pp_A_minus_B',difference=float(np.mean(diff)),
                ci95=cluster_ci(diff,[fields[f]['patient_id'] for f in ids])))
    repeatability=[]
    if replicates>1:
        for model,marker in sorted({(r['model'],r['marker']) for r in rows}):
            complete=[];expected=[f for f in fields.values() if f['marker']==marker]
            for f in expected:
                rr=by_field[model,f['id']]
                if len(rr)==replicates:complete.append(rr)
            values=[int(len({r['predicted_category'] for r in rr})==1) if marker=='HER2' else max(r['predicted_percent'] for r in rr)-min(r['predicted_percent'] for r in rr) for rr in complete]
            repeatability.append(dict(model=model,marker=marker,planned_fields=len(expected),complete_fields=len(values),
                metric='all_repeats_same_category' if marker=='HER2' else 'mean_within_field_range_pp',
                value=float(np.mean(values)) if values else None))
    return dict(summary=summaries,paired_comparisons=paired,repeatability=repeatability,rows=rows,
        method='Field-weighted metrics; 1,000 percentile bootstrap resamples of patients, seed 2026. CI omitted with fewer than two patients. Bland–Altman limits are descriptive, not cluster-adjusted inferential limits. Paired model comparisons use repeat 1 and shared valid fields only. Failures and abstentions remain in coverage denominators. HER2 refers to fields, not whole-case clinical status.')
