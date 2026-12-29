"""Edit, validate and exchange unscaled full-slide contours with QuPath."""
import json
import re
from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor, QPolygonF
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QScrollArea, QVBoxLayout)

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
Ready to import|Impordiks valmis|Готово к импорту|იმპორტისთვის მზადაა|Importbereit|Prêts à importer|Listos para importar|Pronti per l’importazione
Skipped|Vahele jäetud|Пропущено|გამოტოვებულია|Übersprungen|Ignorés|Omitidos|Ignorati
Feature|Objekt|Объект|ობიექტი|Objekt|Objet|Objeto|Oggetto
Part|Osa|Часть|ნაწილი|Teil|Partie|Parte|Parte
Coordinates are rounded to whole pixels at full resolution.|Koordinaadid ümardatakse algse eraldusvõime juures täispiksliteni.|Координаты округляются до целых пикселей исходного разрешения.|სრული გარჩევადობის კოორდინატები მრგვალდება მთელ პიქსელებამდე.|Koordinaten werden bei voller Auflösung auf ganze Pixel gerundet.|Les coordonnées sont arrondies au pixel entier à pleine résolution.|Las coordenadas se redondean a píxeles enteros a resolución completa.|Le coordinate sono arrotondate a pixel interi alla risoluzione originale.
Only Polygon and MultiPolygon are supported.|Toetatud on ainult Polygon ja MultiPolygon.|Поддерживаются только Polygon и MultiPolygon.|მხარდაჭერილია მხოლოდ Polygon და MultiPolygon.|Nur Polygon und MultiPolygon werden unterstützt.|Seuls Polygon et MultiPolygon sont pris en charge.|Solo se admiten Polygon y MultiPolygon.|Sono supportati solo Polygon e MultiPolygon.
Invalid coordinate or point outside the slide.|Vigane koordinaat või punkt väljaspool preparaati.|Неверные координаты или точка за пределами слайда.|კოორდინატი არასწორია ან წერტილი სლაიდის გარეთაა.|Ungültige Koordinate oder Punkt außerhalb des Objektträgers.|Coordonnée non valide ou point hors de la lame.|Coordenada no válida o punto fuera de la lámina.|Coordinata non valida o punto fuori dal vetrino.
After rounding to whole pixels|Pärast täispiksliteni ümardamist|После округления до целых пикселей|მთელ პიქსელებამდე დამრგვალების შემდეგ|Nach Rundung auf ganze Pixel|Après arrondi au pixel entier|Al redondear a píxeles enteros|Dopo l’arrotondamento a pixel interi
Edges cross, touch or double back.|Servad lõikuvad, puutuvad kokku või kattuvad.|Рёбра пересекаются, касаются или накладываются друг на друга.|გვერდები იკვეთება, ერთმანეთს ეხება ან ერთმანეთს ფარავს.|Kanten kreuzen, berühren oder überlagern sich.|Des segments se croisent, se touchent ou se chevauchent.|Los bordes se cruzan, se tocan o se superponen.|I bordi si incrociano, si toccano o si sovrappongono.
Fewer than three distinct vertices.|Vähem kui kolm erinevat tippu.|Меньше трёх различных вершин.|სამზე ნაკლები განსხვავებული წვერო.|Weniger als drei verschiedene Eckpunkte.|Moins de trois sommets distincts.|Menos de tres vértices distintos.|Meno di tre vertici distinti.
Hole outside the outline or inside another hole.|Auk on piirjoonest väljas või teise augu sees.|Отверстие вне контура или внутри другого отверстия.|ხვრელი კონტურის გარეთ ან სხვა ხვრელის შიგნითაა.|Aussparung außerhalb der Kontur oder in einer anderen Aussparung.|Exclusion hors du contour ou dans une autre exclusion.|Hueco fuera del contorno o dentro de otro hueco.|Foro esterno al contorno o interno a un altro foro.
Polygon exceeds 8192 vertices or 128 holes.|Hulknurgal on üle 8192 tipu või 128 augu.|В полигоне больше 8192 вершин или 128 отверстий.|მრავალკუთხედს აქვს 8192-ზე მეტი წვერო ან 128-ზე მეტი ხვრელი.|Polygon hat mehr als 8192 Eckpunkte oder 128 Aussparungen.|Le polygone dépasse 8192 sommets ou 128 exclusions.|El polígono supera los 8192 vértices o 128 huecos.|Il poligono supera 8192 vertici o 128 fori.
GeoJSON limits exceeded (16 MiB, 5000 items, 100000 vertices).|GeoJSON-i piirangud on ületatud (16 MiB, 5000 objekti, 100000 tippu).|Превышены ограничения GeoJSON (16 МиБ, 5000 объектов, 100000 вершин).|გადაჭარბებულია GeoJSON-ის ლიმიტი (16 MiB, 5000 ობიექტი, 100000 წვერო).|GeoJSON-Grenzen überschritten (16 MiB, 5000 Objekte, 100000 Eckpunkte).|Limites GeoJSON dépassées (16 Mio, 5000 objets, 100000 sommets).|Se excedieron los límites de GeoJSON (16 MiB, 5000 objetos, 100000 vértices).|Limiti GeoJSON superati (16 MiB, 5000 oggetti, 100000 vertici).
Invalid GeoJSON file.|Vigane GeoJSON-fail.|Неверный файл GeoJSON.|არასწორი GeoJSON ფაილი.|Ungültige GeoJSON-Datei.|Fichier GeoJSON non valide.|Archivo GeoJSON no válido.|File GeoJSON non valido.
Invalid contour|Vigane kontuur|Неверный контур|არასწორი კონტური|Ungültige Kontur|Contour non valide|Contorno no válido|Contorno non valido
"""
DEFAULT = '#09685b'
INVALID = 'Invalid contour'
INVALID_FILE = 'Invalid GeoJSON file.'
IMPORT_LIMIT = 'GeoJSON limits exceeded (16 MiB, 5000 items, 100000 vertices).'
INTERSECTION = 'Edges cross, touch or double back.'
COLLAPSED = 'Fewer than three distinct vertices.'
MISPLACED_HOLE = 'Hole outside the outline or inside another hole.'


class _RingError(ValueError):
    """Keep the editor's existing error key while exposing the import diagnosis."""
    def __init__(self, reason, rounded=False):
        super().__init__(INVALID)
        self.reason = reason
        self.rounded = rounded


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
    count = 0
    for ring in rings:
        if not isinstance(ring, list) or len(ring)+count>8192:
            raise ValueError(INVALID)
        if len(ring)<3:
            raise _RingError(COLLAPSED)
        count += len(ring)
        for p in ring:
            if not isinstance(p, list) or len(p)!=2 or any(
                type(v) is not int or not 0<=v<=d for v,d in zip(p,dimensions)):
                raise ValueError(INVALID)
    if bbox(rings[0])!=region['rect']:
        raise ValueError(INVALID)
    _check_topology(rings)


