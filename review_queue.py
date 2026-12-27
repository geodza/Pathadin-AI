"""Native iterative classification, grouped evaluation and dataset export."""
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QTableWidget,QTableWidgetItem,
    QHeaderView,QAbstractItemView,QComboBox,QLineEdit,QPlainTextEdit,QListWidget,QListWidgetItem,
    QCheckBox,QFileDialog,QSizePolicy)
from appearance import box,button,label,rule
from slide_canvas import SlideCanvas
import label_sets as ls
import workspace as ws


def combo():
    widget = QComboBox()
    widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(6)
    return widget


def grid(headings):
    table = QTableWidget(0,len(headings))
    table.setHorizontalHeaderLabels(headings)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(38)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setShowGrid(False)
    table.setWordWrap(False)
    return table


def fill(table,rows,selected=0):
    table.blockSignals(True)
    table.clearContents()
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            cell = QTableWidgetItem(str(text))
            cell.setToolTip(str(text))
            table.setItem(i,j,cell)
    if rows:
        table.setCurrentCell(min(selected,len(rows)-1),0)
    table.blockSignals(False)


def define(win, parent):
    t = win.t
    d = QDialog(parent)
    d.setWindowTitle(t('New label set'))
    d.resize(530,525)
    layout = QVBoxLayout(d)
    layout.setContentsMargins(22,20,22,20)
    layout.setSpacing(10)
    layout.addWidget(label(t('New label set'),'title'))
    title = QLineEdit()
    title.setPlaceholderText(t('Label set'))
    title.setMaxLength(64)
    layout.addWidget(title)
    layout.addWidget(label(t('Classes')+'  ·  '+t('One class per line'),'section'))
    classes = QPlainTextEdit()
    classes.setPlaceholderText('A\nB')
    layout.addWidget(classes,1)
    layout.addWidget(label(t('Test cases'),'section'))
    layout.addWidget(label(t('Reserve entire cases before labelling. The split is fixed.'),'sub',True))
    cases = QListWidget()
    choices = {ls.case_key(c['case']):c['case'] for c in win.doc['slides'] if c['case'].strip()}
    for key, text in sorted(choices.items()):
        item = QListWidgetItem(text,cases)
        item.setData(Qt.UserRole,key)
        item.setCheckState(Qt.Unchecked)
    if not cases.count():
        layout.addWidget(label(t('Library')+' → '+t('Assign case'),'muted'))
    layout.addWidget(cases,1)
    def create():
        reserved = [cases.item(i).data(Qt.UserRole) for i in range(cases.count())
                    if cases.item(i).checkState()==Qt.Checked]
        try:
            if reserved and len(reserved)==len(choices):
                raise ValueError('Keep at least one named case for training.')
            task = ls.define(title.text(),[s for s in classes.toPlainText().splitlines() if s.strip()],reserved)
            if any(row['name'].casefold()==task['name'].casefold() for row in win.doc.get('label_sets',[])):
                raise ValueError('Choose a different label set name.')
            ls.append(win.doc,label_sets=[task])
            win.mark()
            d.accept()
        except Exception as exc:
            win.warn(exc)
    layout.addWidget(button(t('Add'),'plus',create,'main'))
    try:
        return bool(d.exec())
    finally:
        d.deleteLater()


