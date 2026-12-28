"""Review the two native TestisAI Pyramid 9 field maps as provisional polygons."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QListWidget,
                               QListWidgetItem, QScrollArea, QSlider)
import annotations
from appearance import box, button, label, rule
import model_store as store
import ready_models as catalog
from slide_canvas import SlideCanvas
import workspace as ws

_CHANNELS = ("outer", "inner", "wall")
_LABELS = {"outer": "Tubule", "inner": "Tubule inner", "wall": "Tubule wall"}
_COLORS = {"outer": "#056f62", "inner": "#6544a9", "wall": "#006f9b"}
_SIZE = 160
_MIN_GRID_CELLS = 24
_MAX_DRAFTS = 64
_PARTIAL = "#aa5308"


def available(result):
    """Only rectangular V9 results with one complete physical input field qualify."""
    try:
        if not result or result["method"] != "model" or result.get("polygon") or result.get("holes"):
            return False
        d = result["details"]
        manifest = d["manifest"]
        if not isinstance(manifest, dict) or not catalog.v9_profile(manifest) or result["metrics"]["Tiles"] != 1:
            return False
        dims = [round(catalog.V9_FIELD_UM / m) for m in result["info"]["mpp"]]
        return len(dims) == 2 and list(result["rect"][2:]) == d["field"] == dims
    except (ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError):
        return False


def _check(card, source):
    if (not available(source) or source["signature"] != card["stamp"]
            or source["slide_id"] != card["id"] or source["info"] != card["info"]):
        raise ValueError("Select the original calibrated V9 centre field.")
    region = ws.by_id(card["regions"], source["region_id"])
    if (not region or region["rect"] != source["rect"] or region.get("polygon") or region.get("holes")):
        raise ValueError("The original V9 field has changed.")
    ws.bounds(source["rect"], card["info"]["dimensions"])
    ws.check_source(card)


def _checked_maps(array):
    if (not isinstance(array, np.ndarray) or array.shape != (2, _SIZE, _SIZE)
            or array.dtype.kind != "f" or not np.isfinite(array).all()
            or np.any(array < 0) or np.any(array > 1)):
        raise ValueError("Expected finite V9 tubule probabilities in two 160 × 160 planes.")
    return np.ascontiguousarray(array, dtype=np.float32)


def infer(card, source):
    """Rerun the authenticated graph on exactly the detector's original RGB tile."""
    from methods import detector_runtime, validate_model_result
    from math import ceil
    _check(card, source)
    validate_model_result(source)
    model = source["details"]["manifest"]
    folder, recipe, saved = store.read_recipe(store.resolve(catalog.V9_ID))
    if saved != model:
        raise ValueError("Restore the same TestisAI Pyramid 9 model before reviewing this field.")
    slide = ws.open_registered(card)
    try:
        _, _, w, h = source["rect"]
        scale = slide.downsamples[slide.level_for_mpp(model["mpp"])]
        if ceil(w / scale) * ceil(h / scale) > 64_000_000:
            raise ValueError("Check slide calibration before evaluating this field.")
        rgb, valid, _ = slide.tile(source["rect"], model["mpp"], model["edge"])
    finally:
        ws.release(slide)
    with tempfile.TemporaryDirectory(prefix="pathadin-tubule-") as tmp:
        stage = Path(tmp)
        spec = store.stage_files(folder, recipe, saved, stage)
        runtime = detector_runtime(stage, spec, store.device_for(catalog.V9_ID))
        session = runtime.detector
        if [o.name for o in session.get_outputs()] != ["xyxy", "tubules"]:
            raise ValueError("The selected graph lacks the original V9 tubule output.")
        pixels = (np.asarray(rgb.convert("RGB"), np.float32) * runtime.scale - runtime.mean) / runtime.std
        frame = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None], dtype=np.float32)
        output = session.run(["tubules"], {session.get_inputs()[0].name: frame})[0]
        if output.shape != (1, 2, _SIZE, _SIZE):
            raise ValueError("Unexpected V9 tubule output shape.")
        maps = _checked_maps(output[0])
        del session, runtime
    # Valid pixels can be a little narrower than the nominal field after MPP rounding.
    # Sample probabilities at the centres of an equal grid in the unpadded area.
    if tuple(valid) != (model["edge"],) * 2:
        from scipy.ndimage import map_coordinates
        yy, xx = np.indices((_SIZE, _SIZE), dtype=float) + .5
        coords = (yy * valid[1] / model["edge"] - .5, xx * valid[0] / model["edge"] - .5)
        maps = np.stack([map_coordinates(m, coords, order=1, mode="nearest") for m in maps])
    _check(card, source)
    return _checked_maps(maps)


