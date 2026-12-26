"""Polygon measurements by exact piecewise-linear scanline integration (pixel coordinates)."""
import math


def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def intersection_y(a,b,c,d):
    dx,dy=b[0]-a[0],b[1]-a[1];ex,ey=d[0]-c[0],d[1]-c[1]
    den=dx*ey-dy*ex
    if abs(den)<1e-12:return None
    t=((c[0]-a[0])*ey-(c[1]-a[1])*ex)/den
    u=((c[0]-a[0])*dy-(c[1]-a[1])*dx)/den
    return a[1]+t*dy if 0<=t<=1 and 0<=u<=1 else None

def validate_polygon(points,dimensions):
    if not 3<=len(points)<=128:raise ValueError('Use 3–128 vertices per polygon')
    w,h=dimensions
    if any(not math.isfinite(v) for p in points for v in p):raise ValueError('Coordinates must be finite')
    if any(not 0<=x<=w or not 0<=y<=h for x,y in points):raise ValueError('Region extends outside the image')
    edges=list(zip(points,points[1:]+points[:1]))
    for i,(a,b) in enumerate(edges):
        if a==b:raise ValueError('Duplicate consecutive vertices')
        for j,(c,d) in enumerate(edges[i+1:],i+1):
            if j==i+1 or (i==0 and j==len(edges)-1):continue
            if intersection_y(a,b,c,d) is not None:raise ValueError('Polygon crosses itself; move the crossing vertices')
            if abs(cross(a,b,c))<1e-9 and abs(cross(a,b,d))<1e-9:
                if max(min(a[0],b[0]),min(c[0],d[0]))<=min(max(a[0],b[0]),max(c[0],d[0])) and max(min(a[1],b[1]),min(c[1],d[1]))<=min(max(a[1],b[1]),max(c[1],d[1])):raise ValueError('Polygon edges overlap')
    if abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in edges))/2<1e-6:raise ValueError('Region has no area')

def merged(intervals):
    out=[]
    for a,b in sorted(intervals):
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out

def _bands(regions):
    """Sweep edge spans in Y. Only simultaneously active edges can cross."""
    edges, cuts = [],set()
    for i,region in enumerate(regions):
        kind = region['kind']
        if kind not in ('tumour','tissue','exclusion'):
            continue
        points = region['points']
        for a,b in zip(points,points[1:]+points[:1]):
            cuts.add(a[1])
            if a[1] != b[1]:
                edges.append((min(a[1],b[1]),max(a[1],b[1]),i,kind,a,b))
    edges.sort(key=lambda e:e[0])
    active = []
    for edge in edges:
        lo,hi,_,_,a,b = edge
        active = [old for old in active if old[1]>lo]
        for _,top,_,_,c,d in active:
            if max(a[0],b[0])<min(c[0],d[0]) or max(c[0],d[0])<min(a[0],b[0]):
                continue
            y = intersection_y(a,b,c,d)
            if y is not None and lo < y < min(hi,top):
                cuts.add(y)
        active.append(edge)
    ys = sorted(cuts)
    index,active = 0,[]
    for low,high in zip(ys,ys[1:]):
        active = [e for e in active if e[1]>low]
        while index<len(edges) and edges[index][0]<=low:
            active.append(edges[index])
            index+=1
        if active:
            yield low,high,active


def _spans(active,y):
    # Pair crossings within each polygon before taking the union by class.
    intersections = {}
    for _,_,index,kind,a,b in active:
        x=a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
        intersections.setdefault((kind,index),[]).append(x)
    spans={'tumour':[], 'tissue':[], 'exclusion':[]}
    for (kind,_),xs in intersections.items():
        xs.sort()
        spans[kind].extend(zip(xs[::2],xs[1::2]))
    return {kind:merged(pairs) for kind,pairs in spans.items()}


def difference(a,b):
    out=[]
    for l,r in a:
        for x,y in b:
            if y<=l or x>=r:continue
            if x>l:out.append([l,min(x,r)])
            l=max(l,y)
            if l>=r:break
        if l<r:out.append([l,r])
    return out

def intersect(a,b):return [[max(l,x),min(r,y)] for l,r in a for x,y in b if max(l,x)<min(r,y)]

def measurements(regions,mpp):
    areas=[0.,0.,0.]
    for low,high,active in _bands(regions):
        for y in (low+(high-low)*.25,low+(high-low)*.75):
            spans=_spans(active,y)
            tumour=difference(spans['tumour'],spans['exclusion'])
            tissue=difference(spans['tissue'],spans['exclusion'])
            within=intersect(tumour,tissue)
            for i,parts in enumerate([tumour,tissue,within]):
                areas[i]+=sum(b-a for a,b in parts)*(high-low)/2


    factor=mpp[0]*mpp[1]/1e6 if all(mpp) else None
    individual=[]
    for r in regions:
        p=r['points'];area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p,p[1:]+p[:1])))/2
        individual.append({'id':r.get('id'),'area_px2':area,'area_mm2':area*factor if factor else None})
    return {'individual_areas':individual,'tumour_area_px2':areas[0],'tissue_area_px2':areas[1],'tumour_within_tissue_px2':areas[2],
            'tumour_area_mm2':areas[0]*factor if factor else None,'tissue_area_mm2':areas[1]*factor if factor else None,
            'tumour_area_percent':100*areas[2]/areas[1] if areas[1]>0 else None,
            'definition':'Union of tumour polygons minus exclusions; percentage uses tumour intersected with the union of tissue-boundary polygons minus exclusions. This is area percentage, not tumour-cell percentage.'}
