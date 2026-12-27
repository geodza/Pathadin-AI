"""Compare stored masks, explicitly scoped to one registered region and class per side."""
from collections import defaultdict
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication,QDialog,QVBoxLayout,QCheckBox,QFileDialog,QSlider
from appearance import box,button,label,rule
from annotations import translator
from morphology import choices,grid_for
from analysis_engine import png_layer
from review_queue import combo,grid,fill
from slide_canvas import SlideCanvas
from stats_tools import field,csv_bytes
import workspace as ws

_TEXT="""
Two masks are needed in the same region.|Samas piirkonnas on vaja kaht maski.|Нужны две маски в одной области.|ერთ უბანში ორი ნიღაბია საჭირო.|Zwei Masken in derselben Region erforderlich.|Deux masques dans la même région sont nécessaires.|Se necesitan dos máscaras en la misma región.|Servono due maschere nella stessa regione.
Overlap|Kattuvus|Перекрытие|გადაფარვა|Überlappung|Intersection|Superposición|Sovrapposizione
Differences|Erinevused|Различия|განსხვავებები|Unterschiede|Différences|Diferencias|Differenze
Largest differences|Suurimad erinevused|Крупнейшие различия|ყველაზე დიდი სხვაობები|Größte Unterschiede|Plus grandes différences|Mayores diferencias|Differenze maggiori
Stored grids only. The coarser spacing on each axis sets the comparison grid.|Ainult salvestatud ruudustikud. Igal teljel kasutatakse suuremat sammu.|Используются сохранённые маски. По каждой оси выбран более крупный шаг.|გამოიყენება შენახული ბადეები და თითოეულ ღერძზე უფრო დიდი ბიჯი.|Gespeicherte Raster. Pro Achse gilt der gröbere Abstand.|Grilles enregistrées. Le pas le plus grand est retenu sur chaque axe.|Cuadrículas guardadas. Se usa el mayor paso de cada eje.|Griglie salvate. Si usa il passo maggiore di ogni asse.
Both masks are empty.|Mõlemad maskid on tühjad.|Обе маски пусты.|ორივე ნიღაბი ცარიელია.|Beide Masken sind leer.|Les deux masques sont vides.|Ambas máscaras están vacías.|Entrambe le maschere sono vuote.
"""
COLORS=((15,158,138),(223,104,34),(115,77,205))


def candidates(doc):
    groups=defaultdict(list)
    for ref in choices(doc['results']):
        groups[field(ref.record)].append(ref)
    return [refs for refs in groups.values() if len({r.record['id'] for r in refs})>1]


def overlap(a,b):
    if field(a.record)!=field(b.record) or a.record['info']!=b.record['info'] or a.record['id']==b.record['id']:
        raise ValueError('Choose two different results for exactly the same field.')
    ga,_,va=grid_for(a)
    gb,_,vb=grid_for(b)
    height,width=map(min,zip(ga.shape,gb.shape))
    size=width,height
    def common(arr):
        if arr.shape==(height,width):
            return arr
        return np.asarray(Image.fromarray(arr).resize(size,Image.Resampling.NEAREST),dtype=bool)
    valid=common(va)&common(vb)
    if not valid.any():
        raise ValueError('No common valid pixels.')
    left=common(ga>0)&valid
    right=common(gb>0)&valid
    labels=np.zeros(valid.shape,np.uint8)
    labels[left&right]=1
    labels[left&~right]=2
    labels[right&~left]=3
    _,both,alone_a,alone_b=map(int,np.bincount(labels.ravel(),minlength=4))
    union=both+alone_a+alone_b
    x,y,w,h=a.record['rect']
    gx,gy=w/width,h/height
    sx,sy=a.spacing or (1.,1.)
    data=dict(format='pathadin-mask-pair/1',source_a=a.record['id'],source_b=b.record['id'],
              class_a=a.category,class_b=b.category,index_a=a.index,index_b=b.index,
              grid_a=list(ga.shape[::-1]),grid_b=list(gb.shape[::-1]),sampled_size=list(size),
              sampling='nearest neighbour per axis, intersection of valid samples',
              valid=int(valid.sum()),overlap=both,a_only=alone_a,b_only=alone_b,
              dice=2*both/(union+both) if union else None,iou=both/union if union else None,
              area_per_sample=gx*gy*sx*sy,area_unit=a.unit+'²',
              changed_fraction=(alone_a+alone_b)/int(valid.sum()))
    # Rank up to 100 contiguous disagreement islands. Never mix separated islands.
    ids,n=ndi.label(labels>=2)
    data['islands']=n
    data['largest']=[]
    if n:
        sizes=np.bincount(ids.ravel())[1:]
        order=np.argsort(-sizes,kind='stable')[:100]
        remap=np.zeros(n+1,dtype=np.uint8)
        remap[order+1]=np.arange(1,len(order)+1)
        for k,bounds in enumerate(ndi.find_objects(remap[ids])):
            rows,cols=bounds
            data['largest'].append(dict(samples=int(sizes[order[k]]),
                rect=[x+cols.start*gx,y+rows.start*gy,(cols.stop-cols.start)*gx,(rows.stop-rows.start)*gy]))
    return data,labels