def _check_topology(rings):
    """Check all rings together, before or after rounding to the workspace grid."""
    edges = []
    for index, ring in enumerate(rings):
        distinct = len(set(map(tuple,ring)))
        if distinct<3:
            raise _RingError(COLLAPSED)
        if distinct!=len(ring):
            raise _RingError(INTERSECTION)
        for i,b in enumerate(ring):
            a,c = ring[i-1],ring[(i+1)%len(ring)]
            if cross(a,b,c)==0 and (b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])<=0:
                raise _RingError(INTERSECTION)
            edges.append((min(a[0],b[0]),max(a[0],b[0]),min(a[1],b[1]),max(a[1],b[1]),index,a,b))
    # Reject crossings and touching edges, both within and between rings.
    active = []
    for e in sorted(edges):
        xmin,_,ymin,ymax,i,a,b=e
        active = [s for s in active if s[1]>=xmin]
        for _,_,lo,hi,j,c,d in active:
            if hi<ymin or lo>ymax or (i==j and (a in (c,d) or b in (c,d))):
                continue
            if cross(a,b,c)*cross(a,b,d)<=0 and cross(c,d,a)*cross(c,d,b)<=0:
                raise _RingError(INTERSECTION)
        active.append(e)
    holes = rings[1:]
    outer = dict(rect=bbox(rings[0]),polygon=rings[0])
    for hole in holes:
        if not contains(outer,*hole[0]):
            raise _RingError(MISPLACED_HOLE)
        for other in holes:
            if hole is not other and contains(dict(rect=bbox(other),polygon=other),*hole[0]):
                raise _RingError(MISPLACED_HOLE)