def plane(maps, channel):
    outside, inside = _checked_maps(maps)
    if channel == "wall":
        return np.maximum(0, outside - inside)
    return {"outer": outside, "inner": inside}[channel]


def _rings(mask, rect, dims):
    from skimage.measure import find_contours
    x, y, w, h = rect
    # Marching squares on a padded grid. Each sample represents the midpoint
    # of a cell, so grid coordinate 0.5 maps to the field's left/top boundary.
    rings = []
    for path in find_contours(np.pad(mask, 1), .5, fully_connected="low"):
        points = []
        for gy, gx in path[:-1]:
            pt = [x + round((gx - .5) * w / _SIZE), y + round((gy - .5) * h / _SIZE)]
            if not points or pt != points[-1]:
                points.append(pt)
        if points and points[-1] == points[0]:
            points.pop()
        if len(points) < 3:
            raise ValueError("Collapsed ring")
        keep = [pt for i, pt in enumerate(points)
                if annotations.cross(points[i-1], pt, points[(i+1) % len(points)])]
        if len(keep) < 3:
            raise ValueError("Collapsed ring")
        rings.append(keep)
    rings.sort(key=lambda r: ws.pixel_area({"polygon": r}), reverse=True)
    return annotations.geometry(rings, dims)


def proposals(maps, channel, threshold, rect, dims):
    """Extract four-connected areas. Invalid topology is withheld, never silently filled."""
    from scipy import ndimage
    ws.bounds(rect, dims)
    if type(threshold) is not int or not 1 <= threshold <= 99:
        raise ValueError("Expected a percentage threshold between 1 and 99.")
    scores = plane(maps, channel)
    pixels = scores >= threshold / 100
    labels, _ = ndimage.label(pixels)
    counts = np.bincount(labels.ravel())
    groups = sorted((i for i in range(1, len(counts)) if counts[i] >= _MIN_GRID_CELLS),
                    key=lambda i: -int(counts[i]))
    drafts = []
    for i in groups[:_MAX_DRAFTS]:
        mask = labels == i
        # A uniformly positive field provides no edge to trace.
        if mask.all():
            continue
        try:
            geometry = _rings(mask, rect, dims)
        except ValueError:
            continue
        # Also warn if rounding to full-slide coordinates reaches the field edge.
        x, y, w, h = rect
        rx, ry, rw, rh = geometry["rect"]
        partial = rx == x or ry == y or rx + rw == x + w or ry + rh == y + h
        # A bounding-box corner can sit inside another draft or outside an
        # irregular contour. Keep each label in the widest part of its own mask.
        distance = ndimage.distance_transform_edt(np.pad(mask, 1))[1:-1,1:-1]
        row, col = np.unravel_index(distance.argmax(), distance.shape)
        anchor = [x+(float(col)+.5)*w/_SIZE, y+(float(row)+.5)*h/_SIZE]
        drafts.append(dict(**geometry, partial=partial, grid_cells=int(counts[i]), anchor=anchor))
    return drafts, len(groups) - len(drafts)


def _geometry_hash(r):
    return hashlib.sha256(ws.encode([r["polygon"], r.get("holes", [])])).hexdigest()