def layer(labels,opacity=160,only=False):
    colors=np.array([[0,0,0,0],*[list(rgb)+[opacity] for rgb in COLORS]],dtype=np.uint8)
    if only:
        colors[1,3]=0
    return Image.fromarray(colors[labels])


def comparison_key(ref):
    from stats_tools import origin
    r=ref.record
    title,version=origin(r)
    if r['engine']=='mask-review/1':
        title='Guided' if r['details'].get('guidance') else 'Reviewed'
        version=r['details'].get('source_engine') or r['engine']
    return dict(name=' · '.join(filter(None,[title,ref.category])),version=version,
                engine=r['engine'],category=ref.category,index=ref.index)


def result(card,region,a,b,analysis):
    data,labels=analysis
    if data['source_a']!=a.key[0] or data['source_b']!=b.key[0] or a.field!=(card['id'],region['id']):
        raise ValueError('The selected results changed.')
    def number(x):
        return round(x,6) if x is not None else '—'
    metrics={'Dice':number(data['dice']),'IoU':number(data['iou']),
             'A − B':data['a_only'],'B − A':data['b_only'],
             'Disagreement':f"{data['changed_fraction']:.3%}"}
    details=dict(data,feature='Dice',value=str(metrics['Dice']),unit='',point_count=0,
                 comparison=[comparison_key(a),comparison_key(b)],
                 mask_png=png_layer(layer(labels)),note='Teal overlap, orange A only, violet B only. Counts are common grid samples.')
    return dict(id=ws.uid(),time=ws.now(),engine='mask-agreement/1',method='observation',points=[],
                **ws.snapshot(card,region),metrics=metrics,details=details)


def validate_links(item,records):
    d=item['details']
    a,b=records[d['source_a']],records[d['source_b']]
    if field(item)!=field(a) or field(a)!=field(b) or a is b:
        raise ValueError('Invalid mask references.')
    if len(d['comparison'])!=2:
        raise ValueError('Invalid mask pair.')
    for i,(side,source) in enumerate([('a',a),('b',b)]):
        if not any(r.index==d['index_'+side] and r.category==d['class_'+side]
                   and comparison_key(r)==d['comparison'][i] for r in choices([source])):
            raise ValueError('Invalid mask class.')
    counts=[d[k] for k in ('overlap','a_only','b_only')]
    n=sum(counts)
    m=counts[0]
    if (not all(type(v) is int and v>=0 for v in counts) or type(d['valid']) is not int
            or not max(1,n)<=d['valid']<=1024**2 or item['metrics']['A − B']!=d['a_only']
            or item['metrics']['B − A']!=d['b_only'] or item['metrics']['Disagreement']!=f"{d['changed_fraction']:.3%}"
            or d['dice']!=(2*m/(n+m) if n else None) or d['iou']!=(m/n if n else None)
            or d['changed_fraction']!=(n-m)/d['valid'] or d['feature']!='Dice'
            or any(item['metrics'][k]!=(round(d[k.lower()],6) if n else '—') for k in ('Dice','IoU'))):
        raise ValueError('Invalid mask agreement.')


