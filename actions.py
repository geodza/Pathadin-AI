"""Explicit workspace actions. No background service and no implicit data migration."""
from copy import deepcopy
from datetime import datetime
import io
import json
from pathlib import Path
from offline import local_path

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtWidgets import (QApplication,QDialog,QDialogButtonBox,QDoubleSpinBox,QFileDialog,
    QFormLayout,QInputDialog,QLineEdit,QMessageBox,QPlainTextEdit,QVBoxLayout)
from pathadinai.sources import EXTENSIONS, path_key
import workspace as ws
from appearance import label,button,icon

METHODS = {'geometry':('Geometry','Area and dimensions'),
           'observation':('Manual observation','Values, notes and points'),
           'stain':('Stain count','Nuclear DAB staining'),
           'model':('Local model','Models'),
           'analysis':('Analysis','Analysis builder')}


def local_time(item):
    return datetime.fromisoformat(item['time']).astimezone().strftime('%Y-%m-%d  %H:%M')


class Job(QThread):
    def __init__(self, card, region, method, model):
        super().__init__()
        self.args = (deepcopy(card),deepcopy(region),method,model)
        self.value = self.error = None

    def run(self):
        try:
            self.value = ws.analyze(*self.args)
        except Exception as e:
            self.error = str(e) or type(e).__name__


