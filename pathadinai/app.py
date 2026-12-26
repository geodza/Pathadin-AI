import asyncio
import copy
from collections import OrderedDict
import threading
registry_lock = threading.RLock()

import io

import json

import os

import secrets

import subprocess

import sys

import uuid

import base64

from pathlib import Path

from dotenv import load_dotenv



BASE = Path(__file__).resolve().parent.parent

load_dotenv(BASE/'.env')



from fastapi import FastAPI, HTTPException, Request

from fastapi.responses import HTMLResponse, Response, JSONResponse

from fastapi.staticfiles import StaticFiles

from starlette.middleware.trustedhost import TrustedHostMiddleware

from pydantic import BaseModel, Field

from typing import Literal

from typing import Annotated

from .slide import Slide, OPENSLIDE_ERROR
from .isyntax_reader import reader_status as isyntax_status
from .sources import ISYNTAX, path_key, primary_signature, resolve_path, source_signature

from .engine import Engine

from .adapters import configured

from .protocol import system_prompt

from .tissue_mask import MaskConflict, MaskStore



app = FastAPI(title='Pathadin AI · WSI research', docs_url=None, redoc_url=None)

app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])

app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')

TOKEN = secrets.token_urlsafe(32)

DATA = Path(os.environ.get('PATHADINAI_DATA',str(BASE/'data')))

engine = Engine(DATA/'runs')

mask_store = MaskStore(DATA/'masks')

slides = OrderedDict()
MAX_OPEN_SLIDES = 6
MAX_RASTER_BYTES = 256 * 1024**2

tasks = set()

registry_file = DATA/'slides.json'

REGISTRY_RECOVERY = (
    'Cannot read slides.json. New slide registrations are paused to protect saved links. '
    'Close Pathadin and restore slides.json from a backup in the data folder, '
    'or rename the damaged file to start a new list. Then restart Pathadin.'
)


def load_registry(path):
    try:
        records = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(records, dict):
            raise ValueError('Invalid slide list')
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError, RecursionError):
        return {}, REGISTRY_RECOVERY
    # Keep readable entries available, but never save a partial list over the original.
    def readable(value):
        return isinstance(value,str) and value.strip() and '\x00' not in value
    valid = {sid:record for sid,record in records.items() if isinstance(record,dict)
             and readable(record.get('name')) and readable(record.get('path'))}
    return valid, REGISTRY_RECOVERY if len(valid) != len(records) else None


registry, registry_warning = load_registry(registry_file)



@app.middleware('http')

async def local_only(request: Request, call_next):

    if (request.method not in {'GET','HEAD','OPTIONS'} or request.url.path.startswith('/api/he/')) and not request.url.path.startswith(('/api/study-reader/','/api/he-reader/')) and not secrets.compare_digest(request.headers.get('x-pathadinai-token',''),TOKEN):

        return JSONResponse({'detail':'Local session token required'},status_code=403)

    if request.method=='POST' and getattr(app.state,'folder_queue_active',lambda:False)() and (request.url.path in {'/api/prepare','/api/context/preview'} or request.url.path.endswith('/start') or request.url.path.endswith('/repair-batches') or request.url.path=='/api/cache/clear'):
        return JSONResponse({'detail':'A folder queue is active. Pause it and wait for the current slide before starting other work.'},status_code=409)
    response = await call_next(request)

    response.headers['X-Content-Type-Options'] = 'nosniff'

    response.headers['Referrer-Policy'] = 'no-referrer'

    if request.url.path.startswith(('/protocols','/api/he/','/he-reader/','/api/he-reader/')) or request.url.path in {'/','/static/app.js','/static/style.css','/static/workspace.js'}:

        response.headers['Cache-Control'] = 'no-store'

    return response



def start(coro):

    task = asyncio.create_task(coro)

    tasks.add(task)

    task.add_done_callback(tasks.discard)



def _remember(sid, slide):
    # Evict only the cache reference. Active jobs retain their own slide object.
    slides[sid] = slide
    slides.move_to_end(sid)
    def memory():
        return sum(4 * s.dimensions[0] * s.dimensions[1] for s in slides.values()
                   if s.raster is True)
    while len(slides) > 1 and (len(slides) > MAX_OPEN_SLIDES or memory() > MAX_RASTER_BYTES):
        slides.popitem(last=False)