def geometry(rings, dimensions):
    if not rings or len(rings[0])<3:
        raise _RingError(COLLAPSED)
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


@dataclass(frozen=True)
class ImportIssue:
    """One skipped feature or MultiPolygon part. Indices start at one."""
    feature: int
    part: int | None
    name: str
    reason: str
    rounded: bool = False


def _open_ring(points):
    ring = []
    for p in points:
        if not ring or p != ring[-1]:
            ring.append(p)
    if len(ring)>1 and ring[-1]==ring[0]:
        ring.pop()
    return ring


def _import_polygon(rings, dims):
    if not isinstance(rings,list) or not rings:
        raise ValueError(INVALID)
    source, contours = [], []
    vertices = 0
    for ring in rings:
        if not isinstance(ring,list):
            raise ValueError(INVALID)
        for p in ring:
            # The bounds check also excludes infinities and NaNs before rounding.
            if not isinstance(p,list) or len(p)!=2 or not all(
                    type(v) in (float,int) and 0<=v<=d for v,d in zip(p,dims)):
                raise ValueError('Invalid coordinate or point outside the slide.')
        points = _open_ring(ring)
        vertices += len(points)
        if vertices>8192 or len(rings)>129:
            raise ValueError('Polygon exceeds 8192 vertices or 128 holes.')
        source.append(points)
        contours.append(_open_ring([round(x),round(y)] for x,y in points))
    # Never let rounding conceal an invalid outline or exclusion. A failed
    # exclusion rejects its entire polygon, including any other holes.
    fractional = source != contours
    if fractional:
        _check_topology(source)
    try:
        return geometry(contours,dims)
    except _RingError as exc:
        raise _RingError(exc.reason,rounded=fractional) from exc


def _import_style(props):
    cls = props.get('classification') or {}
    if isinstance(cls,str):
        cls = dict(name=cls)
    if not isinstance(cls,dict):
        raise ValueError(INVALID)
    label_name = str(cls.get('name') or '')[:120]
    name = str(props.get('name') or props.get('region_name') or label_name)
    if re.search(r'[\0\ud800-\udfff]',name+label_name):
        raise ValueError(INVALID)
    color = props.get('color',cls.get('color',cls.get('colorRGB',DEFAULT)))
    if isinstance(color,int):
        color = '#%06x' % (color & 0xFFFFFF)
    elif isinstance(color,list) and len(color)>=3 and all(type(n) is int and 0<=n<=255 for n in color[:3]):
        color = '#%02x%02x%02x' % tuple(color[:3])
    if not isinstance(color,str) or not re.fullmatch(r'#[a-fA-F0-9]{6}',color):
        color = DEFAULT
    return name[:100], label_name, color


