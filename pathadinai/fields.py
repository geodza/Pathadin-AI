"""V2 architectural fields with explicit scale, deterministic plans and byte previews."""

import hashlib

import time

import math

import numpy as np
from scipy import ndimage

from pathlib import Path

from PIL import Image, ImageDraw

from .slide import rgb, png

from .protocol import digest

from .engine import synthesis_calls





def fragment_bounds(mask):
    """Eight-connected components, sorted by their top-left level-zero origin."""
    image = mask.image
    labels,count = ndimage.label(np.asarray(image), structure=np.ones((3,3),dtype=bool))
    if count > 50000:
        raise ValueError('More than 50,000 tissue fragments. Refine the mask before planning.')
    boxes = []
    for rows,cols in ndimage.find_objects(labels,max_label=count):
        x = cols.start*mask.width//image.width
        y = rows.start*mask.height//image.height
        right = (cols.stop*mask.width+image.width-1)//image.width
        bottom = (rows.stop*mask.height+image.height-1)//image.height
        boxes.append([x,y,right-x,bottom-y])
    return sorted(boxes,key=lambda box:(box[1],box[0]))


def _starts(origin, length, extent, overlap):
    """Stop when the preceding field already reaches the edge."""
    step = max(1,round(extent*(1-overlap)))
    count = 1 + (max(0,length-extent)+step-1)//step
    return range(origin,origin+count*step,step)


def plan(slide,settings,mask=None):
    regions = fragment_bounds(mask) if mask else [[0,0,*slide.dimensions]]
    if not regions:raise ValueError('The selected tissue mask is empty')
    primary = _single_plan(slide,settings,mask,regions)
    magnification = settings.get('second_pass')
    if magnification is None: return primary
    if magnification not in (5,10): raise ValueError('Second pass must be 5x or 10x')
    try: objective=float(slide.objective)
    except (TypeError,ValueError): raise ValueError('Second pass requires scanner objective metadata; disable it for uncalibrated images.')
    if not math.isfinite(objective) or objective<=magnification:
        raise ValueError('Second pass magnification must be lower than the scanner objective.')
    secondary = _single_plan(slide,{**settings,'mode':'magnification','size':magnification,
                                  'output_edge':1024,'detail':False,'second_pass':None},mask,regions)
    for f in primary['fields']: f['pass']='primary'
    mapping={f['id']:f"a{i:07d}" for i,f in enumerate(secondary['fields'])}
    for f in secondary['fields']:
        f['id']=mapping[f['id']];f['pass']='architecture';f['nominal_magnification']=magnification
    primary['passes']=[{'id':'primary','field_count':len(primary['fields']),'batch_count':len(primary['batches'])},
                       {'id':'architecture','nominal_magnification':magnification,'output_edge':1024,
                        'field_count':len(secondary['fields']),'batch_count':len(secondary['batches'])}]
    primary['fields']+=secondary['fields']
    primary['batches'] += [[mapping[t] for t in batch] for batch in secondary['batches']]
    primary['planned_calls']=len(primary['batches'])+synthesis_calls(len(primary['batches']))
    primary.pop('plan_hash',None);primary['plan_hash']=digest(primary)
    return primary


