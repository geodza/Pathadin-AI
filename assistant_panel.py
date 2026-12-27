"""Offline review tasks over explicitly selected saved results. No provider or inference."""
from collections import Counter, defaultdict
from itertools import combinations
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog,
                               QHeaderView, QLineEdit, QPlainTextEdit, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)
from annotations import translator
from appearance import box, button, label, rule
from offline import local_path
import stats_tools as st
import workspace as ws


TASKS = ('Evidence summary', 'Rank disagreements', 'Compare counts', 'Rank flagged fields', 'Find missing fields')
LABELS = """
Evidence assistant|Tõendite abiline|Помощник по результатам|მონაცემების ასისტენტი|Befundassistent|Assistant de résultats|Asistente de resultados|Assistente risultati
Evidence summary|Tulemuste kokkuvõte|Сводка результатов|შედეგების შეჯამება|Ergebnisübersicht|Synthèse des résultats|Resumen de resultados|Riepilogo risultati
Rank disagreements|Järjesta lahknevused|Расхождения моделей|მოდელების სხვაობა|Modellabweichungen|Classer les désaccords|Ordenar discrepancias|Ordina discordanze
Compare counts|Võrdle arve|Сравнить подсчёты|რაოდენობების შედარება|Anzahlen vergleichen|Comparer les décomptes|Comparar recuentos|Confronta conteggi
Rank flagged fields|Järjesta märgitud väljad|Поля с замечаниями|მონიშნული ველები|Markierte Felder|Classer les champs signalés|Ordenar campos marcados|Ordina campi segnalati
Find missing fields|Leia puuduvad väljad|Найти пропуски|გამოტოვებული ველები|Fehlende Felder suchen|Trouver les champs manquants|Buscar campos ausentes|Cerca campi mancanti
Select evidence|Vali tulemused|Выбрать данные|აირჩიეთ მონაცემები|Ergebnisse wählen|Choisir les résultats|Seleccionar resultados|Scegli risultati
All|Kõik|Все|ყველა|Alle|Tous|Todos|Tutti
None|Ükski|Снять все|არცერთი|Keine|Aucun|Ninguno|Nessuno
Run|Käivita|Выполнить|გაშვება|Starten|Exécuter|Ejecutar|Esegui
Task|Ülesanne|Задача|დავალება|Aufgabe|Tâche|Tarea|Attività
Find a task|Otsi ülesannet|Поиск задачи|დავალების ძებნა|Aufgabe suchen|Rechercher une tâche|Buscar tarea|Trova attività
Include all workspace regions|Kaasa kõik tööruumi piirkonnad|Все области рабочего пространства|სამუშაო სივრცის ყველა უბანი|Alle Regionen einbeziehen|Inclure toutes les régions de l’espace|Incluir todas las regiones|Includi tutte le regioni
Selected|Valitud|Выбрано|არჩეულია|Ausgewählt|Sélection|Seleccionados|Selezionati
"""


def match_task(query):
    """Match one of five explicitly supported intents or a localized task title."""
    text = ' '.join(query.casefold().split()).strip('.?!')
    for line in LABELS.strip().splitlines():
        terms = line.casefold().split('|')
        if line.partition('|')[0] in TASKS and text in terms:
            return TASKS.index(line.partition('|')[0])
    # Do not silently interpret broad or ambiguous requests.
    patterns = (
        r'\b(summary|summari[sz]e|overview|recap)\b',
        r'\b(disagree\w*|mismatch\w*|discordan\w*|conflict\w*|different predictions)\b',
        r'\b(counts?|counting|detections|numbers)\b',
        r'\b(flags?|flagged|quality|qc)\b',
        r'\b(missing|unmeasured|incomplete|gaps?|absent)\b',
    )
    candidates=[i for i,p in enumerate(patterns) if re.search(p,text)]
    return candidates[0] if len(candidates)==1 else None


def source(r):
    name, version=st.origin(r)
    return r['method'],name,version


def caption(key):
    method,name,version=key
    return (name or method)+(' · '+version[:8] if version else '')


def clean(value):
    return ' '.join(str(value).split())


def total(record):
    metrics=record['metrics']
    names={'stain':'Nuclei','model':'Detections','analysis':'Count','observation':'Point count'}
    name=names.get(record['method'])
    if record['method']=='observation':
        if record['details'].get('value_source')=='point_count':
            return len(record['points'])
        if not record.get('points'):
            return None
        return len(record['points'])
    value=metrics.get(name)
    return value if type(value) is int and value>=0 else None


def prediction(r):
    if r['method']!='model':
        return None
    raw=r['metrics'].get('Prediction')
    return raw if isinstance(raw,str) and raw.strip() else None


