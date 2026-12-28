"""Assign an immutable result's cell centres to selected structures in one slide."""
from __future__ import annotations

import csv
import io
import math
from collections import Counter, defaultdict
from copy import deepcopy

import numpy as np
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPainterPath, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog,
                               QHeaderView, QTableWidget, QTableWidgetItem, QVBoxLayout)
import workspace as ws
from annotations import rings_of, translator, validate_geometry
from appearance import box, button, label
from pathadinai.protocol import digest
from review import labels_for
from slide_canvas import SlideCanvas

ENGINE = "compartments/1"
LIMIT = 512
RULE = "level-0 centre; unique only; source-clipped area minus other selected structures"


def available(result):
    if not result:
        return False
    details = result.get("details") or {}
    return bool(result.get("points") or result.get("engine") in (ENGINE, "review/1")
                or (result.get("method") == "model" and "label_indices" in details)
                or (result.get("method") == "stain" and "intensities" in details))


def _matches(a, b):
    return all(a.get(k) == b.get(k) for k in
               ("rect", "polygon", "holes", "region_id", "signature", "slide_id", "info"))


def _check(card, source):
    region = ws.by_id(card["regions"], source["region_id"])
    if (not region or not available(source) or source["engine"] == ENGINE
            or not _matches(ws.snapshot(card, region), source)):
        raise ValueError("Check slide and region")


def _classes(source):
    names, classes = labels_for(source)
    if len(names) != len(source["points"]) or any(not isinstance(n, str) for n in names):
        raise ValueError("Invalid point labels")
    return names, list(dict.fromkeys([*classes, *names]))


def _fingerprint(source, names):
    return digest([source["id"], source["engine"], source["points"], names,
                   source["details"].get("manifest"), source["details"].get("detection_filter")])


def _path(region, origin):
    path = QPainterPath()
    for ring in rings_of(region):
        path.addPolygon(QPolygonF([QPointF(x-origin[0], y-origin[1]) for x, y in ring]))
        path.closeSubpath()
    path.setFillRule(Qt.OddEvenFill)
    return path


def _area(path):
    """Integrate horizontal chords of a clipped polygon, independent of ring direction.

    After path Boolean operations, edges of each simple subpath are linear
    between consecutive vertex heights. Their midpoint width integrates exactly
    over that interval. Parity handles holes and disconnected components.
    """
    starts, ends = defaultdict(list), defaultdict(list)
    k = 0
    for polygon in path.toSubpathPolygons():
        a = polygon[-1]
        for b in polygon:
            if a.y() != b.y():
                u, v = (a, b) if a.y() < b.y() else (b, a)
                starts[u.y()].append((k, (u.x(), u.y(), (v.x()-u.x())/(v.y()-u.y()))))
                ends[v.y()].append(k)
                k += 1
            a = b
    active = {}
    total = prev = 0.0
    for y in sorted(starts.keys() | ends.keys()):
        if active:
            mid = (y + prev) / 2
            xs = sorted(x + slope * (mid-y0) for x, y0, slope in active.values())
            if len(xs) % 2:
                raise ValueError("Invalid contour")
            total += sum(xs[i+1]-xs[i] for i in range(0, len(xs), 2)) * (y-prev)
        for key in ends[y]:
            del active[key]
        active.update(starts[y])
        prev = y
    return total


def _inside(region, x, y):
    """Half-open bounding box and the same even-odd rule as the slide viewer."""
    left, top, w, h = region["rect"]
    subset = np.flatnonzero((x >= left) & (x < left+w) & (y >= top) & (y < top+h))
    if not len(subset) or not region.get("polygon"):
        return subset
    subset = subset[np.argsort(y[subset])]
    xs, ys = x[subset], y[subset]
    hit = np.zeros(len(subset), dtype=bool)
    for ring in rings_of(region):
        x0, y0 = ring[-1]
        for x1, y1 in ring:
            if y0 != y1:
                a = ys.searchsorted(min(y0, y1))
                b = ys.searchsorted(max(y0, y1))
                if b > a:
                    hit[a:b] ^= xs[a:b] < x1 + (x0-x1)*(ys[a:b]-y1)/(y0-y1)
            x0, y0 = x1, y1
    return subset[hit]


