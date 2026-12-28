"""Edit, validate and exchange unscaled full-slide contours with QuPath."""
import json
import math
import re
from copy import deepcopy

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor, QPolygonF
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QLineEdit, QMessageBox, QScrollArea)

import workspace as ws
from appearance import box, button, label, rule
from offline import local_path
from slide_canvas import SlideCanvas, contains


def translator(win, table):
    index = ('en', 'et', 'ru', 'ka', 'de', 'fr', 'es', 'it').index(getattr(win, 'lang', 'en'))
    labels = {}
    for line in table.strip().splitlines():
        terms = line.split('|')
        labels[terms[0]] = terms[index]
    return lambda key: labels.get(key) or win.t(key)


TEXT = """
Annotations|Märkused|Разметка|ანოტაციები|Annotationen|Annotations|Anotaciones|Annotazioni
Polygon|Hulknurk|Полигон|მრავალკუთხედი|Polygon|Polygone|Polígono|Poligono
Freehand|Vabakäsi|От руки|თავისუფალი ხაზი|Freihand|À main levée|A mano alzada|Mano libera
Adjust vertices|Muuda tippe|Сдвиг вершин|წვეროების შეცვლა|Eckpunkte ändern|Déplacer les sommets|Mover vértices|Sposta vertici
Class|Klass|Класс|კლასი|Klasse|Classe|Clase|Classe
Color|Värv|Цвет|ფერი|Farbe|Couleur|Color|Colore
Close contour|Sulge kontuur|Замкнуть контур|კონტურის დახურვა|Kontur schließen|Fermer le contour|Cerrar contorno|Chiudi contorno
Exclude area|Välista ala|Исключить область|არის გამორიცხვა|Fläche ausschließen|Exclure une zone|Excluir área|Escludi area
Edit selected|Muuda valikut|Изменить выделение|მონიშნულის შეცვლა|Auswahl bearbeiten|Modifier la sélection|Editar selección|Modifica selezione
Save as revision|Salvesta uus versioon|Сохранить версию|ვერსიის შენახვა|Als Version speichern|Enregistrer une version|Guardar versión|Salva versione
Import|Impordi|Импорт|იმპორტი|Importieren|Importer|Importar|Importa
Click or trace the outline, then close it.|Joonista piirjoon ja sulge see.|Обведите контур и замкните его.|შემოხაზეთ კონტური და დახურეთ.|Umriss zeichnen und schließen.|Tracez puis fermez le contour.|Trace y cierre el contorno.|Traccia e chiudi il contorno.
Outline a hole inside the region.|Märgi piirkonna sisse auk.|Обведите исключение внутри области.|მოხაზეთ შიდა გამორიცხული არე.|Aussparung innerhalb der Fläche zeichnen.|Tracez une exclusion à l’intérieur.|Trace un hueco dentro del área.|Traccia un foro nella regione.
Import into this slide using full-resolution pixels?|Importida selle preparaadi algpikslites?|Импортировать на этот слайд в исходных пикселях?|შევიტანოთ ამ სლაიდზე სრული გარჩევადობით?|Mit Originalpixeln in diesen Objektträger importieren?|Importer sur cette lame en pixels natifs ?|¿Importar a esta lámina en píxeles originales?|Importare nel vetrino in pixel originali?
Invalid contour|Vigane kontuur|Неверный контур|არასწორი კონტური|Ungültige Kontur|Contour non valide|Contorno no válido|Contorno non valido
"""
DEFAULT = '#09685b'
INVALID = 'Invalid contour'


def rings_of(region):
    x, y, w, h = region['rect']
    outer = region.get('polygon') or [[x, y], [x+w, y], [x+w,y+h], [x,y+h]]
    return [outer, *region.get('holes', [])]


def bbox(points):
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)]


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1])


