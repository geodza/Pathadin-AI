"""Model library, explicit ONNX settings and CPU training on selected local regions."""
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import Qt, QThread, QTimer, QSize
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHeaderView, QLineEdit, QProgressBar, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)
from appearance import GREEN, box, button, icon, label, pic, rule
import model_store as store

_TEXT = """
Models|Mudelid|Модели|მოდელები|Modelle|Modèles|Modelos|Modelli
Export package|Ekspordi pakett|Экспорт пакета|პაკეტის ექსპორტი|Paket exportieren|Exporter le paquet|Exportar paquete|Esporta pacchetto
Restore|Taasta|Восстановить|აღდგენა|Wiederherstellen|Restaurer|Restaurar|Ripristina
Channel order|Kanalite järjestus|Порядок каналов|არხების რიგი|Kanalfolge|Ordre des canaux|Orden de canales|Ordine dei canali
Input layout|Sisendi paigutus|Форма входа|შემავალი ფორმატი|Eingabeformat|Format d’entrée|Formato de entrada|Formato in ingresso
Output layout|Väljundi paigutus|Форма выхода|გამომავალი ფორმატი|Ausgabeformat|Format de sortie|Formato de salida|Formato in uscita
Coordinates|Koordinaadid|Координаты|კოორდინატები|Koordinaten|Coordonnées|Coordenadas|Coordinate
Input pixels|Sisendpikslid|Входные пиксели|შემავალი პიქსელები|Eingabepixel|Pixels d’entrée|Píxeles de entrada|Pixel in ingresso
Normalized|Normaliseeritud|Нормированные|ნორმალიზებული|Normiert|Normalisées|Normalizadas|Normalizzate
Normalisation|Normaliseerimine|Нормализация|ნორმალიზაცია|Normalisierung|Normalisation|Normalización|Normalizzazione
Scale|Skaala|Масштаб|მასშტაბი|Skalierung|Échelle|Escala|Scala
Mean|Keskmine|Среднее|საშუალო|Mittelwert|Moyenne|Media|Media
Standard deviation|Standardhälve|Стандартное отклонение|სტანდარტული გადახრა|Standardabweichung|Écart type|Desviación estándar|Deviazione standard
Custom|Kohandatud|Вручную|საკუთარი|Eigenes Profil|Personnalisé|Personalizado|Personalizzato
Stain|Värving|Окраска|შეღებვა|Färbung|Coloration|Tinción|Colorazione
Probabilities|Tõenäosused|Вероятности|ალბათობები|Wahrscheinlichkeiten|Probabilités|Probabilidades|Probabilità
Device|Seade|Устройство|მოწყობილობა|Gerät|Appareil|Dispositivo|Dispositivo
Session only|Ainult selleks seansiks|До перезапуска|მხოლოდ ამ სესიაში|Nur diese Sitzung|Session en cours|Solo esta sesión|Solo questa sessione
Only import models from trusted sources.|Impordi ainult usaldusväärseid mudeleid.|Импортируйте модели только из надёжных источников.|შემოიტანეთ მოდელები მხოლოდ სანდო წყაროებიდან.|Nur Modelle aus vertrauenswürdigen Quellen importieren.|Importez uniquement des modèles de sources fiables.|Importa solo modelos de fuentes fiables.|Importa modelli solo da fonti attendibili.
The package includes model data, settings and labels. Check your permission to share them.|Pakett sisaldab mudeli andmeid, sätteid ja silte. Kontrolli nende jagamise õigust.|Пакет содержит данные модели, настройки и метки. Убедитесь, что можете ими делиться.|პაკეტი შეიცავს მოდელის მონაცემებს, პარამეტრებსა და ნიშნებს. შეამოწმეთ გაზიარების უფლება.|Das Paket enthält Modelldaten, Einstellungen und Klassen. Prüfen Sie die Freigaberechte.|Le paquet contient les données du modèle, les paramètres et les classes. Vérifiez vos droits de partage.|El paquete contiene datos del modelo, ajustes y etiquetas. Comprueba los permisos para compartirlos.|Il pacchetto contiene dati del modello, impostazioni ed etichette. Verifica i permessi di condivisione.
Import model|Impordi mudel|Импорт модели|მოდელის იმპორტი|Modell importieren|Importer un modèle|Importar modelo|Importa modello
Train from regions|Õpeta piirkondade abil|Обучить на областях|სწავლება უბნებით|Mit Regionen trainieren|Entraîner sur des régions|Entrenar con regiones|Addestra con regioni
Use model|Kasuta mudelit|Выбрать модель|მოდელის გამოყენება|Modell nutzen|Utiliser ce modèle|Usar modelo|Usa modello
Verify files|Kontrolli faile|Проверить файлы|ფაილების შემოწმება|Dateien prüfen|Vérifier les fichiers|Verificar archivos|Verifica file
Files verified|Failid kontrollitud|Файлы проверены|ფაილები შემოწმებულია|Dateien geprüft|Fichiers vérifiés|Archivos verificados|File verificati
Model name|Mudeli nimi|Имя модели|მოდელის სახელი|Modellname|Nom du modèle|Nombre del modelo|Nome del modello
Format|Vorming|Формат|ფორმატი|Format|Format|Formato|Formato
Version|Versioon|Версия|ვერსია|Version|Version|Versión|Versione
Classes|Klassid|Классы|კლასები|Klassen|Classes|Clases|Classi
Class|Klass|Класс|კლასი|Klasse|Classe|Clase|Classe
Input|Sisend|Вход|შემავალი|Eingabe|Entrée|Entrada|Ingresso
Output|Väljund|Выход|გამომავალი|Ausgabe|Sortie|Salida|Uscita
Classifier|Klassifikaator|Классификатор|კლასიფიკატორი|Klassifikator|Classification|Clasificador|Classificatore
Segmentation|Segmenteerimine|Сегментация|სეგმენტაცია|Segmentierung|Segmentation|Segmentación|Segmentazione
RGB classifier|RGB klassifikaator|Классификатор RGB|RGB კლასიფიკატორი|RGB-Klassifikator|Classificateur RVB|Clasificador RGB|Classificatore RGB
Training regions|Õppepiirkonnad|Области обучения|სასწავლო უბნები|Trainingsregionen|Régions d’entraînement|Regiones de entrenamiento|Regioni di addestramento
Hide model?|Peidan mudeli?|Скрыть модель?|დაიმალოს მოდელი?|Modell ausblenden?|Masquer le modèle ?|¿Ocultar modelo?|Nascondere il modello?
Hide|Peida|Скрыть|დამალვა|Ausblenden|Masquer|Ocultar|Nascondi
No local models yet|Kohalikke mudeleid ei ole|Локальных моделей пока нет|ადგილობრივი მოდელები ჯერ არ არის|Noch keine lokalen Modelle|Aucun modèle local|Sin modelos locales|Nessun modello locale
Trusted local files only|Ainult usaldusväärsed kohalikud failid|Только проверенные локальные файлы|მხოლოდ სანდო ადგილობრივი ფაილები|Nur vertrauenswürdige lokale Dateien|Fichiers locaux de confiance uniquement|Solo archivos locales de confianza|Solo file locali attendibili
Enter class names in output order, separated by commas.|Sisesta klassid väljundi järjekorras ja eralda komadega.|Введите классы в порядке выхода через запятую.|კლასები შეიყვანეთ გამოსავლის რიგით, მძიმით გამოყოფილი.|Klassennamen in Ausgabereihenfolge durch Kommas trennen.|Entrez les classes dans l’ordre de sortie, séparées par des virgules.|Introduce las clases en orden de salida, separadas por comas.|Inserisci le classi in ordine di uscita, separate da virgole.
Label rectangular regions in at least two classes. Leave others blank.|Märgi ristkülikud vähemalt kahte klassi. Jäta teised tühjaks.|Задайте минимум два класса для прямоугольных областей. Остальные оставьте пустыми.|მართკუთხა უბნებს მიეცით მინიმუმ ორი კლასი. სხვები დატოვეთ ცარიელი.|Rechtecken mindestens zwei Klassen zuweisen. Andere Felder leer lassen.|Attribuez au moins deux classes aux rectangles. Laissez les autres vides.|Etiqueta rectángulos en dos clases como mínimo. Deja los demás vacíos.|Assegna almeno due classi ai rettangoli. Lascia vuoti gli altri.
Compares colour histograms. Test on independent regions.|Võrdleb värvihistogramme. Katseta eraldi piirkondadel.|Сравнивает гистограммы цветов. Проверьте на независимых областях.|ადარებს ფერის ჰისტოგრამებს. შეამოწმეთ დამოუკიდებელ უბნებზე.|Vergleicht Farbhistogramme. An separaten Regionen testen.|Compare les histogrammes de couleurs. Tester sur des régions indépendantes.|Compara histogramas de color. Prueba en regiones independientes.|Confronta gli istogrammi dei colori. Prova su regioni indipendenti.
Hiding keeps the local copy. Import it again to restore it.|Peitmisel säilib kohalik koopia. Taastamiseks impordi uuesti.|Локальная копия сохранится. Для восстановления импортируйте снова.|ადგილობრივი ასლი დარჩება. აღსადგენად კვლავ შემოიტანეთ.|Die lokale Kopie bleibt erhalten. Erneut importieren zum Wiederherstellen.|La copie locale est conservée. Réimportez-la pour la restaurer.|Se conserva la copia local. Vuelve a importarla para restaurar.|La copia locale viene conservata. Reimportala per ripristinarla.
"""
_I18N = {parts[0]: parts for line in _TEXT.strip().splitlines() if (parts := line.split("|"))}


