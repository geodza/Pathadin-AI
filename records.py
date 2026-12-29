"""Native study drafts and saved measurements, built from workspace snapshots."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QListWidget, QListWidgetItem, QPlainTextEdit,
    QSizePolicy, QTableWidget, QTableWidgetItem,
)

from actions import METHODS, local_time
import analysis_engine as ae
from appearance import GREEN, MUTED, box, button, icon, label, pic, rule
from workspace import size_labels


def build_records(win, index, plan_id=None):
    """Build a fresh page. The main window owns file access and navigation."""
    t = win.t
    studies = index == 1
    entries = win.doc['studies' if studies else 'results']
    page, layout = box('v', (36, 27, 36, 23), 18, 'sheet')

    def timestamp(entry):
        try:
            return local_time(entry)
        except (ValueError, OverflowError, OSError):
            return '—'

    def back():
        win.page(0)

    heading, top = box('h', gap=12)
    top.addWidget(label(t('Study drafts' if studies else 'Run history'), 'hero'))
    top.addWidget(label(len(entries), 'badge'), 0, Qt.AlignVCenter)
    if not studies and win.job is not None:
        top.addWidget(label(t('Running…'), 'signal'))
    top.addStretch()
    if studies:
        from readers import open_set
        top.addWidget(button(t('Open reader set'),'file',lambda:open_set(win),'outline'))
    if entries:
        top.addWidget(button(t('Back to workspace'), 'back', back))
        if not studies:
            top.addWidget(button(t('Export results'), 'export', lambda: win.export('results'), 'main'))
    layout.addWidget(heading)
    layout.addWidget(rule())

    if not entries:
        layout.addStretch(2)
        disc, center = box('v', (16, 16, 16, 16), role='well')
        center.addWidget(pic('study' if studies else 'activity', px=35))
        layout.addWidget(disc, 0, Qt.AlignCenter)
        layout.addWidget(label(t('No study drafts yet' if studies else 'No results yet'), 'title'),
                         0, Qt.AlignCenter)
        hint = 'Add regions from the workspace to plan a study.' if studies else (
            'Results appear here after you run a method.')
        layout.addWidget(label(t(hint), 'sub', True), 0, Qt.AlignCenter)
        layout.addWidget(button(t('Back to workspace'), 'back', back, 'outline'), 0, Qt.AlignCenter)
        layout.addStretch(3)
        return page

    def records_table(items, columns):
        table = QTableWidget(len(items), len(columns))
        table.setHorizontalHeaderLabels([t(c) for c in columns])
        table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(53)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.setShowGrid(False)
        table.setIconSize(QSize(17, 17))
        table.setStyleSheet('QTableWidget::item {padding: 0 7px; border-bottom: 1px solid #edf2f1;}')
        for i, record in enumerate(items):
            warning = ''
            if studies:
                sizes = size_labels(record, record)
                values = (record['slide_name'], record['case'] or '—', record['region_name'],
                          f"{sizes['Width']} × {sizes['Height']}", sizes['Area'])
            else:
                method = record['method']
                metrics = record['metrics']
                if method == 'geometry':
                    summary = metrics.get('Area', '—')
                elif method == 'stain':
                    summary = f"{metrics.get('Positive share', '—')}  ·  DAB+"
                elif method == 'observation':
                    summary = '  ·  '.join(f'{k}  {v}' for k,v in metrics.items())
                elif method=='analysis':
                    summary = next((f'{t(k)}  {v}' for k,v in metrics.items()),'—')
                    if ae.legacy_sampled(record):
                        summary += '\n' + t('Recheck count')
                        warning = ae.sampling_label(record, t)
                elif 'Prediction' in metrics or 'Pixels' in metrics:
                    summary = metrics.get('Prediction',str(metrics.get('Pixels'))+' px')
                else:
                    summary = f"{metrics.get('Detections', '—')}  {t('Detections')}"
                method_name = t(METHODS[method][0])
                if method=='analysis':
                    method_name=record['details']['protocol']['name']
                if method=='model':
                    method_name=record['details']['manifest']['name']
                values = (timestamp(record), record['slide_name'], record['region_name'],
                          method_name, summary)
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(str(value))
                if columns[col] == 'Method':
                    cell.setIcon(icon(record['method']))
                if columns[col] == 'Time':
                    cell.setForeground(QColor(MUTED))
                if col == len(values)-1:
                    if warning:
                        cell.setToolTip(warning)
                    cell.setForeground(QColor(GREEN))
                    font = cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                table.setItem(i, col, cell)
        table.setCurrentCell(0, 0)
        table.cellActivated.connect(lambda row, col: win.goto(items[row]))
        return table

    def controls(table, items, plan=None):
        actions, bar = box('h', gap=10)

        def selected():
            return items[table.currentRow()]

        def remove_field():
            if len(items) > 1 and win.confirm('Remove region?'):
                items.pop(table.currentRow())
                win.mark()
                win.page(1, plan['id'])

        if plan is not None:
            if len(items) > 1:
                bar.addWidget(button(t('Remove'), None, remove_field))
        else:
            bar.addWidget(label(t('Double-click a result to return to the region.'), 'sub', True), 1)
        bar.addStretch()
        bar.addWidget(button(t('Details'), 'info', lambda: win.details('Details', selected()), 'outline'))
        bar.addWidget(button(t('Open region'), 'region', lambda: win.goto(selected()), 'main'))
        return actions

    if not studies:
        results = list(reversed(entries))
        table = records_table(results, ('Time', 'Slide', 'Region', 'Method', 'Result'))
        layout.addWidget(table, 1)
        layout.addWidget(controls(table, results))
        return page

    row, body = box('h', gap=26)
    layout.addWidget(row, 1)
    selector = QListWidget()
    selector.setFixedWidth(245)
    selector.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    selector.setTextElideMode(Qt.ElideRight)
    selector.setIconSize(QSize(19, 19))
    selector.setStyleSheet('QListWidget::item {padding: 10px 8px;}')
    plans = list(reversed(entries))
    active = next((i for i, p in enumerate(plans) if p['id'] == plan_id), 0)
    for p in plans:
        item = QListWidgetItem(icon('study'), p['name'])
        item.setToolTip(p['name'] + '\n' + timestamp(p))
        selector.addItem(item)
    selector.setCurrentRow(active)
    selector.scrollToItem(selector.currentItem())
    selector.currentRowChanged.connect(lambda i: win.page(1, plans[i]['id']) if i >= 0 else None)
    body.addWidget(selector)
    content, panel = box('v', gap=13)
    body.addWidget(content, 1)
    plan = plans[active]
    fields = plan['fields']

    def delete_plan():
        name = plan['name'].replace('<', '‹').replace('>', '›')
        if win.confirm(f"{t('Delete')}?\n\n{t('Study')}  ·  {name}"):
            entries.remove(plan)
            win.mark()
            win.page(1)

    title, bar = box('h', gap=10)
    caption = label(plan['name'], 'title')
    caption.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    caption.setToolTip(plan['name'])
    bar.addWidget(caption, 1)
    if not any(record['plan_id']==plan['id'] for record in win.doc.get('reader_sets',[])):
        bar.addWidget(button(t('Delete'), None, delete_plan, tip=t('Study') + ' · ' + t('Delete')))
    bar.addWidget(button(t('Export draft'), 'export', lambda: win.export('study', plan), 'outline'))
    panel.addWidget(title)
    from readers import export_set,import_readings
    reads,bar=box('h',gap=8)
    bar.addWidget(button(t('Export reader set'),'export',lambda:export_set(win,plan),'outline'))
    bar.addWidget(button(t('Import readings'),'upload',lambda:import_readings(win,plan),'outline'))
    bar.addStretch()
    panel.addWidget(reads)
    count=sum(record['plan_id']==plan['id'] for record in win.doc.get('reader_sets',[]))
    panel.addWidget(label(timestamp(plan) + '    ·    ' + t('Reader sets')+'   '+str(count), 'sub', True))
    if plan['question']:
        question = QPlainTextEdit()
        question.setPlainText(plan['question'])
        question.setAccessibleName(t('Research question'))
        question.setReadOnly(True)
        question.setStyleSheet('background:#f3f8f6; border:none; padding:7px; color:#21534a;')
        question.setFixedHeight(73)
        panel.addWidget(question)
    panel.addWidget(label(f"{t('Regions')}   ·   {len(fields)}", 'section'))
    table = records_table(fields, ('Slide', 'Case', 'Region', 'Dimensions', 'Area'))
    panel.addWidget(table, 1)
    panel.addWidget(controls(table, fields, plan))
    return page