def vocab(r):
    labels=(r['details'].get('manifest') or {}).get('labels')
    return frozenset(labels) if labels else None


def plan_evidence(task, records, inventory=()):
    """Return descriptive rankings and links. Input order is the workspace append order."""
    if task not in range(len(TASKS)) or not records:
        raise ValueError('Select evidence')
    groups=defaultdict(dict)
    fields={}
    sources={}
    for result in records:
        key=st.field(result)
        origin=source(result)
        groups[key][origin]=result
        fields[key]=result
        sources[origin]=None
    if task==4:
        for location in inventory:
            fields.setdefault(st.field(location),location)
    repeating=len(records)-sum(len(group) for group in groups.values())
    lines=[]
    unmatched=0

    def append(link, score, text, evidence):
        lines.append(dict(target=link,score=score,text=text,inputs=list(evidence)))

    for key,location in fields.items():
        group=groups[key]
        evidence=list(group.values())
        if task==0:
            text='  ·  '.join(caption(source(r))+'  '+', '.join(clean(k)+' '+clean(v) for k,v in
                                   list(r['metrics'].items())[:3]) for r in evidence)
            append(location,len(group),text,evidence)
        elif task==1:
            predictions=[r for r in evidence if prediction(r) is not None]
            different=compared=0
            included={}
            for a,b in combinations(predictions,2):
                if vocab(a) and vocab(b) and vocab(a)!=vocab(b):
                    unmatched+=1
                    continue
                different+=int(prediction(a)!=prediction(b))
                compared+=1
                included[a['id']]=a
                included[b['id']]=b
            if compared:
                text='  ·  '.join(caption(source(r))+'  '+clean(prediction(r)) for r in included.values())
                append(next(iter(included.values())),different/compared,
                       f'{different}/{compared} pairs differ   ·   '+text,included.values())
        elif task==2:
            readings=[(total(r),r) for r in evidence if total(r) is not None]
            if len(readings)>1:
                readings.sort(key=lambda pair:pair[0], reverse=True)
                gap=readings[0][0]-readings[-1][0]
                text='  ·  '.join(caption(source(r))+'  '+str(n) for n,r in readings)
                append(readings[0][1],gap,f'Δ {gap}    ·    '+text,[r for _,r in readings])
        elif task==3:
            for r in evidence:
                m=r['metrics']
                flagged,reviewed=m.get('Flagged tiles'),m.get('Reviewed tiles')
                if (r['method']=='analysis' and type(flagged) is int and type(reviewed) is int
                        and 0<flagged<=reviewed):
                    flags=Counter(flag for tile in r['details'].get('quality_grid',[]) for flag in tile['flags'])
                    extra=', '.join(f'{name} {n}' for name,n in flags.most_common())
                    append(r,flagged/reviewed,f'{flagged}/{reviewed} tiles   ·   {flagged/reviewed:.1%}   '+extra,[r])
        elif task==4:
            missing=[caption(s) for s in sources if s not in group]
            if missing:
                append(location,len(missing),f'{len(missing)} missing   ·   '+', '.join(missing),evidence)
    lines.sort(key=lambda item:-item['score'])
    rules=[
        'Results per region. The list shows up to three measurements per source.',
        'Fraction of model pairs with different exact labels. Higher fractions appear first. '
        f'Excluded {unmatched} pairs with different label sets.',
        'Largest minus smallest total per region. Check that the selected methods count comparable objects.',
        'Flagged tiles divided by reviewed tiles. Only positive flag counts are listed.',
        'A gap means an expected source is absent from the selection. Check unselected results separately.',
    ]
    n_regions=len({st.field(line['target']) for line in lines})
    summary=f'{len(records)} selected   ·   {len(sources)} sources   ·   {n_regions}/{len(fields)} regions listed'
    if repeating:
        summary+=f'   ·   {repeating} replaced by later selections'
    return dict(task=TASKS[task],summary=summary,rule=rules[task],lines=lines,
                sources=list(sources),records=records,expected=list(fields.values()) if task==4 else [])


def describe(plan):
    """Plain-text export includes provenance without embedding images, paths or private notes."""
    lines=['Pathadin AI   ·   '+plan['task'],'Local calculations   ·   $0   ·   Research use only',
           plan['summary'],plan['rule'],'Latest selected result per source and exact region.','']
    for rank,row in enumerate(plan['lines'],1):
        field=row['target']
        lines.append(f"{rank}. {clean(field['slide_name'])} / {clean(field['region_name'])}    {clean(row['text'])}")
        lines.append('   '+field['region_id']+'   ·   '+', '.join(r['id'] for r in row['inputs']))
    if plan['expected']:
        lines.extend(['','Expected regions'])
        lines.extend('    '+f['slide_id']+' / '+f['region_id'] for f in plan['expected'])
    lines.extend(['','Selected results'])
    for item in plan['records']:
        method,name,version=source(item)
        ident='   ·   '.join(clean(v) for v in (item['id'],item.get('time',''),method,name,version) if v)
        lines.append(ident)
        lines.append('    '+item['slide_id']+' / '+item['region_id']+'   ·   '+str(item['rect']))
        lines.append('    '+', '.join(clean(k)+' '+clean(v) for k,v in item['metrics'].items()))
    return '\n'.join(lines)+'\n'

