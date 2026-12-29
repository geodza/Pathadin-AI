"""Paginated local research summaries from immutable result records."""
from PySide6.QtCore import QBuffer,QIODevice,Qt,QMarginsF
from PySide6.QtGui import QPdfWriter,QColor,QPageSize,QPainter,QFont
from PySide6.QtWidgets import QApplication,QFileDialog
import analysis_engine as ae
from offline import local_path


def render_report(state,results,t=str):
    by_id={r['id']:r for r in results}
    selected=[by_id[r] for r in state['outputs']]
    stream=QBuffer()
    stream.open(QIODevice.WriteOnly)
    doc=QPdfWriter(stream)
    doc.setResolution(120)
    doc.setPageSize(QPageSize(QPageSize.A4))
    doc.setPageMargins(QMarginsF(16,16,16,16))
    doc.setTitle('Pathadin AI')
    painter=QPainter(doc)
    y=0
    page=0
    def line(text,px=17,bold=False,ink='#163b38'):
        nonlocal y
        font=QFont(QApplication.font())
        font.setPixelSize(px)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(QColor(ink))
        flags=Qt.AlignLeft|Qt.TextWrapAnywhere
        height=painter.boundingRect(0,0,doc.width(),10000,flags,text).height()+8
        if y+height>doc.height()-20:
            new_page()
            painter.setFont(font)
            painter.setPen(QColor(ink))
        painter.drawText(0,y,doc.width(),height,flags,text)
        y+=height
    def new_page():
        nonlocal y,page
        if page:doc.newPage()
        page+=1
        y=0
        line(f"PATHADIN AI     /     {t('Research use only').upper()}                                      {page:02d}",14,True,'#117365')
        line(state['name'],26,True)
        line(state['time']+'    ·    '+state['id'],13)
    try:
        new_page()
        p=state['protocol']
        planned=state['planned']
        if p['mode']=='workflow':
            planned*=len(p['steps'])
            for idx,step in enumerate(p['steps'],1):
                line(f"{idx}     {step['name']}    ·    {step['mode']}    ·    {step['target']}",16,True)
        else:
            line(f"{t('Target')}    {p['target']}    ·    {p['mode']}    ·    {p['scope']}",19,True)
        line(f"{t('Reported results')}    {len(selected)} / {planned}    ·    {t('Errors')}    {len(state['errors'])}")
        if p['mode']=='quality':
            line(t('Overview screening. Verify at native zoom.'),16)
        if p['mode'] in ae.OBJECT_MODES:
            line(f"{p['channel']}    ·    {t('Threshold')}    "+(str(p['threshold']) if p['mode']=='threshold' else 'Otsu'),16)
            if not selected:line(ae.area_label(p,t),16)
        for item in selected:
            if y>doc.height()-175:new_page()
            y+=13
            painter.fillRect(0,y,doc.width(),2,QColor('#92bfb5'))
            y+=12
            line('   /   '.join(filter(None,[item['case'],item['slide_name'],item['region_name']])),19,True)
            info=item['details']
            protocol=info.get('protocol',{})
            if info.get('workflow'):
                line(f"{info['workflow']['step']}    ·    {protocol['name']}",16,True)
                if protocol['mode']=='quality':
                    line(t('Overview screening. Verify at native zoom.'),16)
            line('XYWH   '+'  '.join(map(str,item['rect']))+' px    ·    '+item['id'],14)
            if info.get('manifest'):line(info['manifest']['name']+'    ·    '+info['manifest']['id'],15)
            sampling=ae.sampling_label(item,t)
            if sampling:line(sampling,16,True)
            if not sampling or ae.legacy_sampled(item):
                if protocol.get('mode') in ae.OBJECT_MODES:
                    line(ae.area_label(protocol,t),16)
                if info.get('sampled_size'):
                    line(t('Sample size')+'  '+' × '.join(map(str,info['sampled_size']))+' px',14)
            for k,v in item['metrics'].items():line(t(k)+'     '+str(v),16)
        for err in state['errors']:
            line('   /   '.join([err['slide'],err['region']]),16,True)
            line(err['message'],14)
    finally:painter.end()
    del doc
    stream.close()
    return bytes(stream.data())


def export_report(win,state):
    path,_=QFileDialog.getSaveFileName(win,win.t('Batch report'),'Pathadin-results.pdf','PDF (*.pdf)')
    if path:
        try:
            if local_path(path).suffix.lower()!='.pdf':raise ValueError('Use .pdf')
            win.safe_export(path,render_report(state,win.doc['results'],win.t))
        except Exception as exc:win.warn(exc)
