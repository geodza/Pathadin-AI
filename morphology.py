"""Offline component morphometry using the stored mask grid and level-zero registration."""
from dataclasses import dataclass
import math

import numpy as np
from scipy import ndimage as ndi

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal, QRectF
from PySide6.QtGui import QColor, QImage, QPen
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFileDialog, QHeaderView,
                               QLineEdit, QProgressBar, QSizePolicy, QSplitter, QTableView, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)
from annotations import translator
from analysis_engine import _mask, decode_layer
from appearance import box, button, label, rule
from mask_editor import MaskLayer, supported
from offline import local_path
from slide_canvas import SlideCanvas
from stats_tools import csv_bytes
import workspace as ws


MAX_OBJECTS = 100_000
CROSS = ndi.generate_binary_structure(2, 1)


@dataclass(frozen=True, eq=False)
class MaskRef:
    record: dict
    title: str
    category: str
    index: int | None = None

    @property
    def unit(self):
        return 'µm' if self.spacing else 'px'

    @property
    def spacing(self):
        sx,sy=self.record['info']['mpp']
        if all(isinstance(v,(float,int)) and math.isfinite(v) and v>0 for v in (sx,sy)):
            return sx,sy
        return None

    @property
    def field(self):
        return self.record['slide_id'], self.record['region_id']

    @property
    def key(self):
        return self.record['id'],self.index


@dataclass(frozen=True, slots=True, eq=False)
class Component:
    source: MaskRef
    number: int
    grid: tuple
    pixels: int
    x: float
    y: float
    rect: tuple
    area: float
    perimeter: float
    diameter: float
    major: float
    minor: float
    eccentricity: float
    extent: float
    circularity: float
    edge: bool

    @property
    def key(self):
        return *self.source.key,self.number


def choices(records):
    """Offer one binary layer per class, with corrections as independent results."""
    out=[]
    for r in reversed(records):
        d=r['details']
        if r['method']=='analysis':
            p=d.get('protocol',{})
            if p.get('mode') not in ('segment','threshold'):
                continue
            if not d.get('object_mask_png') and (p.get('output')=='heatmap' or not d.get('mask_png')):
                continue
            out.append(MaskRef(r,str(p.get('name','')),str(p.get('target',''))))
        elif supported(r):
            if r['method']=='model':
                manifest=d['manifest']
                for i,text in enumerate(manifest['labels']):
                    out.append(MaskRef(r,manifest['name'],text,i))
            else:
                out.append(MaskRef(r,'Reviewed mask',str(d.get('class_name') or '')))
    return out


def grid_for(ref):
    r = ref.record
    d = r['details']
    if r['method']=='analysis' and d.get('object_mask_png'):
        # A spatial heatmap can include a separate binary layer. Only that layer is eligible.
        foreground=decode_layer(d['object_mask_png']).getchannel('A')
        valid=np.asarray(_mask(r,foreground.size,centres=d.get('region_sampling')=='pixel-centres'))>0
        mask=(np.asarray(foreground)>0)&valid
    else:
        layer=MaskLayer(r, dict(r,id=r['region_id']))
        if ref.index is not None:
            layer.select(ref.index)
        mask=np.asarray(layer.data)>0
        valid=np.asarray(layer.valid)>0
    labels,count=ndi.label(mask,structure=CROSS)
    return labels,count,valid


def _crofton_perimeters(ids,n,dx,dy):
    """Four-direction Crofton estimates for all components in physical grid units."""
    padded=np.pad(ids,1)

    def runs(previous):
        # A run starts at each change into a label, including across diagonal
        # contacts between different objects. Padding closes runs at the border.
        return np.bincount(ids[ids!=previous],minlength=n+1)[1:]

    horizontal=runs(padded[1:-1,:-2])
    vertical=runs(padded[:-2,1:-1])
    diagonal=runs(padded[:-2,:-2])+runs(padded[:-2,2:])
    # Each run contributes two crossings, cancelling Crofton's factor of 1/2.
    # Multiply by perpendicular line spacing and the angular interval halfway
    # to each adjacent direction. For square pixels all four angles weigh π/4.
    gap=dx*dy/math.hypot(dx,dy)
    return (horizontal*dy*math.atan2(dy,dx) + vertical*dx*math.atan2(dx,dy)
            + diagonal*gap*(math.pi/4))