def validate_metadata(region, card):
    """Validate immutable V9 annotation provenance without loading any weights."""
    m = region.get("tubule")
    if m is None and "tubule" not in region:
        return
    try:
        dims = card["info"]["dimensions"]
        x, y, w, h = ws.bounds(m["field"], dims)
        rx, ry, rw, rh = region["rect"]
        edge = rx == x or ry == y or rx + rw == x + w or ry + rh == y + h
        valid = (type(m["version"]) is int and m["version"] == 1 and m["model_id"] == catalog.V9_ID
                 and m["channel"] in _CHANNELS and m["device"] in ("cpu", "cuda")
                 and type(m["partial"]) is bool and m["partial"] == edge
                 and type(m["threshold"]) is int and 1 <= m["threshold"] <= 99
                 and type(m["grid_cells"]) is int and _MIN_GRID_CELLS <= m["grid_cells"] < _SIZE**2
                 and m["signature"] == card["stamp"] and m["slide_id"] == card["id"]
                 and isinstance(m["source_id"], str) and 0 < len(m["source_id"]) <= 128
                 and [w, h] == [round(catalog.V9_FIELD_UM / step) for step in card["info"]["mpp"]]
                 and x <= rx and y <= ry and rx+rw <= x+w and ry+rh <= y+h
                 and m["geometry_sha256"] == _geometry_hash(region))
    except (TypeError, KeyError, IndexError, ValueError, ZeroDivisionError, OverflowError):
        valid = False
    if not valid:
        raise ValueError("Invalid tubule outline metadata.")


def add_selected(doc, card, result, drafts, channel, threshold, device):
    """Attach selected drafts atomically. Keep the original result and field active."""
    _check(card, result)
    if (ws.by_id(doc["slides"], card["id"]) is not card or not drafts
            or ws.by_id(doc["results"], result["id"]) is not result):
        raise ValueError("Select the current V9 field and at least one draft.")
    known = {_geometry_hash(r) for r in card["regions"] if r.get("polygon")}
    names = {r["name"] for r in card["regions"]}
    number, pending = 0, []
    for draft in drafts:
        digest = _geometry_hash(draft)
        if digest in known:
            continue
        known.add(digest)
        title = _LABELS[channel] + (" · partial" if draft["partial"] else "")
        number += 1
        while f"{title} {number:02d}" in names:
            number += 1
        name = f"{title} {number:02d}"
        names.add(name)
        region = dict(id=ws.uid(), name=name, label=_LABELS[channel], color=_COLORS[channel],
                      **{k:deepcopy(draft[k]) for k in ("rect", "polygon", "holes")})
        region["tubule"] = dict(version=1, source_id=result["id"], model_id=catalog.V9_ID,
            signature=card["stamp"], slide_id=card["id"], device=device,
            field=list(result["rect"]), channel=channel, threshold=threshold,
            grid_cells=draft["grid_cells"], partial=draft["partial"], geometry_sha256=digest)
        validate_metadata(region, card)
        annotations.validate_geometry(region, card["info"]["dimensions"])
        pending.append(region)
    if not pending:
        return []
    size = len(card["regions"])
    card["regions"].extend(pending)
    try:
        ws.validate(doc)
        ws.ensure_room(doc)
        ws.check_source(card)
    except Exception:
        del card["regions"][size:]
        raise
    return pending

