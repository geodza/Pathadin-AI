"""Local figure layout, rendered from source fields without copying file metadata."""
from dataclasses import dataclass
import math

from PIL import Image,ImageDraw
from PySide6.QtCore import Qt,QBuffer,QIODevice,QMarginsF,QRect,QSizeF,QTimer
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QPen,QPdfWriter,QPageSize
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QFileDialog,QHBoxLayout,
                               QLineEdit,QScrollArea,QWidget)

from appearance import box,button,label,rule
from annotations import translator
from analysis_engine import frame,decode_layer
from offline import local_path
import workspace as ws

TEXT="""
Figure|Joonis|Иллюстрация|ილუსტრაცია|Abbildung|Figure|Figura|Figura
Panels|Paneelid|Панели|პანელები|Teilbilder|Panneaux|Paneles|Pannelli
Add panel|Lisa paneel|Добавить панель|პანელის დამატება|Teilbild hinzufügen|Ajouter un panneau|Añadir panel|Aggiungi pannello
Raw field|Algne väli|Исходное поле|საწყისი ველი|Originalfeld|Champ original|Campo original|Campo originale
Show overlay|Kuva ülekate|Показать наложение|გადაფარვის ჩვენება|Überlagerung anzeigen|Afficher la superposition|Mostrar superposición|Mostra sovrapposizione
Scale bars|Mõõtkavad|Масштабные линейки|მასშტაბის ზოლები|Maßstabsbalken|Barres d’échelle|Barras de escala|Barre di scala
Letter|Täht|Буква|ასო|Buchstabe|Lettre|Letra|Lettera
Caption|Allkiri|Подпись|წარწერა|Beschriftung|Légende|Leyenda|Didascalia
Measurement label|Mõõtmise silt|Подпись измерения|გაზომვის წარწერა|Messwert|Libellé de mesure|Etiqueta de medida|Etichetta misura
No label|Sildita|Без подписи|წარწერის გარეშე|Ohne Messwert|Sans libellé|Sin etiqueta|Senza etichetta
Check images and text for identifiers before sharing.|Kontrolli enne jagamist pilte ja teksti tuvastavate andmete suhtes.|Перед отправкой проверьте изображения и текст на наличие идентификаторов.|გაზიარებამდე შეამოწმეთ სურათები და ტექსტი იდენტიფიკატორებზე.|Bilder und Text vor dem Teilen auf Kennungen prüfen.|Vérifiez les images et le texte avant le partage pour éviter les identifiants.|Revise las imágenes y el texto antes de compartir para evitar identificadores.|Verifica immagini e testo per identificativi prima di condividerli.
This label is too long. Enter a caption instead.|Silt on liiga pikk. Lisa allkiri.|Слишком длинная метка. Введите подпись.|წარწერა ძალიან გრძელია. შეიყვანეთ აღწერა.|Messwert zu lang. Bitte Beschriftung eintragen.|Libellé trop long. Saisissez une légende.|Etiqueta demasiado larga. Escriba una leyenda.|Etichetta troppo lunga. Inserisci una didascalia.
The figure is ready.|Joonis on valmis.|Иллюстрация готова.|ილუსტრაცია მზადაა.|Abbildung ist fertig.|La figure est prête.|La figura está lista.|La figura è pronta.
"""
DPI=300
WIDTH=1200
HEIGHT=1050
GAP=36


def available(result):
    return bool(result and (result.get('points') or result['details'].get('mask_png')))


@dataclass
class Panel:
    card: dict
    region: dict
    letter: str
    caption: str=''
    result: dict | None=None
    overlay: bool=False
    metric: str=''


def verify(panel):
    c,r,s=panel.card,panel.region,panel.result
    ws.check_source(c)
    if s and (s['slide_id']!=c['id'] or s['region_id']!=r['id'] or s['signature']!=c['stamp']
              or s['rect']!=r['rect'] or s.get('polygon')!=r.get('polygon')
              or s.get('holes',[])!=r.get('holes',[]) or s['info']!=c['info']):
        raise ValueError('The slide has changed. Open the original file.')
    if panel.overlay and not available(s):
        raise ValueError('Select a region')


