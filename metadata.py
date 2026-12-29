"""Editable cohort variables. Slide metadata is separate from original measurement records."""
import csv
import io
import math
import re
from copy import deepcopy
from dataclasses import dataclass

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QHeaderView, QLineEdit, QPlainTextEdit, QStyledItemDelegate, QTableView, QVBoxLayout)
from annotations import translator
from appearance import box, button, label
from offline import local_path
import workspace as ws


MAX_FIELDS=64
MAX_IMPORT=8*1024*1024
MAX_ROWS=200_000
BASE=('slide_id','slide_name','case')
TYPES={'text':'Text','number':'Number','choice':'Choice'}
NUMBER=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
ENGINE='slide-metadata/1'
DANGEROUS=('=','@','+','-',"'",'＝','＋','－','＠')


def _valid_text(s,limit):
    return isinstance(s,str) and 0<len(s)<=limit and s.strip()==s and s.isprintable()


def _number(value):
    return type(value) in (float,int) and abs(value)<=1e100 and math.isfinite(value)


def _schema(fields):
    if not isinstance(fields,list) or len(fields)>MAX_FIELDS:
        raise ValueError('Use at most 64 variables.')
    names=set(BASE)
    for field in fields:
        if not isinstance(field,dict) or set(field) not in ({'name','type'},{'name','type','choices'}):
            raise ValueError('Invalid variable definition.')
        name,kind=field['name'],field['type']
        if not _valid_text(name,64) or name.casefold() in names or name.startswith(DANGEROUS):
            raise ValueError('Choose a different variable name.')
        names.add(name.casefold())
        if not isinstance(kind,str) or kind not in TYPES:
            raise ValueError('Invalid variable type.')
        labels=field.get('choices',[])
        if (not isinstance(labels,list) or (kind!='choice' and labels)
                or (kind=='choice' and not 2<=len(labels)<=64)
                or not all(_valid_text(s,128) for s in labels)
                or len({s.casefold() for s in labels})!=len(labels)):
            raise ValueError('Enter 2 to 64 distinct choices, one per line.')
    return {f['name']:f for f in fields}


def validate(doc):
    definitions=_schema(doc.get('metadata_fields',[]))
    for card in doc['slides']:
        row=card.get('metadata',{})
        if not isinstance(row,dict) or not row.keys()<=definitions.keys():
            raise ValueError('Unknown slide variable.')
        for name,value in row.items():
            field=definitions[name]
            if field['type']=='number':
                ok=_number(value)
            else:
                ok=_valid_text(value,512) and (field['type']=='text' or value in field['choices'])
            if not ok:
                raise ValueError('Invalid value for '+name)
    return doc


def parse(field,text):
    text=str(text).strip()
    if not text:
        return None
    if field['type']=='number':
        if len(text)>80 or not NUMBER.fullmatch(text):
            raise ValueError('Enter a number using a decimal point.')
        value=float(text) if any(c in text for c in '.eE') else int(text)
        if not _number(value):
            raise ValueError('Enter a finite number.')
        return value
    if not _valid_text(text,512):
        raise ValueError('Enter a single line of up to 512 characters.')
    if field['type']=='choice' and text not in field['choices']:
        raise ValueError('Choose a listed value.')
    return text


def _safe(value):
    # Reversible quoting also protects literal leading apostrophes.
    return "'"+value if isinstance(value,str) and value.lstrip().startswith(DANGEROUS) else value


def _restore(s):
    return s[1:] if s.startswith("'") and s[1:].lstrip().startswith(DANGEROUS) else s


def _value(value):
    return '' if value is None else str(value)


@dataclass(frozen=True)
class Change:
    slide_id: str
    name: str
    before: object
    after: object