def _snapshot(region, lookup):
    snap = {k:deepcopy(region[k]) for k in
            ("id", "rect", "name", "polygon", "holes", "color", "label", "revision_of", "tubule")
            if k in region}
    # Revisions can retain only the original class and a link to their parent.
    seen = set()
    while "tubule" not in snap and region.get("revision_of") in lookup:
        if region["id"] in seen:
            break
        seen.add(region["id"])
        region = lookup[region["revision_of"]]
        if "tubule" in region:
            snap["tubule"] = deepcopy(region["tubule"])
    return snap


def _overlap(a, b):
    x,y,w,h = a
    X,Y,W,H = b
    return x < X+W and X < x+w and y < Y+H and Y < y+h


def candidates(card, source):
    _check(card, source)
    lookup = {r["id"]:r for r in card["regions"]}
    return [_snapshot(r, lookup) for r in card["regions"]
            if r["id"] != source["region_id"] and _overlap(r["rect"], source["rect"])]


def _summarize(source, parents):
    if not 1 <= len(parents) <= LIMIT or len(set(r["id"] for r in parents)) != len(parents):
        raise ValueError("Select 1–512 structures")
    names, classes = _classes(source)
    if len(classes) > 256:
        raise ValueError("Use up to 256 cell classes.")
    x, y = np.asarray(source["points"], dtype=np.float64).reshape(-1, 2).T
    if len(_inside(source, x, y)) != len(names):
        raise ValueError("Check slide and region")
    owner = np.zeros(len(x), dtype=np.int32)
    sx, sy = source["info"]["mpp"]
    calibrated = bool(sx and sy)
    factor = sx*sy if calibrated else 1.0
    source_path = _path(source, source["rect"])
    dims = source["info"]["dimensions"]
    paths = []
    for i, shape in enumerate(parents, 1):
        if shape["id"] == source["region_id"] or not _overlap(shape["rect"], source["rect"]):
            raise ValueError("Check slide and region")
        ws.bounds(shape["rect"], dims)
        validate_geometry(shape, dims)
        poly = _path(shape, source["rect"])
        paths.append(poly.intersected(source_path))
        indices = _inside(shape, x, y)
        owner[indices] = np.where(owner[indices] == 0, i, -1)

    counters = defaultdict(Counter)
    for k, name in zip(owner.tolist(), names):
        counters[k][name] += 1
    rows = []
    for i, (shape, path) in enumerate(zip(parents, paths)):
        area = ws.pixel_area(shape)
        covered = min(area, _area(path))
        unique = path
        for j, other in enumerate(paths):
            if unique.isEmpty():
                break
            if i != j and unique.boundingRect().intersects(other.boundingRect()):
                unique = unique.subtracted(other)
        exclusive = min(covered, _area(unique))
        counts = counters[i+1]
        n = sum(counts.values())
        if area <= 0 or (n and exclusive <= 0):
            raise ValueError("Invalid contour")
        rows.append(dict(structure=shape, count=n, counts=dict(counts),
                         area=area*factor, covered_area=covered*factor,
                         exclusive_area=exclusive*factor,
                         equivalent_diameter=math.sqrt(4*area*factor/math.pi),
                         density=n*(1_000_000 if calibrated else 1)/(exclusive*factor)
                                 if exclusive > 0 else None,
                         partial=bool(shape.get("tubule", {}).get("partial"))
                                 or covered < area - 1e-7,
                         overlap=exclusive < covered - 1e-7))
    return dict(source_id=source["id"], fingerprint=_fingerprint(source, names),
                rule=RULE, units="µm" if calibrated else "px", classes=classes, rows=rows,
                owners=owner.tolist(), assigned=int((owner > 0).sum()),
                ambiguous=int((owner < 0).sum()), unassigned=int((owner == 0).sum()))


