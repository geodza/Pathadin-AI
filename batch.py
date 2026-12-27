"""A single local queue. A stopped batch keeps each completed field independently."""
from copy import deepcopy
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import QProgressBar
import workspace as ws
import analysis_engine as ae
from appearance import box,label,button,clear,rule


class Batch(QThread):
    item=Signal(int,object,str)
    tiles=Signal(int,int)
    def __init__(self,tasks,protocol):
        super().__init__()
        self.tasks=tasks
        self.protocol=deepcopy(protocol)
        self.cursor=0

    def run(self):
        for i,task in enumerate(self.tasks):
            if self.isInterruptionRequested():break
            try:
                run=ae.execute
                if self.protocol['mode']=='workflow':
                    from workflows import execute
                    run=execute
                output=run(task,self.protocol,self.isInterruptionRequested,self.tiles.emit)
                self.item.emit(i,output,'')
            except InterruptedError:
                break
            except Exception as e:
                self.item.emit(i,None,(str(e) or type(e).__name__)[:1000])


def start(win,p,tasks):
    if not win.idle():return
    if not tasks:return
    pending={t['region']['id']:t for t in tasks}
    for task in pending.values():
        card=ws.by_id(win.doc['slides'],task['card']['id'])
        if card is None:raise ValueError('Slide removed from this workspace.')
        r=task['region']
        if not ws.by_id(card['regions'],r['id']):
            if r['rect']!=[0,0,*card['info']['dimensions']]:raise ValueError('Missing field.')
            card['regions'].append(deepcopy(r))
    job=Batch(tasks,p)
    win.job=job
    win.run_state=state=dict(id=ws.uid(),name=p['name'],time=ws.now(),status='Running…',
        protocol=deepcopy(p),planned=len(tasks),completed=0,errors=[],outputs=[],inputs=[])
    for task in tasks:
        state['inputs'].append(dict(slide=task['card']['id'],region=task['region']['id'],model=task['model']))
    win.doc.setdefault('runs',[]).append(state)
    win.mark()
    job.item.connect(win.batch_item)
    job.tiles.connect(win.tile_progress)
    job.finished.connect(win.batch_finished)
    win.page(2)
    win.redraw()
    job.start()


def item(win,i,out,error):
    state=win.run_state
    t=win.job.tasks[i]
    region=t['region']
    if not error:
        rows=out if isinstance(out,list) else [out]
        for r in rows:r['batch_id']=state['id']
        state['outputs'].extend(r['id'] for r in rows)
        state['completed']=i+1
        win.doc['results'].extend(rows)
        try:
            ws.validate(win.doc)
            ws.ensure_room(win.doc)
        except Exception as e:
            del win.doc['results'][-len(rows):]
            del state['outputs'][-len(rows):]
            error=str(e) or 'Could not validate this result.'
    if error:
        state['errors'].append(dict(index=i,slide=t['card']['name'],region=region['name'],message=error))
    state['completed']=i+1
    win.mark()
    win.notify(f"{state['name']}   {i+1} / {state['planned']}")
    if win.pages.currentIndex()==2:
        win.batch_progress.setValue(i+1)


def tile_progress(win,i,n):
    win.notify(f"{win.t('Tiles')}   {i} / {n}")


def finished(win):
    job,win.job=win.job,None
    state=win.run_state
    job.deleteLater()
    state['status']='Stopped' if state['completed']<state['planned'] else ('Review errors' if state['errors'] else 'Finished')
    win.mark()
    win.redraw()
    current=win.pages.currentIndex()
    if current in (2,4):win.page(current)
    if current==5:
        win.records[4].itemAt(0).widget().controller.preview()
    win.notify(win.t(state['status'])+'   ·   '+state['name'])


def retry(win,state):
    try:
        proto=state['protocol']
        indexes=[i['index'] for i in state['errors']]+list(range(state['completed'],state['planned']))
        tasks=[]
        for i in indexes:
            raw=state['inputs'][i]
            c=ws.by_id(win.doc['slides'],raw['slide'])
            r=ws.by_id(c['regions'],raw['region']) if c else None
            if not r:raise ValueError('Missing field.')
            if proto['mode']=='workflow':
                tasks.append((c,r))
                continue
            p=dict(proto,scope='selection',models=[raw['model']] if raw['model'] else [])
            candidate=ae.prepare(win.doc,c,r,p)[0]
            tasks.append(candidate)
        if proto['mode']=='workflow':
            from workflows import prepare
            tasks=prepare(win.doc,None,None,proto,retry=tasks)
        start(win,proto,tasks)
    except Exception as exc:
        win.warn(exc)


def build_activity(win):
    from records import build_records
    page,layout=box('v')
    runs=win.doc.get('runs',[])
    if runs:
        state=runs[-1]
        top,row=box('h',(32,14,32,14),14,'shelf')
        row.addWidget(label(win.short(state['name'],240),'section'))
        status=state['status']
        if status=='Running…' and not isinstance(win.job,Batch):status='Stopped'
        row.addWidget(label(win.t(status),'tag'))
        bar=QProgressBar()
        bar.setMaximum(state['planned'])
        bar.setValue(state['completed'])
        bar.setFormat('%v / %m')
        bar.setFixedHeight(20)
        win.batch_progress=bar
        row.addWidget(bar,1)
        if isinstance(win.job,Batch):
            row.addWidget(button(win.t('Stop after field'),None,win.job.requestInterruption,'outline'))
        elif status!='Finished':
            row.addWidget(button(win.t('Retry unfinished'),'activity',lambda:retry(win,state),'outline'))
        if state['errors']:
            row.addWidget(button(str(len(state['errors']))+'  '+win.t('Errors'),'info',
                                 lambda:win.details('Errors',state['errors']),'outline'))
        if state['outputs']:
            def open_last():
                result=ws.by_id(win.doc['results'],state['outputs'][-1])
                if result:win.goto(result)
            row.addWidget(button(win.t('Open region'),'region',open_last,'main'))
            if state['protocol']['output']=='report':
                def report():
                    from batch_report import export_report
                    export_report(win,state)
                row.addWidget(button(win.t('PDF report'),'export',report,'outline'))
        row.addWidget(button(win.t('Details'),'list',lambda:win.details('Activity',list(reversed(runs)))))
        layout.addWidget(top)
        layout.addWidget(rule())
    layout.addWidget(build_records(win,2),1)
    return page