class Draft:
    """The editor and its CSV preview work on copies until Save is pressed."""
    def __init__(self,doc):
        validate(doc)
        self.doc=doc
        self.cards={s['id']:s for s in doc['slides']}
        self.fields=deepcopy(doc.get('metadata_fields',[]))
        self.rows={key:dict(card.get('metadata',{})) for key,card in self.cards.items()}
        self.original=deepcopy((self.fields,self.rows))

    def dirty(self):
        return self.original!=(self.fields,self.rows)

    def define(self,new,old=None):
        next_fields=list(self.fields)
        if old is not None:
            index=next(i for i,f in enumerate(self.fields) if f['name']==old)
            if new is None:
                next_fields.pop(index)
            else:
                next_fields[index]=new
        else:
            next_fields.append(new)
        _schema(next_fields)
        changed={}
        for sid,row in self.rows.items():
            edited=dict(row)
            if old in edited:
                value=edited.pop(old)
                if new:
                    edited[new['name']]=parse(new,value)
            changed[sid]=edited
        self.rows=changed
        self.fields=next_fields

    def assign(self,sid,name,value):
        if value is None:
            self.rows[sid].pop(name,None)
        else:
            self.rows[sid][name]=value

    def commit(self):
        proposed=dict(self.doc,metadata_fields=deepcopy(self.fields))
        slides=self.doc['slides']
        if (self.original[0]!=self.doc.get('metadata_fields',[]) or
                self.original[1]!={s['id']:s.get('metadata',{}) for s in slides}):
            raise ValueError('Slide metadata changed. Reopen this table.')
        proposed['slides']=[dict(card,metadata=dict(self.rows[card['id']])) for card in slides]
        validate(proposed)
        ws.ensure_room(proposed)
        self.doc['metadata_fields']=proposed['metadata_fields']
        for card in slides:
            card['metadata']=dict(self.rows[card['id']])
        self.original=deepcopy((self.fields,self.rows))

    def csv(self,ids=None):
        out=io.StringIO(newline='')
        writer=csv.writer(out)
        keys=[f['name'] for f in self.fields]
        writer.writerow([*BASE,*keys])
        for sid in self.cards if ids is None else ids:
            card=self.cards[sid]
            values=[sid,card['name'],card['case'],*(self.rows[sid].get(key) for key in keys)]
            writer.writerow([_safe(v) for v in values])
        return out.getvalue().encode('utf-8-sig')

    def preview(self,data):
        if len(data)>MAX_IMPORT:
            raise ValueError('CSV exceeds 8 MiB.')
        reader=csv.reader(io.StringIO(data.decode('utf-8-sig'),newline=''),strict=True)
        headers=next(reader,[])
        schema=_schema(self.fields)
        if ('slide_id' not in headers or len(set(headers))!=len(headers) or
                set(headers)-set(BASE)-set(schema) or not set(headers).intersection(schema)):
            raise ValueError('Use slide_id and existing variable names as unique column headers.')
        changes,seen=[],set()
        for row in reader:
            if not row:
                continue
            if len(row)!=len(headers):
                raise ValueError(f'CSV {reader.line_num} · Invalid column count.')
            values=dict(zip(headers,row))
            sid=_restore(values['slide_id'])
            if sid in seen or sid not in self.cards:
                raise ValueError(f'CSV {reader.line_num} · Unknown or repeated slide_id.')
            seen.add(sid)
            for name,text in values.items():
                if name in BASE:
                    continue
                try:
                    value=parse(schema[name],_restore(text))
                except ValueError as exc:
                    raise ValueError(f'CSV {reader.line_num} · {name} · {exc}') from exc
                existing=self.rows[sid].get(name)
                if existing!=value:
                    if len(changes)>=MAX_ROWS:
                        raise ValueError('Too many changes. Split the CSV into smaller files.')
                    changes.append(Change(sid,name,existing,value))
        return changes

    def apply(self,changes):
        if any(self.rows[c.slide_id].get(c.name)!=c.before for c in changes):
            raise ValueError('Slide metadata changed. Reopen this table.')
        for c in changes:
            self.assign(c.slide_id,c.name,c.after)


