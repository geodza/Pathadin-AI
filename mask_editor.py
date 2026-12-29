"""Review a binary mask on the stored overlay grid without touching model output."""
import io
import json
import math
from PIL import Image,ImageChops,ImageDraw,PngImagePlugin

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPen,QColor,QImage,QShortcut,QKeySequence
from PySide6.QtWidgets import (QApplication,QDialog,QComboBox,QFileDialog,QHBoxLayout,QMessageBox,
                               QSlider,QScrollArea,QPlainTextEdit,QCheckBox,QLineEdit)
from analysis_engine import png_layer,decode_layer,_mask
from annotations import translator
from appearance import box,button,label,rule
from slide_canvas import SlideCanvas
from offline import local_path
import workspace as ws

TEXT = """
Guided mask|Juhitud mask|Маска по точкам|ნიღაბი წერტილებით|Geführte Maske|Masque guidé|Máscara guiada|Maschera guidata
Foreground|Esiplaan|Объект|წინა პლანი|Vordergrund|Premier plan|Primer plano|Primo piano
Background|Taust|Фон|ფონი|Hintergrund|Arrière-plan|Fondo|Sfondo
Click inside the object, then click the background. Right-click adds a background point.|Klõpsa objektil ja seejärel taustal. Paremklõps lisab taustapunkti.|Нажмите на объект, затем на фон. Правый щелчок добавляет точку фона.|დააწკაპუნეთ ობიექტზე და შემდეგ ფონზე. მარჯვენა ღილაკით დაამატეთ ფონის წერტილი.|Objekt und dann Hintergrund anklicken. Rechtsklick fügt einen Hintergrundpunkt hinzu.|Cliquez sur l’objet puis sur le fond. Le clic droit ajoute un point de fond.|Pulse en el objeto y luego en el fondo. El clic derecho añade un punto de fondo.|Fai clic sull’oggetto e poi sullo sfondo. Il clic destro aggiunge un punto di sfondo.
Add points to refine the mask by color and distance. Brush edits are retained.|Täpsusta maski punktidega värvi ja kauguse järgi. Pintsliparandused säilivad.|Добавьте точки для уточнения маски по цвету и расстоянию. Правки кистью сохраняются.|დაამატეთ წერტილები ფერისა და მანძილის მიხედვით. ფუნჯის შესწორებები ინახება.|Mit Punkten nach Farbe und Abstand verfeinern. Pinselkorrekturen bleiben erhalten.|Affinez par couleur et distance avec des points. Les retouches au pinceau sont conservées.|Añada puntos para ajustar por color y distancia. Se conservan los trazos.|Aggiungi punti per affinare in base al colore e alla distanza. I ritocchi restano.
Click inside the selected region.|Klõpsa valitud ala sees.|Нажмите внутри выбранной области.|დააწკაპუნეთ არჩეულ არეში.|In die ausgewählte Region klicken.|Cliquez dans la région sélectionnée.|Pulse dentro del área seleccionada.|Fai clic nella regione selezionata.
Start over|Alusta uuesti|Начать заново|თავიდან დაწყება|Neu beginnen|Recommencer|Empezar de nuevo|Ricomincia
Mask name|Maski nimi|Название маски|ნიღბის სახელი|Maskenname|Nom du masque|Nombre de máscara|Nome della maschera
Show mask|Kuva mask|Показать маску|ნიღბის ჩვენება|Maske anzeigen|Afficher le masque|Mostrar máscara|Mostra maschera
Review mask|Kontrolli maski|Проверить маску|ნიღბის შემოწმება|Maske prüfen|Vérifier le masque|Revisar máscara|Rivedi maschera
Paint|Värvi|Кисть|დახატვა|Malen|Peindre|Pintar|Dipingi
Erase|Kustuta|Ластик|წაშლა|Radieren|Effacer|Borrar|Cancella
Brush diameter|Pintsli läbimõõt|Диаметр кисти|ფუნჯის დიამეტრი|Pinseldurchmesser|Diamètre du pinceau|Diámetro del pincel|Diametro pennello
Mask grid|Maski ruudustik|Сетка маски|ნიღბის ბადე|Maskenraster|Grille du masque|Cuadrícula de máscara|Griglia maschera
Reviewed area fraction|Kontrollitud pindala osakaal|Доля площади после проверки|შემოწმებული ფართობის წილი|Geprüfter Flächenanteil|Fraction de surface vérifiée|Fracción de área revisada|Frazione di area rivista
Choose one class|Vali üks klass|Выберите один класс|აირჩიეთ კლასი|Eine Klasse wählen|Choisir une classe|Elija una clase|Scegli una classe
Edit one binary mask on this grid. Original classes stay unchanged.|Muuda üht binaarmaski sellel ruudustikul. Algsed klassid säilivad.|Меняется одна бинарная маска на этой сетке. Исходные классы сохраняются.|შეცვალეთ ერთი ბინარული ნიღაბი. საწყისი კლასები უცვლელია.|Eine Binärmaske auf diesem Raster bearbeiten. Die Originalklassen bleiben erhalten.|Modifiez un masque binaire sur cette grille. Les classes originales restent intactes.|Edite una máscara binaria en esta cuadrícula. Se conservan las clases originales.|Modifica una maschera binaria su questa griglia. Le classi originali rimangono invariate.
Save new result|Salvesta uus tulemus|Сохранить новый результат|ახალი შედეგის შენახვა|Neues Ergebnis speichern|Enregistrer un résultat|Guardar nuevo resultado|Salva nuovo risultato
Discard edits?|Loobu muudatustest?|Отменить правки?|გაუქმდეს ცვლილებები?|Änderungen verwerfen?|Abandonner les modifications ?|¿Descartar cambios?|Scartare le modifiche?
"""
METRIC='Reviewed area fraction'


