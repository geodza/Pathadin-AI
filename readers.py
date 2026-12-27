"""Local blinded reading files and coordinator imports.

Only the question, randomly ordered opaque field keys and RGB crops leave the
coordinator workspace. Digests catch mix-ups and edits. They do not authenticate
the reader or prevent someone opening files they can access.
"""
from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import io
import json
import re
import secrets
import struct
import uuid

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QLineEdit, QMessageBox, QVBoxLayout)

import analysis_engine as ae
import workspace as ws
from appearance import box, button, label
from offline import data_root, local_path


MAX_FIELDS = 64
MAX_BYTES = 64 * 1024 * 1024
MAX_RESPONSES = 256 * 1024
WARNING = "This package contains tissue images and the study question. Check for identifiers before sharing."
_ALL = "Enter an answer for every field."
_CODE = "Use a different code for each independent reader."


def _require(condition, message="Invalid reader file."):
    if not condition:
        raise ValueError(message)


def _text(value, limit, required=True):
    return (isinstance(value, str) and len(value) <= limit and
            (not required or bool(value.strip())) and
            all(c.isprintable() or c in "\r\n\t" for c in value))


def _digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _hex(text, length):
    return isinstance(text, str) and len(text) == length and re.fullmatch("[0-9a-f]+", text)


def _read(path, cap):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs), "Duplicate keys in reader file.")
        return obj

    path = local_path(path)
    _require(path.is_file() and 0 < path.stat().st_size <= cap, "Reader file is missing, empty or too large.")
    with path.open("rb") as stream:
        raw = stream.read(cap + 1)
    _require(len(raw) <= cap)
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    _require(isinstance(value, dict))
    return value


def _png(value):
    """Check dimensions and chunk types before allowing the bounded RGB decode."""
    _require(isinstance(value, str) and len(value) <= 4_500_000)
    raw = base64.b64decode(value, validate=True)
    _require(raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and len(raw) >= 45)
    w, h = struct.unpack_from(">II", raw, 16)
    _require(0 < w <= 1024 and 0 < h <= 1024 and raw[24:29] == b"\x08\x02\x00\x00\x00",
             "Expected an RGB crop up to 1024 pixels per side.")
    # Only the three PNG chunk types emitted by our image encoder are allowed.
    offset, blocks = 33, 0
    while offset + 12 <= len(raw):
        size, kind = struct.unpack_from(">I4s", raw, offset)
        offset += size + 12
        if kind == b"IEND":
            _require(size == 0 and offset == len(raw) and blocks > 0)
            break
        _require(kind == b"IDAT" and blocks < 1024)
        blocks += 1
    else:
        raise ValueError("Incomplete PNG crop.")
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
        image.verify()
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
        image.load()
        return image.copy()


def _crop(card, field):
    slide = ws.open_registered(card)
    try:
        rgb, mask = ae.frame(slide, field, 1024)
        ws.check_source(card)
        clean = Image.new("RGB", rgb.size, "white")
        clean.paste(rgb, (0, 0), mask)
        stream = io.BytesIO()
        clean.save(stream, format="PNG")
        return base64.b64encode(stream.getvalue()).decode("ascii")
    finally:
        ws.release(slide)


def _check_snapshots(doc, fields):
    seen = set()
    for field in fields:
        card = ws.by_id(doc["slides"], field["slide_id"])
        region = ws.by_id(card["regions"], field["region_id"]) if card else None
        _require(region and field["region_id"] not in seen, "Missing or duplicate reader field.")
        ref = ws.snapshot(card, region)
        _require(all(field.get(k) == ref.get(k) for k in (
            "slide_id", "region_id", "rect", "signature", "info", "polygon", "holes"
        )), "The field no longer matches the original slide and region.")
        seen.add(field["region_id"])


def validate_sets(doc):
    """Check private snapshots independently of subsequent study draft changes."""
    records = doc.get("reader_sets", [])
    _require(isinstance(records, list))
    ids, digests = set(), set()
    for record in records:
        _require(isinstance(record, dict) and set(record) == {
            "id", "plan_id", "question", "digest", "keys", "fields", "mapping_digest"
        })
        _require(_hex(record["id"], 32) and record["id"] not in ids)
        _require(_hex(record["digest"], 64) and record["digest"] not in digests)
        _require(_text(record["question"], 4096, False) and _text(record["plan_id"], 8192))
        keys, fields = record["keys"], record["fields"]
        _require(isinstance(keys, list) and isinstance(fields, list)
                 and 1 <= len(keys) == len(fields) <= MAX_FIELDS)
        _require(all(_hex(k, 32) for k in keys) and len(set(keys)) == len(keys))
        _require(record["mapping_digest"] == _digest({k: v for k, v in record.items()
                                                       if k != "mapping_digest"}),
                 "The saved reader mapping changed.")
        _check_snapshots(doc, fields)
        ids.add(record["id"])
        digests.add(record["digest"])