def _check_source(record, *, cached_tile=False):
    path = Path(record['path'])
    expected = record.get('source_signature')
    if not expected:
        # Legacy registrations without a signature are still readable.
        return
    try:
        # Never walk a large MRXS companion folder once per displayed tile.
        if cached_tile:
            changed = primary_signature(path) != expected[:2]
        else:
            changed = source_signature(path) != expected
    except OSError as exc:
        raise HTTPException(404,'The original slide or its companion files are unavailable.') from exc
    if changed:
        raise HTTPException(409,'Slide changed. Register the slide again before continuing.')


def get_slide(sid, *, tile=False):
    record = registry.get(sid)
    if record is None:
        raise HTTPException(404,'Unknown slide')
    with registry_lock:
        cached = slides.get(sid)
        if cached is not None:
            slides.move_to_end(sid)
    _check_source(record, cached_tile=tile and cached is not None)
    if cached is not None:
        return cached
    with registry_lock:
        if sid not in slides:
            try:
                slide = Slide(record['path'],record.get('manual_mpp'))
            except Exception as exc:
                raise HTTPException(400,str(exc)) from exc
            _check_source(record)
            _remember(sid,slide)
        return slides[sid]


def get_job(jid):

    try: return engine.get(jid)

    except KeyError: raise HTTPException(404,'Unknown run')



@app.get('/',response_class=HTMLResponse)

def index():

    return (BASE/'static'/'index.html').read_text(encoding='utf-8').replace('__SESSION_TOKEN__',TOKEN)



def is_research_fixture(entry):
    path = entry.get('path')
    return bool(path) and Path(path).is_relative_to(DATA / 'he-research' / 'fixtures')


def registered_slides():
    with registry_lock:
        return [{'id':sid,'name':v['name']} for sid,v in registry.items() if not is_research_fixture(v)]


@app.get('/api/config')

def config():

    return {'providers':configured(),'openslide_error':OPENSLIDE_ERROR,'isyntax':isyntax_status(),

            'slides':registered_slides(), 'registry_warning':registry_warning,

            'runs':[{'id':j['id'],'organ':j['organ'],'status':j['status'],'created_at':j['created_at'],

                     'slide_id':j['slide_id']} for j in sorted(engine.jobs.values(),key=lambda j:j['created_at'],reverse=True)]}



class OpenInput(BaseModel):

    path: str = Field(min_length=1)

    manual_mpp: tuple[float,float] | None = None



@app.post('/api/slides')

def open_slide(body:OpenInput):
    if body.manual_mpp and any(not 0.001 <= v <= 100 for v in body.manual_mpp):
        raise HTTPException(400,'Manual MPP values must be finite and between 0.001 and 100')
    manual = list(body.manual_mpp) if body.manual_mpp else None
    try:
        source = resolve_path(body.path)
        before = source_signature(source)
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(400,str(exc)) from exc
    key = path_key(source)
    with registry_lock:
        sid = next((i for i in reversed(registry)
                    if path_key(registry[i].get('path')) == key
                    and registry[i].get('manual_mpp') == manual
                    and registry[i].get('source_signature') == before), None)
        if sid is not None and sid in slides:
            slides.move_to_end(sid)
            return {'id':sid,'name':registry[sid]['name'],**slides[sid].info()}
        if sid is None and registry_warning:
            raise HTTPException(409,registry_warning)
        try:
            slide = Slide(source, manual)
        except Exception as exc:
            raise HTTPException(400,str(exc)) from exc
        try:
            after = primary_signature(source)
        except OSError as exc:
            raise HTTPException(404,'The original slide became unavailable while opening.') from exc
        if after != before[:2] or (source.suffix.lower() == ISYNTAX and slide.handle.stamp != after):
            raise HTTPException(409,'Slide changed while opening. Try again when the file is complete.')
        if sid is None:
            sid = uuid.uuid4().hex
            record = {'path':slide.path,'manual_mpp':manual,'name':source.name,'source_signature':before}
            registry_file.parent.mkdir(parents=True,exist_ok=True)
            temp = registry_file.with_suffix('.tmp')
            # Only publish the new ID after the registry is safely on disk.
            temp.write_text(json.dumps({**registry,sid:record}),encoding='utf-8')
            temp.replace(registry_file)
            registry[sid] = record
        _remember(sid,slide)
        return {'id':sid,'name':registry[sid]['name'],**slide.info()}