def _translator(win):
    key = getattr(win, "lang", "en")
    codes = ("en", "et", "ru", "ka", "de", "fr", "es", "it")
    index = codes.index(key) if key in codes else 0
    return lambda word: _I18N[word][index] if word in _I18N else win.t(word)


def _format(fmt, t):
    return {"xyxy": "XYXY", "yolo": "YOLO", "softctm": "SoftCTM 20×",
            "classification": t("Classifier"), "segmentation": t("Segmentation"),
            store.COLOUR: t("RGB classifier")}[fmt]


class _Worker(QThread):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.value, self.error = fn, None, None

    def run(self):
        try:
            self.value = self.fn()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def _work(win, fn):
    """Keep the page responsive while validating weights or extracting features."""
    class Busy(QDialog):
        def reject(self):
            pass

    dialog = Busy(win)
    dialog.setWindowTitle("Pathadin AI")
    dialog.setWindowFlag(Qt.WindowCloseButtonHint, False)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(win.t("Running…"), "section"))
    bar = QProgressBar()
    bar.setRange(0, 0)
    layout.addWidget(bar)
    dialog.setFixedWidth(360)
    worker = _Worker(fn)
    worker.finished.connect(dialog.accept)
    QTimer.singleShot(0, worker.start)
    dialog.exec()
    worker.wait()
    dialog.deleteLater()
    if worker.error:
        win.warn(worker.error)
        return None
    return worker.value


