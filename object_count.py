"""Bounded full-resolution threshold/segmentation. Only the display mask is sampled."""
from collections import Counter
import numpy as np
from scipy import ndimage as ndi
from PIL import Image

# Maximum number of provisional labels across all tiles, including fragments.
# The separate output limit is applied only after merging and filtering.
MAX_FRAGMENTS=500_000


def _channel(image, name):
    """Integer histogram bins. Dark and light are in thirds of one grey level."""
    rgb=np.asarray(image,dtype=np.uint8)
    if name in ('dark','light'):
        values=rgb.sum(axis=2,dtype=np.uint16)
        return 765-values if name=='dark' else values
    if name=='saturation':
        return rgb.max(axis=2)-rgb.min(axis=2)
    if name=='brown':
        return np.maximum(rgb[:,:,0].astype(np.int16)-rgb[:,:,2],0).astype(np.uint8)
    return rgb[:,:,('red','green','blue').index(name)]


def _samples(length,count):
    return ((np.arange(count)+.5)*length/count).astype(np.int64)


def _inside(region,box,size=None):
    """Scan level-zero pixel centres with the viewer's half-open even-odd rule."""
    x,y,width,height=box
    w,h=size or (width,height)
    if not region.get('polygon'):
        return np.ones((h,w),bool)
    if size:
        # Sample exactly the same source pixels as the stored overlay. Avoid
        # building a full level-zero mask just to review a small preview.
        xs=x+_samples(width,w)+.5
        ys=y+_samples(height,h)+.5
    toggle=np.zeros((h,w+1),np.uint8)
    for ring in [region['polygon'],*region.get('holes',[])]:
        a,b=ring[-1]
        for c,d in ring:
            if size:
                lo,hi=ys.searchsorted([min(b,d),max(b,d)])
            else:
                lo,hi=max(0,min(b,d)-y),min(h,max(b,d)-y)
            if lo<hi:
                rows=ys[lo:hi] if size else np.arange(lo,hi)+y+.5
                hit=c+(a-c)*(rows-d)/(b-d)
                col=xs.searchsorted(hit) if size else np.ceil(hit-x-.5).astype(np.int64).clip(0,w)
                toggle[np.arange(lo,hi),col]^=1
            a,b=c,d
    np.bitwise_xor.accumulate(toggle,axis=1,out=toggle)
    return toggle[:,:w].view(bool)


def _tiles(rect,edge):
    x,y,w,h=rect
    for top in range(y,y+h,edge):
        for left in range(x,x+w,edge):
            yield left,top,min(edge,x+w-left),min(edge,y+h-top)


def _pixels(slide,region,box,key,pad=0):
    from slide_canvas import _read
    x,y,w,h=box
    if pad:
        a,b,rw,rh=region['rect']
        left,top=max(a,x-pad),max(b,y-pad)
        width,height=min(a+rw,x+w+pad)-left,min(b+rh,y+h+pad)-top
        box=left,top,width,height
        core=np.s_[y-top:y-top+h,x-left:x-left+w]
    else:
        core=np.s_[:,:]
    with slide.lock:
        img=_read(slide,box,box[2:])
    if img.size!=box[2:]:
        raise ValueError('Slide reader returned a different pixel grid.')
    return _channel(img.convert('RGB') if img.mode!='RGB' else img,key),_inside(region,box),core


def _otsu(hist):
    """Use one field-wide histogram so changing the tile grid cannot change the cut."""
    from skimage.filters import threshold_otsu
    occupied=np.flatnonzero(hist)
    if not len(occupied):
        raise ValueError('No pixels in the selected area.')
    if len(occupied)==1:
        return int(occupied[0])
    return int(threshold_otsu(hist=(hist,np.arange(len(hist)))))


