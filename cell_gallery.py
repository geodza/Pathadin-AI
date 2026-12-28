"""Inspect detected objects with stable source indices and immutable review revisions."""
from __future__ import annotations

from collections import Counter, OrderedDict
import io
import math
import zipfile

from PIL import Image
from PySide6.QtCore import Qt, QObject, Signal, QRunnable, QThreadPool, QSize
from PySide6.QtGui import QIcon, QPixmap, QColor, QPen, QPainter, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QGridLayout, QComboBox, QToolButton,
                               QScrollArea, QFileDialog, QSizePolicy)

from annotations import translator
from appearance import box, button, label, rule
from offline import local_path, data_root
import review
from slide_canvas import _qimage, _read
import workspace as ws

TEXT = """
Cell gallery|Rakugalerii|Галерея клеток|უჯრედების გალერეა|Zellgalerie|Galerie de cellules|Galería de células|Galleria cellulare
Lowest score first|Skoor ↑|Оценка ↑|ქულა ↑|Wert ↑|Score ↑|Puntuación ↑|Punteggio ↑
Highest score first|Skoor ↓|Оценка ↓|ქულა ↓|Wert ↓|Score ↓|Puntuación ↓|Punteggio ↓
Source order|Algne järjestus|Исходный порядок|წყაროს რიგი|Originalreihenfolge|Ordre d’origine|Orden original|Ordine originale
Pending|Kontrollimata|Не проверено|შესამოწმებელი|Offen|À vérifier|Pendientes|Da verificare
Confirmed|Kinnitatud|Подтверждено|დადასტურებული|Bestätigt|Confirmées|Confirmadas|Confermate
Relabelled|Muudetud|Изменён класс|შეცვლილი კლასი|Umklassifiziert|Reclassées|Reclasificadas|Riclassificate
Excluded|Välja jäetud|Исключено|გამორიცხული|Ausgeschlossen|Exclues|Excluidas|Escluse
All cells|Kõik rakud|Все клетки|ყველა უჯრედი|Alle Zellen|Toutes les cellules|Todas las células|Tutte le cellule
Select page|Vali leht|Выбрать страницу|გვერდის არჩევა|Seite auswählen|Sélectionner la page|Seleccionar página|Seleziona pagina
Clear|Tühista|Снять выбор|გასუფთავება|Auswahl aufheben|Désélectionner|Deseleccionar|Deseleziona
Selected|Valitud|Выбрано|არჩეული|Ausgewählt|Sélection|Selección|Selezione
Confirm|Kinnita|Подтвердить|დადასტურება|Bestätigen|Confirmer|Confirmar|Conferma
Exclude|Jäta välja|Исключить|გამორიცხვა|Ausschließen|Exclure|Excluir|Escludi
Show on slide|Näita preparaadil|Показать на стекле|სლაიდზე ჩვენება|Im Schnitt zeigen|Voir sur la lame|Ver en la lámina|Mostra sul vetrino
No matching cells|Sobivaid rakke ei leitud|Нет подходящих клеток|უჯრედები არ მოიძებნა|Keine passenden Zellen|Aucune cellule correspondante|No hay coincidencias|Nessuna corrispondenza
Discard unsaved decisions?|Kas loobuda salvestamata otsustest?|Отменить несохранённые решения?|გაუქმდეს შენახვის გარეშე?|Änderungen verwerfen?|Abandonner les décisions non enregistrées ?|¿Descartar cambios sin guardar?|Scartare le modifiche?
Other class|Muu klass|Другой класс|სხვა კლასი|Andere Klasse|Autre classe|Otra clase|Altra classe
Complete the review before training export.|Enne treeningandmete eksporti lõpeta kontroll.|Завершите проверку перед экспортом обучающей выборки.|დაასრულეთ შემოწმება ექსპორტამდე.|Vor dem Trainingsexport alle Zellen prüfen.|Vérifiez toutes les cellules avant l’export pour entraînement.|Revise las células antes de exportar el conjunto de entrenamiento.|Completa la revisione prima di esportare i dati di addestramento.
Previous page|Eelmine leht|Предыдущая страница|წინა გვერდი|Vorherige Seite|Page précédente|Página anterior|Pagina precedente
Next page|Järgmine leht|Следующая страница|შემდეგი გვერდი|Nächste Seite|Page suivante|Página siguiente|Pagina successiva
Wider context|Laiem vaade|Шире поле обзора|უფრო ფართო ველი|Größeres Umfeld|Champ élargi|Campo ampliado|Campo ampliato
"""
PAGE = 12
STATES = ("Pending", "Confirmed", "Relabelled", "Excluded")


