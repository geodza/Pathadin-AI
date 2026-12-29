"""Native shell, recovery, library, offline settings and local evidence exports."""
from pathlib import Path
import os,json,io
from datetime import datetime
from PySide6.QtCore import Qt,QTimer,QBuffer,QIODevice,QMarginsF
from PySide6.QtGui import QImage,QPdfWriter,QColor,QPageSize,QPainter,QFont,QIcon,QPixmap
from PySide6.QtWidgets import (QApplication,QComboBox,QTableWidget,QTableWidgetItem,
    QHeaderView,QAbstractItemView,QFileDialog,QDialog,QVBoxLayout,QCheckBox,QInputDialog,QLineEdit,QSlider)
from offline import data_root,local_path,status
import workspace as ws
from appearance import box,button,label,rule,pic,icon,STYLE,PALE


def library(win):
    t=win.t
    page,layout=box('v',(32,22,32,20),14)
    head,h=box('h',gap=10)
    h.addWidget(label(t('Library'),'hero'))
    h.addWidget(label(str(len(win.doc['slides'])),'badge'))
    h.addStretch()
    h.addWidget(button(t('Open workspace…'),'file',win.open_doc,'outline'))
    h.addWidget(button(t('Add folder'),'file',win.add_folder,'outline'))
    h.addWidget(button(t('Add slides'),'plus',win.choose_slides,'main'))
    layout.addWidget(head)
    cards=sorted(win.doc['slides'],key=lambda x:(not x['case'],x['case'].casefold(),x['name'].casefold()))
    if not cards:
        layout.addStretch()
        layout.addWidget(pic('file',px=42),0,Qt.AlignCenter)
        layout.addWidget(label(t('Start with a slide'),'title'),0,Qt.AlignCenter)
        layout.addWidget(label(t('Nothing is uploaded.'),'sub'),0,Qt.AlignCenter)
        layout.addStretch()
        return page
    finder=QLineEdit()
    finder.setPlaceholderText(t('Find a slide'))
    finder.setClearButtonEnabled(True)
    layout.addWidget(finder)
    table=QTableWidget(len(cards),7)
    table.setHorizontalHeaderLabels([t(k) for k in ('Case','Slide','Source','Pixel size','Regions','Results','Notes')])
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(50)
    table.setShowGrid(False)
    for i,c in enumerate(cards):
        m=c['info']['mpp']
        vals=[c['case'] or '—',c['name'],Path(c['path']).suffix[1:].upper(),
              f'{m[0]:g} × {m[1]:g} µm' if all(m) else t('Uncalibrated'),len(c['regions']),
              sum(e['slide_id']==c['id'] for e in win.doc['results']),c.get('notes','')]
        for j,s in enumerate(vals):
            cell=QTableWidgetItem(str(s))
            cell.setToolTip(str(s))
            if j==1:cell.setIcon(icon('slide'))
            table.setItem(i,j,cell)
    table.setCurrentCell(cards.index(win.card) if win.card else 0,1)
    layout.addWidget(table,1)
    def chosen():
        i=table.currentRow()
        if i>=0 and not table.isRowHidden(i):return cards[i]
    def open_slide(*args):
        c=chosen()
        if c and win.activate(c):
            win.query.clear()
            win.page(0)
    def edit(key):
        c=chosen()
        if not c:return
        value=win.input('Assign case' if key=='case' else 'Notes','Case' if key=='case' else 'Notes',c.get(key,''))
        if value is not None:
            c[key]=value
            win.mark()
            win.page(6)
    def filter_rows(text):
        visible=[]
        for i,c in enumerate(cards):
            hide=text.casefold() not in ' '.join((c['case'],c['name'],c.get('notes',''))).casefold()
            table.setRowHidden(i,hide)
            if not hide:visible.append(i)
        if visible:table.setCurrentCell(visible[0],1)
    finder.textChanged.connect(filter_rows)
    table.cellActivated.connect(open_slide)
    controls,h=box('h',gap=9)
    def metadata():
        if win.idle():
            from metadata import show_metadata
            show_metadata(win)
    h.addWidget(button(t('Metadata'),'study',metadata,'outline'))
    h.addWidget(button(t('Assign case'),'file',lambda:edit('case'),'outline'))
    h.addWidget(button(t('Notes'),'pencil',lambda:edit('notes'),'outline'))
    h.addStretch()
    if len(cards)>=2:h.addWidget(button(t('Compare slides'),'compare',win.compare,'outline'))
    h.addWidget(button(t('Open'),'slide',open_slide,'main'))
    layout.addWidget(controls)
    return page


