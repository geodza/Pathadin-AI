"""Build an ordered workflow from copies of saved protocols or built-in presets."""
from copy import deepcopy
import json
from PySide6.QtCore import Qt,QEvent
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QVBoxLayout,QFileDialog,QListWidget,QListWidgetItem
from appearance import box,button,label,rule,icon
from review_queue import combo,grid,fill
from offline import local_path
import analysis_engine as ae
import workflows as flow
import batch


class Designer(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.win,self.t,self.pending=win,win.t,None
        t=self.t
        self.setWindowTitle(t('Workflows'))
        self.resize(min(1120,win.width()-42),min(740,win.height()-38))
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,16)
        layout.setSpacing(11)
        row,h=box('h',gap=10)
        h.addWidget(label(t('Workflows'),'hero'))
        self.saved=combo()
        h.addWidget(self.saved,1)
        h.addWidget(button(t('Import'),'upload',self.load,'outline'))
        h.addWidget(button(t('Export'),'export',self.export,'outline'))
        h.addWidget(button(t('Save'),'save',self.store,'outline'))
        layout.addWidget(row)
        layout.addWidget(rule())
        self.name=QLineEdit()
        self.name.setMaxLength(200)
        self.name.setPlaceholderText(t('Protocol name'))
        self.scope,self.filter=combo(),combo()
        for key,text in ae.SCOPES.items():
            self.scope.addItem(t(text),key)
        row,h=box('h',gap=9)
        h.addWidget(self.name,4)
        h.addWidget(self.scope,3)
        h.addWidget(self.filter,2)
        layout.addWidget(row)
        body,split=box('h',gap=20)
        layout.addWidget(body,1)
        left,col=box('v',(14,14,14,14),9,'well')
        split.addWidget(left,3)
        col.addWidget(label(t('Add step'),'title',True))
        col.addWidget(label(t('Use saved protocols or the presets below.'),'sub',True))
        self.presets=QListWidget()
        self.presets.setObjectName('regions')
        self.presets.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        def add(text,p):
            if p['mode']=='manual':return
            item=QListWidgetItem(icon('model' if p['mode']=='model' else 'analysis'),text)
            item.setData(Qt.UserRole,p)
            item.setToolTip(text)
            self.presets.addItem(item)
        for p in win.doc.get('protocols',[]):
            if p['mode']=='model' and len(p['models'])!=1:continue
            add(p['name'],p)
        for mode in ('quality','segment','threshold','spatial','geometry','stain'):
            add(t(ae.MODES[mode]),ae.defaults(mode,calibrated=bool(win.card and all(win.card['info']['mpp']))))
        try:
            from model_store import list_models
            for m in list_models():
                add(m['name']+' · '+m['id'][:7],dict(ae.defaults('model'),name=m['name'],models=[m['id']]))
        except Exception as exc:
            self.win.notify(str(exc))
        self.presets.setCurrentRow(0)
        self.presets.itemActivated.connect(self.add)
        col.addWidget(self.presets,1)
        self.point,self.reference=combo(),combo()
        self.source_label=label(t('Point layer'),'tag')
        self.ref_label=label(t('Reference layer'),'tag')
        for widget in (self.source_label,self.point,self.ref_label,self.reference):
            col.addWidget(widget)
        col.addWidget(button(t('Add step'),'plus',self.add,'outline'))
        right,col=box('v',gap=9)
        split.addWidget(right,6)
        col.addWidget(label(t('Select two to eight steps. Each region uses the same steps.'),'section',True))
        self.table=grid([t('Step'),t('Protocol name'),t('Method'),t('Source')])
        self.table.cellActivated.connect(self.details)
        col.addWidget(self.table,3)
        row,h=box('h',gap=6)
        h.addWidget(button('↑',None,lambda:self.move(-1),'outline'))
        h.addWidget(button('↓',None,lambda:self.move(1),'outline'))
        h.addWidget(button(t('Details'),'info',self.details))
        h.addStretch()
        h.addWidget(button(t('Remove'),'minus',self.remove))
        col.addWidget(row)
        col.addWidget(rule())
        self.summary=label('','value',True)
        col.addWidget(self.summary)
        self.fields=QListWidget()
        col.addWidget(self.fields,2)
        row,h=box('h',gap=10)
        h.addWidget(label(t('Offline')+'   ·   $0    ·    PDF','tag'))
        h.addStretch()
        h.addWidget(button(t('Cancel'),None,self.reject))
        self.start=button(t('Run analysis'),'play',self.run,'main')
        h.addWidget(self.start)
        layout.addWidget(row)
        self.presets.currentRowChanged.connect(self.inputs)
        self.scope.currentIndexChanged.connect(lambda _:self.filter_options())
        self.filter.currentIndexChanged.connect(self.preview)
        self.saved.activated.connect(self.select)
        self.name.textChanged.connect(self.preview)
        self.populate()
        self.select()

    def populate(self,selected=0):
        self.saved.clear()
        self.saved.addItem(self.t('New workflow'))
        for p in self.win.doc.get('workflows',[]):self.saved.addItem(p['name'])
        self.saved.setCurrentIndex(selected)

    def select(self,*_):
        i=self.saved.currentIndex()
        if i>0:
            self.restore(self.win.doc['workflows'][i-1])
        else:
            self.restore(dict(steps=[],name='',scope='selection',label='',study=''))

    def restore(self,plan):
        self.steps=deepcopy(plan['steps'])
        self.name.setText(plan['name'])
        self.scope.setCurrentIndex(self.scope.findData(plan['scope']))
        self.filter_options()
        if plan['scope'] in ('class','study'):
            key=plan['study'] if plan['scope']=='study' else plan['label']
            self.filter.setCurrentIndex(self.filter.findData(key))
        self.refresh()

    def filter_options(self):
        scope=self.scope.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        if scope=='class':
            for key in sorted({r['label'] for c in self.win.doc['slides'] for r in c['regions'] if r.get('label')}):
                self.filter.addItem(key,key)
        elif scope=='study':
            for study in self.win.doc['studies']:
                self.filter.addItem(study['name'],study['id'])
        self.filter.setVisible(scope in ('study','class'))
        self.filter.blockSignals(False)
        self.preview()

    def fields_spec(self):
        scope=self.scope.currentData()
        key=self.filter.currentData() or ''
        return dict(scope=scope,label=key if scope=='class' else '',study=key if scope=='study' else '')

    def preview(self,*_):
        rows=ae.regions(self.win.doc,self.win.card,self.win.region,self.fields_spec())
        self.fields.clear()
        for c,r in rows[:120]:
            self.fields.addItem('    ·    '.join(filter(None,[c['case'],c['name'],r['name']])))
        n=len(rows)*len(self.steps)
        text=f"{self.t('Run preview')}     ·     {len(rows)} {self.t('Regions')}     ·     {n} / 512"
        ready=bool(self.name.text().strip() and len(self.steps)>=2 and 0<n<=512)
        if ready:
            try:
                for p in self.steps:
                    if p['mode'] in ae.OBJECT_MODES:
                        for c,r in rows:
                            ae.object_plan(c,r,p)
            except ValueError as exc:
                text=p['name']+'   ·   '+self.t(str(exc))
                ready=False
        self.summary.setText(text)
        self.start.setEnabled(ready)

    def inputs(self,*_):
        active=self.presets.currentItem().data(Qt.UserRole)['mode']=='spatial'
        for widget in (self.point,self.reference,self.source_label,self.ref_label):widget.setVisible(active)
        self.point.clear()
        self.reference.clear()
        self.reference.addItem(self.t('Same population'),None)
        for i,p in enumerate(self.steps,1):
            if p['mode'] in flow.POINT_MODES:
                for picker in self.point,self.reference:picker.addItem(f"{i}   ·   {p['name']}",i)

    def refresh(self,i=0):
        fill(self.table,[[idx,p['name'],self.t(ae.MODES[p['mode']]),' × '.join(
             s for s in (p['source'],p['reference']) if s) or '—'] for idx,p in enumerate(self.steps,1)],max(0,i))
        self.inputs()
        self.preview()

    def add(self,*_):
        if len(self.steps)>=8:return self.win.warn('Select two to eight steps. Each region uses the same steps.')
        p=flow.step(self.presets.currentItem().data(Qt.UserRole),self.point.currentData(),self.reference.currentData())
        if p['mode']=='spatial' and not p['source']:
            return self.win.warn('Choose an earlier detection step as the point layer.')
        if p['source'] and p['reference']==p['source']:
            p['reference']=''
        self.steps.append(p)
        self.refresh(len(self.steps)-1)

    def reorder(self,order,selected):
        remap={old+1:new+1 for new,old in enumerate(order)}
        steps=[deepcopy(self.steps[k]) for k in order]
        for i,p in enumerate(steps,1):
            for source in ('source','reference'):
                if p[source]:
                    number=remap.get(int(p[source]))
                    if not number or number>=i:
                        return self.win.warn('Keep each detection step before the steps that use it.')
                    p[source]=str(number)
        self.steps=steps
        self.refresh(selected)

    def move(self,delta):
        i=self.table.currentRow()
        j=i+delta
        if i>=0 and 0<=j<len(self.steps):
            order=list(range(len(self.steps)))
            order[i],order[j]=order[j],order[i]
            self.reorder(order,j)

    def remove(self):
        i=self.table.currentRow()
        if i>=0:
            self.reorder([k for k in range(len(self.steps)) if k!=i],i-1)

    def details(self,*_):
        i=self.table.currentRow()
        if i>=0:self.win.details('Step',self.steps[i])

    def plan(self):
        return flow.make(self.name.text(),self.steps,**self.fields_spec())

    def store(self):
        try:
            plan=self.plan()
            existing=self.win.doc.get('workflows',[]).copy()
            pos=next((i for i,p in enumerate(existing) if p['name']==plan['name']),len(existing))
            if pos<len(existing):
                if existing[pos]==plan or not self.win.confirm('Replace saved protocol?'):return
                existing[pos]=plan
            else:
                existing.append(plan)
            import workspace as ws
            ws.ensure_room(dict(self.win.doc,workflows=existing))
            self.win.doc['workflows']=existing
            self.win.mark()
            self.populate(pos+1)
        except Exception as exc:self.win.warn(exc)

    def export(self):
        try:
            plan=self.plan()
            path,_=QFileDialog.getSaveFileName(self,self.t('Export'),'steps.workflow.json','JSON (*.json)')
            if path:
                if local_path(path).suffix.lower()!='.json':raise ValueError('Use .json')
                self.win.safe_export(path,json.dumps(plan,ensure_ascii=False,indent=2).encode())
        except Exception as exc:self.win.warn(exc)

    def load(self):
        path,_=QFileDialog.getOpenFileName(self,self.t('Import'),'','JSON (*.json)')
        if not path:return
        try:
            f=local_path(path)
            if f.suffix.lower()!='.json' or f.stat().st_size>256*1024:raise ValueError('Choose a workflow JSON up to 256 KiB.')
            plan=flow.validate(json.loads(f.read_bytes()))
            self.saved.setCurrentIndex(0)
            self.restore(plan)
        except Exception as exc:self.win.warn(exc)

    def run(self):
        try:
            p=self.plan()
            tasks=flow.prepare(self.win.doc,self.win.card,self.win.region,p)
            self.pending=p,tasks
            self.accept()
        except Exception as exc:self.win.warn(exc)


def show_workflows(win):
    dialog=Designer(win)
    try:
        dialog.exec()
        pending=dialog.pending
    finally:
        dialog.deleteLater()
        QApplication.sendPostedEvents(dialog,QEvent.DeferredDelete)
    if pending:
        batch.start(win,*pending)