def compute(card, source, parents):
    """Each parent must be an unmodified slide annotation, not a foreign geometry."""
    _check(card, source)
    lookup = {r["id"]:r for r in card["regions"]}
    snapshots = []
    for original in parents:
        live = lookup.get(original["id"])
        if live is None:
            raise ValueError("Check slide and region")
        snap = _snapshot(live, lookup)
        if original != live and original != snap:
            raise ValueError("Check slide and region")
        snapshots.append(snap)
    return _summarize(source, snapshots)


def _metrics(report):
    return {"Structures":len(report["rows"]), "Assigned":report["assigned"],
            "Ambiguous":report["ambiguous"], "Unassigned":report["unassigned"]}


def result(card, source, report):
    _check(card, source)
    region = ws.by_id(card["regions"], source["region_id"])
    return dict(id=ws.uid(), time=ws.now(), method="observation", engine=ENGINE,
                **ws.snapshot(card, region), metrics=_metrics(report), points=[],
                details=dict(point_count=0, feature="Assigned", value=str(report["assigned"]),
                             unit="", source_id=source["id"], structure_report=deepcopy(report),
                             checksum=digest(report)))


def validate_links(item, history):
    """Preserve historical structure outlines independently of later live edits."""
    d = item["details"]
    report = d["structure_report"]
    source = history[d["source_id"]]
    if (not _matches(item, source) or not available(source) or source["engine"] == ENGINE
            or d["feature"] != "Assigned" or item["points"] or report["source_id"] != source["id"]
            or d["value"] != str(report["assigned"]) or _metrics(report) != item["metrics"]
            or not 1 <= len(report["rows"]) <= LIMIT or report["rule"] != RULE
            or len(report["owners"]) != len(source["points"]) or digest(report) != d["checksum"]
            or _fingerprint(source, _classes(source)[0]) != report["fingerprint"]):
        raise ValueError("Invalid structure analysis.")


def _record(source, report):
    d = source["details"]
    return dict(slide_id=source["slide_id"], slide_signature=source["signature"],
                region_id=source["region_id"], source_result=source["id"], source_engine=source["engine"],
                review_of=d.get("source_id",""), model_id=d.get("manifest",{}).get("id",""),
                threshold=d.get("detection_filter",{}).get("minimum_score",""),
                mpp_x=source["info"]["mpp"][0], mpp_y=source["info"]["mpp"][1],
                frame=source["info"]["coordinate_frame"], rule=report["rule"], analysis=digest(report))


def _csv(records):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    for i, row in enumerate(records):
        if i == 0:
            writer.writerow(row.keys())
        writer.writerow(["'"+s if isinstance(s, str) and s.lstrip().startswith(("=","+","-","@"))
                         else s for s in row.values()])
    return stream.getvalue().encode("utf-8-sig")


def summary_csv(source, report):
    common = _record(source, report)
    common.update(units=report["units"], density_units="cells/mm²" if report["units"] == "µm" else "cells/px²",
                  assigned=report["assigned"], ambiguous=report["ambiguous"], unassigned=report["unassigned"])
    def records():
        for r in report["rows"]:
            s = r["structure"]
            tubule = s.get("tubule", {})
            for name in report["classes"] or [""]:
                count = r["counts"].get(name, 0)
                density = count * (1_000_000 if report["units"] == "µm" else 1)
                yield dict(**common, structure_id=s["id"], structure_name=s["name"],
                           structure_class=s.get("label",""), shape_digest=digest(s),
                           revision_of=s.get("revision_of",""), outline_result=tubule.get("source_id",""),
                           outline_model=tubule.get("model_id",""), outline_channel=tubule.get("channel",""),
                           outline_threshold_percent=tubule.get("threshold",""),
                           x_px=s["rect"][0], y_px=s["rect"][1], width_px=s["rect"][2], height_px=s["rect"][3],
                           partial=int(r["partial"]), overlap=int(r["overlap"]),
                           full_area=r["area"], covered_area=r["covered_area"], exclusive_area=r["exclusive_area"],
                           equivalent_diameter=r["equivalent_diameter"], total_cells=r["count"], density=r["density"],
                           class_density=density/r["exclusive_area"] if r["exclusive_area"] else None,
                           cell_class=name, class_count=count, class_fraction=count/r["count"] if r["count"] else None)
    return _csv(records())