class Actions:
    def warn(self, message):
        d = QMessageBox(self)
        d.setWindowTitle('Pathadin AI')
        d.setTextFormat(Qt.PlainText)
        d.setText(self.t(str(message))[:1400])
        d.setIcon(QMessageBox.Warning)
        d.exec()

    def details(self, name, data):
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t(name))
        dialog.resize(640, 590)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        def compact(d):
            if isinstance(d,dict):
                return {k:compact(v) if not k.endswith('_png') else 'PNG overlay' for k,v in d.items()}
            if isinstance(d,list):
                return [compact(v) for v in d[:100]]+([f'... {len(d)-100} more in JSON export'] if len(d)>100 else [])
            return d
        text.setPlainText(json.dumps(compact(data),ensure_ascii=False,indent=2))
        layout.addWidget(text)
        layout.addWidget(button(self.t('Close'),None,dialog.accept,'outline'),0,Qt.AlignRight)
        dialog.exec()

    def input(self, title, prompt, old=''):
        d = QInputDialog(self)
        d.setWindowTitle(self.t(title))
        d.setLabelText(self.t(prompt))
        d.setTextValue(old)
        d.setOkButtonText(self.t('Save'))
        d.setCancelButtonText(self.t('Cancel'))
        d.resize(390,120)
        return d.textValue().strip()[:100] if d.exec() else None

    def confirm(self,text):
        return QMessageBox.question(self,'Pathadin AI',self.t(text),
                    QMessageBox.Yes | QMessageBox.Cancel,QMessageBox.Cancel)==QMessageBox.Yes

    def idle(self):
        if self.job is None:
            return True
        self.warn('Finish the current run first.')
        return False

    def guard(self):
        if not self.idle():
            return False
        if not self.dirty:
            return True
        d = QMessageBox(self)
        d.setText(self.t('Save changes?'))
        d.setWindowTitle('Pathadin AI')
        yes = d.addButton(self.t('Save'), QMessageBox.AcceptRole)
        no = d.addButton(self.t('Discard'), QMessageBox.DestructiveRole)
        d.addButton(self.t('Cancel'), QMessageBox.RejectRole)
        d.setDefaultButton(yes)
        d.exec()
        return d.clickedButton()==no or d.clickedButton()==yes and self.save()

    def mark(self, dirty=True):
        self.dirty = dirty
        if dirty and hasattr(self,'schedule_recovery'):
            self.schedule_recovery()
        name = Path(self.path).name.removesuffix('.pathadin.json') if self.path else self.t('Untitled workspace')
        self.setWindowTitle(f'{"• " if dirty else ""}{name}  ·  Pathadin AI')
        self.project.setText(self.short(name, self.rail.width()-90))
        self.project.setToolTip(name)
        self.savebtn.setText(' '+self.t('Save')+('  •' if dirty else ''))

    def save(self, copy=False):
        path = self.path
        if not path or copy:
            path,_ = QFileDialog.getSaveFileName(self,self.t('Workspaces store local file paths.'),
                    self.path or 'Workspace.pathadin.json', self.t('Workspace files')+' (*.pathadin.json)')
            if not path:
                return False
            if not path.lower().endswith('.pathadin.json'):
                new = path+'.pathadin.json'
                if local_path(new).exists():
                    self.warn('Choose a new workspace name.')
                    return False
                path = new
        try:
            path=str(local_path(path))
            self.remember()
            self.doc['views']={c['id']:self.views[c['id']] for c in self.doc['slides'] if c['id'] in self.views}
            self.doc['active']=self.card['id'] if self.card else None
            import workspace_guard as wg
            self._workspace_rev=wg.save(path,self.doc,getattr(self,'_workspace_rev',None),save_as=copy)
        except Exception as e:
            self.warn(e)
            return False
        self.path = path
        self.clear_recovery()
        self.mark(False)
        self.notify(self.t('Saved'))
        return True

    def open_doc(self, path=None, new=False):
        if not new and not path:
            path,_ = QFileDialog.getOpenFileName(self,self.t('Only open workspaces and models you trust.'),
                            '', self.t('Workspace files')+' (*.pathadin.json)')
            if not path:
                return
        if not self.guard():
            return
        try:
            import workspace_guard as wg
            loaded,revision=(ws.empty(),None) if new else wg.load(path)
        except Exception as e:
            self.warn(e)
            return
        self.clear_recovery()
        self.release_active()
        self.analysis_draft=None
        self.doc, self.path, self.thumbs = loaded, path, {}
        self._workspace_rev=revision
        self.views=loaded.get('views',{}) if isinstance(loaded.get('views'),dict) else {}
        self.method='geometry'
        self.query.clear()
        self.page(0)
        self.mark(False)
        self.redraw()
        if loaded['slides']:
            self.activate(ws.by_id(loaded['slides'],loaded.get('active')) or loaded['slides'][0])

    def remember(self):
        if self.card:
            self.views[self.card['id']]=dict(region=self.region['id'] if self.region else None,
                    method=self.method, result=self.result['id'] if self.result else None,
                    view=self.canvas.viewpoint(), points=self.points, outlines=self.visible_regions)

    def release_active(self):
        self.canvas.set_slide(None)
        ws.release(self.slide)
        self.slide = self.card = self.region = self.result = None

    def choose_slides(self):
        paths,_ = QFileDialog.getOpenFileNames(self,self.t('Open slides'),'',
                   self.t('Slide files')+' ('+' '.join('*'+v for v in EXTENSIONS)+')')
        self.add_files(paths)

    def add_files(self, paths):
        if not paths:
            return
        self.page(0)
        self.query.clear()
        errors = []
        first = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for path in paths:
                try:
                    key = path_key(str(local_path(path)))
                    card = next((v for v in self.doc['slides'] if ws.source_key(v)==key),None)
                    if not card:
                        card, slide = ws.register(path)
                        ws.release(slide)
                        self.doc['slides'].append(card)
                        self.mark()
                    first = first or card
                except Exception as e:
                    errors.append(f'{Path(path).name}  ·  {e}')
        finally:
            QApplication.restoreOverrideCursor()
        if first:
            self.activate(first)
        self.redraw()
        if errors:
            self.warn('\n'.join(errors[:6]))

    def activate(self, card):
        if card is self.card:
            return True
        try:
            slide = ws.open_registered(card)
        except Exception as e:
            self.warn(e)
            self.redraw()
            return False
        self.remember()
        self.release_active()
        self.card,self.slide = card,slide
        self.canvas.set_slide(slide)
        previous=self.views.get(card['id'])
        if not isinstance(previous,dict):
            previous={}
        self.region=ws.by_id(card['regions'],previous.get('region'))
        if isinstance(previous.get('method'),str) and previous['method'] in METHODS:
            self.method=previous['method']
        saved=ws.by_id(self.doc['results'],previous.get('result'))
        if saved and self.region and saved['region_id']==self.region['id'] and saved['method']==self.method:
            self.result=saved
            if saved['method']=='model':
                self.model_id=saved['details']['manifest']['id']
        self.points=previous.get('points') is not False
        self.visible_regions=previous.get('outlines') is not False
        self.eye.setIcon(icon('eye' if self.visible_regions else 'hidden'))
        self.draw(False)
        self.redraw()
        self.canvas.restore_view(previous.get('view'))
        return True

    def rename(self, what):
        obj = self.region if what=='region' else self.card
        if not obj:
            return
        prop = 'case' if what=='case' else 'name'
        name = self.input('Rename' if prop=='name' else 'Assign case',
                          {'region':'Region name','slide':'Slide name','case':'Case'}[what],obj[prop])
        if name or name=='' and prop=='case':
            obj[prop] = name
            self.mark()
            self.redraw()

    def calibrate(self):
        if not self.card or not self.idle():
            return
        if any(ws.used(self.doc,r) for r in self.card['regions']):
            self.warn('This slide is used by a result or study.')
            return
        d=QDialog(self)
        d.setWindowTitle(self.t('Calibration'))
        layout=QFormLayout(d)
        layout.addRow(label(self.t('Review the slide calibration before measuring.'),'sub',True))
        edits=[]
        for axis,v in zip('XY',self.card['info']['mpp']):
            edit=QDoubleSpinBox()
            edit.setDecimals(6)
            edit.setRange(0,10000)
            edit.setSingleStep(.01)
            edit.setValue(v or 0.)
            edit.setSuffix(' µm/px')
            layout.addRow(axis,edit)
            edits.append(edit)
        buttons=QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel | QDialogButtonBox.Reset)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        buttons.button(QDialogButtonBox.Reset).clicked.connect(lambda: d.done(2))
        layout.addRow(buttons)
        response=d.exec()
        if not response:
            return
        pair = None if response==2 else [e.value() for e in edits]
        if pair and not all(pair):
            self.warn('Review the slide calibration before measuring.')
            return
        try:
            ws.check_source(self.card)
            new,slide = ws.register(self.card['path'],pair)
            ws.release(slide)
            if new['stamp']!=self.card['stamp']:
                raise ValueError('The slide has changed. Open the original file.')
        except Exception as e:
            self.warn(e)
            return
        c=self.card
        c.update(manual=pair,info=new['info'])
        self.release_active()
        self.mark()
        self.activate(c)

    def remove(self, whole=False):
        if not self.card or not self.idle():
            return
        regions=self.card['regions'] if whole else [self.region]
        if any(ws.used(self.doc,r) for r in regions):
            self.warn('This slide is used by a result or study.' if whole else 'This region is used by a result or study.')
            return
        if not self.confirm('Remove slide?' if whole else 'Remove region?'):
            return
        if whole:
            self.doc['slides'].remove(self.card)
            self.thumbs.pop(self.card['id'],None)
            self.release_active()
            if self.doc['slides']:
                self.activate(self.doc['slides'][0])
        else:
            self.card['regions'].remove(self.region)
            self.region = self.result = None
        self.mark()
        self.redraw()

    def run_method(self, path=None):
        if not self.region or not self.idle():
            return
        if self.method=='analysis':
            return self.page(5)
        if self.method=='observation':
            from observation import collect
            try:
                ws.check_source(self.card)
                data=collect(self)
                if data:
                    ws.check_source(self.card)
                    self.record(dict(id=ws.uid(), time=ws.now(), method='observation', engine='manual/1',
                                     **ws.snapshot(self.card,self.region), **data))
            except Exception as e:
                self.warn(e)
            return
        if self.method=='model' and not path:
            if not self.model_id:
                return self.page(3)
            try:
                from model_store import resolve
                path=resolve(self.model_id)
            except Exception as e:
                self.warn(e)
                return
        self.job = Job(self.card, self.region, self.method, path)
        self.job.finished.connect(self.finished)
        self.job.start()
        self.refresh_panel()

    def finished(self):
        job,self.job=self.job,None
        job.deleteLater()
        if job.error:
            self.refresh_panel()
            self.warn(job.error)
            return
        self.record(job.value)

    def record(self,result):
        self.doc['results'].append(result)
        try:
            ws.validate(self.doc)
            ws.ensure_room(self.doc)
        except Exception as e:
            self.doc['results'].pop()
            self.refresh_panel()
            self.warn(e)
            return
        self.mark()
        if self.region and result['region_id']==self.region['id'] and result['method']==self.method:
            self.result=result
            self.points=True
        self.redraw()
        if self.pages.currentIndex()==5:
            self.records[4].itemAt(0).widget().controller.preview()
        if self.pages.currentIndex()==2:
            self.page(2)
        self.notify(self.t('Result')+'  ·  '+result['region_name'])
        if result is self.result and result['method']=='model' and result['details'].get('detection_filter'):
            def focus_counts():
                if self.result is result and self.pages.currentIndex()==0:
                    self.scroll.ensureWidgetVisible(self.runbtn, 0, 20)
                    bar=self.scroll.verticalScrollBar()
                    bar.setValue(min(bar.maximum(),self.runbtn.y()-12))
            QTimer.singleShot(60,focus_counts)

    def study(self):
        if not self.region:
            return
        plans=self.doc['studies']
        plan=None
        if plans:
            options=[self.t('New study')]+[f'{i+1}   {p["name"]}' for i,p in enumerate(plans)]
            pick,ok=QInputDialog.getItem(self,self.t('Add to study'),self.t('Choose a study'),options,0,False)
            if not ok:
                return
            pos=options.index(pick)
            if pos:
                plan=plans[pos-1]
        if not plan:
            d=QDialog(self)
            d.setWindowTitle(self.t('New study'))
            d.setMinimumWidth(420)
            layout=QVBoxLayout(d)
            name,question=QLineEdit(),QPlainTextEdit()
            name.setMaxLength(100)
            layout.addWidget(label(self.t('Study name'),'section'))
            layout.addWidget(name)
            layout.addWidget(label(self.t('Research question'),'section'))
            layout.addWidget(question)
            layout.addWidget(label(self.t('Draft only. No images are sent.'),'sub'))
            submit=button(self.t('Add to study'),'plus',d.accept,'main')
            submit.setEnabled(False)
            name.textChanged.connect(lambda text: submit.setEnabled(bool(text.strip())))
            layout.addWidget(submit)
            if not d.exec() or not name.text().strip():
                return
            plan=dict(id=ws.uid(),name=name.text().strip(),time=ws.now(),
                      question=question.toPlainText().strip()[:4096],fields=[])
            plans.append(plan)
        if not any(f['region_id']==self.region['id'] for f in plan['fields']):
            plan['fields'].append(ws.snapshot(self.card,self.region))
            self.mark()
        self.page(1,plan['id'])

    def goto(self, field):
        if field.get('engine')=='slide-metadata/1':
            field={k:field[k] for k in ('slide_id','region_id')}
        card=ws.by_id(self.doc['slides'],field['slide_id'])
        try:
            ws.check_source(card)
        except Exception as e:
            self.warn(e)
            return
        self.query.clear()
        if self.activate(card):
            self.page(0)
            if 'method' in field:
                self.method=field['method']
                if self.method=='model':
                    self.model_id=field['details']['manifest']['id']
            self.choose(field['region_id'],focus=True,result=field if 'method' in field else None)

    def export(self, kind, plan=None):
        spec={'regions':('Export regions','regions.geojson','GeoJSON (*.geojson)'),
              'study':('Export draft','study.json','JSON (*.json)'),
              'results':('Export results','results.csv','CSV (*.csv);;JSON (*.json)'),
              'image':('Export image','region.png','PNG (*.png)')}
        title,name,filters=spec[kind]
        path,fmt=QFileDialog.getSaveFileName(self,self.t(title),name,filters)
        if not path:
            return
        try:
            path=str(local_path(path))
            allowed={'regions':('.geojson',),'study':('.json',),'results':('.csv','.json'),'image':('.png',)}
            if not Path(path).suffix:
                path+=('.json' if 'JSON (*.json)' == fmt else allowed[kind][0])
                if Path(path).exists():
                    raise ValueError('Choose a new export name.')
            if Path(path).suffix.lower() not in allowed[kind]:
                raise ValueError('Use the selected file extension.')
            if self.path and Path(path).resolve()==Path(self.path).resolve():
                raise ValueError('Choose a different file to protect the workspace.')
            if kind=='results':
                data=ws.encode(self.doc['results']) if path.lower().endswith('.json') else ws.results_csv(self.doc)
            elif kind=='study':
                data=ws.encode(dict(format='pathadin-study-draft/1',**plan))
            elif kind=='regions':
                data=ws.regions_geojson(self.card)
            else:
                from pathadinai.fields import render
                rect=self.region['rect']
                if max(rect[2:])>8192 or rect[2]*rect[3]>16_777_216:
                    raise ValueError('Choose a smaller region.')
                ws.check_source(self.card)
                buffer=io.BytesIO()
                image=render(self.slide,rect,rect[2:])
                if self.region.get('polygon'):
                    from analysis_engine import _mask
                    mask=_mask(self.region,image.size)
                    from PIL import ImageOps
                    image.paste('white',mask=ImageOps.invert(mask))
                    image.putalpha(mask)
                image.save(buffer,format='PNG')
                ws.check_source(self.card)
                data=buffer.getvalue()
            ws.write(path,data,self.doc)
            self.notify(self.t('Saved'))
        except Exception as e:
            self.warn(e)