def available(result):
    if not result:
        return False
    if "gallery" in result.get("details", {}):
        return True
    return bool(result.get("points")) and (result.get("method") != "model"
                                          or "label_indices" in result["details"])


def validate_revision(item, history):
    """Reconstruct the original index of every retained and excluded point."""
    def require(ok):
        if not ok:
            raise ValueError("Invalid cell gallery revision.")

    d = item["details"]
    g = d["gallery"]
    require(isinstance(g, dict) and type(g["version"]) is int and g["version"] == 1)
    source = history[d["source_id"]]
    parent = history[g["parent_id"]]
    require(item["method"] == "observation" and item["engine"] == "review/1"
            and available(source) and "gallery" not in source["details"])
    require(parent is source or ("gallery" in parent["details"]
                                 and parent["details"]["source_id"] == source["id"]))
    require(all(item.get(k) == source.get(k) for k in
                ("region_id", "slide_id", "signature", "rect", "info", "polygon", "holes")))
    require(d["source_method"] == source["method"] and d["source_engine"] == source["engine"]
            and d["source_time"] == source["time"])
    original, _ = review.labels_for(source)
    n = len(original)
    kept, excluded = d["source_indices"], d["removed_source_indices"]
    checked = g["confirmed_indices"]
    for seq in (kept, excluded, checked):
        require(isinstance(seq, list) and all(type(i) is int and 0 <= i < n for i in seq)
                and seq == sorted(set(seq)))
    require(sorted(kept + excluded) == list(range(n)) and set(checked).issubset(kept))
    require(d["source_labels"] == original and len(kept) == len(d["labels"]) == len(item["points"])
            and item["points"] == [source["points"][i] for i in kept])
    require(len(excluded) == len(g["excluded_labels"]))
    for labels in (d["labels"], g["excluded_labels"]):
        require(isinstance(labels, list) and all(isinstance(s, str) and s.strip()
                and len(s) <= 8192 and "\0" not in s for s in labels))
    checked = set(checked)
    require(all(i in checked or text == original[i] for i, text in zip(kept, d["labels"])))
    require(d["class_counts"] == dict(Counter(d["labels"])) and d["point_count"] == len(kept)
            and item["metrics"] == {"Reviewed count":len(kept), "Confirmed":len(checked),
                                     "Excluded":len(excluded), "Pending":len(kept)-len(checked)})


