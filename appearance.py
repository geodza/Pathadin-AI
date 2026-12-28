"""Shared visual vocabulary for the native workspace."""
from functools import lru_cache

from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
                               QWidget, QSizePolicy)

GREEN = '#09685b'
NIGHT = False
MUTED = '#57706e'
INK = '#173533'
PALE = '#def3ef'
ART = {
    'tools':'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    'analysis':'M3 5h4M11 5h10M3 12h10M17 12h4M3 19h2M9 19h12M11 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M9 19a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
    'results':'M4 20V4M4 20h17M9 16v-6M14 16V4M19 16v-3',
    'compare':'M2 5h8v14H2zM14 5h8v14h-8z',
    'assistant':'M4 4h16v13H9l-5 4zM8 9h8M8 12h5',
    'workspace':'M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M8 3v18 M8 10h13',
    'study':'M8 3h8v4H8z M8 5H5v16h14V5h-3 M9 12h6 M9 16h4',
    'activity':'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
    'file':'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18',
    'down':'M6 9l6 6 6-6',
    'right':'M9 6l6 6-6 6',
    'plus':'M5 12h14M12 5v14',
    'minus':'M5 12h14',
    'fit':'M3 9V4h5 M16 4h5v5 M3 15v5h5 M16 20h5v-5 M8 9h8v6H8z',
    'save':'M4 3h12l5 5v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4z M8 3v6h8V3M7 21v-8h10v8',
    'globe':'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M3 12h18 M12 3q-8 9 0 18 8-9 0-18',
    'lock':'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
    'upload':'M3 14v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4 M12 15V3 M7 8l5-5 5 5',
    'export':'M3 14v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4 M12 3v12 M7 10l5 5 5-5',
    'dots':'M5 12h.2M12 12h.2M19 12h.2',
    'region':'M3 3h4v4H3z M17 3h4v4h-4z M3 17h4v4H3z M17 17h4v4h-4z M5 7v10M19 7v10M7 5h10M7 19h10',
    'pan':'M7.5 13V5a1.6 1.6 0 0 1 3.2 0v5.5V3.7a1.7 1.7 0 0 1 3.4 0v6.8V5a1.6 1.6 0 0 1 3.2 0v6.5V8a1.6 1.6 0 0 1 3.2 0v6q0 8-7 8H12q-3 0-6-4l-3.1-5q-.8-3.8 2.4-2.3z',
    'geometry':'M2 16L16 2l6 6L8 22zM6 12l3 3M9 9l2 2M12 6l3 3',
    'observation':'M13 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-8M9 12l10-10 3 3-10 10-4 1z M16 5l3 3',
    'stain':'M11 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M21 8a3 3 0 1 1-6 0 3 3 0 1 1 6 0M16 17a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
    'model':'M12 2l9 5v10l-9 5-9-5V7z M12 22V12L3 7 M12 12l9-5 M7.5 4.5l9 5',
    'play':'M6 4l13 8-13 8z',
    'tick':'M5 12l5 5L20 6',
    'pencil':'M4 16L17 3l4 4L8 20l-5 1z M14 6l4 4',
    'slide':'M4 2h16v20H4z M4 8h16 M14.5 15a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0',
    'eye':'M2 12Q12 -3 22 12Q12 27 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    'hidden':'M2 2l20 20M5 8Q3 10 2 12q6 9 14 6M9 5q7-2 13 7l-3 4',
    'info':'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 12v5M12 7v.5',
    'back':'M20 12H4 M10 6l-6 6 6 6',
    'image':'M3 4h18v16H3zM3 16l5-5 5 5 3-3 5 5M17 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0',
    'list':'M4 5h16M4 12h16M4 19h16',
    'layers':'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
    'gallery':'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
}


@lru_cache(maxsize=180)
def icon(key, color=GREEN, px=18):
    if NIGHT and color in (GREEN,MUTED,INK):
        color='#91dacb'
    if key == 'logo':
        content = ('<rect x="2" y="2" width="20" height="20" rx="5" fill="#c6f4df"/>'
                   '<g transform="rotate(32 12 12)"><rect x="8" y="4.3" width="8" height="15.4" rx="1.3" fill="#144f49"/>'
                   '<path d="M9.3 7H15" stroke="#c6f4df" stroke-width="1.6"/>'
                   '<circle cx="12" cy="13" r="2.35" fill="#ffb5a8"/></g>')
    else:
        width = 3.5 if key == 'dots' else 1.75
        content = f'<path d="{ART[key]}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'
    svg = QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{content}</svg>'.encode())
    pix = QPixmap(px*3, px*3)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    svg.render(p, QRectF(0,0,px*3,px*3))
    p.end()
    pix.setDevicePixelRatio(3)
    return QIcon(pix)


def pic(key, color=GREEN, px=18):
    w = QLabel()
    w.setPixmap(icon(key,color,px).pixmap(px,px))
    w.setFixedSize(px,px)
    return w


def label(text='', role='body', wrap=False):
    w = QLabel()
    w.setObjectName(role)
    w.setTextFormat(Qt.PlainText)
    w.setText(str(text))
    w.setWordWrap(wrap)
    return w


def box(direction='v', margins=(0,0,0,0), gap=0, role=''):
    w = QFrame()
    if role:
        w.setObjectName(role)
    layout = (QVBoxLayout if direction=='v' else QHBoxLayout)(w)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return w, layout


