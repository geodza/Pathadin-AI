"""Native whole-slide viewport. All saved geometry uses uncropped level-zero pixels."""
import math

from PIL import Image
from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from pathadinai.slide import rgb


def contains(region, x, y):
    """Half-open rectangle or even-odd polygon with inner rings in level zero."""
    left, top, w, h = region["rect"]
    if not (left <= x < left + w and top <= y < top + h):
        return False
    if not region.get("polygon"):
        return True

    def inside(ring):
        odd = False
        x0, y0 = ring[-1]
        for x1, y1 in ring:
            if (y1 > y) != (y0 > y) and x < x1 + (x0 - x1) * (y - y1) / (y0 - y1):
                odd = not odd
            x0, y0 = x1, y1
        return odd
    return inside(region["polygon"]) and not any(inside(hole) for hole in region.get("holes", []))


def _qimage(image):
    data = rgb(image).tobytes()
    return QImage(data, image.width, image.height, 3 * image.width, QImage.Format_RGB888).copy()


def _read(slide, box, size):
    """Read only visible pixels. Bound each native OpenSlide read on sparse pyramids."""
    x, y, w, h = box
    ow, oh = size
    if slide.isyntax:
        return slide.handle.render(box, size)
    if slide.raster:
        return slide.image.resize(size, Image.Resampling.LANCZOS, box=(x, y, x + w, y + h))

    level = slide.handle.get_best_level_for_downsample(min(w / ow, h / oh))
    scale = slide.downsamples[level]
    rw, rh = w / scale, h / scale
    if rw * rh <= 8_000_000:
        pixels = rgb(slide.handle.read_region((x, y), level, (math.ceil(rw), math.ceil(rh))))
        return pixels.resize(size, Image.Resampling.LANCZOS, box=(0, 0, rw, rh))
    # A single-level WSI could otherwise require gigabytes for a zoomed-out view.
    if max(size) <= 1:
        raise ValueError("The slide lacks a suitable overview level.")
    axis = 0 if (ow > 1 and (oh == 1 or rw >= rh)) else 1
    half = size[axis] // 2
    split = round(box[axis + 2] * half / size[axis])
    result = Image.new("RGB", size)
    for second in (False, True):
        area, output, at = list(box), list(size), [0, 0]
        if second:
            area[axis] += split
            area[axis + 2] -= split
            output[axis] -= half
            at[axis] = half
        else:
            area[axis + 2], output[axis] = split, half
        result.paste(_read(slide, area, tuple(output)), at)
    return result


class _Frames(QObject):
    ready = Signal(int, object, object, object, str)


class _ReadFrame(QRunnable):
    def __init__(self, sink, token, slide, box, size, need_overview):
        super().__init__()
        self.sink, self.token, self.slide = sink, token, slide
        self.box, self.size, self.need_overview = box, size, need_overview

    def run(self):
        overview, error, frame = None, "", None
        try:
            slide = self.slide
            with slide.lock:
                if self.need_overview:
                    w, h = slide.dimensions
                    if slide.raster or slide.isyntax or w * h / slide.downsamples[-1] ** 2 <= 8_000_000:
                        overview = _qimage(slide.overview())
                    else:
                        size = tuple(max(1, round(d * 1024 / max(w, h))) for d in (w, h))
                        overview = _qimage(_read(slide, (0, 0, w, h), size))
                if (overview is not None and self.box == (0, 0, *slide.dimensions)
                        and max(self.size) <= 1024):
                    frame = overview
                else:
                    frame = _qimage(_read(slide, self.box, self.size))
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        self.sink.ready.emit(self.token, self.box, frame, overview, error)