class _Components:
    """Merge 4-connected components across tile seams without retaining full tiles."""
    def __init__(self,rect,minimum):
        self.x,self.y,self.width,self.height=rect
        self.minimum=minimum
        self.parent=[0]
        self.parts=[]
        self.above={}
        self.left=None
        self.valid=0
        # The small array holds provisional IDs until the minimum area is applied.
        f=min(1.,1024/max(self.width,self.height))
        w,h=max(1,round(self.width*f)),max(1,round(self.height*f))
        self.preview=np.zeros((h,w),np.int32)
        self.cols=_samples(self.width,w)
        self.rows=_samples(self.height,h)

    def root(self,k):
        while self.parent[k]!=k:
            self.parent[k]=self.parent[self.parent[k]]
            k=self.parent[k]
        return k

    def join(self,a,b):
        adjacent=(a!=0)&(b!=0)
        if not adjacent.any():
            return
        pairs=np.stack((a[adjacent],b[adjacent]),axis=1)
        for i,j in np.unique(pairs,axis=0):
            s,t=self.root(int(i)),self.root(int(j))
            if s!=t:
                self.parent[max(s,t)]=min(s,t)

    def add(self,box,values,valid,foreground):
        x,y,w,h=box
        x-=self.x
        y-=self.y
        self.valid+=int(valid.sum())
        labels,n=ndi.label(foreground)
        counts=np.bincount(labels.ravel(),minlength=n+1)
        candidate=counts>=self.minimum
        # An undersized part can meet the cutoff after joining another tile.
        if x:candidate[labels[:,0]]=True
        if y:candidate[labels[0]]=True
        if x+w<self.width:candidate[labels[:,-1]]=True
        if y+h<self.height:candidate[labels[-1]]=True
        candidate[0]=False
        ids=np.flatnonzero(candidate)
        base=len(self.parent)
        if base+len(ids)-1>MAX_FRAGMENTS:
            raise ValueError('Too many object fragments. Select a smaller region.')
        lookup=np.zeros(n+1,np.int32)
        if len(ids):
            lookup[ids]=np.arange(base,base+len(ids))
            self.parent.extend(range(base,base+len(ids)))
            # Work only on retained pixels. Store sums, never averages of fragments.
            iy,ix=np.nonzero(candidate[labels])
            k=lookup[labels[iy,ix]]-base
            first=np.full(len(ids),self.width*self.height,dtype=np.int64)
            np.minimum.at(first,k,(iy+y)*self.width+ix+x)
            self.parts.append((counts[ids],np.bincount(k,ix+x),np.bincount(k,iy+y),
                               np.bincount(k,values[iy,ix]),first))
        if x:
            self.join(self.left,lookup[labels[:,0]])
        if y:
            self.join(self.above[x],lookup[labels[0]])
        self.left=lookup[labels[:,-1]]
        self.above[x]=lookup[labels[-1]]
        i,j=self.cols.searchsorted([x,x+w])
        a,b=self.rows.searchsorted([y,y+h])
        self.preview[a:b,i:j]=lookup[labels[np.ix_(self.rows[a:b]-y,self.cols[i:j]-x)]]

    def finish(self,region,p,divisor,limit):
        from slide_canvas import contains
        if not self.valid:
            raise ValueError('No pixels in the selected area.')
        if not self.parts:
            return [],[],[],0,None,np.zeros_like(self.preview,bool)
        roots=np.array([self.root(i) for i in range(len(self.parent))],dtype=np.int32)
        size,xsum,ysum,signal,first=(np.concatenate(col) for col in zip(*self.parts))
        def aggregate(arr):
            return np.bincount(roots[1:],arr,minlength=len(roots))
        size=aggregate(size)
        keep=size>=self.minimum
        ids=np.flatnonzero(keep)
        if len(ids)>limit:
            raise ValueError('Too many objects. Increase minimum size or choose a smaller region.')
        xs,ys,sums=aggregate(xsum),aggregate(ysum),aggregate(signal)
        anchor=np.full(len(roots),self.width*self.height,dtype=np.int64)
        np.minimum.at(anchor,roots[1:],first)
        # Match the order of whole-image labelling, independent of tile layout.
        ids=ids[np.argsort(anchor[ids])]
        points,means,classes=[],[],[]
        for i in ids:
            x=self.x+float(xs[i]/size[i])+.5
            y=self.y+float(ys[i]/size[i])+.5
            if region.get('polygon') and not contains(region,x,y):
                # The centroid of an annulus can lie in an excluded hole.
                dy,dx=divmod(int(anchor[i]),self.width)
                x,y=self.x+dx+.5,self.y+dy+.5
                if not contains(region,x,y):
                    raise ValueError('Object centre lies outside the selected area.')
            value=float(sums[i]/size[i]/divisor)
            points.append([x,y])
            means.append(round(value,3))
            classes.append(next((s for bound,s in p['classes'] if value<=bound),p['target']))
        pixels=int(size[ids].sum())
        mean=float(sums[ids].sum()/pixels/divisor) if pixels else None
        return points,means,classes,pixels,mean,keep[roots[self.preview]]


def run(slide,region,p,plan,cancelled,progress):
    from analysis_engine import png_layer,MAX_POINTS
    minimum,edge,tiles=plan
    auto=p['mode']=='segment'
    key=p['channel']
    divisor=3 if key in ('dark','light') else 1
    total=tiles*(2 if auto else 1)
    rect=region['rect']
    def check():
        if cancelled():
            raise InterruptedError()
    if auto:
        hist=np.zeros(255*divisor+1,np.int64)
        for i,box in enumerate(_tiles(rect,edge),1):
            check()
            values,valid,_=_pixels(slide,region,box,key)
            hist+=np.bincount(values[valid],minlength=len(hist))
            progress(i,total)
        cut=_otsu(hist)
    else:
        cut=p['threshold']*divisor
    components=_Components(rect,minimum)
    for i,box in enumerate(_tiles(rect,edge),1):
        check()
        # Opening = one erosion followed by one dilation. Read a two-pixel halo
        # for both operations, then count each pixel only in its own tile.
        values,valid,core=_pixels(slide,region,box,key,2 if auto else 0)
        mask=ndi.binary_opening((values>cut)&valid) if auto else (values>=cut)
        components.add(box,values[core],valid[core],(mask&valid)[core])
        progress(i+(tiles if auto else 0),total)
    check()
    points,means,classes,pixels,mean,preview=components.finish(region,p,divisor,MAX_POINTS)
    overlay=np.zeros((*preview.shape,4),np.uint8)
    overlay[preview]=[15,144,119,125]
    details=dict(channel=key,threshold=round(cut/divisor,4),pixel_count=pixels,
                 sampled_size=list(rect[2:]),downsampled=False,min_area_px=minimum,
                 tile_edge=edge,tile_count=tiles,valid_pixel_count=components.valid,region_sampling='pixel-centres',
                 mask_size=list(preview.shape[::-1]),mask_png=png_layer(Image.fromarray(overlay)),
                 component_means=means,labels=classes,class_counts=dict(Counter(classes)))
    return points,details,pixels/components.valid,mean
