"""Review a point layer without modifying its source. Exports are explicit and local."""
from collections import Counter
import csv
from dataclasses import dataclass
import io
import zipfile

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPen, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog,QFileDialog,QHBoxLayout,QComboBox,
                               QPlainTextEdit,QScrollArea,QListWidget,QListWidgetItem)

from annotations import translator
from appearance import box,button,label,rule
from slide_canvas import SlideCanvas,contains
from offline import local_path
import workspace as ws

TEXT = """
Review points|Kontrolli punkte|Проверить точки|წერტილების შემოწმება|Punkte prüfen|Vérifier les points|Revisar puntos|Rivedi punti
Relabel|Muuda klassi|Сменить класс|კლასის შეცვლა|Umklassifizieren|Reclasser|Reclasificar|Cambia classe
Class|Klass|Класс|კლასი|Klasse|Classe|Clase|Classe
Save new result|Salvesta uus tulemus|Сохранить новый результат|ახალი შედეგის შენახვა|Neues Ergebnis speichern|Enregistrer un résultat|Guardar nuevo resultado|Salva nuovo risultato
Training data|Treeningandmed|Данные для обучения|სასწავლო მონაცემები|Trainingsdaten|Données d’entraînement|Datos de entrenamiento|Dati di addestramento
Original|Algne|Исходное|საწყისი|Original|Original|Original|Originale
Reviewed count|Kontrollitud arv|После проверки|შემოწმებული რაოდენობა|Geprüfte Anzahl|Compte vérifié|Recuento revisado|Conteggio rivisto
Click a point to change it. Drag to pan.|Muutmiseks klõpsa punktil. Lohista vaadet.|Нажмите на точку для изменения. Тяните для перемещения.|დააწკაპუნეთ წერტილს შესაცვლელად. გადაათრიეთ ხედი.|Punkt anklicken, zum Verschieben ziehen.|Cliquez sur un point. Glissez pour déplacer la vue.|Pulse un punto para cambiarlo. Arrastre para mover.|Fai clic su un punto. Trascina per spostare.
Click inside the region to add a point.|Punkti lisamiseks klõpsa piirkonnas.|Нажмите внутри области для добавления.|წერტილის დასამატებლად დააწკაპუნეთ არეში.|Zum Hinzufügen in die Region klicken.|Cliquez dans la région pour ajouter un point.|Pulse en el área para añadir un punto.|Fai clic nella regione per aggiungere un punto.
"""
COLORS=('#03695d','#99445d','#285b9f','#905305','#614ab0','#206369','#a42f26','#566811')


def labels_for(source):
    d=source['details']
    n=len(source['points'])
    if source['method']=='model':
        classes=d['manifest']['labels']
        if d.get('detection_filter',{}).get('profile')=='testisai-pyramid-9':
            from ready_models import V9_PRIMARY, v9_profile
            if v9_profile(d['manifest']):
                classes=classes[:V9_PRIMARY]
        return [classes[index] for index in d['label_indices']],list(classes)
    if source['method']=='stain':
        labels=[str(s) for s in d['intensities']]
    elif isinstance(d.get('labels'),list) and len(d['labels'])==n:
        labels=[str(value) for value in d['labels']]
    else:
        labels=[d.get('feature') or d.get('protocol',{}).get('target') or 'Object']*n
    return labels,list(dict.fromkeys(labels))


@dataclass(frozen=True)
class Mark:
    x: float
    y: float
    label: str
    source: int | None