_TEXT = """
Tubule outlines|Torukeste piirjooned|Контуры канальцев|მილაკების კონტურები|Tubuluskonturen|Contours des tubules|Contornos tubulares|Contorni dei tubuli
Experimental|Katseline|Экспериментально|ექსპერიმენტული|Experimentell|Expérimental|Experimental|Sperimentale
Outer area|Välispiir|Внешняя область|გარე არე|Außenfläche|Zone extérieure|Área exterior|Area esterna
Inner area|Sisepiir|Внутренняя область|შიდა არე|Innenfläche|Zone intérieure|Área interior|Area interna
Wall · outer − inner|Sein · välimine − sisemine|Стенка · внешняя − внутренняя|კედელი · გარე − შიდა|Wand · außen − innen|Paroi · extérieur − intérieur|Pared · exterior − interior|Parete · esterno − interno
Map threshold|Kaardi lävend|Порог карты|რუკის ზღვარი|Kartenschwelle|Seuil de la carte|Umbral del mapa|Soglia mappa
Map opacity|Kaardi läbipaistmatus|Непрозрачность карты|რუკის გაუმჭვირვალობა|Deckkraft der Karte|Opacité de la carte|Opacidad del mapa|Opacità mappa
Drafts|Kavandid|Черновики|მონახაზები|Entwürfe|Ébauches|Borradores|Bozze
Select outlines to keep. Connected areas may include several tubules.|Vali säilitatavad piirjooned. Ühendatud ala võib hõlmata mitut torukest.|Выберите контуры для сохранения. Одна связная область может включать несколько канальцев.|აირჩიეთ კონტურები. ერთ არეში შეიძლება რამდენიმე მილაკი იყოს.|Konturen auswählen. Zusammenhängende Flächen können mehrere Tubuli enthalten.|Choisissez les contours à conserver. Une zone peut contenir plusieurs tubules.|Elija los contornos. Una región conectada puede contener varios túbulos.|Scegli i contorni. Un’area connessa può includere più tubuli.
Partial|Osaline|Фрагмент|ნაწილი|Teilfläche|Partiel|Parcial|Parziale
Holes|Avad|Исключения|ხვრელები|Aussparungen|Trous|Huecos|Fori
Withheld|Välja jäetud|Пропущено|გამოტოვებული|Ausgelassen|Écartés|Omitidos|Esclusi
No usable outlines. Adjust the threshold or trace manually.|Sobiv piir puudub. Muuda lävendit või joonista käsitsi.|Нет подходящих контуров. Измените порог или обведите вручную.|კონტური ვერ მოიძებნა. შეცვალეთ ზღვარი ან შემოხაზეთ ხელით.|Keine passenden Konturen. Schwelle anpassen oder manuell zeichnen.|Aucun contour utilisable. Modifiez le seuil ou tracez à la main.|No hay contornos válidos. Ajuste el umbral o trace a mano.|Nessun contorno utilizzabile. Modifica la soglia o traccia a mano.
Trace manually|Joonista käsitsi|Обвести вручную|ხელით შემოხაზვა|Manuell zeichnen|Tracer à la main|Trazar a mano|Traccia a mano
Save selected|Salvesta valitud|Сохранить выбранные|არჩეულის შენახვა|Auswahl speichern|Enregistrer la sélection|Guardar selección|Salva selezione
These outlines touch the field edge. Save them as partial regions?|Piirjooned puutuvad välja serva. Kas salvestada osaliste piirkondadena?|Контуры касаются края поля. Сохранить как фрагменты?|კონტურები კიდეს ეხება. შევინახოთ როგორც ნაწილები?|Konturen berühren den Bildrand. Als Teilflächen speichern?|Les contours touchent le bord du champ. Enregistrer comme zones partielles ?|Los contornos tocan el borde. ¿Guardar como regiones parciales?|I contorni toccano il bordo. Salvare come regioni parziali?
Already saved|Juba salvestatud|Уже сохранено|უკვე შენახულია|Bereits gespeichert|Déjà enregistré|Ya guardado|Già salvato
Select a single V9 centre field.|Vali üks V9 keskväli.|Выберите одно центральное поле V9.|აირჩიეთ ერთი V9 ცენტრალური ველი.|Ein V9-Mittelfeld auswählen.|Choisissez un champ central V9.|Seleccione un campo central V9.|Seleziona un campo centrale V9.
Discard checked drafts and trace manually?|Kas loobuda valitud kavanditest ja joonistada käsitsi?|Сбросить выбор черновиков и обвести вручную?|გაუქმდეს მონიშნული მონახაზები და შემოხაზოთ ხელით?|Auswahl verwerfen und manuell zeichnen?|Abandonner la sélection et tracer à la main ?|¿Descartar la selección y trazar a mano?|Scartare la selezione e tracciare a mano?
"""
_CHANNEL_NAMES = ("Outer area", "Inner area", "Wall · outer − inner")


def heatmap(maps, channel):
    """Opacity conveys the unthresholded score throughout the detector field."""
    pixels = np.empty((_SIZE, _SIZE, 4), dtype=np.uint8)
    pixels[:, :, :3] = {"outer": (0, 186, 152), "inner": (161, 98, 221),
                        "wall": (0, 213, 225)}[channel]
    pixels[:, :, 3] = np.rint(255 * plane(maps, channel)).astype(np.uint8)
    return QImage(pixels.data, _SIZE, _SIZE, _SIZE * 4, QImage.Format_RGBA8888).copy()