def validate_geometry(region, dimensions):
    if not re.fullmatch(r'#[a-fA-F0-9]{6}', region.get('color', DEFAULT)):
        raise ValueError(INVALID)
    name = region.get('label', '')
    if not isinstance(name, str) or len(name)>120 or '\0' in name:
        raise ValueError(INVALID)
    if 'polygon' not in region and 'holes' not in region:
        return
    holes = region.get('holes', [])
    if not isinstance(holes, list) or len(holes)>128:
        raise ValueError(INVALID)
    rings = [region.get('polygon'), *holes]
    edges = []
    for index, ring in enumerate(rings):
        if not isinstance(ring, list) or len(ring)<3 or len(ring)+len(edges)>8192:
            raise ValueError(INVALID)
        for p in ring:
            if not isinstance(p, list) or len(p)!=2 or any(
                type(v) is not int or not 0<=v<=d for v,d in zip(p,dimensions)):
                raise ValueError(INVALID)
        if len(set(map(tuple, ring)))!=len(ring):
            raise ValueError(INVALID)
        for i,b in enumerate(ring):
            a,c = ring[i-1],ring[(i+1)%len(ring)]
            if cross(a,b,c)==0 and (b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])<=0:
                raise ValueError(INVALID)
            edges.append((min(a[0],b[0]),max(a[0],b[0]),min(a[1],b[1]),max(a[1],b[1]),index,a,b))
    if bbox(rings[0])!=region['rect']:
        raise ValueError(INVALID)
    # Reject crossings and touching edges, both within and between rings.
    active = []
    for e in sorted(edges):
        xmin,_,ymin,ymax,i,a,b=e
        active = [s for s in active if s[1]>=xmin]
        for _,_,lo,hi,j,c,d in active:
            if hi<ymin or lo>ymax or (i==j and (a in (c,d) or b in (c,d))):
                continue
            if cross(a,b,c)*cross(a,b,d)<=0 and cross(c,d,a)*cross(c,d,b)<=0:
                raise ValueError(INVALID)
        active.append(e)
    for hole in holes:
        if not contains(dict(rect=region['rect'],polygon=rings[0]),*hole[0]):
            raise ValueError(INVALID)
        for other in holes:
            if hole is not other and contains(dict(rect=bbox(other),polygon=other),*hole[0]):
                raise ValueError(INVALID)


def geometry(rings, dimensions):
    if not rings or len(rings[0])<3:
        raise ValueError(INVALID)
    value = dict(rect=bbox(rings[0]), polygon=rings[0], holes=rings[1:])
    validate_geometry(value, dimensions)
    return value


def geojson(card):
    features = []
    for r in card['regions']:
        col = QColor(r.get('color', DEFAULT))
        rgb = list(col.getRgb()[:3])
        props = dict(objectType='annotation',name=r['name'],color=rgb,
                     pathadin=dict(signature=card['stamp'],dimensions=card['info']['dimensions'],
                                   coordinate_frame=card['info']['coordinate_frame']))
        if r.get('label'):
            props['classification'] = dict(name=r['label'],color=rgb)
        rings = [ring+[ring[0]] for ring in rings_of(r)]
        features.append(dict(type='Feature', id=r['id'], properties=props,
                             geometry=dict(type='Polygon',coordinates=rings)))
    return ws.encode(dict(type='FeatureCollection',features=features))


