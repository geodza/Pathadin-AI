"""Local data exploration. Source links always reference saved result snapshots."""
from PySide6.QtCore import Qt, QPointF, QRectF, QBuffer, QIODevice, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath
from PySide6.QtWidgets import (QWidget, QComboBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem,
                               QAbstractItemView, QHeaderView, QSizePolicy, QFileDialog)
import stats_tools as st
from appearance import GREEN, MUTED, box, button, label
from offline import local_path
import workspace as ws


MODES = ('Distribution', 'Correlation', 'Agreement', 'ROC', 'Kaplan–Meier', 'Compare points')
_WORDS = """
Each dot is a saved region. Click a dot to open its source.|Iga punkt on salvestatud piirkond. Klõpsa punkti, et see avada.|Каждая точка обозначает сохранённую область. Нажмите на точку, чтобы открыть её.|თითოეული წერტილი შენახული უბანია. გასახსნელად დააწკაპუნეთ წერტილზე.|Jeder Punkt ist eine gespeicherte Region. Ein Klick öffnet die Quelle.|Chaque point correspond à une région enregistrée. Cliquez pour l’ouvrir.|Cada punto es una región guardada. Pulsa para abrirla.|Ogni punto indica una regione salvata. Fai clic per aprirla.
Select two different measurements recorded on the same regions.|Vali kaks erinevat mõõtmist samades piirkondades.|Выберите два разных измерения в одних и тех же областях.|აირჩიეთ ორი განსხვავებული გაზომვა ერთსა და იმავე უბნებზე.|Zwei verschiedene Messungen in denselben Regionen auswählen.|Sélectionnez deux mesures différentes sur les mêmes régions.|Elige dos medidas distintas en las mismas regiones.|Scegli due misure diverse nelle stesse regioni.
These measurements have no common regions.|Mõõtmistel puuduvad ühised piirkonnad.|У этих измерений нет общих областей.|ამ გაზომვებს საერთო უბანი არ აქვს.|Die Messungen haben keine gemeinsamen Regionen.|Ces mesures n’ont aucune région commune.|Estas medidas no tienen regiones en común.|Le misure non hanno regioni in comune.
Save two sets of manual marks or detector points on the same region.|Salvesta kaks punktikihti samas piirkonnas.|Сохраните два слоя точек в одной области.|შეინახეთ წერტილების ორი ფენა ერთ უბანზე.|Zwei Punktebenen derselben Region speichern.|Enregistrez deux couches de points sur la même région.|Guarda dos capas de puntos de la misma región.|Salva due livelli di punti nella stessa regione.
Nearest unmatched B in A order, using level-zero pixel distance. Select a row to inspect.|Iga A jaoks lähim vaba B täislahutusega pikslites. Vali rida.|Для каждой A по порядку ищется ближайшая свободная B в пикселях исходного уровня. Выберите строку.|A-ს მიმდევრობით უახლოესი თავისუფალი B საწყის პიქსელებში. აირჩიეთ სტრიქონი.|Je A der nächste freie B-Punkt in Originalpixeln. Zeile zur Prüfung wählen.|Pour chaque A, le B libre le plus proche en pixels natifs. Sélectionnez une ligne.|Para cada A, el B libre más cercano en píxeles originales. Elige una fila.|Per ogni A, il B libero più vicino in pixel originali. Seleziona una riga.
One region per case ID.|Üks piirkond juhtumi kohta.|Одна область на случай.|თითოეული შემთხვევისთვის ერთი უბანი.|Eine Region pro Fall.|Une région par cas.|Una región por caso.|Una regione per caso.
Censored|Tsenseeritud|Цензурировано|ცენზირებული|Zensiert|Censuré|Censurado|Censurato
Distribution|Jaotus|Распределение|განაწილება|Verteilung|Distribution|Distribución|Distribuzione
Correlation|Korrelatsioon|Корреляция|კორელაცია|Korrelation|Corrélation|Correlación|Correlazione
Agreement|Kooskõla|Согласие|შეთანხმება|Übereinstimmung|Concordance|Concordancia|Concordanza
Compare points|Võrdle punkte|Сравнить точки|წერტილების შედარება|Punkte vergleichen|Comparer les points|Comparar puntos|Confronta punti
Reference|Võrdlusalus|Эталон|ეტალონი|Referenz|Référence|Referencia|Riferimento
Score|Skoor|Оценка|ქულა|Wert|Score|Puntuación|Punteggio
Event|Sündmus|Событие|მოვლენა|Ereignis|Événement|Evento|Evento
Mean|Keskmine|Среднее|საშუალო|Mittelwert|Moyenne|Media|Media
Median|Mediaan|Медиана|მედიანა|Median|Médiane|Mediana|Mediana
Matched|Sobitatud|Совпадения|დამთხვევა|Zugeordnet|Appariés|Emparejados|Abbinati
Unpaired|Paarita|Без пары|უწყვილო|Ungepaart|Sans paire|Sin pareja|Senza coppia
Image|Pilt|Изображение|სურათი|Bild|Image|Imagen|Immagine
Choose a measurement|Vali mõõtmine|Выберите измерение|აირჩიეთ გაზომვა|Messung wählen|Choisir une mesure|Elegir medición|Scegli misura
Latest per region|Viimane iga piirkonna kohta|Последнее по каждой области|ბოლო თითოეულ უბანში|Letztes je Region|Dernier par région|Último por región|Ultimo per regione
""".strip()
WORDS = {r.split('|')[0]:dict(zip(('en','et','ru','ka','de','fr','es','it'), r.split('|'))) for r in _WORDS.splitlines()}


