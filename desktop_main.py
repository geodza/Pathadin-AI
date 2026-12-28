"""Native desktop entry point for the Pathadin Workspace preview."""
import os
import sys
import tempfile
from pathlib import Path
import offline
if __name__=='__main__':
    offline.enable()

os.environ['PYTHON_DOTENV_DISABLED']='1'
if '--self-test' in sys.argv:
    os.environ['QT_QPA_PLATFORM']='offscreen'

from PySide6.QtCore import Qt, QSize, QTimer, QTranslator, QLibraryInfo, QEvent
from PySide6.QtGui import QPixmap,QImage,QAction,QFont,QFontDatabase,QKeySequence,QShortcut
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QStackedWidget,QMenu,QFrame,
    QVBoxLayout,QListWidget,QListWidgetItem,QScrollArea,QLineEdit,QAbstractItemView,
    QCheckBox,QSizePolicy,QDockWidget)
from languages import tr,LANGUAGES
from actions import Actions,METHODS
from appearance import GREEN,INK,MUTED,PALE,icon,button,label,box,rule,pic,clear,STYLE
from slide_canvas import SlideCanvas
import workspace as ws
from desktop_tools import Workbench
import batch


class Choice(QFrame):
    def __init__(self, selected, glyph, title, caption, fn):
        super().__init__()
        self.setObjectName('chosen' if selected else 'method')
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.action=fn
        self.setMinimumHeight(57)
        row,layout=box('h',(12,6,9,6),12)
        layout.addWidget(pic(glyph,GREEN if selected else MUTED,21))
        text,col=box('v',gap=1)
        col.addWidget(label(title,'section',True))
        col.addWidget(label(caption,'muted',True))
        layout.addWidget(text,1)
        if selected:
            layout.addWidget(pic('tick',GREEN,17))
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.addWidget(row)
        row.setAttribute(Qt.WA_TransparentForMouseEvents)

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.action()

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Space,Qt.Key_Enter,Qt.Key_Return):
            self.action()
        else:
            super().keyPressEvent(event)