def read_geojson(data, card):
    if len(data)>16*1024*1024:
        raise ValueError(INVALID)
    root = json.loads(data)
    if isinstance(root, list):
        features = root
    elif root.get('type')=='FeatureCollection':
        features = root['features']
    else:
        features = [root]
    dims = card['info']['dimensions']
    out, total = [], 0
    for feature in features:
        props = feature.get('properties') or {}
        source = props.get('pathadin') or props
        if source.get('signature') not in (None,card['stamp']) or source.get(
                'coordinate_frame') not in (None,card['info']['coordinate_frame']) or source.get(
                'dimensions') not in (None,dims):
            raise ValueError('The slide has changed. Open the original file.')
        cls = props.get('classification') or {}
        if isinstance(cls,str):
            cls = dict(name=cls)
        label_name = str(cls.get('name') or '')[:120]
        color = props.get('color',cls.get('color',cls.get('colorRGB',DEFAULT)))
        if isinstance(color,int):
            color = '#%06x' % (color & 0xFFFFFF)
        elif isinstance(color,list) and len(color)>=3 and all(type(n) is int and 0<=n<=255 for n in color[:3]):
            color = '#%02x%02x%02x' % tuple(color[:3])
        if not isinstance(color,str) or not re.fullmatch(r'#[a-fA-F0-9]{6}',color):
            color = DEFAULT
        g = feature.get('geometry') or feature
        if g['type'] not in ('Polygon','MultiPolygon'):
            raise ValueError('Only Polygon and MultiPolygon are supported.')
        groups = [g['coordinates']] if g['type']=='Polygon' else g['coordinates']
        for rings in groups:
            contours = []
            for ring in rings:
                pts = []
                for p in ring:
                    if (len(p)!=2 or not all(type(v) in (float,int) and math.isfinite(v)
                                             and 0<=v<=d for v,d in zip(p,dims))):
                        raise ValueError(INVALID)
                    xy = list(map(round,p))
                    if not pts or xy!=pts[-1]:
                        pts.append(xy)
                if pts and pts[-1]==pts[0]:
                    pts.pop()
                total += len(pts)
                if total>100000 or len(out)>=5000:
                    raise ValueError(INVALID)
                contours.append(pts)
            name = str(props.get('name') or props.get('region_name') or label_name or f'ROI {len(out)+1}')
            if '\0' in name+label_name:
                raise ValueError(INVALID)
            out.append(dict(id=ws.uid(),name=name[:100],color=color,label=label_name,
                            **geometry(contours,dims)))
    if not out:
        raise ValueError(INVALID)
    return out


class Tracer(SlideCanvas):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.moving = None
        self.stroke = None

    def _vertex(self, pos):
        return list(map(round,self._point(pos).toTuple()))

    def mousePressEvent(self, event):
        e, pos = self.editor,event.position()
        if event.button()==Qt.LeftButton and not self._map.contains(pos) and self._frame:
            if e.mode.currentIndex()==2:
                for i,ring in enumerate(e.rings):
                    for j,point in enumerate(ring):
                        if (self._world(pos)-QPointF(*point)).manhattanLength()*self._zoom <= 12:
                            e.checkpoint()
                            self.moving = i,j
                            return
            elif e.open:
                e.checkpoint()
                self.stroke = pos
                e.add_point(self._vertex(pos))
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos, e = event.position(),self.editor
        if self.moving is not None:
            i,j = self.moving
            e.rings[i][j] = self._vertex(pos)
            self.update()
        elif self.stroke is not None:
            if e.mode.currentIndex()==1 and (pos-self.stroke).manhattanLength()>5:
                self.stroke = pos
                e.add_point(self._vertex(pos))
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.moving is not None or self.stroke is not None:
            self.mouseMoveEvent(event)
            self.moving = self.stroke = None
            self.editor.refresh()
        else:
            super().mouseReleaseEvent(event)

    def _paint_overlay(self, p):
        e = self.editor
        p.save()
        for i,ring in enumerate(e.rings):
            if not ring:
                continue
            points = QPolygonF([(QPointF(*pt)-self._center)*self._zoom+self._midpoint() for pt in ring])
            color = QColor(e.color if not i else '#b54834')
            closed = i+1<len(e.rings) or not e.open
            p.setBrush(Qt.NoBrush)
            for ink,width in ((Qt.white,4),(color,2)):
                p.setPen(QPen(ink,width))
                (p.drawPolygon if closed else p.drawPolyline)(points)
            p.setBrush(Qt.white)
            if e.mode.currentIndex()==2 or (not closed and len(ring)<100):
                for pt in points:
                    p.drawEllipse(pt,3.2,3.2)
        p.restore()