def fmt(v):
    if v is None:
        return '—'
    return f'{v:.5g}' if isinstance(v, float) else str(v)


class Plot(QWidget):
    jump = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 225)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.hits = []
        self.empty('')

    def empty(self, message):
        self.message, self.lines, self.dots = message, [], []
        self.picture = self.overlay = self.matrix = None
        self.legend = self.title = self.axis_x = self.axis_y = ''
        self.hits.clear()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.hits:
            dist, idx = min(((event.position()-pt).manhattanLength(), idx) for pt, idx in self.hits)
            if dist < 14:
                self.jump.emit(idx)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor('white'))
            p.setPen(QColor(MUTED))
            self.hits.clear()
            if self.message:
                p.drawText(self.rect().adjusted(20, 15, -20, -15), Qt.AlignCenter|Qt.TextWordWrap, self.message)
                return
            w, h = self.width(), self.height()
            fm = p.fontMetrics()
            p.drawText(0, 0, w, 26, Qt.AlignCenter, fm.elidedText(self.title, Qt.ElideRight, w-10))
            if self.overlay is not None:
                self.paint_overlay(p)
                return
            inner = QRectF(75, 38, w-100, h-97)
            if self.matrix is not None:
                categories, counts = self.matrix
                n = len(categories)
                cw, ch = inner.width()/n, inner.height()/n
                for i, a in enumerate(categories):
                    txt = fmt(a)
                    p.setPen(QColor(MUTED))
                    p.drawText(QRectF(0, inner.y()+i*ch, 69, ch), Qt.AlignRight|Qt.AlignVCenter,
                               fm.elidedText(txt, Qt.ElideRight, 65))
                    p.drawText(QRectF(inner.x()+i*cw, inner.bottom(), cw, 25), Qt.AlignCenter,
                               fm.elidedText(txt, Qt.ElideRight, int(cw)-3))
                    for j, b in enumerate(categories):
                        box_ = QRectF(inner.x()+j*cw, inner.y()+i*ch, cw-2, ch-2)
                        count = counts.get((a,b),0)
                        p.fillRect(box_, QColor(('#cff0e0' if a==b else '#ffe3d9') if count else '#f1f5f4'))
                        p.drawText(box_, Qt.AlignCenter, str(count))
                p.drawText(0, h-27, w, 24, Qt.AlignCenter, 'A ↓     B →')
                return
            xmin, xmax, ymin, ymax = self.limits

            def point(x, y):
                return QPointF(inner.x()+inner.width()*(x-xmin)/(xmax-xmin),
                               inner.bottom()-inner.height()*(y-ymin)/(ymax-ymin))

            for tick in range(5):
                x = xmin + (xmax-xmin)*tick/4
                y = ymin + (ymax-ymin)*tick/4
                p.setPen(QColor('#e8efed'))
                p.drawLine(point(xmin,y), point(xmax,y))
                p.drawLine(point(x,ymin), point(x,ymax))
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(0, point(x,y).y()-11, 66, 22), Qt.AlignRight|Qt.AlignVCenter, fmt(y))
                p.drawText(QRectF(min(point(x,y).x()-35,w-70), inner.bottom()+3, 70, 22), Qt.AlignCenter, fmt(x))
            p.drawText(0,h-27,w,23, Qt.AlignCenter, fm.elidedText(self.axis_x, Qt.ElideRight, w-10))
            for line, color, width in self.lines:
                path = QPainterPath(point(*line[0]))
                for xy in line[1:]:
                    path.lineTo(point(*xy))
                p.setPen(QPen(QColor(color),width))
                p.drawPath(path)
            p.setBrush(QColor('#158875'))
            p.setPen(QPen(QColor('#ffffff'),1))
            for x, y, i in self.dots:
                pos = point(x,y)
                p.drawEllipse(pos,4.7,4.7)
                self.hits.append((pos,i))
        finally:
            p.end()

    def paint_overlay(self, p):
        a,b,matched = self.overlay
        left,top,w,h = a['rect']
        scale = min((self.width()-24)/w, (self.height()-77)/h)
        frame = QRectF((self.width()-w*scale)/2, 33+(self.height()-77-h*scale)/2, w*scale, h*scale)
        p.fillRect(frame, QColor('#eff5f3'))
        if self.picture is not None:
            p.setOpacity(.67)
            p.drawImage(frame, self.picture)
            p.setOpacity(1.)
        both_a = {i for i,j,d in matched}
        both_b = {j for i,j,d in matched}
        p.setPen(QPen(QColor('white'),.9))
        # Draw unmatched points last so disagreements remain visible in dense fields.
        for points, indices, keep, color, radius in [
                (a['points'],both_a,True,GREEN,2.4), (a['points'],both_a,False,'#3f56d8',4),
                (b['points'],both_b,False,'#e55235',4)]:
            p.setBrush(QColor(color))
            for i,(x,y) in enumerate(points):
                if (i in indices) == keep:
                    p.drawEllipse(QPointF(frame.x()+(x-left)*scale,frame.y()+(y-top)*scale),radius,radius)
        for i,(text,color) in enumerate(zip(self.legend,(GREEN,'#3f56d8','#e55235'))):
            p.setPen(QColor(color))
            p.drawText(QRectF(i*self.width()/3,self.height()-33,self.width()/3,25),Qt.AlignCenter,text)