def measure(ref, limit=MAX_OBJECTS):
    """Return one row per four-connected component. Rectangles use full-slide pixels."""
    ids,n,valid=grid_for(ref)
    if n>limit:
        raise ValueError('Too many objects. Select fewer masks or smaller regions.')
    if not n:
        return []
    height,width=ids.shape
    x0,y0,w,h=ref.record['rect']
    gx,gy=w/width,h/height
    sx,sy=ref.spacing or (1.,1.)
    dx,dy=gx*sx,gy*sy
    yy,xx=np.nonzero(ids)
    which=ids[yy,xx]
    xx,yy=xx.astype(float)+.5,yy.astype(float)+.5
    def sums(values=None):
        return np.bincount(which,weights=values,minlength=n+1)[1:]
    counts=sums()
    cx,cy=sums(xx)/counts,sums(yy)/counts
    # Centred moments avoid cancellation. Include variance inside each grid cell.
    vx=(xx-cx[which-1])*dx
    vy=(yy-cy[which-1])*dy
    a=sums(vx*vx)/counts+dx*dx/12
    b=sums(vy*vy)/counts+dy*dy/12
    c=sums(vx*vy)/counts
    delta=np.hypot(a-b,2*c)
    high=(a+b+delta)/2
    low=np.maximum((a+b-delta)/2,0.)
    major,minor=4*np.sqrt(high),4*np.sqrt(low)
    ecc=np.sqrt(np.clip(1.-low/high,0.,1.))
    perimeters=_crofton_perimeters(ids,n,dx,dy)
    edge=np.bincount(ids[~ndi.binary_erosion(valid,structure=CROSS)],minlength=n+1)[1:]>0
    rows=[]
    for i,(ys,xs) in enumerate(ndi.find_objects(ids)):
        nx,ny=xs.stop-xs.start,ys.stop-ys.start
        rect=(x0+gx*xs.start,y0+gy*ys.start,gx*nx,gy*ny)
        size=int(counts[i])
        area=float(size*dx*dy)
        perimeter=float(perimeters[i])
        rows.append(Component(ref,i+1,(width,height),size,float(x0+cx[i]*gx),float(y0+cy[i]*gy),
                    rect,area,perimeter,math.sqrt(4*area/math.pi),float(major[i]),float(minor[i]),
                    float(ecc[i]),size/(nx*ny),4*math.pi*area/(perimeter**2),bool(edge[i])))
    return rows


def nearest(query, candidates):
    """Order other fields by shape. Include physical size only with calibration."""
    pairs=[]
    for other in candidates:
        if other.source.field==query.source.field or other.source.unit!=query.source.unit:
            continue
        scale=math.log2(other.diameter/query.diameter) if query.source.spacing else 0.
        distance=math.hypot(scale,other.extent-query.extent,other.eccentricity-query.eccentricity,
                            other.circularity-query.circularity)
        pairs.append((other,distance))
    return sorted(pairs,key=lambda pair:pair[1])


def export_csv(rows, query=None, distances=None):
    columns=['slide_id','slide_name','region_id','region_name','source_signature','result_id',
             'parent_result_id','engine','time','mask','class','class_index','object_id',
             'mask_width','mask_height','mask_pixels','mpp_x','mpp_y','centroid_x_px','centroid_y_px',
             'bbox_x_px','bbox_y_px','bbox_width_px','bbox_height_px','length_unit','area_unit',
             'area','grid_perimeter','equivalent_diameter','major_axis','minor_axis','eccentricity',
             'extent','circularity','touches_edge','query_result','query_class_index','query_object','distance',
             'perimeter_method']
    def data():
        for o in rows:
            src=o.source
            r=src.record
            yield [r['slide_id'],r['slide_name'],r['region_id'],r['region_name'],r['signature'],r['id'],
                   r['details'].get('source_id',''),r.get('engine',''),r.get('time',''),src.title,src.category,
                   src.index,o.number,*o.grid,o.pixels,*r['info']['mpp'],o.x,o.y,*o.rect,src.unit,src.unit+'²',
                   o.area,o.perimeter,o.diameter,o.major,o.minor,o.eccentricity,o.extent,o.circularity,
                   int(o.edge),query.source.record['id'] if query else '',query.source.index if query else '',
                   query.number if query else '', distances.get(o.key,'') if distances else '', 'crofton_4']
    return csv_bytes(columns,data())