class Editor(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.card = win, win.card
        self.t = t = translator(win,TEXT)
        self.setWindowTitle(t('Annotations'))
        size = win.screen().availableGeometry()
        self.resize(min(1110,size.width()-55),min(710,size.height()-85))
        self.rings, self.open, self.history = [[]],True,[]
        self.color = DEFAULT
        self.base = self.saved = None
        self.canvas = Tracer(self)
        self.canvas.error.connect(win.warn)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        left,col=box()
        top,row=box('h',(10,8,10,8),5,'shelf')
        row.addWidget(label(t('Annotations'),'title'))
        row.addStretch()
        self.zoom=label('','tag')
        row.addWidget(button(glyph='minus',fn=lambda:self.canvas.zoom_by(.8)))
        row.addWidget(self.zoom)
        row.addWidget(button(glyph='plus',fn=lambda:self.canvas.zoom_by(1.25)))
        row.addWidget(button(t('Fit'),'fit',self.canvas.fit,'small'))
        col.addWidget(top)
        col.addWidget(self.canvas,1)
        outer.addWidget(left,1)
        scroll=QScrollArea()
        scroll.setFixedWidth(292)
        scroll.setWidgetResizable(True)
        side,form=box('v',(18,14,18,14),8,'sheet')
        scroll.setWidget(side)
        outer.addWidget(scroll)
        form.addWidget(label(t('Region name'),'section'))
        self.name=QLineEdit(f"{t('Region')} {len(self.card['regions'])+1}")
        self.name.setMaxLength(100)
        form.addWidget(self.name)
        line,fields=box('h',gap=7)
        self.cls=QLineEdit()
        self.cls.setMaxLength(120)
        self.cls.setPlaceholderText(t('Class'))
        self.color_btn=button(t('Color'),fn=self.palette_color,role='outline')
        fields.addWidget(self.cls,1)
        fields.addWidget(self.color_btn)
        form.addWidget(line)
        self.mode=QComboBox()
        self.mode.addItems(list(map(t,['Polygon','Freehand','Adjust vertices','Pan'])))
        self.mode.currentIndexChanged.connect(lambda _: self.canvas.update())
        form.addWidget(self.mode)
        self.tip=label('','sub',True)
        form.addWidget(self.tip)
        self.finish=button(t('Close contour'),'tick',self.close_contour,'outline')
        self.exclude=button(t('Exclude area'),'minus',self.exclude_area,'outline')
        self.undo=button(t('Undo last'),'back',self.undo_last)
        self.save=button(t('Save'),fn=self.commit,role='main')
        for widget in (self.finish,self.exclude,self.undo,self.save):
            form.addWidget(widget)
        if win.region:
            self.revise=button(t('Edit selected'),'pencil',self.edit_selected,'outline')
            form.addWidget(self.revise)
        form.addStretch()
        form.addWidget(rule())
        form.addWidget(label('QuPath · GeoJSON','section'))
        line,btns=box('h',gap=6)
        self.importer=button(t('Import'),fn=self.load_file,role='outline')
        btns.addWidget(self.importer)
        self.exporter=button(t('Export'),fn=self.save_file,role='outline')
        self.exporter.setEnabled(bool(self.card['regions']))
        btns.addWidget(self.exporter)
        form.addWidget(line)
        form.addWidget(button(t('Cancel'),fn=self.reject))
        self.canvas.zoomChanged.connect(lambda pct:self.zoom.setText(f'{pct:.1f}%'))
        self.canvas.set_slide(win.slide)
        self.refresh()

    def showEvent(self,event):
        super().showEvent(event)
        if self.win.canvas.viewpoint():
            self.canvas.restore_view(self.win.canvas.viewpoint())

    def palette_color(self):
        c=QColorDialog.getColor(QColor(self.color),self,self.t('Color'))
        if c.isValid():
            self.color=c.name()
            self.refresh()

    def edit_selected(self):
        self.base=self.win.region
        self.rings=deepcopy(rings_of(self.base))
        self.color=self.base.get('color',DEFAULT)
        self.name.setText(self.base['name'])
        self.cls.setText(self.base.get('label',''))
        self.history=[]
        self.open=False
        self.mode.setCurrentIndex(2)
        self.canvas.focus_rect(self.base['rect'])
        self.refresh()

    def checkpoint(self):
        self.history=self.history[-39:]+[(deepcopy(self.rings),self.open)]

    def add_point(self,xy):
        ring=self.rings[-1]
        if len(ring)<8192 and (not ring or ring[-1]!=xy):
            ring.append(xy)
            self.canvas.update()

    def undo_last(self):
        if self.history:
            self.rings,self.open=self.history.pop()
            if self.open and self.mode.currentIndex()>1:
                self.mode.setCurrentIndex(0)
            self.refresh()

    def checked(self):
        return geometry(self.rings,self.card['info']['dimensions'])

    def close_contour(self):
        try:
            if len(self.rings[-1])>=4 and self.rings[-1][-1]==self.rings[-1][0]:
                self.rings[-1].pop()
            self.checked()
            self.checkpoint()
            self.open=False
            self.mode.setCurrentIndex(2)
            self.refresh()
        except ValueError as exc:
            self.win.warn(self.t(str(exc)))

    def exclude_area(self):
        self.checkpoint()
        self.open=True
        self.rings.append([])
        self.mode.setCurrentIndex(0)
        self.refresh()

    def refresh(self):
        self.color_btn.setStyleSheet('border-left: 9px solid '+self.color+';')
        self.finish.setEnabled(self.open and len(self.rings[-1])>=3)
        self.exclude.setEnabled(not self.open)
        self.undo.setEnabled(bool(self.history))
        self.save.setEnabled(not self.open)
        self.importer.setEnabled(self.rings==[[]] and not self.base)
        if self.win.region:
            self.revise.setEnabled(self.rings==[[]] and not self.base)
        revision=bool(self.base and ('tubule' in self.base or ws.used(self.win.doc,self.base)))
        self.save.setText(self.t('Save as revision' if revision else 'Save'))
        self.tip.setText(self.t('Outline a hole inside the region.' if len(self.rings)>1 else
                                'Click or trace the outline, then close it.') if self.open else
                         '  ·  '.join(str(len(r)) for r in self.rings))
        self.canvas.update()

    def commit(self):
        try:
            ws.check_source(self.card)
            data=self.checked()
            name=self.name.text().strip() or self.t('Region')
            if self.base and 'tubule' not in self.base and not ws.used(self.win.doc,self.base):
                item=self.base
                item.pop('registration',None)
                item['name']=name
            else:
                if self.base:
                    name=name[:96]+' (2)'
                item=ws.add_region(self.card,data['rect'],name)
                if self.base:
                    item['revision_of']=self.base['id']
            item.update(data,label=self.cls.text().strip(),color=self.color)
            self.saved=item['id']
            self.accept()
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def load_file(self):
        path,_=QFileDialog.getOpenFileName(self,self.t('Import'),'','GeoJSON (*.geojson *.json)')
        if not path:
            return
        try:
            path=local_path(path)
            if path.stat().st_size>16*1024*1024:
                raise ValueError(INVALID)
            regions=read_geojson(path.read_bytes(),self.card)
            if QMessageBox.question(self,'QuPath · GeoJSON',str(len(regions))+'  ·  '+self.t(
                'Import into this slide using full-resolution pixels?'),QMessageBox.Yes|QMessageBox.Cancel,
                QMessageBox.Cancel)!=QMessageBox.Yes:
                return
            ws.check_source(self.card)
            self.card['regions'].extend(regions)
            self.saved=regions[0]['id']
            self.accept()
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def save_file(self):
        path,_=QFileDialog.getSaveFileName(self,self.t('Export'),'regions.geojson','GeoJSON (*.geojson)')
        if path:
            try:
                path=local_path(path)
                if path.suffix.lower()!='.geojson':
                    raise ValueError('Choose a .geojson file.')
                ws.check_source(self.card)
                ws.write(path,geojson(self.card),self.win.doc)
            except Exception as exc:
                self.win.warn(self.t(str(exc)))


def edit(win):
    if not win.slide or not win.card:
        return
    dialog=Editor(win)
    try:
        if dialog.exec()==QDialog.Accepted and dialog.saved:
            win.mark()
            win.redraw()
            win.choose(dialog.saved,True)
    finally:
        dialog.canvas.set_slide(None)
        dialog.deleteLater()