def supported(source):
    d=source.get('details',{})
    return bool(d.get('mask_png')) and not d.get('quality_grid') and (
        (source.get('method')=='analysis' and d.get('protocol',{}).get('mode') in ('segment','threshold')
            and d.get('protocol',{}).get('output')!='heatmap') or
        (source.get('method')=='model' and d.get('task')=='segmentation') or
        (source.get('engine')=='mask-review/1' and d.get('binary_mask') is True))


class MaskLayer:
    def __init__(self,source,region):
        if not supported(source) or source['region_id']!=region['id'] or source['rect']!=region['rect']:
            raise ValueError('Select a segmentation or threshold result.')
        self.source=source
        self.region=region
        d=source['details']
        self.image=decode_layer(d['mask_png'])
        self.size=self.image.size
        self.valid=_mask(region,self.size,centres=d.get('region_sampling')=='pixel-centres')
        self.total=self.valid.histogram()[255]
        if not self.total:
            raise ValueError('No valid pixels on this mask grid.')
        _,_,w,h=region['rect']
        self.pitch=[w/self.size[0],h/self.size[1]]
        self.classes=list(d['manifest']['labels']) if source['method']=='model' else []
        self.class_name=d.get('class_name') or d.get('protocol',{}).get('target','')
        self.history=[]
        self.data=None
        if not self.classes:
            self.data=ImageChops.multiply(self.valid,self.image.getchannel('A').point([0]+[255]*255))

    def select(self,index):
        import numpy as np
        d=self.source['details']
        palette=d['palette']
        if (not 0<=index<len(self.classes) or len(palette)!=len(self.classes) or
            not all(isinstance(row,list) and len(row)==3 and
                    all(type(c) is int and 0<=c<=255 for c in row) for row in palette) or
            len(set(map(tuple,palette)))!=len(palette)):
            raise ValueError('Invalid segmentation palette.')
        pixels=np.asarray(self.image)
        selected=(pixels[:,:,3]>0) & (pixels[:,:,:3]==palette[index]).all(axis=2)
        self.data=ImageChops.multiply(self.valid,Image.fromarray(selected.astype('uint8')*255))
        self.class_name=self.classes[index]
        self.history=[]

    def begin(self):
        if self.data is not None:
            self.history=self.history[-23:]+[self.data.copy()]

    def undo(self):
        if self.history:
            self.data=self.history.pop()

    def stroke(self,image,a,b,width,value):
        left,top,_,_=self.region['rect']
        def grid(p):
            x,y=p
            return (math.floor((x-left)/self.pitch[0]),math.floor((y-top)/self.pitch[1]))
        start,end=grid(a),grid(b)
        x,y=end
        painter=ImageDraw.Draw(image)
        if start!=end:
            painter.line((start,end),fill=value,width=width)
        if width==1:
            painter.point(end,value)
        else:
            r=width//2
            painter.ellipse((x-r,y-r,x-r+width-1,y-r+width-1),fill=value)
    def mark(self,a,b,width,erase=False):
        if self.data is None:
            return
        self.stroke(self.data,a,b,width,0 if erase else 255)
        if not erase:
            self.data=ImageChops.multiply(self.data,self.valid)

    def ratio(self):
        count=self.data.histogram()[255]
        return count,count/self.total

    def metadata(self):
        count,fraction=self.ratio()
        source=self.source
        return dict(format='pathadin-binary-mask/1',source_id=source['id'],source_method=source['method'],
                    source_engine=source['engine'],source_time=source['time'],class_name=self.class_name,
                    binary_mask=True,region_id=source['region_id'],slide_id=source['slide_id'],
                    signature=source['signature'],rect=list(self.region['rect']),
                    polygon=self.region.get('polygon'),holes=self.region.get('holes',[]),
                    region_sampling=source['details'].get('region_sampling','polygon-fill'),
                    mask_size=list(self.size),level_zero_pixels_per_mask_pixel=self.pitch,
                    coordinate_frame=source['info']['coordinate_frame'],mpp=source['info']['mpp'],
                    source_sampled_size=source['details'].get('sampled_size'),
                    grid='Stored overlay grid. Origin is the top left of rect at level zero.',
                    encoding='0 background or excluded, 255 foreground',
                    foreground_pixels=count,valid_pixels=self.total,area_fraction=fraction)

    def png(self):
        info=PngImagePlugin.PngInfo()
        info.add_itxt('Pathadin',json.dumps(self.metadata(),ensure_ascii=False,allow_nan=False))
        buffer=io.BytesIO()
        self.data.save(buffer,'PNG',pnginfo=info)
        return buffer.getvalue()

    def record(self,card,notes):
        if card['stamp']!=self.source['signature'] or self.source['slide_id']!=card['id']:
            raise ValueError('The slide has changed. Open the original file.')
        data=self.metadata()
        value=f"{data['area_fraction']*100:.4f}"
        overlay=Image.new('RGBA',self.size,(12,139,112,0))
        overlay.putalpha(self.data.point(lambda p:125 if p else 0))
        data.update(mask_png=png_layer(overlay),feature=METRIC,point_count=0,value=value,
                    unit='%',notes=notes.strip())
        return dict(id=ws.uid(),time=ws.now(),method='observation',engine='mask-review/1',
                    **ws.snapshot(card,self.region),details=data,points=[],
                    metrics={METRIC:value+'%', 'Mask pixels':data['foreground_pixels']})