def points_csv(source, report):
    common = _record(source, report)
    names = _classes(source)[0]
    original = source["details"].get("source_indices")
    def records():
        for i, ((x, y), name, k) in enumerate(zip(source["points"], names, report["owners"])):
            s = report["rows"][k-1]["structure"] if k > 0 else None
            yield dict(**common, index=i, review_source_index=original[i] if original else "",
                       x_px=x, y_px=y, cell_class=name,
                       assignment="assigned" if s else "ambiguous" if k < 0 else "unassigned",
                       structure_id=s["id"] if s else "", structure_name=s["name"] if s else "")
    return _csv(records())

TEXT = """
Cells by structure|Rakud struktuuride kaupa|Клетки по структурам|უჯრედები სტრუქტურების მიხედვით|Zellen je Struktur|Cellules par structure|Células por estructura|Cellule per struttura
Structures|Struktuurid|Структуры|სტრუქტურები|Strukturen|Structures|Estructuras|Strutture
Assigned|Määratud|Распределено|მიკუთვნებული|Zugeordnet|Attribuées|Asignadas|Assegnate
Ambiguous|Kattuvuses|В пересечениях|გადაფარვაში|Mehrdeutig|Ambiguës|Ambiguas|Ambigue
Unassigned|Määramata|Вне структур|გარეთ|Außerhalb|Hors structure|Sin asignar|Non assegnate
Cell class|Rakuklass|Класс клеток|უჯრედის კლასი|Zellklasse|Classe cellulaire|Clase celular|Classe cellulare
Structure|Struktuur|Структура|სტრუქტურა|Struktur|Structure|Estructura|Struttura
Cells|Rakud|Клетки|უჯრედები|Zellen|Cellules|Células|Cellule
Share|Osakaal|Доля|წილი|Anteil|Part|Fracción|Quota
In class|Klassis|В классе|კლასში|In Klasse|Par classe|En clase|In classe
Density|Tihedus|Плотность|სიმკვრივე|Dichte|Densité|Densidad|Densità
Coverage|Kaetus|Покрытие|დაფარვა|Abdeckung|Couverture|Cobertura|Copertura
Exclusive area|Ainupindala|Учтённая площадь|უნიკალური ფართობი|Exklusive Fläche|Surface exclusive|Área exclusiva|Area esclusiva
Full area|Kogupindala|Вся площадь|სრული ფართობი|Gesamtfläche|Surface totale|Área total|Area totale
Equivalent diameter|Ekvivalentdiameeter|Эквивалентный диаметр|ეკვივალენტური დიამეტრი|Äquivalenzdurchmesser|Diamètre équivalent|Diámetro equivalente|Diametro equivalente
Partial|Osaline|Частично|ნაწილობრივი|Teilweise|Partielle|Parcial|Parziale
Overlap|Kattuvus|Пересечение|გადაფარვა|Überlappung|Chevauchement|Superposición|Sovrapposizione
Saved outlines|Salvestatud piirjooned|Сохранённые контуры|შენახული კონტურები|Gespeicherte Umrisse|Contours enregistrés|Contornos guardados|Contorni salvati
Use all|Kasuta kõiki|Все|ყველა|Alle|Toutes|Todas|Tutte
Use none|Tühista valik|Снять выбор|მონიშვნის მოხსნა|Keine|Aucune|Ninguna|Nessuna
Untagged|Märgendita|Без класса|კლასის გარეშე|Ohne Klasse|Sans classe|Sin clase|Senza classe
Skip partial|Jäta osalised välja|Убрать неполные|ნაწილობრივის გამოტოვება|Teilbereiche abwählen|Exclure les partielles|Excluir parciales|Escludi parziali
Select 1–512 structures|Vali 1–512 struktuuri|Выберите 1–512 структур|აირჩიეთ 1–512 სტრუქტურა|1–512 Strukturen wählen|Sélectionnez 1 à 512 structures|Seleccione 1–512 estructuras|Selezionare 1–512 strutture
Use up to 256 cell classes.|Kasuta kuni 256 rakuklassi.|Выберите до 256 классов клеток.|აირჩიეთ მაქსიმუმ 256 უჯრედის კლასი.|Bis zu 256 Zellklassen verwenden.|Utilisez jusqu’à 256 classes de cellules.|Utilice hasta 256 clases de células.|Utilizzare fino a 256 classi di cellule.
Invalid point labels|Vigased punktide sildid|Неверные метки точек|წერტილების ნიშნულები არასწორია|Ungültige Punktbezeichnungen|Étiquettes des points non valides|Etiquetas de puntos no válidas|Etichette dei punti non valide
Invalid contour|Vigane kontuur|Неверный контур|არასწორი კონტური|Ungültige Kontur|Contour non valide|Contorno no válido|Contorno non valido
Invalid structure analysis.|Vigane struktuurianalüüs.|Данные анализа структур повреждены.|სტრუქტურების ანალიზი არასწორია.|Ungültige Strukturanalyse.|Analyse des structures non valide.|Análisis de estructuras no válido.|Analisi delle strutture non valida.
Use .csv|Kasuta laiendit .csv|Используйте расширение .csv|გამოიყენეთ .csv|.csv verwenden|Utilisez .csv|Use .csv|Usare .csv
Check slide and region|Kontrolli preparaati ja piirkonda|Проверьте стекло и область|შეამოწმეთ სლაიდი და უბანი|Schnitt und Region prüfen|Vérifiez la lame et la région|Verifique el portaobjetos y la región|Verificare il vetrino e la regione
Draw separate structures inside the analysed region first.|Joonista esmalt analüüsitud piirkonda eraldi struktuurid.|Сначала обведите отдельные структуры внутри исследованной области.|ჯერ მონიშნეთ ცალკე სტრუქტურები გაანალიზებულ უბანში.|Zuerst einzelne Strukturen in der analysierten Region einzeichnen.|Tracez des structures dans la région analysée.|Dibuje estructuras en la región analizada.|Tracciare le strutture nella regione analizzata.
Only unique centres count. Density excludes overlaps and area outside the field.|Arvesse lähevad vaid ühesed keskmed. Tihedus ei hõlma kattuvat ega väljavälist ala.|Каждый центр относят лишь к одной структуре. Для плотности исключены пересечения и площадь вне поля.|ითვლება მხოლოდ ერთ სტრუქტურაში მოხვედრილი ცენტრები. სიმკვრივე გამორიცხავს გადაფარვასა და ველის გარე ნაწილს.|Nur eindeutige Zentren zählen. Die Dichte schließt Überlappungen und Flächen außerhalb des Felds aus.|Seuls les centres uniques comptent. La densité exclut les chevauchements et les zones hors champ.|Solo se cuentan centros únicos. La densidad excluye solapamientos y zonas externas.|Si contano solo i centri univoci. La densità esclude sovrapposizioni e aree fuori campo.
Double-click a row to locate it on the slide.|Tee real topeltklõps, et leida koht preparaadil.|Двойной щелчок по строке открывает участок стекла.|ორმაგი დაწკაპუნებით გახსენით უბანი სლაიდზე.|Doppelklick auf eine Zeile zeigt die Stelle.|Double-cliquez sur une ligne pour la localiser.|Doble clic en una fila para situarla en el portaobjetos.|Fare doppio clic su una riga per localizzarla.
"""