@app.post('/api/browse')

async def browse():

    def choose():

        try:

            result = subprocess.run([sys.executable,'-m','pathadinai.picker'],cwd=BASE,capture_output=True,timeout=180,

                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)

            if result.returncode: raise ValueError('File picker could not start. Paste the full WSI path instead.')

            data = json.loads(result.stdout.decode('utf-8'))

            if data.get('error'): raise ValueError(data['error'])

            return data['path']

        except subprocess.TimeoutExpired: raise ValueError('File picker timed out')

    try: return {'path':await asyncio.to_thread(choose)}

    except ValueError as exc: raise HTTPException(400,str(exc))



@app.get('/api/slides/{sid}')

def slide_info(sid:str): return {'id':sid,'name':registry.get(sid,{}).get('name'),**get_slide(sid).info()}



@app.get('/api/slides/{sid}/slide.dzi')

def dzi(sid:str): return Response(get_slide(sid).dzi(),media_type='application/xml')



@app.get('/api/slides/{sid}/slide_files/{level}/{coord}.jpeg')

def dz_tile(sid:str,level:int,coord:str):

    try:

        col,row = map(int,coord.split('_'))

        im = get_slide(sid,tile=True).deepzoom_tile(level,col,row)

        buffer = io.BytesIO()

        im.convert('RGB').save(buffer,'JPEG',quality=90)

        return Response(buffer.getvalue(),media_type='image/jpeg',headers={'Cache-Control':'private, max-age=3600'})

    except (ValueError,KeyError): raise HTTPException(404,'Invalid deep zoom tile')



class FieldSettings(BaseModel):

    second_pass: Literal[5,10] | None = None

    mode: Literal['physical','relative','magnification'] = 'physical'

    size: float = Field(default=500,gt=0,le=2000)

    output_edge: Literal[0,256,512,768,1024,2048] = 1024

    overlap: float = Field(default=0,ge=0,le=0.3)

    detail: bool = True

    batch_size: int = Field(default=4,ge=1,le=16)



class PrepareInput(BaseModel):

    additional_context: str = Field(default="",max_length=6000)

    field_settings: FieldSettings | None = None

    preview_plan_hash: str | None = None

    slide_id: str

    organ: str = Field(default='',max_length=120)

    menu: Literal['open','uterine'] = 'open'

    target_mpp: Literal['native'] | Annotated[float, Field(ge=0.1,le=8)] = 'native'

    batch_size: int = Field(default=8,ge=1,le=16)

    filter_blank: bool = True

    mask_revision: str | None = Field(default=None,pattern=r'^[0-9a-f]{32}$')



@app.post('/api/slides/{sid}/mask/generate')

def generate_mask(sid:str):

    try: return mask_store.generate(sid,get_slide(sid)).metadata
    except MaskConflict as exc: raise HTTPException(409,str(exc))
    except (ValueError,OSError) as exc: raise HTTPException(400,str(exc))



def load_mask(sid,revision=None):

    get_slide(sid)

    try: return mask_store.load(sid,revision)

    except FileNotFoundError: raise HTTPException(404,'No saved tissue mask')

    except ValueError as exc: raise HTTPException(400,str(exc))



@app.get('/api/slides/{sid}/mask')

def mask_info(sid:str,revision:str|None=None):

    return load_mask(sid,revision).metadata



@app.get('/api/slides/{sid}/mask.png')

def mask_image(sid:str,revision:str|None=None):

    return Response(load_mask(sid,revision).display_png(),media_type='image/png',headers={'Cache-Control':'no-store'})



class MaskReviewInput(BaseModel):

    revision: str = Field(pattern=r'^[0-9a-f]{32}$')

    png_base64: str = Field(max_length=24_000_000)