def result_rows(doc,survival=False,fields=None):
    """Build temporary rows for Results. Do not write to the run history."""
    definitions=_schema(doc.get('metadata_fields',[]))
    if not definitions:
        return []
    allowed=None if fields is None else {(r['slide_id'],r['region_id']) for r in fields}
    records=[]
    cases={}
    for card in doc['slides']:
        values=card.get('metadata',{})
        if not values:
            continue
        eligible=[r for r in card['regions'] if allowed is None or (card['id'],r['id']) in allowed]
        if survival:
            case=card.get('case','').strip()
            numeric={name:value for name,value in values.items() if definitions[name]['type']=='number'}
            if not eligible or not case or not numeric:
                continue
            # Never pool values across slides. Ambiguous case-level data must be resolved first.
            if case in cases:
                if cases[case]!=numeric:
                    raise ValueError('Numeric slide data differ within a case. Select one slide per case.')
                continue
            cases[case]=numeric
            values=numeric
            eligible=eligible[:1]
        for area in eligible:
            if len(records)+len(values)>MAX_ROWS:
                raise ValueError('Too many metadata values. Select a smaller study in Results.')
            snap=ws.snapshot(card,area)
            for name,value in values.items():
                feature='Metadata · '+name
                records.append(dict(**snap,id='metadata/'+card['id']+'/'+area['id']+'/'+name,
                        engine=ENGINE,method='observation',time='',metrics={feature:value},points=[],
                        details=dict(feature=feature,metadata_type=definitions[name]['type'],value=str(value),
                                     value_source='metadata',unit='',point_count=0)))
    return records