def read_geojson(data, card, *, issues=None):
    """Prepare regions without modifying the slide.

    By default any invalid item raises ValueError. Pass issues=[] to collect
    ImportIssue records and return the valid subset (possibly empty). File
    limits, malformed documents and slide mismatches always abort the import.
    """
    if len(data)>16*1024*1024:
        raise ValueError(IMPORT_LIMIT)
    try:
        root = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ValueError(INVALID_FILE) from exc
    if isinstance(root, list):
        features = root
    elif isinstance(root,dict) and root.get('type')=='FeatureCollection':
        features = root.get('features')
    elif isinstance(root,dict):
        features = [root]
    else:
        raise ValueError(INVALID_FILE)
    if not isinstance(features,list) or not features:
        raise ValueError(INVALID_FILE)

    dims = card['info']['dimensions']
    out, skipped = [], []
    total = 0
    for number, feature in enumerate(features,1):
        if len(out)+len(skipped)>=5000:
            raise ValueError(IMPORT_LIMIT)
        if not isinstance(feature,dict):
            skipped.append(ImportIssue(number,None,'',INVALID))
            continue
        props = feature.get('properties') or {}
        if not isinstance(props,dict):
            skipped.append(ImportIssue(number,None,'',INVALID))
            continue
        source = props.get('pathadin') or props
        if not isinstance(source,dict):
            raise ValueError(INVALID_FILE)
        if source.get('signature') not in (None,card['stamp']) or source.get(
                'coordinate_frame') not in (None,card['info']['coordinate_frame']) or source.get(
                'dimensions') not in (None,dims):
            raise ValueError('The slide has changed. Open the original file.')
        try:
            name, label_name, color = _import_style(props)
        except ValueError as exc:
            skipped.append(ImportIssue(number,None,'',str(exc)))
            continue
        g = feature.get('geometry',feature)
        if not isinstance(g,dict) or g.get('type') not in ('Polygon','MultiPolygon'):
            skipped.append(ImportIssue(number,None,name,'Only Polygon and MultiPolygon are supported.'))
            continue
        multi = g['type']=='MultiPolygon'
        groups = g.get('coordinates') if multi else [g.get('coordinates')]
        if not isinstance(groups,list) or not groups:
            skipped.append(ImportIssue(number,None,name,INVALID))
            continue
        if len(out)+len(skipped)+len(groups)>5000:
            raise ValueError(IMPORT_LIMIT)
        for part, rings in enumerate(groups,1):
            # Charge skipped contours too, excluding a repeated closing point.
            if isinstance(rings,list):
                total += sum(len(r) - int(len(r)>1 and r[0]==r[-1])
                             for r in rings if isinstance(r,list))
            if total>100000:
                raise ValueError(IMPORT_LIMIT)
            try:
                shape = _import_polygon(rings,dims)
            except _RingError as exc:
                skipped.append(ImportIssue(number,part if multi else None,name,exc.reason,exc.rounded))
                continue
            except ValueError as exc:
                skipped.append(ImportIssue(number,part if multi else None,name,str(exc)))
                continue
            out.append(dict(id=ws.uid(),name=name or f'ROI {len(out)+1}',
                            color=color,label=label_name,**shape))
    if issues is not None:
        issues.extend(skipped)
    elif skipped:
        raise ValueError(skipped[0].reason)
    return out


def confirm_import(editor, count, issues):
    t = editor.t
    dialog = QDialog(editor)
    dialog.setWindowTitle('QuPath · GeoJSON')
    col = QVBoxLayout(dialog)
    col.setContentsMargins(18,16,18,16)
    col.setSpacing(12)
    col.addWidget(label(f"{t('Ready to import')}  {count}     ·     {t('Skipped')}  {len(issues)}",
                        'title',True))
    col.addWidget(label(t('Coordinates are rounded to whole pixels at full resolution.'),'body',True))
    if issues:
        lines = []
        for item in issues:
            parts = [f"{t('Feature')} {item.feature}"]
            if item.part is not None:
                parts.append(f"{t('Part')} {item.part}")
            if item.name:
                parts.append(' '.join(item.name.split()))
            if item.rounded:
                parts.append(t('After rounding to whole pixels'))
            lines.append('  ·  '.join([*parts,t(item.reason)]))
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText('\n'.join(lines))
        col.addWidget(details)
    buttons = QHBoxLayout()
    buttons.addStretch()
    cancel = button(t('Cancel' if count else 'Close'),fn=dialog.reject,role='outline')
    cancel.setDefault(True)
    buttons.addWidget(cancel)
    if count:
        buttons.addWidget(button(t('Import'),fn=dialog.accept,role='main'))
    col.addLayout(buttons)
    dialog.ensurePolished()
    width = min(660,editor.screen().availableGeometry().width()-55)
    dialog.resize(width,max(330 if issues else 140,col.totalHeightForWidth(width)))
    try:
        return dialog.exec()==QDialog.Accepted and bool(count)
    finally:
        dialog.deleteLater()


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
                raise ValueError(IMPORT_LIMIT)
            issues=[]
            regions=read_geojson(path.read_bytes(),self.card,issues=issues)
            if not confirm_import(self,len(regions),issues):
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
