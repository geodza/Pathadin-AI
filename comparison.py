"""Side-by-side slide review with optional landmark registration in level-zero pixels."""
from dataclasses import dataclass
import math
from PySide6.QtCore import Qt, QPointF, QTimer
from PySide6.QtGui import QPen, QColor, QTransform
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QMessageBox,
                               QSlider, QVBoxLayout, QWidget)

import workspace as ws
from annotations import translator, geometry, rings_of
from appearance import box, label, button, rule
from slide_canvas import SlideCanvas

TEXT = """
Compare slides|Võrdle preparaate|Сравнить слайды|სლაიდების შედარება|Objektträger vergleichen|Comparer les lames|Comparar láminas|Confronta vetrini
Add a second slide.|Lisa teine preparaat.|Добавьте второй слайд.|დაამატეთ მეორე სლაიდი.|Zweiten Objektträger hinzufügen.|Ajoutez une deuxième lame.|Añada otra lámina.|Aggiungi un secondo vetrino.
Link views|Seo vaated|Связать виды|ხედების დაკავშირება|Ansichten koppeln|Lier les vues|Vincular vistas|Collega viste
Landmarks|Orientiirid|Ориентиры|ორიენტირები|Landmarken|Repères|Referencias|Riferimenti
Reset|Lähtesta|Сбросить|განულება|Zurücksetzen|Réinitialiser|Restablecer|Reimposta
Overlay|Ülekate|Наложение|გადაფარვა|Überlagerung|Superposition|Superposición|Sovrapposizione
Relative views only. Align A and B before copying regions.|Suhtelised vaated. Enne kopeerimist joonda A ja B.|Относительные виды. Перед копированием совместите A и B.|ფარდობითი ხედები. კოპირებამდე გაასწორეთ A და B.|Relative Ansichten. Vor dem Kopieren A und B ausrichten.|Vues relatives. Alignez A et B avant de copier.|Vistas relativas. Alinee A y B antes de copiar.|Viste relative. Allinea A e B prima di copiare.
Mark the same location on each slide. Pair 3 checks the alignment.|Märgi mõlemal sama koht. Paar 3 kontrollib joondust.|Отметьте одну точку на обоих слайдах. Пара 3 проверяет совмещение.|მონიშნეთ ერთი და იგივე ადგილი. მე-3 წყვილი ამოწმებს გასწორებას.|Gleiche Stelle markieren. Paar 3 prüft die Ausrichtung.|Marquez le même point sur chaque lame. La paire 3 vérifie l’alignement.|Marque el mismo punto. El par 3 verifica la alineación.|Segna lo stesso punto. La coppia 3 verifica l’allineamento.
Check error|Kontrollviga|Погрешность|ცდომილება|Prüffehler|Écart de contrôle|Error de control|Errore di controllo
Alignment failed. Reset landmarks.|Joondamine nurjus. Lähtesta orientiirid.|Ошибка совмещения. Сбросьте ориентиры.|გასწორება ვერ მოხერხდა. განაახლეთ ორიენტირები.|Ausrichtung fehlgeschlagen. Landmarken zurücksetzen.|Échec de l’alignement. Réinitialisez les repères.|Falló la alineación. Restablezca las referencias.|Allineamento fallito. Ripristina i riferimenti.
I checked the alignment|Kontrollisin joondust|Совмещение проверено|გასწორება შევამოწმე|Ausrichtung überprüft|Alignement vérifié|Verifiqué la alineación|Allineamento verificato
Copy region|Kopeeri piirkond|Копировать область|არის კოპირება|Region kopieren|Copier la région|Copiar región|Copia regione
Copy this region from A to B?|Kopeerida piirkond A-st B-sse?|Копировать область с A на B?|გადავიტანოთ არე A-დან B-ზე?|Diese Region von A nach B kopieren?|Copier cette région de A vers B ?|¿Copiar esta región de A a B?|Copiare la regione da A a B?
Review the copied region on B.|Kontrolli kopeeritud piirkonda vaates B.|Проверьте скопированную область на B.|შეამოწმეთ კოპირებული არე B-ზე.|Kopierte Region auf B prüfen.|Vérifiez la région copiée sur B.|Revise la región copiada en B.|Verifica la regione copiata in B.
"""


@dataclass(frozen=True)
class Alignment:
    factor: complex
    offset: complex
    error: float
    limit: float

    @property
    def passed(self):
        return self.error<=self.limit

    def map(self, p, reverse=False):
        z=complex(*p)
        z=(z-self.offset)/self.factor if reverse else self.factor*z+self.offset
        return [z.real,z.imag]