class TubuleDialog(QDialog):
    def __init__(self, win, maps):
        super().__init__(win)
        self.win, self.card, self.result = win, win.card, win.result
        self.maps = _checked_maps(maps)
        self.saved, self.drafts, self.manual = [], [], False
        self.device = store.device_for(catalog.V9_ID)
        self.t = t = annotations.translator(win, _TEXT)
        self.setWindowTitle("TestisAI Pyramid 9 · " + t("Tubule outlines"))
        size = win.screen().availableGeometry()
        self.resize(min(1180, size.width()-45), min(760, size.height()-65))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        left, col = box()
        self.canvas = SlideCanvas()
        self.canvas.error.connect(win.warn)
        self.canvas.selected.connect(self.toggle)
        top, row = box("h", (12, 9, 12, 9), 6, "shelf")
        row.addWidget(label(t("Tubule outlines"), "title"))
        row.addStretch()
        row.addWidget(button(glyph="minus", fn=lambda: self.canvas.zoom_by(.8)))
        row.addWidget(button(glyph="plus", fn=lambda: self.canvas.zoom_by(1.25)))
        row.addWidget(button(t("Fit"), "fit", self.focus))
        col.addWidget(top)
        col.addWidget(self.canvas, 1)
        outer.addWidget(left, 1)
        sidebar = QScrollArea()
        sidebar.setWidgetResizable(True)
        sidebar.setFixedWidth(330)
        sidebar.setFrameShape(QScrollArea.NoFrame)
        side, controls = box("v", (17, 15, 17, 14), 9, "sheet")
        sidebar.setWidget(side)
        outer.addWidget(sidebar)
        controls.addWidget(label("TestisAI Pyramid 9   ·   " + t("Experimental"), "section", True))
        controls.addWidget(label(f"160 × 160   ·   204.8 µm   ·   {self.device.upper()}", "tag"))
        self.channel = QComboBox()
        self.channel.setObjectName("tubule_channel")
        for key, name in zip(_CHANNELS, _CHANNEL_NAMES):
            self.channel.addItem(t(name), key)
        controls.addWidget(self.channel)

        def slider(title, value, low, high):
            bar, axis = box("h", gap=8)
            axis.addWidget(label(t(title), "sub", True), 1)
            text = label("", "value")
            axis.addWidget(text)
            controls.addWidget(bar)
            control = QSlider(Qt.Horizontal)
            control.setAccessibleName(t(title))
            control.setRange(low, high)
            control.valueChanged.connect(lambda n: text.setText(f"{n / 100:.2f}"))
            control.setValue(value)
            controls.addWidget(control)
            return control

        self.threshold = slider("Map threshold", 50, 1, 99)
        self.opacity = slider("Map opacity", 40, 0, 100)
        controls.addWidget(rule())
        self.summary = label("", "section", True)
        controls.addWidget(self.summary)
        self.list = QListWidget()
        self.list.setObjectName("tubule_drafts")
        self.list.setMinimumHeight(98)
        self.list.setMaximumHeight(240)
        controls.addWidget(self.list, 1)
        self.hint = label("", "sub", True)
        controls.addWidget(self.hint)
        self.save = button(t("Save selected"), "tick", self.commit, "main")
        controls.addWidget(self.save)
        controls.addWidget(button(t("Trace manually"), "pencil", self.trace, "outline"))
        controls.addWidget(button(t("Cancel"), fn=self.reject))
        self.channel.currentIndexChanged.connect(self.refresh)
        self.threshold.setTracking(False)
        self.threshold.valueChanged.connect(self.refresh)
        self.opacity.valueChanged.connect(self.update_opacity)
        self.list.itemChanged.connect(self.redraw)
        self.list.currentRowChanged.connect(self.redraw)
        self.list.itemDoubleClicked.connect(lambda item: self.canvas.focus_rect(
            self.drafts[self.list.row(item)]["rect"], .75))
        self.canvas.set_slide(win.slide)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.focus)

    def focus(self):
        self.canvas.focus_rect(self.result["rect"], .9)

    def update_opacity(self):
        self.canvas.overlay_strength = self.opacity.value() / 100
        self.canvas.update()

    def refresh(self):
        key = self.channel.currentData()
        self.drafts, skipped = proposals(self.maps, key, self.threshold.value(),
                                         self.result["rect"], self.card["info"]["dimensions"])
        self.canvas.set_overlay(heatmap(self.maps, key), self.result["rect"])
        self.update_opacity()
        t = self.t
        self.list.blockSignals(True)
        try:
            self.list.clear()
            for i, d in enumerate(self.drafts):
                area = ws.pixel_area(d) * np.prod(self.card["info"]["mpp"])
                detail = f"{i+1:02d}   ·   {area:,.0f} µm²"
                if d["partial"]:
                    detail += "   ·   " + t("Partial")
                item = QListWidgetItem(detail)
                item.setCheckState(Qt.Unchecked)
                item.setToolTip(f"{t('Holes')}   {len(d['holes'])}")
                self.list.addItem(item)
        finally:
            self.list.blockSignals(False)
        text = f"{t('Drafts')}   {len(self.drafts)}"
        if skipped:
            text += f"   ·   {t('Withheld')}   {skipped}"
        self.summary.setText(text)
        self.hint.setText(t("Select outlines to keep. Connected areas may include several tubules."
                            if self.drafts else "No usable outlines. Adjust the threshold or trace manually."))
        self.redraw()

    def selected(self):
        return [i for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.Checked]

    def toggle(self, key):
        item = self.list.item(int(key))
        if item:
            self.list.setCurrentItem(item)
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)

    def redraw(self):
        selected = self.selected()
        self.save.setText(f"{self.t('Save selected')}  ({len(selected)})")
        self.save.setEnabled(bool(selected))
        contours = []
        for i, d in enumerate(self.drafts):
            code = ("● " if i in selected else "") + f"{i+1:02d}"
            color = _PARTIAL if d["partial"] else _COLORS[self.channel.currentData()]
            contours.append(dict(**d, id=str(i), name=code, color=color))
        self.canvas.set_regions(contours, str(self.list.currentRow()),
                                anchors={str(i):d["anchor"] for i,d in enumerate(self.drafts)})

    def commit(self):
        chosen = [self.drafts[i] for i in self.selected()]
        if not chosen:
            return
        if any(d["partial"] for d in chosen) and not self.win.confirm(
                self.t("These outlines touch the field edge. Save them as partial regions?")):
            return
        try:
            self.saved = add_selected(self.win.doc, self.card, self.result, chosen,
                                      self.channel.currentData(), self.threshold.value(), self.device)
            if self.saved:
                self.accept()
            else:
                self.win.warn(self.t("Already saved"))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            self.win.warn(str(exc))

    def trace(self):
        if self.selected() and not self.win.confirm(self.t("Discard checked drafts and trace manually?")):
            return
        self.manual = True
        self.accept()


