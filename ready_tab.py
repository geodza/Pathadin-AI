"""Native offline catalogue and review controls for preconfigured detectors."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QPlainTextEdit,
                               QScrollArea, QTabWidget, QVBoxLayout)
from PySide6.QtGui import QColor, QIcon, QPixmap
from appearance import box, button, label, pic, rule
import model_store as store
import ready_models as catalog

_WORDS = """
Ready models|Valmismudelid|Готовые модели|მზა მოდელები|Fertige Modelle|Modèles prêts à l’emploi|Modelos listos|Modelli pronti
My models|Minu mudelid|Мои модели|ჩემი მოდელები|Meine Modelle|Mes modèles|Mis modelos|I miei modelli
Testis · Cell detection|Munand · Rakkude tuvastamine|Ткань яичка · Распознавание клеток|სათესლე ჯირკვალი · უჯრედების ამოცნობა|Hoden · Zellerkennung|Testicule · Détection cellulaire|Testículo · Detección celular|Testicolo · Rilevamento cellulare
Cell classes|Rakuklassid|Классы клеток|უჯრედების კლასები|Zellklassen|Classes cellulaires|Clases celulares|Classi cellulari
Spermatogonia|Spermatogoonid|Сперматогонии|სპერმატოგონიები|Spermatogonien|Spermatogonies|Espermatogonias|Spermatogoni
Primary spermatocytes|Primaarsed spermatotsüüdid|Первичные сперматоциты|პირველადი სპერმატოციტები|Primäre Spermatozyten|Spermatocytes primaires|Espermatocitos primarios|Spermatociti primari
Spermatids|Spermatiidid|Сперматиды|სპერმატიდები|Spermatiden|Spermatides|Espermátidas|Spermatidi
Spermatozoa|Spermatosoidid|Сперматозоиды|სპერმატოზოიდები|Spermatozoen|Spermatozoïdes|Espermatozoides|Spermatozoi
Sertoli cells|Sertoli rakud|Клетки Сертоли|სერტოლის უჯრედები|Sertoli-Zellen|Cellules de Sertoli|Células de Sertoli|Cellule del Sertoli
Available offline|Saadaval võrguühenduseta|Доступна офлайн|ხელმისაწვდომია ოფლაინ|Offline verfügbar|Disponible hors ligne|Disponible sin conexión|Disponibile offline
Model files required|Vajab mudelifaili|Нужны файлы модели|საჭიროა მოდელის ფაილები|Modelldateien erforderlich|Fichiers requis|Se necesitan archivos|File richiesti
Choose V9 files|Vali V9 failid|Подключить V9|აირჩიეთ V9 ფაილები|V9-Dateien wählen|Choisir les fichiers V9|Elegir archivos V9|Scegli file V9
Select model|Vali mudel|Выбрать модель|მოდელის არჩევა|Modell auswählen|Sélectionner le modèle|Elegir modelo|Seleziona modello
Model settings|Mudeli seaded|Параметры модели|მოდელის პარამეტრები|Modelleinstellungen|Réglages du modèle|Ajustes del modelo|Impostazioni modello
Input scale|Sisendi skaala|Масштаб входа|მასშტაბი|Eingangsauflösung|Résolution d’entrée|Resolución de entrada|Scala in ingresso
Field size|Vaatevälja suurus|Размер поля|ველის ზომა|Feldgröße|Taille du champ|Tamaño del campo|Dimensioni campo
Minimum score|Alampiir|Порог оценки|მინიმალური ქულა|Mindestwert|Score minimum|Puntuación mínima|Punteggio minimo
Stain|Värving|Окраска|შეღებვა|Färbung|Coloration|Tinción|Colorazione
Device|Seade|Устройство|მოწყობილობა|Gerät|Appareil|Dispositivo|Dispositivo
Select centre field|Vali keskväli|Выделить поле в центре|ცენტრალური ველის მონიშვნა|Mittelfeld wählen|Sélectionner le champ central|Elegir campo central|Seleziona campo centrale
Licence|Litsents|Лицензия|ლიცენზია|Lizenz|Licence|Licencia|Licenza
Non-commercial research only. Review cell labels manually.|Ainult mitteäriliseks uurimistööks. Kontrolli märgiseid käsitsi.|Только для некоммерческих исследований. Проверьте разметку клеток вручную.|მხოლოდ არაკომერციული კვლევისთვის. შეამოწმეთ უჯრედები ხელით.|Nur für nichtkommerzielle Forschung. Zellmarkierungen manuell prüfen.|Recherche non commerciale uniquement. Vérifiez les cellules manuellement.|Solo investigación no comercial. Revise las etiquetas manualmente.|Solo ricerca non commerciale. Verificare manualmente le etichette.
Open a calibrated H&E slide and select a region.|Ava kalibreeritud H&E preparaat ja vali piirkond.|Откройте откалиброванное стекло H&E и выделите область.|გახსენით კალიბრირებული H&E სლაიდი და მონიშნეთ უბანი.|Kalibrierten H&E-Schnitt öffnen und Region wählen.|Ouvrez une lame H&E calibrée et sélectionnez une région.|Abra un portaobjetos H&E calibrado y elija una región.|Aprire un vetrino H&E calibrato e scegliere una regione.
Only the five listed classes count towards the result.|Tulemusse arvestatakse ainult need viis klassi.|В итог входят только пять указанных классов.|შედეგში შედის მხოლოდ ეს ხუთი კლასი.|Nur die fünf aufgeführten Klassen werden gezählt.|Seules les cinq classes indiquées sont comptées.|Solo cuentan las cinco clases indicadas.|Sono conteggiate solo le cinque classi indicate.
Before filtering|Enne filtreerimist|До отбора|ფილტრამდე|Vor Filterung|Avant filtrage|Antes de filtrar|Prima del filtro
Detections|Leitud rakud|Найдено клеток|ნაპოვნი უჯრედები|Erkannte Zellen|Cellules détectées|Células detectadas|Cellule rilevate
Classes|Klassid|Классы|კლასები|Klassen|Classes|Clases|Classi
Tiles|Pildipaanid|Фрагменты|ფრაგმენტები|Kacheln|Tuiles|Mosaicos|Riquadri
"""
_TRANSLATIONS = {row[0]:row for line in _WORDS.strip().splitlines() if (row := line.split("|"))}
_CLASSES = ("Spermatogonia", "Primary spermatocytes", "Spermatids", "Spermatozoa", "Sertoli cells")


def translator(win):
    locales = ("en", "et", "ru", "ka", "de", "fr", "es", "it")
    index = locales.index(win.lang) if getattr(win, "lang", "") in locales else 0
    return lambda key: _TRANSLATIONS[key][index] if key in _TRANSLATIONS else win.t(key)


def _swatch(color):
    tile = QPixmap(12, 12)
    tile.fill(QColor(color))
    return tile


def _license(win, t):
    try:
        try:
            docs = catalog.v9_notices()
        except (OSError, ValueError):
            docs = catalog._notices(store._directory(catalog.V9_ID))
    except (OSError, ValueError) as e:
        win.warn(str(e))
        return
    dialog = QDialog(win)
    dialog.setWindowTitle("TestisAI Pyramid 9 · " + t("Licence"))
    dialog.resize(740, 530)
    layout = QVBoxLayout(dialog)
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setPlainText("\n\n".join(data.decode("utf-8-sig") for data in docs.values()))
    layout.addWidget(text)
    layout.addWidget(button(win.t("Close"), None, dialog.accept, "outline"), 0, Qt.AlignRight)
    dialog.exec()


def add_tabs(win, parent, rows, hidden, work):
    """Keep imports and training accessible even when the catalogue is selected."""
    t = translator(win)
    tabs = QTabWidget()
    tabs.setObjectName("modelTabs")
    tabs.setDocumentMode(True)
    tabs.setStyleSheet("""
        QTabWidget#modelTabs::pane {border:0; border-top:1px solid #90aaa6;}
        QTabBar::tab {padding:8px 18px; border-bottom:3px solid transparent; font-weight:600;}
        QTabBar::tab:selected {border-bottom:3px solid #20a18e;}
    """)
    scroll = QScrollArea()
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(_card(win, t, rows, hidden, work))
    tabs.addTab(scroll, t("Ready models"))
    personal, layout = box("v", (0, 15, 0, 0), 13, "sheet")
    tabs.addTab(personal, t("My models") + f"  ({len(rows)})")
    tabs.setCurrentIndex(getattr(win, "model_tab", 0))
    tabs.currentChanged.connect(lambda i: setattr(win, "model_tab", i))
    parent.addWidget(tabs, 1)
    return layout


def _card(win, t, rows, hidden, work):
    present = any(catalog.v9_profile(m) for m in rows + hidden)
    available = present or catalog.bundled()
    page, outer = box("v", (0, 14, 0, 6), 9, "sheet")
    card, layout = box("v", (22, 15, 22, 15), 11, "well")
    head, line = box("h", gap=14)
    line.addWidget(pic("model", px=34))
    title, names = box(gap=3)
    names.addWidget(label("TestisAI Pyramid 9", "hero"))
    names.addWidget(label(t("Testis · Cell detection"), "sub"))
    line.addWidget(title, 1)
    line.addWidget(label("Pyramid 9 + V2   ·   ONNX", "tag"))
    line.addWidget(label(t("Available offline" if available else "Model files required"), "badge"), 0, Qt.AlignVCenter)
    layout.addWidget(head)
    layout.addWidget(rule())
    middle, columns = box("h", gap=18)
    legend, classes = box(gap=7)
    classes.addWidget(label(t("Cell classes"), "section"))
    for name, color in zip(_CLASSES, catalog.V9_COLORS):
        row, h = box("h", gap=9)
        swatch = label()
        swatch.setPixmap(_swatch(color))
        h.addWidget(swatch)
        h.addWidget(label(t(name), "body", True), 1)
        classes.addWidget(row)
    classes.addStretch()
    columns.addWidget(legend, 5)
    params, settings = box(gap=7)
    settings.addWidget(label(t("Model settings"), "section"))
    for name, value in (("Stain", "H&E"), ("Input scale", "0.16 µm/px"),
                        ("Field size", "1280 × 1280 px  ·  204.8 µm"),
                        ("Minimum score", f"≥ {catalog.V9_SCORE:.2f}")):
        row, h = box("h", gap=8)
        h.addWidget(label(t(name), "sub", True), 1)
        h.addWidget(label(value, "value"))
        settings.addWidget(row)
    row, h = box("h", gap=8)
    h.addWidget(label(t("Device"), "sub"), 1)
    device = QComboBox()
    device.setObjectName("readyDevice")
    device.addItem("CPU", "cpu")
    if store.cuda_candidate():
        device.addItem("CUDA", "cuda")
    device.setCurrentIndex(max(0, device.findData(store.device_for(catalog.V9_ID))))
    device.setEnabled(device.count() > 1)
    h.addWidget(device)
    settings.addWidget(row)
    settings.addStretch()
    columns.addWidget(params, 6)
    layout.addWidget(middle)
    layout.addWidget(label(t("Only the five listed classes count towards the result."), "sub", True))
    layout.addWidget(rule())
    current = getattr(win, "card", None)
    region = getattr(win, "region", None)
    can_run = current and region and all(current["info"]["mpp"])
    if can_run:
        context = win.short(current["name"], 305) + "   /   " + win.short(region["name"], 218)
    elif current and not all(current["info"]["mpp"]):
        context = win.t("Review the slide calibration before measuring.")
    else:
        context = t("Open a calibrated H&E slide and select a region.")

    def use(run=False, browse=False):
        if hasattr(win, "idle") and not win.idle():
            return
        path = None
        if browse or not available:
            path, _ = QFileDialog.getOpenFileName(win, t("Choose V9 files"), "",
                                                   "TestisAI V9 (*.zip recipe.json)")
            if not path:
                return
        chosen = device.currentData()

        def activate():
            model = catalog.activate(catalog.V9_KEY, path)
            if chosen != store.device_for(model["id"]):
                store.select_device(model["id"], chosen)
            return model

        model = work(win, activate)
        if not model:
            return
        win.model_id = model["id"]
        win.page(0)
        win.select_method("model")
        if run and win.card is current and win.region is region:
            win.run_method()

    actions, h = box("h", gap=9)
    h.addWidget(label(context, "section", True), 1)
    if available:
        h.addWidget(button(t("Licence"), "info", lambda: _license(win, t)))
    if not catalog.bundled() and present:
        h.addWidget(button(t("Choose V9 files"), "plus", lambda: use(browse=True)))
    pick = button(t("Select model" if available else "Choose V9 files"), "model" if available else "plus",
                  use, "outline" if can_run and available else "main")
    pick.setProperty("action", "selectV9")
    h.addWidget(pick)
    if can_run and available:
        run = button(win.t("Run on region"), "play", lambda: use(run=True), "main")
        run.setProperty("action", "runV9")
        h.addWidget(run)
    layout.addWidget(actions)
    outer.addWidget(card)
    outer.addWidget(label(t("Non-commercial research only. Review cell labels manually."), "muted", True))
    outer.addStretch(1)
    return page


def field_button(win, layout):
    t = translator(win)
    layout.addWidget(label("H&E   ·   0.16 µm/px   ·   ≥ 0.36", "tag"))
    if not win.card or not all(win.card["info"]["mpp"]):
        return

    def choose():
        if not win.idle():
            return
        rect = catalog.center_rect(win.slide.dimensions, win.card["info"]["mpp"], win.canvas.viewpoint())
        previous = next((r for r in win.card["regions"] if r["rect"] == rect and not r.get("polygon")), None)
        if previous:
            win.choose(previous["id"])
        else:
            win.add_region(rect)
        if win.region and win.region["rect"] == rect:
            win.canvas.focus_rect(rect, .85)

    control = button(t("Select centre field"), "region", choose, "outline", "204.8 × 204.8 µm")
    control.setProperty("action", "centerV9")
    layout.addWidget(control)


def class_control(win, layout, result):
    t = translator(win)
    info = result["details"]
    stats = info["detection_filter"]
    layout.addWidget(label(t("Before filtering") + f"  {stats['candidates']}   ·   ≥ {stats['minimum_score']:.2f}", "muted", True))
    chooser = QComboBox()
    chooser.setObjectName("v9Class")
    chooser.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    chooser.addItem(win.t("All classes") + "   ·   " + str(len(result["points"])), None)
    for i, (name, key, color) in enumerate(zip(_CLASSES, catalog.V9_LABELS, catalog.V9_COLORS)):
        chooser.addItem(QIcon(_swatch(color)), t(name) + "   ·   " + str(info["counts"][key]), i)
    if win._selected_class[0] == result["id"]:
        chooser.setCurrentIndex(max(0, chooser.findData(win._selected_class[1])))

    def select(index):
        win._selected_class = result["id"], chooser.itemData(index)
        win.overlays()

    chooser.currentIndexChanged.connect(select)
    layout.addWidget(chooser)
    legend, rows = box("v", (10, 7, 10, 7), 4, "well")
    for name, count, color in class_rows(win, info):
        row, h = box("h", gap=6)
        swatch = label()
        swatch.setPixmap(_swatch(color))
        h.addWidget(swatch)
        h.addWidget(label(name, "sub", True), 1)
        h.addWidget(label(count, "value"))
        rows.addWidget(row)
    layout.addWidget(legend)


def class_rows(win, details):
    t = translator(win)
    for name, key, color in zip(_CLASSES, catalog.V9_LABELS, catalog.V9_COLORS):
        yield t(name), details["counts"][key], color