def _dialog(win, title, content):
    dialog = QDialog(win)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(560)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 16, 22, 20)
    layout.setSpacing(12)
    layout.addWidget(label(title, "title"))
    layout.addWidget(content, 1)
    bar, actions = box("h", gap=8)
    actions.addStretch()
    actions.addWidget(button(win.t("Cancel"), None, dialog.reject))
    actions.addWidget(button(title, "tick", dialog.accept, "main"))
    layout.addWidget(bar)
    return dialog


def _configure(win, path):
    from PySide6.QtWidgets import QScrollArea
    t = _translator(win)
    body, layout = box(gap=8)
    form = QFormLayout()
    form.setVerticalSpacing(7)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.WrapLongRows)
    layout.addLayout(form)

    def options(items):
        combo = QComboBox()
        for value, display in items:
            combo.addItem(display, value)
        return combo

    name = QLineEdit(Path(path).stem[:80])
    name.setMaxLength(80)
    form.addRow(t("Model name"), name)
    version = QLineEdit("1")
    version.setMaxLength(60)
    form.addRow(t("Version"), version)
    kind = options([("xyxy", "XYXY"), ("yolo", "YOLO · 4 + C"),
                    ("objectness", "YOLO · 5 + C (objectness)"),
                    *[(fmt, _format(fmt, t)) for fmt in store.DENSE]])
    form.addRow(t("Format"), kind)
    edge = QSpinBox()
    edge.setRange(128, 2048)
    edge.setValue(512)
    form.addRow(t("Input") + "  ·  px", edge)
    mpp = QDoubleSpinBox()
    mpp.setDecimals(6)
    mpp.setRange(.01, 25)
    mpp.setValue(.5)
    form.addRow("µm/px", mpp)
    stain = QLineEdit("H&E")
    form.addRow(t("Stain"), stain)
    names = QLineEdit()
    form.addRow(t("Classes"), names)
    form.addRow("", label(t("Enter class names in output order, separated by commas."), "muted", True))
    order = options([("RGB", "RGB"), ("BGR", "BGR")])
    layouts = [("NCHW", "NCHW"), ("NHWC", "NHWC")]
    input_layout = options(layouts)
    output_layout = options(layouts)
    output = options([("logits", "Logits"), ("probabilities", t("Probabilities"))])
    coordinates = options([("pixels", t("Input pixels")), ("normalized", t("Normalized") + " [0, 1]")])
    form.addRow(t("Channel order"), order)
    form.addRow(t("Input layout"), input_layout)
    form.addRow(t("Output layout"), output_layout)
    form.addRow(t("Output"), output)
    form.addRow(t("Coordinates"), coordinates)
    preset = options([("unit", "[0, 1]"), ("raw", "[0, 255]"), ("signed", "[-1, 1]"),
                      ("imagenet", "ImageNet"), ("custom", t("Custom"))])
    form.addRow(t("Normalisation"), preset)
    scale, mean, std = QLineEdit(), QLineEdit(), QLineEdit()
    for caption, widget in (("Scale", scale), ("Mean", mean), ("Standard deviation", std)):
        form.addRow(t(caption), widget)
        widget.textEdited.connect(lambda: preset.setCurrentIndex(preset.findData("custom")))
    summary = label("", "sub", True)
    layout.addWidget(summary)
    layout.addStretch()

    def apply_preset():
        key = preset.currentData()
        if key == "custom":
            return
        scale.setText("1" if key == "raw" else str(1 / 255))
        values = {"unit": ([0] * 3, [1] * 3), "raw": ([0] * 3, [1] * 3),
                  "signed": ([.5] * 3, [.5] * 3),
                  "imagenet": ([.485, .456, .406], [.229, .224, .225])}[key]
        for edit, arr in zip((mean, std), values):
            edit.setText(", ".join(map(str, arr if order.currentData() == "RGB" else arr[::-1])))

    def update():
        fmt = kind.currentData()
        form.setRowVisible(output, fmt in store.DENSE)
        form.setRowVisible(coordinates, fmt not in store.DENSE)
        form.setRowVisible(output_layout, fmt == "segmentation")
        tail = {"xyxy": "[1, N, 6]", "yolo": "[1, 4 + C, N]", "objectness": "[1, N, 5 + C]",
                "classification": "[1, C]", "segmentation": (
                    "[1, C, H, W]" if output_layout.currentData() == "NCHW" else "[1, H, W, C]")}[fmt]
        shape = "[1, 3, H, W]" if input_layout.currentData() == "NCHW" else "[1, H, W, 3]"
        summary.setText(f"{order.currentData()} float32  {shape}  →  {tail}\n"
                        f"({order.currentData()} × {t('Scale')} − {t('Mean')}) / {t('Standard deviation')}")

    for combo in (kind, order, input_layout, output_layout):
        combo.currentIndexChanged.connect(update)
    preset.currentIndexChanged.connect(apply_preset)
    order.currentIndexChanged.connect(apply_preset)
    apply_preset()
    update()
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(body)
    dialog = _dialog(win, t("Import model"), scroll)
    dialog.resize(670, min(815, win.screen().availableGeometry().height() - 70))
    while dialog.exec():
        try:
            fmt = kind.currentData()
            spec = dict(name=name.text().strip(), version=version.text().strip(), stain=stain.text().strip(),
                        format="yolo" if fmt == "objectness" else fmt, edge=edge.value(), mpp=mpp.value(),
                        labels=[s.strip() for s in names.text().split(",")],
                        scale=float(scale.text()), mean=[float(v) for v in mean.text().split(",")],
                        std=[float(v) for v in std.text().split(",")])
            # Omit standard defaults so the existing library identity is stable.
            if order.currentData() != "RGB":
                spec["channel_order"] = order.currentData()
            if input_layout.currentData() != "NCHW":
                spec["layout"] = input_layout.currentData()
            if fmt in store.DENSE:
                spec["output"] = output.currentData()
                if fmt == "segmentation" and output_layout.currentData() != "NCHW":
                    spec["output_layout"] = output_layout.currentData()
            else:
                if coordinates.currentData() != "pixels":
                    spec["coordinates"] = coordinates.currentData()
                if fmt == "objectness":
                    spec["objectness"] = True
            store._spec(spec)
            return spec
        except ValueError as exc:
            win.warn(exc)
    return None