class Queue(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.doc, self.t = win, win.doc, win.t
        self.jump = self.slide = self.card = None
        self.rows = []
        self.exposure = {}
        self.ready = False
        t = self.t
        self.setWindowTitle(t('Review queue'))
        self.resize(min(1200,win.width()-36),min(800,win.height()-38))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        layout.setSpacing(11)
        head,h = box('h',gap=10)
        h.addWidget(label(t('Review queue'),'hero'))
        self.tasks = combo()
        h.addWidget(self.tasks,1)
        h.addWidget(button(t('New label set'),'plus',self.add,'outline'))
        h.addWidget(button(t('History'),'activity',self.history,'outline'))
        h.addWidget(button('ZIP','export',self.export,'outline',t('Export labelled images')))
        layout.addWidget(head)
        panel,h = box('h',(10,10,10,10),8,'well')
        self.filters,self.one,self.two = combo(),combo(),combo()
        self.filters.addItems([t(k) for k in ('All regions','Unlabelled','Labelled','Training','Test cases')])
        self.show_models = QCheckBox(t('Show predictions'))
        h.addWidget(self.filters,3)
        for text, widget in (('A',self.one),('B',self.two)):
            h.addWidget(label(text,'tag'))
            h.addWidget(widget,4)
        h.addWidget(self.show_models)
        layout.addWidget(panel)
        main,split = box('h',gap=16)
        left,col = box('v',gap=8)
        self.status = label('','value',True)
        col.addWidget(self.status)
        self.table = grid([t('Slide'),t('Region'),t('Reference'),t('Gap')])
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Fixed)
        self.table.setColumnWidth(3,78)
        col.addWidget(self.table,1)
        col.addWidget(label(t('Disagreements first, then the smallest top-two score gap in A.'),'sub',True))
        split.addWidget(left,4)
        right,col = box('v',gap=9)
        row,h = box('h',gap=5)
        self.info = label('','section')
        self.info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        h.addWidget(self.info,1)
        self.open_btn = button(t('Open region'),'region',self.open_region)
        h.addWidget(self.open_btn)
        col.addWidget(row)
        self.canvas = SlideCanvas()
        col.addWidget(self.canvas,1)
        self.suggestion = label('','sub',True)
        col.addWidget(self.suggestion)
        row,h = box('h',gap=7)
        self.choice = combo()
        self.choice.setPlaceholderText(t('Reference'))
        h.addWidget(self.choice,1)
        self.commit = button(t('Save and next'),'tick',self.save,'main')
        h.addWidget(self.commit)
        self.next_btn = button(t('Next'),'right',self.advance,'outline')
        h.addWidget(self.next_btn)
        col.addWidget(row)
        split.addWidget(right,5)
        layout.addWidget(main,1)
        layout.addWidget(rule())
        footer,h = box('h',gap=8)
        self.outcome = label(t('Local RGB classifier'),'section',True)
        h.addWidget(self.outcome,1)
        self.evaluate = button(t('Evaluate'),'results',lambda:self.run('test'),'outline')
        h.addWidget(self.evaluate)
        h.addWidget(button(t('Train and rank'),'model',lambda:self.run('rank'),'main',
                           t('Local RGB classifier')))
        h.addWidget(button(t('Close'),None,self.accept))
        layout.addWidget(footer)
        self.tasks.currentIndexChanged.connect(self.load_task)
        self.table.currentCellChanged.connect(self.inspect)
        self.table.cellActivated.connect(self.open_region)
        self.show_models.toggled.connect(self.keep_field)
        self.choice.currentIndexChanged.connect(self.enable)
        self.canvas.error.connect(self.error)
        self.canvas.imageLoaded.connect(self.loaded)
        for picker in (self.one,self.two):
            picker.currentIndexChanged.connect(self.keep_field)
        self.filters.currentIndexChanged.connect(self.populate)
        self.load_sets()

    def load_sets(self):
        self.tasks.blockSignals(True)
        self.tasks.clear()
        for task in self.doc['label_sets']:
            self.tasks.addItem(task['name'],task['id'])
        self.tasks.setCurrentIndex(self.tasks.count()-1)
        self.tasks.blockSignals(False)
        self.load_task()

    def add(self):
        if define(self.win,self):
            self.load_sets()

    def load_task(self):
        self.task = ws.by_id(self.doc['label_sets'],self.tasks.currentData())
        self.choice.clear()
        self.choice.addItems(self.task['classes'])
        self.show_models.blockSignals(True)
        self.show_models.setChecked(False)
        self.show_models.blockSignals(False)
        self.problem=''
        try:
            ls.check_cases(self.doc,self.task)
        except ValueError as exc:
            self.problem=str(exc)
        self.evaluate.setEnabled(bool(self.task['holdout']) and not self.problem)
        self.show_models.setEnabled(not self.problem)
        self.outcome.setText(self.problem or self.t('Local RGB classifier'))
        self.load_models()

    def load_models(self, selected=None):
        self.groups = ls.predictions(self.doc,self.task) if not self.problem else {}
        for i,picker in enumerate((self.one,self.two)):
            picker.blockSignals(True)
            picker.clear()
            picker.addItem('—')
            for key,items in self.groups.items():
                model = next(iter(items.values()))['details']['manifest']
                picker.addItem(model['name']+' · '+key[:7],key)
            if i==0 and selected in self.groups:
                picker.setCurrentIndex(picker.findData(selected))
            picker.blockSignals(False)
        self.populate()

    def keep_field(self,*_):
        i=self.table.currentRow()
        self.populate(keep=self.rows[i][3]['id'] if i>=0 else None)

    def populate(self, *_,keep=None):
        a,b = self.groups.get(self.one.currentData(),{}), self.groups.get(self.two.currentData(),{})
        rows, n, labelled, reserved = [], 0, 0, 0
        for c,r,ref in ls.fields(self.doc,self.task):
            n += 1
            labelled += int(bool(ref))
            split = ls.role(self.task,c)
            if self.problem:
                split=ref['details']['split'] if ref else 'unassigned'
            reserved += int(split=='test')
            if not (True,not ref,bool(ref),split=='train',split=='test')[self.filters.currentIndex()]:
                continue
            # Never display a model suggestion, score or rank for held-out cases.
            first,second = (a.get(r['id']),b.get(r['id'])) if split=='train' else (None,None)
            level,gap = ls.priority(first,second)
            text = ('≠  ' if level==0 else '')+f'{gap:.3f}' if first else '—'
            values = [c['name'],r['name'],ref['details']['value'] if ref else '—',text]
            rows.append(((bool(ref),level,gap),values,c,r,ref,split,[first,second]))
        self.rows = sorted(rows,key=lambda x:x[0])
        self.status.setText(f"{self.t('Labelled')}  {labelled} / {n}     ·     {self.t('Test fields')}  {reserved}")
        selected=next((i for i,row in enumerate(self.rows) if row[3]['id']==keep),0)
        fill(self.table,[row[1] for row in self.rows],selected)
        self.inspect()

    def release(self):
        self.canvas.set_slide(None)
        ws.release(self.slide)
        self.slide = self.card = None

    def enable(self):
        self.commit.setEnabled(self.ready and self.choice.currentIndex()>=0)

    def error(self, text):
        self.ready = False
        self.suggestion.setText(text)
        self.enable()

    def loaded(self):
        if self.rows and self.card:
            self.ready = not self.problem and self.rows[self.table.currentRow()][5]!='unassigned'
            self.enable()

    def inspect(self, *_):
        self.ready = False
        self.enable()
        self.info.clear()
        self.suggestion.clear()
        self.shown = []
        i = self.table.currentRow()
        self.open_btn.setEnabled(i>=0)
        self.next_btn.setEnabled(i>=0)
        self.choice.setCurrentIndex(-1)
        if i<0:
            self.release()
            return
        _,_,card,r,ref,split,models = self.rows[i]
        t = self.t
        role = t({'train':'Training','test':'Test cases','unassigned':'No case'}[split])
        info = '   ·   '.join(filter(None,[role,card['case'],card['name'],r['name']]))
        self.info.setToolTip(info)
        self.info.setText(self.fontMetrics().elidedText(info,Qt.ElideMiddle,max(300,self.width()//2-125)))
        try:
            ws.check_source(card)
            if self.card is not card:
                self.release()
                self.slide = ws.open_registered(card)
                self.canvas.set_slide(self.slide)
                self.card = card
            self.canvas.set_regions([r],r['id'])
            self.canvas.focus_rect(r['rect'],.78)
        except Exception as exc:
            self.release()
            self.error(str(exc))
            return
        if ref:
            self.choice.setCurrentText(ref['details']['value'])
        if self.problem:
            self.suggestion.setText(self.problem)
        elif split=='unassigned':
            self.suggestion.setText(t('Library')+' → '+t('Assign case'))
        elif self.show_models.isChecked() and any(models):
            self.shown = [m for m in models if m]
            history=self.exposure.setdefault((self.task['id'],r['id']),{})
            history.update({m['id']:m for m in self.shown})
            self.suggestion.setText('      '.join(k+'   →   '+m['metrics']['Prediction']
                                      for k,m in zip('AB',models) if m))
        else:
            self.suggestion.setText(t('Reference')+'   ·   '+(ref['details']['value'] if ref else t('Unlabelled')))

    def showEvent(self,event):
        super().showEvent(event)
        QTimer.singleShot(0,self,self.inspect)

    def save(self):
        i = self.table.currentRow()
        if not self.ready or i<0 or self.choice.currentIndex()<0:
            return
        _,_,card,r,_,_,_ = self.rows[i]
        successor = self.rows[(i+1)%len(self.rows)][3]['id']
        try:
            shown=self.exposure.get((self.task['id'],r['id']),{})
            ls.record(self.doc,self.task,card,r,self.choice.currentText(),shown.values())
            self.win.mark()
            self.populate(keep=successor)
        except Exception as exc:
            self.win.warn(exc)

    def advance(self):
        if self.rows:
            self.table.setCurrentCell((self.table.currentRow()+1)%len(self.rows),0)

    def open_region(self,*_):
        if self.table.currentRow()>=0:
            _,_,c,r,ref,_,_ = self.rows[self.table.currentRow()]
            self.jump = ref or ws.snapshot(c,r)
            self.accept()

    def run(self, mode):
        from model_lab import _work
        update = _work(self.win,lambda:ls.learn(self.doc,self.task,mode))
        if not update:
            return
        try:
            ls.append(self.doc,**update)
            self.win.mark()
            run = update['learning_runs'][0]
            key = run['model']
            self.outcome.setText('RGB   ·   '+key[:8]+'   ·   '+self.t('Prediction')+'   '+str(len(run['outputs'])))
            self.load_models(key if mode=='rank' else None)
            if mode=='test':
                self.history()
        except Exception as exc:
            self.win.warn(exc)

    def history(self):
        tests = [r for r in reversed(self.doc.get('learning_runs',[])) if
                 r['label_set']==self.task['id'] and r['mode']=='test']
        if not tests:
            self.win.details('History',dict(label_set=self.task,
                training=[r for r in self.doc.get('learning_runs',[]) if r['label_set']==self.task['id']],
                labels=[r for r in self.doc['results'] if r['details'].get('label_set')==self.task['id']]))
            return
        d = QDialog(self)
        d.setWindowTitle(self.t('Test results'))
        d.resize(780,555)
        layout = QVBoxLayout(d)
        layout.setContentsMargins(18,18,18,18)
        layout.setSpacing(11)
        picker = combo()
        for run in tests:
            picker.addItem(run['time']+'   ·   '+run['model']+'   ·   '+run['id'][:6])
        layout.addWidget(picker)
        summary = label('','title',True)
        layout.addWidget(summary)
        table = grid([self.t('Reference'),'n',self.t('Prediction'),'Precision','Recall','F1'])
        layout.addWidget(table,1)
        pairs = grid([self.t('Case'),self.t('Region'),self.t('Reference'),self.t('Prediction')])
        layout.addWidget(pairs,1)
        def current():
            return ls.report(self.doc,tests[picker.currentIndex()])
        def render():
            report = current()
            summary.setText(f"{self.t('Accuracy')}   {report['accuracy']:.1%}     ·     "
                            f"{report['n_fields']} {self.t('Regions')}     ·     {report['n_cases']} {self.t('Test cases')}")
            def value(v):
                return '—' if v is None else f'{v:.3f}'
            fill(table,[[m['label'],m['support'],m['predicted'],*[value(m[k]) for k in ('precision','recall','f1')]]
                        for m in report['per_class']])
            refs = {r['id']:r for r in self.doc['results']}
            fill(pairs,[[refs[r['reference_id']]['case'],refs[r['reference_id']]['region_name'],r['expected'],r['predicted']]
                        for r in report['fields']])
        def export():
            path,_ = QFileDialog.getSaveFileName(d,self.t('Export'),'evaluation.json','JSON (*.json)')
            if path:
                try:
                    if not path.lower().endswith('.json'):
                        raise ValueError('Use .json')
                    self.win.safe_export(path,ws.encode(current()))
                except Exception as exc:
                    self.win.warn(exc)
        def open_pair(i,_):
            self.jump = ws.by_id(self.doc['results'],current()['fields'][i]['prediction_id'])
            d.accept()
            self.accept()
        pairs.cellActivated.connect(open_pair)
        picker.currentIndexChanged.connect(render)
        render()
        actions,h = box('h',gap=8)
        h.addWidget(button(self.t('Details'),'info',lambda:self.win.details('Test results',current()),'outline'))
        h.addStretch()
        h.addWidget(button('JSON','export',export,'outline'))
        h.addWidget(button(self.t('Close'),None,d.accept,'main'))
        layout.addWidget(actions)
        d.exec()
        d.deleteLater()

    def export(self):
        from model_lab import _work
        if not self.win.confirm('Images and labels may contain identifiers. Export all labelled fields?'):
            return
        path,_ = QFileDialog.getSaveFileName(self,self.t('Export labelled images'),'fields.zip','ZIP (*.zip)')
        if path and _work(self.win,lambda:ls.dataset(self.doc,self.task,path)):
            self.outcome.setText(self.t('Saved'))


def show_queue(win):
    if not any(not r.get('polygon') for c in win.doc['slides'] for r in c['regions']):
        return win.warn('Draw rectangular regions in Workspace first.')
    if not win.doc.get('label_sets') and not define(win,win):
        return
    dialog = Queue(win)
    try:
        dialog.exec()
        target = dialog.jump
    finally:
        dialog.release()
        dialog.deleteLater()
        QApplication.sendPostedEvents(dialog,QEvent.DeferredDelete)
    win.redraw()
    if target:
        win.goto(target)
    elif win.pages.currentIndex():
        win.page(win.pages.currentIndex())