class BrushCanvas(SlideCanvas):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.last=self.hover=None
        self.loaded=False
        self.imageLoaded.connect(self.ready)
        self.zoomChanged.connect(self.moving)

    def ready(self):
        self.loaded=True

    def moving(self,_):
        self.loaded=False
        self.last=None

    def mousePressEvent(self,event):
        d=self.owner
        pos=event.position()
        if d.guided and d.mode.currentIndex()>=3:
            if (self.loaded and not self._map.contains(pos)
                    and event.button() in (Qt.LeftButton,Qt.RightButton)):
                positive=event.button()==Qt.LeftButton and d.mode.currentIndex()==3
                d.seed(self._world(pos).toTuple(),positive)
                return
            super().mousePressEvent(event)
            return
        if (self.loaded and d.layer.data is not None and d.mode.currentIndex()!=2
                and event.button() in (Qt.LeftButton,Qt.RightButton) and not self._map.contains(pos)):
            self.last=self._world(pos).toTuple()
            d.layer.begin()
            self.erasing=event.button()==Qt.RightButton or d.mode.currentIndex()==1
            self.mouseMoveEvent(event)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        self.hover=event.position()
        if self.last is not None:
            here=self._world(self.hover).toTuple()
            self.owner.layer.mark(self.last,here,self.owner.diameter(),self.erasing)
            self.last=here
            self.owner.refresh()
        else:
            super().mouseMoveEvent(event)
        self.update()

    def mouseReleaseEvent(self,event):
        if self.last is not None:
            self.mouseMoveEvent(event)
            self.last=None
        else:
            super().mouseReleaseEvent(event)

    def leaveEvent(self,event):
        self.hover=None
        self.update()
        super().leaveEvent(event)

    def _paint_overlay(self,p):
        d=self.owner
        if d.guided:
            p.save()
            for point,positive in d.layer.seeds.values():
                at=(QPointF(*point)-self._center)*self._zoom+self._midpoint()
                p.setPen(QPen(Qt.white,1.8))
                p.setBrush(QColor('#006750' if positive else '#a3304d'))
                p.drawEllipse(at,7,7)
                p.drawLine(at-QPointF(3,0),at+QPointF(3,0))
                if positive:
                    p.drawLine(at-QPointF(0,3),at+QPointF(0,3))
            p.restore()
            if d.mode.currentIndex()>=3:
                return
        if self.hover is None or d.mode.currentIndex()==2 or d.layer.data is None:
            return
        rx,ry=(self._zoom*d.diameter()*s/2 for s in d.layer.pitch)
        p.save()
        p.setBrush(Qt.NoBrush)
        for color,wide in ((Qt.white,3),(QColor('#104c4a'),1)):
            p.setPen(QPen(color,wide))
            p.drawEllipse(self.hover,rx,ry)
        p.restore()