class SlideCanvas(QWidget):
    """Pan, zoom and annotate a Slide. Detach with set_slide(None) before closing its handle."""
    regionDrawn = Signal(object)
    zoomChanged = Signal(float)
    cursorMoved = Signal(int, int)
    selected = Signal(str)
    pointClicked = Signal(float, float)
    imageLoaded = Signal()
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._frames = _Frames(self)
        self._frames.ready.connect(self._receive, Qt.QueuedConnection)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._request)
        self._token = 0
        self._slide = None
        self._draw = False
        self._zoom = 1.
        self._drag = ""
        self._fit = True
        self._overview = self._frame = None
        self._overlay = None
        self.overlay_strength = 1.
        self.layer_keys = frozenset()
        self._layers = ()
        self._layer_cache = {}
        self._regions, self._active, self._points = [], None, []
        self._point_colors = None
        self._center = QPointF()
        self._map = QRectF()
        self.label_anchors = {}

    def set_slide(self, slide):
        self._timer.stop()
        self._token += 1
        self._pool.clear()
        self._pool.waitForDone()
        self._slide = slide
        self.label_anchors.clear()
        self.layer_keys = frozenset()
        self._layers = ()
        self._layer_cache.clear()
        self._overview = self._frame = None
        self._overlay = None
        self._regions, self._active, self._points = [], None, []
        self._point_colors = None
        self._map = QRectF()
        self.set_draw_mode(False)
        self.fit()

    def set_draw_mode(self, enabled):
        self._draw = bool(enabled)
        self._drag = ""
        self._cursor()
        self.update()

    def set_regions(self, regions, selected_id=None, *, anchors=None):
        self._regions = list(regions)
        self._active = selected_id
        self.label_anchors = dict(anchors or {})
        self.update()

    def set_points(self, list_of_xy):
        self._point_colors = None
        self._points = [(float(x), float(y)) for x, y in list_of_xy]
        self.update()

    def set_class_points(self, points, indices, palette, selected=None):
        self._points, self._point_colors = [], []
        for (x, y), index in zip(points, indices):
            if selected is None or index == selected:
                self._points.append((float(x), float(y)))
                self._point_colors.append(palette[index])
        self.update()

    def set_overlay(self, image, rect=None):
        self._overlay = image
        if image is not None:
            self._overlay_box = (QRectF(*rect) if rect is not None
                                 else QRectF(0, 0, *self._slide.dimensions))
        self.update()

    def thumbnail(self):
        if self._overview is not None:
            return self._overview.scaled(100, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def viewpoint(self):
        return None if self._fit else [self._center.x(), self._center.y(), self._zoom]

    def restore_view(self, view):
        if not self._slide or not isinstance(view, list) or len(view) != 3:
            return
        if not all(type(v) in (float,int) and -2**32 < v < 2**32 for v in view):
            return
        x,y,zoom = view
        self._center = QPointF(x,y)
        self._zoom = min(16., max(self._fit_zoom(), zoom))
        self._fit = self._zoom == self._fit_zoom()
        self._changed()

    def _fit_zoom(self):
        w, h = self._slide.dimensions
        return min(max(1, self.width() - 40) / w, max(1, self.height() - 40) / h, 1.)

    def fit(self):
        self._fit = True
        if self._slide:
            self._zoom = self._fit_zoom()
            self._center = QPointF(*self._slide.dimensions) / 2
            self._changed()
        else:
            self.update()

    def focus_rect(self, rect, fraction=.38):
        if not self._slide or not rect:
            return
        box = QRectF(*rect)
        if box.isEmpty():
            return
        self._fit = False
        self._center = box.center()
        self._zoom = min(16., max(self._fit_zoom(), fraction * min(
            self.width() / box.width(), self.height() / box.height())))
        self._changed()

    def zoom_by(self, factor, anchor=None):
        if not self._slide:
            return
        anchor = anchor if anchor is not None else self._midpoint()
        before = self._world(anchor)
        self._zoom = min(16., max(self._fit_zoom(), self._zoom * factor))
        if self._zoom == self._fit_zoom():
            self.fit()
            return
        self._fit = False
        self._center += before - self._world(anchor)
        self._changed()

    def _midpoint(self):
        return QPointF(self.width() / 2, self.height() / 2)

    def _world(self, pos):
        return (pos - self._midpoint()) / self._zoom + self._center

    def _screen(self, box):
        return QRectF((box.topLeft() - self._center) * self._zoom + self._midpoint(),
                      box.size() * self._zoom)

    def _visible(self):
        return QRectF(self._world(QPointF()), self._world(QPointF(self.width(), self.height())))

    def _changed(self):
        limits = []
        for center, dimension, span in zip(self._center.toTuple(), self._slide.dimensions,
                                           (self.width(), self.height())):
            edge = min(span / (2 * self._zoom), dimension / 2)
            limits.append(max(edge, min(center, dimension - edge)))
        self._center = QPointF(*limits)
        self._token += 1
        self._pool.clear()
        self._timer.start(40)
        self.zoomChanged.emit(100 * self._zoom)
        self.update()

    def _request(self):
        if not self._slide:
            return
        area = self._visible().intersected(QRectF(0, 0, *self._slide.dimensions)).toAlignedRect()
        if area.isEmpty():
            return
        box = area.getRect()
        # Decode at up to native resolution; the painter handles further magnification.
        density = min(1., self._zoom * self.devicePixelRatioF(), 3072 / max(box[2:]))
        size = tuple(max(1, round(d * density)) for d in box[2:])
        self._pool.start(_ReadFrame(self._frames, self._token, self._slide,
                                    box, size, self._overview is None))

    def _receive(self, token, box, frame, overview, error):
        if token != self._token:
            return
        if overview is not None:
            self._overview = overview
        self._frame, self._box = frame, QRectF(*box)
        if error:
            self._overview = None
            self.error.emit(error)
        else:
            self.imageLoaded.emit()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._slide:
            self.fit() if self._fit else self._changed()

    def wheelEvent(self, event):
        if not self._slide:
            return
        delta = event.angleDelta().y() or event.pixelDelta().y()
        self.zoom_by(1.25 ** max(-5., min(5., delta / 120)), event.position())
        event.accept()

    def _cursor(self):
        if not self._slide:
            self.unsetCursor()
        elif self._drag == "pan":
            self.setCursor(Qt.ClosedHandCursor)
        elif self._draw:
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.OpenHandCursor)

    def _navigate(self, pos):
        scale = (pos - self._map.topLeft()) / self._map.width()
        self._center = scale * self._slide.dimensions[0]
        self._changed()

    def _point(self, pos):
        pt = self._world(pos)
        w, h = self._slide.dimensions
        return QPointF(min(w, max(0., pt.x())), min(h, max(0., pt.y())))

    def mousePressEvent(self, event):
        if not self._slide or event.button() not in (Qt.LeftButton, Qt.MiddleButton):
            return
        self._press = event.position()
        self._origin = self._center
        if self._map.contains(self._press):
            self._drag = "map"
            self._navigate(self._press)
        elif self._draw and event.button() == Qt.LeftButton:
            self._drag = "draw"
            self._start = self._end = self._point(self._press)
        else:
            self._drag = "pan"
        self._cursor()

    def mouseMoveEvent(self, event):
        if not self._slide:
            return
        pos = event.position()
        if self._drag == "pan":
            self._center = self._origin - (pos - self._press) / self._zoom
            self._changed()
        elif self._drag == "draw":
            self._end = self._point(pos)
            self.update()
        elif self._drag == "map":
            self._navigate(pos)
        pt = self._world(pos)
        if 0 <= pt.x() < self._slide.dimensions[0] and 0 <= pt.y() < self._slide.dimensions[1]:
            self.cursorMoved.emit(int(pt.x()), int(pt.y()))

    def mouseReleaseEvent(self, event):
        if not self._slide or not self._drag:
            return
        action, self._drag = self._drag, ""
        self._cursor()
        pos = event.position()
        if action == "draw":
            box = QRectF(self._start, self._point(pos)).normalized()
            if min(box.width(), box.height()) * self._zoom >= 3:
                self.regionDrawn.emit(box.toAlignedRect().getRect())
            self.update()
        elif action == "pan" and (pos - self._press).manhattanLength() <= 4:
            if not self._draw and event.button() == Qt.LeftButton:
                pt = self._world(pos)
                self.pointClicked.emit(pt.x(), pt.y())
            for region in reversed(self._regions):
                if contains(region, *self._world(pos).toTuple()):
                    self.selected.emit(region["id"])
                    break

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self._drag:
            self._drag = ""
            self._cursor()
            self.update()
        else:
            super().keyPressEvent(event)

    def _draw_image(self, p, image, box):
        # Clip in source space to stay inside the raster paint engine's coordinate range.
        cut = box.intersected(self._visible())
        if not cut.isEmpty():
            sx, sy = image.width() / box.width(), image.height() / box.height()
            src = QRectF((cut.x() - box.x()) * sx, (cut.y() - box.y()) * sy,
                         cut.width() * sx, cut.height() * sy)
            p.drawImage(self._screen(cut), image, src)

    def _draw_regions(self, p):
        p.setBrush(Qt.NoBrush)
        for region in sorted(self._regions, key=lambda r: r["id"] == self._active):
            area = self._screen(QRectF(*region["rect"]))
            if not area.intersects(QRectF(self.rect())):
                continue
            active = region["id"] == self._active
            ink = QColor("#095d56") if active else QColor(40, 77, 80, 196)
            path = QPainterPath()
            if region.get("color"):
                ink = QColor(region["color"])
            if region.get("polygon"):
                for ring in [region["polygon"], *region.get("holes", [])]:
                    for i, point in enumerate(ring):
                        pos = (QPointF(*point) - self._center) * self._zoom + self._midpoint()
                        (path.lineTo if i else path.moveTo)(pos)
                    path.closeSubpath()
            else:
                path.addRect(area)
            p.setPen(QPen(QColor(255, 255, 255, 210), 4 if active else 3))
            p.drawPath(path)
            p.setPen(QPen(ink, 2 if active else 1.4))
            p.drawPath(path)
            anchor = self.label_anchors.get(region["id"])
            if not region["name"] or (area.width() < 36 and not active and anchor is None):
                continue
            text = p.fontMetrics().elidedText(region["name"], Qt.ElideRight, 175)
            width = p.fontMetrics().horizontalAdvance(text) + 18
            label = QRectF(area.x() - 1, area.top() - 24 if area.top() > 25 else area.top(), width, 24)
            if anchor is not None:
                label.moveCenter((QPointF(*anchor)-self._center)*self._zoom+self._midpoint())
            p.setPen(Qt.NoPen)
            p.setBrush(ink)
            p.drawRoundedRect(label, 4, 4)
            p.setPen(Qt.black if ink.lightnessF() > .65 else Qt.white)
            p.drawText(label, Qt.AlignCenter, text)
            p.setBrush(Qt.NoBrush)
        if self._drag == "draw":
            box = self._screen(QRectF(self._start, self._end).normalized())
            p.setBrush(QColor(10, 102, 91, 24))
            p.setPen(QPen(QColor("#095d56"), 2, Qt.DashLine))
            p.drawRect(box)

    def _draw_points(self, p):
        self._render_points(p, self._points, self._point_colors)

    def _render_points(self, p, points, colors=None, tint=None):
        if self._zoom < .08 or not points:
            return
        p.setBrush(Qt.NoBrush)
        visible = self._visible()
        radius = min(6., max(2.2, 8 * self._zoom))
        groups = {}
        for i, (x, y) in enumerate(points):
            if visible.contains(x, y):
                group = tint or (colors[i] if colors else None)
                groups.setdefault(group, []).append((QPointF(x, y) - self._center) * self._zoom + self._midpoint())
        p.setPen(QPen(QColor(255, 255, 255, 192), 3))
        for pts in groups.values():
            for pt in pts:
                p.drawEllipse(pt, radius, radius)
        for color, pts in groups.items():
            p.setPen(QPen(QColor(color) if color else QColor(4, 94, 86, 220), 2 if color else 1.6))
            for pt in pts:
                p.drawEllipse(pt, radius, radius)

    def _draw_scale(self, p):
        mpp = None if self._slide.pixel_only else self._slide.mpp[0]
        units = (mpp or 1.) / self._zoom
        target = 124 * units
        step = 10 ** math.floor(math.log10(target))
        length = max(value * step for value in (1, 2, 5) if value * step <= target)
        if not mpp:
            label = f"{length:g} px"
        elif length < 1000:
            label = f"{length:g} µm"
        else:
            label = f"{length / 1000:g} mm"
        bar = round(length / units)
        width = p.fontMetrics().horizontalAdvance(label)
        y = self.height() - 34
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 44, 44, 213))
        p.drawRoundedRect(QRectF(16, y - 16, bar + width + 40, 32), 7, 7)
        p.setPen(QPen(Qt.white, 2))
        p.drawLine(30, y, 30 + bar, y)
        for x in (30, 30 + bar):
            p.drawLine(x, y - 3, x, y + 3)
        p.drawText(QRectF(42 + bar, y - 16, width + 2, 32), Qt.AlignCenter, label)

    def _draw_map(self, p):
        self._map = QRectF()
        if not self._overview or self._fit or self.width() < 405 or self.height() < 215:
            return
        w, h = self._slide.dimensions
        ratio = min(146 / w, 139 / h)
        self._map = QRectF(self.width() - 22 - w * ratio, self.height() - 22 - h * ratio,
                           w * ratio, h * ratio)
        p.setPen(QPen(QColor(22, 57, 57, 51), 1))
        p.setBrush(QColor(255, 255, 255, 236))
        p.drawRoundedRect(self._map.adjusted(-5, -5, 5, 5), 7, 7)
        p.drawImage(self._map, self._overview)
        view = self._visible().intersected(QRectF(0, 0, w, h))
        at = self._map.topLeft() + view.center() * ratio
        width, height = max(6., view.width() * ratio), max(6., view.height() * ratio)
        viewport = QRectF(at.x() - width / 2, at.y() - height / 2, width, height)
        p.setPen(QPen(Qt.white, 4))
        p.setBrush(QColor(8, 102, 90, 45))
        p.drawRect(viewport)
        p.setPen(QPen(QColor("#08665a"), 2))
        p.drawRect(viewport)

    def _paint_overlay(self, p):
        """Subclass hook for registered layers, below the annotations and ruler."""

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("#e8eeed"))
            if not self._slide:
                return
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            if self._overview:
                self._draw_image(p, self._overview, QRectF(0, 0, *self._slide.dimensions))
            if self._frame:
                self._draw_image(p, self._frame, self._box)
                for layer in self._layers:
                    p.save()
                    try:
                        layer.paint(self, p)
                    finally:
                        p.restore()
            if self._overlay is not None and self._frame:
                p.save()
                p.setOpacity(self.overlay_strength)
                self._draw_image(p, self._overlay, self._overlay_box)
                p.restore()
            self._paint_overlay(p)
            self._draw_points(p)
            self._draw_regions(p)
            if self.width() > 240 and self.height() > 90:
                self._draw_scale(p)
            self._draw_map(p)
        finally:
            p.end()