class Layer:
    def __init__(self,source):
        self.source=source
        self.original,self.classes=labels_for(source)
        if len(self.original)!=len(source['points']):
            raise ValueError('Invalid point labels')
        self.rows=[Mark(x,y,self.original[i],i) for i,(x,y) in enumerate(source['points'])]
        self.history=[]
        self.palette={key:COLORS[i%len(COLORS)] for i,key in enumerate(self.classes)}
        if source['method']=='model' and source['details'].get('detection_filter',{}).get('profile')=='testisai-pyramid-9':
            from ready_models import V9_LABELS,V9_COLORS
            self.palette.update(zip(V9_LABELS,V9_COLORS))

    def nearest(self,x,y,radius):
        best=radius**2
        found=None
        for i,p in enumerate(self.rows):
            if abs(p.x-x)>radius or abs(p.y-y)>radius:
                continue
            d=(p.x-x)**2+(p.y-y)**2
            if d<=best:
                best,found=d,i
        return found

    def change(self,op,x,y,name,radius):
        if not contains(self.source,x,y):
            return False
        name=name.strip()
        if op!='remove' and (not name or len(name)>200 or '\0' in name):
            return False
        if op=='add':
            if len(self.rows)>=50000:
                raise ValueError('Choose a smaller region.')
            idx,old=len(self.rows),None
            self.rows.append(Mark(x,y,name,None))
        else:
            idx=self.nearest(x,y,radius)
            if idx is None:
                return False
            old=self.rows[idx]
            if op=='remove':
                self.rows.pop(idx)
            elif op=='relabel' and name!=old.label:
                self.rows[idx]=Mark(old.x,old.y,name,old.source)
            else:
                return False
        if op!='remove' and name not in self.palette:
            self.palette[name]=COLORS[len(self.palette)%len(COLORS)]
            self.classes.append(name)
        self.history.append((op,idx,old))
        return True

    def undo(self):
        if not self.history:
            return
        op,i,old=self.history.pop()
        if op=='add':
            self.rows.pop(i)
        elif op=='remove':
            self.rows.insert(i,old)
        else:
            self.rows[i]=old

    def status(self,p):
        if p.source is None:
            return 'added'
        return 'original' if p.label==self.original[p.source] else 'relabeled'

    def record(self,card,region,notes):
        source=self.source
        if (source['slide_id']!=card['id'] or source['region_id']!=region['id']
              or source['signature']!=card['stamp'] or source['rect']!=region['rect']):
            raise ValueError('The slide has changed. Open the original file.')
        n=len(self.rows)
        present={r.source for r in self.rows}
        labels=[r.label for r in self.rows]
        info=dict(feature='Reviewed count',point_count=n,value=str(n),unit='',notes=notes.strip(),
                  source_id=source['id'],source_method=source['method'],source_engine=source['engine'],
                  source_time=source['time'],source_labels=list(self.original),labels=labels,
                  source_indices=[r.source for r in self.rows],class_counts=dict(Counter(labels)),
                  removed_source_indices=[i for i in range(len(self.original)) if i not in present])
        return dict(id=ws.uid(),time=ws.now(),method='observation',engine='review/1',
                    **ws.snapshot(card,region),metrics={'Reviewed count':n},details=info,
                    points=[[r.x,r.y] for r in self.rows])


