"""Read-only coverage and scale audit from saved batch evidence."""
from collections import Counter


def audit(job, model_index=0):
    manifest=job.get('manifest',{})
    models=job.get('models',[])
    model=models[model_index] if 0<=model_index<len(models) else {}
    calls=model.get('calls',{})
    tiles={t['id']:t for t in manifest.get('tiles',[])}
    groups={}
    batches=[]
    for i,ids in enumerate(manifest.get('batches',[])):
        stage=f'batch-{i:06d}';call=calls.get(stage,{})
        read=call.get('read')
        status=('complete' if read else 'failed' if call.get('error') else
                'running' if call and model.get('status')=='running' else 'pending')
        passes=sorted({tiles[t].get('pass','primary') for t in ids})
        pass_id=passes[0] if len(passes)==1 else 'mixed'
        group=groups.setdefault(pass_id,{'id':pass_id,'fields':0,'complete':0,'failed':0,'running':0,'pending':0,'labels':Counter()})
        group['fields']+=len(ids);group[status]+=len(ids)
        if read:group['labels'][read['primary_dx']]+=1
        batches.append({'index':i,'stage':stage,'pass_id':pass_id,'tile_ids':ids,'status':status,
                        'diagnosis':read.get('primary_dx') if read else None,'error':call.get('error')})
    for group in groups.values():group['labels']=dict(group['labels'])
    completed_sets=[set(g['labels']) for g in groups.values() if g['labels']]
    comparison=('Different batch labels across scales; review evidence. This is not proof of diagnostic disagreement.'
                if len(completed_sets)>1 and any(x!=completed_sets[0] for x in completed_sets[1:]) else
                'Available batch label sets match; matching labels do not establish accuracy.' if len(completed_sets)>1 else
                'Both scales need saved batch reports before comparison.')
    return {'run_id':job['id'],'model':model.get('key'),'models':[m['key'] for m in models],
            'passes':list(groups.values()),'batches':batches,'comparison':comparison,
            'final':model.get('final'),'cache_cleared':bool(job.get('cache_cleared')),
            'note':'Coverage counts fields with validated saved batch responses, not verified visual attention. Overlapping fields and scales are not independent samples. Batch diagnoses are local findings, not separate whole-slide diagnoses.'}