LABELS="""
Slide metadata|Preparaadi metaandmed|Метаданные слайдов|სლაიდის მეტამონაცემები|Schnittdaten|Métadonnées des lames|Metadatos de lámina|Metadati dei vetrini
Variable|Muutuja|Переменная|ცვლადი|Variable|Variable|Variable|Variabile
Type|Tüüp|Тип|ტიპი|Typ|Type|Tipo|Tipo
Text|Tekst|Текст|ტექსტი|Text|Texte|Texto|Testo
Number|Arv|Число|რიცხვი|Zahl|Nombre|Número|Numero
Choice|Valik|Выбор|არჩევანი|Auswahl|Choix|Opción|Scelta
Choices, one per line|Valikud eri ridadel|Варианты по одному на строку|თითო ვარიანტი თითო ხაზზე|Eine Option pro Zeile|Un choix par ligne|Una opción por línea|Un’opzione per riga
Edit variable|Muuda muutujat|Изменить переменную|ცვლადის შეცვლა|Variable ändern|Modifier la variable|Editar variable|Modifica variabile
Delete this variable and all its values?|Kas kustutada muutuja koos kõigi väärtustega?|Удалить переменную и все её значения?|წაიშალოს ცვლადი და მისი ყველა მნიშვნელობა?|Variable mit allen Werten löschen?|Supprimer la variable et toutes ses valeurs ?|¿Eliminar la variable y todos sus valores?|Eliminare la variabile e tutti i suoi valori?
All columns|Kõik veerud|Все столбцы|ყველა სვეტი|Alle Spalten|Toutes les colonnes|Todas las columnas|Tutte le colonne
Filter rows|Filtreeri ridu|Фильтр строк|მწკრივების გაფილტვრა|Zeilen filtern|Filtrer les lignes|Filtrar filas|Filtra righe
Missing only|Ainult puuduvad|Только пропуски|მხოლოდ გამოტოვებული|Nur fehlende|Valeurs absentes|Solo ausentes|Solo mancanti
Export visible rows|Ekspordi nähtavad read|Экспорт видимых строк|ხილული სტრიქონების ექსპორტი|Sichtbare Zeilen exportieren|Exporter les lignes visibles|Exportar filas visibles|Esporta righe visibili
Import CSV|Impordi CSV|Импорт CSV|CSV იმპორტი|CSV importieren|Importer CSV|Importar CSV|Importa CSV
Preview changes|Muudatuste eelvaade|Проверить изменения|ცვლილებების ნახვა|Änderungen prüfen|Vérifier les modifications|Revisar cambios|Verifica modifiche
Previous value|Eelmine väärtus|Было|წინა მნიშვნელობა|Bisheriger Wert|Ancienne valeur|Valor anterior|Valore precedente
New value|Uus väärtus|Станет|ახალი მნიშვნელობა|Neuer Wert|Nouvelle valeur|Valor nuevo|Nuovo valore
Apply to table|Rakenda tabelile|Применить к таблице|ცხრილში ასახვა|In Tabelle übernehmen|Appliquer au tableau|Aplicar a la tabla|Applica alla tabella
Clear value|Tühjenda väli|Очистить|გასუფთავება|Wert löschen|Effacer la valeur|Borrar valor|Cancella valore
No changes|Muudatusi pole|Без изменений|ცვლილებები არ არის|Keine Änderungen|Aucune modification|Sin cambios|Nessuna modifica
Discard edits?|Loobu muudatustest?|Отменить правки?|გაუქმდეს ცვლილებები?|Änderungen verwerfen?|Abandonner les modifications ?|¿Descartar cambios?|Scartare le modifiche?
Double-click a value to edit. Save to apply changes to the workspace.|Väärtuse muutmiseks tee topeltklõps. Salvestamine rakendab muudatused tööruumis.|Дважды нажмите на значение для правки. Сохраните изменения для применения в рабочей области.|მნიშვნელობის შესაცვლელად ორჯერ დააწკაპუნეთ. სამუშაო სივრცეში ასახვისთვის შეინახეთ ცვლილებები.|Wert zum Bearbeiten doppelklicken. Speichern übernimmt Änderungen in den Arbeitsbereich.|Double-cliquez sur une valeur pour la modifier. Enregistrez pour appliquer les changements à l’espace.|Haz doble clic en un valor para editarlo. Guarda para aplicar los cambios al espacio.|Doppio clic su un valore per modificarlo. Salva per applicare le modifiche all’area di lavoro.
Import uses slide_id. Blank cells clear existing values.|Import kasutab välja slide_id. Tühjad lahtrid kustutavad olemasolevad väärtused.|Импорт по slide_id. Пустые ячейки очищают прежние значения.|იმპორტი ეფუძნება slide_id-ს. ცარიელი უჯრები არსებულ მნიშვნელობებს შლის.|Import über slide_id. Leere Zellen löschen vorhandene Werte.|Import par slide_id. Les cellules vides effacent les valeurs existantes.|Importación por slide_id. Las celdas vacías borran valores existentes.|Importazione per slide_id. Le celle vuote cancellano i valori esistenti.
Choose a different variable name.|Vali muutujale teine nimi.|Выберите другое имя переменной.|აირჩიეთ ცვლადის სხვა სახელი.|Anderen Variablennamen wählen.|Choisissez un autre nom de variable.|Elige otro nombre de variable.|Scegli un altro nome di variabile.
Enter 2 to 64 distinct choices, one per line.|Sisesta 2–64 eri valikut, üks iga rea kohta.|Введите 2–64 разных варианта, каждый на новой строке.|შეიყვანეთ 2–64 განსხვავებული ვარიანტი, თითო ხაზზე ერთი.|2 bis 64 verschiedene Optionen zeilenweise eingeben.|Saisissez 2 à 64 choix distincts, un par ligne.|Escribe de 2 a 64 opciones distintas, una por línea.|Inserisci da 2 a 64 opzioni distinte, una per riga.
Enter a number using a decimal point.|Sisesta arv kümnendpunktiga.|Введите число с десятичной точкой.|ათწილადისათვის გამოიყენეთ წერტილი.|Zahl mit Dezimalpunkt eingeben.|Utilisez le point décimal.|Usa un punto decimal.|Usa il punto decimale.
"""