def create_set(doc, plan):
    fields = deepcopy(plan["fields"])
    _require(1 <= len(fields) <= MAX_FIELDS, "Select 1–64 study fields per reader set.")
    _require(_text(plan["question"], 4096, False))
    _check_snapshots(doc, fields)
    secrets.SystemRandom().shuffle(fields)
    package = dict(question=plan["question"], fields=[])
    total = 0
    for field in fields:
        encoded = _crop(ws.by_id(doc["slides"], field["slide_id"]), field)
        total += len(encoded)
        _require(total <= MAX_BYTES, "Reader set exceeds 64 MiB. Use fewer fields.")
        package["fields"].append({"key": uuid.uuid4().hex, "png": encoded})
    payload = ws.encode(package)
    _require(len(payload) <= MAX_BYTES, "Reader set exceeds 64 MiB. Use fewer fields.")
    record = dict(id=ws.uid(), plan_id=plan["id"], question=plan["question"],
                  digest=_digest(package), keys=[r["key"] for r in package["fields"]], fields=fields)
    record["mapping_digest"] = _digest(record)
    return payload, record


def load_set(path):
    package = _read(path, MAX_BYTES)
    _require(set(package) == {"question", "fields"} and _text(package["question"], 4096, False))
    fields = package["fields"]
    _require(isinstance(fields, list) and 1 <= len(fields) <= MAX_FIELDS)
    seen = set()
    for item in fields:
        _require(isinstance(item, dict) and set(item) == {"key", "png"})
        _require(_hex(item["key"], 32) and item["key"] not in seen)
        seen.add(item["key"])
        _png(item["png"])
    return package


def _validate_answers(data, keys):
    _require(isinstance(data, dict) and set(data) == {"set_digest", "reader_code", "answers", "response_digest"})
    code = data["reader_code"]
    _require(isinstance(code, str) and 1 <= len(code) <= 32 and
             all(c.isalnum() or c in "_-" for c in code), "Enter a short reader code using letters or numbers.")
    _require(isinstance(data["answers"], dict) and set(data["answers"]) == set(keys)
             and all(_text(v, 512) and v.isprintable() for v in data["answers"].values()), _ALL)
    _require(data["response_digest"] == _digest({k: v for k, v in data.items() if k != "response_digest"}),
             "The response file has changed.")


def answers(package, code, values):
    fields = package["fields"]
    _require(len(values) == len(fields), _ALL)
    data = dict(set_digest=_digest(package), reader_code=code.strip(),
                answers={field["key"]: text.strip() for field, text in zip(fields, values)})
    data["response_digest"] = _digest(data)
    _validate_answers(data, (v["key"] for v in fields))
    payload = ws.encode(data)
    _require(len(payload) <= MAX_RESPONSES)
    return payload


def receive(doc, plan, path):
    """Stage every answer and validate the resulting document before mutating it."""
    data = _read(path, MAX_RESPONSES)
    validate_sets(doc)
    record = next((r for r in doc.get("reader_sets", [])
                   if r["plan_id"] == plan["id"] and r["digest"] == data.get("set_digest")), None)
    _require(record is not None, "Select the original study and matching reader set.")
    _validate_answers(data, record["keys"])
    code = data["reader_code"]
    feature = "Reader · " + code
    region_ids = {f["region_id"] for f in record["fields"]}
    for previous in doc["results"]:
        detail = previous["details"]
        if (previous["method"] == "observation" and previous["region_id"] in region_ids and
                str(detail.get("feature", "")).casefold() == feature.casefold()):
            raise ValueError(_CODE)
    pending = []
    for key, field in zip(record["keys"], record["fields"]):
        value = data["answers"][key]
        detail = dict(feature=feature, value=value, value_source="entered", unit="", notes="",
                      point_count=0, reader_code=code, set_digest=record["digest"], field_key=key,
                      reader_set_id=record["id"], response_digest=data["response_digest"])
        pending.append(dict(id=ws.uid(), time=ws.now(), engine="reader/1", method="observation",
                            **deepcopy(field), details=detail, points=[], metrics={feature: value}))
    updated = dict(doc, results=doc["results"] + pending)
    ws.validate(updated)
    _require(len(ws.encode(updated)) <= ws.LIMIT, "Workspace too large. No responses were imported.")
    doc["results"].extend(pending)
    return len(pending)



def _save_path(parent, title, name):
    raw, _ = QFileDialog.getSaveFileName(parent, title, name, "JSON (*.json)")
    if not raw:
        return None
    path = local_path(raw)
    if not path.suffix:
        path = local_path(str(path) + ".json")
    _require(path.suffix.lower() == ".json" and not path.name.lower().endswith(".pathadin.json")
             and not path.exists(), "Choose a new JSON filename.")
    _require(not path.is_relative_to(data_root() / "models"), "Select a folder outside the model library.")
    return path