@app.post('/api/slides/{sid}/mask/review')

def review_mask(sid:str,body:MaskReviewInput):

    get_slide(sid)

    try: return mask_store.review(sid,body.revision,body.png_base64).metadata

    except FileNotFoundError: raise HTTPException(404,'Mask revision not found')
    except MaskConflict as exc: raise HTTPException(409,str(exc))

    except (ValueError,OSError) as exc: raise HTTPException(400,str(exc))



@app.post('/api/prepare')

async def prepare_run(body:PrepareInput):

    if is_research_fixture(registry.get(body.slide_id, {})):
        raise HTTPException(400,'Use the offline exercise for generated research slides.')

    slide = await asyncio.to_thread(get_slide,body.slide_id)

    if not all(slide.mpp) and not (body.field_settings and body.field_settings.mode=='relative' and body.target_mpp == 'native'):
        raise HTTPException(400,'Missing MPP: reopen with manual calibration for physical fields')

    if body.target_mpp != 'native' and body.target_mpp < max(slide.mpp): raise HTTPException(400,'Target is finer than native resolution. Choose a coarser MPP; upsampling is not new detail.')

    tissue_mask = None

    if body.mask_revision:

        tissue_mask = await asyncio.to_thread(load_mask,body.slide_id,body.mask_revision)

        if not tissue_mask.metadata['reviewed']: raise HTTPException(400,'Review and save the tissue mask before preparation')

        if tissue_mask.metadata['slide_dimensions'] != list(slide.dimensions): raise HTTPException(400,'Mask belongs to different slide dimensions')

    planned = None
    if body.field_settings:

        from .fields import plan

        settings=body.field_settings.model_dump()

        if settings['mode']=='relative' and settings['size']>100:raise HTTPException(400,'Percentage must be at most 100')

        try: planned=await asyncio.to_thread(plan,slide,settings,tissue_mask)

        except ValueError as exc:raise HTTPException(400,str(exc))

        if body.preview_plan_hash!=planned['plan_hash']:raise HTTPException(400,'Preview these field settings before preparing')

    jid = engine.new(body.slide_id,body.organ.strip(),body.menu,body.target_mpp,body.batch_size,body.filter_blank)

    engine.set_context(jid,body.additional_context)

    engine.jobs[jid]['settings']['mask_revision'] = body.mask_revision

    if body.field_settings:engine.jobs[jid]['settings']['field_settings']=body.field_settings.model_dump()

    start(asyncio.to_thread(engine.prepare,jid,slide,tissue_mask,field_plan=planned))

    return {'id':jid}



class ModelInput(BaseModel):

    provider: Literal['openai','anthropic','gemini']

    model: str = Field(min_length=1,max_length=180,pattern=r'^[a-zA-Z0-9._:/-]+$')



class RunInput(BaseModel):

    additional_context: str | None = Field(default=None,max_length=6000)

    concurrency: int = Field(default=1,ge=1,le=4)

    reuse_completed: bool = True

    models: list[ModelInput] = Field(min_length=1,max_length=8)

    max_calls: int = Field(default=500,ge=1,le=100000)

    max_output_tokens: int = Field(default=8000,ge=1000,le=32000)



@app.post('/api/runs/{jid}/start')

async def run(jid:str,body:RunInput):

    job = get_job(jid)

    if job['status'] not in {'prepared','partial','cancelled','interrupted','complete'} or 'manifest' not in job:

        raise HTTPException(409,'Run must have a prepared bundle and no active work')

    if job.get('cache_cleared'): raise HTTPException(409,'Cached images were cleared. Prepare a new run; saved reports remain available.')

    models = [m.model_dump() for m in body.models]

    if len({(m['provider'],m['model']) for m in models}) != len(models): raise HTTPException(400,'Duplicate model selection')

    for m in models:

        if not configured()[m['provider']]['configured']:

            raise HTTPException(400,'Missing API key: '+m['provider'])

    try:
        engine.check_budget(job,models,body.max_calls,body.reuse_completed,body.additional_context)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc

    old = engine.jobs[jid]

    if old.get('max_output_tokens') and old['max_output_tokens'] != body.max_output_tokens:

        raise HTTPException(400,'Output token setting is frozen on resume. Prepare a new run to change it.')

    if body.additional_context is not None:
        engine.set_context(jid,body.additional_context)

    old['status'] = 'running'

    start(engine.run(jid,models,body.max_calls,body.max_output_tokens,body.concurrency,body.reuse_completed))

    return {'id':jid}



