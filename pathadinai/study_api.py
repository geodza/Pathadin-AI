"""Coordinator and blind-reader endpoints. Study images are durable data, not disposable cache."""
import csv
import io
import json
import secrets
import tempfile
import zipfile
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import Field
from .local_jobs import _csv_text
from .study import StudyStore, active, field_by_id
from .study_protocol import Strict, Settings, Freeze, Annotation
from .study_stats import evaluate
from .protocol import canonical, slide_provenance

class Sample(Strict):
    slide_id: str
    patient_id: str = Field(min_length=1,max_length=80)
    case_id: str = Field(default='',max_length=80)
    marker: Literal['Generic','ER','PR','Ki-67','HER2'] = 'Generic'
    organ: str = Field(default='',max_length=120)
    stratum: str = Field(default='',max_length=120)
    region_ids: list[str] = Field(min_length=1,max_length=40)
    count: int = Field(default=2,ge=1,le=200)
    eligibility_confirmed: bool = False

class Exclude(Strict):
    reason: str = Field(min_length=1,max_length=1000)
    replace: bool = True

class Reader(Strict):
    label: str = Field(min_length=1,max_length=80)
    role: Literal['reference','adjudicator'] = 'reference'

class Start(Strict):
    max_attempts: int = Field(ge=1,le=100000)
    concurrency: int = Field(default=2,ge=1,le=4)

class Import(Strict):
    packet: dict

def write_rows(out,rows):
    writer=None
    for row in rows:
        if writer is None:
            writer=csv.DictWriter(out,fieldnames=list(row))
            writer.writeheader()
        writer.writerow({k:_csv_text(v) if isinstance(v,str) else v for k,v in row.items()})


def csv_bytes(rows):
    out=io.StringIO(newline='')
    write_rows(out,rows)
    return out.getvalue().encode('utf-8-sig')


def write_manual_cells(archive,s,origins):
    # Each member gets a fresh iterator. Avoid holding copies of every point
    # and GeoJSON geometry in memory alongside the original annotations.
    fields={f['id']:f for f in s['fields']}
    def points():
        for rid,annotations in s['annotations'].items():
            for fid,a in annotations.items():
                f=fields[fid]
                x,y,w,h=f['rect']
                pw,ph=f['pixels']
                for i,p in enumerate(a['points']):
                    yield dict(reader_id=rid,field_id=fid,cell=i+1,label=p['label'],
                               x_field_px=p['x'],y_field_px=p['y'],
                               x_level0=x+p['x']*w/pw,y_level0=y+p['y']*h/ph,
                               source_id=f['source_id'],**origins[f['source_id']])
    with archive.open('manual-cells.csv','w',force_zip64=True) as raw:
        with io.TextIOWrapper(raw,encoding='utf-8-sig',newline='') as text:
            text.write('')
            write_rows(text,points())
    with archive.open('manual-cells.geojson','w',force_zip64=True) as raw:
        with io.TextIOWrapper(raw,encoding='utf-8',newline='') as text:
            text.write('{"type":"FeatureCollection","coordinate_system":"slide level-zero pixels; top-left origin; group by field/source","sources":')
            text.write(canonical(origins))
            text.write(',"features":[')
            for i,row in enumerate(points()):
                if i:text.write(',')
                coords=[row['x_level0'],row['y_level0']]
                text.write(canonical(dict(type='Feature',geometry=dict(type='Point',coordinates=coords),properties=row)))
            text.write(']}')

def zip_response(stream,name):
    stream.seek(0)
    def chunks():
        try:
            while data:=stream.read(1024*1024):yield data
        finally:stream.close()
    return StreamingResponse(chunks(),media_type='application/zip',headers={'Content-Disposition':f'attachment; filename="{name}"'})