def align(a,b):
    """Fit on two point pairs and assess a third held-out pair."""
    x,y,z=map(lambda p: complex(*p),a)
    u,v,w=map(lambda p: complex(*p),b)
    if min(abs(y-x),abs(v-u),abs(x-z),abs(y-z),abs(u-w),abs(v-w))<5:
        raise ValueError('Alignment failed. Reset landmarks.')
    factor=(v-u)/(y-x)
    if not .01<=abs(factor)<=100:
        raise ValueError('Alignment failed. Reset landmarks.')
    offset=u-factor*x
    # Guard against gross misregistration only. Operator confirmation is separate.
    return Alignment(factor,offset,abs(z*factor+offset-w),max(3.,.03*abs(v-u)))


def projected(region, fit, dimensions):
    if not fit.passed:
        raise ValueError('Alignment failed. Reset landmarks.')
    rings=[[[round(v) for v in fit.map(p)] for p in ring] for ring in rings_of(region)]
    return dict(**geometry(rings,dimensions),label=region.get('label',''),
                color=region.get('color','#09685b'))


class Pane(SlideCanvas):
    def __init__(self, owner, index):
        super().__init__()
        self.owner=owner
        self.index=index
        self.landmarks=[]
        self.loaded=False
        self.imageLoaded.connect(self.ready)
        self.error.connect(self.failed)
        self.pointClicked.connect(lambda x,y:owner.capture(index,x,y))
        self.zoomChanged.connect(self.moved)

    def moved(self, _):
        self.loaded=False
        self.owner.changed(self.index)

    def ready(self):
        self.loaded=True
        self.owner.views[0].update()
        self.owner.buttons()

    def failed(self, reason):
        self.loaded=False
        self.owner.status.setText(reason)
        self.owner.buttons()

    def _paint_overlay(self,p):
        d=self.owner
        if not self.index and d.fit and d.mix.value() and self.loaded:
            other=d.views[1]
            if other.loaded and other._frame:
                # Map the actual decoded rectangle on B back to screen pixels on A.
                # Blank corners remain unblended when the rotated viewport ends.
                tl=d.fit.map(other._box.topLeft().toTuple(),True)
                origin=(QPointF(*tl)-self._center)*self._zoom+self._midpoint()
                s=self._zoom/d.fit.factor
                p.save()
                p.setOpacity(d.mix.value()/100)
                p.setWorldTransform(QTransform(s.real,s.imag,-s.imag,s.real,origin.x(),origin.y()))
                area=other._box.translated(-other._box.topLeft())
                p.drawImage(area,other._frame)
                p.restore()
        p.save()
        for i,pt in enumerate(self.landmarks):
            at=(QPointF(*pt)-self._center)*self._zoom+self._midpoint()
            p.setBrush(QColor('#9c3943' if i==2 else '#105f55'))
            p.setPen(QPen(Qt.white,2))
            p.drawEllipse(at,5,5)
            p.drawEllipse(at+QPointF(15,-13),11,11)
            p.drawText(int(at.x()+4),int(at.y()-24),22,22,Qt.AlignCenter,str(i+1))
        p.restore()