@app.get('/api/runs/{jid}')

def run_info(jid:str, known_manifest:str|None=None):
    """Snapshot only what the viewer needs. Full histories remain in the export."""
    with engine.lock:
        current = engine.jobs.get(jid)
        if current is None:
            raise HTTPException(404,'Unknown run')
        job = dict(current)
        job['previous_context_count'] = len(job.pop('context_history',[]))
        manifest = job.pop('manifest',None)
        if manifest and known_manifest and known_manifest == manifest.get('fingerprint'):
            job['unchanged_manifest'] = known_manifest
        job['models'] = []
        for original in list(current['models']):
            result = dict(original)
            for key in ('geojson','failed_call_history','previous_runs'):
                result.pop(key,None)
            calls = list(result.pop('calls',{}).values())
            result['call_count'] = len(calls)
            result['completed_calls'] = sum(bool(c.get('read')) for c in calls)
            result['usage'] = [c['usage'] for c in calls if c.get('usage')]
            job['models'].append(result)
        snapshot = copy.deepcopy(job)
    # Prepared manifests are immutable and can be large.
    if manifest and 'unchanged_manifest' not in snapshot:
        snapshot['manifest'] = manifest
    return snapshot


@app.post('/api/runs/{jid}/cancel')

def cancel(jid:str):

    get_job(jid)

    engine.cancel(jid)

    return {'status':'cancellation requested; an in-flight request may finish'}



@app.get('/api/runs/{jid}/export')

def export(jid:str):

    job = get_job(jid)

    job['system_prompt'] = next((m['system_prompt'] for m in job['models'] if m.get('system_prompt')),system_prompt(job['menu']))

    if job.get('manifest',{}).get('tissue_mask'):

        job['tissue_mask_png_base64'] = base64.b64encode((engine.root/jid/'bundle'/'tissue-mask.png').read_bytes()).decode('ascii')

    return JSONResponse(job,headers={'Content-Disposition':f'attachment; filename="pathadin-ai-{jid[:8]}.json"'})



@app.get('/api/runs/{jid}/geojson/{index}')

def export_geojson(jid:str,index:int):

    job = get_job(jid)

    if not 0 <= index < len(job['models']): raise HTTPException(404,'Unknown model')

    result = job['models'][index]

    if 'geojson' not in result: raise HTTPException(409,'Annotations available after successful synthesis')

    return JSONResponse(result['geojson'],headers={'Content-Disposition':f'attachment; filename="pathadin-ai-{jid[:8]}-model{index}.geojson"'})



@app.post('/api/models/openai')

async def available_openai_models():

    import httpx

    key = os.environ.get('OPENAI_API_KEY')

    if not key: raise HTTPException(400,'Configure your OpenAI API key first')

    try:

        async with httpx.AsyncClient(timeout=20) as client:

            response = await client.get('https://api.openai.com/v1/models',headers={'Authorization':'Bearer '+key})

        if response.is_error: raise HTTPException(502,f'OpenAI model list returned HTTP {response.status_code}')

        rows = sorted(response.json().get('data',[]),key=lambda m:m.get('created',0),reverse=True)

        return {'models':[m['id'] for m in rows], 'note':'Account models, newest creation date first; image support is not provided by this endpoint.'}

    except httpx.HTTPError: raise HTTPException(502,'Could not reach OpenAI model list; retry or enter an ID manually')



class PreviewInput(BaseModel):

    pass_id: Literal['primary','architecture'] = 'primary'

    slide_id: str

    field_settings: FieldSettings

    mask_revision: str | None = None

    batch_index: int = Field(default=-1,ge=-1)



@app.post('/api/v2/preview')