TEXT="""
Morphology|Morfoloogia|Морфология|მორფოლოგია|Morphologie|Morphologie|Morfología|Morfologia
Select masks|Vali maskid|Выбор масок|ნიღბების არჩევა|Masken wählen|Choisir les masques|Elegir máscaras|Scegli maschere
Reviewed mask|Kontrollitud mask|Исправленная маска|შემოწმებული ნიღაბი|Geprüfte Maske|Masque révisé|Máscara revisada|Maschera rivista
Select one or more masks or classes.|Vali üks või mitu maski või klassi.|Выберите одну или несколько масок или классов.|აირჩიეთ ერთი ან რამდენიმე ნიღაბი ან კლასი.|Eine oder mehrere Masken oder Klassen wählen.|Choisissez un ou plusieurs masques ou classes.|Elige una o más máscaras o clases.|Scegli una o più maschere o classi.
Measure|Mõõda|Измерить|გაზომვა|Messen|Mesurer|Medir|Misura
Class|Klass|Класс|კლასი|Klasse|Classe|Clase|Classe
All visible|Kõik nähtavad|Все видимые|ყველა ხილული|Alle sichtbaren|Tous les visibles|Todas las visibles|Tutte le visibili
Clear|Tühjenda|Сбросить|გასუფთავება|Leeren|Effacer|Limpiar|Cancella
Objects|Objektid|Объекты|ობიექტები|Objekte|Objets|Objetos|Oggetti
Object|Objekt|Объект|ობიექტი|Objekt|Objet|Objeto|Oggetto
Crofton perimeter|Croftoni ümbermõõt|Периметр Крофтона|კროფტონის პერიმეტრი|Crofton-Umfang|Périmètre de Crofton|Perímetro de Crofton|Perimetro di Crofton
Eq. diameter|Võrdläbimõõt|Экв. диаметр|ეკვ. დიამეტრი|Äquivalenzdurchm.|Diamètre équiv.|Diámetro equiv.|Diametro equiv.
Major axis|Pikem telg|Большая ось|დიდი ღერძი|Hauptachse|Grand axe|Eje mayor|Asse maggiore
Minor axis|Lühem telg|Малая ось|მცირე ღერძი|Nebenachse|Petit axe|Eje menor|Asse minore
Eccentricity|Ekstsentrilisus|Эксцентриситет|ექსცენტრისიტეტი|Exzentrizität|Excentricité|Excentricidad|Eccentricità
Extent|Täiteaste|Заполнение рамки|შევსების წილი|Füllgrad|Remplissage|Ocupación|Riempimento
Circularity|Ümarus|Округлость|სიმრგვალე|Rundheit|Circularité|Circularidad|Circolarità
Touches edge|Puudutab serva|Касается края|ეხება კიდეს|Randkontakt|Touche le bord|Toca el borde|Tocca il bordo
Exclude edge objects|Jäta servaobjektid välja|Без краевых объектов|კიდის ობიექტების გამორიცხვა|Randobjekte auslassen|Exclure les objets au bord|Excluir objetos del borde|Escludi oggetti sul bordo
Mask pixels|Maski pikslid|Пиксели маски|ნიღბის პიქსელები|Maskenpixel|Pixels du masque|Píxeles de máscara|Pixel maschera
Mask grid|Maski ruudustik|Сетка маски|ნიღბის ბადე|Maskenraster|Grille du masque|Cuadrícula de máscara|Griglia maschera
Other fields|Teised väljad|Другие поля|სხვა ველები|Andere Felder|Autres champs|Otros campos|Altri campi
Find similar|Leia sarnased|Найти похожие|მსგავსების ძებნა|Ähnliche finden|Trouver des objets similaires|Buscar similares|Trova simili
All objects|Kõik objektid|Все объекты|ყველა ობიექტი|Alle Objekte|Tous les objets|Todos los objetos|Tutti gli oggetti
No matching objects in other fields.|Teistel väljadel pole sobivaid objekte.|В других полях подходящих объектов нет.|სხვა ველებში შესაბამისი ობიექტები არ არის.|Keine passenden Objekte in anderen Feldern.|Aucun objet compatible dans les autres champs.|Sin objetos compatibles en otros campos.|Nessun oggetto compatibile negli altri campi.
Shape only|Ainult kuju|Только форма|მხოლოდ ფორმა|Nur Form|Forme seule|Solo forma|Solo forma
Shape and size|Kuju ja suurus|Форма и размер|ფორმა და ზომა|Form und Größe|Forme et taille|Forma y tamaño|Forma e dimensione
Distance|Kaugus|Расстояние|მანძილი|Abstand|Distance|Distancia|Distanza
Smaller distance means a closer match.|Väiksem kaugus näitab suuremat sarnasust.|Чем меньше расстояние, тем ближе сходство.|ნაკლები მანძილი მეტ მსგავსებას ნიშნავს.|Ein kleinerer Abstand bedeutet höhere Ähnlichkeit.|Une petite distance indique une plus grande ressemblance.|Una distancia menor indica mayor similitud.|Una distanza minore indica maggiore somiglianza.
No objects on the selected mask grids.|Valitud maskidel pole objekte.|На выбранных масках нет объектов.|არჩეულ ნიღბებზე ობიექტები არ არის.|Keine Objekte auf den gewählten Masken.|Aucun objet dans les masques choisis.|No hay objetos en las máscaras elegidas.|Nessun oggetto nelle maschere selezionate.
Save a segmentation, threshold or reviewed mask first.|Salvesta esmalt segmendi-, läve- või kontrollitud mask.|Сначала сохраните маску сегментации, пороговую или исправленную маску.|ჯერ შეინახეთ სეგმენტაციის, ზღვრული ან შემოწმებული ნიღაბი.|Zuerst eine Segmentierungs-, Schwellenwert- oder geprüfte Maske speichern.|Enregistrez d’abord un masque de segmentation, de seuillage ou révisé.|Guarda antes una máscara de segmentación, de umbral o revisada.|Salva prima una maschera di segmentazione, a soglia o rivista.
Too many objects. Select fewer masks or smaller regions.|Liiga palju objekte. Vali vähem maske või väiksemad piirkonnad.|Слишком много объектов. Выберите меньше масок или меньшие области.|ძალიან ბევრი ობიექტია. აირჩიეთ ნაკლები ნიღაბი ან მცირე უბნები.|Zu viele Objekte. Weniger Masken oder kleinere Regionen wählen.|Trop d’objets. Sélectionnez moins de masques ou des régions plus petites.|Demasiados objetos. Elige menos máscaras o regiones más pequeñas.|Troppi oggetti. Scegli meno maschere o regioni più piccole.
"""