class Compare(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.win=win
        self.t=t=translator(win,TEXT)
        self.cards=[win.card]+[c for c in win.doc['slides'] if c['id']!=win.card['id']]
        self.views,self.panels,self.pickers,self.current=[],[],[],[]
        self.syncing=True
        self.initialized=False
        self.fit=None
        self.setWindowTitle(t('Compare slides'))
        avail=win.screen().availableGeometry()
        self.resize(min(avail.width()-54,1360),min(avail.height()-80,850))
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        bar,row=box('h',(13,9,13,9),9,'shelf')
        row.addWidget(label(t('Compare slides'),'title'))
        row.addStretch()
        self.layout_count=QComboBox()
        self.layout_count.addItem('1 × 2')
        if len(self.cards)>=4:
            self.layout_count.addItem('2 × 2')
        self.layout_count.currentIndexChanged.connect(self.arrange)
        row.addWidget(self.layout_count)
        self.link=QCheckBox(t('Link views'))
        self.link.setChecked(True)
        self.link.toggled.connect(self.linking)
        row.addWidget(self.link)
        row.addWidget(button(t('Fit'),'fit',self.fit_all))
        row.addWidget(rule(True))
        row.addWidget(button(t('Close'),fn=self.accept,role='outline'))
        outer.addWidget(bar)
        host=QWidget()
        self.grid=QGridLayout(host)
        self.grid.setContentsMargins(0,0,0,0)
        self.grid.setSpacing(3)
        outer.addWidget(host,1)
        for i in range(4 if len(self.cards)>=4 else 2):
            pane=Pane(self,i)
            panel,col=box()
            top,row=box('h',(9,6,9,6),4)
            row.addWidget(label('ABCD'[i],'badge'))
            combo=QComboBox()
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
            combo.addItems([c['name'] for c in self.cards])
            combo.setCurrentIndex(i)
            combo.setEnabled(i!=0)
            if i==1:
                combo.model().item(0).setEnabled(False)
            combo.currentIndexChanged.connect(lambda n,index=i:self.switch(index,n))
            row.addWidget(combo,1)
            row.addWidget(button(glyph='minus',fn=lambda p=pane:p.zoom_by(.8),role='small'))
            zoom=label('','tag')
            zoom.setMinimumWidth(44)
            pane.zoomChanged.connect(lambda n,w=zoom:w.setText(f'{n:.1f}%' if n<10 else f'{n:.0f}%'))
            row.addWidget(zoom)
            row.addWidget(button(glyph='plus',fn=lambda p=pane:p.zoom_by(1.25),role='small'))
            col.addWidget(top)
            col.addWidget(pane,1)
            self.grid.addWidget(panel,i//2,i%2)
            self.views.append(pane)
            self.panels.append(panel)
            self.pickers.append(combo)
            self.current.append(None)

        tools,row=box('h',(10,8,10,5),9,'sheet')
        self.mark=button(t('Landmarks')+' A/B','region',self.begin,'outline')
        self.reset=button(t('Reset'),fn=self.clear_fit)
        row.addWidget(self.mark)
        row.addWidget(self.reset)
        self.status=label('','sub',True)
        row.addWidget(self.status,1)
        row.addWidget(label(t('Overlay'),'tag'))
        self.mix=QSlider(Qt.Horizontal)
        self.mix.setFixedWidth(105)
        self.mix.setRange(0,100)
        self.mix.valueChanged.connect(lambda _:self.views[0].update())
        row.addWidget(self.mix)
        outer.addWidget(tools)
        foot,row=box('h',(14,4,14,10),10)
        self.checked=QCheckBox(t('I checked the alignment'))
        self.checked.toggled.connect(self.buttons)
        row.addWidget(self.checked)
        row.addStretch()
        row.addWidget(label('A  ·  '+t('Region'),'tag'))
        self.roi=QComboBox()
        self.roi.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.roi.setMinimumContentsLength(12)
        for r in win.card['regions']:
            self.roi.addItem(r['name'],r['id'])
        if win.region:
            self.roi.setCurrentIndex(self.roi.findData(win.region['id']))
        self.roi.currentIndexChanged.connect(self.focus)
        row.addWidget(self.roi,1)
        self.copy=button(t('Copy region')+'  A → B',fn=self.transfer,role='main')
        row.addWidget(self.copy)
        outer.addWidget(foot)
        self.arrange()
        self.syncing=False

    def count(self):
        return 2 if not self.layout_count.currentIndex() else 4

    def arrange(self):
        for i,panel in enumerate(self.panels):
            panel.setVisible(i<self.count())
            if i>=self.count():
                self.drop(i)
            elif self.initialized and not self.current[i]:
                self.switch(i,self.pickers[i].currentIndex())
        self.clear_fit()

    def showEvent(self,event):
        super().showEvent(event)
        if not self.initialized:
            self.initialized=True
            QTimer.singleShot(0,self.start)

    def start(self):
        if not self.isVisible():
            return
        self.syncing=True
        for i in range(self.count()):
            self.switch(i,self.pickers[i].currentIndex())
        self.syncing=False
        if self.win.canvas.viewpoint():
            self.views[0].restore_view(self.win.canvas.viewpoint())
        elif self.win.region:
            self.focus()
        self.changed(0)

    def drop(self,i):
        pane=self.views[i]
        slide=pane._slide
        pane.set_slide(None)
        pane.loaded=False
        if slide:
            ws.release(slide)
        self.current[i]=None

    def switch(self,i,n):
        if n<0:
            return
        self.drop(i)
        if i<2:
            self.clear_fit()
        card=self.cards[n]
        try:
            slide=ws.open_registered(card)
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.current[i]=card
        self.views[i].set_slide(slide)
        self.views[i].set_regions(card['regions'])
        self.changed(0)

    def linking(self,on):
        if on:
            self.changed(0)
        else:
            self.mix.setValue(0)
            self.checked.setChecked(False)
        self.buttons()

    def fit_all(self):
        self.syncing=True
        for view in self.views[:self.count()]:
            view.fit()
        self.syncing=False
        if self.fit:
            self.changed(0)

    def focus(self):
        region=self.source()
        if region:
            self.views[0].set_regions(self.cards[0]['regions'],region['id'])
            self.views[0].focus_rect(region['rect'])

    def source(self):
        return ws.by_id(self.cards[0]['regions'],self.roi.currentData())

    def changed(self,index):
        base=self.views[index]
        self.buttons()
        if self.syncing or not self.link.isChecked() or not base._slide:
            return
        self.syncing=True
        try:
            w,h=base._slide.dimensions
            x,y=base._center.toTuple()
            for i,peer in enumerate(self.views[:self.count()]):
                if index==i or not peer._slide:
                    continue
                W,H=peer._slide.dimensions
                if self.fit and max(i,index)<2:
                    coords=self.fit.map([x,y],index==1)
                    zoom=base._zoom*abs(self.fit.factor)**(1 if index==1 else -1)
                    peer.restore_view([*coords,zoom])
                elif base.viewpoint() is None:
                    peer.fit()
                else:
                    peer.restore_view([x*W/w,y*H/h,base._zoom*max(w,h)/max(W,H)])
            self.views[0].update()
        finally:
            self.syncing=False

    def clear_fit(self):
        self.collecting=False
        self.fit=None
        for v in self.views[:2]:
            v.landmarks=[]
            v.update()
        self.checked.setChecked(False)
        self.mix.setValue(0)
        self.status.setText(self.t('Relative views only. Align A and B before copying regions.'))
        self.buttons()

    def buttons(self):
        a,b=self.views[:2]
        ready=a.loaded and b.loaded and self.current[0]!=self.current[1]
        self.mark.setEnabled(ready and not self.collecting)
        self.mix.setEnabled(bool(self.fit and self.link.isChecked()))
        valid=bool(ready and self.fit and self.fit.passed and self.link.isChecked())
        self.checked.setEnabled(valid)
        self.copy.setEnabled(valid and self.checked.isChecked() and bool(self.source()))

    def begin(self):
        self.clear_fit()
        self.link.setChecked(False)
        self.collecting=True
        self.prompt()
        self.buttons()

    def prompt(self):
        a,b=self.views[:2]
        step='A' if len(a.landmarks)==len(b.landmarks) else 'B'
        self.status.setText(f'{step}{1+len(b.landmarks)}  ·  '+self.t(
            'Mark the same location on each slide. Pair 3 checks the alignment.'))

    def capture(self,index,x,y):
        if not self.collecting or index>=2:
            return
        a,b=self.views[:2]
        view=self.views[index]
        if index!=len(a.landmarks)-len(b.landmarks) or not view.loaded:
            return
        w,h=view._slide.dimensions
        if not (0<=x<w and 0<=y<h):
            return
        view.landmarks.append([x,y])
        view.update()
        if len(b.landmarks)<3:
            self.prompt()
            return
        self.collecting=False
        try:
            result=align(a.landmarks,b.landmarks)
            text=f"{self.t('Check error')}  {result.error:.2f} / {result.limit:.2f} px"
            if result.passed:
                self.fit=result
                self.link.setChecked(True)
                self.changed(0)
                self.mix.setValue(45)
            else:
                text+='  ·  '+self.t('Alignment failed. Reset landmarks.')
            self.status.setText(text)
        except ValueError as exc:
            self.status.setText(self.t(str(exc)))
        self.buttons()

    def transfer(self):
        if not self.copy.isEnabled():
            return
        source=self.source()
        a,b=self.current[:2]
        try:
            data=projected(source,self.fit,b['info']['dimensions'])
            if QMessageBox.question(self,self.t('Copy region'),self.t('Copy this region from A to B?'),
                                    QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)!=QMessageBox.Yes:
                return
            ws.check_source(a)
            ws.check_source(b)
            item=ws.add_region(b,data['rect'],source['name'])
            item.update(data,registration=dict(method='similarity-2+1',source_slide_id=a['id'],
                source_region_id=source['id'],source_stamp=a['stamp'],target_stamp=b['stamp'],
                landmarks=[p.landmarks[:] for p in self.views[:2]],error_px=self.fit.error,
                limit_px=self.fit.limit,confirmed_at=ws.now()))
            self.checked.setChecked(False)
            self.views[1].set_regions(b['regions'],item['id'])
            self.views[1].focus_rect(item['rect'])
            self.status.setText(self.t('Review the copied region on B.'))
            self.win.mark()
            self.win.redraw()
        except Exception as exc:
            self.win.warn(self.t(str(exc)))


def show_compare(win):
    if not win.card or len(win.doc['slides'])<2:
        win.warn(translator(win,TEXT)('Add a second slide.'))
        return
    dialog=Compare(win)
    try:
        dialog.exec()
    finally:
        dialog.syncing=True
        for i in range(len(dialog.views)):
            dialog.drop(i)
        dialog.deleteLater()