def preview_fields(body:PreviewInput):

    from .fields import plan,field_images,locator,central_batch

    slide=get_slide(body.slide_id)

    mask=load_mask(body.slide_id,body.mask_revision) if body.mask_revision else None

    if mask and (not mask.metadata['reviewed'] or mask.metadata['slide_dimensions']!=list(slide.dimensions)):

        raise HTTPException(400,'Save and review a mask for this image first')

    settings=body.field_settings.model_dump()

    if settings['mode']=='relative' and settings['size']>100:raise HTTPException(400,'Percentage must be at most 100')

    try:

        planned=plan(slide,settings,mask)

        index=central_batch(planned,mask,body.pass_id) if body.batch_index<0 else min(body.batch_index,len(planned['batches'])-1)

        selected=[f for f in planned['fields'] if f['id'] in planned['batches'][index]]

        from .slide import png

        overview = slide.overview(1024)
        images=[('overview',png(overview)),('locator',locator(slide,selected,overview))]

        for f in selected:images.extend(field_images(slide,f))

        from .packing import LIMIT, encoded_size
        encoded_bytes=sum(encoded_size(len(data)) for _,data in images)

        return {'passes':planned.get('passes',[]),'plan_hash':planned['plan_hash'],'batch_index':index,'batch_count':len(planned['batches']),

                'field_count':len(planned['fields']),'planned_calls':planned['planned_calls'],'fields':selected,

                'payload_ok':encoded_bytes<=LIMIT,'encoded_bytes':encoded_bytes,

                'images':[{'id':tid,'png_base64':base64.b64encode(data).decode(),'sha256':__import__('hashlib').sha256(data).hexdigest()} for tid,data in images]}

    except ValueError as exc:raise HTTPException(400,str(exc))



@app.get('/api/runs/{jid}/batch/{index}')

def preview_saved(jid:str,index:int):

    from .bundle import verify_images

    job=get_job(jid);manifest=job.get('manifest')
    if job.get('cache_cleared'):raise HTTPException(409,'Image cache cleared. Prepare a new run to preview images.')

    if not manifest or not 0<=index<len(manifest['batches']):raise HTTPException(404,'Batch not found')

    ids=manifest['batches'][index]

    try:images=verify_images(engine.root/jid/'bundle',manifest,ids)

    except (OSError,ValueError) as exc:raise HTTPException(400,str(exc))

    return {'batch_index':index,'batch_count':len(manifest['batches']),'fields':[t for t in manifest['tiles'] if t['id'] in ids],

            'images':[{'id':tid,'png_base64':base64.b64encode(data).decode(),'sha256':__import__('hashlib').sha256(data).hexdigest()} for tid,data in images]}



@app.get('/api/runs/{jid}/tiles.zip')

def export_tiles(jid:str):

    import tempfile,zipfile

    from fastapi.responses import FileResponse

    from starlette.background import BackgroundTask

    job=get_job(jid);m=job.get('manifest')

    if not m:raise HTTPException(409,'Prepare fields first')
    if job.get('cache_cleared'):raise HTTPException(409,'Image cache cleared. Prepare a new run to export images.')

    from .bundle import BundleIndex

    folder=engine.root/jid/'bundle'

    tmp=tempfile.NamedTemporaryFile(suffix='.zip',delete=False);path=Path(tmp.name);tmp.close()

    try:

        with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as archive:

            archive.writestr('manifest.json',__import__('json').dumps(m))

            index=BundleIndex(m)
            seen=set()

            for ids in m['batches']:

                for tid,data in index.verify(folder,ids):

                    if tid not in seen:archive.writestr(tid+'.png',data);seen.add(tid)

    except (OSError,ValueError) as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(409,'The image bundle is unavailable or changed. Prepare it again.') from exc
    except Exception:

        path.unlink(missing_ok=True);raise

    return FileResponse(path,filename=f'pathadin-{jid[:8]}-tiles.zip',background=BackgroundTask(path.unlink,missing_ok=True))



from .workspace import install as install_workspace

install_workspace(app,get_slide,get_job,engine,DATA,start,configured)

