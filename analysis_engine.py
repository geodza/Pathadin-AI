"""Versioned, declarative research methods. A protocol is data, never executable code."""
import base64
import io
import math
from copy import deepcopy
from PIL import Image,ImageDraw

import workspace as ws

VERSION='pathadin-analysis/1'
OBJECT_VERSION='pathadin-analysis/2'
OBJECT_MODES=('segment','threshold')
MODES={'threshold':'Colour threshold','segment':'Automatic segmentation','quality':'Slide quality',
       'spatial':'Spatial analysis','manual':'Manual points','stain':'Nuclear DAB staining',
       'model':'Local models','geometry':'Geometry'}
SCOPES={'selection':'Selected region','slide':'All regions on slide','class':'Tissue compartment',
        'case':'Same case','all':'All regions','whole':'Whole slide','cohort':'Whole slides','study':'Study draft'}
CHANNELS={'dark':'Dark pixels','light':'Bright pixels','saturation':'Saturation',
          'red':'Red','green':'Green','blue':'Blue','brown':'Brown contrast'}
MEASURES=('Count','Density','Area','Intensity','Distance')
PRESETS={'segment':'Object segmentation','threshold':'Colour measurement','quality':'Quality review',
         'manual':'Point density','spatial':'Neighbour distances','model':'Model comparison',
         'geometry':'Region area','stain':'Nuclear staining'}
OUTPUTS={'overlay':'Overlay','heatmap':'Heatmap','table':'Table','report':'Report'}
MAX_POINTS=50000


def defaults(mode='segment', *, calibrated=False):
    p=dict(format=VERSION,name=PRESETS[mode],target='Objects',mode=mode,scope='selection',label='',
                channel='dark',threshold=128,min_size=20,classes=[],measure=list(MEASURES),output='heatmap' if mode in ('quality','spatial') else 'overlay',
                models=[],source='',reference='',radius=50.,edge=1536,study='')
    if mode in OBJECT_MODES:
        p.update(format=OBJECT_VERSION,min_size_unit='um2' if calibrated else 'px2',edge=1024)
    return p


def legacy_sampled(result):
    d=result.get('details',{})
    if result.get('method')!='analysis' or d.get('protocol',{}).get('mode') not in OBJECT_MODES:
        return False
    size=d.get('sampled_size')
    return bool(d.get('downsampled') or
                (isinstance(size,(tuple,list)) and result.get('rect') and list(size)!=list(result['rect'][2:])))


def area_label(p,t=str):
    if p.get('format')!=OBJECT_VERSION:
        return f"{t('Min. size (sample px)')}   {p['min_size']}"
    unit='µm²' if p['min_size_unit']=='um2' else 'px²'
    return f"{t('Minimum area')}   {p['min_size']} {unit}"


def sampling_label(result,t=str):
    if legacy_sampled(result):
        return t('Recheck count. Sampling may have removed small objects. Run again at full resolution.')
    d=result.get('details',{})
    if result.get('engine')=='native/3' and d.get('protocol',{}).get('mode') in OBJECT_MODES:
        p=d['protocol']
        text=t('Full resolution')+'   ·   '+area_label(p,t)
        if p.get('min_size_unit')=='um2' and 'min_area_px' in d:
            text+=f"   (≥ {d['min_area_px']} px²)"
        return text
    return ''