def dark_style():
    palette={'#ffffff':'#182828','#fff':'#182828','#f6f9f8':'#12201f','#edf8f4':'#22453f','#f4f8f7':'#213635',
        '#1b3333':'#e0f0eb','#57706e':'#c3d6d2','#647977':'#b8cec7','#55706c':'#bad7d2','#47706b':'#9bcdbd',
        '#172f2f':'#eefbf6','#163636':'#e4f8ee','#213e3b':'#edfff8','#1a3b38':'#dcf7ee','#0a6457':'#9cdaca',
        '#28504a':'#d0e7e0','#087060':'#93e4cc','#085a4f':'#b5efde','#165c50':'#a7eddb',
        '#0a695c':'#9be5cf','#e5f4ee':'#22453f','#dff1eb':'#21493e','#f2f8f6':'#203f39',
        '#eef4f3':'#24413e','#ecf6f3':'#26403b','#f1f6f4':'#223e36','#dde6e4':'#3e5b54',
        '#dfe7e5':'#3a5852','#d4dfdc':'#445c58','#d7e3df':'#51716a','#dce6e3':'#3c5a51',
        '#f3f7f6':'#213635','#dff2e9':'#295548','#14594c':'#d1fff2','#deede8':'#254a41'}
    import re
    dark=re.sub(r'#[a-fA-F0-9]{3,6}\b',lambda m:palette.get(m[0],m[0]),STYLE)
    return dark.replace('background:white','background:#182828')+"""
    QDialog,QWidget#popup,QTableView,QComboBox QAbstractItemView {background:#182828;color:#e0f0eb;}
    QMenu::item:selected {color:#185448;} QToolTip{color:white;} QCheckBox:disabled {color:#92a7a4;}
    """