def render_field(panel,cache):
    """Composite only the requested layer. White pixels replace all exclusions."""
    verify(panel)
    c,r=panel.card,panel.region
    key=(c['id'],r['id'])
    if key not in cache:
        slide=ws.open_registered(c)
        try:
            raw,mask=frame(slide,r,WIDTH)
            ws.check_source(c)
        finally:
            ws.release(slide)
        if len(cache)>=4:
            cache.pop(next(iter(cache)))
        cache[key]=raw,mask
    raw,mask=cache[key]
    rgb=raw
    if panel.overlay:
        result=panel.result
        value=result['details'].get('mask_png')
        rgb=raw.copy()
        if value:
            overlay=decode_layer(value).resize(raw.size,Image.Resampling.NEAREST)
            rgb.paste(overlay,(0,0),overlay.getchannel('A'))
        x,y,w,h=r['rect']
        draw=ImageDraw.Draw(rgb)
        radius=max(1.5,min(5,min(rgb.size)*.007))
        for a,b in result['points']:
            x0,y0=(a-x)*rgb.width/w,(b-y)*rgb.height/h
            area=[x0-radius,y0-radius,x0+radius,y0+radius]
            draw.ellipse(area,outline='white',width=3)
            draw.ellipse(area,outline='#006756',width=1 if radius<3 else 2)
    image=Image.new('RGB',raw.size,'white')
    image.paste(rgb,(0,0),mask)
    return QImage(image.tobytes(),image.width,image.height,3*image.width,QImage.Format_RGB888).copy()


def scale_bar(panel,display_width):
    """Compute a 'nice' length from actual horizontal sampling, in slide units."""
    w=panel.region['rect'][2]
    mpp=panel.card['info'].get('mpp')
    factor=mpp[0] if mpp and all(mpp) else None
    span=w*(factor or 1)
    target=span*.22
    base=10**math.floor(math.log10(target))
    length=max(1 if not factor else 0,max(base*n for n in (1,2,5) if base*n<=target))
    if not factor:
        text=f'{length:g} px'
    elif length>=1000:
        text=f'{length/1000:g} mm'
    else:
        text=f'{length:g} µm'
    return display_width*length/span,text