class Picker(QDialog):
    def __init__(self,parent,refs,active,t):
        super().__init__(parent)
        self.refs=refs
        self.setWindowTitle(t('Select masks'))
        self.resize(830,490)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(22,18,22,18)
        outer.setSpacing(12)
        outer.addWidget(label(t('Select one or more masks or classes.'),'title',True))
        tools,bar=box('h',gap=8)
        self.filter=QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText('  /  '.join(t(v) for v in ('Slide','Region','Class')))
        bar.addWidget(self.filter,1)
        bar.addWidget(button(t('All visible'),None,lambda:self.check(True),'outline'))
        bar.addWidget(button(t('Clear'),None,lambda:self.check(False)))
        outer.addWidget(tools)
        self.grid=QTableWidget(len(refs),5)
        self.grid.setHorizontalHeaderLabels([t(k) for k in ('Slide','Region','Source','Class','Time')])
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.grid.verticalHeader().hide()
        self.grid.verticalHeader().setDefaultSectionSize(38)
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.grid.setWordWrap(False)
        self.grid.setShowGrid(False)
        outer.addWidget(self.grid,1)
        first=None
        for i,ref in enumerate(refs):
            r=ref.record
            source=t('Reviewed mask') if r.get('engine')=='mask-review/1' else ref.title
            for j,text in enumerate((r['slide_name'],r['region_name'],source,ref.category,r.get('time',''))):
                cell=QTableWidgetItem(text)
                cell.setToolTip(text+'  ·  '+r['id'])
                if j==0:
                    cell.setFlags(cell.flags()|Qt.ItemIsUserCheckable)
                    cell.setCheckState(Qt.Checked if ref in active else Qt.Unchecked)
                    if first is None and ref in active:
                        first=cell
                self.grid.setItem(i,j,cell)
        if first is not None:
            self.grid.scrollToItem(first)
        footer,bar=box('h',gap=9)
        self.count=label('', 'tag')
        bar.addWidget(self.count)
        bar.addStretch()
        bar.addWidget(button(t('Cancel'),None,self.reject,'outline'))
        self.submit=button(t('Measure'),'geometry',self.accept,'main')
        bar.addWidget(self.submit)
        outer.addWidget(footer)
        self.grid.itemChanged.connect(self.refresh)
        self.filter.textChanged.connect(self.filter_rows)
        self.refresh()

    def check(self,all_visible):
        self.grid.blockSignals(True)
        for i in range(len(self.refs)):
            if not all_visible or not self.grid.isRowHidden(i):
                self.grid.item(i,0).setCheckState(Qt.Checked if all_visible else Qt.Unchecked)
        self.grid.blockSignals(False)
        self.refresh()

    def filter_rows(self,text):
        for i in range(len(self.refs)):
            active=any(text.casefold() in self.grid.item(i,j).text().casefold() for j in range(5))
            self.grid.setRowHidden(i,not active)

    def refresh(self):
        self.picked=[r for i,r in enumerate(self.refs) if self.grid.item(i,0).checkState()==Qt.Checked]
        self.count.setText(f'{len(self.picked)} / {len(self.refs)}')
        self.submit.setEnabled(bool(self.picked))