class GalleryLayer(review.Layer):
    """Use exact row identities. Two predictions may have the same location."""
    def __init__(self, source, parent=None):
        super().__init__(source)
        self.parent = parent or source
        self.labels = self.original.copy()
        self.confirmed, self.excluded = set(), set()
        self.scores = source["details"]["scores"] if source["method"] == "model" else None
        if parent is not None and "gallery" in parent["details"]:
            d = parent["details"]
            g = d["gallery"]
            self.confirmed.update(g["confirmed_indices"])
            self.excluded.update(d["removed_source_indices"])
            for i, name in zip(d["source_indices"], d["labels"]):
                self.labels[i] = name
            for i, name in zip(d["removed_source_indices"], g["excluded_labels"]):
                self.labels[i] = name
            for name in dict.fromkeys(self.labels):
                self._add_class(name)
            self._sync()

    def _add_class(self, name):
        if name not in self.palette:
            self.classes.append(name)
            self.palette[name] = review.COLORS[len(self.palette) % len(review.COLORS)]

    def _sync(self):
        self.rows = [review.Mark(x, y, self.labels[i], i)
                     for i, (x, y) in enumerate(self.source["points"]) if i not in self.excluded]

    def state(self, i):
        if i in self.excluded:
            return "Excluded"
        if i not in self.confirmed:
            return "Pending"
        return "Confirmed" if self.labels[i] == self.original[i] else "Relabelled"

    def status(self, row):
        state = self.state(row.source)
        return "relabeled" if state == "Relabelled" else state.lower()

    def order(self, state=None, name=None, sort="low"):
        ids = [i for i, key in enumerate(self.labels)
               if (not name or key == name) and (not state or self.state(i) == state)]
        if self.scores is not None and sort in ("low", "high"):
            ids.sort(key=self.scores.__getitem__, reverse=sort == "high")
        return ids

    def change_many(self, indices, operation, label=None):
        if operation not in ("confirm", "exclude", "relabel"):
            raise ValueError("Invalid action.")
        if operation == "relabel":
            if not isinstance(label, str) or not label.strip() or "\0" in label or len(label) > 200:
                raise ValueError("Invalid class.")
        ids = sorted(set(indices))
        if not ids or any(i < 0 or i >= len(self.labels) for i in ids):
            return False
        group = []
        for i in ids:
            before = self.labels[i], i in self.confirmed, i in self.excluded
            after = label if operation == "relabel" else before[0], operation != "exclude", operation == "exclude"
            if before != after:
                group.append((i, *before))
                self._set(i, *after)
        if not group:
            return False
        if operation == "relabel":
            self._add_class(label)
        self.history.append(group)
        self._sync()
        return True

    def _set(self, i, name, checked, excluded):
        self.labels[i] = name
        (self.confirmed.add if checked else self.confirmed.discard)(i)
        (self.excluded.add if excluded else self.excluded.discard)(i)

    def undo(self):
        if self.history:
            for old in self.history.pop():
                self._set(*old)
            self._sync()

    def record(self, card, region, notes=""):
        item = super().record(card, region, notes)
        d = item["details"]
        d["gallery"] = dict(version=1, parent_id=self.parent["id"],
                            confirmed_indices=sorted(self.confirmed),
                            excluded_labels=[self.labels[i] for i in d["removed_source_indices"]])
        item["metrics"].update({"Confirmed":len(self.confirmed), "Excluded":len(self.excluded),
                                "Pending":len(self.rows)-len(self.confirmed)})
        return item

    def export(self, slide, kind):
        if kind == "csv":
            # Include excluded rows in the decision log without changing training points.
            rows = self.rows
            try:
                self.rows = [review.Mark(x, y, self.labels[i], i)
                             for i, (x,y) in enumerate(self.source["points"])]
                return review.export_bytes(self, slide, kind)
            finally:
                self.rows = rows
        if kind == "zip" and (not self.rows or len(self.confirmed) != len(self.rows)):
            raise ValueError("Complete the review before training export.")
        with slide.lock:
            data = review.export_bytes(self, slide, kind)
        if kind == "zip":
            output = io.BytesIO(data)
            with zipfile.ZipFile(output, "a", zipfile.ZIP_DEFLATED) as z:
                z.writestr("decisions.csv", self.export(slide, "csv"))
            return output.getvalue()
        return data


def crop_box(source, index, factor=1):
    """Sample a square physical context at calibrated scales, capped to 1024 px per axis."""
    x,y = source["points"][index]
    spacing = source["info"]["mpp"]
    if all(spacing):
        width, height = (min(1024, max(24, round(24 * factor / step))) for step in spacing)
    else:
        width = height = 112 * factor
    return [math.floor(x-width/2), math.floor(y-height/2), width, height]


def thumbnail(slide, rect):
    """Read just this crop and pad clipped borders, preserving point alignment."""
    x,y,w,h = rect
    left, top = max(x,0), max(y,0)
    right, bottom = min(x+w,slide.dimensions[0]), min(y+h,slide.dimensions[1])
    ix,iy = round((left-x)*128/w), round((top-y)*128/h)
    size = max(1,round((right-left)*128/w)), max(1,round((bottom-top)*128/h))
    with slide.lock:
        rgb = _read(slide, [left,top,right-left,bottom-top], size)
    img = Image.new("RGB",(128,128),"white")
    img.paste(rgb,(ix,iy))
    return _qimage(img)