def table(headers):
    view=QTableWidget(0,len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    view.horizontalHeader().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(40)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.SingleSelection)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.setWordWrap(False)
    view.setShowGrid(False)
    view.setStyleSheet('QTableWidget::item {padding: 0 5px; border-bottom: 1px solid #e8efed;}')
    return view


class Assistant(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.win=win
        self.t=t=translator(win,LABELS)
        self.setWindowTitle(t('Evidence assistant'))
        self.setMinimumSize(870,530)
        screen=win.screen().availableGeometry()
        self.resize(min(1200,screen.width()-48),min(750,screen.height()-70))
        self.evidence=list(win.doc['results'])
        self.plan=self.destination=None
        root=QVBoxLayout(self)
        root.setContentsMargins(23,20,23,20)
        root.setSpacing(14)
        top,header=box('h',gap=11)
        header.addWidget(label(t('Evidence assistant'),'hero'))
        header.addWidget(label(t('Local only')+'   ·   $0','badge'),0,Qt.AlignVCenter)
        header.addStretch()
        header.addWidget(label(t('Nothing is uploaded.'),'muted'))
        root.addWidget(top)
        root.addWidget(rule())

        main,split=box('h',gap=20)
        root.addWidget(main,1)
        left,picker=box('v',gap=9)
        split.addWidget(left,4)
        head,actions=box('h',gap=5)
        actions.addWidget(label(t('Select evidence'),'section',True),1)
        actions.addWidget(button(t('All'),None,lambda:self.check_all(True),'small'))
        actions.addWidget(button(t('None'),None,lambda:self.check_all(False),'small'))
        picker.addWidget(head)
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('   /   '.join(t(v) for v in ('Slide','Region','Method')))
        self.search.textChanged.connect(self.filter)
        picker.addWidget(self.search)
        self.inputs=table([t('Slide'),t('Region'),t('Method')])
        self.inputs.setRowCount(len(self.evidence))
        for i,rec in enumerate(reversed(self.evidence)):
            for j,text in enumerate((rec['slide_name'],rec['region_name'],caption(source(rec)))):
                item=QTableWidgetItem(text)
                item.setToolTip(clean(text)+'    ·    '+rec.get('time','')+'    ·    '+rec['id'])
                if j==0:
                    item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Unchecked)
                self.inputs.setItem(i,j,item)
        self.inputs.itemChanged.connect(self.reset)
        picker.addWidget(self.inputs,1)
        self.count=label('', 'tag')
        picker.addWidget(self.count)

        right,panel=box('v',gap=11)
        split.addWidget(right,6)
        panel.addWidget(label(t('Task'),'section'))
        self.task=QComboBox()
        self.task.addItems([t(task) for task in TASKS])
        self.query=QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText(t('Find a task'))
        self.query.setToolTip('\n'.join(t(task) for task in TASKS))
        self.query.textEdited.connect(self.search_task)
        self.query.returnPressed.connect(self.execute)
        self.task.activated.connect(lambda _:self.query.clear())
        self.task.currentIndexChanged.connect(self.reset)
        toolbar,items=box('h',gap=8)
        items.addWidget(self.task,4)
        items.addWidget(self.query,3)
        self.run=button(t('Run'),'play',self.execute,'main')
        items.addWidget(self.run)
        panel.addWidget(toolbar)
        self.include=QCheckBox(t('Include all workspace regions'))
        self.include.toggled.connect(self.reset)
        panel.addWidget(self.include)
        self.summary=label('', 'section',True)
        panel.addWidget(self.summary)
        self.description=label('', 'sub',True)
        panel.addWidget(self.description)
        self.output=table([t('Slide'),t('Region'),t('Result')])
        self.output.currentCellChanged.connect(self.show_input)
        self.output.cellActivated.connect(lambda *_:self.open_result())
        panel.addWidget(self.output,1)
        self.detail=QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setStyleSheet('background:#f4f8f6; border:none; padding:6px; color:#20413f;')
        self.detail.setFixedHeight(94)
        panel.addWidget(self.detail)
        root.addWidget(rule())
        footer,bar=box('h',gap=9)
        bar.addWidget(button(t('Close'),None,self.reject,'flat'))
        bar.addStretch()
        self.export=button(t('Export')+' TXT','export',self.save,'outline')
        self.go=button(t('Open region'),'region',self.open_result,'main')
        bar.addWidget(self.export)
        bar.addWidget(self.go)
        root.addWidget(footer)
        self.reset()

    def filter(self,text):
        for i in range(self.inputs.rowCount()):
            keep=any(text.casefold() in self.inputs.item(i,j).text().casefold() for j in range(3))
            self.inputs.setRowHidden(i,not keep)

    def check_all(self, checked):
        self.inputs.blockSignals(True)
        for i in range(self.inputs.rowCount()):
            if not checked or not self.inputs.isRowHidden(i):
                self.inputs.item(i,0).setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.inputs.blockSignals(False)
        self.reset()

    def selected(self):
        # The newest item appears first. Analyse in original save order.
        return [r for i,r in enumerate(self.evidence)
                if self.inputs.item(len(self.evidence)-i-1,0).checkState()==Qt.Checked]

    def search_task(self,query):
        match=match_task(query)
        self.task.setCurrentIndex(match if match is not None else -1 if query.strip() else 0)
        self.reset()

    def reset(self):
        self.plan=None
        self.output.setRowCount(0)
        self.detail.clear()
        self.go.setEnabled(False)
        self.export.setEnabled(False)
        n=len(self.selected())
        self.count.setText(f"{self.t('Selected')}   {n} / {len(self.evidence)}")
        self.include.setVisible(self.task.currentIndex()==4)
        self.run.setEnabled(n>0 and self.task.currentIndex()>=0)
        msg=self.t('Select evidence') if n==0 else self.t('Ready')
        if not self.evidence:
            msg=self.t('Results appear here after you run a method.')
        elif self.task.currentIndex()<0:
            msg='Choose one task from the list.'
        self.summary.setText(msg)
        self.description.setText('   ·   '.join(self.t(task) for task in TASKS) if self.task.currentIndex()<0
                                 else self.t('Research use only'))

    def execute(self):
        if not self.run.isEnabled():
            return
        wanted=[]
        if self.task.currentIndex()==4 and self.include.isChecked():
            wanted=[ws.snapshot(card,area) for card in self.win.doc['slides'] for area in card['regions']]
        try:
            self.plan=plan_evidence(self.task.currentIndex(),self.selected(),wanted)
        except (ValueError,TypeError,KeyError) as exc:
            self.reset()
            self.win.warn(exc)
            return
        self.summary.setText(self.plan['summary'])
        self.description.setText(self.plan['rule'])
        self.output.blockSignals(True)
        self.output.setRowCount(len(self.plan['lines']))
        for i,entry in enumerate(self.plan['lines']):
            rec=entry['target']
            for j,value in enumerate((rec['slide_name'],rec['region_name'],entry['text'])):
                item=QTableWidgetItem(clean(value))
                item.setToolTip(clean(value))
                self.output.setItem(i,j,item)
        self.output.blockSignals(False)
        if self.plan['lines']:
            self.output.setCurrentCell(0,0)
            self.show_input(0)
        else:
            self.detail.setPlainText([
                '', 'Select at least two classification outputs with comparable labels on the same region.',
                'Select at least two count sources on the same region.',
                'No positive flags among selected quality results.',
                'All listed sources are present on every expected region in this selection.',
            ][self.task.currentIndex()])
        self.go.setEnabled(bool(self.plan['lines']))
        self.export.setEnabled(True)

    def show_input(self,row,*_):
        if self.plan and row>=0:
            entry=self.plan['lines'][row]
            sources=['   ·   '.join((caption(source(r)),r.get('time',''),r['id'])) for r in entry['inputs']]
            self.detail.setPlainText('\n'.join([entry['text'],'',*sources]))

    def open_result(self):
        i=self.output.currentRow()
        if self.plan and 0<=i<len(self.plan['lines']):
            self.destination=self.plan['lines'][i]['target']
            self.accept()

    def save(self):
        if not self.plan:
            return
        name,_=QFileDialog.getSaveFileName(self,self.t('Export'),'evidence.txt','TXT (*.txt)')
        if not name:
            return
        try:
            path=local_path(name)
            if path.suffix.lower()!='.txt':
                raise ValueError('Choose a .txt file.')
            self.win.safe_export(str(path),describe(self.plan).encode('utf-8'))
        except Exception as exc:
            self.win.warn(exc)


def show_assistant(win):
    from PySide6.QtCore import QCoreApplication,QEvent
    dialog=Assistant(win)
    try:
        if dialog.exec()==QDialog.Accepted and dialog.destination is not None:
            win.goto(dialog.destination)
    finally:
        dialog.deleteLater()
        QCoreApplication.sendPostedEvents(dialog,QEvent.DeferredDelete)
