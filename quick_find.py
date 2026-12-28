"""Keyboard navigation within the open workspace. Bookmarks store only a viewport."""
from functools import partial
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget
from appearance import button, label
from actions import METHODS
import workspace as ws


def bookmark(win):
    card = win.card
    if not card:
        return win.warn(win.t("Start with a slide"))
    before = card.get("bookmarks", [])
    if len(before) >= 200:
        return win.warn(win.t("Limit of 200 bookmarks per slide."))
    win.page(0)
    view = win.canvas.viewpoint()
    name = win.input("Add bookmark", "Name", f"{(win.region or card)['name']} · {len(before)+1}")
    if not name:
        return
    try:
        ws.check_source(card)
        marks = before + [dict(id=ws.uid(), name=name, view=view)]
        ws.ensure_room(dict(win.doc, slides=[dict(s, bookmarks=marks) if s is card else s
                                              for s in win.doc["slides"]]))
        card["bookmarks"] = marks
        win.mark()
        win.notify(win.t("Bookmarks")+"   ·   "+name+"   ·   Ctrl+K")
    except Exception as exc:
        win.warn(exc)


def visit(win, card, mark=None):
    try:
        ws.check_source(card)
        win.query.clear()
        if win.activate(card):
            win.page(0)
            if mark:
                win.draw(False)
                if mark["view"] is None:
                    win.canvas.fit()
                else:
                    win.canvas.restore_view(mark["view"])
    except Exception as exc:
        win.warn(exc)


def entries(win):
    from ready_tab import translator
    def ready():
        win.model_tab = 0
        win.page(3)
    yield translator(win)("Ready models")+"    ·    V9", "Ready models", ready, None
    commands = [
        ("Layer manager","Ctrl+Shift+L",win.manage_layers),
        ("Cell gallery","Ctrl+Shift+E",win.cell_gallery),
        ("Tubule outlines","Ctrl+Shift+T",win.tubule_outlines),
        ("Cells by structure","Ctrl+Shift+B",win.cells_by_structure),
        ("Add bookmark","Ctrl+D",win.bookmark_view),
        ("Review queue","Ctrl+Shift+R",win.review_queue),
        ("Annotations","Ctrl+Shift+A",win.annotations),
        ("Compare slides","Ctrl+Shift+C",win.compare),
        ("Guided mask","Ctrl+Shift+G",win.guided_mask),
        ("Morphology","Ctrl+Shift+M",win.morphology),
        ("Figure","Ctrl+Shift+F",win.figures),
        ("Mask comparison","",win.mask_comparison),
        ("Evidence assistant","",win.assistant),
        ("Offline settings","",win.settings),
        ("Open workspace…","Ctrl+Shift+O",win.open_doc),
        ("Full screen","F11",win.full_screen),
    ]
    for n,i in enumerate((0,1,2,5,3,4,6),1):
        commands.append((win.navkeys[i], f"Ctrl+{n}",partial(win.page,i)))
    for key, shortcut, action in commands:
        yield win.t(key)+("    ·    "+shortcut if shortcut else ""), key, action, None
    for card in win.doc["slides"]:
        for mark in reversed(card.get("bookmarks", [])):
            title = "    ·    ".join([win.t("Bookmarks"),mark["name"],card["name"]])
            yield title, "bookmarks "+card["case"], partial(visit,win,card,mark), (card,mark)
    for card in win.doc["slides"]:
        title = "    ·    ".join(filter(None,[win.t("Slide"),card["name"],card["case"]]))
        yield title, "slide", partial(visit,win,card), None
        for region in card["regions"]:
            dest = dict(slide_id=card["id"],region_id=region["id"])
            title = "    ·    ".join([win.t("Region"),region["name"],card["name"]])
            yield title, "region "+card["case"], partial(win.goto,dest), None
    for item in reversed(win.doc["results"]):
        details = item["details"]
        method = METHODS[item["method"]][0]
        name = (details.get("manifest",{}).get("name") if item["method"]=="model" else None)
        if item.get("engine")=="compartments/1":
            name = win.t("Cells by structure")
        elif "gallery" in details:
            name = win.t("Cell gallery")
        title = "    ·    ".join([win.t("Results"),str(name or win.t(method)),item["region_name"],
                                   item["slide_name"],item["time"][:19].replace("T"," "),item["id"][:6]])
        yield title, "results "+method+" "+item["case"]+" "+item["id"], partial(win.goto,item), None


class Palette(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        t = win.t
        self.setWindowTitle(t("Commands and navigation")+"   ·   Ctrl+K")
        self.resize(min(750,win.width()-45),min(510,win.height()-70))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,18,18,18)
        layout.setSpacing(10)
        self.query = QLineEdit()
        self.query.setPlaceholderText(t("Find a command, slide, region, result or bookmark"))
        self.query.setClearButtonEnabled(True)
        self.query.installEventFilter(self)
        layout.addWidget(self.query)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(3)
        layout.addWidget(self.list,1)
        bottom = QHBoxLayout()
        self.counter = label("", "muted")
        bottom.addWidget(self.counter)
        self.remove = button(t("Remove"),None,self.delete_bookmark,"outline")
        bottom.addWidget(self.remove)
        bottom.addStretch()
        bottom.addWidget(button(t("Cancel"),None,self.reject))
        self.go = button(t("Open"),None,self.launch,"main")
        bottom.addWidget(self.go)
        layout.addLayout(bottom)
        self.query.textChanged.connect(self.refresh)
        self.query.returnPressed.connect(self.launch)
        self.list.itemActivated.connect(self.launch)
        self.list.currentRowChanged.connect(self.selection)
        self.action = None
        self.refresh()
        self.query.setFocus()

    def eventFilter(self, obj, event):
        if obj is self.query and event.type()==QEvent.KeyPress and event.key() in (Qt.Key_Down,Qt.Key_Up):
            i = self.list.currentRow() + (1 if event.key()==Qt.Key_Down else -1)
            if self.matches:
                self.list.setCurrentRow(i % len(self.matches))
            return True
        return super().eventFilter(obj,event)

    def refresh(self,*_):
        words = self.query.text().casefold().split()
        self.list.clear()
        self.matches = []
        for title,extra,fn,mark in entries(self.win):
            haystack = (title+" "+extra).casefold()
            if all(word in haystack for word in words):
                self.list.addItem(title)
                self.matches.append((fn,mark))
                if len(self.matches)==150:
                    break
        self.counter.setText(f"↑  ↓     Enter       ·       {len(self.matches)}"+("+" if len(self.matches)==150 else ""))
        self.go.setEnabled(bool(self.matches))
        self.list.setCurrentRow(0)
        self.selection(self.list.currentRow())

    def selection(self,i):
        self.remove.setVisible(i>=0 and self.matches[i][1] is not None)

    def delete_bookmark(self):
        i = self.list.currentRow()
        if i>=0 and self.matches[i][1] and self.win.confirm("Remove bookmark?"):
            card,mark = self.matches[i][1]
            card["bookmarks"].remove(mark)
            if not card["bookmarks"]:
                card.pop("bookmarks")
            self.win.mark()
            self.refresh()

    def launch(self,*_):
        i = self.list.currentRow()
        if i>=0:
            self.action = self.matches[i][0]
            self.accept()


def open_palette(win):
    dialog = Palette(win)
    try:
        if dialog.exec()==QDialog.Accepted and dialog.action:
            dialog.action()
    finally:
        dialog.deleteLater()
