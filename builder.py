"""No-code analysis designer. All executables are built in. Imported recipes are validated data."""
from copy import deepcopy
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QLineEdit, QCheckBox, QSpinBox,QDoubleSpinBox,QFileDialog,
    QListWidget,QListWidgetItem,QScrollArea,QWidget,QFormLayout,QGridLayout,QSizePolicy,
    QDialog,QTableWidget,QHeaderView,QTableWidgetItem,QVBoxLayout)
from appearance import box,label,pic,rule,button,clear,icon
import analysis_engine as ae
import workspace as ws
import batch
from offline import local_path


def build_analysis(win):
    return Builder(win).widget


class Builder:
    def class_limits(self):
        d=QDialog(self.win)
        d.setWindowTitle(self.t('Class limits'))
        d.resize(475,410)
        col=QVBoxLayout(d)
        col.addWidget(label(self.t('Optional upper bounds for mean channel intensity, from 0 to 255.'),'sub',True))
        table=QTableWidget(0,2)
        table.setHorizontalHeaderLabels([self.t('Upper limit'),self.t('Class name')])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        col.addWidget(table)
        def add(value=255,name=''):
            i=table.rowCount()
            if i>=12:return
            table.insertRow(i)
            table.setCellWidget(i,0,self.spin(0,255,value))
            table.setItem(i,1,QTableWidgetItem(name))
            table.setCurrentCell(i,1)
        for value,name in self.class_rows:add(value,name)
        if not self.class_rows:add()
        def save():
            rows=sorted([[table.cellWidget(i,0).value(),table.item(i,1).text().strip()]
                        for i in range(table.rowCount()) if table.item(i,1).text().strip()])
            try:ae.validate_protocol(dict(ae.defaults(),classes=rows))
            except Exception as e:
                self.win.warn(e)
                return
            self.class_rows=rows
            self.rules.setText(', '.join(f'{a}={b}' for a,b in rows))
            d.accept()
        row,h=box('h',gap=8)
        h.addWidget(button(self.t('Add class'),'plus',add,'outline'))
        h.addWidget(button(self.t('Remove'),None,lambda:table.removeRow(table.currentRow())))
        h.addStretch()
        h.addWidget(button(self.t('Save'),'save',save,'main'))
        col.addWidget(row)
        d.exec()

    def __init__(self,win):
        self.win=win
        t=win.t
        self.t=t
        self.widget,layout=box('v')
        self.widget.controller=self
        top,h=box('h',(27,16,24,16),10)
        h.addWidget(label(t('Analysis builder'),'hero'))
        h.addStretch()
        self.saved=QComboBox()
        self.saved.setMinimumWidth(175)
        self.saved.setMaximumWidth(260)
        self.saved.addItem(t('New protocol'),None)
        for i,p in enumerate(win.doc.get('protocols',[])):
            self.saved.addItem(p['name'],i)
            if p==win.analysis_draft:self.saved.setCurrentIndex(i+1)
        self.saved.activated.connect(self.select)
        h.addWidget(self.saved)
        h.addWidget(button(t('Import'),'upload',self.load,'outline'))
        h.addWidget(button(t('Export'),'export',self.export,'outline'))
        h.addWidget(button(t('Save protocol'),'save',self.store,'main'))
        layout.addWidget(top)
        layout.addWidget(rule())
        middle,row=box('h')
        layout.addWidget(middle,1)
        self.left,side=box('v',(18,19,18,17),9,'shelf')
        self.left.setFixedWidth(217)
        side.addWidget(label(t('Detection method'),'section',True))
        self.buttons={}
        for k,title in ae.MODES.items():
            glyph={'segment':'image','quality':'eye','manual':'observation','spatial':'region','threshold':'stain'}.get(k,k)
            b=button(t(title),glyph,lambda mode=k:self.switch(mode))
            b.setStyleSheet('text-align:left;padding:8px 7px;')
            b.setCheckable(True)
            side.addWidget(b)
            self.buttons[k]=b
        self.left.setFixedWidth(max(217,36+max(b.sizeHint().width() for b in self.buttons.values())))
        side.addStretch()
        def workflows():
            from workflow_ui import show_workflows
            if win.idle():show_workflows(win)
        side.addWidget(button(t('Workflows'),'tools',workflows,'outline'))
        side.addWidget(button(t('Workspace'),'back',lambda:win.page(0)))
        row.addWidget(self.left)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        settings,self.form=box('v',(28,20,28,20),12,'sheet')
        self.scroll.setWidget(settings)
        row.addWidget(self.scroll,5)
        pre,self.pre=box('v',(22,20,22,18),10,'shelf')
        pre.setMinimumWidth(316)
        pre.setMaximumWidth(430)
        row.addWidget(pre,3)
        self.pre.addWidget(label(t('Run preview'),'title'))
        self.scope=QComboBox()
        for code,title in ae.SCOPES.items():self.scope.addItem(t(title),code)
        self.pre.addWidget(self.scope)
        self.filter=QComboBox()
        self.pre.addWidget(self.filter)
        self.summary=label('','tag',True)
        self.pre.addWidget(self.summary)
        self.fields=QListWidget()
        self.fields.setMinimumHeight(78)
        self.fields.setStyleSheet('QListWidget::item{padding:5px 3px;}')
        self.pre.addWidget(self.fields,1)
        self.notice=label('','sub',True)
        self.pre.addWidget(self.notice)
        self.pre.addWidget(rule())
        badge,l=box('h',gap=7)
        l.addWidget(pic('lock',px=16))
        self.device=label('','tag')
        l.addWidget(self.device)
        l.addStretch()
        self.pre.addWidget(badge)
        self.run=button(t('Run analysis'),'play',self.start,'main')
        self.pre.addWidget(self.run)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.filter.currentIndexChanged.connect(self.preview)
        self.mode=None
        self.fill(deepcopy(getattr(win,'analysis_draft',None) or self.preset('segment')))

    def preset(self,mode):
        card=self.win.card
        return ae.defaults(mode,calibrated=bool(card and all(card['info']['mpp'])))

    def select(self,index):
        i=self.saved.itemData(index)
        p=self.win.doc['protocols'][i] if i is not None else self.preset('segment')
        self.fill(deepcopy(p))

    def switch(self,mode):
        if mode==self.mode:return
        try:
            old=self.values()
        except Exception:
            old=self.current
        p=self.preset(mode)
        for k in ('scope','target','label','study'):p[k]=old[k]
        self.fill(p)

    def form_pair(self,one,two):
        w,h=box('h',gap=15)
        for title,ctrl in (one,two):
            holder,col=box('v',gap=5)
            col.addWidget(label(self.t(title),'section',True))
            col.addWidget(ctrl)
            h.addWidget(holder,1)
        self.form.addWidget(w)

    def combo(self,items,chosen):
        ctrl=QComboBox()
        ctrl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for value,text in items.items():ctrl.addItem(self.t(text),value)
        ctrl.setCurrentIndex(max(0,ctrl.findData(chosen)))
        return ctrl

    def spin(self,minimum,maximum,value):
        ctrl=QSpinBox()
        ctrl.setRange(minimum,maximum)
        ctrl.setValue(value)
        return ctrl

    def fill(self,p):
        t=self.t
        clear(self.form)
        self.current=p
        self.mode=mode=p['mode']
        self.win.analysis_draft=deepcopy(p)
        for k,b in self.buttons.items():b.setChecked(k==mode)
        self.name=QLineEdit(p['name'])
        self.name.setMaxLength(120)
        self.target=QLineEdit(p['target'])
        self.target.setMaxLength(100)
        self.target.setPlaceholderText(t('Cells, glands, vessels…'))
        self.form.addWidget(label(t(ae.MODES[mode]),'title'))
        self.form_pair(('Protocol name',self.name),('Target',self.target))
        self.form.addWidget(rule())
        self.measure={}
        self.models={}
        if mode in ('threshold','segment'):
            self.channel=self.combo(ae.CHANNELS,p['channel'])
            self.cut=self.spin(0,255,p['threshold'])
            self.cut.setEnabled(mode=='threshold')
            if mode=='segment':
                self.cut.setSpecialValueText('Otsu')
                self.cut.setValue(0)
            self.form_pair(('Image channel',self.channel),('Threshold',self.cut))
            units={'um2':'µm²','px2':'Original px²'}
            if p['format']==ae.VERSION:
                units['legacy']='Sample pixels (legacy)'
            self.area_unit=self.combo(units,p.get('min_size_unit','legacy'))
            self.area_unit.setObjectName('minimumAreaUnit')
            self.size=QDoubleSpinBox()
            self.size.setObjectName('minimumArea')
            self.size.setMaximum(10000000)
            self.configure_area()
            self.size.setValue(p['min_size'])
            self.form_pair(('Minimum area',self.size),('Area unit',self.area_unit))
            self.size.valueChanged.connect(self.preview)
            self.area_unit.currentIndexChanged.connect(self.configure_area)
            self.area_unit.currentIndexChanged.connect(self.preview)
            self.form.addWidget(label(t('Count at full resolution. Only the overlay is reduced.'),'muted',True))
            self.form.addWidget(label(t('Classification'),'section'))
            self.class_rows=deepcopy(p['classes'])
            self.rules=QLineEdit(', '.join(f'{v}={s}' for v,s in self.class_rows))
            self.rules.setReadOnly(True)
            self.rules.mousePressEvent=lambda e:self.class_limits()
            self.rules.setPlaceholderText(self.t('Class limits'))
            row,h=box('h',gap=7)
            h.addWidget(self.rules,1)
            h.addWidget(button(t('Class limits'),'pencil',self.class_limits,'outline'))
            self.form.addWidget(row)
            self.form.addWidget(label(t('Optional upper bounds for mean channel intensity, from 0 to 255.'),'muted',True))
        elif mode=='model':
            from model_store import list_models
            self.form.addWidget(label(t('Select local models'),'section'))
            try:
                available=list_models()
            except Exception:
                available=[]
            for row in available:
                check=QCheckBox(self.win.short(row['name'],235)+'    ·    '+row['format'])
                check.setChecked(row['id'] in p['models'] or (not p['models'] and row['id']==self.win.model_id))
                check.toggled.connect(self.preview)
                self.models[row['id']]=check
                self.form.addWidget(check)
            self.form.addWidget(button(t('Manage models'),'model',lambda:self.win.page(3),'outline'))
            if set(p['models'])-set(self.models):
                self.form.addWidget(label(t('A saved model is missing. Attach the original weights.'),'tag',True))
        elif mode in ('manual','spatial'):
            names=[]
            for r in self.win.doc['results']:
                if mode=='manual' and r['method']!='observation':continue
                if r.get('engine')=='reference-label/1':continue
                if not ae.point_source(r):continue
                d=r['details']
                name=d.get('feature') or d.get('manifest',{}).get('name') or d.get('protocol',{}).get('name') or r['method']
                if name not in names:names.append(name)
            sources={k:k for k in names}
            if p['source']:sources[p['source']]=p['source']
            if p['reference']:sources[p['reference']]=p['reference']
            self.source=self.combo({'':'Latest points',**sources},p['source'])
            self.reference=self.combo({'':'Same population',**sources},p['reference'])
            self.form_pair(('Point layer',self.source),('Reference layer',self.reference))
            self.form.addWidget(label(t('Use saved points from the same region. Distances use µm if calibrated and pixels otherwise.'),'sub',True))
        elif mode=='quality':
            self.edge=self.spin(128,3072,p['edge'])
            self.form.addWidget(label(t('Sample edge (px)'),'section'))
            self.form.addWidget(self.edge)
            self.form.addWidget(label(t('Review low detail, bright voids, colour outliers, dense areas and empty tiles. Flags require visual confirmation.'),'sub',True))
        elif mode=='stain':
            self.form.addWidget(label(t('For DAB and haematoxylin slides only.'),'sub',True))
        else:
            self.form.addWidget(label(t('Area and dimensions'),'sub',True))
        if mode in ('segment','threshold','spatial','manual'):
            self.form.addWidget(rule())
            self.form.addWidget(label(t('Measurements'),'section'))
            grid=QWidget()
            g=QGridLayout(grid)
            g.setContentsMargins(0,0,0,0)
            for i,k in enumerate(ae.MEASURES):
                if k=='Intensity' and mode in ('manual','spatial'):continue
                cb=QCheckBox(t(k));cb.setChecked(k in p['measure'])
                self.measure[k]=cb
                g.addWidget(cb,i//3,i%3)
            self.form.addWidget(grid)
            self.radius=QDoubleSpinBox()
            self.radius.setDecimals(3)
            self.radius.setRange(.001,1000000)
            self.radius.setValue(p['radius'])
            self.output=self.combo(ae.OUTPUTS,p['output'])
            self.form_pair(('Radius (µm / px)',self.radius),('Output',self.output))
        else:
            opts={k:v for k,v in ae.OUTPUTS.items() if k in ('table','report') or
                  (k=='overlay' and mode!='geometry')}
            self.output=self.combo(opts,p['output'])
            self.form.addWidget(label(t('Output'),'section'))
            self.form.addWidget(self.output)
        self.form.addStretch()
        self.scope.blockSignals(True)
        self.scope.setCurrentIndex(self.scope.findData(p['scope']))
        self.scope.blockSignals(False)
        self.scope_changed()
        self.scroll.verticalScrollBar().setValue(0)

    def scope_changed(self,*args):
        mode=self.scope.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        if mode=='study':
            for d in self.win.doc['studies']:self.filter.addItem(d['name'],d['id'])
        if mode=='class':
            for val in sorted({r.get('label') for c in self.win.doc['slides'] for r in c['regions'] if r.get('label')}):
                self.filter.addItem(val,val)
        self.filter.setCurrentIndex(max(0,self.filter.findData(self.current['study' if mode=='study' else 'label'])))
        self.filter.setVisible(mode in ('study','class'))
        self.filter.blockSignals(False)
        self.preview()

    def basic(self):
        p=deepcopy(self.current)
        p.update(name=self.name.text().strip(),target=self.target.text().strip(),scope=self.scope.currentData(),
                 models=[k for k,v in self.models.items() if v.isChecked()])
        if p['scope']=='class':p['label']=self.filter.currentData() or ''
        if p['scope']=='study':p['study']=self.filter.currentData() or ''
        return p

    def configure_area(self,*_):
        physical=self.area_unit.currentData()=='um2'
        self.size.blockSignals(True)
        self.size.setDecimals(3 if physical else 0)
        self.size.setMinimum(.001 if physical else 1)
        self.size.blockSignals(False)

    def area_settings(self,p):
        unit=self.area_unit.currentData()
        value=self.size.value()
        p['min_size']=int(value) if value.is_integer() else value
        if unit=='legacy':
            return
        if p['format']==ae.VERSION:
            p['edge']=1024
        p.update(format=ae.OBJECT_VERSION,min_size_unit=unit)

    def values(self):
        p=self.basic()
        p['output']=self.output.currentData()
        if self.measure:
            p.update(measure=[k for k,v in self.measure.items() if v.isChecked()],radius=self.radius.value())
        if self.mode=='quality':p['edge']=self.edge.value()
        if self.mode in ae.OBJECT_MODES:
            self.area_settings(p)
            if self.mode=='threshold':p['threshold']=self.cut.value()
            p.update(classes=deepcopy(self.class_rows),channel=self.channel.currentData())
        if self.mode in ('manual','spatial'):
            p.update(source=self.source.currentData(),reference=self.reference.currentData())
        return ae.validate_protocol(p)

    def preview(self,*args):
        win=self.win
        p=self.basic()
        rows=ae.regions(win.doc,win.card,win.region,p)
        from model_store import device_for
        devices={device_for(key).upper() for key in p['models']} or {'CPU'}
        self.device.setText(win.t('Offline')+'    ·    '+' / '.join(sorted(devices))+'    ·    $0')
        self.fields.clear()
        for c,r in rows[:120]:
            item=QListWidgetItem(icon('region'),win.short(c['name']+'   /   '+r['name'],235))
            item.setToolTip(c['name']+'   /   '+r['name'])
            self.fields.addItem(item)
        n=len(rows)*(len(p['models']) if self.mode=='model' else 1)
        self.summary.setText(f"{len(rows)}  {win.t('Regions')}    ·    {n}  {win.t('Runs')}")
        note={'quality':'Overview screening. Verify at native zoom.',
              'stain':'Maximum 4 MP per field.',
              'model':'Preview limits apply per model. Missing inputs are recorded as errors.'}.get(self.mode,'Nothing is uploaded.')
        if not rows:note='Choose a region or draw a new one.'
        elif n>512:note='Split this run into batches of up to 512 fields and models.'
        elif self.mode=='model' and not n:note='Select local models'
        enabled=0<n<=512 and win.job is None
        text=self.t(note)
        if self.mode in ae.OBJECT_MODES and 0<n<=512:
            self.area_settings(p)
            try:
                plans=[ae.object_plan(c,r,p) for c,r in rows]
                limits=[plan[0] for plan in plans]
                count=str(min(limits)) if min(limits)==max(limits) else f'{min(limits)}–{max(limits)}'
                text=(f"{self.t('Full resolution')}   ·   {self.t('Tiles')}   {sum(v[2] for v in plans)}"
                      +f"\n{self.t('Minimum area')}   {count} px²")
            except ValueError as exc:
                enabled=False
                text=self.t(str(exc))
        self.notice.setText(text)
        self.run.setEnabled(enabled)

    def start(self):
        try:
            p=self.values()
            tasks=ae.prepare(self.win.doc,self.win.card,self.win.region,p)
            self.win.analysis_draft=p
            batch.start(self.win,p,tasks)
        except Exception as exc:self.win.warn(exc)

    def store(self):
        try:
            p=self.values()
            items=self.win.doc.setdefault('protocols',[])
            prior=next((v for v in items if v['name']==p['name']),None)
            if prior==p:return
            if prior:
                if not self.win.confirm('Replace saved protocol?'):return
                items[items.index(prior)]=p
            else:
                items.append(p)
            self.win.analysis_draft=p
            self.win.mark()
            self.win.page(5)
            self.win.notify(self.t('Saved'))
        except Exception as exc:self.win.warn(exc)

    def export(self):
        try:
            p=self.values()
            path,_=QFileDialog.getSaveFileName(self.win,self.t('Export'),'analysis.protocol.json','JSON (*.json)')
            if path:
                if local_path(path).suffix.lower()!='.json':raise ValueError('Use .json')
                self.win.safe_export(path,ws.encode(p))
        except Exception as exc:self.win.warn(exc)

    def load(self):
        try:
            path,_=QFileDialog.getOpenFileName(self.win,self.t('Import'),'','JSON (*.json)')
            if not path:return
            f=local_path(path)
            if f.stat().st_size>65536:raise ValueError('Protocol exceeds 64 KiB.')
            p=ae.validate_protocol(json.loads(f.read_bytes()))
            self.fill(p)
        except Exception as exc:self.win.warn(exc)