def button(text='', glyph=None, fn=None, role='flat', tip='', color=None, px=17):
    w = QPushButton((' ' if glyph and text else '') + text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    if glyph:
        color = color or {'main':'white','nav':PALE,'header':PALE}.get(role,GREEN)
        w.setIcon(icon(glyph, color, px))
        w.setIconSize(QSize(px,px))
    if tip:
        w.setToolTip(tip)
    if fn:
        w.clicked.connect(lambda checked=False: fn())
    w.setAutoDefault(False)
    return w


def rule(vertical=False):
    w = QFrame()
    w.setObjectName('rule')
    (w.setFixedWidth if vertical else w.setFixedHeight)(1)
    if vertical:
        w.setFixedHeight(22)
    return w


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


STYLE = """
QMainWindow, QDialog, QMessageBox {background:#fff;}
QWidget {font-size:14px; color:#1b3333; outline:0;}
QFrame#top {background:#103f3b;}
QFrame#sheet, QFrame#rail {background:#ffffff;}
QFrame#shelf, QFrame#bottom {background:#f6f9f8;}
QFrame#rule {background:#dde6e4;}
QLabel {background:transparent;}
QLabel#brand {color:white; font-size:21px; font-weight:650;}
QLabel#muted {font-size:12px; color:#647977;}
QLabel#sub {font-size:13px; color:#55706c;}
QLabel#tag {font-size:12px; font-weight:600; color:#47706b;}
QLabel#title {font-size:18px; font-weight:650; color:#172f2f;}
QLabel#hero {font-size:25px; font-weight:650; color:#163636;}
QLabel#section {font-size:14px; font-weight:600; color:#213e3b;}
QLabel#value {font-size:14px; color:#1a3b38; font-weight:600;}
QLabel#fig {font-size:18px; font-weight:650; color:#0a6457;}
QLabel#badge {background:#e8f4ef; color:#155f50; border-radius:9px; font-size:12px; font-weight:600; padding:2px 7px;}
QLabel#light {color:#c3dfda; font-size:13px;}
QLabel#signal {color:#0a695c; font-weight:600; font-size:12px;}
QPushButton {border:none; background:transparent; color:#28504a; padding:5px 9px; min-height:22px; border-radius:6px; font-weight:500; font-size:13px;}
QPushButton:hover {background:#eef4f3;}
QPushButton:pressed {background:#deede8;}
QPushButton:checked {background:#dff1eb; color:#085a4f;}
QPushButton:focus-visible {border:1px solid #489e8c;}
QPushButton#outline {background:white; border:1px solid #d4dfdc; padding:6px 12px;}
QPushButton#outline:hover {background:#ecf6f3; border-color:#9fc4b9;}
QPushButton#nav {border-radius:0; color:#c6e1dc; font-size:14px; font-weight:500; padding:0 10px; border-top:3px solid transparent; border-bottom:3px solid transparent;}
QPushButton#nav:hover,QPushButton#header:hover {background:#1b5550;}
QPushButton#nav:checked {background:#1c544e; border-bottom:3px solid #9de4c8; color:white;}
QPushButton#header {color:white; padding:5px 8px; font-weight:600;}
QPushButton#save {background:#cbefdf; color:#10493d; font-weight:600; padding:5px 14px;}
QPushButton#save:hover {background:#ecfff6;}
QPushButton#main {background:#0b695b; color:white; padding:9px 14px; font-size:14px; font-weight:600;}
QPushButton#main:hover {background:#085549;}
QPushButton#main:disabled {background:#d8e5e2; color:#718782;}
QPushButton#link {font-weight:600; color:#087060; background:transparent; padding:3px;}
QPushButton#link:hover {color:#053e36; text-decoration:underline;}
QPushButton#tiny {padding:3px 5px;}
QPushButton#small {font-size:12px; padding:4px 7px;}
QPushButton:disabled {color:#a1b1af;}
QListWidget, QScrollArea {border:none; background:transparent;}
QListWidget::item {border-radius:6px; padding:0; margin:2px 0; border:1px solid transparent;}
QListWidget::item:selected {background:#e5f4ee; border:1px solid #bee2d6; color:#165c50;}
QListWidget::item:!selected:hover {background:#f1f6f4;}
QListWidget#regions::item {padding:3px 8px; font-size:13px;}
QListWidget#regions {font-size:13px;}
QFrame#method {background:white; border:1px solid #dfe7e5; border-radius:8px;}
QFrame#method:hover {background:#f2f8f6; border-color:#b3d2c8;}
QFrame#chosen {background:#edf8f4; border:1px solid #33977f; border-radius:8px;}
QFrame#well {background:#f4f8f7; border-radius:8px;}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {background:white; border:1px solid #d7e3df; padding:6px 8px; border-radius:5px; selection-background-color:#157264;}
QLineEdit:focus,QPlainTextEdit:focus {border:1px solid #198471;}
QCheckBox {spacing:7px; font-size:13px;}
QCheckBox::indicator {width:14px; height:14px;}
QMenu {background:white; padding:5px; border:1px solid #d4dfdc;}
QMenu::item {padding:7px 28px 7px 12px; border-radius:4px;}
QMenu::item:selected {background:#e6f4ef; color:#0a6859;}
QMenu::separator {height:1px; background:#e2ebe8; margin:4px;}
QTableWidget {border:1px solid #dce6e3; border-radius:8px; background:#fff; gridline-color:#edf2f1; selection-color:#14594c; selection-background-color:#dff2e9;}
QHeaderView::section {background:#f3f7f6; padding:9px; font-size:13px; font-weight:600; border:none; color:#57706e;}
QScrollBar:vertical {width:8px; background:transparent;}
QScrollBar::handle:vertical {background:#c9d8d5; border-radius:4px; min-height:26px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QToolTip {color:white; background:#153d39; padding:5px; border:0;}
"""