def _table(headers, rows):
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(46)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setShowGrid(False)
    table.setStyleSheet("QTableWidget::item {padding: 0 7px; border-bottom: 1px solid #edf2f1;}")
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            table.setItem(i, j, item)
    return table


def _training(win):
    t = _translator(win)
    regions = [(card, r) for card in win.doc["slides"] for r in card["regions"] if not r.get("polygon")]
    prompt = t("Label rectangular regions in at least two classes. Leave others blank.")
    if len(regions) < 2:
        win.warn(prompt)
        return None
    body, layout = box(gap=10)
    name = QLineEdit(t("RGB classifier"))
    name.setMaxLength(80)
    layout.addWidget(label(t("Model name"), "section"))
    layout.addWidget(name)
    layout.addWidget(label(prompt, "sub", True))
    table = _table([t("Slide"), t("Region"), t("Class")],
                   [[c["name"], r["name"], ""] for c, r in regions])
    table.setEditTriggers(QAbstractItemView.AllEditTriggers)
    for i, (card, r) in enumerate(regions):
        for col in (0, 1):
            item = table.item(i, col)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        table.item(i, 2).setText(r.get("label") or "")
    table.setCurrentCell(0, 2)
    layout.addWidget(table, 1)
    layout.addWidget(label(t("Compares colour histograms. Test on independent regions."), "muted", True))
    dialog = _dialog(win, t("Train from regions"), body)
    dialog.resize(720, 535)
    while dialog.exec():
        examples = [(c, r, table.item(i, 2).text().strip()) for i, (c, r) in enumerate(regions)
                    if table.item(i, 2).text().strip()]
        if len({s for _, _, s in examples}) < 2 or not name.text().strip():
            win.warn(prompt)
            continue
        model_name = name.text().strip()
        result = _work(win, lambda: store.train(model_name, examples))
        if result:
            return result
    return None