class Editor(QDialog):
    def __init__(self,win,guided=False):
        super().__init__(win)
        self.t=t=translator(win,TEXT)
        self.win=win
        self.guided=guided
        if guided:
            from guided_mask import GuidedLayer
            self.layer=GuidedLayer(win.card,win.region,win.slide,getattr(win,'result',None))
        else:
            self.layer=MaskLayer(win.result,win.region)
        heading=t('Guided mask' if guided else 'Review mask')
        self.setWindowTitle(heading)
        area=win.screen().availableGeometry()
        self.resize(min(area.width()-50,1100),min(area.height()-80,700))
        self.current=0
        self.failure=''
        outer=QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        viewer,left=box()
        top,row=box('h',(12,8,12,8),5,'shelf')
        row.addWidget(label(heading,'title'))
        row.addStretch()
        self.canvas=BrushCanvas(self)
        if guided:
            self.show_mask=QCheckBox(t('Show mask'))
            self.show_mask.setChecked(True)
            self.show_mask.toggled.connect(self.refresh)
            row.addWidget(self.show_mask)
        row.addWidget(button(glyph='minus',fn=lambda:self.canvas.zoom_by(.8)))
        self.zoom=label('','tag')
        row.addWidget(self.zoom)
        row.addWidget(button(glyph='plus',fn=lambda:self.canvas.zoom_by(1.25)))
        row.addWidget(button(t('Fit'),'fit',self.focus,'small'))
        left.addWidget(top)
        left.addWidget(self.canvas,1)
        if guided:
            self.hint=label('','sub',True)
            self.hint.setContentsMargins(14,9,14,9)
            left.addWidget(self.hint)
        outer.addWidget(viewer,1)

        panel,col=box()
        panel.setFixedWidth(353 if guided else 315)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form,fields=box('v',(18,18,18,15),8,'sheet')
        scroll.setWidget(form)
        col.addWidget(scroll,1)
        outer.addWidget(panel)
        if guided:
            self.target=QLineEdit(self.layer.class_name)
            self.target.setPlaceholderText(t('Mask name'))
            self.target.setAccessibleName(t('Mask name'))
            self.target.setMaxLength(120)
            self.target.textChanged.connect(lambda text:setattr(self.layer,'class_name',text.strip()))
            fields.addWidget(self.target)
        fields.addWidget(label(t('Mask grid'),'section'))
        w,h=self.layer.size
        fields.addWidget(label(f'{w} × {h} px','fig'))
        x,y=self.layer.pitch
        fields.addWidget(label(f'1 px  =  {x:.4g} × {y:.4g} px  ·  L0','tag',True))
        if not guided:
            fields.addWidget(label(t('Edit one binary mask on this grid. Original classes stay unchanged.'),'sub',True))
        if self.layer.classes:
            self.classes=QComboBox()
            self.classes.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.classes.addItem(t('Choose one class'))
            self.classes.addItems(self.layer.classes)
            self.classes.currentIndexChanged.connect(self.select)
            fields.addWidget(self.classes)
        elif self.layer.class_name and not guided:
            fields.addWidget(label(self.layer.class_name,'tag',True))
        fields.addWidget(rule())
        self.mode=QComboBox(self)
        self.mode.addItems(list(map(t,['Paint','Erase','Pan'])))
        self.mode.currentIndexChanged.connect(lambda _:self.canvas.update())
        if guided:
            self.mode.addItems([t('Foreground'),t('Background')])
            self.mode.hide()
            self.tools={}
            for indexes in [(3,4),(0,1,2)]:
                toolbar,tools=box('h',gap=3)
                for i in indexes:
                    prefix={3:'+ ',4:'− '}.get(i,'')
                    tool=button(prefix+self.mode.itemText(i),fn=lambda j=i:self.mode.setCurrentIndex(j),
                                role='small')
                    tool.setCheckable(True)
                    tool.clicked.connect(self.tool_state)
                    tools.addWidget(tool,1)
                    self.tools[i]=tool
                fields.addWidget(toolbar)
            self.mode.setCurrentIndex(3)
            self.prompt_count=label('','tag',True)
            fields.addWidget(self.prompt_count)
        else:
            fields.addWidget(self.mode)
        self.brush=QSlider(Qt.Horizontal)
        self.brush.setRange(0,40)
        self.brush.setValue(4)
        self.diam=label('','tag',True)
        fields.addWidget(self.diam)
        fields.addWidget(self.brush)
        self.brush.valueChanged.connect(self.brush_changed)
        self.brush_changed()
        self.undo=button(t('Undo last'),'back',self.undo_last,'outline')
        self.shortcut=QShortcut(QKeySequence.Undo,self.canvas)
        self.shortcut.setContext(Qt.WidgetShortcut)
        self.shortcut.activated.connect(self.undo_last)
        if guided:
            undo_row,actions=box('h',gap=7)
            actions.addWidget(self.undo)
            self.reset=button(t('Start over'),fn=self.reset_guidance,role='small')
            actions.addWidget(self.reset)
            fields.addWidget(undo_row)
            self.mode.currentIndexChanged.connect(self.tool_state)
        else:
            fields.addWidget(self.undo)
        well,summary=box('v',(10,10,10,10),3,'well')
        summary.addWidget(label(t(METRIC),'section',True))
        self.count=label('','fig')
        self.cells=label('','muted')
        summary.addWidget(self.count)
        summary.addWidget(self.cells)
        fields.addWidget(well)
        self.notes=QPlainTextEdit()
        self.notes.setPlaceholderText(t('Notes'))
        if guided and self.layer.source['id']:
            self.notes.setPlainText(self.layer.source['details'].get('notes',''))
        self.notes.setMinimumHeight(60)
        self.notes.setMaximumHeight(105)
        fields.addWidget(self.notes)
        self.export=button(t('Export')+' PNG','export',self.save_png,'outline')
        fields.addWidget(self.export)
        self.message=label('','muted',True)
        fields.addWidget(self.message)
        fields.addStretch()
        col.addWidget(rule())
        foot,buttons=box('h',(10,10,10,10),5)
        buttons.addStretch()
        buttons.addWidget(button(t('Cancel'),fn=self.reject))
        self.save=button(t('Save new result'),fn=self.accept,role='main')
        buttons.addWidget(self.save)
        col.addWidget(foot)
        self.canvas.zoomChanged.connect(lambda pct:self.zoom.setText(f'{pct:.1f}%'))
        self.canvas.error.connect(self.error)
        self.canvas.imageLoaded.connect(self.loaded)
        self.canvas.set_slide(win.slide)
        self.canvas.set_regions([win.region],win.region['id'])
        self.refresh()

    def tool_state(self):
        i=self.mode.currentIndex()
        for index,w in self.tools.items():
            w.setChecked(i==index)
        self.brush.setVisible(i<2)
        self.diam.setVisible(i<2)
        self.canvas.setCursor(Qt.OpenHandCursor if i==2 else Qt.CrossCursor)
        self.canvas.update()

    def seed(self,point,positive):
        try:
            if not self.layer.add(point,positive):
                self.message.setText(self.t('Click inside the selected region.'))
                return
            self.show_mask.setChecked(True)
            self.refresh()
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def reset_guidance(self):
        self.layer.clear()
        self.mode.setCurrentIndex(3)
        self.refresh()

    def loaded(self):
        if self.failure:
            self.failure=''
            self.refresh()

    def error(self,reason):
        self.failure=reason
        self.refresh()

    def showEvent(self,event):
        super().showEvent(event)
        self.focus()

    def focus(self):
        rect=self.win.region['rect']
        self.canvas.focus_rect(rect)
        target=.78*min(self.canvas.width()/rect[2],self.canvas.height()/rect[3])
        self.canvas.zoom_by(target/self.canvas._zoom)

    def diameter(self):
        return 2*self.brush.value()+1

    def brush_changed(self):
        self.diam.setText(self.t('Brush diameter')+f'  ·  {self.diameter()} px')
        self.canvas.update()

    def select(self,index):
        change=index>0
        if change and self.layer.history:
            change=QMessageBox.question(self,self.windowTitle(),self.t('Discard edits?'),
                                        QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)==QMessageBox.Yes
        if change:
            try:
                self.layer.select(index-1)
                self.current=index
                self.refresh()
                return
            except Exception as exc:
                self.win.warn(exc)
        self.classes.blockSignals(True)
        self.classes.setCurrentIndex(self.current)
        self.classes.blockSignals(False)

    def refresh(self):
        im=self.layer.data
        enabled=im is not None and not self.failure
        for button_ in (self.save,self.export,self.brush):
            button_.setEnabled(enabled)
        if self.guided:
            pos=sum(flag for _,flag in self.layer.seeds.values())
            neg=len(self.layer.seeds)-pos
            self.prompt_count.setText(f"+ {self.t('Foreground')}  {pos}    ·    − {self.t('Background')}  {neg}")
            self.tools[0].setEnabled(enabled)
            self.tools[1].setEnabled(enabled)
            self.reset.setEnabled(bool(pos+neg))
            if not im:
                self.canvas.set_overlay(None)
                self.mode.setCurrentIndex(4 if pos else 3)
            self.tool_state()
            hint=('Add points to refine the mask by color and distance. Brush edits are retained.' if enabled
                  else 'Click inside the object, then click the background. Right-click adds a background point.')
            self.hint.setText(self.t(hint))
        else:
            self.mode.setEnabled(enabled)
        self.undo.setEnabled(bool(self.layer.history))
        self.message.setText(self.failure)
        if im is None:
            self.count.setText('—')
            self.cells.clear()
            return
        pixels,fraction=self.layer.ratio()
        self.count.setText(f'{fraction:.4%}')
        self.cells.setText(f'{pixels:,} / {self.layer.total:,} px')
        if self.guided and not self.show_mask.isChecked():
            self.canvas.set_overlay(None)
            return
        mask=QImage(im.tobytes(),im.width,im.height,im.width,QImage.Format_Indexed8).copy()
        mask.setColorTable([0]*255+[QColor(12,139,112,125).rgba()])
        self.canvas.set_overlay(mask,self.win.region['rect'])

    def undo_last(self):
        self.layer.undo()
        self.refresh()

    def save_png(self):
        path,_=QFileDialog.getSaveFileName(self,self.t('Export'),'review.mask.png','PNG (*.png)')
        if not path:
            return
        try:
            path=local_path(path)
            if path.suffix.lower()!='.png':
                raise ValueError('Choose a .png file.')
            ws.check_source(self.win.card)
            ws.write(path,self.layer.png(),self.win.doc)
            self.message.setText(self.t('Saved')+'  ·  '+path.name)
        except Exception as exc:
            self.win.warn(exc)


def open_guided_mask(win):
    """Create from a selected field, or resume a saved guided segmentation."""
    if not win.region or not win.slide:
        win.warn(win.t('Select a region'))
        return
    _run_editor(win,True)


def edit(win):
    if not win.result or not win.region or not win.slide:
        return
    _run_editor(win, bool(win.result.get('details',{}).get('guidance')))


def _run_editor(win,guided):
    dialog=None
    try:
        ws.check_source(win.card)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dialog=Editor(win,guided=guided)
        finally:
            QApplication.restoreOverrideCursor()
        if dialog.exec()!=QDialog.Accepted or dialog.layer.data is None:
            return
        ws.check_source(win.card)
        item=dialog.layer.record(win.card,dialog.notes.toPlainText())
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