class Worker(QThread):
    progress=Signal(int)

    def __init__(self,refs):
        super().__init__()
        self.refs=refs
        self.rows=[]
        self.failure=''

    def run(self):
        try:
            for i,ref in enumerate(self.refs):
                if self.isInterruptionRequested():
                    return
                self.rows.extend(measure(ref,MAX_OBJECTS-len(self.rows)))
                self.progress.emit(i+1)
        except Exception as exc:
            self.failure=str(exc) or type(exc).__name__


COLUMNS=('Distance','Object','Area','Crofton perimeter','Circularity','Region','Class','Slide','Unit',
         'Eq. diameter','Major axis','Minor axis','Eccentricity','Extent','Mask pixels',
         'Touches edge','X (px)','Y (px)','Source')


def properties(o,distances):
    r=o.source.record
    return (distances.get(o.key),o.number,o.area,o.perimeter,o.circularity,r['region_name'],
            o.source.category,r['slide_name'],o.source.unit,o.diameter,o.major,o.minor,
            o.eccentricity,o.extent,o.pixels,o.edge,o.x,o.y,o.source.title)


class Table(QAbstractTableModel):
    def __init__(self,t):
        super().__init__()
        self.t=t
        self.rows=[]
        self.distances={}
        self.lookup={}

    def replace(self,rows,distances):
        self.beginResetModel()
        self.rows=rows
        self.distances=distances
        self.lookup={o.key:i for i,o in enumerate(rows)}
        self.endResetModel()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if role==Qt.DisplayRole and orientation==Qt.Horizontal:
            return self.t(COLUMNS[section])

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():
            return
        i,j=index.row(),index.column()
        if role==Qt.TextAlignmentRole:
            return int(Qt.AlignVCenter | (Qt.AlignLeft if j in (5,6,7,18) else Qt.AlignRight))
        if role not in (Qt.DisplayRole,Qt.ToolTipRole):
            return
        o=self.rows[i]
        value=properties(o,self.distances)[j]
        if j==15:
            return '●' if value else '—'
        if j==18 and o.source.record.get('engine')=='mask-review/1':
            return self.t('Reviewed mask')
        suffix=o.source.unit+'²' if j==2 else o.source.unit if j in (3,9,10,11) else ''
        number=f'{value:.5g}' if role==Qt.DisplayRole and isinstance(value,float) else str(value)
        return (number+' '+suffix).strip() if value is not None else ''


class ObjectView(SlideCanvas):
    current=None

    def _paint_overlay(self,p):
        if not self.current:
            return
        bounds=self._screen(QRectF(*self.current.rect)).adjusted(-3,-3,3,3)
        p.save()
        p.setBrush(Qt.NoBrush)
        for colour,thickness in [(Qt.white,3),(QColor('#9a2c54'),1.4)]:
            p.setPen(QPen(colour,thickness))
            p.drawRect(bounds)
        p.restore()