def validate_protocol(p):
    def check(ok):
        if not ok:
            raise ValueError('Invalid analysis protocol.')
    check(isinstance(p,dict) and p.get('format') in (VERSION,OBJECT_VERSION))
    current=p['format']==OBJECT_VERSION
    check(set(p)==set(defaults('segment' if current else 'quality')))
    if current:
        check(p['mode'] in OBJECT_MODES and p['min_size_unit'] in ('px2','um2'))
    for k in ('name','target','label','source','reference','study'):
        check(isinstance(p[k],str) and len(p[k])<=200 and '\x00' not in p[k])
    check(p['name'].strip() and p['target'].strip())
    for k,options in [('mode',MODES),('scope',SCOPES),('channel',CHANNELS),('output',OUTPUTS)]:
        check(isinstance(p[k],str) and p[k] in options)
    for k,low,high in [('threshold',0,255),('edge',128,3072)]:
        check(type(p[k]) is int and low<=p[k]<=high)
    if p.get('min_size_unit')=='um2':
        check(type(p['min_size']) in (int,float) and .001<=p['min_size']<=10000000)
        check(round(p['min_size'],3)==p['min_size'])
    else:
        check(type(p['min_size']) is int and 1<=p['min_size']<=10000000)
    check(type(p['radius']) in (int,float) and .001<=p['radius']<=1000000)
    check(isinstance(p['measure'],list) and 1<=len(p['measure'])<=len(MEASURES) and all(v in MEASURES for v in p['measure']))
    check(isinstance(p['models'],list) and len(p['models'])<=16)
    for key in p['models']:
        check(isinstance(key,str) and 0<len(key)<=150 and key.replace('-','').replace('_','').isalnum())
    check(isinstance(p['classes'],list) and len(p['classes'])<=12)
    last=-1
    for rule in p['classes']:
        check(isinstance(rule,list) and len(rule)==2 and type(rule[0]) is int and last<rule[0]<=255)
        check(isinstance(rule[1],str) and len(rule[1])<=50 and rule[1].strip())
        last=rule[0]
    return p


def regions(doc,card,region,p):
    scope=p['scope']
    if scope=='selection':
        return [(card,region)] if card and region else []
    if scope in ('whole','cohort'):
        pairs=[]
        for c in (doc['slides'] if scope=='cohort' else [card] if card else []):
            rect=[0,0,*c['info']['dimensions']]
            r=next((v for v in c['regions'] if v['rect']==rect and not v.get('polygon')),None)
            pairs.append((c,r or dict(id=ws.uid(),name='Whole slide',rect=rect)))
        return pairs
    if scope=='study':
        plan=ws.by_id(doc['studies'],p['study'])
        if not plan:
            return []
        rows=[]
        for f in plan['fields']:
            c=ws.by_id(doc['slides'],f['slide_id'])
            rows.append((c,ws.by_id(c['regions'],f['region_id'])))
        return rows
    return [(c,r) for c in doc['slides'] for r in c['regions']
            if scope=='all' or (scope=='class' and p['label'] and r.get('label')==p['label'])
            or (scope=='case' and card and card.get('case') and c.get('case')==card['case'])
            or (scope=='slide' and card and c is card)]


def point_source(entry):
    """Keep a genuine empty detection layer selectable after a rerun."""
    info=entry['details']
    if entry['method']=='analysis':
        mode=info.get('protocol',{}).get('mode')
        if mode in ('spatial','manual'):
            return False
        if mode in OBJECT_MODES:
            return True
    return bool(entry['points']) or (entry['method']=='observation' and
        entry.get('engine')!='reference-label/1' and info.get('value')=='0')


def _source(doc,r,name,manual=False):
    for entry in reversed(doc['results']):
        if r['id']!=entry['region_id'] or entry['method'] in ('geometry',): continue
        if manual and entry['method']!='observation':continue
        info=entry['details']
        if not point_source(entry):continue
        key=info.get('feature') or info.get('manifest',{}).get('name') or info.get('protocol',{}).get('name') or entry['method']
        if name and name!=key:continue
        return dict(id=entry['id'],name=key,points=entry['points'])
    raise ValueError('Missing point layer for '+r['name']+'  '+name)


def prepare(doc,card,region,p):
    validate_protocol(p)
    pairs=regions(doc,card,region,p)
    if not pairs:
        raise ValueError('No matching fields. Select a region or change scope.')
    models=p['models'] if p['mode']=='model' else [None]
    if not models:
        raise ValueError('Choose a model from the local library.')
    if len(pairs)*len(models)>512:
        raise ValueError('Split this run into batches of up to 512 fields and models.')
    tasks=[]
    for c,r in pairs:
        if p['mode'] in OBJECT_MODES:
            object_plan(c,r,p)
        small={k:v for k,v in c.items() if k!='regions'}
        for key in models:
            task=dict(card=small,region=r,model=key)
            if p['mode'] in ('manual','spatial'):
                try:
                    task['source']=_source(doc,r,p['source'],p['mode']=='manual')
                    if p['reference']:
                        task['reference']=_source(doc,r,p['reference'])
                except ValueError as exc:
                    task['error']=str(exc)
            tasks.append(task)
    return deepcopy(tasks)