class Rows(QAbstractTableModel):
    invalid=Signal(str)
    def __init__(self,draft,t):
        super().__init__()
        self.draft=draft
        self.t=t
        self.keys=list(draft.cards)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else 3+len(self.draft.fields)

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.keys)

    def headerData(self,index,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role in (Qt.DisplayRole,Qt.ToolTipRole):
            if index<3:
                return ('slide_id',self.t('Slide'),self.t('Case'))[index]
            f=self.draft.fields[index-3]
            return f['name'] if role==Qt.DisplayRole else self.t(TYPES[f['type']])

    def flags(self,index):
        basic=super().flags(index)
        return basic|Qt.ItemIsEditable if index.column()>=3 else basic

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():
            return
        sid=self.keys[index.row()]
        card=self.draft.cards[sid]
        j=index.column()
        if j<3:
            value=(sid,card['name'],card['case'])[j]
        else:
            field=self.draft.fields[j-3]
            value=self.draft.rows[sid].get(field['name'])
            if role==Qt.TextAlignmentRole and field['type']=='number':
                return int(Qt.AlignRight|Qt.AlignVCenter)
        if role==Qt.UserRole:
            return value
        if role in (Qt.DisplayRole,Qt.EditRole,Qt.ToolTipRole):
            return _value(value)

    def setData(self,index,value,role=Qt.EditRole):
        if not index.isValid() or index.column()<3 or role!=Qt.EditRole:
            return False
        field=self.draft.fields[index.column()-3]
        try:
            v=parse(field,value)
        except ValueError as exc:
            self.invalid.emit(self.t(str(exc)))
            return False
        self.draft.assign(self.keys[index.row()],field['name'],v)
        self.dataChanged.emit(index,index)
        return True

    def reload(self):
        self.beginResetModel()
        self.endResetModel()


class Filter(QSortFilterProxyModel):
    text=''
    missing=False
    column=-1

    def filterAcceptsRow(self,i,parent):
        data=self.sourceModel()
        if self.missing:
            columns=[self.column] if self.column>=3 else range(3,data.columnCount())
            if not any(data.data(data.index(i,c))=='' for c in columns):
                return False
        if not self.text:
            return True
        columns=[self.column] if self.column>=0 else range(data.columnCount())
        return any(self.text in data.data(data.index(i,c)).casefold() for c in columns)

    def change(self,text,missing,column):
        self.beginFilterChange()
        self.text,self.missing,self.column=text.strip().casefold(),missing,column
        self.endFilterChange()


class EditCell(QStyledItemDelegate):
    def createEditor(self,parent,option,index):
        field=index.model().sourceModel().draft.fields[index.column()-3]
        if field['type']=='choice':
            combo=QComboBox(parent)
            combo.addItems(['']+field['choices'])
            return combo
        edit=QLineEdit(parent)
        edit.setMaxLength(512)
        return edit

    def setEditorData(self,editor,index):
        value=index.data(Qt.EditRole)
        if isinstance(editor,QComboBox):
            editor.setCurrentText(value)
        else:
            editor.setText(value)
            editor.selectAll()

    def setModelData(self,editor,model,index):
        text=editor.currentText() if isinstance(editor,QComboBox) else editor.text()
        model.setData(index,text)


def variable_dialog(owner,old=None):
    t=owner.t
    dialog=QDialog(owner)
    dialog.setWindowTitle(t('Edit variable' if old else 'Add variable'))
    dialog.setMinimumWidth(425)
    layout=QFormLayout(dialog)
    layout.setContentsMargins(21,19,21,19)
    layout.setVerticalSpacing(12)
    name=QLineEdit()
    name.setMaxLength(64)
    kind=QComboBox()
    for key,caption in TYPES.items():
        kind.addItem(t(caption),key)
    values=QPlainTextEdit()
    values.setFixedHeight(125)
    if old:
        name.setText(old['name'])
        kind.setCurrentIndex(kind.findData(old['type']))
        values.setPlainText('\n'.join(old.get('choices',[])))
    layout.addRow(t('Name'),name)
    layout.addRow(t('Type'),kind)
    layout.addRow(t('Choices, one per line'),values)
    def update():
        layout.setRowVisible(values,kind.currentData()=='choice')
    update()
    kind.currentIndexChanged.connect(update)
    error=label('','sub',True)
    layout.addRow(error)
    footer,bar=box('h',gap=7)
    bar.addStretch()
    bar.addWidget(button(t('Cancel'),None,dialog.reject))
    def submit():
        options=[]
        if kind.currentData()=='choice':
            options=[v.strip() for v in values.toPlainText().splitlines() if v.strip()]
        entry=dict(name=name.text().strip(),type=kind.currentData(),choices=options)
        try:
            owner.draft.define(entry,old['name'] if old else None)
        except ValueError as exc:
            error.setText(t(str(exc)))
            return
        dialog.accept()
    bar.addWidget(button(t('Save'),None,submit,'main'))
    layout.addRow(footer)
    result=dialog.exec()
    dialog.deleteLater()
    if result==QDialog.Accepted:
        owner.rebuild(name.text().strip())


class Diff(QAbstractTableModel):
    def __init__(self,draft,changes,t):
        super().__init__()
        self.draft,self.changes,self.t=draft,changes,t

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.changes)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else 5

    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role==Qt.DisplayRole:
            return self.t(('Slide','Variable','Previous value','New value','slide_id')[section])

    def data(self,index,role=Qt.DisplayRole):
        if index.isValid() and role in (Qt.DisplayRole,Qt.ToolTipRole):
            c=self.changes[index.row()]
            return (self.draft.cards[c.slide_id]['name'],c.name,_value(c.before),
                    _value(c.after) if c.after is not None else '×  '+self.t('Clear value'),c.slide_id)[index.column()]