class Explorer(QDialog):
    def __init__(self,win,refs):
        super().__init__(win)
        self.win=win
        self.refs=refs
        self.t=t=translator(win,TEXT)
        self.current=self.query=self.visit=self.handle=self.source=self.worker=None
        self.ids=None
        self.all=[]
        self.picked=[]
        self.leaving=self.clicking=False
        self.setWindowTitle(t('Morphology'))
        self.setMinimumSize(880,515)
        screen=win.screen().availableGeometry()
        self.resize(min(1350,screen.width()-50),min(800,screen.height()-58))
        root=QVBoxLayout(self)
        root.setContentsMargins(21,17,21,17)
        root.setSpacing(12)
        heading,top=box('h',gap=12)
        top.addWidget(label(t('Morphology'),'hero'))
        self.count=label('','badge')
        top.addWidget(self.count,0,Qt.AlignVCenter)
        top.addStretch()
        self.pick=button(t('Select masks'),'list',self.choose,'outline')
        self.export=button('CSV','export',self.save,'outline')
        top.addWidget(self.pick)
        top.addWidget(self.export)
        top.addWidget(button(t('Close'),None,self.reject))
        root.addWidget(heading)
        root.addWidget(rule())
        toolbar,bar=box('h',gap=10)
        self.exclude=QCheckBox(t('Exclude edge objects'))
        self.exclude.toggled.connect(self.reset)
        bar.addWidget(self.exclude)
        self.note=label('', 'sub',True)
        bar.addWidget(self.note,1)
        self.clear=button(t('All objects'),'back',self.reset,'outline')
        self.search=button(t('Find similar'),'model',self.match,'main')
        bar.addWidget(self.clear)
        bar.addWidget(self.search)
        root.addWidget(toolbar)
        self.progress=QProgressBar()
        self.progress.setFixedHeight(12)
        self.progress.hide()
        root.addWidget(self.progress)
        split=QSplitter(Qt.Horizontal)
        root.addWidget(split,1)
        left,pane=box('v',gap=8)
        self.canvas=ObjectView()
        self.canvas.setMinimumWidth(300)
        self.canvas.pointClicked.connect(self.hit)
        self.canvas.error.connect(lambda msg:self.status.setText(msg))
        pane.addWidget(self.canvas,1)
        controls,row=box('h',gap=6)
        row.addWidget(button(t('Fit'),'fit',self.fit))
        row.addWidget(button(t('Object'),'region',self.zoom))
        row.addStretch()
        self.mask=button('','eye',self.toggle,'outline',t('Show overlay'))
        self.mask.setCheckable(True)
        self.mask.setChecked(True)
        row.addWidget(self.mask)
        row.addWidget(button('','minus',lambda:self.canvas.zoom_by(.8)))
        row.addWidget(button('','plus',lambda:self.canvas.zoom_by(1.25)))
        pane.addWidget(controls)
        split.addWidget(left)
        self.view=QTableView()
        self.view.setMinimumWidth(360)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setShowGrid(False)
        self.view.setWordWrap(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(36)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setStyleSheet('QTableView {border:1px solid #dce6e3; selection-color:#14594c; selection-background-color:#dff2e9;} QTableView::item {padding: 0 5px; border-bottom: 1px solid #edf2f1;}')
        self.model=Table(t)
        self.view.setModel(self.model)
        self.view.selectionModel().currentRowChanged.connect(self.selected)
        header=self.view.horizontalHeader()
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self.sort)
        for j,key in enumerate(COLUMNS):
            size=header.fontMetrics().horizontalAdvance(t(key))+30
            self.view.setColumnWidth(j,max(size,75 if j==1 else 112))
        split.addWidget(self.view)
        split.setSizes([545,710])
        self.status=label('', 'sub', True)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.status.setMaximumHeight(45)
        root.addWidget(self.status)
        footer,bar=box('h',gap=9)
        self.metrics=label('', 'section', True)
        bar.addWidget(self.metrics,1)
        self.go=button(t('Open region'),'region',self.open,'main')
        bar.addWidget(self.go)
        root.addWidget(footer)
        self.reset()

    def choose(self):
        picker=Picker(self,self.refs,self.picked,self.t)
        if picker.exec()==QDialog.Accepted:
            self.start(picker.picked)
        picker.deleteLater()

    def start(self,picked):
        if self.worker:
            return
        self.worker=Worker(picked)
        self.progress.setRange(0,len(picked))
        self.progress.setValue(0)
        self.progress.show()
        for b in (self.pick,self.export,self.go,self.search,self.clear,self.exclude):
            b.setEnabled(False)
        self.note.setText(self.t('Running…'))
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    def worker_finished(self):
        worker,self.worker=self.worker,None
        worker.deleteLater()
        if self.leaving:
            super().reject()
            return
        self.progress.hide()
        self.pick.setEnabled(True)
        self.exclude.setEnabled(True)
        if not worker.failure:
            self.picked=worker.refs
            self.all=worker.rows
        self.reset()
        if worker.failure:
            self.win.warn(self.t(worker.failure))

    def reject(self):
        if self.worker:
            self.leaving=True
            self.worker.requestInterruption()
        else:
            super().reject()

    def candidates(self):
        return [r for r in self.all if not r.edge] if self.exclude.isChecked() else self.all

    def replace(self,rows,distances=None,preferred=None):
        self.model.replace(rows,distances or {})
        self.view.setColumnHidden(0,self.query is None)
        self.count.setText(f'{self.t("Objects")}   {len(rows):,}')
        self.export.setEnabled(bool(rows))
        self.clear.setEnabled(self.query is not None)
        self.search.setEnabled(bool(rows))
        self.go.setEnabled(False)
        if rows:
            i=self.model.lookup.get(preferred,0)
            self.view.setCurrentIndex(self.model.index(i,0 if self.query else 1))
            self.view.scrollTo(self.view.currentIndex())
        else:
            self.detach()
            self.status.clear()
            self.metrics.clear()
            self.note.setText(self.t('No objects on the selected mask grids.'))

    def reset(self):
        old=self.query or self.current
        self.query=None
        self.note.setText(self.t('Mask grid')+'    ·    '+self.t('Research use only'))
        self.view.horizontalHeader().setSortIndicatorShown(False)
        self.replace(self.candidates(),preferred=old.key if old else None)

    def sort(self,column):
        if not self.current or self.worker:
            return
        header=self.view.horizontalHeader()
        reverse=header.isSortIndicatorShown() and header.sortIndicatorSection()==column and (
            header.sortIndicatorOrder()==Qt.AscendingOrder)
        header.setSortIndicator(column,Qt.DescendingOrder if reverse else Qt.AscendingOrder)
        header.setSortIndicatorShown(True)
        distances=self.model.distances
        rows=sorted(self.model.rows,key=lambda o:properties(o,distances)[column],reverse=reverse)
        self.replace(rows,distances,self.current.key)

    def match(self):
        if not self.current or self.worker:
            return
        scores=nearest(self.current,self.candidates())
        if not scores:
            self.note.setText(self.t('No matching objects in other fields.'))
            return
        self.query=self.current
        ref=self.query.source
        text=self.t('Shape and size' if ref.spacing else 'Shape only')
        origin=f"{ref.record['slide_name']} / {ref.record['region_name']}  #{self.query.number}"
        self.note.setText(text+'    ·    '+self.note.fontMetrics().elidedText(origin,Qt.ElideMiddle,180))
        self.note.setToolTip(origin+'    ·    '+self.t('Smaller distance means a closer match.'))
        header=self.view.horizontalHeader()
        header.setSortIndicator(0,Qt.AscendingOrder)
        header.setSortIndicatorShown(True)
        self.replace([o for o,_ in scores],{o.key:d for o,d in scores})

    def detach(self):
        self.canvas.current=None
        self.canvas.set_slide(None)
        ws.release(self.handle)
        self.current=self.handle=self.source=self.ids=None

    def selected(self,index,previous):
        if not index.isValid() or self.worker:
            return
        obj=self.model.rows[index.row()]
        ref=obj.source
        r=ref.record
        t=self.t
        self.go.setEnabled(False)
        try:
            if not self.source or self.source.key!=ref.key:
                if not self.source or self.source.field[0]!=ref.field[0]:
                    self.detach()
                    card=ws.by_id(self.win.doc['slides'],r['slide_id'])
                    if not card or card['stamp']!=r['signature']:
                        raise ValueError(t('The slide has changed. Open the original file.'))
                    self.handle=ws.open_registered(card)
                    self.canvas.set_slide(self.handle)
                self.ids,_,_=grid_for(ref)
                self.source=ref
            self.current=obj
            self.toggle()
            if not self.clicking:
                self.zoom()
            self.go.setEnabled(True)
            text='   ·   '.join([r['slide_name'],r['region_name'],ref.category,
                                f'{t("Mask grid")}  {obj.grid[0]} × {obj.grid[1]}',
                                f'X {obj.x:.2f}  Y {obj.y:.2f} px'])
            self.status.setText(text)
            self.status.setToolTip(text)
        except Exception as exc:
            self.detach()
            self.current=obj
            self.status.setText(self.t(str(exc)))
        self.metrics.setText(f'#{obj.number}    ·    {t("Area")}  {obj.area:.5g} {ref.unit}²    ·    '
                             f'{t("Crofton perimeter")}  {obj.perimeter:.5g} {ref.unit}    ·    '
                             f'{t("Circularity")}  {obj.circularity:.3f}'
                             +('    ·    '+t('Touches edge') if obj.edge else ''))

    def toggle(self):
        if self.ids is None or not self.current:
            return
        if not self.mask.isChecked():
            self.canvas.current=None
            self.canvas.set_overlay(None)
            return
        self.canvas.current=self.current
        h,w=self.ids.shape
        rgba=np.zeros((h,w,4),dtype='uint8')
        rgba[self.ids!=0]=[0,135,118,82]
        rgba[self.ids==self.current.number]=[213,46,99,177]
        overlay=QImage(rgba.data,w,h,4*w,QImage.Format_RGBA8888).copy()
        self.canvas.set_overlay(overlay,self.source.record['rect'])

    def fit(self):
        if self.source:
            rect=self.source.record['rect']
            self.canvas.focus_rect(rect)
            zoom=.86*min(self.canvas.width()/rect[2],self.canvas.height()/rect[3])
            self.canvas.zoom_by(zoom/self.canvas._zoom)

    def zoom(self):
        if self.current and self.source:
            self.canvas.focus_rect(self.current.rect)

    def hit(self,x,y):
        if self.ids is None or self.worker:
            return
        x0,y0,w,h=self.source.record['rect']
        u,v=(x-x0)/w,(y-y0)/h
        if 0<=u<1 and 0<=v<1:
            n=self.ids[int(v*self.ids.shape[0]),int(u*self.ids.shape[1])]
            row=self.model.lookup.get((*self.source.key,int(n)))
            if row is not None:
                self.clicking=True
                try:
                    self.view.setCurrentIndex(self.model.index(row,0 if self.query else 1))
                    self.view.scrollTo(self.view.currentIndex())
                finally:
                    self.clicking=False

    def save(self):
        path,_=QFileDialog.getSaveFileName(self,self.t('Export'),'morphology.csv','CSV (*.csv)')
        if not path:
            return
        try:
            dest=local_path(path)
            if dest.suffix.lower()!='.csv':
                raise ValueError('Choose a .csv file.')
            self.win.safe_export(str(dest),export_csv(self.model.rows,self.query,self.model.distances))
        except Exception as exc:
            self.win.warn(exc)

    def open(self):
        if self.current and not self.worker:
            self.visit=self.current.source.record
            self.accept()


def show_morphology(win):
    t=translator(win,TEXT)
    refs=choices(win.doc['results'])
    if not refs:
        win.warn(t('Save a segmentation, threshold or reviewed mask first.'))
        return
    active=[r for r in refs if getattr(win,'result',None) is r.record and r.index is None]
    if len(refs)==1:
        active=refs
    if not active:
        picker=Picker(win,refs,[],t)
        ok=picker.exec()==QDialog.Accepted
        active=picker.picked
        picker.deleteLater()
        if not ok:
            return
    dialog=Explorer(win,refs)
    try:
        dialog.start(active)
        dialog.exec()
    finally:
        if dialog.worker:
            dialog.worker.requestInterruption()
            dialog.worker.wait()
        dialog.detach()
        dialog.deleteLater()
    if dialog.visit:
        win.goto(dialog.visit)