def export_set(win, plan):
    if not win.idle() or not win.confirm(WARNING):
        return
    try:
        path = _save_path(win, win.t("Export reader set"), "fields.reader.json")
        if not path:
            return
        payload, record = create_set(win.doc, plan)
        was_dirty = win.dirty
        existing = "reader_sets" in win.doc
        records = win.doc.setdefault("reader_sets", [])
        records.append(record)
        saved = False
        try:
            validate_sets(win.doc)
            win.mark()
            saved = win.save()
        finally:
            if not saved:
                records.pop()
                if not existing:
                    win.doc.pop("reader_sets", None)
                win.mark(was_dirty)
        if saved:
            win.safe_export(path, payload)
            win.page(1,plan['id'])
    except Exception as exc:
        win.warn(exc)


class Reader(QDialog):
    """The reading surface receives a package and a translator, never coordinator data."""
    def __init__(self, package, t):
        super().__init__()
        self.package, self.t = package, t
        self.index = 0
        self.values = [""] * len(package["fields"])
        self.setWindowTitle(t("Reader sets"))
        self.setWindowModality(Qt.ApplicationModal)
        screen = self.screen().availableGeometry()
        self.resize(min(1024, screen.width() - 52), min(850, screen.height() - 62))
        view = QVBoxLayout(self)
        view.setContentsMargins(23, 18, 23, 18)
        view.setSpacing(12)
        top, header = box("h", gap=12)
        header.addWidget(label(t("Reader code"), "section"))
        self.code = QLineEdit()
        self.code.setMaxLength(32)
        self.code.setFixedWidth(145)
        header.addWidget(self.code)
        header.addWidget(label(t(_CODE), "muted", True), 1)
        self.position = label("", "badge")
        header.addWidget(self.position)
        view.addWidget(top)
        from PySide6.QtWidgets import QPlainTextEdit, QSizePolicy
        question = QPlainTextEdit()
        question.setPlainText(package["question"])
        question.setFixedHeight(78)
        question.setReadOnly(True)
        question.setVisible(bool(package["question"]))
        view.addWidget(question)
        self.image = label()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.image.setStyleSheet("background: white; border: 1px solid #d5e4e0")
        view.addWidget(self.image, 1)
        view.addWidget(label(t("Response"), "section"))
        self.answer = QLineEdit()
        self.answer.setMaxLength(512)
        view.addWidget(self.answer)
        controls, row = box("h", gap=10)
        self.previous = button(t("Previous"), "back", lambda: self.go(self.index - 1), "outline")
        self.next = button(t("Next"), "right", lambda: self.go(self.index + 1), "outline")
        row.addWidget(self.previous)
        row.addWidget(self.next)
        row.addStretch()
        row.addWidget(button(t("Submit readings"), "save", self.submit, "main"))
        view.addWidget(controls)
        self.go(0)

    def fit(self):
        if hasattr(self, "pixmap"):
            self.image.setPixmap(self.pixmap.scaled(self.image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def go(self, index):
        self.values[self.index] = self.answer.text()
        self.index = index
        self.answer.setText(self.values[index])
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.values))
        self.position.setText(f"{index+1} / {len(self.values)}")
        image = _png(self.package["fields"][index]["png"])
        pixels = image.tobytes()
        frame = QImage(pixels, image.width, image.height, 3 * image.width, QImage.Format_RGB888).copy()
        self.pixmap = QPixmap.fromImage(frame)
        self.fit()

    def submit(self):
        self.values[self.index] = self.answer.text()
        try:
            for i, value in enumerate(self.values):
                if not value.strip():
                    self.go(i)
                    raise ValueError(_ALL)
            payload = answers(self.package, self.code.text(), self.values)
            dest = _save_path(self, self.t("Save responses"), "responses.json")
            if dest:
                # A new file only. Never pass the coordinator file list to this surface.
                ws.write(dest, payload, ws.empty())
                self.accept()
        except Exception as exc:
            QMessageBox.warning(self, self.t("Reader sets"), self.t(str(exc)))

    def reject(self):
        if self.answer.text() or any(self.values):
            result = QMessageBox.question(self, self.t("Reader sets"), self.t("Discard") + "?",
                                          QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if result != QMessageBox.Yes:
                return
        super().reject()


def open_set(win):
    if not win.idle():
        return
    path, _ = QFileDialog.getOpenFileName(win, win.t("Open reader set"), "", "JSON (*.json)")
    if not path:
        return
    try:
        from languages import tr
        lang = win.lang
        dialog = Reader(load_set(path), lambda key: tr(lang, key))
        was_visible = win.isVisible()
        app = QApplication.instance()
        quit_on_close = app.quitOnLastWindowClosed()
        try:
            app.setQuitOnLastWindowClosed(False)
            win.hide()
            dialog.exec()
        finally:
            if was_visible:
                win.show()
                win.activateWindow()
            app.setQuitOnLastWindowClosed(quit_on_close)
            dialog.deleteLater()
    except Exception as exc:
        win.warn(exc)


def import_readings(win, plan):
    if not win.idle():
        return
    path, _ = QFileDialog.getOpenFileName(win, win.t("Import readings"), "", "JSON (*.json)")
    if not path:
        return
    try:
        count = receive(win.doc, plan, path)
        win.mark()
        win.page(1, plan["id"])
        win.notify(win.t("Readings imported") + f"  ·  {count}")
    except Exception as exc:
        win.warn(exc)