class _Signals(QObject):
    ready = Signal(int, object, str)


class _Load(QRunnable):
    def __init__(self, owner, token, items):
        super().__init__()
        self.owner, self.token, self.items = owner, token, items

    def run(self):
        dlg = self.owner
        try:
            ws.check_source(dlg.card)
            images = {}
            for i, rect in self.items:
                if self.token != dlg.token:
                    return
                images[i] = thumbnail(dlg.slide, rect)
            ws.check_source(dlg.card)
            dlg.events.ready.emit(self.token, images, "")
        except Exception as exc:
            dlg.events.ready.emit(self.token, {}, str(exc) or type(exc).__name__)


def _check_anchor(win, result):
    if (win.card is None or win.region is None or win.slide is None
            or win.card["id"] != result["slide_id"] or win.region["id"] != result["region_id"]
            or win.card["stamp"] != result["signature"]
            or any(win.region.get(k) != result.get(k) for k in ("rect","polygon","holes"))
            or ws.by_id(win.doc["results"],result["id"]) is not result):
        raise ValueError("Select a region")
    ws.check_source(win.card)


def _small_combo():
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(5)
    return combo


class Gallery(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.card, self.slide, self.result = win, win.card, win.slide, win.result
        _check_anchor(win, self.result)
        source = self.result
        if "gallery" in self.result["details"]:
            history = {s["id"]:s for s in win.doc["results"] if s is not self.result}
            validate_revision(self.result, history)
            source = history[self.result["details"]["source_id"]]
        self.layer = GalleryLayer(source, self.result)
        self.t = t = translator(win,review.TEXT.rstrip() + TEXT)
        self.names = {}
        if source["details"].get("detection_filter",{}).get("profile") == "testisai-pyramid-9":
            from ready_tab import class_rows
            from ready_models import V9_LABELS
            self.names = dict(zip(V9_LABELS, (name for name,_,_ in class_rows(win,source["details"]))))
        self.page, self.token = 0, 0
        self.cache = OrderedDict()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.events = _Signals(self)
        self.events.ready.connect(self._receive, Qt.QueuedConnection)
        self.ready = self.saved = False
        self.setWindowTitle(t("Cell gallery"))
        screen = win.screen().availableGeometry()
        self.resize(max(820,min(1120,screen.width()-48)),max(590,min(725,screen.height()-75)))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18,14,18,14)
        outer.setSpacing(10)
        head,h = box("h",gap=12)
        h.addWidget(label(t("Cell gallery"),"hero"))
        h.addWidget(label(len(self.layer.labels),"badge"),0,Qt.AlignVCenter)
        from actions import METHODS
        title = source["details"].get("manifest",{}).get("name",win.t(METHODS[source["method"]][0]))
        context = title + "   /   " + source["region_name"]
        field = label(self.fontMetrics().elidedText(context,Qt.ElideRight,305),"sub")
        field.setToolTip(context)
        field.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        h.addWidget(field,1)
        self.jump = button(t("Show on slide"),"fit",self.locate,"outline")
        h.addWidget(self.jump)
        outer.addWidget(head)
        outer.addWidget(rule())
        main, body = box("h",gap=16)
        outer.addWidget(main,1)
        left, col = box(gap=8)
        body.addWidget(left,1)
        filters,h = box("h",gap=6)
        self.sort, self.category, self.state = _small_combo(),_small_combo(),_small_combo()
        if self.layer.scores is not None:
            self.sort.addItem(t("Lowest score first"),"low")
            self.sort.addItem(t("Highest score first"),"high")
        self.sort.addItem(t("Source order"),"source")
        self.category.addItem(t("All classes"),None)
        for key in self.layer.classes:
            self.category.addItem(self.name(key),key)
        self.state.addItem(t("All cells"),None)
        for state in STATES:
            self.state.addItem(t(state),state)
        if len(self.layer.confirmed) < len(self.layer.rows):
            self.state.setCurrentIndex(1)
        for widget in (self.sort,self.category,self.state):
            widget.setToolTip(widget.currentText())
            widget.currentTextChanged.connect(widget.setToolTip)
            widget.currentIndexChanged.connect(self.reset)
            h.addWidget(widget,1)
        self.wide = button("2×",None,self.zoom_context,"small")
        self.wide.setCheckable(True)
        self.wide.setToolTip(t("Wider context"))
        h.addWidget(self.wide)
        col.addWidget(filters)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.tiles = []
        for i in range(PAGE):
            b = QToolButton()
            b.setObjectName("cellTile")
            b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
            b.setMinimumSize(88,92)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCursor(Qt.PointingHandCursor)
            b.setCheckable(True)
            b.clicked.connect(self.selection)
            b.setStyleSheet("""
                QToolButton {font-size:12px;border:1px solid rgba(95,146,139,92);border-radius:7px;margin:2px;}
                QToolButton:hover {border:1px solid #29a995;}
                QToolButton:checked {border:2px solid #0ba587;background:rgba(66,184,158,45);}
            """)
            self.tiles.append(b)
            grid.addWidget(b,i//4,i%4)
        for i in range(3):
            grid.setRowStretch(i,1)
        for i in range(4):
            grid.setColumnStretch(i,1)
        self.empty = label(t("No matching cells"),"title",True)
        self.empty.setAlignment(Qt.AlignCenter)
        grid.addWidget(self.empty,0,0,3,4)
        col.addLayout(grid,1)
        pager,h = box("h",gap=5)
        self.select_page = button(t("Select page"),"tick",self.pick_all,"small")
        h.addWidget(self.select_page)
        h.addStretch()
        self.prev = button("‹",None,lambda:self.move_page(-1),"outline",t("Previous page"))
        self.next = button("›",None,lambda:self.move_page(1),"outline",t("Next page"))
        self.pager = label("", "tag")
        for w in (self.prev,self.pager,self.next):
            h.addWidget(w)
        col.addWidget(pager)
        side, controls = box("v",(13,13,13,10),8,"well")
        side.setFixedWidth(286)
        body.addWidget(side)
        self.summary = label("","section",True)
        self.pending = label("","sub",True)
        controls.addWidget(self.summary)
        controls.addWidget(self.pending)
        controls.addWidget(rule())
        self.selection_count = label("","section")
        controls.addWidget(self.selection_count)
        self.accept_cells = button(t("Confirm"),"tick",lambda:self.apply("confirm"),"main")
        self.exclude = button(t("Exclude"),"hidden",lambda:self.apply("exclude"),"outline")
        controls.addWidget(self.accept_cells)
        controls.addWidget(self.exclude)
        controls.addWidget(label(t("Relabel")+"    ·    "+t("Original")+" → "+t("Reviewed count"),"tag",True))
        self.classes_widget, self.classes = box(gap=4)
        self.class_buttons = {}
        self.initial = Counter(self.layer.original)
        area = QScrollArea()
        area.setStyleSheet("QScrollArea > QWidget > QWidget {background: transparent;}")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(self.classes_widget)
        controls.addWidget(area,1)
        self.other = button(t("Other class"),"plus",self.other_class,"small")
        controls.addWidget(self.other)
        self.undo = button(t("Undo last"),"back",self.undo_last,"outline")
        controls.addWidget(self.undo)
        self.shortcut = QShortcut(QKeySequence.Undo,self)
        self.shortcut.activated.connect(self.undo_last)
        self.message = label("", "muted",True)
        outer.addWidget(self.message)
        bottom,h = box("h",gap=6)
        for kind,name in (("csv","CSV"),("geojson","GeoJSON"),("zip","ZIP")):
            btn = button(name,"export",lambda fmt=kind:self.export(fmt),"small")
            h.addWidget(btn)
            if kind == "zip":
                self.training = btn
        h.addStretch()
        h.addWidget(button(t("Cancel"),None,self.reject))
        self.save = button(t("Save new result"),"tick",self.save_revision,"main")
        h.addWidget(self.save)
        outer.addWidget(bottom)
        self.refresh()

    def name(self,key):
        return self.names.get(key,key)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,"tiles"):
            side=max(40,min(128,(self.height()-210)//3-58,(self.width()-374)//4-10))
            for b in self.tiles:
                b.setIconSize(QSize(side,side))
            if self.ready:
                for i,b in zip(self.indices,self.tiles):
                    self.caption(i,b)

    def reset(self):
        self.page = 0
        self.refresh()

    def move_page(self, delta):
        self.page += delta
        self.refresh()

    def zoom_context(self):
        self.cache.clear()
        self.refresh()

    def refresh(self):
        layer = self.layer
        ids = layer.order(self.state.currentData(),self.category.currentData(),self.sort.currentData())
        n = len(ids)
        self.page = min(max(0,self.page),max(0,(n-1)//PAGE))
        start = self.page*PAGE
        self.indices = ids[start:start+PAGE]
        self.empty.setVisible(not n)
        self.pager.setText(f"{start+1 if n else 0}–{start+len(self.indices)}  /  {n}")
        self.prev.setEnabled(self.page>0)
        self.next.setEnabled(start+PAGE<n)
        before, after = len(layer.labels), len(layer.rows)
        remaining = after - len(layer.confirmed)
        self.summary.setText(f"{self.t('Original')}    {before}  →  {after}")
        self.pending.setText(f"{self.t('Pending')}  {remaining}   ·   {self.t('Excluded')}  {len(layer.excluded)}")
        self.undo.setEnabled(bool(layer.history))
        self.save.setEnabled(bool(layer.history))
        self.training.setEnabled(not remaining and after>0)
        self.training.setToolTip(self.t("Complete the review before training export.") if remaining else self.t("Training data"))
        current = Counter(p.label for p in layer.rows)
        for key in layer.classes[:32]:
            if key not in self.class_buttons:
                b = button("",None,lambda name=key:self.apply("relabel",name),"small")
                b.setStyleSheet("text-align:left;")
                tile = QPixmap(12,12)
                tile.fill(QColor(layer.palette[key]))
                b.setIcon(QIcon(tile))
                self.class_buttons[key]=b
                self.classes.addWidget(b)
            b = self.class_buttons[key]
            name = self.name(key)
            counts=f"   {self.initial[key]} → {current[key]}"
            width=max(72,210-b.fontMetrics().horizontalAdvance(counts))
            b.setText(b.fontMetrics().elidedText(name,Qt.ElideRight,width).replace("&","&&")+counts)
            b.setToolTip(name)
        self.token += 1
        self.pool.clear()
        self.ready = False
        self.message.setText(self.t("Running…") if n else "")
        for i,b in enumerate(self.tiles):
            b.setChecked(False)
            b.setEnabled(False)
            b.setVisible(i<len(self.indices))
            b.setIcon(QIcon())
            b.setText("")
        self.selection()
        if not n:
            self.ready = True
            return
        factor = 2 if self.wide.isChecked() else 1
        pending = [(i,crop_box(layer.source,i,factor)) for i in self.indices if i not in self.cache]
        self.pool.start(_Load(self,self.token,pending))

    def _receive(self,token,images,error):
        if self.token != token:
            return
        self.message.setText(error)
        if error:
            return
        self.cache.update(images)
        for i,b in zip(self.indices,self.tiles):
            self.cache.move_to_end(i)
            image = QPixmap.fromImage(self.cache[i])
            painter = QPainter(image)
            painter.setRenderHint(QPainter.Antialiasing)
            color = self.layer.palette[self.layer.labels[i]]
            for ink,width in (("#ffffff",4),(color,2)):
                painter.setPen(QPen(QColor(ink),width))
                for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)):
                    painter.drawLine(64+dx*8,64+dy*8,64+dx*15,64+dy*15)
            painter.end()
            b.setIcon(QIcon(image))
            self.caption(i,b)
            b.setEnabled(True)
        while len(self.cache) > 4*PAGE:
            self.cache.popitem(last=False)
        self.ready = True
        self.selection()

    def caption(self,i,b):
        desc = self.name(self.layer.labels[i])
        mark = self.t(self.layer.state(i))
        score = f"   ·   {self.layer.scores[i]:.3f}" if self.layer.scores is not None else ""
        state = ("●  " if i in self.layer.confirmed else "×  " if i in self.layer.excluded else "")
        short = b.fontMetrics().elidedText(state+desc,Qt.ElideRight,max(72,b.width()-13))
        b.setText(f"{short.replace('&','&&')}\n#{i+1}{score}")
        b.setToolTip(f"{desc}\n{mark}   ·   #{i+1}{score}")

    def selected(self):
        return [i for i,b in zip(self.indices,self.tiles) if b.isChecked()]

    def pick_all(self):
        value = len(self.selected()) != len(self.indices)
        for b in self.tiles[:len(self.indices)]:
            b.setChecked(value)
        self.selection()

    def selection(self):
        n = len(self.selected())
        self.select_page.setText(self.t("Clear" if n and n==len(self.indices) else "Select page"))
        self.select_page.setEnabled(self.ready and bool(self.indices))
        self.selection_count.setText(f"{self.t('Selected')}   {n}")
        self.jump.setEnabled(n==1)
        for w in (self.accept_cells,self.exclude,self.other,*self.class_buttons.values()):
            w.setEnabled(n>0)

    def apply(self,action,name=None):
        try:
            if self.ready and self.layer.change_many(self.selected(),action,name):
                if name is not None and self.category.findData(name)<0:
                    self.category.addItem(name,name)
                self.refresh()
        except ValueError as exc:
            self.win.warn(self.t(str(exc)))

    def other_class(self):
        name = self.win.input(self.t("Relabel"),self.t("Class"))
        if name:
            self.apply("relabel",name)

    def undo_last(self):
        self.layer.undo()
        self.refresh()

    def _check(self):
        if self.win.slide is not self.slide or self.win.result is not self.result:
            raise ValueError("Select a region")
        _check_anchor(self.win,self.result)

    def save_revision(self):
        if not self.layer.history:
            return False
        old = self.win.method
        try:
            self._check()
            item = self.layer.record(self.card,self.win.region)
            self.win.method = "observation"
            self.win.record(item)
            if ws.by_id(self.win.doc["results"],item["id"]) is None:
                self.win.method = old
                return False
            self.saved = True
            self.win.choose(item["region_id"],result=item)
            self.accept()
            return True
        except Exception as exc:
            self.win.method = old
            self.win.warn(self.t(str(exc)))
            return False

    def export(self,kind):
        filename,_ = QFileDialog.getSaveFileName(self,self.t("Cell gallery"),f"cells.{kind}",
                                                  f"{kind.upper()} (*.{kind})")
        if not filename:
            return
        try:
            path = local_path(filename)
            if path.suffix.lower()!="."+kind or path.is_relative_to(data_root()/"models"):
                raise ValueError("Choose a new export name.")
            self._check()
            data = self.layer.export(self.slide,kind)
            self._check()
            ws.write(path,data,self.win.doc)
            self.message.setText(self.t("Saved")+"   ·   "+path.name)
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def locate(self):
        ids = self.selected()
        if len(ids)!=1:
            return
        rect = crop_box(self.layer.source,ids[0],4)
        if self.layer.history:
            if not self.win.confirm(self.t("Save new result")+"?") or not self.save_revision():
                return
        else:
            self.accept()
        self.win.page(0)
        self.win.canvas.focus_rect(rect,.78)

    def reject(self):
        if self.layer.history and not self.saved and not self.win.confirm(self.t("Discard unsaved decisions?")):
            return
        super().reject()

    def done(self, result):
        self.token += 1
        self.pool.clear()
        self.pool.waitForDone()
        super().done(result)


def open_gallery(win):
    if not available(win.result) or not win.region or not win.slide or not win.idle():
        return
    dialog = None
    try:
        dialog = Gallery(win)
        dialog.exec()
    except Exception as exc:
        win.warn(str(exc))
    finally:
        if dialog is not None:
            dialog.deleteLater()