class Workbench:
    def init_tools(self):
        self.model_id=None
        self.analysis_draft=None
        self._night=False
        self._focus=False
        self._overlay=None
        self._overlay_id=None
        self._selected_class=(None,None)
        self._uncertainty_id=None
        self._autosave=True
        self._recovery=None
        self._autosave_timer=QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.timeout.connect(self.autosave)
        self._nav_size=None

    def responsive_nav(self):
        if not hasattr(self,'savebtn'):return
        for i,b in enumerate(self.nav):
            text=self.t(self.navkeys[i])
            b.setText(' '+text)
            b.setToolTip(text)
            b.setIcon(icon(self.navicons[i],PALE,18))
        self.local.setText(' '+self.t('Offline'))
        available=self.width()-self.brand.minimumWidth()-470
        if sum(b.sizeHint().width() for b in self.nav)>available:
            for i,b in enumerate(self.nav):
                b.setIcon(QIcon())
                b.setText(self.t(self.navkeys[i]))
        if sum(b.sizeHint().width() for b in self.nav)>available:
            for i in [6,2,4,1,3,5,0]:
                self.nav[i].setText('')
                self.nav[i].setIcon(icon(self.navicons[i],PALE,18))
                if sum(b.sizeHint().width() for b in self.nav)<=available:break
        if self.width()<1230:self.local.setText('')
        if hasattr(self,'pan_btn'):
            for ctrl,name in [(self.pan_btn,'Pan'),(self.fit_btn,'Fit')]:
                ctrl.setToolTip(self.t(name))
                ctrl.setText('' if self.width()<1190 else ' '+self.t(name))

    def full_screen(self):
        if self.isFullScreen():self.showNormal()
        else:self.showFullScreen()

    def toggle_panels(self):
        self.page(0)
        self._focus=not self._focus
        for w in self.docks:w.setVisible(not self._focus)

    def set_theme(self,dark):
        self._night=dark
        import appearance
        appearance.NIGHT=dark
        appearance.icon.cache_clear()
        QApplication.instance().setStyleSheet(dark_style() if dark else STYLE)
        self.redraw()
        self.set_language(self.lang)

    def safe_export(self,path,data):
        dest=local_path(path)
        if self.path and dest==local_path(self.path):
            raise ValueError('Choose a different file to protect the workspace.')
        if dest.suffix.lower() not in ('.json','.csv','.txt','.md','.png','.pdf','.geojson','.tsv','.html','.svg'):
            raise ValueError('Select an export file type.')
        if dest.is_relative_to(data_root()/'models'):raise ValueError('Select a folder outside the model library.')
        ws.write(dest,data,self.doc)
        self.notify(self.t('Saved'))

    def add_folder(self):
        folder=QFileDialog.getExistingDirectory(self,self.t('Add folder'))
        if not folder:return
        try:
            from pathadinai.sources import EXTENSIONS
            candidates=[str(p) for p in sorted(local_path(folder).iterdir())
                        if p.suffix.lower() in EXTENSIONS and not p.is_symlink() and p.is_file()]
            if not candidates:return self.warn('No matching slides')
            if self.confirm(f"{self.t('Add slides')}  ·  {len(candidates)}?"):self.add_files(candidates)
        except Exception as e:self.warn(e)

    def annotations(self):
        if self.card and self.idle():
            from annotations import edit
            edit(self)

    def compare(self):
        if len(self.doc['slides'])>=2 and self.idle():
            from comparison import show_compare
            show_compare(self)

    def assistant(self):
        from assistant_panel import show_assistant
        show_assistant(self)

    def research_menu(self,btn):
        self.menu(btn,[('Commands and navigation',self.quick_find),('Add bookmark',self.bookmark_view),
                       None,('Cell gallery',self.cell_gallery),('Layer manager',self.manage_layers),
                       ('Tubule outlines',self.tubule_outlines),('Cells by structure',self.cells_by_structure),
                       None,('Review queue',self.review_queue),('Guided mask',self.guided_mask),
                       None,('Morphology',self.morphology),('Mask comparison',self.mask_comparison),
                       ('Figure',self.figures),None,('Evidence assistant',self.assistant)])

    def quick_find(self):
        from quick_find import open_palette
        if self.idle():
            open_palette(self)

    def bookmark_view(self):
        from quick_find import bookmark
        if self.idle():
            bookmark(self)

    def manage_layers(self):
        from layer_stack import open_layers
        self.layer_btn.setChecked(bool(self.card and self.card.get('layers')))
        if self.card and self.idle():
            self.page(0)
            open_layers(self)
        elif not self.card:
            self.warn(self.t('Start with a slide'))

    def cell_gallery(self):
        import cell_gallery
        if not self.result or not cell_gallery.available(self.result):
            return self.warn(self.t('Open a result with cell detections first.'))
        self.page(0)
        cell_gallery.open_gallery(self)

    def cells_by_structure(self):
        import compartments
        if not self.result or not compartments.available(self.result):
            return self.warn(self.t('Open a result with cell detections first.'))
        if self.idle():
            self.page(0)
            compartments.open_compartments(self)

    def tubule_outlines(self):
        import tubule_review
        if not self.result or not tubule_review.available(self.result):
            return self.warn(self.t('Choose a single rectangular V9 field.'))
        if self.idle():
            self.page(0)
            tubule_review.open_tubules(self)

    def review_queue(self):
        if self.idle():
            from review_queue import show_queue
            show_queue(self)

    def guided_mask(self):
        if not self.region:
            return self.warn('Choose a region or draw a new one.')
        if self.idle():
            from mask_editor import open_guided_mask
            self.page(0)
            open_guided_mask(self)

    def morphology(self):
        if self.idle():
            from morphology import show_morphology
            show_morphology(self)

    def mask_comparison(self):
        if self.idle():
            from mask_compare import show_comparison
            show_comparison(self)

    def figures(self):
        if self.idle():
            from figures import show_figures
            show_figures(self)

    def display_overlay(self):
        result=self.result or {}
        variant='uncertainty_png' if result.get('id') and result.get('id')==self._uncertainty_id else 'mask_png'
        value=result.get('details',{}).get(variant)
        if not value or not self.points or not self.slide or (result.get('id'),variant) in self.canvas.layer_keys:
            self.canvas.set_overlay(None)
            return
        try:
            target,index=self._selected_class
            if target!=result['id'] or variant!='mask_png':index=None
            if self._overlay_id!=(result['id'],variant,index):
                from analysis_engine import decode_layer
                im=decode_layer(value)
                if index is not None:
                    import numpy as np
                    from PIL import Image
                    rgb=result['details']['palette'][index]
                    rgba=np.asarray(im).copy()
                    rgba[(rgba[:,:,:3]!=rgb).any(axis=2),3]=0
                    im=Image.fromarray(rgba)
                self._overlay=QImage(im.tobytes(),im.width,im.height,im.width*4,QImage.Format_RGBA8888).copy()
                self._overlay_id=(result['id'],variant,index)
            self.canvas.set_overlay(self._overlay,result['rect'])
        except Exception as exc:
            self.canvas.set_overlay(None)
            self.notify(str(exc))

    def model_picker(self,p):
        from model_store import list_models
        self.colour_model=False
        try:models=list_models()
        except Exception as e:
            models=[]
            self.notify(str(e))
        if not models:
            self.model_id=None
            return
        box1,h=box('h',gap=6)
        combo=QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.addItem(self.t('Select local models'),None)
        for m in models:combo.addItem(m['name'],m['id'])
        combo.setCurrentIndex(max(0,combo.findData(self.model_id)))
        self.model_id=combo.currentData()
        self.colour_model=any(m['id']==self.model_id and m['format']=='colour-centroid' for m in models)
        def pick(index):
            self.model_id=combo.itemData(index)
            self.select_method('model')
        combo.activated.connect(pick)
        h.addWidget(combo,1)
        h.addWidget(button('','model',lambda:self.page(3),'outline',self.t('Manage models')))
        p.addWidget(box1)
        from ready_models import V9_ID
        if self.model_id==V9_ID:
            from ready_tab import field_button
            field_button(self,p)

    def result_tools(self,p):
        from analysis_engine import sampling_label
        result=self.result
        d=result['details']
        sampling=sampling_label(result,self.t)
        if sampling:
            p.addWidget(label(sampling,'signal',True))
        if d.get('downsampled') and d.get('sampled_size'):
            p.addWidget(label(self.t('Sample size')+'  ·  '+' × '.join(map(str,d['sampled_size']))+' px','tag',True))
        if d.get('quality_grid'):
            p.addWidget(label(self.t('Overview screening. Verify at native zoom.'),'muted',True))
        if result['method']=='model':
            p.addWidget(label(d['manifest']['name']+'   ·   '+d.get('device','cpu').upper(),'tag',True))
            if d.get('detection_filter',{}).get('profile')=='testisai-pyramid-9':
                from ready_tab import class_control
                class_control(self,p,result)
        chooser=None
        if result['method']=='model' and d.get('palette') and d.get('mask_png'):
            chooser=QComboBox()
            chooser.setObjectName('class_overlay')
            chooser.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            chooser.addItem(self.t('All classes'),None)
            for i,(name,rgb) in enumerate(zip(d['manifest']['labels'],d['palette'])):
                tile=QPixmap(14,14)
                tile.fill(QColor(*rgb))
                summary=f"{d['counts'][name]:,} px" if 'counts' in d else f"{100*d['scores'][name]:.2f}%"
                chooser.addItem(QIcon(tile),name+'   ·   '+summary,i)
            if self._selected_class[0]==result['id']:
                chooser.setCurrentIndex(max(0,chooser.findData(self._selected_class[1])))
            def choose_class(i):
                self._selected_class=(result['id'],chooser.itemData(i))
                self.overlays()
            chooser.currentIndexChanged.connect(choose_class)
            chooser.setEnabled(self._uncertainty_id!=result['id'])
            p.addWidget(chooser)
        if d.get('mask_png') or d.get('uncertainty_png'):
            row,h=box('h',gap=7)
            strength=QSlider(Qt.Horizontal)
            strength.setRange(0,100)
            strength.setValue(round(self.canvas.overlay_strength*100))
            strength.setAccessibleName(self.t('Overlay strength'))
            pct=label(str(strength.value())+'%','tag')
            def change_strength(n):
                pct.setText(str(n)+'%')
                self.canvas.overlay_strength=n/100
                self.overlays()
            strength.valueChanged.connect(change_strength)
            h.addWidget(label(self.t('Overlay strength'),'muted',True))
            h.addWidget(strength,1)
            h.addWidget(pct)
            p.addWidget(row)
        if d.get('uncertainty_png'):
            check=QCheckBox(self.t('Uncertainty map'))
            check.setChecked(self._uncertainty_id==result['id'])
            check.setToolTip('1 − max(p)   ·   teal 0 → red 1')
            def show(flag):
                self._uncertainty_id=result['id'] if flag else None
                if chooser is not None:chooser.setEnabled(not flag)
                self.overlays()
            check.toggled.connect(show)
            p.addWidget(check)
            p.addWidget(label('1 − max(p)     ·     '+f"{100*d['mean_uncertainty']:.1f}%",'muted'))
        if d.get('mask_png') and (d.get('task')=='segmentation' or result.get('engine')=='mask-review/1'
           or (d.get('protocol',{}).get('mode') in ('threshold','segment') and
               d.get('protocol',{}).get('output')!='heatmap')):
            def brush():
                if self.idle():
                    from mask_editor import edit
                    edit(self)
            p.addWidget(button(self.t('Edit mask'),'pencil',brush,'outline'))
            p.addWidget(button(self.t('Morphology'),'results',self.morphology,'outline'))
            if result.get('engine')=='mask-review/1':
                def train():
                    if self.idle():
                        from pixel_lab import show_training
                        row=show_training(self)
                        if row:
                            self.model_id=row['id']
                            self.page(3)
                p.addWidget(button(self.t('Train from masks'),'model',train,'outline'))
        import cell_gallery,compartments,tubule_review
        if cell_gallery.available(result):
            p.addWidget(button(self.t('Cell gallery'),'gallery',self.cell_gallery,'main','Ctrl+Shift+E'))
        if tubule_review.available(result):
            p.addWidget(button(self.t('Tubule outlines'),'region',self.tubule_outlines,'outline','Ctrl+Shift+T'))
        if compartments.available(result):
            p.addWidget(button(self.t('Cells by structure'),'results',self.cells_by_structure,'outline','Ctrl+Shift+B'))
        if result['points'] or (result['method']=='model' and 'Detections' in result['metrics']):
            def review():
                if self.idle():
                    from review import edit
                    edit(self)
            p.addWidget(button(self.t('Review points'),'pencil',review,'outline'))
        p.addWidget(button(self.t('PDF report'),'export',lambda:self.report(result),'outline'))

    def report(self,result):
        path,_=QFileDialog.getSaveFileName(self,self.t('PDF report'),'Pathadin.pdf','PDF (*.pdf)')
        if not path:return
        try:
            if local_path(path).suffix.lower()!='.pdf':raise ValueError('Use .pdf')
            buffer=QBuffer()
            buffer.open(QIODevice.WriteOnly)
            doc=QPdfWriter(buffer)
            doc.setPageSize(QPageSize(QPageSize.A4))
            doc.setResolution(120)
            doc.setPageMargins(QMarginsF(16,16,16,16))
            doc.setTitle('Pathadin AI')
            p=QPainter(doc)
            try:
                y=0
                def line(text,px=18,ink='#233d38',bold=False):
                    nonlocal y
                    font=QFont(QApplication.font())
                    font.setPixelSize(px)
                    font.setBold(bold)
                    p.setFont(font)
                    p.setPen(QColor(ink))
                    flags=Qt.AlignLeft|Qt.TextWordWrap|Qt.TextWrapAnywhere
                    height=p.boundingRect(0,0,doc.width(),10000,flags,text).height()+9
                    if y+height>doc.height():
                        doc.newPage()
                        y=0
                    p.drawText(0,y,doc.width(),height,flags,text)
                    y+=height
                line('PATHADIN AI     /     '+self.t('Research use only').upper(),15,'#116a5a',True)
                line(result['region_name'],30,bold=True)
                line('   ·   '.join(filter(None,[result['case'],result['slide_name'],result['time']])))
                d=result['details']
                line(d.get('protocol',{}).get('name') or d.get('manifest',{}).get('name') or result['method'],21,'#116a5a',True)
                from analysis_engine import frame,decode_layer,legacy_sampled,sampling_label
                from PIL import ImageDraw
                ws.check_source(self.card)
                img,mask=frame(self.slide,result,940)
                img=img.convert('RGBA')
                if d.get('mask_png'):
                    img.alpha_composite(decode_layer(d['mask_png']).resize(img.size))
                draw=ImageDraw.Draw(img)
                x,y0,w,h=result['rect']
                v9=result['method']=='model' and d.get('detection_filter',{}).get('profile')=='testisai-pyramid-9'
                if v9:
                    from ready_models import V9_COLORS
                    from ready_tab import class_rows,translator
                for i,(a,b) in enumerate(result['points']):
                    cx,cy=(a-x)*img.width/w,(b-y0)*img.height/h
                    color=V9_COLORS[d['label_indices'][i]] if v9 else '#007866'
                    draw.ellipse([cx-3,cy-3,cx+3,cy+3],outline=color,width=2)
                img.putalpha(mask)
                image=QImage(img.tobytes(),img.width,img.height,img.width*4,QImage.Format_RGBA8888).copy()
                image=image.scaled(doc.width(),375,Qt.KeepAspectRatio,Qt.SmoothTransformation)
                p.drawImage(0,y,image)
                y+=image.height()+16
                tr=translator(self) if v9 else self.t
                sampling=sampling_label(result,self.t)
                if sampling:line(sampling,16,bold=True)
                for k,v in result['metrics'].items():line(f"{tr(k)}    {v}")
                if v9:
                    info=d['detection_filter']
                    line(f"V9 · {tr('Minimum score')} ≥ {info['minimum_score']:.2f} · {tr('Before filtering')} {info['candidates']}",15)
                    for name,count,color in class_rows(self,d):
                        line(f"{name}    {count}",16,color,True)
                if d.get('notes'):line(d['notes'])
                line('XYWH   '+'  '.join(map(str,result['rect']))+' px   ·   '+self.scale_text(),15)
                if d.get('sampled_size') and (not sampling or legacy_sampled(result)):
                    line(self.t('Sample size')+'  '+str(d['sampled_size'])+' px',15)
                if d.get('note'):line(d['note'],15)
                if d.get('manifest'):line('Model   '+d['manifest']['id'],15)
                line('ID   '+result['id']+'   ·   '+result['engine'],14)
                line('Source   '+result['signature'],13)
            finally:p.end()
            del doc
            buffer.close()
            self.safe_export(path,bytes(buffer.data()))
        except Exception as e:self.warn(e)

    def schedule_recovery(self):
        if self._autosave and not self._autosave_timer.isActive():self._autosave_timer.start(4000)

    def autosave(self):
        if not self.dirty or not self._autosave:return
        try:
            if not self._recovery:
                directory=local_path(data_root()/'recovery')
                directory.mkdir(exist_ok=True,parents=True)
                self._recovery=directory/(ws.uid()+'.pathadin.json')
            self.remember()
            data=dict(self.doc,views=self.views,active=self.card['id'] if self.card else None)
            import workspace_guard as wg
            self._recovery,self._recovery_rev=wg.save_recovery(self._recovery,data,getattr(self,'_recovery_rev',None))
        except Exception as e:self.notify(str(e))

    def clear_recovery(self):
        self._autosave_timer.stop()
        if self._recovery:
            try:
                import workspace_guard as wg
                wg.discard_recovery(self._recovery,getattr(self,'_recovery_rev',None))
            except OSError:pass
            self._recovery=None
            self._recovery_rev=None

    def recover(self):
        try:
            folder=local_path(data_root()/'recovery')
            paths=sorted(folder.glob('*.pathadin.json'),key=lambda f:f.stat().st_mtime,reverse=True)
            paths=[v for v in paths if v!=self._recovery and not v.is_symlink()]
            if not paths:return self.notify(self.t('No recovery copies'))
            labels=[datetime.fromtimestamp(v.stat().st_mtime).strftime('%Y-%m-%d  %H:%M:%S')+'   ·   '+v.name[:8] for v in paths]
            selected,ok=QInputDialog.getItem(self,self.t('Recover workspace'),self.t('Recovery copies'),labels,0,False)
            if ok:
                source=paths[labels.index(selected)]
                self.open_doc(str(source))
                if self.path==str(source):
                    self.path=None
                    self._workspace_rev=None
                    self.mark()
        except Exception as e:self.warn(e)

    def check_recovery(self):
        try:
            if any((data_root()/'recovery').glob('*.pathadin.json')):self.notify(self.t('Recover workspace')+'   ·   '+self.t('Workspace'))
        except OSError:pass

    def settings(self):
        t=self.t
        d=QDialog(self)
        d.setWindowTitle(t('Offline settings'))
        d.setMinimumWidth(420)
        layout=QVBoxLayout(d)
        layout.setContentsMargins(23,21,23,20)
        layout.setSpacing(12)
        layout.addWidget(label(t('Offline settings'),'title'))
        layout.addWidget(label(t('Nothing is uploaded.'),'section'))
        layout.addWidget(label(t('Cloud providers and updates are disabled. Files and models stay local.'),'sub',True))
        layout.addWidget(button(t('Details'),'lock',lambda:self.details('Offline',status()),'outline'))
        layout.addWidget(rule())
        check=QCheckBox(t('Recovery copies'))
        check.setChecked(self._autosave)
        def change(state):
            self._autosave=state
            if state:self.schedule_recovery()
            else:self.clear_recovery()
        check.toggled.connect(change)
        layout.addWidget(check)
        layout.addWidget(label(t('Local copies include paths, notes and results. Cleared on a normal close.'),'muted',True))
        layout.addWidget(button(t('Recover workspace'),'file',self.recover,'outline'))
        night=QCheckBox(t('Dark theme'))
        night.setChecked(self._night)
        night.toggled.connect(self.set_theme)
        layout.addWidget(night)
        panels=QCheckBox('F9    '+t('Arrange panels'))
        panels.setChecked(self.arranging)
        panels.toggled.connect(self.arrange)
        layout.addWidget(panels)
        layout.addWidget(label('F10    '+t('Hide panels')+'       F11    '+t('Full screen'),'sub'))
        def resources():
            from resources import show_resources
            show_resources(self)
        layout.addWidget(button(t('System resources'),'activity',resources,'outline'))
        layout.addWidget(button(t('Close'),None,d.accept,'main'))
        d.exec()