def build_models(win):
    """Build the native library page. Choosing a model never launches a run."""
    from ready_tab import add_tabs
    t = _translator(win)
    page, layout = box("v", (34, 24, 34, 24), 16, "sheet")

    def refresh(key):
        win.model_id = key
        win.model_tab = 1
        win.page(3)

    def attach():
        path, _ = QFileDialog.getOpenFileName(win, t("Trusted local files only"), "",
                                               "Pathadin / ONNX (*.pathadin-model.zip *.zip *.json *.onnx)")
        if not path:
            return
        if Path(path).suffix.lower() == ".zip" and not win.confirm(t("Only import models from trusted sources.")):
            return
        recipe = None
        if Path(path).suffix.lower() == ".onnx" and Path(path).name.lower() != "cell_detection_20x.onnx":
            recipe = _configure(win, path)
            if recipe is None:
                return
        row = _work(win, lambda: store.attach(path, recipe))
        if row:
            refresh(row["id"])

    def train():
        row = _training(win)
        if row:
            refresh(row["id"])

    def mask_training():
        if win.idle():
            from pixel_lab import show_training
            row=show_training(win)
            if row:
                refresh(row["id"])

    def training_options():
        entries=[(t("Train from regions"),train),("Train from masks",mask_training)]
        if win.doc.get("mask_training") or win.doc.get("learning_runs"):
            entries.append(("Training history",lambda:win.details("Training history",dict(
                segmentation=win.doc.get("mask_training",[]),classification=win.doc.get("learning_runs",[])))))
        win.menu(training_button,entries)

    def restore():
        from PySide6.QtWidgets import QInputDialog
        choices = [f"{r['name']}   ·   {r['id']}" for r in hidden]
        text, ok = QInputDialog.getItem(win, t("Restore"), t("Models"), choices, 0, False)
        if ok:
            row = _work(win, lambda: store.restore(hidden[choices.index(text)]["id"]))
            if row:
                refresh(row["id"])

    try:
        rows = store.list_models()
        hidden = store.list_models(hidden=True)
    except Exception as exc:
        win.warn(exc)
        rows, hidden = [], []
    top, header = box("h", gap=10)
    header.addWidget(label(t("Models"), "hero"))
    if hasattr(win, "review_queue"):
        header.addWidget(button(win.t("Review queue"), "study", win.review_queue, "outline"))
    header.addStretch()
    if hasattr(win,"menu"):
        training_button=button(win.t("Training"),"down",training_options,"outline")
        header.addWidget(training_button)
    else:
        header.addWidget(button(t("Train from regions"), "region", train, "outline"))
    header.addWidget(button(t("Import model"), "plus", attach, "main"))
    layout.addWidget(top)
    layout = add_tabs(win, layout, rows, hidden, _work)
    if not rows:
        layout.addStretch(1)
        tile, tile_layout = box("v", (18, 18, 18, 18), role="well")
        tile_layout.addWidget(pic("model", px=40))
        layout.addWidget(tile, 0, Qt.AlignCenter)
        layout.addWidget(label(t("No local models yet"), "title"), 0, Qt.AlignCenter)
        layout.addWidget(label("Pathadin ZIP / JSON   ·   SoftCTM 20×   ·   ONNX   ·   " +
                               t("RGB classifier"), "sub"), 0, Qt.AlignCenter)
        layout.addWidget(label(t("Trusted local files only"), "muted"), 0, Qt.AlignCenter)
        if hidden:
            layout.addWidget(button(t("Restore"), "eye", restore), 0, Qt.AlignCenter)
        layout.addStretch(2)
        layout.addWidget(button(t("Back to workspace"), "back", lambda: win.page(0)), 0, Qt.AlignLeft)
        return page

    def describe(row):
        return "YOLO · 5 + C" if row.get("objectness") else _format(row["format"], t)

    values = [[r["name"], describe(r), r["version"], len(r["labels"]),
               f"{r['edge']} px · {r['mpp']:g} µm/px" if "edge" in r else "RGB"]
              for r in rows]
    table = _table([t(k) for k in ("Model name", "Format", "Version", "Classes", "Input")], values)
    selected = getattr(win, "model_id", None)
    for i, row in enumerate(rows):
        table.item(i, 0).setIcon(icon("tick" if row["id"] == selected else "model"))
    table.setIconSize(QSize(17, 17))
    index = next((i for i, row in enumerate(rows) if row["id"] == selected), 0)
    table.setCurrentCell(index, 0)
    layout.addWidget(table, 1)
    detail, column = box("v", (15, 13, 15, 13), 7, "well")
    title = label("", "section")
    labels = label("", "sub")
    stamp = label("", "muted")
    head, controls = box("h", gap=8)
    controls.addWidget(title, 1)
    controls.addWidget(label(t("Device"), "muted"))
    device = QComboBox()
    device.addItem("CPU", "cpu")
    if store.cuda_candidate():
        device.addItem("CUDA", "cuda")
    device.setToolTip(t("Session only"))
    controls.addWidget(device)
    column.addWidget(head)
    column.addWidget(labels)
    column.addWidget(stamp)
    layout.addWidget(detail)

    def current():
        return rows[max(0, table.currentRow())]

    def render():
        row = current()
        title.setText(page.fontMetrics().elidedText(f"{row['name']}   ·   {describe(row)}",
                                                    Qt.ElideRight, max(280, win.width() - 585)))
        device.setCurrentIndex(max(0, device.findData(store.device_for(row["id"]))))
        device.setEnabled(row["format"] != store.COLOUR and device.count() > 1)
        names = "   ·   ".join(row["labels"])
        labels.setText(page.fontMetrics().elidedText(names, Qt.ElideRight, max(620, win.width() - 150)))
        labels.setToolTip(names)
        extra = (f"{t('Training regions')}  {sum(row['examples'])}" if row["format"] == store.COLOUR
                 else "   ·   ".join((row.get("channel_order", "RGB"), row.get("layout", "NCHW"),
                                      row["stain"])))
        stamp.setText(row["id"] + "     " + extra)

    def change_device():
        key, chosen = current()["id"], device.currentData()
        if chosen != store.device_for(key) and (not hasattr(win, "idle") or win.idle()):
            _work(win, lambda: store.select_device(key, chosen))
        render()

    def export():
        if not win.confirm(t("The package includes model data, settings and labels. Check your permission to share them.")):
            return
        key = current()["id"]
        path, _ = QFileDialog.getSaveFileName(win, t("Export package"), key + store.PACKAGE_SUFFIX,
                                              "Pathadin (*.pathadin-model.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip" if path.lower().endswith(".pathadin-model") else store.PACKAGE_SUFFIX
        if _work(win, lambda: store.export_package(key, path)):
            stamp.setText(t("Saved") + "   ·   " + Path(path).name)

    def verify():
        key = current()["id"]
        if _work(win, lambda: store.resolve(key)):
            render()
            stamp.setText(t("Files verified") + "   ·   " + stamp.text())
            return True
        return False

    def choose():
        if verify():
            win.model_id = current()["id"]
            win.page(0)
            if hasattr(win, "select_method"):
                win.select_method("model")

    def hide():
        row = current()
        if win.confirm(t("Hide model?") + "\n\n" + t("Hiding keeps the local copy. Import it again to restore it.")):
            try:
                store.remove(row["id"])
            except Exception as exc:
                win.warn(exc)
                return
            refresh(None if row["id"] == selected else selected)

    table.currentCellChanged.connect(render)
    table.cellActivated.connect(choose)
    device.activated.connect(change_device)
    controls.addWidget(button(t("Export package"), "export", export, "outline"))
    render()
    bottom, actions = box("h", gap=8)
    actions.addWidget(button(t("Hide"), "hidden", hide))
    if hidden:
        actions.addWidget(button(t("Restore"), "eye", restore))
    actions.addStretch()
    actions.addWidget(button(t("Details"), "info", lambda: win.details("Models", current()), "outline"))
    actions.addWidget(button(t("Verify files"), "lock", verify, "outline"))
    actions.addWidget(button(t("Use model"), "play", choose, "main"))
    layout.addWidget(bottom)
    return page