def _trace(win, source, image, opacity, channel):
    """Use the standard polygon/freehand editor with the current V9 heatmap."""
    _check(win.card, source)
    editor = annotations.Editor(win)
    try:
        editor.cls.setText(_LABELS[channel])
        editor.name.setText(f"{_LABELS[channel]} {len(win.card['regions']) + 1:02d}")
        editor.color = _COLORS[channel]
        editor.canvas.overlay_strength = opacity
        editor.canvas.set_overlay(image, source["rect"])
        editor.revise.hide()
        editor.importer.hide()
        editor.exporter.hide()
        editor.refresh()
        QTimer.singleShot(0, lambda: editor.canvas.focus_rect(source["rect"], .9))
        if editor.exec() == QDialog.Accepted and editor.saved:
            win.mark()
            win.redraw()
    finally:
        editor.canvas.set_slide(None)
        editor.deleteLater()


def open_tubules(win):
    if not win.idle():
        return
    if not available(win.result) or not win.card or not win.region:
        win.warn(annotations.translator(win, _TEXT)("Select a single V9 centre field."))
        return
    from model_lab import _work
    card, source = win.card, win.result
    maps = _work(win, lambda: infer(card, source))
    if maps is None or card is not win.card or source is not win.result:
        return
    dialog = TubuleDialog(win, maps)
    try:
        if dialog.exec() == QDialog.Accepted:
            if dialog.saved:
                win.mark()
                win.redraw()
                win.notify(f"{dialog.t('Saved')}   ·   {len(dialog.saved)}")
            elif dialog.manual:
                key = dialog.channel.currentData()
                _trace(win, source, heatmap(maps, key), dialog.opacity.value() / 100, key)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        win.warn(str(exc))
    finally:
        dialog.canvas.set_slide(None)
        dialog.deleteLater()
