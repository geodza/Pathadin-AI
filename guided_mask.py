"""Click-guided binary segmentation on a bounded RGB grid, entirely local."""
from copy import deepcopy
import math

import numpy as np
from PIL import Image,ImageChops,ImageFilter
from scipy import ndimage as ndi

import workspace as ws
from analysis_engine import frame,decode_layer,png_layer
from mask_editor import MaskLayer
from slide_canvas import contains


ALGORITHM='rgb-distance-connected/1'
LIMIT=256


def segment(rgb,valid,seeds):
    """Classify by color and proximity. Keep only islands reached by an object click.

    Coordinates are grid indices. Restrict connectivity to the annotation, including
    any exclusions. The seed constraints also hold on monochrome and single-row images.
    """
    classes=set(seeds.values())
    if classes!={False,True}:
        return None

    # A 32-cubed color table keeps memory bounded independently of point count.
    y,x=np.indices((rgb.height,rgb.width),dtype=np.float32)
    pixels=np.asarray(rgb,dtype=np.uint16)
    levels=pixels>>3
    keys=(levels[:,:,0]*32+levels[:,:,1])*32+levels[:,:,2]
    bins=np.indices((32,32,32),dtype=np.float32).reshape(3,-1)*8+3.5

    def distance(cls):
        coords=[p for p,flag in seeds.items() if flag==cls]
        markers=np.zeros(keys.shape,dtype=bool)
        colors=set()
        for i,j in coords:
            markers[j,i]=True
            colors.add(tuple(pixels[j,i]))
        cost=np.full(32**3,np.inf,dtype=np.float32)
        for r,g,b in colors:
            np.minimum(cost,(bins[0]-r)**2+(bins[1]-g)**2+(bins[2]-b)**2,out=cost)
        if len(coords)<12:
            dist=np.full(keys.shape,np.inf,dtype=np.float32)
            for i,j in coords:
                np.minimum(dist,(x-i)**2+(y-j)**2,out=dist)
            np.sqrt(dist,out=dist)
        else:
            dist=ndi.distance_transform_edt(~markers).astype(np.float32)
        return markers,np.sqrt(cost)[keys],dist

    pos,cp,dp=distance(True)
    neg,cn,dn=distance(False)
    # Locality separates touching regions with similar colors. A noise allowance
    # reduces sensitivity to small RGB changes on near-uniform fields.
    confidence=(cn-cp)/(cn+cp+12.)+.38*(dn-dp)/(dn+dp+1.)
    allowed=np.asarray(valid)>0
    candidate=((confidence>0) | pos) & ~neg & allowed
    body=ndi.binary_propagation(pos,mask=candidate)
    return Image.fromarray((body & allowed).astype(np.uint8)*255)