def export_bytes(layer, slide, kind):
    """Point coordinates stay in the source frame. Crops include translated point coordinates."""
    source=layer.source
    rect=source['rect']
    x,y,w,h=rect
    table=io.StringIO(newline='')
    writer=csv.writer(table)
    writer.writerow(['slide_id','source_id','source_index','status','class','source_class',
                     'x_px','y_px','crop_x_px','crop_y_px','crop_left_px','crop_top_px','model_score'])
    items=[]
    def safe(s):
        return "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','-','+','@')) else s
    def add(row,status):
        i=row.source
        orig=layer.original[i] if i is not None else ''
        score=None
        if source['method']=='model' and i is not None:
            score=source['details']['scores'][i]
        writer.writerow([safe(source['slide_id']),safe(source['id']),i,status,safe(row.label),
                         safe(orig),row.x,row.y,row.x-x,row.y-y,x,y,score])
        if status!='removed':
            props=dict(objectType='detection',classification=dict(name=row.label),
                       sourceId=source['id'],sourceIndex=i,originalClass=orig,
                       sourceScore=score,status=status,crop=[row.x-x,row.y-y])
            items.append(dict(type='Feature',geometry=dict(type='Point',coordinates=[row.x,row.y]),
                              properties=props))
    for row in layer.rows:
        add(row,layer.status(row))
    csv_data=table.getvalue().encode('utf-8-sig')
    if kind=='csv':
        return csv_data
    geo=ws.encode(dict(type='FeatureCollection',features=items))
    if kind=='geojson':
        return geo
    if kind!='zip' or max(w,h)>8192 or w*h>16777216:
        raise ValueError('Choose a smaller region.')
    from pathadinai.fields import render
    image=render(slide,rect,(w,h))
    if source.get('polygon'):
        from analysis_engine import _mask
        mask=_mask(source,(w,h),centres=source['details'].get('region_sampling')=='pixel-centres')
        image.paste((255,255,255),mask=mask.point(lambda n:255-n))
        image.putalpha(mask)
    png=io.BytesIO()
    image.save(png,format='PNG')
    active={row.source for row in layer.rows}
    removed=[dict(source_index=i,label=layer.original[i],xy=p)
             for i,p in enumerate(source['points']) if i not in active]
    meta=dict(format='pathadin-reviewed-points/1',source_id=source['id'],source_method=source['method'],
              source_engine=source['engine'],source_time=source['time'],region_id=source['region_id'],
              slide_id=source['slide_id'],signature=source['signature'],rect=rect,
              coordinate_frame=source['info']['coordinate_frame'],mpp=source['info']['mpp'],
              polygon=source.get('polygon'),holes=source.get('holes',[]),removed=removed,
              points_frame='slide level zero',crop_frame='crop pixels',reviewed_count=len(layer.rows))
    blob=io.BytesIO()
    with zipfile.ZipFile(blob,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('points.csv',csv_data)
        z.writestr('points.geojson',geo)
        z.writestr('region.png',png.getvalue(),compress_type=zipfile.ZIP_STORED)
        z.writestr('provenance.json',ws.encode(meta))
    return blob.getvalue()


class ReviewCanvas(SlideCanvas):
    def __init__(self,dialog):
        super().__init__()
        self.dialog=dialog

    def _draw_points(self,p):
        layer=self.dialog.layer
        if self._zoom<.08:
            return
        visible=self._visible()
        radius=min(7.,max(2.4,8*self._zoom))
        p.setBrush(Qt.NoBrush)
        mid=self._midpoint()
        for row in layer.rows:
            if visible.contains(row.x,row.y):
                pos=(QPointF(row.x,row.y)-self._center)*self._zoom+mid
                p.setPen(QPen(Qt.white,3.8))
                p.drawEllipse(pos,radius,radius)
                p.setPen(QPen(QColor(layer.palette[row.label]),2))
                p.drawEllipse(pos,radius,radius)
                if layer.status(row)!='original':
                    p.drawPoint(pos)


class Review(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.win=win
        self.t=t=translator(win,TEXT)
        self.layer=Layer(win.result)
        self.failed=''
        self.ready=False
        self.zoom=0.
        self.setWindowTitle(t('Review points'))
        area=win.screen().availableGeometry()
        self.resize(min(1080,area.width()-52),min(710,area.height()-82))
        outer=QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        view,layout=box()
        self.canvas=ReviewCanvas(self)
        top,row=box('h',(13,9,10,9),5,'shelf')
        row.addWidget(label(t('Review points'),'title'))
        row.addStretch()
        self.scale=label('','tag')
        row.addWidget(button(glyph='minus',fn=lambda:self.canvas.zoom_by(.8)))
        row.addWidget(self.scale)
        row.addWidget(button(glyph='plus',fn=lambda:self.canvas.zoom_by(1.25)))
        row.addWidget(button(t('Fit'),'fit',self.focus,'small'))
        layout.addWidget(top)
        layout.addWidget(self.canvas,1)
        self.hint=label('','sub',True)
        self.hint.setContentsMargins(14,9,14,9)
        layout.addWidget(self.hint)
        outer.addWidget(view,1)
        sidebar,col=box()
        sidebar.setFixedWidth(330)
        outer.addWidget(sidebar)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form,fields=box('v',(16,14,16,12),9,'sheet')
        scroll.setWidget(form)
        col.addWidget(scroll,1)
        fields.addWidget(label(self.fontMetrics().elidedText(win.region['name'],Qt.ElideMiddle,270),'section'))
        top,row=box('h',(12,10,12,10),10,'well')
        row.addWidget(label(t('Original'),'tag',True))
        row.addWidget(label(len(self.layer.original),'fig'))
        row.addStretch()
        row.addWidget(label(t('Reviewed count'),'tag',True))
        self.total=label('','fig')
        row.addWidget(self.total)
        fields.addWidget(top)
        self.mode=QComboBox()
        self.mode.addItems(list(map(t,['Add','Remove','Relabel'])))
        self.mode.setCurrentIndex(1 if self.layer.rows else 0)
        self.mode.currentIndexChanged.connect(self.update_hint)
        fields.addWidget(self.mode)
        self.category=QComboBox()
        self.category.setEditable(True)
        self.category.setInsertPolicy(QComboBox.NoInsert)
        self.category.lineEdit().setMaxLength(200)
        self.category.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.category.addItems(self.layer.classes)
        fields.addWidget(label(t('Class'),'tag'))
        fields.addWidget(self.category)
        self.legend=QListWidget()
        self.legend.setMinimumHeight(98)
        self.legend.setMaximumHeight(184)
        self.legend.itemClicked.connect(lambda v:self.category.setCurrentText(v.data(Qt.UserRole)))
        fields.addWidget(self.legend,1)
        self.undo=button(t('Undo last'),'back',self.undo_last,'outline')
        self.shortcut=QShortcut(QKeySequence.Undo,self.canvas)
        self.shortcut.setContext(Qt.WidgetShortcut)
        self.shortcut.activated.connect(self.undo_last)
        fields.addWidget(self.undo)
        fields.addWidget(label(t('Notes'),'section'))
        self.notes=QPlainTextEdit()
        self.notes.setMinimumHeight(60)
        self.notes.setMaximumHeight(105)
        fields.addWidget(self.notes)
        self.download=button(t('Training data')+'  ·  ZIP','export',self.export,'outline')
        fields.addWidget(self.download)
        small,row=box('h',gap=8)
        row.addWidget(button('CSV','export',lambda:self.export('csv'),'small'))
        row.addWidget(button('GeoJSON','export',lambda:self.export('geojson'),'small'))
        fields.addWidget(small)
        self.msg=label('','muted',True)
        fields.addWidget(self.msg)
        col.addWidget(rule())
        footer,row=box('h',(10,10,10,10),3)
        row.addStretch()
        row.addWidget(button(t('Cancel'),fn=self.reject))
        self.save=button(t('Save new result'),fn=self.accept,role='main')
        row.addWidget(self.save)
        col.addWidget(footer)
        self.canvas.pointClicked.connect(self.click)
        self.canvas.error.connect(self.error)
        self.canvas.imageLoaded.connect(self.loaded)
        self.canvas.zoomChanged.connect(self.zoomed)
        self.canvas.set_slide(win.slide)
        self.canvas.set_regions([win.region],win.region['id'])
        self.refresh()

    def showEvent(self,event):
        super().showEvent(event)
        self.focus()

    def focus(self):
        self.canvas.focus_rect(self.win.region['rect'])
        w,h=self.win.region['rect'][2:]
        self.canvas.zoom_by(73*min(self.canvas.width()/w,self.canvas.height()/h)/self.zoom)

    def zoomed(self,pct):
        self.zoom=pct
        self.scale.setText(f'{pct:.1f}%')
        self.ready=False
        self.update_hint()

    def loaded(self):
        self.ready=True
        self.failed=''
        self.save.setEnabled(True)
        self.update_hint()

    def error(self,reason):
        self.failed=reason
        self.ready=False
        self.save.setEnabled(False)
        self.update_hint()

    def update_hint(self):
        key='Click a point to change it. Drag to pan.' if self.mode.currentIndex() else 'Click inside the region to add a point.'
        self.hint.setText(self.failed or self.t('Zoom in to mark points.' if self.zoom<8 else key))
        self.category.setEnabled(self.mode.currentIndex()!=1)

    def click(self,x,y):
        if not self.ready or self.zoom<8:
            return
        op=['add','remove','relabel'][self.mode.currentIndex()]
        try:
            if self.layer.change(op,x,y,self.category.currentText(),1100/self.zoom):
                name=self.category.currentText().strip()
                if op!='remove' and self.category.findText(name)<0:
                    self.category.addItem(name)
                self.refresh()
        except ValueError as exc:
            self.win.warn(self.t(str(exc)))

    def undo_last(self):
        self.layer.undo()
        self.refresh()

    def refresh(self):
        self.legend.clear()
        counts=Counter(r.label for r in self.layer.rows)
        for key in self.layer.palette:
            item=QListWidgetItem(f'●   {key}    {counts[key]}')
            item.setData(Qt.UserRole,key)
            item.setForeground(QColor(self.layer.palette[key]))
            self.legend.addItem(item)
        self.total.setText(str(len(self.layer.rows)))
        self.undo.setEnabled(bool(self.layer.history))
        self.msg.clear()
        self.canvas.update()

    def export(self,kind='zip'):
        path,_=QFileDialog.getSaveFileName(self,self.t('Training data'),f'review.{kind}',
                                              f'{kind.upper()} (*.{kind})')
        if not path:
            return
        try:
            path=local_path(path)
            if path.suffix.lower()!='.'+kind:
                raise ValueError(f'Choose a .{kind} file.')
            ws.check_source(self.win.card)
            data=export_bytes(self.layer,self.win.slide,kind)
            ws.check_source(self.win.card)
            ws.write(path,data,self.win.doc)
            self.msg.setText(self.t('Saved')+'  ·  '+path.name)
        except Exception as exc:
            self.win.warn(self.t(str(exc)))


def edit(win):
    if not win.result or not win.region or not win.slide:
        return
    if not win.result.get('points') and not (
            win.result.get('method')=='model' and 'Detections' in win.result['metrics']):
        return
    dialog=None
    try:
        ws.check_source(win.card)
        if win.result['region_id']!=win.region['id'] or win.result['slide_id']!=win.card['id']:
            raise ValueError('Select a region')
        dialog=Review(win)
        if dialog.exec()!=QDialog.Accepted:
            return
        ws.check_source(win.card)
        item=dialog.layer.record(win.card,win.region,dialog.notes.toPlainText())
        previous=win.method
        win.method='observation'
        win.record(item)
        if ws.by_id(win.doc['results'],item['id']):
            win.choose(win.region['id'],result=item)
        else:
            win.method=previous
    except Exception as exc:
        win.warn(exc)
    finally:
        if dialog:
            dialog.canvas.set_slide(None)
            dialog.deleteLater()