def limits(values):
    lo, hi = min(values), max(values)
    pad = (hi-lo)*.08 or max(abs(lo)*.08, .5)
    return lo-pad, hi+pad


class Results:
    def __init__(self, win):
        self.win = win
        t = self.t
        self.values = {}
        self.page, root = box('v', (28,21,28,21), 15, 'sheet')
        heading, top = box('h',gap=10)
        root.addWidget(heading)
        top.addWidget(label(t('Results'),'hero'))
        self.badge = label('', 'badge')
        top.addWidget(self.badge,0,Qt.AlignVCenter)
        self.scope = QComboBox()
        self.scope.addItem(t('All cases'))
        self.scope.setMaximumWidth(228)
        for plan in win.doc.get('studies',[]):
            self.scope.addItem(plan['name'])
        self.scope.setVisible(self.scope.count()>1)
        top.addWidget(self.scope)
        top.addStretch()
        top.addWidget(button('','back',lambda:win.page(0),'tiny',t('Back to workspace')))
        if hasattr(win,'research_menu'):
            lab=button(t('Tools'),'tools',lambda:win.research_menu(lab),'outline')
            top.addWidget(lab)
        self.more = button(t('Details'),'info',self.details,'outline')
        self.csv = button('CSV','export',lambda:self.save('csv'),'outline')
        self.png = button('PNG','image',lambda:self.save('png'),'main')
        for action in (self.more,self.csv,self.png):
            top.addWidget(action)

        toolbar, options = box('h',(12,12,12,12),11,'well')
        root.addWidget(toolbar)
        self.mode,self.a,self.b = QComboBox(),QComboBox(),QComboBox()
        self.mode.addItems([t(mode) for mode in MODES])
        self.alabel,self.blabel = label('A','tag'),label('B','tag')
        self.limit = QDoubleSpinBox()
        self.limit.setKeyboardTracking(False)
        self.limit.setDecimals(4)
        self.limit.setFixedWidth(140)
        for widget,weight in [(self.mode,2),(self.alabel,0),(self.a,3),(self.blabel,0),(self.b,3),(self.limit,0)]:
            if weight:
                widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            options.addWidget(widget,weight)
        note, status = box('h',gap=12)
        root.addWidget(note)
        self.summary = label('', 'value',True)
        status.addWidget(self.summary,1)
        self.report = label('', 'sub')
        status.addWidget(self.report)

        body, split = box('h',gap=24)
        root.addWidget(body,1)
        self.plot = Plot()
        split.addWidget(self.plot,3)
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setStyleSheet('QTableWidget::item {padding: 0 6px; border-bottom: 1px solid #edf2f1;}')
        split.addWidget(self.table,2)
        footer, bar = box('h',gap=10)
        root.addWidget(footer)
        self.hint=label('', 'sub',True)
        bar.addWidget(self.hint,1)
        self.image=button(t('Image'),'image',self.background,'outline')
        self.image.setCheckable(True)
        self.open_a=button(t('Open region'),'region',lambda:self.navigate(0),'main')
        self.open_b=button(t('Open')+' B','region',lambda:self.navigate(2),'outline')
        for action in (self.image,self.open_b,self.open_a):
            bar.addWidget(action)
        self.plot.jump.connect(lambda i:self.win.goto(self.rows[i][0]))
        self.table.cellActivated.connect(lambda i,j:self.win.goto(self.rows[i][2 if j==3 else 0]))
        self.table.currentCellChanged.connect(self.current)
        self.a.currentIndexChanged.connect(self.refresh)
        self.b.currentIndexChanged.connect(self.refresh)
        self.limit.valueChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.configure)
        self.scope.currentIndexChanged.connect(self.configure)
        self.configure()

    def t(self, word):
        return WORDS.get(word,{}).get(getattr(self.win,'lang','en'),self.win.t(word))

    def title(self,col):
        name = self.t(col.name) if col.method!='observation' else col.name
        src = self.t(col.source) if col.method in ('geometry','stain') else col.source
        if col.version and col.version!='slide-metadata/1' and col.method in ('model','analysis','observation'):
            src += ' · '+col.version[:8]
        return (src+' · ' if src != name else '') + name + (f' ({col.unit})' if col.unit and col.kind!='points' else '')

    def configure(self):
        t = self.t
        self.k = k = self.mode.currentIndex()
        records=self.win.doc['results']
        self.plan=None
        if self.scope.currentIndex()>0:
            self.plan=self.win.doc['studies'][self.scope.currentIndex()-1]
            keys={st.field(f) for f in self.plan['fields']}
            records=[r for r in records if st.field(r) in keys]
        self.badge.setText(str(len(records)))
        self.metadata_warning=''
        if self.win.doc.get('metadata_fields') and k!=5:
            from metadata import result_rows
            try:
                extra=list(result_rows(self.win.doc,survival=k==4,
                                       fields=self.plan['fields'] if self.plan else None))
                records=records+extra
            except ValueError as exc:
                self.metadata_warning=str(exc)
        self.values=st.columns(records,categorical=k==2)
        self.alabel.setText(t('Reference') if k==3 else t('Time') if k==4 else 'A')
        self.blabel.setText(t('Score') if k==3 else t('Event') if k==4 else 'B')
        for widget in (self.b,self.blabel,self.open_b):
            widget.setVisible(k!=0)
        self.image.setVisible(k==5)
        self.limit.setVisible(k in (3,5))
        self.limit.blockSignals(True)
        self.limit.setRange(.01 if k==5 else -1e9,1e4 if k==5 else 1e9)
        self.limit.setPrefix('B ≥ ' if k==3 else '≤ ')
        self.limit.setSuffix(' px' if k==5 else '')
        self.limit.setValue(8 if k==5 else .5)
        self.limit.blockSignals(False)
        for choice in (self.a,self.b):
            choice.blockSignals(True)
            choice.clear()
            choice.setPlaceholderText(t('Choose a measurement'))
            for col in self.values:
                if col.kind == ('points' if k==5 else 'number') or (k==2 and col.kind=='category'):
                    choice.addItem(self.title(col),col)
            choice.setCurrentIndex(-1 if k in (3,4) else int(choice==self.b))
            choice.blockSignals(False)
        self.refresh()

    def refresh(self):
        k, t, plot = self.k, self.t, self.plot
        self.x, self.y = x,y = self.a.currentData(), self.b.currentData() if k else None
        for combo in (self.a,self.b):
            combo.setToolTip(combo.currentText())
        self.hint.setText([
            t('Each dot is a saved region. Click a dot to open its source.'),
            'X = A    ·    Y = B    ·    Pearson r    ·    '+t('Double-click a result to return to the region.'),
            'A ↓   B →    ·    Cohen κ    ·    '+t('Double-click a result to return to the region.'),
            'A = 0 / 1    ·    B ≥ '+fmt(self.limit.value())+'    ·    X = FPR    ·    Y = TPR',
            'A ≥ 0    ·    B = 1 '+t('Event')+', 0 '+t('Censored')+'    ·    '+t('One region per case ID.'),
            t('Nearest unmatched B in A order, using level-zero pixel distance. Select a row to inspect.'),
        ][k])
        if self.metadata_warning:
            self.hint.setText(self.metadata_warning)
        elif k!=4 and any(col and col.version=='slide-metadata/1' for col in (x,y)):
            self.hint.setText(t('Slide metadata repeats for each region.'))
        self.rows, self.matches, self.stats = [], [], {}
        self.summary.setText('')
        self.report.setText(t('Latest per region'))
        self.image.setChecked(False)
        plot.empty('')
        self.table.blockSignals(True)
        self.table.clear()
        self.table.setRowCount(0)
        self.table.blockSignals(False)
        self.enable(False)
        if not self.values:
            plot.empty(t('Results appear here after you run a method.'))
            return
        if not x or k and (not y or x==y):
            plot.empty(t('Save two sets of manual marks or detector points on the same region.' if k==5 else
                       'Select two different measurements recorded on the same regions.'))
            return
        self.rows=st.pair(self.values[x],self.values[y] if y else None)
        self.missing = len(set(self.values[x]) ^ set(self.values[y])) if y else 0
        self.report.setText(t('Latest per region')+('    ·    '+t('Unpaired')+' '+str(self.missing) if k else ''))
        if not self.rows:
            plot.empty(t('These measurements have no common regions.'))
            return
        table = self.table
        headers = [t('Slide'),t('Region'),'A'] + (['B'] if k else [])
        table.blockSignals(True)
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(self.rows))
        for i,(r,a,s,b) in enumerate(self.rows):
            for j,value in enumerate([r['slide_name'],r['region_name'],fmt(a),fmt(b)][:len(headers)]):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if j>=2 and k==2 and a!=b:
                    item.setForeground(QColor('#b24d32'))
                table.setItem(i,j,item)
        table.setCurrentCell(0,0)
        table.blockSignals(False)
        self.open_a.setText(' '+ (t('Open')+' A' if k else t('Open region')))
        self.open_a.setEnabled(True)
        self.open_b.setEnabled(True)
        av = [r[1] for r in self.rows]
        bv = [r[3] for r in self.rows]
        n = len(av)
        plot.title = self.title(x)
        try:
            if k==0:
                self.stats=st.describe(av)
                self.summary.setText(f"n = {n}     ·     {t('Mean')}  {fmt(self.stats['mean'])}     ·     "
                                     f"{t('Median')}  {fmt(self.stats['median'])}     ·     {fmt(min(av))} – {fmt(max(av))}")
                # Empirical cumulative distribution, showing ties at their last rank.
                ranked = sorted(range(n),key=lambda i:av[i])
                ranks = {av[i]:(j+1)*100/n for j,i in enumerate(ranked)}
                plot.dots = [(av[i],ranks[av[i]],i) for i in ranked]
                plot.limits = (*limits(av),0,100)
                plot.axis_x = 'X · '+self.title(x)+'     |     Y · ≤ X (%)'
            elif k==1:
                self.stats=dict(n=n,pearson=st.pearson(av,bv))
                self.summary.setText(f"n = {n}     ·     Pearson r = {fmt(self.stats['pearson'])}")
                plot.title='Y · '+self.title(y)
                plot.axis_x='X · '+self.title(x)
                plot.dots = [(a,b,i) for i,(a,b) in enumerate(zip(av,bv))]
                plot.limits = (*limits(av),*limits(bv))
            elif k==2:
                if x.unit!=y.unit:
                    raise ValueError('Choose measurements with the same units.')
                categories=sorted(set(av+bv),key=str)
                if len(categories)>8:
                    raise ValueError('Choose categorical data with up to 8 labels. For numeric data use correlation.')
                self.stats = st.agreement(av,bv)
                self.summary.setText(f"n = {n}     ·     {t('Agreement')}  {self.stats['agreement']:.1%}     ·     "
                                     f"κ = {fmt(self.stats['kappa'])}")
                plot.title='A · '+self.title(x)+'    /    B · '+self.title(y)
                plot.matrix=categories,{(r['a'],r['b']):r['n'] for r in self.stats['confusion']}
            elif k==3:
                self.stats, curve = st.roc(av,bv,self.limit.value())
                self.summary.setText(f"n = {n}     ·     AUC = {fmt(self.stats['auc'])}     ·     "+
                                     '    '.join(f"{key} {self.stats[key]}" for key in ('TP','FP','TN','FN')))
                plot.title='ROC · '+self.title(x)+'   /   '+self.title(y)
                plot.axis_x='FPR     ·     AUC = '+fmt(self.stats['auc'])
                plot.lines=[([(0,0),(1,1)],'#bed4cf',1.2),(curve,GREEN,2.7)]
                plot.limits=0,1,0,1
                self.stats['roc']=curve
            elif k==4:
                self.stats=st.survival(self.rows)
                self.summary.setText(f"n = {n}     ·     {t('Event')}  {fmt(self.stats['events'])}     ·     "
                                     f"{t('Median')}  {fmt(self.stats['median'])}")
                plot.title='S(t)    ·    Kaplan–Meier'
                plot.axis_x=self.title(x)
                curve = [(0.,1.)]
                for r in self.stats['table']:
                    curve.extend([(r['time'],curve[-1][1]),(r['time'],r['survival'])])
                plot.lines=[(curve,GREEN,2.5)]
                plot.limits=0,max(av) or 1,0,1
            else:
                self.map_points()
                return
            if plot.matrix is None and not all(abs(v) < 1e100 for v in plot.limits):
                raise ValueError('Measurement exceeds plotting range.')
            self.enable(True)
            plot.update()
        except (ValueError, ArithmeticError) as exc:
            self.summary.setText('')
            plot.empty(str(exc))

    def enable(self, allowed):
        for widget in (self.csv,self.png,self.more,self.open_a,self.open_b,self.image):
            widget.setEnabled(allowed)

    def current(self,row,*_):
        if self.k==5 and row>=0:
            self.image.setChecked(False)
            self.map_points()

    def map_points(self):
        i = self.table.currentRow()
        self.plot.empty('')
        a,na,b,nb=self.rows[i]
        try:
            self.matches = st.point_matches(a['points'], b['points'], self.limit.value())
        except ValueError as exc:
            self.enable(False)
            self.summary.setText('')
            self.plot.empty(str(exc))
            return
        count=len(self.matches)
        self.stats=dict(matched=count, A_only=na-count, B_only=nb-count,
                        tolerance_px=self.limit.value(), matching='greedy A order, nearest available B, class agnostic',
                        mean_distance_px=sum(d for _,_,d in self.matches)/count if count else None,
                        precision=count/nb if nb else None, recall=count/na if na else None,
                        f1=2*count/(na+nb) if na+nb else None)
        self.summary.setText(f"A = {na}     ·     B = {nb}     ·     {self.t('Matched')}  {count}"
                             f"     ·     F1 = {fmt(self.stats['f1'])}")
        self.plot.title = a['slide_name']+'    /    '+a['region_name']+'    ·    '+fmt(self.limit.value())+' px'
        self.plot.overlay=a,b,self.matches
        self.plot.legend=[f"{self.t('Matched')}  {count}",f"A − B    {na-count}",f"B − A    {nb-count}"]
        self.enable(True)
        self.plot.update()

    def navigate(self,side):
        if self.table.currentRow()>=0:
            self.win.goto(self.rows[self.table.currentRow()][side])

    def background(self):
        self.plot.picture = None
        if self.image.isChecked():
            slide = None
            try:
                from slide_canvas import _qimage, _read
                a = self.rows[self.table.currentRow()][0]
                card = ws.by_id(self.win.doc['slides'],a['slide_id'])
                slide = ws.open_registered(card)
                x,y,w,h=a['rect']
                ratio=min(1.,1400/max(w,h))
                size=max(1,round(w*ratio)),max(1,round(h*ratio))
                self.plot.picture = _qimage(_read(slide,(x,y,w,h),size))
                ws.check_source(card)
            except Exception as exc:
                self.plot.picture = None
                self.image.setChecked(False)
                self.win.warn(exc)
            finally:
                ws.release(slide)
        self.plot.update()

    def details(self):
        data = dict(mode=MODES[self.k], draft_id=self.plan['id'] if self.plan else None,
                    A=vars(self.x), B=vars(self.y) if self.y else None,
                    unit='latest result per exact region and measurement', unpaired=self.missing, statistics=self.stats)
        if self.k==5:
            a,_,b,_=self.rows[self.table.currentRow()]
            data.update(region=a['region_name'], result_a=a['id'], result_b=b['id'])
        self.win.details('Details',data)

    def csv_data(self):
        def meta(a,b):
            return [MODES[self.k],self.plan['id'] if self.plan else '',a['slide_id'],a['region_id'],a['case'],a['id'],self.title(self.x),
                    b['id'] if b else '',self.title(self.y) if b else '']
        headers=['mode','draft_id','slide_id','region_id','case','result_A','measurement_A','result_B','measurement_B']
        if self.k==5:
            a,_,b,_=self.rows[self.table.currentRow()]
            pa,pb=a['points'],b['points']
            match={i:(j,d) for i,j,d in self.matches}
            taken={j for _,j,_ in self.matches}
            prefix=meta(a,b)+[self.limit.value()]
            headers+=['tolerance_px','A_index','A_x_px','A_y_px','B_index','B_x_px','B_y_px','distance_px']
            rows=[]
            for i,coords in enumerate(pa):
                j,d=match.get(i,(None,None))
                rows.append(prefix+[i,*coords,j,*(pb[j] if j is not None else (None,None)),d])
            for j,coords in enumerate(pb):
                if j not in taken:
                    rows.append(prefix+[None,None,None,j,*coords,None])
        else:
            headers+=['A','B']
            if self.k==3:
                headers+=['threshold','B_positive']
            rows=[meta(a,b)+[na,nb]+([self.limit.value(),int(nb>=self.limit.value())] if self.k==3 else [])
                  for a,na,b,nb in self.rows]
        return st.csv_bytes(headers,rows)

    def save(self,kind):
        name,_=QFileDialog.getSaveFileName(self.win,self.t('Export'),'results.'+kind,
                                            f'{kind.upper()} (*.{kind})')
        if not name:
            return
        try:
            path=local_path(name)
            if path.suffix.lower()!='.'+kind:
                raise ValueError('Choose a file ending in .'+kind)
            if self.win.path and path==local_path(self.win.path):
                raise ValueError('Choose a different file to protect the workspace.')
            if kind=='csv':
                data=self.csv_data()
            else:
                buf=QBuffer()
                buf.open(QIODevice.WriteOnly)
                if not self.plot.grab().save(buf,'PNG'):
                    raise ValueError('PNG export failed.')
                data=bytes(buf.data())
            ws.write(path,data,self.win.doc)
        except Exception as exc:
            self.win.warn(exc)


def build_results(win):
    view=Results(win)
    # Keep the plain Python controller alive for as long as Qt owns the page.
    view.page.controller=view
    return view.page