from .ihc_api import install as install_ihc
install_ihc(app,DATA,get_slide,mask_store,start)

from .study_api import install as install_study
install_study(app,DATA,get_slide,start,BASE,TOKEN)



@app.post('/api/runs/{jid}/repair-batches')

def repair_batches(jid:str):

    import shutil

    from .packing import repack

    from .engine import synthesis_calls

    original=get_job(jid)

    if original['status'] in {'running','queued','preparing'}:raise HTTPException(409,'Stop the current run before repairing batches')

    if not original.get('manifest',{}).get('field_settings'):raise HTTPException(400,'Select a prepared architectural-field run')

    if original.get('cache_cleared'):raise HTTPException(409,'Image cache cleared. Prepare a new run before repairing batches.')
    manifest=original['manifest']

    from .protocol import digest

    if digest({k:v for k,v in manifest.items() if k!='fingerprint'})!=manifest['fingerprint']:raise HTTPException(400,'Manifest fingerprint mismatch')

    nid=engine.new(original['slide_id'],original['organ'],original['menu'],original['settings']['target_mpp'],original['settings']['batch_size'],original['settings']['filter_blank'])

    new=engine.jobs[nid];new['settings']=copy.deepcopy(original['settings']);new['parent_run_id']=jid;new['additional_context']=original.get('additional_context','')

    try:

        folder=engine.root/nid/'bundle';shutil.copytree(engine.root/jid/'bundle',folder)

        new['manifest']=repack(folder,manifest)

        new['estimated_calls_per_model']=len(new['manifest']['batches'])+synthesis_calls(len(new['manifest']['batches']))

        from .bundle import BundleIndex
        index = BundleIndex(new['manifest'])
        for original_model in original['models']:
            # Keep the original run intact. Evidence for different batch boundaries
            # or failed reads cannot contribute to this run's status and overlays.
            model = {k:original_model[k] for k in ('key','provider','model') if k in original_model}
            model.update(status='queued',flags=[])
            model['calls'] = index.reusable_batches(original_model['calls'])
            model['completed_batches'] = len(model['calls'])
            new['models'].append(model)


        if original.get('max_output_tokens'):new['max_output_tokens']=original['max_output_tokens']

        new['max_calls_per_model']=original.get('max_calls_per_model',500)

        new['status']='prepared';engine.save(new)

        return {'id':nid,'batch_count':len(new['manifest']['batches']),'original_batch_count':len(manifest['batches'])}

    except (ValueError,OSError) as exc:

        new['status']='failed';new['error']=str(exc);engine.save(new);raise HTTPException(400,str(exc))



from .cache import install as install_cache

install_cache(app,engine,get_job)


from .queue import install as install_queue
install_queue(app,engine,DATA,open_slide,OpenInput,get_slide,mask_store,FieldSettings,ModelInput,configured)


@app.get('/api/runs/{jid}/coverage')
def coverage_audit(jid:str,model:int=0):
    from .coverage import audit
    job=get_job(jid)
    if model<0 or (job['models'] and model>=len(job['models'])):raise HTTPException(404,'Model not found')
    return audit(job,model)

@app.get('/api/runs/{jid}/coverage/{index}')
def coverage_batch(jid:str,index:int,model:int=0):
    job=get_job(jid)
    if not 0<=index<len(job.get('manifest',{}).get('batches',[])):raise HTTPException(404,'Batch not found')
    if model<0 or (job['models'] and model>=len(job['models'])):raise HTTPException(404,'Model not found')
    m=job['models'][model] if job['models'] else {}
    call=m.get('calls',{}).get(f'batch-{index:06d}',{})
    return {'read':call.get('read'),'error':call.get('error'),'tile_ids':job['manifest']['batches'][index]}

from .local_models import register_local_models
from .local_jobs import register_local_jobs

local_library = register_local_models(app, DATA)
register_local_jobs(app, DATA, get_slide, local_library.resolve, registry=registry)
from .he_api import install as install_he_protocols
install_he_protocols(app, DATA, BASE, TOKEN, get_slide, open_slide, OpenInput, mask_store, configured,
                     registered_slides=registered_slides, registry_warning=registry_warning)