def view(model):
    table=QTableView()
    table.setModel(model)
    table.verticalHeader().setDefaultSectionSize(38)
    table.horizontalHeader().setDefaultSectionSize(157)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setShowGrid(False)
    table.setStyleSheet('QTableView {border:1px solid #dce6e3; selection-color:#14594c; selection-background-color:#dff2e9;} QTableView::item {padding: 0 6px; border-bottom: 1px solid #edf2f1;}')
    return table


def preview(owner,changes):
    t=owner.t
    dialog=QDialog(owner)
    dialog.setWindowTitle(t('Preview changes'))
    dialog.resize(870,480)
    layout=QVBoxLayout(dialog)
    layout.setContentsMargins(20,18,20,18)
    layout.setSpacing(12)
    layout.addWidget(label(t('Preview changes')+'    ·    '+str(len(changes)),'title'))
    layout.addWidget(label(t('Import uses slide_id. Blank cells clear existing values.'),'sub',True))
    model=Diff(owner.draft,changes,t)
    table=view(model)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    layout.addWidget(table,1)
    footer,bar=box('h',gap=8)
    bar.addStretch()
    bar.addWidget(button(t('Cancel'),None,dialog.reject,'outline'))
    bar.addWidget(button(t('Apply to table'),'tick',dialog.accept,'main'))
    layout.addWidget(footer)
    accepted=dialog.exec()==QDialog.Accepted
    dialog.deleteLater()
    return accepted