def _font(size,bold=False):
    f=QFont(QApplication.font())
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def compose(panels,scales=True,cache=None):
    if not 1<=len(panels)<=4:
        raise ValueError('Select a region')
    cache={} if cache is None else cache
    cols=2 if len(panels)==4 else len(panels)
    images=[]
    sizes=[]
    for panel in panels:
        images.append(render_field(panel,cache))
        w,h=panel.region['rect'][2:]
        fit=min(WIDTH/w,HEIGHT/h)
        sizes.append((max(1,round(w*fit)),max(1,round(h*fit))))
    panel_width=max(730,max(w for w,h in sizes))
    image_height=max(h for w,h in sizes)
    # Reserve separate footer space. No letter or ruler can cover tissue.
    header=73 if scales or any(p.letter for p in panels) else 0
    flags=Qt.AlignLeft|Qt.AlignTop|Qt.TextWrapAnywhere
    captions=[]
    for panel in panels:
        text=panel.caption.strip()
        if panel.metric and panel.result:
            metric=f"{panel.metric}  {panel.result['metrics'][panel.metric]}"
            if len(metric)>120 or len(metric.splitlines())>2:
                raise ValueError('This label is too long. Enter a caption instead.')
            text=(text+'\n'+metric).strip()
        captions.append(text)
    from PySide6.QtGui import QFontMetrics
    metrics=QFontMetrics(_font(32))
    footer=max((metrics.boundingRect(0,0,panel_width,1200,flags,s).height()
                for s in captions if s),default=0)
    pitch=image_height+header+footer+GAP
    canvas=QImage(cols*(panel_width+GAP)+GAP,(len(panels)//cols)*pitch+GAP,QImage.Format_RGB32)
    if canvas.isNull():
        raise MemoryError('Unable to allocate figure.')
    canvas.fill(Qt.white)
    p=QPainter(canvas)
    try:
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        for i,panel in enumerate(panels):
            x=GAP+(i%cols)*(panel_width+GAP)
            y=GAP+(i//cols)*pitch
            w,h=sizes[i]
            p.drawImage(QRect(x+(panel_width-w)//2,y+(image_height-h)//2,w,h),images[i])
            y+=image_height
            p.setPen(QColor('#1b282b'))
            p.setFont(_font(44,True))
            p.drawText(x,y,panel_width,header,Qt.AlignLeft|Qt.AlignVCenter,panel.letter)
            if scales:
                length,text=scale_bar(panel,w)
                p.setFont(_font(31))
                width=p.fontMetrics().horizontalAdvance(text)+4
                p.drawText(x+panel_width-width,y,width,header,Qt.AlignRight|Qt.AlignVCenter,text)
                stop=x+panel_width-width-18
                p.setPen(QPen(QColor('#172429'),6,Qt.SolidLine,Qt.FlatCap))
                from PySide6.QtCore import QLineF
                # A line and its horizontal sampling remain linked even in portrait panels.
                p.drawLine(QLineF(stop-length,y+header/2,stop,y+header/2))
            if captions[i]:
                p.setPen(QColor('#142f31'))
                p.setFont(_font(32))
                p.drawText(x,y+header,panel_width,footer+GAP//2,flags,captions[i])
    finally:
        p.end()
    canvas.setDotsPerMeterX(round(DPI/.0254))
    canvas.setDotsPerMeterY(round(DPI/.0254))
    return canvas


def encode_figure(image,kind):
    buffer=QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if kind=='png':
        if not image.save(buffer,'PNG'):
            raise ValueError('PNG')
    elif kind=='pdf':
        doc=QPdfWriter(buffer)
        doc.setTitle('Figure')
        doc.setCreator('Pathadin Research')
        doc.setResolution(DPI)
        size=QSizeF(image.width()*25.4/DPI,image.height()*25.4/DPI)
        doc.setPageSize(QPageSize(size,QPageSize.Millimeter,'Figure',QPageSize.ExactMatch))
        doc.setPageMargins(QMarginsF(0,0,0,0))
        painter=QPainter(doc)
        try:
            painter.setRenderHint(QPainter.LosslessImageRendering)
            painter.drawImage(QRect(0,0,doc.width(),doc.height()),image)
        finally:
            painter.end()
        del doc
    else:
        raise ValueError(kind)
    buffer.close()
    return bytes(buffer.data())


class Preview(QWidget):
    image=None

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.fillRect(self.rect(),QColor('#e3ebe9'))
            if self.image is None:
                return
            size=self.image.size().scaled(max(1,self.width()-44),max(1,self.height()-44),Qt.KeepAspectRatio)
            x,y=(self.width()-size.width())//2,(self.height()-size.height())//2
            rect=QRect(x,y,size.width(),size.height())
            p.fillRect(rect.adjusted(-2,-1,2,4),QColor(21,62,50,24))
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect,self.image)
        finally:
            p.end()


class Composer(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.t=t=translator(win,TEXT)
        self.win=win
        self.cards=[c for c in win.doc['slides'] if c['regions']]
        if not self.cards:
            raise ValueError(t('Select a region'))
        self.lock=True
        self.cache={}
        self.setWindowTitle(t('Figure'))
        area=win.screen().availableGeometry()
        self.resize(min(1110,area.width()-60),min(720,area.height()-82))
        initial=win.card if win.card and win.card['regions'] else self.cards[0]
        field=win.region if initial is win.card and win.region else initial['regions'][0]
        self.panels=[Panel(initial,field,'A')]
        if available(win.result) and win.result['region_id']==field['id']:
            self.panels.append(Panel(initial,field,'B',result=win.result,overlay=True))

        outer=QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        left,col=box()
        top,row=box('h',(15,9,15,9),9,'shelf')
        row.addWidget(label(t('Figure'),'title'))
        row.addStretch()
        self.dimensions=label('','tag')
        row.addWidget(self.dimensions)
        col.addWidget(top)
        self.preview=Preview()
        self.preview.setMinimumSize(245,180)
        col.addWidget(self.preview,1)
        self.status=label('','sub',True)
        self.status.setContentsMargins(12,9,12,9)
        col.addWidget(self.status)
        outer.addWidget(left,1)

        right,panel=box()
        outer.addWidget(right)
        right.setFixedWidth(348)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form,fields=box('v',(18,14,18,14),7,'sheet')
        scroll.setWidget(form)
        panel.addWidget(scroll,1)
        fields.addWidget(label(t('Panels'),'section'))
        top,row=box('h',gap=5)
        self.tabs=[]
        for i in range(4):
            tab=button(str(i+1),fn=lambda j=i:self.select(j))
            tab.setCheckable(True)
            self.tabs.append(tab)
            row.addWidget(tab,1)
        self.add=button(glyph='plus',fn=self.add_panel,role='outline',tip=t('Add panel'))
        self.remove=button(glyph='minus',fn=self.remove_panel,role='outline',tip=t('Remove'))
        row.addWidget(self.add)
        row.addWidget(self.remove)
        fields.addWidget(top)
        fields.addWidget(rule())

        def selector(title,callback):
            widget=QComboBox()
            widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(8)
            widget.setMaxVisibleItems(12)
            widget.setAccessibleName(t(title))
            fields.addWidget(label(t(title),'tag'))
            fields.addWidget(widget)
            widget.currentIndexChanged.connect(callback)
            return widget

        self.slide=selector('Slide',self.change_slide)
        for i,c in enumerate(self.cards):
            self.slide.addItem(f"{i+1}  ·  {c['name']}")
        self.field=selector('Region',self.change_field)
        self.output=selector('Result',self.change_output)
        self.overlay=QCheckBox(t('Show overlay'))
        self.overlay.toggled.connect(self.change_display)
        fields.addWidget(self.overlay)
        self.metric_box=selector('Measurement label',self.change_display)
        line,edits=box('h',gap=7)
        self.letter=QLineEdit()
        self.letter.setMaxLength(3)
        self.letter.setMaximumWidth(70)
        self.caption=QLineEdit()
        self.caption.setMaxLength(120)
        for title,w in [('Letter',self.letter),('Caption',self.caption)]:
            w.setPlaceholderText(t(title))
            w.setAccessibleName(t(title))
            w.textChanged.connect(self.change_display)
            edits.addWidget(w)
        fields.addWidget(line)
        self.scale=QCheckBox(t('Scale bars'))
        self.scale.setChecked(True)
        self.scale.toggled.connect(self.invalidate)
        fields.addWidget(self.scale)
        fields.addWidget(label(t('Check images and text for identifiers before sharing.'),'muted',True))
        fields.addStretch()
        panel.addWidget(rule())
        foot,row=box('h',(12,12,12,12),6)
        row.addWidget(button(t('Close'),fn=self.accept),1)
        self.pdf=button('PDF','export',lambda:self.export('pdf'),'outline')
        self.png=button('PNG','export',lambda:self.export('png'),'main')
        row.addWidget(self.pdf)
        row.addWidget(self.png)
        panel.addWidget(foot)
        self.timer=QTimer(self,singleShot=True)
        self.timer.timeout.connect(self.render_preview)
        self.select(0)
        self.invalidate()

    def select(self,index):
        self.lock=True
        self.index=index
        self.current=p=self.panels[index]
        for j,tab in enumerate(self.tabs):
            tab.setEnabled(j<len(self.panels))
            tab.setChecked(j==index)
        self.add.setEnabled(len(self.panels)<4)
        self.remove.setEnabled(len(self.panels)>1)
        self.slide.setCurrentIndex(self.cards.index(p.card))
        self.field.clear()
        for i,r in enumerate(p.card['regions']):
            self.field.addItem(f"{i+1}  ·  {r['name']}")
        self.field.setCurrentIndex(p.card['regions'].index(p.region))
        self.results=[r for r in reversed(self.win.doc['results']) if r['region_id']==p.region['id']]
        self.output.clear()
        self.output.addItem(self.t('Raw field'))
        for i,result in enumerate(self.results):
            details=result['details']
            name=(details.get('manifest',{}).get('name') or details.get('protocol',{}).get('name')
                  or details.get('class_name') or details.get('feature') or self.t(
                    {'geometry':'Geometry','stain':'Stain count','model':'Local model'}.get(
                        result['method'],result['method'])))
            self.output.addItem(f"{i+1}  ·  {name}  ·  {result['time'][:19].replace('T',' ')}")
        self.output.setCurrentIndex(1+self.results.index(p.result) if p.result else 0)
        self.output.setEnabled(bool(self.results))
        self.overlay.setEnabled(available(p.result))
        self.overlay.setChecked(p.overlay)
        self.metric_box.clear()
        self.metric_box.addItem(self.t('No label'),'')
        if p.result:
            for k,v in p.result['metrics'].items():
                self.metric_box.addItem(f'{k}  {v}',k)
        self.metric_box.setEnabled(p.result is not None)
        self.metric_box.setCurrentIndex(max(0,self.metric_box.findData(p.metric)))
        self.letter.setText(p.letter)
        self.caption.setText(p.caption)
        self.lock=False

    def add_panel(self):
        if len(self.panels)>=4:
            return
        prev=self.current
        output=next((r for r in self.results if available(r)),None) if not prev.overlay else None
        self.panels.append(Panel(prev.card,prev.region,'ABCD'[len(self.panels)],
                                 result=output,overlay=bool(output)))
        self.select(len(self.panels)-1)
        self.invalidate()

    def remove_panel(self):
        if len(self.panels)==1:
            return
        self.panels.pop(self.index)
        for i,p in enumerate(self.panels):
            if p.letter=='ABCD'[min(3,i+1)] and i>=self.index:
                p.letter='ABCD'[i]
        self.select(min(self.index,len(self.panels)-1))
        self.invalidate()

    def change_slide(self,i):
        if self.lock or i<0:
            return
        self.current.card=self.cards[i]
        self.change_field(0)

    def change_field(self,i):
        if self.lock or i<0:
            return
        self.current.region=self.current.card['regions'][i]
        self.current.caption=''
        self.change_output(0)

    def change_output(self,i):
        if self.lock or i<0:
            return
        p=self.current
        p.result=self.results[i-1] if i else None
        p.overlay=available(p.result)
        p.metric=''
        self.select(self.index)
        self.invalidate()

    def change_display(self):
        if self.lock:
            return
        p=self.current
        p.metric=self.metric_box.currentData() or ''
        p.overlay=self.overlay.isChecked()
        p.letter=self.letter.text()
        p.caption=self.caption.text()
        self.invalidate()

    def invalidate(self):
        self.png.setEnabled(False)
        self.pdf.setEnabled(False)
        self.status.setText(self.t('Running…'))
        self.timer.start(110)

    def render_preview(self):
        self.timer.stop()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.preview.image=compose(self.panels,self.scale.isChecked(),self.cache)
            w,h=self.preview.image.width(),self.preview.image.height()
            self.dimensions.setText(f'{w} × {h} px   ·   {DPI} dpi')
            self.status.setText(self.t('The figure is ready.'))
            self.pdf.setEnabled(True)
            self.png.setEnabled(True)
        except Exception as exc:
            self.preview.image=None
            self.dimensions.clear()
            self.status.setText(self.t(str(exc))[:300])
            self.pdf.setEnabled(False)
            self.png.setEnabled(False)
        finally:
            self.preview.update()
            QApplication.restoreOverrideCursor()

    def export(self,kind):
        if self.timer.isActive() or self.preview.image is None:
            return
        path,_=QFileDialog.getSaveFileName(self,self.t('Export'),f'figure.{kind}',
                                         f'{kind.upper()} (*.{kind})')
        if not path:
            return
        try:
            path=local_path(path)
            if path.suffix.lower()!='.'+kind:
                raise ValueError(f'Choose a .{kind} file.')
            for p in self.panels:
                verify(p)
            self.win.safe_export(path,encode_figure(self.preview.image,kind))
            self.status.setText(self.t('Saved')+'  ·  '+path.name)
        except Exception as exc:
            self.win.warn(self.t(str(exc)))


def show_figures(win):
    if not any(c['regions'] for c in win.doc['slides']):
        win.warn(win.t('Select a region'))
        return
    dialog=Composer(win)
    try:
        dialog.exec()
    finally:
        dialog.timer.stop()
        dialog.cache.clear()
        dialog.deleteLater()
