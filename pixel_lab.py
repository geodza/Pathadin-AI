"""Opt-in mask selection, visual verification and local ONNX training."""
from PySide6.QtCore import Qt,QEvent
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QDoubleSpinBox,QVBoxLayout,QHeaderView
from appearance import box,button,label,rule
from review_queue import grid,fill
from slide_canvas import SlideCanvas
from analysis_engine import decode_layer
import workspace as ws


def examples(doc):
    for item in reversed(doc['results']):
        if item.get('engine')!='mask-review/1' or not item['details'].get('binary_mask'):
            continue
        card=ws.by_id(doc['slides'],item['slide_id'])
        region=ws.by_id(card['regions'],item['region_id'])
        yield card,region,item


class Training(QDialog):
    def __init__(self,win,rows):
        super().__init__(win)
        self.win,self.t,self.rows=win,win.t,rows
        self.slide=self.card=self.output=None
        t=self.t
        self.setWindowTitle(t('Train from masks'))
        self.resize(min(1200,win.width()-42),min(750,win.height()-38))
        layout=QVBoxLayout(self)
        layout.setContentsMargins(21,19,21,17)
        layout.setSpacing(12)
        top,h=box('h',gap=10)
        h.addWidget(label(t('Train from masks'),'hero'))
        h.addStretch()
        h.addWidget(label('ONNX    ·    RGB    ·    CPU    ·    '+t('Offline'),'tag'))
        layout.addWidget(top)
        layout.addWidget(label(t('Choose one reviewed mask per field. Keep test cases separate.'),'sub',True))
        controls,h=box('h',(12,12,12,12),11,'well')
        self.name=QLineEdit()
        self.name.setMaxLength(80)
        self.bg=QLineEdit(t('Background'))
        self.fg=QLineEdit(t('Foreground'))
        for line in (self.bg,self.fg):
            line.setMaxLength(64)
        self.mpp=QDoubleSpinBox()
        self.mpp.setDecimals(5)
        self.mpp.setRange(.01,25)
        self.mpp.setSingleStep(.05)
        self.mpp.setSuffix(' µm/px')
        active=next((i for i,(_,_,r) in enumerate(rows) if r is win.result),0)
        card,region,r=rows[active]
        self.mpp.setValue(max(card['info']['mpp']) if all(card['info']['mpp']) else .5)
        if r['details'].get('class_name'):
            self.fg.setText(r['details']['class_name'])
        for key,widget,width in [('Model name',self.name,4),('Background',self.bg,3),
                                 ('Foreground',self.fg,3),('Pixel size',self.mpp,2)]:
            holder,v=box('v',gap=4)
            v.addWidget(label(t(key),'tag'))
            widget.setAccessibleName(t(key))
            v.addWidget(widget)
            h.addWidget(holder,width)
        layout.addWidget(controls)
        stage,split=box('h',gap=15)
        self.table=grid([t(k) for k in ('Case','Slide','Region','Foreground','Time')])
        fill(self.table,[[c['case'] or '—',c['name'],area['name'],item['details'].get('class_name') or '—',
                         item['time'][:16].replace('T',' ')] for c,area,item in rows],active)
        for i,(_,_,item) in enumerate(rows):
            cell=self.table.item(i,0)
            if all(rows[i][0]['info']['mpp']):
                cell.setFlags(cell.flags()|Qt.ItemIsUserCheckable)
                cell.setCheckState(Qt.Unchecked)
            else:
                cell.setFlags(cell.flags() & ~Qt.ItemIsUserCheckable)
                cell.setToolTip(t('Uncalibrated'))
            self.table.item(i,4).setToolTip(item['time']+'   ·   '+item['id'])
        split.addWidget(self.table,5)
        frame,col=box('v',gap=9)
        self.canvas=SlideCanvas()
        col.addWidget(self.canvas,1)
        self.status=label('','sub',True)
        col.addWidget(self.status)
        split.addWidget(frame,4)
        layout.addWidget(stage,1)
        layout.addWidget(rule())
        footer,h=box('h',gap=10)
        self.count=label('','section',True)
        h.addWidget(self.count,1)
        h.addWidget(button(t('Cancel'),None,self.reject))
        self.start=button(t('Train model'),'model',self.train,'main')
        h.addWidget(self.start)
        layout.addWidget(footer)
        self.table.currentCellChanged.connect(self.inspect)
        self.table.itemChanged.connect(self.refresh)
        self.canvas.error.connect(self.status.setText)
        for line in (self.name,self.fg,self.bg):line.textChanged.connect(self.refresh)
        self.refresh()

    def selected(self):
        return [v for i,v in enumerate(self.rows) if self.table.item(i,0).checkState()==Qt.Checked]

    def refresh(self,*_):
        selection=self.selected()
        self.count.setText(self.t('Reviewed masks')+f'    {len(selection)} / 64')
        self.start.setEnabled(bool(1<=len(selection)<=64 and self.name.text().strip() and self.bg.text().strip()
                                   and self.fg.text().strip()))

    def release(self):
        self.canvas.set_slide(None)
        ws.release(self.slide)
        self.card=self.slide=None

    def showEvent(self,event):
        super().showEvent(event)
        self.inspect()

    def inspect(self,*_):
        c,r,record=self.rows[self.table.currentRow()]
        try:
            ws.check_source(c)
            if c is not self.card:
                self.release()
                self.slide=ws.open_registered(c)
                self.canvas.set_slide(self.slide)
                self.card=c
            d=record['details']
            image=decode_layer(d['mask_png'])
            q=QImage(image.tobytes(),image.width,image.height,image.width*4,QImage.Format_RGBA8888).copy()
            self.canvas.set_regions([r],r['id'])
            self.canvas.set_overlay(q,r['rect'])
            self.canvas.focus_rect(r['rect'],.78)
            sx,sy=c['info']['mpp']
            scale=f'{sx:g} × {sy:g} µm/px' if sx and sy else self.t('Uncalibrated')
            self.status.setText(f"{image.width} × {image.height}    ·    {d['area_fraction']:.2%}    ·    "+scale)
        except Exception as exc:
            self.release()
            self.status.setText(str(exc))

    def train(self):
        import pixel_training
        from model_lab import _work
        from label_sets import append
        args=(self.name.text().strip(),[self.bg.text().strip(),self.fg.text().strip()],
              self.mpp.value(),self.selected())
        outcome=_work(self.win,lambda:pixel_training.train(*args))
        if outcome:
            self.output,summary=outcome
            event=dict(id=ws.uid(),time=ws.now(),model=self.output['id'],summary=summary,
                       inputs=sorted(item['id'] for _,_,item in args[-1]))
            try:
                append(self.win.doc,mask_training=[event])
                self.win.mark()
            except Exception as exc:
                self.win.warn('Model saved. Could not record training history. '+str(exc))
            self.accept()


def show_training(win):
    rows=list(examples(win.doc))
    if not rows:return win.warn('First save a guided mask or a brush correction.')
    d=Training(win,rows)
    try:
        d.exec()
        return d.output
    finally:
        d.release()
        d.deleteLater()
        QApplication.sendPostedEvents(d,QEvent.DeferredDelete)