def install(app,data,get_slide,start,base,token):
    store=StudyStore(data/'studies');app.state.study_store=store
    def safe(fn,*args,**kwargs):
        try:return fn(*args,**kwargs)
        except (ValueError,FileNotFoundError) as exc:raise HTTPException(400,str(exc))
    def coordinator(x_pathadinai_token:str=Header(default='')):
        if not secrets.compare_digest(x_pathadinai_token,token):raise HTTPException(403,'Coordinator session required')
    def access(sid,x_study_key:str=Header(default='')):
        try:return store.reader(sid,x_study_key)
        except ValueError:raise HTTPException(403,'Valid reader access key required')
    api=APIRouter(prefix='/api/studies',dependencies=[Depends(coordinator)])

    @app.get('/study',response_class=HTMLResponse)
    def page():return (base/'static/study.html').read_text(encoding='utf-8').replace('__SESSION_TOKEN__',token)

    @app.get('/study/reader',response_class=HTMLResponse)
    def reader_page():return (base/'static/study-reader.html').read_text(encoding='utf-8')

    @api.get('')
    def studies():return [dict(id=s['id'],name=s['settings']['name'],role=s['settings']['dataset_role'],fields=len(active(s)),frozen=s['frozen']) for s in store.iter_studies(skip_invalid=True)]

    @api.post('')
    def create(body:Settings):return store.public(safe(store.create,body.model_dump()))

    @api.get('/{sid}')
    def status(sid:str):return store.public(safe(store.load,sid))

    @api.post('/{sid}/sample')
    def sample(sid:str,body:Sample):
        path=data/'regions'/body.slide_id/'latest.json'
        # get_slide validates the registry ID before any path read.
        slide=get_slide(body.slide_id)
        if not path.exists():raise HTTPException(400,'Save eligible polygons in the IHC workspace first')
        regions=json.loads(path.read_text(encoding='utf-8'))
        return store.public(safe(store.add_source,sid,slide,body.model_dump(),regions))

    @api.post('/{sid}/fields/{fid}/exclude')
    def exclude(sid:str,fid:str,body:Exclude):
        s=safe(store.load,sid);f=safe(field_by_id,s,fid)
        source=next(x for x in s['sources'] if x['id']==f['source_id'])
        return store.public(safe(store.exclude,sid,fid,body.reason,get_slide(source['slide_id']) if body.replace else None))

    @api.get('/{sid}/fields/{fid}.png')
    def image(sid:str,fid:str):return Response(safe(store.image,safe(store.load,sid),fid),media_type='image/png')

    @api.post('/{sid}/freeze')
    def freeze(sid:str,body:Freeze):return store.public(safe(store.freeze,sid,body.model_dump()))

    @api.post('/{sid}/readers')
    def add_reader(sid:str,body:Reader):return safe(store.add_reader,sid,body.label,body.role)

    @api.post('/{sid}/import')
    def import_readings(sid:str,body:Import):
        packet=body.packet
        if not isinstance(packet.get('annotations'),dict) or len(packet['annotations'])>5000:raise HTTPException(400,'Invalid reader return file')
        safe(store.import_readings,sid,packet.get('key',''),packet)
        return store.public(store.load(sid))

    @api.post('/{sid}/lock-reference')
    def lock(sid:str):return store.public(safe(store.lock_reference,sid))

    @api.post('/{sid}/start')
    def run(sid:str,body:Start):
        safe(store.begin,sid,body.max_attempts);start(store.run(sid,body.concurrency));return {'started':True}

    @api.post('/{sid}/pause')
    def pause(sid:str):
        store.cancelled.add(sid);return {'note':'Active responses are saved; unsent fields remain pending. Retry backoff can be interrupted.'}

    @api.get('/{sid}/comparison')
    def comparison(sid:str):return safe(evaluate,safe(store.load,sid))

    @api.get('/{sid}/readers/{rid}/package')
    def package(sid:str,rid:str):
        s=safe(store.load,sid);r=next((r for r in s['readers'] if r['id']==rid),None)
        if not r:raise HTTPException(404,'Reader not found')
        view=safe(store.reader_view,s,r);view['key']=r['key'];view['offline']=True
        raw=canonical(view).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
        html=(base/'static/study-reader.html').read_text(encoding='utf-8')
        html=html.replace('/static/study.css','study.css').replace('/static/study-reader.js','study-reader.js')
        html=html.replace('<!-- STUDY_PACKET -->','<script>window.STUDY_PACKET='+raw+';</script>')
        out=tempfile.SpooledTemporaryFile(max_size=8*1024*1024)
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('START READING.html',html)
            for name in ('study.css','study-reader.js'):z.write(base/'static'/name,name)
            for f in view['fields']:z.writestr('images/'+f['id']+'.png',safe(store.image,s,f['id']))
            z.writestr('READ ME.txt','Extract this entire ZIP. Open START READING.html in a browser.\nThis package is assigned to one reader. Do not share answers with other readers.\nMark cells or score HER2, then Lock reading for each field. Export answers regularly as backup.\nReturn the final answers JSON to the coordinator. No installation or API key is needed.\nKeep the images folder beside the HTML file. Do not move files while reading.\nLocal browser drafts are not a backup; use Export answers.\n')
        return zip_response(out,'Pathadin-reader-'+rid[:8]+'.zip')

    @api.get('/{sid}/export')
    def export(sid:str):
        s=safe(store.load,sid,full=True);stats=safe(evaluate,s)
        clean={**s,'readers':[{k:v for k,v in r.items() if k!='key'} for r in s['readers']]}
        out=tempfile.SpooledTemporaryFile(max_size=8*1024*1024)
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('study.json',canonical(clean));z.writestr('comparison.json',canonical(stats))
            z.writestr('results.csv',csv_bytes(stats['rows']))
            # One archive may contain several reader types. Bind coordinates to
            # the field's own source without exposing patient or file names.
            origins={src['id']:slide_provenance(src) for src in s['sources']}
            z.writestr('fields.csv',csv_bytes([dict(field_id=f['id'],patient_id=f['patient_id'],case_id=f['case_id'],marker=f['marker'],
                stratum=f['stratum'],x=f['rect'][0],y=f['rect'][1],width=f['rect'][2],height=f['rect'][3],
                output_width=f['pixels'][0],output_height=f['pixels'][1],sha256=f['sha256'],excluded=f['excluded'],
                exclusion_reason=f.get('exclusion_reason',''),replaces=f.get('replaces',''),
                source_id=f['source_id'],**origins[f['source_id']]) for f in s['fields']]))
            write_manual_cells(z,s,origins)
            for revision in (store.folder(sid)/'annotations').glob('*.json'):
                z.write(revision,'annotation-revisions/'+revision.name)
            for f in s['fields']:z.writestr('images/'+f['id']+'.png',safe(store.image,s,f['id']))
            z.writestr('ANALYSIS.txt',stats['method']+'\nOriginal and failed responses are retained in study.json. Repeats are independent requests, never cached answers.\nRun the bundled study-analysis.py against this extracted study.json to reproduce comparison.json.\nCosts are estimates using optional user-supplied prices, not invoices.\n')
        return zip_response(out,'Pathadin-study-'+sid[:8]+'.zip')

    app.include_router(api)

    @app.get('/api/study-reader/{sid}')
    def reader_status(sid:str,auth=Depends(access)):
        s,r=auth;return safe(store.reader_view,s,r)

    @app.get('/api/study-reader/{sid}/fields/{fid}.png')
    def reader_image(sid:str,fid:str,auth=Depends(access)):
        s,r=auth
        if fid not in r['order']:raise HTTPException(403,'Field not assigned')
        return Response(safe(store.image,s,fid),media_type='image/png')

    @app.post('/api/study-reader/{sid}/fields/{fid}')
    def reading(sid:str,fid:str,body:Annotation,auth=Depends(access)):
        s,r=auth;return safe(store.annotate,sid,r['key'],fid,body.model_dump())