class Window(QMainWindow,Actions,Workbench):
    batch_item=batch.item
    tile_progress=batch.tile_progress
    batch_finished=batch.finished

    def __init__(self, language='en'):
        super().__init__()
        self.lang=language
        self.translator=None
        self.doc=ws.empty()
        self.path=None
        self.dirty=False
        self.init_tools()
        self.thumbs={}
        self.views={}
        self.card=self.slide=self.region=self.job=self.result=None
        self.method='geometry'
        self.points=self.visible_regions=True
        self.drawing=False
        self.setAcceptDrops(True)
        self.setMinimumSize(1080,655)
        self.resize(1440,900)
        self.setWindowIcon(icon('logo',px=64))
        root,outer=box(role='sheet')
        self.setCentralWidget(root)
        self.header(outer)
        self.pages=QStackedWidget()
        outer.addWidget(self.pages,1)
        self.board=QMainWindow()
        self.board.setWindowFlags(Qt.Widget)
        self.board.setStyleSheet('QMainWindow::separator { background:#b8d2cc; width:1px; height:1px; }')
        self.board.setDockOptions(QMainWindow.AnimatedDocks)
        self.board.setContextMenuPolicy(Qt.NoContextMenu)
        view,layout=box('h')
        self.board.setCentralWidget(view)
        self.pages.addWidget(self.board)
        self.records=[]
        for i in range(6):
            sheet,container=box()
            self.pages.addWidget(sheet)
            self.records.append(container)
        self.docks=[]
        self.arranging=False
        self.sidebar(layout)
        self.center(layout)
        self.inspector(layout)
        for key,panel,side in [('slides',self.rail,Qt.LeftDockWidgetArea),('methods',self.scroll,Qt.RightDockWidgetArea)]:
            dock=QDockWidget(self.board)
            dock.setObjectName(key)
            dock.setAllowedAreas(Qt.LeftDockWidgetArea|Qt.RightDockWidgetArea)
            dock.setFeatures(QDockWidget.DockWidgetMovable|QDockWidget.DockWidgetFloatable)
            dock.setWidget(panel)
            self.board.addDockWidget(side,dock)
            self.docks.append(dock)
        self.arrange(False)
        outer.addWidget(rule())
        self.footer(outer)
        self.set_language(language)
        self.shortcuts=[]
        for key,fn in [(QKeySequence.Save,self.save),(QKeySequence.Open,self.choose_slides),
                       (QKeySequence.New,lambda:self.open_doc(new=True)),(QKeySequence.SaveAs,lambda:self.save(True)),
                       ('Ctrl+Shift+O',self.open_doc),('Ctrl+0',self.canvas.fit),
                       ('Ctrl+1',lambda:self.page(0)),('Ctrl+2',lambda:self.page(1)),('Ctrl+3',lambda:self.page(2)),
                       ('Ctrl+4',lambda:self.page(5)),('Ctrl+5',lambda:self.page(3)),('Ctrl+6',lambda:self.page(4)),
                       ('Ctrl+7',lambda:self.page(6)),('F11',self.full_screen),('F10',self.toggle_panels),
                       ('Ctrl+Shift+A',self.annotations),('Ctrl+Shift+C',self.compare),
                       ('Ctrl+Shift+R',self.review_queue),('Ctrl+Shift+G',self.guided_mask),
                       ('Ctrl+Shift+M',self.morphology),('Ctrl+Shift+F',self.figures),
                       ('Ctrl+K',self.quick_find),('Ctrl+D',self.bookmark_view),
                       ('Ctrl+Shift+L',self.manage_layers),('Ctrl+Shift+E',self.cell_gallery),
                       ('Ctrl+Shift+T',self.tubule_outlines),('Ctrl+Shift+B',self.cells_by_structure),
                       ('F9',lambda:self.arrange(not self.arranging))]:
            s=QShortcut(QKeySequence(key),self)
            s.activated.connect(fn)
            self.shortcuts.append(s)

    def t(self,text):
        return tr(self.lang,text)

    def arrange(self,on):
        self.arranging=on
        if on:
            self._focus=False
            self.page(0)
        for index,dock in enumerate(self.docks):
            old=dock.titleBarWidget()
            if old:
                dock.setTitleBarWidget(None)
                old.deleteLater()
            if not on:
                dock.setFloating(False)
                self.board.addDockWidget(Qt.LeftDockWidgetArea if index==0 else Qt.RightDockWidgetArea,dock)
                handle=QWidget(dock)
                handle.setFixedHeight(0)
                dock.setTitleBarWidget(handle)
            dock.setVisible(not self._focus and self.pages.currentIndex()==0)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.responsive_nav()

    def divider(self):
        w=rule(True)
        w.setMinimumHeight(0)
        w.setMaximumHeight(16777215)
        return w

    def short(self,text,pixels):
        return self.fontMetrics().elidedText(str(text),Qt.ElideMiddle,max(pixels,45))

    def menu(self,anchor,entries):
        menu=QMenu(self)
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            title,fn=entry
            a=menu.addAction(self.t(title))
            a.triggered.connect(lambda checked=False,f=fn:f())
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        menu.deleteLater()

    def header(self, outer):
        top,h=box('h',(18,0,18,0),8,'top')
        top.setFixedHeight(62)
        h.addWidget(pic('logo',px=38))
        self.brand=label('Pathadin AI','brand')
        self.brand.setMinimumWidth(115)
        h.addWidget(self.brand)
        self.nav=[None]*7
        self.navkeys=['Workspace','Studies','Activity','Models','Results','Analysis','Library']
        self.navicons=['workspace','study','activity','model','results','analysis','file']
        for i in (6,0,5,3,1,4,2):
            glyph=self.navicons[i]
            b=button('',glyph,lambda k=i:self.page(k),'nav',px=18)
            b.setFixedHeight(62)
            b.setCheckable(True)
            self.nav[i]=b
            h.addWidget(b)
        h.addStretch()
        self.lab=button('','tools',lambda:self.research_menu(self.lab),'header',px=20)
        h.addWidget(self.lab)
        self.ask=button('','assistant',self.assistant,'header',px=20)
        h.addWidget(self.ask)
        self.local=button('','lock',self.settings,'header',px=16)
        h.addWidget(self.local)
        self.languages=button('','globe',self.language_menu,'header',px=18)
        h.addWidget(self.languages)
        self.savebtn=button('','save',self.save,'save')
        h.addWidget(self.savebtn)
        outer.addWidget(top)

    def language_menu(self):
        self.menu(self.languages,[(name,lambda code=code:self.set_language(code)) for code,name in LANGUAGES.items()])

    def set_language(self,lang):
        if hasattr(self,'pages') and self.pages.currentIndex()==5 and self.records[4].count():
            try:self.analysis_draft=self.records[4].itemAt(0).widget().controller.values()
            except Exception:pass
        self.lang=lang
        for dock,title in zip(self.docks,['Slides','Tools']):
            dock.setWindowTitle(self.t(title))
        if self.translator:
            QApplication.removeTranslator(self.translator)
        self.translator=QTranslator(self)
        folder=QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        if self.translator.load('qtbase_'+lang,folder):
            QApplication.installTranslator(self.translator)
        self.languages.setText(' '+lang.upper())
        self.languages.setToolTip(self.t('Language')+'   ·   '+LANGUAGES[lang])
        self.ask.setToolTip(self.t('Evidence assistant'))
        self.lab.setToolTip(self.t('Tools'))
        self.lab.setAccessibleName(self.t('Tools'))
        self.local.setToolTip(self.t('Offline settings'))
        self.annotate.setToolTip(self.t('Annotations')+'  ·  Ctrl+Shift+A')
        self.compare_btn.setToolTip(self.t('Compare slides')+'  ·  Ctrl+Shift+C')
        self.layer_btn.setToolTip(self.t('Layer manager')+'  ·  Ctrl+Shift+L')
        self.layer_btn.setAccessibleName(self.t('Layers'))
        for w,key in [(self.slide_title,'Slides'),(self.roi_title,'Regions'),
                      (self.empty_title,'Drop slides here'),(self.none_rois,'No regions yet'),
                      (self.legal,'Research use only'),(self.empty_link,'or open a saved workspace')]:
            w.setText(self.t(key))
        self.query.setPlaceholderText(self.t('Find a slide'))
        for w,key in [(self.add_btn,'Add slides'),(self.empty_add,'Open slides'),
                      (self.pan_btn,'Pan'),(self.draw_btn,'Draw region'),(self.fit_btn,'Fit'),
                      (self.export_btn,'Export regions')]:
            w.setText(' '+self.t(key))
        self.eye.setToolTip(self.t('Show regions'))
        self.manage.setToolTip(self.t('Manage slide'))
        self.plus.setToolTip(self.t('Draw region'))
        self.project_btn.setToolTip(self.t('Workspace'))
        self.responsive_nav()
        self.mark(self.dirty)
        self.page(self.pages.currentIndex())
        self.redraw()

    def project_menu(self):
        self.menu(self.project_btn,[('New workspace',lambda:self.open_doc(new=True)),
                        ('Open workspace…',self.open_doc),None,('Save',self.save),
                        ('Save as…',lambda:self.save(True)),None,('Recover workspace',self.recover),
                        ('Offline settings',self.settings),('Full screen',self.full_screen)])

    def sidebar(self,layout):
        self.rail,col=box('v',role='rail')
        self.rail.setFixedWidth(246)
        row,h=box('h',(18,0,12,0),9)
        row.setFixedHeight(56)
        h.addWidget(pic('file',GREEN,19))
        self.project=label('','section')
        self.project.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        h.addWidget(self.project,1)
        self.project_btn=button('','down',self.project_menu,'tiny',px=16)
        h.addWidget(self.project_btn)
        row.setCursor(Qt.PointingHandCursor)
        row.mouseReleaseEvent=lambda e:self.project_menu()
        col.addWidget(row)
        col.addWidget(rule())
        row,h=box('h',(17,16,12,10),8)
        self.slide_title=label('','section')
        h.addWidget(self.slide_title)
        self.nslides=label('0','badge')
        h.addWidget(self.nslides)
        h.addStretch()
        self.manage=button('','dots',self.slide_menu,'tiny',px=18)
        h.addWidget(self.manage)
        col.addWidget(row)
        area,ls=box('v',(10,0,10,17),8)
        self.query=QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.list_slides)
        ls.addWidget(self.query)
        self.slides=QListWidget()
        self.slides.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.slides.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.slides.itemClicked.connect(lambda item:self.activate(ws.by_id(self.doc['slides'],item.data(Qt.UserRole))))
        self.slides.itemActivated.connect(lambda item:self.activate(ws.by_id(self.doc['slides'],item.data(Qt.UserRole))))
        self.slides.setContextMenuPolicy(Qt.CustomContextMenu)
        self.slides.customContextMenuRequested.connect(self.context_slide)
        ls.addWidget(self.slides,1)
        self.add_btn=button('','plus',self.choose_slides,'outline')
        ls.addWidget(self.add_btn)
        col.addWidget(area,5)
        col.addWidget(rule())
        row,h=box('h',(17,15,12,9),8)
        self.roi_title=label('','section')
        h.addWidget(self.roi_title)
        self.nregions=label('0','badge')
        h.addWidget(self.nregions)
        h.addStretch()
        self.plus=button('','plus',lambda:self.draw(True),'tiny')
        h.addWidget(self.plus)
        col.addWidget(row)
        holder,ls=box('v',(10,0,10,16),7)
        self.region_list=QListWidget()
        self.region_list.setObjectName('regions')
        self.region_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.region_list.itemClicked.connect(lambda item:self.choose(item.data(Qt.UserRole),True))
        self.region_list.itemActivated.connect(lambda item:self.choose(item.data(Qt.UserRole),True))
        self.none_rois=label('','muted')
        self.none_rois.setContentsMargins(8,7,0,0)
        ls.addWidget(self.none_rois)
        ls.addWidget(self.region_list,1)
        self.export_btn=button('','export',lambda:self.export('regions'),'outline')
        ls.addWidget(self.export_btn)
        col.addWidget(holder,4)

    def context_slide(self,pos):
        item=self.slides.itemAt(pos)
        if item and self.activate(ws.by_id(self.doc['slides'],item.data(Qt.UserRole))):
            self.slide_menu()

    def slide_menu(self):
        if not self.card:
            return
        self.menu(self.manage,[('Rename',lambda:self.rename('slide')),('Assign case',lambda:self.rename('case')),
                      ('Calibration',self.calibrate),('Slide details',lambda:self.details('Slide details',self.card['info'])),
                      None,('Remove',lambda:self.remove(True))])

    def center(self,layout):
        center,col=box('v',role='shelf')
        layout.addWidget(center,1)
        self.tools,h=box('h',(13,0,12,0),4,'sheet')
        self.tools.setFixedHeight(56)
        self.pan_btn=button('','pan',lambda:self.draw(False))
        self.draw_btn=button('','region',lambda:self.draw(True))
        for b in [self.pan_btn,self.draw_btn]:
            b.setCheckable(True)
            h.addWidget(b)
        self.eye=button('','eye',self.toggle_regions,'tiny')
        h.addWidget(self.eye)
        self.annotate=button('','pencil',self.annotations,'tiny')
        h.addWidget(self.annotate)
        self.compare_btn=button('','compare',self.compare,'tiny')
        h.addWidget(self.compare_btn)
        self.layer_btn=button('','layers',self.manage_layers,'tiny')
        self.layer_btn.setCheckable(True)
        h.addWidget(self.layer_btn)
        h.addStretch()
        self.fit_btn=button('','fit',lambda:self.canvas.fit())
        h.addWidget(self.fit_btn)
        h.addSpacing(4)
        h.addWidget(rule(True))
        h.addSpacing(4)
        h.addWidget(button('','minus',lambda:self.canvas.zoom_by(1/1.35),'tiny',px=16))
        self.zoom=label('100%','value')
        self.zoom.setMinimumWidth(56)
        self.zoom.setAlignment(Qt.AlignCenter)
        h.addWidget(self.zoom)
        h.addWidget(button('','plus',lambda:self.canvas.zoom_by(1.35),'tiny',px=16))
        col.addWidget(self.tools)
        self.tool_rule=rule()
        col.addWidget(self.tool_rule)
        self.stage=QStackedWidget()
        col.addWidget(self.stage,1)
        blank,v=box('v',(28,28,28,28),12,'shelf')
        v.addStretch()
        v.addWidget(pic('logo',px=84),0,Qt.AlignHCenter)
        self.empty_title=label('','hero',True)
        v.addWidget(self.empty_title,0,Qt.AlignHCenter)
        formats=label('iSyntax   ·   SVS   ·   NDPI   ·   MRXS   ·   TIFF   ·   PNG   ·   JPEG','sub',True)
        formats.setAlignment(Qt.AlignCenter)
        v.addWidget(formats)
        v.addSpacing(14)
        self.empty_add=button('','plus',self.choose_slides,'main')
        self.empty_add.setMinimumWidth(171)
        v.addWidget(self.empty_add,0,Qt.AlignHCenter)
        self.empty_link=button('',None,self.open_doc,'link')
        v.addWidget(self.empty_link,0,Qt.AlignHCenter)
        v.addStretch()
        self.stage.addWidget(blank)
        self.canvas=SlideCanvas()
        self.canvas.regionDrawn.connect(self.add_region)
        self.canvas.selected.connect(self.choose)
        self.canvas.zoomChanged.connect(lambda z:self.zoom.setText(f'{z:.1f}%' if z<10 else f'{z:.0f}%'))
        self.canvas.cursorMoved.connect(lambda x,y:self.poslabel.setText(f'X   {x:,}     Y   {y:,}  px'))
        self.canvas.error.connect(self.notify)
        self.canvas.imageLoaded.connect(self.thumbnail)
        self.stage.addWidget(self.canvas)

    def inspector(self,layout):
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedWidth(302)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.panel_w,self.panel=box('v',(19,18,19,17),9,'sheet')
        self.scroll.setWidget(self.panel_w)

    def footer(self,outer):
        footer,h=box('h',(18,0,18,0),13,'bottom')
        footer.setFixedHeight(33)
        self.legal=label('','muted')
        h.addWidget(pic('info',MUTED,15))
        h.addWidget(self.legal)
        h.addSpacing(10)
        self.source=label('','muted')
        h.addWidget(self.source)
        self.poslabel=label('','muted')
        h.addWidget(self.poslabel)
        h.addStretch()
        self.feedback=label('','signal')
        self.feedback.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.feedback.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        h.addWidget(self.feedback,1)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.feedback.clear)
        outer.addWidget(footer)

    def notify(self,msg):
        self.feedback.setText(self.short(msg,340))
        self.feedback.setToolTip(msg)
        self.timer.start(7000)

    def page(self, index, plan_id=None):
        if self.pages.currentIndex()==5 and index!=5 and self.records[4].count() and self.analysis_draft is not None:
            try:self.analysis_draft=self.records[4].itemAt(0).widget().controller.values()
            except Exception:pass
        for i,b in enumerate(self.nav):
            b.setChecked(i==index)
        if index:
            from records import build_records
            dest=self.records[index-1]
            clear(dest)
            if index==1:
                w=build_records(self,index,plan_id)
            elif index==2:
                w=batch.build_activity(self)
            elif index==3:
                from model_lab import build_models
                w=build_models(self)
            elif index==4:
                from results import build_results
                w=build_results(self)
            elif index==5:
                from builder import build_analysis
                w=build_analysis(self)
            else:
                from desktop_tools import library
                w=library(self)
            dest.addWidget(w)
        self.pages.setCurrentIndex(index)
        for dock in self.docks:dock.setVisible(index==0 and not self._focus)
        self.source.setVisible(index==0)
        self.poslabel.setVisible(index==0)

    def thumbnail(self):
        if self.card and self.card['id'] not in self.thumbs:
            image=self.canvas.thumbnail()
            if image is not None:
                self.thumbs[self.card['id']]=QPixmap.fromImage(image)
                self.list_slides()

    def list_slides(self):
        self.slides.clear()
        docs=self.doc['slides']
        self.nslides.setText(str(len(docs)))
        self.query.setVisible(len(docs)>3 or bool(self.query.text()))
        term=self.query.text().casefold()
        for c in sorted(docs,key=lambda d:(not d['case'],d['case'].casefold())):
            ext=Path(c['path']).suffix[1:].upper()
            if term not in (c['name']+' '+c['case']+' '+ext).casefold():
                continue
            item=QListWidgetItem()
            item.setSizeHint(QSize(190,71))
            item.setData(Qt.UserRole,c['id'])
            item.setToolTip(c['name'])
            self.slides.addItem(item)
            row,h=box('h',(9,5,8,5),10)
            thumb=label()
            thumb.setFixedSize(42,49)
            thumb.setAlignment(Qt.AlignCenter)
            thumb.setStyleSheet('background:#fff; border:1px solid #dce5e2; border-radius:4px;')
            pix=self.thumbs.get(c['id'])
            thumb.setPixmap(pix.scaled(38,45,Qt.KeepAspectRatio,Qt.SmoothTransformation) if pix else icon('slide').pixmap(20,20))
            h.addWidget(thumb)
            group,gl=box('v',gap=3)
            gl.addWidget(label(self.short(c['name'],130),'section'))
            if ext=='ISYNTAX':
                ext='iSyntax'
            subtitle='   ·   '.join(filter(None,[c['case'],ext]))
            gl.addWidget(label(self.short(subtitle,138),'muted'))
            h.addWidget(group,1)
            row.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.slides.setItemWidget(item,row)
            if c is self.card:
                self.slides.setCurrentItem(item)

    def list_regions(self):
        items=self.card['regions'] if self.card else []
        self.region_list.clear()
        self.nregions.setText(str(len(items)))
        self.none_rois.setVisible(not items)
        self.export_btn.setEnabled(bool(items))
        for r in items:
            item=QListWidgetItem(icon('region',GREEN if self.region is r else MUTED,15),
                                 '  '+self.short(r['name'],158))
            item.setData(Qt.UserRole,r['id'])
            item.setSizeHint(QSize(170,38))
            item.setToolTip(r['name'])
            self.region_list.addItem(item)
            if r is self.region:
                self.region_list.setCurrentItem(item)
        self.overlays()

    def overlays(self):
        regions=self.card['regions'] if self.card and self.visible_regions else []
        self.canvas.set_regions(regions,self.region['id'] if self.region else None)
        from layer_stack import bind_workspace
        pinned=bind_workspace(self)
        self.layer_btn.setChecked(bool(pinned))
        result=self.result if self.points else None
        if result and (result['id'],'points') in pinned:
            result=None
        points=result.get('points',[]) if result else []
        if result and result['method']=='model' and result['details'].get('detection_filter',{}).get('profile')=='testisai-pyramid-9':
            from ready_models import V9_COLORS
            selected=self._selected_class[1] if self._selected_class[0]==result['id'] else None
            indices=result['details']['label_indices']
            self.canvas.set_class_points(points,indices,V9_COLORS,selected)
        else:
            self.canvas.set_points(points)
        self.display_overlay()

    def toggle_regions(self):
        self.visible_regions=not self.visible_regions
        self.eye.setIcon(icon('eye' if self.visible_regions else 'hidden'))
        self.overlays()

    def draw(self,state):
        self.drawing=bool(state and self.card)
        self.pan_btn.setChecked(not self.drawing)
        self.draw_btn.setChecked(self.drawing)
        self.canvas.set_draw_mode(self.drawing)
        if self.drawing and not self.visible_regions:
            self.toggle_regions()

    def add_region(self,rect):
        try:
            n=len(self.card['regions'])+1
            names={r['name'] for r in self.card['regions']}
            while f'{self.t("Region")} {n:02d}' in names:
                n+=1
            r=ws.add_region(self.card,rect,f'{self.t("Region")} {n:02d}')
        except Exception as e:
            self.warn(e)
            return
        self.mark()
        self.choose(r['id'])

    def choose(self,key,focus=False,result=None):
        self.draw(False)
        self.region=ws.by_id(self.card['regions'],key)
        if self.region:
            if not self.visible_regions:
                self.toggle_regions()
            if focus:
                self.canvas.focus_rect(self.region['rect'])
        self.select_method(self.method,result)
        self.list_regions()
        self.scroll.verticalScrollBar().setValue(0)

    def select_method(self,method,result=None):
        if method=='analysis' and result is None and self.method!='analysis':
            return self.page(5)
        self.method=method
        self.result=result or next((r for r in reversed(self.doc['results']) if self.region and
                             r['region_id']==self.region['id'] and r['method']==method and
                             (method!='model' or r['details']['manifest']['id']==self.model_id)),None)
        self.points=True
        self.overlays()
        self.refresh_panel()

    def redraw(self):
        has=bool(self.card)
        self.stage.setCurrentIndex(int(has))
        self.tools.setVisible(has)
        self.tool_rule.setVisible(has)
        self.manage.setEnabled(has)
        self.compare_btn.setEnabled(len(self.doc['slides'])>=2)
        self.plus.setEnabled(has)
        self.list_slides()
        self.list_regions()
        self.refresh_panel()
        self.poslabel.clear()
        status=''
        if has:
            w,h=self.slide.dimensions
            status=f'{w:,} × {h:,} px    ·    {self.scale_text()}'
            if self.card['manual']:
                status+='    ·    '+self.t('Calibration')+' *'
        self.source.setText(status)

    def scale_text(self):
        x,y=self.card['info']['mpp']
        if not x or not y:
            return self.t('Uncalibrated')
        return (f'{x:g}' if x==y else f'{x:g} × {y:g}')+' µm/px'

    def pair(self,k,v,layout=None):
        row,h=box('h',gap=6)
        if self.method in ('observation','analysis','model') and layout is not None:
            title=label(self.short(k,105),'sub')
            value=label(self.short(str(v),103),'value')
            title.setToolTip(k)
            value.setToolTip(str(v))
            h.addWidget(title,1)
            h.addWidget(value)
        else:
            h.addWidget(label(self.t(k),'sub',True),1)
            h.addWidget(label(str(v),'value'))
        (layout or self.panel).addWidget(row)

    def region_menu(self,btn):
        self.menu(btn,[('Rename',lambda:self.rename('region')),('Export image',lambda:self.export('image')),
                       ('Clear selection',lambda:self.choose(None)),None,('Remove',self.remove)])

    def refresh_panel(self):
        p=self.panel
        clear(p)
        t=self.t
        if self.region:
            row,h=box('h',gap=5)
            h.addWidget(label(t('Selected region'),'tag'))
            h.addStretch()
            more=button('','dots',lambda:self.region_menu(more),'tiny',t('Region'),px=18)
            h.addWidget(more)
            p.addWidget(row)
            name=label(self.short(self.region['name'],185),'title')
            name.setToolTip(self.region['name'])
            p.addWidget(name)
            x,y,w,h=self.region['rect']
            p.addWidget(label(f'{w:,} × {h:,} px     ·     '+ws.size_labels(self.card,self.region)['Area'],'sub',True))
            p.addSpacing(6)
            p.addWidget(rule())
        elif self.card:
            p.addWidget(label(t('Slide overview'),'tag'))
            p.addWidget(label(self.short(self.card['name'],188),'title'))
            self.pair('Dimensions',' × '.join(str(v) for v in self.slide.dimensions))
            self.pair('Pixel size',self.scale_text())
            p.addWidget(button(t('Calibration'),'geometry',self.calibrate,'outline'))
            p.addSpacing(4)
            p.addWidget(rule())
        else:
            p.addWidget(label(t('Start with a slide'),'title',True))
            p.addWidget(label(t('Nothing is uploaded.'),'sub',True))
            p.addSpacing(8)
            p.addWidget(rule())
        p.addSpacing(3)
        p.addWidget(label(t('Method'),'section'))
        for method,(title,caption) in METHODS.items():
            if method=='analysis' and self.method!='analysis':continue
            p.addWidget(Choice(method==self.method, method, t(title), t(caption),
                               lambda key=method:self.select_method(key)))
        if self.method!='analysis':
            p.addWidget(button(t('Analysis builder'),'analysis',lambda:self.page(5),'outline'))
        if self.region:
            p.addWidget(button(t('Guided mask'),'stain',self.guided_mask,'outline','Ctrl+Shift+G'))
        if self.method=='model':
            self.model_picker(p)
        if self.region:
            if self.method=='stain':
                p.addWidget(label(t('For DAB and haematoxylin slides only.'),'muted',True))
            if self.method=='model' and not all(self.card['info']['mpp']) and not self.colour_model:
                p.addWidget(label(t('Review the slide calibration before measuring.'),'muted',True))
                p.addWidget(button(t('Calibration'),'geometry',self.calibrate,'outline'))
            text={'geometry':'Save measurement','observation':'Record observation',
                  'analysis':'Analysis builder'}.get(self.method,'Run on region')
            if self.method=='model' and not self.model_id:text='Manage models'
            self.runbtn=button(t('Running…' if self.job else text),'play',self.run_method,'main')
            self.runbtn.setEnabled(not self.job)
            p.addWidget(self.runbtn)
            if self.result:
                p.addSpacing(4)
                row,h=box('h',gap=4)
                h.addWidget(label(t('Result'),'section'))
                h.addStretch()
                h.addWidget(button(t('Details'),None,lambda:self.details('Result',self.result),'link'))
                p.addWidget(row)
                well,v=box('v',(12,10,12,10),6,'well')
                translate=str
                if self.result['method']=='model' and self.result['details'].get('detection_filter'):
                    from ready_tab import translator
                    translate=translator(self)
                for k,val in self.result['metrics'].items():
                    self.pair(translate(k),val,v)
                p.addWidget(well)
                if self.result.get('points') or self.result['details'].get('mask_png') or self.result['details'].get('uncertainty_png'):
                    check=QCheckBox(t('Show overlay'))
                    check.setChecked(self.points)
                    check.toggled.connect(self.toggle_points)
                    p.addWidget(check)
                self.result_tools(p)
            elif self.method=='geometry':
                for k,v in ws.size_labels(self.card,self.region).items():
                    self.pair(k,v)
            p.addStretch()
            p.addSpacing(6)
            p.addWidget(rule())
            p.addWidget(button(t('Add to study'),'study',self.study,'outline'))
            p.addWidget(button(t('Export image'),'image',lambda:self.export('image')))
        elif self.card:
            p.addWidget(label(t('Choose a region or draw a new one.'),'sub',True))
            p.addWidget(button(t('Draw region'),'region',lambda:self.draw(True),'main'))
            if max(self.slide.dimensions)<=4096:
                p.addWidget(button(t('Whole slide'),'fit',lambda:self.add_region((0,0,*self.slide.dimensions)),'outline'))
            p.addStretch()
        else:
            p.addStretch()

    def toggle_points(self,checked):
        self.points=checked
        self.overlays()

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self,event):
        files=[u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if len(files)==1 and files[0].lower().endswith('.pathadin.json'):
            self.open_doc(files[0])
        else:
            self.add_files(files)
        event.acceptProposedAction()

    def closeEvent(self,event):
        if self.guard():
            self.clear_recovery()
            self.release_active()
            event.accept()
        else:
            event.ignore()


def application():
    if QApplication.instance():
        return QApplication.instance()
    QApplication.setAttribute(Qt.AA_DontUseNativeDialogs,True)
    app=QApplication(['Pathadin AI'])
    app.setApplicationName('Pathadin AI')
    app.setStyle('Fusion')
    if sys.platform=='win32':
        if app.platformName()=='offscreen':
            for name in ('segoeui','seguisb','segoeuib','sylfaen'):
                QFontDatabase.addApplicationFont(str(Path(os.environ['WINDIR'])/'Fonts'/f'{name}.ttf'))
        app.setFont(QFont('Segoe UI',10))
    app.setStyleSheet(STYLE)
    return app


def main():
    with tempfile.TemporaryDirectory(prefix='PathadinWorkspace-') as home:
        os.environ['PATHADINAI_DATA']=home
        if '--self-test' in sys.argv:
            os.environ['PATHADIN_WORKSPACE_HOME']=home
        app=application()
        win=Window()
        display=app.primaryScreen()
        if display and app.platformName()!='offscreen':
            area=display.availableGeometry()
            win.resize(min(1440,area.width()-24),min(900,area.height()-56))
        win.show()
        if '--self-test' in sys.argv:
            assert win.lang == 'en' and win.languages.text().strip() == 'EN'
            from PIL import Image
            path=Path(home)/'check.png'
            Image.new('RGB',(480,480),'white').save(path)
            win.add_files([path])
            win.add_region((10,20,256,256))
            win.doc['results'].append(ws.analyze(win.card,win.region,'geometry',None))
            ws.save(Path(home)/'test.pathadin.json',win.doc)
            assert ws.load(Path(home)/'test.pathadin.json')==win.doc
            for index in (1,2,3,4,5,6,0):
                win.page(index)
                app.processEvents()
            win.mark(False)
            win.close()
            return 0
        if len(sys.argv)==1:win.check_recovery()
        if len(sys.argv)>1:
            if len(sys.argv)==2 and sys.argv[1].lower().endswith('.pathadin.json'):
                win.open_doc(sys.argv[1])
            else:
                win.add_files(sys.argv[1:])
        return app.exec()


if __name__=='__main__':
    sys.exit(main())