class Metadata(QDialog):
    def __init__(self,win):
        super().__init__(win)
        self.win=win
        self.t=t=translator(win,LABELS)
        self.draft=Draft(win.doc)
        self.setWindowTitle(t('Slide metadata'))
        self.setMinimumSize(820,475)
        screen=win.screen().availableGeometry()
        self.resize(min(1180,screen.width()-45),min(700,screen.height()-66))
        layout=QVBoxLayout(self)
        layout.setSpacing(13)
        layout.setContentsMargins(24,18,24,18)
        title,head=box('h',gap=10)
        head.addWidget(label(t('Slide metadata'),'hero'))
        self.count=label('','badge')
        head.addWidget(self.count,0,Qt.AlignVCenter)
        head.addStretch()
        self.load=button(t('Import CSV'),'upload',self.read,'outline')
        self.export=button('CSV','export',self.write,'outline',t('Export visible rows'))
        head.addWidget(self.load)
        head.addWidget(self.export)
        head.addWidget(button(t('Add variable'),'plus',lambda:variable_dialog(self),'main'))
        layout.addWidget(title)

        self.model=Rows(self.draft,t)
        self.proxy=Filter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.UserRole)
        self.table=view(self.proxy)
        self.table.setItemDelegate(EditCell(self.table))
        self.table.horizontalHeader().setSortIndicator(-1,Qt.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.setColumnWidth(0,125)

        tools,row=box('h',(10,10,10,10),7,'well')
        self.field=QComboBox()
        self.field.setMinimumWidth(135)
        self.field.setMaximumWidth(230)
        self.filter=QLineEdit()
        self.filter.setPlaceholderText(t('Filter rows'))
        self.filter.setClearButtonEnabled(True)
        self.missing=QCheckBox(t('Missing only'))
        row.addWidget(self.field)
        row.addWidget(self.filter,1)
        row.addWidget(self.missing)
        self.edit=button('', 'pencil',lambda:variable_dialog(self,self.active()),'outline',t('Edit variable'))
        self.remove=button(t('Delete'),None,self.delete)
        row.addWidget(self.edit)
        row.addWidget(self.remove)
        layout.addWidget(tools)
        layout.addWidget(self.table,1)
        footer,bar=box('h',gap=10)
        self.note=label('', 'sub',True)
        bar.addWidget(self.note,1)
        bar.addWidget(button(t('Cancel'),None,self.reject,'outline'))
        self.save=button(t('Save'),'save',self.commit,'main')
        bar.addWidget(self.save)
        layout.addWidget(footer)

        self.model.invalid.connect(self.note.setText)
        self.model.dataChanged.connect(self.update_status)
        self.filter.textChanged.connect(self.filter_rows)
        self.field.currentIndexChanged.connect(self.filter_rows)
        self.missing.toggled.connect(self.filter_rows)
        self.rebuild()

    def rebuild(self,name=None):
        self.field.blockSignals(True)
        self.field.clear()
        self.field.addItems([self.t('All columns')]+[f['name'] for f in self.draft.fields])
        self.field.setCurrentIndex(max(0,self.field.findText(name or '')))
        self.field.blockSignals(False)
        self.model.reload()
        self.filter_rows()
        if self.field.currentIndex()>0 and self.proxy.rowCount():
            self.table.setCurrentIndex(self.proxy.index(0,self.field.currentIndex()+2))

    def active(self):
        return self.draft.fields[self.field.currentIndex()-1]

    def delete(self):
        if self.field.currentIndex() and self.win.confirm(self.t('Delete this variable and all its values?')):
            self.draft.define(None,self.active()['name'])
            self.rebuild()

    def filter_rows(self):
        pos=self.field.currentIndex()
        self.proxy.change(self.filter.text(),self.missing.isChecked(),pos+2 if pos>0 else -1)
        self.edit.setEnabled(pos>0)
        self.remove.setEnabled(pos>0)
        self.update_status()

    def update_status(self):
        self.count.setText(f'{self.proxy.rowCount()} / {len(self.draft.cards)}')
        self.load.setEnabled(bool(self.draft.fields and self.draft.cards))
        self.save.setEnabled(self.draft.dirty())
        self.export.setEnabled(bool(self.proxy.rowCount()))
        self.note.setText(self.t('Double-click a value to edit. Save to apply changes to the workspace.'))

    def visible(self):
        return [self.proxy.index(i,0).data() for i in range(self.proxy.rowCount())]

    def read(self):
        name,_=QFileDialog.getOpenFileName(self,self.t('Import CSV'),'','CSV (*.csv)')
        if not name:
            return
        try:
            path=local_path(name)
            if path.suffix.lower()!='.csv' or not path.is_file() or path.stat().st_size>MAX_IMPORT:
                raise ValueError('Choose a local CSV up to 8 MiB.')
            with path.open('rb') as f:
                changes=self.draft.preview(f.read(MAX_IMPORT+1))
            if not changes:
                self.note.setText(self.t('No changes'))
                return
            if preview(self,changes):
                self.draft.apply(changes)
                self.model.reload()
                self.update_status()
        except (ValueError,TypeError,KeyError,OSError,csv.Error) as exc:
            self.win.warn(self.t(str(exc)))

    def write(self):
        name,_=QFileDialog.getSaveFileName(self,self.t('Export visible rows'),'slide-metadata.csv','CSV (*.csv)')
        if not name:
            return
        try:
            dest=local_path(name)
            if dest.suffix.lower()!='.csv':
                raise ValueError('Choose a .csv file.')
            self.win.safe_export(str(dest),self.draft.csv(self.visible()))
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def commit(self):
        try:
            self.draft.commit()
        except ValueError as exc:
            self.win.warn(self.t(str(exc)))
            return
        self.win.mark()
        self.accept()

    def reject(self):
        if not self.draft.dirty() or self.win.confirm(self.t('Discard edits?')):
            super().reject()


def show_metadata(win):
    dialog=Metadata(win)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