class GuidedLayer(MaskLayer):
    """Editing state for an unsaved revision. A click never mutates a stored result."""
    def __init__(self,card,region,slide,prior=None):
        ws.check_source(card)
        image,self.valid=frame(slide,region,1024)
        ws.check_source(card)
        self.region=region
        self.size=image.size
        self.total=self.valid.histogram()[255]
        if self.total<2:
            raise ValueError('Choose a region with at least two valid pixels.')
        _,_,w,h=region['rect']
        self.pitch=[w/image.width,h/image.height]
        self.classes=[]
        self.class_name=region.get('label','')
        self.image=image.filter(ImageFilter.GaussianBlur(radius=.75))
        self.source=dict(**ws.snapshot(card,region),id=None,time=None,engine=None,method='region',
                         details=dict(sampled_size=list(self.size)))
        self.history=[]
        self.seeds={}
        self.data=None
        self.edits=Image.new('L',self.size,0)
        if prior and prior['region_id']==region['id'] and prior.get('engine')=='mask-review/1':
            previous=prior.get('details',{}).get('guidance')
            if previous:
                self.restore(prior,previous)

    def xy(self,point):
        x,y=point
        left,top,_,_=self.region['rect']
        if not contains(self.region,x,y):
            return None
        pos=math.floor((x-left)/self.pitch[0]),math.floor((y-top)/self.pitch[1])
        if not (0<=pos[0]<self.size[0] and 0<=pos[1]<self.size[1] and self.valid.getpixel(pos)):
            return None
        return pos

    def restore(self,prior,params):
        if (params.get('algorithm')!=ALGORITHM or prior['signature']!=self.source['signature']
                or prior['slide_id']!=self.source['slide_id'] or prior['rect']!=self.region['rect']
                or prior.get('polygon')!=self.region.get('polygon')
                or prior.get('holes',[])!=self.region.get('holes',[])):
            raise ValueError('Invalid mask source.')
        for key,flag in (('foreground',True),('background',False)):
            points=params.get(key)
            if not isinstance(points,list) or not points or len(self.seeds)+len(points)>LIMIT:
                raise ValueError('Invalid mask points.')
            for pt in points:
                if not (isinstance(pt,list) and len(pt)==2 and
                        all(type(v) in (float,int) and math.isfinite(v) for v in pt)):
                    raise ValueError('Invalid mask points.')
                pos=self.xy(pt)
                if pos is None or pos in self.seeds:
                    raise ValueError('Invalid mask points.')
                self.seeds[pos]=(tuple(pt),flag)
        if params.get('brush_png'):
            edits=decode_layer(params['brush_png']).getchannel('R')
            if edits.size!=self.size or any(v not in (0,127,255) for n,v in edits.getcolors()):
                raise ValueError('Invalid brush layer.')
            self.edits=ImageChops.multiply(self.valid,edits)
        loaded=decode_layer(prior['details']['mask_png']).getchannel('A')
        if loaded.size!=self.size:
            raise ValueError('Invalid mask dimensions.')
        self.data=ImageChops.multiply(self.valid,loaded.point([0]+[255]*255))
        self.class_name=prior['details'].get('class_name','')
        self.source=prior

    def begin(self):
        # Snapshot mutable pixel buffers once per stroke, never once per mouse move.
        self.history=self.history[-15:]+[(self.seeds.copy(),self.edits.copy(),
                                         self.data.copy() if self.data is not None else None)]

    def undo(self):
        if self.history:
            self.seeds,self.edits,self.data=self.history.pop()

    def clear(self):
        self.begin()
        self.seeds={}
        self.data=None
        self.edits=Image.new('L',self.size,0)

    def add(self,point,positive):
        at=self.xy(point)
        if at is None:
            return False
        if at not in self.seeds and len(self.seeds)>=LIMIT:
            raise ValueError(f'Use up to {LIMIT} points.')
        seeds=self.seeds.copy()
        seeds[at]=(tuple(point),bool(positive))
        fresh=segment(self.image,self.valid,{pt:mark for pt,(_,mark) in seeds.items()})
        self.begin()
        self.seeds=seeds
        self.edits.putpixel(at,0)
        if fresh is not None and self.edits.getbbox():
            fresh.paste(0,mask=self.edits.point(lambda p:255 if p==127 else 0))
            fresh.paste(255,mask=self.edits.point(lambda p:255 if p==255 else 0))
        self.data=fresh
        return True

    def mark(self,a,b,width,erase=False):
        if self.data is not None:
            super().mark(a,b,width,erase)
            self.stroke(self.edits,a,b,width,127 if erase else 255)
            self.edits=ImageChops.multiply(self.valid,self.edits)

    def metadata(self):
        data=deepcopy(super().metadata())
        prompts=dict(algorithm=ALGORITHM,foreground=[],background=[],
                     coordinates='slide level zero',grid=list(self.size))
        for pt,positive in self.seeds.values():
            prompts['foreground' if positive else 'background'].append(list(pt))
        if self.edits.getbbox():
            prompts['brush_png']=png_layer(self.edits.copy())
            prompts['brush_values']={'unchanged':0,'erase':127,'paint':255}
        data.update(guidance=prompts,sampled_size=list(self.size),
                    downsampled=list(self.size)!=list(self.region['rect'][2:]))
        return data