LEGACY_SCALE='This protocol uses sampled pixels. Choose a minimum area in µm² or original px² before running a larger field.'
NEED_MPP='Minimum area in µm² requires calibration on both axes.'
LOW_RESOLUTION='The minimum area spans fewer than 3 pixels across. Check calibration or use a higher-resolution image.'
TOO_LARGE='Full-resolution analysis exceeds 4096 tiles. Select a smaller region.'


def object_plan(card,r,p):
    """Preflight before any slide reads. Do not reinterpret a historical size limit."""
    w,h=r['rect'][2:]
    if p['format']==VERSION:
        if max(w,h)>p['edge']:
            raise ValueError(LEGACY_SCALE)
        return p['min_size'],p['edge'],1
    edge=min(p['edge'],1024)
    tiles=((w+edge-1)//edge)*((h+edge-1)//edge)
    if tiles>4096:
        raise ValueError(TOO_LARGE)
    minimum=p['min_size']
    if p['min_size_unit']=='um2':
        from decimal import Decimal
        x,y=card['info']['mpp']
        if not all(type(v) in (float,int) and math.isfinite(v) and v>0 for v in (x,y)):
            raise ValueError(NEED_MPP)
        # A sampling guard, not a biological cutoff. Use the coarser axis.
        if math.sqrt(4*minimum/math.pi)<3*max(x,y):
            raise ValueError(LOW_RESOLUTION)
        minimum=math.ceil(Decimal(str(minimum))/(Decimal(str(x))*Decimal(str(y))))
    return minimum,edge,tiles


def _mask(r,size,*,centres=False):
    from PIL import ImageDraw
    if centres and r.get('polygon'):
        from object_count import _inside
        return Image.fromarray(_inside(r,r['rect'],size)).convert('L')
    im=Image.new('L',size,0 if r.get('polygon') else 255)
    if r.get('polygon'):
        draw=ImageDraw.Draw(im)
        x,y,w,h=r['rect']
        for k,ring in enumerate([r['polygon'],*r.get('holes',[])]):
            draw.polygon([((a-x)*size[0]/w,(b-y)*size[1]/h) for a,b in ring],fill=0 if k else 255)
    return im


def frame(slide,r,edge):
    from slide_canvas import _read
    x,y,w,h=r['rect']
    f=min(1.,edge/max(w,h))
    size=tuple(max(1,round(n*f)) for n in (w,h))
    with slide.lock:
        img=_read(slide,tuple(r['rect']),size)
    return img.convert('RGB'),_mask(r,size)


def png_layer(layer):
    stream=io.BytesIO()
    layer.thumbnail((1024,1024),Image.Resampling.NEAREST)
    layer.save(stream,'PNG',compress_level=4)
    return base64.b64encode(stream.getvalue()).decode('ascii')


def decode_layer(value):
    if not isinstance(value,str) or len(value)>8_000_000:raise ValueError('Invalid layer size.')
    with Image.open(io.BytesIO(base64.b64decode(value,validate=True)),formats=('PNG',)) as img:
        if max(img.size)>1024:raise ValueError('Invalid layer size.')
        return img.convert('RGBA')


def _grid_color(values,valid):
    import numpy as np
    a=np.clip(values,0,1)
    out=np.zeros((*a.shape,4),dtype='uint8')
    out[:,:,0]=30+225*a
    out[:,:,1]=190-128*a
    out[:,:,2]=164-88*a
    out[:,:,3]=np.where(valid,85+95*a,0)
    return Image.fromarray(out)


def _qc(rgb,valid):
    import numpy as np
    from scipy import ndimage as ndi
    h,w=valid.shape
    gray=rgb.mean(axis=2)
    sat=rgb.max(axis=2)-rgb.min(axis=2)
    lap=ndi.laplace(gray)
    rows,cols=min(h,12),min(w,12)
    grid=np.zeros((rows,cols))
    present=np.zeros_like(grid,dtype=bool)
    tiles=[]
    issues={'Low detail':0,'Dense areas':0,'Colour outliers':0,'Empty':0,'Bright voids':0}
    tissue=valid & ((gray<219)|((sat>20)&(gray<246)))
    for i in range(rows):
        for j in range(cols):
            a=np.s_[i*h//rows:(i+1)*h//rows,j*w//cols:(j+1)*w//cols]
            valid_n=int(valid[a].sum())
            if not valid_n: continue
            present[i,j]=True
            mask=tissue[a]
            coverage=float(mask.sum()/valid_n)
            flags=[]
            focus=None
            if coverage<.05:
                flags.append('Empty')
            else:
                focus=float(lap[a][mask].var())
                if focus<24: flags.append('Low detail')
                if (gray[a][mask]<75).mean()>.24: flags.append('Dense areas')
                if (sat[a][mask]>128).mean()>.09:flags.append('Colour outliers')
                if coverage>.45:
                    void=ndi.binary_fill_holes(mask)&~mask&valid[a]
                    if void.sum()/valid_n>.08:flags.append('Bright voids')
            for k in flags:issues[k]+=1
            grid[i,j]=.32 if flags==['Empty'] else min(1.,len(flags)*.73)
            tiles.append(dict(row=i,col=j,coverage=round(coverage,4),
                              detail=round(focus,3) if focus is not None else None,flags=flags))
    m={'Reviewed tiles':len(tiles),'Flagged tiles':sum(bool(t['flags']) for t in tiles),**issues,
       'Tissue estimate':f'{tissue.sum()*100/max(1,valid.sum()):.1f}%'}
    return m,dict(quality_grid=tiles,grid_size=[rows,cols],mask_png=png_layer(_grid_color(grid,present)),
        note='Visual screening only. Flags reflect image properties at the recorded sampling scale. No artifact diagnosis.')


def _objects(rgb,valid,r,p):
    # Kept for reproducibility of version 1 protocols on unscaled fields only.
    if tuple(valid.shape[::-1])!=tuple(r['rect'][2:]):
        raise ValueError(LEGACY_SCALE)
    if p.get('min_size_unit')=='um2':
        raise ValueError(NEED_MPP)
    import numpy as np
    from scipy import ndimage as ndi
    from skimage.filters import threshold_otsu
    gray=rgb.mean(axis=2)
    channel={'dark':255-gray,'light':gray,'saturation':rgb.max(axis=2)-rgb.min(axis=2),
             'red':rgb[:,:,0],'green':rgb[:,:,1],'blue':rgb[:,:,2],
             'brown':np.clip(rgb[:,:,0]-rgb[:,:,2],0,255)}[p['channel']]
    vals=channel[valid]
    if not len(vals):raise ValueError('No pixels in the selected area.')
    auto=p['mode']=='segment'
    cut=float(threshold_otsu(vals)) if auto else p['threshold']
    mask=((channel>cut) if auto else (channel>=cut))&valid
    if auto:mask=ndi.binary_opening(mask)&valid
    labels,n=ndi.label(mask)
    sizes=np.bincount(labels.ravel())
    ids=np.flatnonzero(sizes>=p['min_size'])
    ids=ids[ids!=0]
    if len(ids)>MAX_POINTS:raise ValueError('Too many objects. Increase minimum size or choose a smaller region.')
    x,y,w,h=r['rect']
    sx,sy=w/labels.shape[1],h/labels.shape[0]
    points=[]
    means=[]
    classes=[]
    from slide_canvas import contains
    if len(ids):
        means_raw=ndi.mean(channel,labels,ids)
        index=ndi.center_of_mass(mask,labels,ids)
        boxes=ndi.find_objects(labels)
        for k,(row,col),value in zip(ids,index,means_raw):
            xy=[x+(col+.5)*sx,y+(row+.5)*sy]
            if not contains(r,*xy):
                # Centroids can lie inside an excluded hole. Use a valid component pixel.
                box=boxes[k-1]
                for iy,ix in np.argwhere(labels[box]==k):
                    xy=[float(x+(box[1].start+ix+.5)*sx),float(y+(box[0].start+iy+.5)*sy)]
                    if contains(r,*xy):break
                else: continue
            points.append([float(a) for a in xy])
            means.append(round(float(value),3))
            classes.append(next((s for limit,s in p['classes'] if value<=limit),p['target']))
    keep=np.zeros(len(sizes),bool)
    keep[ids]=True
    mask=keep[labels]
    overlay=np.zeros((*valid.shape,4),dtype='uint8')
    overlay[mask]=[15,144,119,125]
    from collections import Counter
    details=dict(channel=p['channel'],threshold=round(cut,4),pixel_count=int(mask.sum()),mask_png=png_layer(Image.fromarray(overlay)),
                 component_means=means,labels=classes,class_counts=dict(Counter(classes)))
    return points,details,float(mask.sum()/valid.sum()),float(channel[mask].mean()) if mask.any() else None


def clusters(coords,radius):
    """Single-link groups within radius. The Delaunay graph contains a Euclidean MST."""
    import numpy as np
    from scipy.spatial import Delaunay,QhullError
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    unique,idx=np.unique(coords,axis=0,return_inverse=True)
    if len(unique)<=1:return np.zeros(len(coords),int)
    try:
        if len(unique)==2:raise QhullError()
        triangles=Delaunay(unique).simplices
        edges=np.vstack([triangles[:,[0,1]],triangles[:,[1,2]],triangles[:,[0,2]]])
    except QhullError:
        # If collinear, lexicographic neighbours are sufficient.
        edges=np.column_stack([np.arange(len(unique)-1),np.arange(1,len(unique))])
    good=edges[np.linalg.norm(unique[edges[:,0]]-unique[edges[:,1]],axis=1)<=radius]
    graph=coo_matrix((np.ones(len(good)),(good[:,0],good[:,1])),shape=(len(unique),)*2)
    return connected_components(graph,directed=False)[1][idx.ravel()]


def _spatial(points,ref,r,card,p):
    import numpy as np
    from scipy.spatial import cKDTree
    x,y,w,h=r['rect']
    a=np.asarray(points,float).reshape((-1,2))
    mpp=card['info']['mpp']
    real=all(mpp)
    scale=np.array(mpp if real else [1.,1.])
    unit='µm' if real else 'px'
    area=ws.pixel_area(r)*scale.prod()/(1e6 if real else 1)
    den='mm²' if real else 'px²'
    density=len(points)/area
    metrics={}
    details={'point_count':len(a),'area':float(area),'area_unit':den,'density':float(density)}
    if 'Count' in p['measure']:metrics['Count']=len(a)
    if 'Density' in p['measure']:metrics['Density']=f'{density:.6g} /{den}'
    if 'Area' in p['measure']:metrics['Area']=f'{area:.6g} {den}'
    if 'Distance' in p['measure']:
        nearest=None
        if len(a) and ref is not None and ref['points']:
            nearest=cKDTree(np.asarray(ref['points'])*scale).query(a*scale,k=1)[0]
        elif len(a)>1 and ref is None:
            nearest=cKDTree(a*scale).query(a*scale,k=2)[0][:,1]
        metrics['Mean nearest']='—' if nearest is None else f'{nearest.mean():.5g} {unit}'
        metrics['Median nearest']='—' if nearest is None else f'{np.median(nearest):.5g} {unit}'
        if nearest is not None:
            metrics['Within radius']=f'{np.mean(nearest<=p["radius"])*100:.2f}%'
            details.update(nearest=np.round(nearest,5).tolist(),distance_unit=unit)
        if len(a):
            assigned=clusters(a*scale,p['radius'])
            counts=np.bincount(assigned)
            metrics['Groups of 2+']=int((counts>1).sum())
            metrics['Isolated points']=int((counts==1).sum())
            metrics['Largest group']=int(counts.max())
            details['cluster_ids']=assigned.tolist()
            details['clustering']='Single-link within radius, including singleton components'
            # Edge distances refer to the drawn compartment, never an inferred tissue type.
            if r.get('polygon'):
                from scipy.ndimage import distance_transform_edt
                ratio=1024/max(w,h)
                nx,ny=max(1,round(w*ratio)),max(1,round(h*ratio))
                m=np.asarray(_mask(r,(nx,ny),centres=p['format']==OBJECT_VERSION),bool)
                d=distance_transform_edt(np.pad(m,1),sampling=(h*scale[1]/ny,w*scale[0]/nx))[1:-1,1:-1]
                index=((a-[x,y])*ratio).astype(int)
                edge=d[index[:,1].clip(0,ny-1),index[:,0].clip(0,nx-1)]
                details['edge_sampling']=[nx,ny]
            else:
                edge=np.minimum((a-[x,y])*scale,([x+w,y+h]-a)*scale).min(axis=1)
            metrics['Near boundary']=int((edge<=p['radius']).sum())
            metrics['Mean edge distance']=f'{edge.mean():.5g} {unit}'
            details['radius_unit']=unit
    if len(a):
        grid,_,_=np.histogram2d(a[:,1],a[:,0],bins=(12,12),range=[[y,y+h],[x,x+w]])
        i,j=np.unravel_index(grid.argmax(),grid.shape)
        details.update(hotspot=[int(j),int(i)],grid=grid.astype(int).tolist())
        if 'Count' in p['measure']: metrics['Peak bin']=int(grid.max())
        if p['output']=='heatmap':
            heat=_grid_color(grid/grid.max(),grid>0).resize((384,384),Image.Resampling.NEAREST)
            from PIL import ImageChops
            heat.putalpha(ImageChops.multiply(heat.getchannel('A'),_mask(r,heat.size,centres=p['format']==OBJECT_VERSION)))
            details['mask_png']=png_layer(heat)
    return metrics,details


def execute(task,p,cancelled=lambda:False,progress=lambda i,n:None):
    validate_protocol(p)
    if task.get('error'):raise ValueError(task['error'])
    c,r=task['card'],task['region']
    mode=p['mode']
    plan=object_plan(c,r,p) if mode in OBJECT_MODES else None
    if cancelled():raise InterruptedError()
    if mode in ('model','stain','geometry'):
        model=None
        if mode=='model':
            from model_store import resolve
            model=resolve(task['model'])
        if mode=='model':
            import json
            manifest=json.loads(model.read_bytes())
            if manifest['format'] in {'xyxy','yolo','softctm'}:
                from large_job import run
                out=run(c,r,model,cancelled,progress)
            elif manifest['format'] in {'classification','segmentation'}:
                from large_dense import run
                out=run(c,r,model,cancelled,progress)
            else:
                out=ws.analyze(c,r,mode,model)
        else:
            out=ws.analyze(c,r,mode,model)
        out['details']['protocol']=deepcopy(p)
        return out
    ws.check_source(c)
    info={'region_id':r['id'],'signature':c['stamp'],'protocol':deepcopy(p)}
    points=[]
    if mode in ('spatial','manual'):
        points=task['source']['points']
        ref=task.get('reference')
        if ref and ref['id']==task['source']['id']:ref=None
        info['source_id']=task['source']['id']
        if ref:info['reference_id']=ref['id']
        metrics,extra=_spatial(points,ref,r,c,p)
        info.update(extra)
    else:
        import numpy as np
        slide=ws.open_registered(c)
        try:
            if p['format']==OBJECT_VERSION:
                from object_count import run
                points,extra,share,mean=run(slide,r,p,plan,cancelled,progress)
            else:
                img,mask=frame(slide,r,p['edge'])
                rgb=np.asarray(img,dtype=np.float32)
                valid=np.asarray(mask,dtype=bool)
                info['sampled_size']=list(img.size)
                info['downsampled']=list(img.size)!=r['rect'][2:]
                if mode=='quality':
                    metrics,extra=_qc(rgb,valid)
                else:
                    points,extra,share,mean=_objects(rgb,valid,r,p)
        finally:
            ws.release(slide)
        info.update(extra)
        if mode in OBJECT_MODES:
            if cancelled():raise InterruptedError()
            metrics,spatial=_spatial(points,None,r,c,p)
            if p['output']=='heatmap':info['object_mask_png']=info['mask_png']
            info.update(spatial)
            if 'Area'in p['measure']: metrics['Area fraction']=f'{share*100:.3f}%'
            if 'Intensity' in p['measure']:metrics['Mean channel']='—' if mean is None else round(mean,3)
            for name,count in extra['class_counts'].items():
                metrics['Class · '+name]=count
    if p['output']=='table':info.pop('mask_png',None)
    if not metrics:raise ValueError('Select a measurement available for this method.')
    ws.check_source(c)
    engine='native/3' if p['format']==OBJECT_VERSION else 'native/2'
    return dict(id=ws.uid(),time=ws.now(),method='analysis',engine=engine,metrics=metrics,points=points,
                details=info,**ws.snapshot(c,r))
