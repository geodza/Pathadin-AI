"""A local observation editor. The owner decides whether to persist the returned record."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLineEdit, QPlainTextEdit, QScrollArea, QVBoxLayout

from appearance import box, button, label, pic, rule
from slide_canvas import SlideCanvas


class Observation(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.t = t = win.t
        self.region = win.region
        self.points = []
        self.ready = False
        self.percent = 0.
        self.failure = ''
        self.setWindowTitle(t('Manual observation'))
        self.setMinimumSize(720, 410)
        screen = win.screen().availableGeometry()
        self.resize(min(1020, screen.width() - 52), min(660, screen.height() - 80))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        shell, body = box('h')
        outer.addWidget(shell, 1)
        viewer, left = box()
        body.addWidget(viewer, 1)
        bar, row = box('h', (13, 9, 10, 9), 4, 'shelf')
        row.addWidget(pic('region'))
        caption = label(self.region['name'], 'section')
        caption.setToolTip(self.region['name'])
        caption.setMinimumWidth(0)
        caption.setText(self.fontMetrics().elidedText(self.region['name'], Qt.ElideMiddle, 135))
        row.addWidget(caption, 1)
        self.canvas = SlideCanvas()
        self.scale = label('', 'tag')
        self.scale.setAlignment(Qt.AlignCenter)
        self.scale.setMinimumWidth(48)
        row.addWidget(button(glyph='minus', fn=lambda: self.canvas.zoom_by(.8)))
        row.addWidget(self.scale)
        row.addWidget(button(glyph='plus', fn=lambda: self.canvas.zoom_by(1.25)))
        row.addWidget(button(t('Fit'), 'fit', self.focus_region, 'small'))
        left.addWidget(bar)
        left.addWidget(self.canvas, 1)
        self.canvas.zoomChanged.connect(self.zoom)
        self.canvas.imageLoaded.connect(self.loaded)
        self.canvas.error.connect(self.failed)
        self.canvas.pointClicked.connect(self.mark)

        side, controls = box()
        side.setFixedWidth(336)
        body.addWidget(side)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form, layout = box('v', (20, 20, 20, 16), 8, 'sheet')
        scroll.setWidget(form)
        controls.addWidget(scroll, 1)
        title, header = box('h', gap=9)
        header.addWidget(pic('pencil', px=20))
        header.addWidget(label(t('Manual observation'), 'title', True), 1)
        layout.addWidget(title)
        layout.addSpacing(6)
        self.feature = QLineEdit()
        self.feature.setMaxLength(120)
        self.feature.setClearButtonEnabled(True)
        self.feature.setAccessibleName(t('Measurement name'))
        layout.addWidget(label(t('Measurement name') + ' *', 'section'))
        layout.addWidget(self.feature)
        self.value, self.unit = QLineEdit(), QLineEdit()
        self.unit.setMaxLength(60)
        fields, pair = box('h', gap=10)
        for key, edit, stretch in [('Value', self.value, 3), ('Unit', self.unit, 2)]:
            group, group_layout = box(gap=5)
            group_layout.addWidget(label(t(key), 'section'))
            edit.setAccessibleName(t(key))
            edit.setMinimumWidth(0)
            group_layout.addWidget(edit)
            pair.addWidget(group, stretch)
        layout.addWidget(fields)
        layout.addWidget(label(t('Enter a value or leave it blank to use the point count.'), 'muted', True))
        layout.addSpacing(5)
        well, marks = box('v', (12, 8, 12, 12), 6, 'well')
        summary, row = box('h', gap=6)
        row.addWidget(label(t('Point count'), 'section', True))
        self.count = label('0', 'fig')
        row.addWidget(self.count)
        row.addStretch()
        self.undo = button(t('Undo last'), 'back', self.undo_last, 'small')
        row.addWidget(self.undo)
        marks.addWidget(summary)
        self.hint = label('', 'sub', True)
        marks.addWidget(self.hint)
        layout.addWidget(well)
        layout.addSpacing(3)
        layout.addWidget(label(t('Notes'), 'section'))
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName(t('Notes'))
        self.notes.setMinimumHeight(72)
        self.notes.setMaximumHeight(155)
        layout.addWidget(self.notes, 1)
        layout.addStretch()

        controls.addWidget(rule())
        footer, buttons = box('h', (12, 12, 16, 12), 8)
        buttons.addStretch()
        buttons.addWidget(button(t('Cancel'), fn=self.reject))
        self.save = button(t('Save measurement'), fn=self.accept, role='main')
        buttons.addWidget(self.save)
        controls.addWidget(footer)
        self.feature.textChanged.connect(self.validate)
        self.value.textChanged.connect(self.validate)
        self.feature.setFocus()
        self.canvas.set_slide(win.slide)
        self.canvas.set_regions([self.region], self.region['id'])
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.focus_region()

    def focus_region(self):
        self.canvas.focus_rect(self.region['rect'])
        w, h = self.region['rect'][2:]
        target = 75 * min(self.canvas.width() / w, self.canvas.height() / h)
        self.canvas.zoom_by(target / self.percent)

    def zoom(self, percent):
        self.percent = percent
        self.scale.setText(f'{percent:.1f}%' if percent < 10 else f'{percent:.0f}%')
        self.refresh()

    def loaded(self):
        self.ready, self.failure = True, ''
        self.refresh()

    def failed(self, reason):
        self.ready, self.failure = False, reason
        self.refresh()

    def mark(self, x, y):
        # The viewport hides points at overview scale. Never add an invisible mark.
        if not self.ready or self.percent < 8:
            return
        left, top, width, height = self.region['rect']
        from slide_canvas import contains
        if contains(self.region,x,y):
            self.points.append([x, y])
            self.canvas.set_points(self.points)
            self.refresh()

    def undo_last(self):
        if self.points:
            self.points.pop()
            self.canvas.set_points(self.points)
            self.refresh()

    def refresh(self):
        self.undo.setEnabled(bool(self.points))
        self.count.setText(str(len(self.points)))
        hint = 'Zoom in to mark points.' if self.percent < 8 else 'Click inside the region to mark points. Drag to pan.'
        self.hint.setText(self.failure or self.t(hint))
        self.validate()

    def validate(self):
        valid = self.feature.text().strip() and (self.value.text().strip() or self.points)
        self.save.setEnabled(bool(valid) and not self.failure)

    def record(self):
        name = self.feature.text().strip()
        entered = self.value.text().strip()
        unit = self.unit.text().strip()
        if self.failure or not name or not (entered or self.points):
            return None
        count = len(self.points)
        value = entered or str(count)
        metrics = {name: f'{value} {unit}'.rstrip()}
        if entered and count:
            # Preserve a user-defined name even if it matches the secondary metric.
            metrics['Point count' if name != 'Point count' else 'Point count (marks)'] = count
        return dict(metrics=metrics, points=[p.copy() for p in self.points],
                    details=dict(feature=name, value=value, unit=unit,
                                 notes=self.notes.toPlainText().strip(), point_count=count,
                                 value_source='entered' if entered else 'point_count'))


def collect(win):
    dialog = Observation(win)
    try:
        if dialog.exec() == QDialog.Accepted:
            return dialog.record()
        return None
    finally:
        dialog.canvas.set_slide(None)
        dialog.deleteLater()