def _single_plan(slide,settings,mask,regions):

    mode=settings['mode'];value=settings['size'];edge=settings['output_edge']

    if mode=='physical' and (getattr(slide,'pixel_only',False) or not all(slide.mpp)):

        raise ValueError('Physical field size needs calibrated microns per pixel. Choose percentage mode for uncalibrated images.')

    if mode=='magnification':

        try: objective=float(slide.objective)

        except (TypeError,ValueError): raise ValueError('Nominal magnification requires scanner objective metadata. Use physical size or percentage instead.')

        if not math.isfinite(objective) or objective<=0 or value>objective or not edge:

            raise ValueError('Choose a magnification no higher than the scanner objective and a 256–2048 pixel output.')

    overlap=settings.get('overlap',0)

    if not 0<=overlap<=0.3: raise ValueError('Overlap must be between 0 and 30 percent')

    if mode=='relative' and value>100:
        raise ValueError('Percentage must be at most 100')
    calibrated = not getattr(slide,'pixel_only',False) and all(slide.mpp)
    fields=[]
    seen=set()


    for region_index,(x,y,w,h) in enumerate(regions):

        if mode=='physical':fw,fh=[max(1,round(value/m)) for m in slide.mpp]

        elif mode=='magnification':fw=fh=max(1,round(edge*objective/value))

        else:fw,fh=max(1,round(w*value/100)),max(1,round(h*value/100))

        for yy in _starts(y,h,fh,overlap):

            for xx in _starts(x,w,fw,overlap):

                right,bottom=slide.dimensions if mode!='relative' else (x+w,y+h)

                rect=[xx,yy,min(fw,right-xx),min(fh,bottom-yy)]

                if tuple(rect) in seen or (mask and not mask.intersects(rect)):continue
                seen.add(tuple(rect))

                if len(fields)>=50000:raise ValueError('More than 50,000 fields. Increase field size or refine the mask.')

                ow,oh=output_size(rect,edge)

                if ow*oh>16_000_000:raise ValueError('A native field exceeds 16 million pixels. Select a 256–2048 pixel architectural view or a smaller field.')

                field={'id':f't{len(fields):07d}','rect':rect,'fragment':region_index+1,

                       'content_pixels':[ow,oh], 'physical_size_um':None if not calibrated else [rect[2]*slide.mpp[0],rect[3]*slide.mpp[1]],

                       'effective_mpp':None if not calibrated else [rect[2]*slide.mpp[0]/ow,rect[3]*slide.mpp[1]/oh]}

                if settings['detail'] and (max(rect[2:])>512 or [ow,oh]!=rect[2:]):

                    dw,dh=min(512,rect[2]),min(512,rect[3])

                    field['detail_rect']=[xx+(rect[2]-dw)//2,yy+(rect[3]-dh)//2,dw,dh]

                fields.append(field)

    if not fields:raise ValueError('No fields intersect the selected tissue')

    batches=[]

    # Keep neighbors from one fragment together; do not mix separate fragments in a batch.

    for f in fields:

        if not batches or len(batches[-1])>=settings['batch_size'] or fields[int(batches[-1][0][1:])]['fragment']!=f['fragment']:batches.append([])

        batches[-1].append(f['id'])

    result={'version':'pathadin-fields-v2','settings':settings,'slide':slide.info(),

            'mask_revision':mask.metadata['revision'] if mask else None,'regions':regions,'fields':fields,'batches':batches,

            'planned_calls':len(batches)+synthesis_calls(len(batches))}

    result['plan_hash']=digest(result)

    return result





def output_size(rect,edge):

    w,h=rect[2:];scale=1 if edge==0 else min(1,edge/max(w,h))

    return max(1,round(w*scale)),max(1,round(h*scale))





def render(slide,rect,size):

    x,y,w,h=rect;ow,oh=size

    with slide.lock:

        if getattr(slide,'isyntax',False):
            return slide.handle.render(rect,(ow,oh))

        if slide.raster:

            return slide.image.resize((ow,oh),Image.Resampling.LANCZOS,box=(x,y,x+w,y+h))

        ratio=min(w/ow,h/oh)

        level=max(i for i,d in enumerate(slide.downsamples) if d<=ratio)

        ds=slide.downsamples[level]

        im=rgb(slide.handle.read_region((x,y),level,(math.ceil(w/ds),math.ceil(h/ds))))

        return im.resize((ow,oh),Image.Resampling.LANCZOS,box=(0,0,w/ds,h/ds))





def field_images(slide,field):

    result=[(field['id'],png(render(slide,field['rect'],field['content_pixels'])))]

    if 'detail_rect' in field:

        rect=field['detail_rect'];result.append((field['id']+'-detail',png(render(slide,rect,rect[2:]))))

    return result





def locator(slide,fields,overview=None):

    im=(overview or slide.overview(1024)).copy();draw=ImageDraw.Draw(im)

    sx,sy=im.width/slide.dimensions[0],im.height/slide.dimensions[1]

    for f in fields:

        x,y,w,h=f['rect'];draw.rectangle((x*sx,y*sy,(x+w)*sx,(y+h)*sy),outline='#00a85a',width=2)

        draw.text((x*sx,y*sy),f['id'],fill='#005c35')

    return png(im)





def prepare_fields(slide,folder,settings,mask,progress,cancelled,*,planned=None):
    # Only the in-memory plan just built on the server is reusable. The browser
    # supplies a fingerprint, never field geometry or paths.
    p=planned if planned is not None else plan(slide,settings,mask)
    if planned is not None and (p['settings']!=settings or p['slide']!=slide.info()
            or p['mask_revision']!=(mask.metadata['revision'] if mask else None)
            or p['plan_hash']!=digest({k:v for k,v in p.items() if k!='plan_hash'})):
        raise ValueError('The preview plan no longer matches the slide or mask. Preview again.')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)

    overview=png(slide.overview(1024));(folder/'overview.png').write_bytes(overview)

    fields=[dict(field) for field in p['fields']];aux=[]
    last_update=time.monotonic()

    for i,f in enumerate(fields):

        if cancelled():raise InterruptedError('Preparation cancelled')

        for tid,data in field_images(slide,f):

            (folder/(tid+'.png')).write_bytes(data)

            if tid==f['id']:f['sha256']=hashlib.sha256(data).hexdigest()

            else:aux.append({'id':tid,'parent_tile_id':f['id'],'rect':f['detail_rect'],'sha256':hashlib.sha256(data).hexdigest(),'kind':'native_center_detail'})

        if i+1 == len(fields) or time.monotonic()-last_update >= .5:
            progress(i+1,len(fields))
            last_update=time.monotonic()
    # repack draws the locator for each final batch using the saved overview.


    manifest={'protocol':'wsi-fields-v2','slide':slide.info(),'target_mpp':'native','analysis_mpp':slide.info()['mpp'],

              'field_settings':settings,'plan_hash':p['plan_hash'],'tile_edge':settings['output_edge'],

              'overview':{'id':'overview','sha256':hashlib.sha256(overview).hexdigest()},

              'tiles':fields,'auxiliary_images':aux,'batches':p['batches'],'rejected_rects':[],

              'tissue_mask':mask.snapshot(folder) if mask else None,

              'coverage':{'mode':'all_mask_intersecting_fields' if mask else 'full_image_fields',

                          'retained_tiles':len(fields),'rejected_tiles':0,'retained_area_mm2':None,

                          'note':'All fields touching the mask are included. Architectural images may be resized. Native center details are samples, not exhaustive native coverage. Fragment bounding boxes may overlap.'}}

    if p.get('passes'):manifest['passes']=p['passes']


    from .packing import repack

    return repack(folder,manifest,cancelled=cancelled)





def central_batch(planned,mask=None,pass_id=None):

    """Preview a field centered on actual tissue in the largest fragment bbox."""

    regions=planned['regions']
    used={f['fragment'] for f in planned['fields'] if pass_id is None or f.get('pass','primary')==pass_id}
    if not used:raise ValueError('Requested preview pass is unavailable')
    fragment=max(sorted(used),key=lambda i:regions[i-1][2]*regions[i-1][3])

    x,y,w,h=regions[fragment-1];cx,cy=x+w/2,y+h/2

    candidates=[f for f in planned['fields'] if f['fragment']==fragment and (pass_id is None or f.get('pass','primary')==pass_id)]


    def score(f):

        a,b,c,d=f['rect'];px,py=a+c/2,b+d/2

        on_tissue=True

        if mask:

            mx=min(mask.image.width-1,max(0,int(px*mask.image.width/mask.width)))

            my=min(mask.image.height-1,max(0,int(py*mask.image.height/mask.height)))

            on_tissue=bool(mask.image.getpixel((mx,my)))

        return (not on_tissue,((px-cx)/w)**2+((py-cy)/h)**2)

    chosen=min(candidates,key=score)['id']

    return next(i for i,b in enumerate(planned['batches']) if chosen in b)
