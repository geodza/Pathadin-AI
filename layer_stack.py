"""Slide-local display layers. Source results and measurement masks stay immutable."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import re
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog,
                               QListWidget, QListWidgetItem, QSlider, QVBoxLayout)
from appearance import box, button, label, rule
from slide_canvas import SlideCanvas
import workspace as ws

LIMIT = 8
KINDS = {"points": "Point markers", "mask_png": "Result mask", "uncertainty_png": "Uncertainty map"}


def components(result):
    if result.get("points"):
        yield "points"
    for key in ("mask_png", "uncertainty_png"):
        if result.get("details", {}).get(key):
            yield key


def entry(result, kind):
    if kind not in components(result):
        raise ValueError("This result has no such layer.")
    return dict(result=result["id"], kind=kind, visible=True, color="", opacity=100)


def validate_layers(card, history):
    layers = card.get("layers", [])
    if not isinstance(layers, list) or len(layers) > LIMIT:
        raise ValueError("Invalid slide layer count.")
    seen = set()
    for item in layers:
        if not (isinstance(item, dict) and set(item) == {"result","kind","visible","color","opacity"}
                and type(item["visible"]) is bool and type(item["opacity"]) is int and 0 <= item["opacity"] <= 100
                and isinstance(item["color"], str) and re.fullmatch(r"(?:#[0-9a-fA-F]{6})?", item["color"])
                and isinstance(item["kind"], str) and isinstance(item["result"], str)):
            raise ValueError("Invalid layer settings.")
        key = item["result"], item["kind"]
        result = history.get(key[0])
        if (key in seen or not result or result["slide_id"] != card["id"]
                or result["signature"] != card["stamp"] or key[1] not in components(result)):
            raise ValueError("Missing or incompatible layer source.")
        seen.add(key)


@dataclass
class RenderLayer:
    bounds: QRectF
    alpha: float
    image: QImage | None = None
    points: list | None = None
    colors: list | None = None
    tint: str = ""

    def paint(self, canvas, painter):
        if self.alpha <= 0 or not self.bounds.intersects(canvas._visible()):
            return
        painter.setOpacity(self.alpha)
        if self.image is not None:
            canvas._draw_image(painter, self.image, self.bounds)
        else:
            canvas._render_points(painter, self.points, self.colors, self.tint)


def _draw_data(result, item, selected=None):
    """Select by stored class index before tinting, so a tint cannot merge data."""
    details = result["details"]
    layer = RenderLayer(QRectF(*result["rect"]), 1., tint=item["color"])
    if item["kind"] == "points":
        layer.points = result["points"]
        if details.get("detection_filter", {}).get("profile") == "testisai-pyramid-9":
            from ready_models import V9_COLORS
            indices = details["label_indices"]
            if selected is not None:
                layer.points = [p for p, k in zip(result["points"], indices) if k == selected]
                layer.tint = layer.tint or V9_COLORS[selected]
            else:
                layer.colors = [V9_COLORS[i] for i in indices]
        elif result.get("engine") == "review/1" and isinstance(details.get("labels"),list):
            from ready_models import V9_LABELS, V9_COLORS
            palette = dict(zip(V9_LABELS, V9_COLORS))
            if len(details["labels"]) == len(layer.points):
                layer.colors = [palette.get(k, "#04635b") for k in details["labels"]]
        return layer
    import numpy as np
    from analysis_engine import decode_layer
    rgba = np.asarray(decode_layer(details[item["kind"]])).copy()
    if selected is not None and item["kind"] == "mask_png":
        rgba[(rgba[:, :, :3] != details["palette"][selected]).any(axis=2), 3] = 0
    if layer.tint:
        rgba[:, :, :3] = QColor(layer.tint).getRgb()[:3]
    height, width = rgba.shape[:2]
    layer.image = QImage(rgba.data, width, height, width * 4, QImage.Format_RGBA8888).copy()
    return layer


def render(canvas, layers, history, *, focus=None, selected=None, enabled=True):
    """Cache only visible layers for this slide. The first list item is uppermost."""
    visible, cache = [], {}
    for item in reversed(layers):
        key = item["result"], item["kind"]
        if not item["visible"] or not item["opacity"] or (focus == key[0] and not enabled):
            continue
        index = selected if focus == key[0] and key[1] != "uncertainty_png" else None
        stamp = key + (item["color"], index)
        part = canvas._layer_cache.get(stamp)
        if part is None:
            part = _draw_data(history[key[0]], item, index)
        cache[stamp] = part
        part.alpha = item["opacity"] / 100
        if key[0] == focus and key[1] != "points":
            part.alpha *= canvas.overlay_strength
        visible.append(part)
    canvas._layers, canvas._layer_cache = visible, cache
    canvas.layer_keys = frozenset((i["result"], i["kind"]) for i in layers)
    canvas.update()
    return canvas.layer_keys


def bind_workspace(win):
    layers = win.card.get("layers", []) if win.card else []
    if not layers:
        return render(win.canvas, [], {})
    history = {r["id"]:r for r in win.doc["results"] if r["slide_id"] == win.card["id"]}
    current = win.result and win.result["id"]
    cls = win._selected_class[1] if win._selected_class[0] == current else None
    try:
        validate_layers(win.card, history)
        return render(win.canvas, layers, history, focus=current, selected=cls, enabled=win.points)
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        win.notify(str(exc))
        return render(win.canvas, [], {})


class LayerManager(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.card = win, win.card
        t = win.t
        self.setWindowTitle(t("Layer manager"))
        self.resize(min(1100,win.width()-36), min(700,win.height()-60))
        self.setMinimumSize(820, 530)
        self.history = {r["id"]:r for r in win.doc["results"]
                        if r["slide_id"] == self.card["id"] and r["signature"] == self.card["stamp"]}
        self.layers = deepcopy(self.card.get("layers", []))
        self.loading = False
        root = QVBoxLayout(self)
        root.setContentsMargins(18,16,18,16)
        root.setSpacing(12)
        top, h = box("h",gap=12)
        h.addWidget(label(t("Layer manager"), "title"))
        self.total = label("", "badge")
        h.addWidget(self.total,0,Qt.AlignVCenter)
        h.addStretch()
        h.addWidget(label(win.short(self.card["name"],280),"sub"))
        self.outlines = QCheckBox(t("Show regions"))
        self.outlines.setChecked(win.visible_regions)
        self.outlines.toggled.connect(self.show_regions)
        h.addWidget(self.outlines)
        h.addWidget(button(t("Fit"),"fit",lambda:self.canvas.fit(),"outline"))
        root.addWidget(top)
        body, h = box("h",gap=15)
        root.addWidget(body,1)
        self.canvas = SlideCanvas()
        self.canvas.error.connect(lambda msg: self.status.setText(str(msg)))
        h.addWidget(self.canvas,1)
        panel, side = box("v",gap=9)
        panel.setFixedWidth(330)
        h.addWidget(panel)
        side.addWidget(label(t("Source"),"section"))
        self.source = QComboBox()
        self.source.setObjectName("layerSource")
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMaxVisibleItems(12)
        for result in reversed(list(self.history.values())):
            for kind in components(result):
                text = self.describe(result,kind)
                self.source.addItem(text, (result["id"],kind))
                self.source.setItemData(self.source.count()-1,text,Qt.ToolTipRole)
        if win.result:
            for i in range(self.source.count()):
                if self.source.itemData(i)[0] == win.result["id"]:
                    self.source.setCurrentIndex(i)
                    break
        self.source.currentIndexChanged.connect(self.update_buttons)
        side.addWidget(self.source)
        self.add = button(t("Add layer"),"plus",self.add_current,"outline")
        side.addWidget(self.add)
        self.list = QListWidget()
        self.list.setObjectName("layerStack")
        self.list.setAlternatingRowColors(False)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self.select)
        self.list.itemChanged.connect(self.change_visible)
        self.list.itemDoubleClicked.connect(self.jump)
        side.addWidget(self.list,1)
        row, line = box("h",gap=6)
        self.up=button("↑",None,lambda:self.move(-1),"outline",t("Move up"))
        self.down=button("↓",None,lambda:self.move(1),"outline",t("Move down"))
        self.remove=button(t("Remove layer"),None,self.remove_selected)
        line.addWidget(self.up)
        line.addWidget(self.down)
        line.addStretch()
        line.addWidget(self.remove)
        side.addWidget(row)
        row, line = box("h",gap=6)
        line.addWidget(label(t("Opacity"),"sub"))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0,100)
        self.opacity.valueChanged.connect(self.change_alpha)
        self.percent = label("100%","value")
        line.addWidget(self.opacity,1)
        line.addWidget(self.percent)
        side.addWidget(row)
        row, line = box("h",gap=6)
        self.color = button(t("Color"),None,self.choose_tint,"outline")
        self.reset = button(t("Original colours"),None,lambda:self.tint(""))
        line.addWidget(self.color)
        line.addWidget(self.reset)
        line.addStretch()
        side.addWidget(row)
        side.addWidget(rule())
        self.hint=label(t("Saved layers stay on this slide when you change regions."),"muted",True)
        side.addWidget(self.hint)
        footer, h = box("h",gap=8)
        self.status = label("", "sub",True)
        h.addWidget(self.status,1)
        self.export_button = button(t("Export view"),"export",self.export,"outline")
        self.export_button.setEnabled(False)
        self.canvas.zoomChanged.connect(lambda *_: self.export_button.setEnabled(False))
        self.canvas.imageLoaded.connect(lambda: self.export_button.setEnabled(True))
        h.addWidget(self.export_button)
        h.addWidget(button(t("Cancel"),None,self.reject))
        h.addWidget(button(t("Save layers"),"tick",self.commit,"main"))
        root.addWidget(footer)
        self.canvas.set_slide(win.slide)
        self.canvas.restore_view(win.canvas.viewpoint())
        self.show_regions()
        if not self.layers and win.result and self.source.count() and self.source.currentData()[0]==win.result["id"]:
            self.layers.append(entry(win.result, self.source.currentData()[1]))
        self.refresh(0)

    def describe(self,r,kind):
        from actions import METHODS
        info=r["details"]
        method=info.get("manifest",{}).get("name") or info.get("protocol",{}).get("name")
        if not method:
            method=self.win.t("Cell gallery" if "gallery" in info else METHODS[r["method"]][0])
        return f"{method}  ·  {r['region_name']}  ·  {self.win.t(KINDS[kind])}  ·  {r['id'][:7]}"

    def show_regions(self):
        self.canvas.set_regions(self.card["regions"] if self.outlines.isChecked() else [],
                                self.win.region and self.win.region["id"])

    def update_buttons(self,*_):
        pair=self.source.currentData()
        self.source.setToolTip(self.source.currentText())
        self.add.setEnabled(bool(pair) and len(self.layers)<LIMIT and not any(
            (v["result"],v["kind"])==tuple(pair) for v in self.layers))
        i=self.list.currentRow()
        self.up.setEnabled(i>0)
        self.down.setEnabled(0<=i<len(self.layers)-1)
        for w in (self.opacity,self.remove,self.color,self.reset):
            w.setEnabled(i>=0)

    def refresh(self,index):
        self.loading=True
        self.list.clear()
        for v in self.layers:
            text=self.describe(self.history[v["result"]],v["kind"])
            item=QListWidgetItem(text)
            item.setToolTip(text)
            dot=QPixmap(12,12)
            dot.fill(QColor(v["color"] or "#117969"))
            item.setIcon(QIcon(dot))
            item.setCheckState(Qt.Checked if v["visible"] else Qt.Unchecked)
            self.list.addItem(item)
        self.loading=False
        self.total.setText(f"{len(self.layers)} / {LIMIT}")
        self.list.setCurrentRow(min(index,len(self.layers)-1))
        self.select(self.list.currentRow())
        self.preview()

    def select(self,i):
        if self.loading:return
        self.update_buttons()
        self.loading=True
        v=self.layers[i] if i>=0 else {}
        self.opacity.setValue(v.get("opacity",100))
        self.percent.setText(f"{self.opacity.value()}%")
        self.color.setStyleSheet("border-left:6px solid "+v.get("color","")+";" if v.get("color") else "")
        self.loading=False

    def preview(self):
        try:
            render(self.canvas,self.layers,self.history)
            self.status.setText("" if self.layers else self.win.t(
                "Choose a result to add its points or mask." if self.source.count() else "No results yet"))
            return True
        except Exception as exc:
            render(self.canvas,[],{})
            self.status.setText(str(exc))
            return False

    def change_visible(self,item):
        if not self.loading:
            self.layers[self.list.row(item)]["visible"]=item.checkState()==Qt.Checked
            self.preview()

    def change_alpha(self,value):
        if self.loading or self.list.currentRow()<0:return
        self.layers[self.list.currentRow()]["opacity"]=value
        self.percent.setText(f"{value}%")
        self.preview()

    def choose_tint(self):
        i=self.list.currentRow()
        if i<0:return
        color=QColorDialog.getColor(QColor(self.layers[i]["color"] or "#117969"),self,self.win.t("Color"))
        if color.isValid():self.tint(color.name())

    def tint(self,color):
        i=self.list.currentRow()
        if i>=0:
            self.layers[i]["color"]=color
            self.refresh(i)

    def move(self,delta):
        i=self.list.currentRow()
        j=i+delta
        if 0<=i<len(self.layers) and 0<=j<len(self.layers):
            self.layers.insert(j,self.layers.pop(i))
            self.refresh(j)

    def jump(self,item):
        v=self.layers[self.list.row(item)]
        self.canvas.focus_rect(self.history[v["result"]]["rect"],.83)

    def add_current(self):
        if not self.add.isEnabled():return
        key,kind=self.source.currentData()
        self.layers.insert(0,entry(self.history[key],kind))
        self.refresh(0)
        self.canvas.focus_rect(self.history[key]["rect"],.83)

    def remove_selected(self):
        i=self.list.currentRow()
        if i>=0:
            self.layers.pop(i)
            self.refresh(i)

    def export(self):
        if not self.export_button.isEnabled() or not self.preview():return
        path,_=QFileDialog.getSaveFileName(self,self.win.t("Export view"),"Pathadin-layers.png","PNG (*.png)")
        if not path:return
        try:
            ws.check_source(self.card)
            if Path(path).suffix.lower()!=".png":path+=".png"
            data=QByteArray()
            buf=QBuffer(data)
            buf.open(QIODevice.WriteOnly)
            if not self.canvas.grab().save(buf,"PNG"):raise ValueError("PNG export failed.")
            buf.close()
            self.win.safe_export(path,bytes(data))
        except Exception as exc:self.win.warn(exc)

    def commit(self):
        try:
            ws.check_source(self.card)
            if not self.preview():return
            validate_layers(dict(self.card,layers=self.layers),self.history)
            if self.card.get("layers",[])!=self.layers:
                trial=dict(self.win.doc,slides=[dict(c,layers=self.layers) if c is self.card else c
                                               for c in self.win.doc["slides"]])
                ws.ensure_room(trial)
                if self.layers:self.card["layers"]=deepcopy(self.layers)
                else:self.card.pop("layers",None)
                self.win.mark()
            self.win.visible_regions=self.outlines.isChecked()
            from appearance import icon
            self.win.eye.setIcon(icon("eye" if self.win.visible_regions else "hidden"))
            self.win.overlays()
            self.accept()
        except Exception as exc:self.win.warn(exc)

    def done(self,code):
        self.canvas.set_slide(None)
        super().done(code)


def open_layers(win):
    try:
        ws.check_source(win.card)
        dialog = LayerManager(win)
        try:
            dialog.exec()
        finally:
            dialog.canvas.set_slide(None)
            dialog.deleteLater()
    except Exception as exc:
        win.warn(exc)