class Comparison(QDialog):
    def __init__(self,win,groups):
        super().__init__(win)
        self.win,self.groups=win,groups
        self.slide=self.jump=self.analysis=None
        self.t=t=translator(win,_TEXT)
        self.setWindowTitle(t('Mask comparison'))
        self.resize(min(1180,win.width()-42),min(800,win.height()-38))
        main=QVBoxLayout(self)
        main.setContentsMargins(21,18,21,18)
        main.setSpacing(11)
        row,h=box('h',gap=12)
        h.addWidget(label(t('Mask comparison'),'hero'))
        self.regions=combo()
        start=0
        for i,refs in enumerate(groups):
            r=refs[0].record
            self.regions.addItem('   ·   '.join([r['slide_name'],r['region_name'],r['region_id'][:7]]))
            if win.region and win.region['id']==r['region_id']:
                start=i
        self.regions.setCurrentIndex(start)
        h.addWidget(self.regions,1)
        main.addWidget(row)
        row,h=box('h',(10,10,10,10),10,'well')
        self.a,self.b=combo(),combo()
        for code,picker in zip('AB',(self.a,self.b)):
            h.addWidget(label(code,'section'))
            h.addWidget(picker,1)
        main.addWidget(row)
        body,split=box('h',gap=16)
        main.addWidget(body,1)
        self.canvas=SlideCanvas()
        split.addWidget(self.canvas,5)
        panel,col=box('v',gap=9)
        split.addWidget(panel,3)
        self.summary=label('','title',True)
        col.addWidget(self.summary)
        self.details=label('','sub',True)
        col.addWidget(self.details)
        self.legend=[]
        for rgb in COLORS:
            line,h=box('h',gap=8)
            tile=label()
            tile.setStyleSheet('background:rgb(%d,%d,%d);border-radius:3px'%rgb)
            tile.setFixedSize(14,14)
            h.addWidget(tile)
            txt=label('','section',True)
            h.addWidget(txt,1)
            col.addWidget(line)
            self.legend.append(txt)
        self.only=QCheckBox(t('Differences'))
        self.opacity=QSlider(Qt.Horizontal)
        self.opacity.setRange(0,255)
        self.opacity.setValue(160)
        line,h=box('h',gap=8)
        h.addWidget(self.only)
        h.addWidget(self.opacity,1)
        col.addWidget(line)
        col.addWidget(rule())
        self.title=label('','section',True)
        col.addWidget(self.title)
        self.table=grid(['X','Y',t('Area')])
        self.table.setMinimumHeight(98)
        col.addWidget(self.table,1)
        col.addWidget(label(t('Stored grids only. The coarser spacing on each axis sets the comparison grid.'),'muted',True))
        main.addWidget(rule())
        row,h=box('h',gap=8)
        h.addWidget(button(t('Fit'),'fit',self.fit,'outline'))
        h.addWidget(button('A','region',lambda:self.go(self.a),'outline'))
        h.addWidget(button('B','region',lambda:self.go(self.b),'outline'))
        h.addStretch()
        self.csv=button('CSV','export',self.export,'outline')
        self.save=button(t('Save'),'save',self.store,'main')
        h.addWidget(self.csv)
        h.addWidget(self.save)
        h.addWidget(button(t('Close'),None,self.accept))
        main.addWidget(row)
        self.opacity.valueChanged.connect(self.overlay)
        self.only.toggled.connect(self.overlay)
        self.table.cellClicked.connect(self.focus)
        self.table.cellActivated.connect(self.focus)
        self.table.currentCellChanged.connect(self.focus)
        self.regions.currentIndexChanged.connect(self.select)
        self.a.currentIndexChanged.connect(self.options)
        self.b.currentIndexChanged.connect(self.measure)
        self.select()

    def populate(self,combo,refs,target):
        combo.blockSignals(True)
        combo.clear()
        for i,r in enumerate(refs):
            combo.addItem('   ·   '.join(filter(None,[r.title,r.category,r.record['time'][:16],r.record['id'][:7]])),r)
            if r is target:
                combo.setCurrentIndex(i)
        combo.blockSignals(False)

    def select(self):
        self.release()
        self.refs=self.groups[self.regions.currentIndex()]
        target=next((r for r in self.refs if r.record is self.win.result),self.refs[0])
        self.populate(self.a,self.refs,target)
        self.card=ws.by_id(self.win.doc['slides'],target.record['slide_id'])
        self.region=ws.by_id(self.card['regions'],target.record['region_id'])
        try:
            self.slide=ws.open_registered(self.card)
            self.canvas.set_slide(self.slide)
            self.canvas.set_regions([self.region],self.region['id'])
        except Exception as exc:
            self.win.warn(exc)
        self.options()

    def options(self):
        a=self.a.currentData()
        refs=[r for r in self.refs if r.record['id']!=a.record['id']]
        src=a.record['details'].get('source_id')
        target=min(refs,key=lambda r:(r.record['id']!=src,r.category!=a.category))
        self.populate(self.b,refs,target)
        self.measure()

    def measure(self):
        self.analysis=None
        self.summary.clear()
        self.details.clear()
        self.title.clear()
        for item in self.legend:
            item.clear()
        fill(self.table,[])
        self.canvas.set_overlay(None)
        self.csv.setEnabled(False)
        self.save.setEnabled(False)
        try:
            self.analysis=overlap(self.a.currentData(),self.b.currentData())
        except Exception as exc:
            self.summary.setText(str(exc))
            return
        d,_=self.analysis
        self.summary.setText(f"Dice  {d['dice']:.3f}     ·     IoU  {d['iou']:.3f}" if d['dice'] is not None
                             else self.t('Both masks are empty.'))
        w,h=d['sampled_size']
        self.details.setText(f"{w} × {h}   ·   {self.t('Differences')}  {d['changed_fraction']:.2%}")
        for lbl,k,name in zip(self.legend,('overlap','a_only','b_only'),(self.t('Overlap'),'A − B','B − A')):
            lbl.setText(f"{name}     {d[k]:,}     ·     {d[k]*d['area_per_sample']:.5g} {d['area_unit']}")
        self.title.setText(self.t('Largest differences')+f"   ·   {len(d['largest'])} / {d['islands']}")
        self.table.horizontalHeaderItem(2).setText(self.t('Area')+'  '+d['area_unit'])
        fill(self.table,[[f"{obj['rect'][i]:.1f}" for i in (0,1)]+
                         [f"{obj['samples']*d['area_per_sample']:.5g}"] for obj in d['largest']])
        self.table.clearSelection()
        self.save.setEnabled(bool(self.slide))
        self.csv.setEnabled(True)
        self.overlay()
        self.fit()

    def overlay(self):
        if self.analysis and self.slide:
            im=layer(self.analysis[1],self.opacity.value(),self.only.isChecked())
            q=QImage(im.tobytes(),im.width,im.height,im.width*4,QImage.Format_RGBA8888).copy()
            self.canvas.set_overlay(q,self.region['rect'])

    def focus(self,i,*_):
        if self.analysis and i>=0:
            self.canvas.focus_rect(self.analysis[0]['largest'][i]['rect'])

    def fit(self):
        self.canvas.focus_rect(self.region['rect'],.78)

    def showEvent(self,event):
        super().showEvent(event)
        self.fit()

    def store(self):
        try:
            ws.check_source(self.card)
            row=result(self.card,self.region,self.a.currentData(),self.b.currentData(),self.analysis)
            self.win.record(row)
            if self.win.doc['results'][-1] is row:
                self.jump=row
                self.accept()
        except Exception as exc:
            self.win.warn(exc)

    def go(self,combo):
        self.jump=combo.currentData().record
        self.accept()

    def export(self):
        path,_=QFileDialog.getSaveFileName(self,self.t('Export'),'masks.csv','CSV (*.csv)')
        if not path:
            return
        try:
            if not path.lower().endswith('.csv'):
                raise ValueError('Use .csv')
            d=self.analysis[0]
            common={k:v for k,v in d.items() if k!='largest'}
            headers=[*common,'rank','samples','x_px','y_px','width_px','height_px']
            rows=[[*common.values(),i,o['samples'],*o['rect']] for i,o in enumerate(d['largest'],1)]
            self.win.safe_export(path,csv_bytes(headers,rows or [[*common.values()]+['']*6]))
        except Exception as exc:
            self.win.warn(exc)

    def release(self):
        self.canvas.set_slide(None)
        ws.release(self.slide)
        self.slide=None


def show_comparison(win):
    groups=candidates(win.doc)
    if not groups:
        return win.warn(translator(win,_TEXT)('Two masks are needed in the same region.'))
    d=Comparison(win,groups)
    try:
        d.exec()
        target=d.jump
    finally:
        d.release()
        d.deleteLater()
        QApplication.sendPostedEvents(d,QEvent.DeferredDelete)
    if target:
        win.goto(target)