class Compartments(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.card = win, win.card
        self.t = t = translator(win, TEXT)
        self.jump = self.saved = self.report = None
        self.source = win.result
        self.frozen = self.source["engine"] == ENGINE
        if self.frozen:
            history = {r["id"]:r for r in win.doc["results"]}
            validate_links(self.source, history)
            summary = self.source["details"]
            self.source = history[summary["source_id"]]
            self.report = summary["structure_report"]
            self.parents = [row["structure"] for row in self.report["rows"]]
        else:
            self.parents = candidates(self.card, self.source)
        _check(self.card, self.source)
        if not self.parents:
            raise ValueError("Draw separate structures inside the analysed region first.")
        self.entries = {r["id"]:r for r in self.parents}
        self.retired = {r.get("revision_of") for r in self.parents}
        self.labels, classes = _classes(self.source)
        self.setWindowTitle(t("Cells by structure"))
        self.resize(min(1260, max(940, win.width()-60)), min(775, max(550, win.height()-74)))
        main = QVBoxLayout(self)
        main.setContentsMargins(18,16,18,16)
        main.setSpacing(11)
        top, h = box("h",gap=12)
        h.addWidget(label(t("Cells by structure"),"hero"))
        if self.frozen:
            h.addWidget(label(t("Saved outlines"),"badge"))
        h.addStretch()
        h.addWidget(label(win.short(self.source["region_name"],190)+"   ·   "+self.source["id"][:8],"sub"))
        main.addWidget(top)

        self.summary = {}
        row,h=box("h",(14,10,14,10),14,"well")
        for key in ("Structures","Assigned","Ambiguous","Unassigned"):
            h.addWidget(label(t(key),"sub",True))
            self.summary[key]=label("—","fig")
            h.addWidget(self.summary[key],1)
        main.addWidget(row)
        row,h=box("h",gap=7)
        self.groups=QComboBox()
        self.groups.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.groups.addItem(t("Use all"),None)
        for group in sorted({s.get("label","") for s in self.parents}):
            self.groups.addItem(group or t("Untagged"),group)
        self.groups.setAccessibleName(t("Structures"))
        if not self.frozen:
            h.addWidget(label(t("Structures"),"section"))
            h.addWidget(self.groups,1)
            h.addWidget(button(t("Use none"),None,lambda:self.select(set()),"outline"))
            h.addWidget(button(t("Skip partial"),None,self.complete_only,"outline"))
        else:
            h.addStretch()
        self.population=QComboBox()
        self.population.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.population.setAccessibleName(t("Cell class"))
        self.population.addItem(t("All classes"),None)
        for name in classes:
            self.population.addItem(name,name)
        h.addWidget(label(t("Cell class"),"section"))
        h.addWidget(self.population,1)
        main.addWidget(row)

        body,split=box("h",gap=12)
        main.addWidget(body,1)
        self.table=QTableWidget()
        self.table.setObjectName("structureTable")
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.horizontalHeader().setMinimumSectionSize(62)
        split.addWidget(self.table,7)
        right,col=box(gap=6)
        split.addWidget(right,3)
        self.title=label("","section",True)
        col.addWidget(self.title)
        self.canvas=SlideCanvas()
        col.addWidget(self.canvas,1)
        self.detail=label("","sub",True)
        col.addWidget(self.detail)
        main.addWidget(label(t("Only unique centres count. Density excludes overlaps and area outside the field."),"sub",True))
        self.info = label("", "tag",True)
        main.addWidget(self.info)
        row,h=box("h",gap=8)
        row1=button(t("Structures")+" CSV","export",lambda:self.export(False),"outline")
        row2=button(t("Cells")+" CSV","export",lambda:self.export(True),"outline")
        self.files=[row1,row2]
        h.addWidget(row1)
        h.addWidget(row2)
        h.addStretch()
        h.addWidget(button(t("Close"),None,self.reject))
        self.commit=button(t("Save measurement"),"tick",self.save,"main")
        if not self.frozen:
            h.addWidget(self.commit)
        main.addWidget(row)
        self.canvas.set_slide(win.slide)
        self.table.itemChanged.connect(self.checked)
        self.table.itemSelectionChanged.connect(self.preview)
        self.table.cellDoubleClicked.connect(self.locate)
        self.population.currentIndexChanged.connect(self.render)
        self.groups.activated.connect(self.select_group)
        default=self.groups.findData("Tubule")
        if self.frozen:
            self.selected=set(self.entries)
            self.render()
        else:
            self.groups.setCurrentIndex(max(0,default))
            self.select_group()

    def select_group(self):
        group=self.groups.currentData()
        self.select({r["id"] for r in self.parents if r["id"] not in self.retired
                     and (group is None or group==r.get("label",""))})

    def complete_only(self):
        if self.report:
            self.groups.setCurrentIndex(-1)
            self.select({r["structure"]["id"] for r in self.report["rows"] if not r["partial"]})

    def select(self, keys):
        self.selected=keys
        self.report=None
        self.error=""
        if 1 <= len(keys) <= LIMIT:
            try:
                self.report=compute(self.card,self.source,[s for s in self.parents if s["id"] in keys])
            except Exception as exc:
                self.error=str(exc)
        self.render()

    def checked(self,item):
        if self.frozen or item.column()!=0:
            return
        key=item.data(Qt.UserRole)
        keys=set(self.selected)
        if item.checkState()==Qt.Checked:
            keys.add(key)
        else:
            keys.discard(key)
        self.groups.setCurrentIndex(-1)
        self.select(keys)

    def render(self,*_):
        t=self.t
        data=self.report
        old=self.current()
        table=self.table
        sort=table.horizontalHeader()
        section,order=sort.sortIndicatorSection(),sort.sortIndicatorOrder()
        was=table.isSortingEnabled()
        table.blockSignals(True)
        table.setSortingEnabled(False)
        unit=data["units"] if data else ("µm" if all(self.card["info"]["mpp"]) else "px")
        density="mm²" if unit=="µm" else "px²"
        titles=[t("Structure"),t("Cells"),t("In class"),t("Share")+" %",t("Density")+" / "+density,
                t("Coverage")+" %", t("Exclusive area")+" "+unit+"²", t("Full area")+" "+unit+"²",
                t("Equivalent diameter")+" "+unit,t("Partial"),t("Overlap"),"ID"]
        table.setColumnCount(len(titles))
        table.setHorizontalHeaderLabels(titles)
        table.setRowCount(len(self.parents))
        self.rows={r["structure"]["id"]:(i,r) for i,r in enumerate(data["rows"],1)} if data else {}
        name=self.population.currentData()
        for row,shape in enumerate(self.parents):
            key=shape["id"]
            item=QTableWidgetItem(shape["name"])
            item.setData(Qt.UserRole,key)
            item.setToolTip(shape["name"]+" · "+shape.get("label","")+" · "+key)
            if not self.frozen:
                item.setCheckState(Qt.Checked if key in self.selected else Qt.Unchecked)
            table.setItem(row,0,item)
            values=[None]*10
            if key in self.rows:
                _,r=self.rows[key]
                count=r["count"] if name is None else r["counts"].get(name,0)
                values=[r["count"],count,100*count/r["count"] if r["count"] else None,
                        r["density"],100*r["covered_area"]/r["area"],r["exclusive_area"],
                        r["area"],r["equivalent_diameter"], int(r["partial"]),int(r["overlap"])]
            for j,value in enumerate([*values,key],1):
                cell=QTableWidgetItem()
                if isinstance(value,float):
                    value=float(f"{value:.7g}")
                cell.setData(Qt.DisplayRole,"—" if value is None else value)
                table.setItem(row,j,cell)
        table.setColumnHidden(2,name is None)
        table.setColumnHidden(3,name is None)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        for j,title in enumerate(titles):
            table.setColumnWidth(j,212 if j==0 else max(78,self.fontMetrics().horizontalAdvance(title)+38))
        table.setSortingEnabled(True)
        table.sortItems(section if was and section>=0 else 0, order if was else Qt.AscendingOrder)
        selected=next((i for i in range(table.rowCount()) if table.item(i,0).data(Qt.UserRole)==old),0)
        if old is None:
            selected=next((i for i in range(table.rowCount()) if table.item(i,0).data(Qt.UserRole) in self.rows),0)
        table.setCurrentCell(selected,0)
        table.blockSignals(False)
        for k,widget in self.summary.items():
            widget.setText(str(_metrics(data)[k]) if data else "—")
        self.commit.setEnabled(bool(data))
        self.files[0].setEnabled(bool(data))
        self.files[1].setEnabled(bool(data and self.labels))
        if data:
            self.info.setText("   ·   ".join([f"{t('Partial')}  {sum(r['partial'] for r in data['rows'])}",
                f"{t('Overlap')}  {sum(r['overlap'] for r in data['rows'])}",
                t("Double-click a row to locate it on the slide.")]))
        else:
            self.info.setText(t(self.error or "Select 1–512 structures"))
        self.preview()

    def current(self):
        item=self.table.item(self.table.currentRow(),0)
        return item.data(Qt.UserRole) if item else None

    def showEvent(self,event):
        super().showEvent(event)
        self.preview()

    def preview(self):
        key=self.current()
        if key not in self.entries:
            return
        shape=self.entries[key]
        self.title.setText(self.win.short(shape["name"],205))
        self.canvas.set_regions([self.source_region(),shape], key)
        self.canvas.focus_rect(shape["rect"],.77)
        self.detail.clear()
        if key not in self.rows:
            self.canvas.set_points([])
            return
        index,r=self.rows[key]
        cls=self.population.currentData()
        points=[p for p,name,k in zip(self.source["points"],self.labels,self.report["owners"])
                if k==index and (cls is None or cls==name)]
        self.canvas.set_points(points)
        values=[f"{self.t('Cells')}   {len(points)} / {r['count']}"]
        if r["partial"]:
            values.append(self.t("Partial"))
        if r["overlap"]:
            values.append(self.t("Overlap"))
        self.detail.setText("   ·   ".join(values)+"\n"+self.t("Equivalent diameter")+f"  {r['equivalent_diameter']:.4g} {self.report['units']}")

    def source_region(self):
        # The heading already identifies the field. Only label the selected
        # structure here so two coincident outlines never obscure its name.
        return dict(self.source,id=self.source["region_id"],name="")

    def locate(self,row,column):
        self.jump=self.entries[self.table.item(row,0).data(Qt.UserRole)]
        self.accept()

    def save(self):
        if self.frozen or not self.report:
            return
        try:
            ws.check_source(self.card)
            record=result(self.card,self.source,self.report)
            self.win.record(record)
            if self.win.doc["results"][-1] is record:
                self.saved=record
                self.accept()
        except Exception as exc:
            self.win.warn(self.t(str(exc)))

    def export(self,points):
        path,_=QFileDialog.getSaveFileName(self,self.t("Export"),"cells.csv" if points else "structures.csv","CSV (*.csv)")
        if not path:
            return
        try:
            if not path.lower().endswith(".csv"):
                raise ValueError("Use .csv")
            ws.check_source(self.card)
            self.win.safe_export(path,(points_csv if points else summary_csv)(self.source,self.report))
        except Exception as exc:
            self.win.warn(self.t(str(exc)))


def open_compartments(win):
    if not win.idle() or not (win.card and win.slide and win.region and available(win.result)):
        return
    try:
        ws.check_source(win.card)
        dialog=Compartments(win)
        try:
            dialog.exec()
        finally:
            dialog.canvas.set_slide(None)
            dialog.deleteLater()
        if dialog.jump:
            win.goto(dialog.source)
            win.canvas.focus_rect(dialog.jump["rect"],.74)
        elif dialog.saved:
            win.goto(dialog.saved)
    except Exception as exc:
        win.warn(translator(win,TEXT)(str(exc)))
