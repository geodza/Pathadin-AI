"""Frozen IHC plans, resumable local counting, object review, portable exports."""
import asyncio
import csv
import hashlib
import io
import json
import math
import shutil
import threading
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import ihc
from .fields import render
from .local_jobs import _csv_text
from .sources import source_digest as _signature
from .protocol import canonical, digest, same_reader, slide_provenance
from .slide import png


class Panel(BaseModel):
    markers: str = Field(min_length=1, max_length=2400)


class Create(BaseModel):
    slide_id: str
    marker: str = Field(default='', max_length=80)
    markers: str = Field(default='', max_length=2400)
    custom_profile_confirmed: bool = False
    settings: ihc.Settings = Field(default_factory=ihc.Settings)


class Correction(BaseModel):
    revision: int = Field(ge=0)
    cell_id: int = Field(ge=1)
    intensity: int = Field(ge=0, le=3)
    excluded: bool = False
    note: str = Field(default='', max_length=500)
    membrane_complete: bool | None = None


class Preset(BaseModel):
    marker: str = Field(min_length=1, max_length=80)
    settings: ihc.Settings
    morphology_units: Literal['physical', 'pixels'] | None = None


class ProtocolInput(BaseModel):
    marker: str = Field(min_length=1, max_length=80)
    organ: str = Field(default='', max_length=120)


class PopulationReview(BaseModel):
    revision: int = Field(ge=0)
    confirmed: bool


class Stroke(BaseModel):
    mode: Literal['paint', 'erase']
    points: list[tuple[float, float]] = Field(min_length=1, max_length=1000)
    radius_px: float = Field(ge=1, le=50)


class MaskCorrection(BaseModel):
    revision: int = Field(ge=0)
    cell_id: int = Field(ge=1)
    strokes: list[Stroke] = Field(default_factory=list, max_length=200)
    reset: bool = False
    note: str = Field(default='', max_length=500)


class Review(BaseModel):
    revision: int = Field(ge=0)
    # A human-entered result is stored separately from proximity-ring measurements.
    her2_score: str | None = Field(default=None, pattern=r'^(0|0\+|1\+|2\+|3\+)$')
    note: str = Field(default='', max_length=2000)


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic(path, obj):
    temp = path.with_suffix('.tmp')
    temp.write_text(canonical(obj), encoding='utf-8')
    temp.replace(path)


def _saved_runs(root):
    """Leave damaged records intact without blocking unrelated work."""
    for path in root.glob('*/run.json'):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            if (isinstance(record, dict) and record.get('id') == path.parent.name
                    and all(k in record for k in ('marker','slide_id','slide','status','summary'))
                    and isinstance(record.get('created_at'), str)):
                yield path, record
        except (OSError,ValueError):
            continue


def _read_tissue(folder,record):
    """Verify and decode a frozen mask once per worker, even after restart."""
    from PIL import Image
    expected = record.get('tissue_mask')
    if not expected:
        if record['settings']['scope'] == 'tissue':
            raise ValueError('The frozen mask information is missing. Create a new IHC preview.')
        return None
    raw = (folder/'tissue-mask.png').read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected['sha256']:
        raise ValueError('The frozen IHC tissue mask changed. Restore it or create a new preview.')
    with Image.open(io.BytesIO(raw)) as image:
        if list(image.size) != expected['mask_dimensions'] or expected['slide_dimensions'] != record['slide']['dimensions']:
            raise ValueError('The frozen IHC mask dimensions are inconsistent.')
        return image.copy()


def combine(summaries, profile):
    counts = [sum(s['class_counts'][i] for s in summaries) for i in range(4)]
    n, pos = sum(counts), sum(counts[1:])
    result = ihc.aggregate([], profile)
    result.update(counted_cells=n, positive_cells=pos, class_counts=counts,
                  excluded_cells=sum(s['excluded_cells'] for s in summaries),
                  pooled_positive_percent=pos/n*100 if n else None,
                  mean_dab_od_all_counted=sum((s['mean_dab_od_all_counted'] or 0)*s['counted_cells'] for s in summaries)/n if n else None,
                  mean_intensity_positive=sum(i*counts[i] for i in range(1, 4))/pos if pos and profile != 'her2' else None,
                  h_score=sum(i*counts[i] for i in range(1, 4))/n*100 if n and profile != 'her2' else None)
    from .ihc_scoring import PATTERNS
    result['membrane_patterns'] = {key: sum(s.get('membrane_patterns', {}).get(key, 0) for s in summaries) for key in PATTERNS}
    result['measurement_pixels'] = sum(s.get('measurement_pixels', 0) for s in summaries)
    result['stained_pixels'] = sum(s.get('stained_pixels', 0) for s in summaries)
    result['stained_area_percent'] = result['stained_pixels']/result['measurement_pixels']*100 if result['measurement_pixels'] else None
    if profile == 'her2':
        result['ring_pattern_percent'] = [c/n*100 for c in counts] if n else [None]*4
    return result


def install(app, DATA, get_slide, mask_store, start):
    root = Path(DATA)/'ihc'
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.RLock()
    active = set()
    cancel = set()
    for path,record in _saved_runs(root):
        if record['status'] == 'running':
            record['status'] = 'interrupted'
            atomic(path, record)

    def folder(rid):
        if len(rid) != 32 or any(c not in '0123456789abcdef' for c in rid):
            raise HTTPException(404, 'Unknown IHC run')
        return root/rid

    def load(rid):
        try:
            return json.loads((folder(rid)/'run.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise HTTPException(404, 'Unknown IHC run')
        except (OSError,ValueError) as exc:
            raise HTTPException(409, 'Cannot read this saved IHC run. Restore the original run file.') from exc

    def save(record):
        score_record(record)
        atomic(folder(record['id'])/'run.json', record)

    def score_record(record):
        from .ihc_scoring import candidate
        s = record['settings']
        confirmed = record.get('population_review', {}).get('confirmed', s.get('protocol_context_confirmed', False))
        if s.get('scoring', '').startswith('her2_breast'):
            tumour = s['scope'] == 'tumour' or (s['scope'] == 'region' and any(r['id'] == s.get('region_id') and r['kind'] == 'tumour' for r in record['regions']))
            eligible = (tumour and record.get('population_review', {}).get('confirmed', s.get('her2_context_confirmed', False))) if s['scoring'] == 'her2_breast' else confirmed
            record['her2_estimates'] = {name: dict(candidate(record.get(key, record['summary']), eligible),
                                                 coverage='complete' if record['status'] == 'complete' else 'partial')
                                      for name, key in [('automatic', 'automatic_summary'), ('after_corrections', 'summary')]}
            if s['scoring'] == 'her2_breast_2026':
                from .ihc_workflow import CAP_BREAST
                for name, key in [('automatic', 'automatic_summary'), ('after_corrections', 'summary')]:
                    c = record['her2_estimates'][name]
                    c.update(rule='breast-her2-patterns-2026', source=CAP_BREAST)
                    if c['value'] == '0' and record.get(key, record['summary']).get('membrane_patterns', {}).get('incomplete_faint', 0):
                        c['value'] = '0+'
        else:
            record['her2_estimates'] = None
        record['protocol_estimates'] = None
        if s.get('scoring') in {'er_breast_2020', 'pr_breast_2020'}:
            from .ihc_workflow import hormone_estimate
            record['protocol_estimates'] = {name: dict(hormone_estimate(record.get(key, record['summary']), s['scoring'], confirmed), coverage='complete' if record['status'] == 'complete' else 'partial')
                                            for name, key in [('automatic', 'automatic_summary'), ('after_corrections', 'summary')]}
        review = record.get('review', {})
        record['review_stale'] = bool(review.get('her2_score') and (
            review.get('assessed_revision') != record['revision'] or
            review.get('assessed_completed_fields') != len(record['completed'])))

    def checked_field(record, index):
        if not 0 <= index < len(record['plan']['fields']):
            raise HTTPException(404, 'Unknown IHC field')
        return record['plan']['fields'][index]

    def field_folder(rid, index):
        return folder(rid)/f'field-{index:06d}'

    def checked_slide(record):
        slide = get_slide(record['slide_id'])
        frozen = record['slide']
        info = slide.info()
        if (not same_reader(frozen, info) or frozen['dimensions'] != list(slide.dimensions)
                or frozen['mpp'] != info['mpp']):
            raise ValueError('Slide dimensions, reader or calibration changed. Create a new IHC preview.')
        if 'source_signature' in record:
            if _signature(slide) != record['source_signature']:
                raise ValueError('The slide file changed. Create a new IHC preview.')
        return slide

    def process(record, index, tissue=None):
        import tifffile
        if shutil.disk_usage(root).free < 512*1024*1024:
            raise ValueError('Less than 512 MB free. Free disk space, then resume this IHC run.')
        s = ihc.Settings(**record['settings'])
        slide = checked_slide(record)
        field = checked_field(record, index)
        target = field_folder(record['id'], index)
        target.mkdir(exist_ok=True)
        image = render(slide, field['rect'], field['pixels'])
        gate = ihc.gate_for_field(field, slide.dimensions, record['regions'], s, tissue)
        result, labels, compartments, stain = ihc.quantify(image, field, gate, s)
        image_data = png(image)
        (target/'image.png').write_bytes(image_data)
        gate.save(target/'counting-area.png')
        tifffile.imwrite(target/'instances.tif', labels, compression='zlib', metadata=None)
        tifffile.imwrite(target/'compartments.tif', compartments, compression='zlib', metadata=None)
        tifffile.imwrite(target/'stain-mask.tif', stain, compression='zlib', metadata=None)
        ihc.overlay(labels, result['cells'], stain).save(target/'overlay.png')
        result.update(index=index, field=field, source_sha256=hashlib.sha256(image_data).hexdigest(),
                      completed_at=now(), plan_fingerprint=record['fingerprint'])
        result['mask_sha256'] = hashlib.sha256((target/'instances.tif').read_bytes()).hexdigest()
        result['automatic_summary'] = ihc.aggregate(result['cells'], s.profile)
        # The result is the commit marker; partial files are never counted as complete.
        atomic(target/'result.json', result)
        return result

    def read_result(record, index):
        field = checked_field(record, index)
        path = field_folder(record['id'], index)/'result.json'
        if not path.exists():
            raise HTTPException(404, 'This field has not been counted yet')
        result = json.loads(path.read_text(encoding='utf-8'))
        if (result.get('plan_fingerprint') != record['fingerprint']
                or result.get('index') != index or result.get('field') != field):
            raise HTTPException(409, 'Result belongs to another field or plan')
        return result

    def masks(record, index):
        import tifffile
        target = field_folder(record['id'], index)
        labels = tifffile.imread(target/'instances.tif')
        if (target/'compartments.tif').exists():
            compartments = tifffile.imread(target/'compartments.tif')
            stain = tifffile.imread(target/'stain-mask.tif')
            from .ihc_measure import apply_mask_edits
            stain = apply_mask_edits(compartments, stain, record.get('mask_edits', {}).get(str(index), {}), checked_field(record, index))
        else:
            compartments = tifffile.imread(target/'rings.tif') if (target/'rings.tif').exists() else labels
            stain = compartments
        return labels, compartments, stain

    def rows(record, index, result=None, layers=None):
        result = dict(result or read_result(record, index))
        edited = record.get('mask_edits', {}).get(str(index), {})
        if edited:
            from PIL import Image
            from .ihc_measure import dab_channel, measure
            _, compartments, stain = layers if layers is not None else masks(record, index)
            with Image.open(field_folder(record['id'], index)/'image.png') as image:
                dab = dab_channel(image)
            field = checked_field(record, index)
            x, y, w, h = field['rect']; pw, ph = field['pixels']
            settings = ihc.Settings(**record['settings'])
            updated = []
            for original in result['cells']:
                cell = dict(original)
                if str(cell['id']) in edited:
                    ax, ay, bx, by = cell['measurement_bbox_pixels'];cid = cell['id']
                    cx, cy = (cell['centroid'][0]-x)*pw/w-.5, (cell['centroid'][1]-y)*ph/h-.5
                    cell['automatic_intensity'] = original['intensity']
                    cell['automatic_membrane_complete'] = original.get('membrane_complete')
                    cell.update(measure(dab[ay:by, ax:bx], compartments[ay:by, ax:bx] == cid,
                                        stain[ay:by, ax:bx] == cid, (cy-ay, cx-ax), field['effective_mpp'] or [1., 1.],
                                        settings, manual=True))
                    cell['mask_reviewed'] = True
                updated.append(cell)
            result['cells'] = updated
        cells = ihc.corrected_cells(result, record['corrections'].get(str(index), {}))
        if record.get('sample'):
            selected = set(record['sample']['selected'].get(str(index), []))
            for cell in cells:cell['sampled_out'] = cell['id'] not in selected
        return cells

    def add_result(record, index, result):
        new_field = str(index) not in record['field_summaries']
        if new_field:
            record['completed'].append(index)
        if record['settings'].get('sampling') == 'hotspot_1000':
            from .ihc_workflow import sample_cells
            results = {i: (result if i == index else read_result(record, i)) for i in record['completed']}
            if new_field or not record.get('sample'):
                record['sample'] = sample_cells(results, record['hotspot']['center'], record['plan']['geometry']['mpp'] or [1, 1])
            for i, original in results.items():
                record['field_summaries'][str(i)] = ihc.aggregate(rows(record, i, original), record['settings']['profile'])
                chosen = set(record['sample']['selected'].get(str(i), []))
                record.setdefault('automatic_field_summaries', {})[str(i)] = ihc.aggregate([c for c in original['cells'] if c['id'] in chosen], record['settings']['profile'])
            record['summary'] = combine(list(record['field_summaries'].values()), record['settings']['profile'])
            record['automatic_summary'] = combine(list(record['automatic_field_summaries'].values()), record['settings']['profile'])
            return
        edited = record['corrections'].get(str(index)) or record.get('mask_edits',{}).get(str(index))
        record['field_summaries'][str(index)] = (ihc.aggregate(rows(record, index, result), record['settings']['profile'])
                                                 if edited else result['automatic_summary'])
        record['summary'] = combine(list(record['field_summaries'].values()), record['settings']['profile'])
        record.setdefault('automatic_field_summaries', {})[str(index)] = result['automatic_summary']
        if len(record['automatic_field_summaries']) != len(record['completed']):
            for completed in record['completed']:
                if str(completed) not in record['automatic_field_summaries']:
                    record['automatic_field_summaries'][str(completed)] = read_result(record, completed)['automatic_summary']
        if not record['corrections'] and not record.get('mask_edits') and not record.get('sample'):
            record['automatic_summary'] = record['summary']
        elif new_field or 'automatic_summary' not in record:
            record['automatic_summary'] = combine(list(record['automatic_field_summaries'].values()), record['settings']['profile'])

    def public(record):
        score_record(record)
        # No cells are sent in each progress poll; load only the selected field.
        result = {k: v for k, v in record.items() if k not in {'corrections', 'field_summaries', 'automatic_field_summaries', 'regions', 'history', 'mask_edits'}}
        result['needs_recount'] = record['algorithm'] != ihc.ALGORITHM
        result['needs_full_area_preview'] = record['settings'].get('sampling') == 'hotspot_1000'
        result['full_area_note'] = ('Archived limited hotspot sample, not a full-area count. Select the area and create a new preview to count all detected cells, including negatives. This saved result is preserved.' if result['needs_full_area_preview'] else None)
        result['recount_note'] = ('This saved result uses earlier nucleus detection, which can miss pale negative nuclei. Create a new preview and count again; the original result will be kept.' if result['needs_recount'] else None)
        return result

    def work(rid):
        record = None
        try:
            record = load(rid)
            tissue = _read_tissue(folder(rid),record)
            completed = set(record['completed'])
            ordered = sorted(record['plan']['fields'], key=lambda f: f.get('distance_squared', f['index']))
            for f in ordered:
                if rid in cancel:
                    record['status'] = 'cancelled'
                    break
                index = f['index']
                if index in completed:
                    continue
                sample = record.get('sample', {})
                if sample.get('selected_cells', 0) >= 1000 and f.get('distance_squared', 0) > sample['radius_squared']:
                    record['status'] = 'complete'
                    break
                path = field_folder(rid, index)/'result.json'
                result = read_result(record, index) if path.exists() else process(record, index, tissue)
                add_result(record, index, result)
                completed.add(index)
                with lock:
                    save(record)
            else:
                record['status'] = 'complete'
            record['finished_at'] = now()
        except Exception as exc:
            if record is not None:
                record['status'] = 'partial'
                record['error'] = str(exc)
        finally:
            with lock:
                try:
                    if record is not None:
                        save(record)
                finally:
                    active.discard(rid)
                    cancel.discard(rid)

    @app.post('/api/ihc/markers')
    def panel(body: Panel):
        try:
            return {'markers': ihc.markers(body.markers)}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/ihc/presets')
    def presets():
        with lock:
            path = root/'marker-presets.json'
            return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

    @app.post('/api/ihc/protocol')
    def select_protocol(body: ProtocolInput):
        from .ihc_workflow import protocol
        return protocol(body.marker, body.organ)

    @app.post('/api/ihc/presets')
    def save_preset(body: Preset):
        name = body.marker.strip()
        if not name:raise HTTPException(400, 'Enter a marker name')
        if body.settings.profile == 'her2':raise HTTPException(400, 'Use the membrane profile for new settings')
        with lock:
            saved = presets()
            if len(saved) >= 1000 and name.casefold() not in saved:raise HTTPException(400, 'Marker preset limit reached')
            settings = body.settings.model_dump()
            settings['her2_context_confirmed'] = False
            settings['protocol_context_confirmed'] = False
            settings['organ'] = ''
            settings['region_id'] = None
            saved[name.casefold()] = {'marker': name, 'settings': settings, 'morphology_units': body.morphology_units, 'saved_at': now()}
            atomic(root/'marker-presets.json', saved)
            return saved[name.casefold()]

    @app.post('/api/ihc/preview')
    def preview(body: Create):
        with lock:
            if active:
                raise HTTPException(409, 'Wait for or stop the current IHC operation first')
            active.add('preview')
        rid = None
        try:
            ihc.dependencies()
            marker = body.marker.strip()
            names = ihc.markers(body.markers or marker) if marker else []
            chosen = next((m for m in names if m['name'] == marker), None)
            if marker and not chosen:
                raise ValueError('Select one marker from the panel for this stained slide')
            if not marker and body.settings.scoring != 'generic':
                raise ValueError('Choose generic measurements when no marker is specified.')
            from .ihc_workflow import protocol, overview_search
            selected_protocol = protocol(marker, body.settings.organ)
            # All new plans count the full chosen area, even if an older client
            # or saved marker preset submits the retired hotspot option.
            body.settings.sampling = 'all'
            if body.settings.workflow_mode == 'automatic':
                updates = dict(scoring=selected_protocol['rule'], sampling=selected_protocol['sampling'])
                if selected_protocol['rule'].startswith('her2_'):updates['profile'] = 'membrane'
                elif selected_protocol['rule'] != 'generic':updates['profile'] = 'nuclear'
                body.settings = ihc.Settings(**dict(body.settings.model_dump(), **updates))
            if body.settings.scoring not in {'generic', 'her2_breast'} and body.settings.scoring != protocol(marker, 'Breast')['rule']:
                raise ValueError('This scoring rule does not match the selected marker. Choose generic measurements or the appropriate marker rule.')
            if body.settings.profile == 'her2':raise ValueError('Use the membrane compartment and separate HER2 scoring option for new runs')
            if chosen and chosen['suggested_profile'] != body.settings.profile and not body.custom_profile_confirmed:
                raise ValueError('Confirm the selected DAB compartment for this marker; names do not determine its staining protocol')
            slide = get_slide(body.slide_id)
            region_path = Path(DATA)/'regions'/body.slide_id/'latest.json'
            regions = json.loads(region_path.read_text(encoding='utf-8')) if region_path.exists() else {'regions': [], 'revision': None}
            try:
                tissue = mask_store.load(body.slide_id) if body.settings.scope == 'tissue' else None
            except FileNotFoundError:
                raise ValueError('Generate and save a reviewed tissue mask first, or choose saved regions')
            if tissue and not tissue.metadata['reviewed']:
                raise ValueError('Save the reviewed tissue mask before IHC counting')
            if tissue and (tissue.width,tissue.height) != tuple(slide.dimensions):
                raise ValueError('The reviewed tissue mask does not match the slide dimensions.')
            if regions.get('slide_dimensions',list(slide.dimensions)) != list(slide.dimensions):
                raise ValueError('The saved regions do not match the slide dimensions.')
            planning_mask = tissue.image if tissue else None
            hotspot = None
            if body.settings.scope == 'whole':
                # Whole-image scheduling may reject blank background. An
                # explicitly selected polygon uses its exact boundary instead.
                planning_mask, _ = overview_search(slide, body.settings, regions['regions'], planning_mask,
                                                   include_hotspot=False)
            p = ihc.plan(slide, body.settings, regions['regions'], planning_mask)
            # Do not copy the private reference diagnosis into an IHC run.
            frozen = {'algorithm': ihc.ALGORITHM, 'slide_id': body.slide_id, 'slide': dict(slide.info(), name=Path(slide.path).name), 'panel': names,
                      'marker': marker, 'settings': body.settings.model_dump(), 'plan': p,
                      'regions': regions['regions'], 'region_revision': regions['revision'],
                      'tissue_mask': tissue.metadata if tissue else None, 'hotspot': hotspot,
                      'protocol': selected_protocol if body.settings.workflow_mode == 'automatic' else {'rule': body.settings.scoring, 'label': 'Manual area and settings'}}
            if frozen['slide'].get('coordinate_frame') == 'isyntax_uncropped_level_zero':
                frozen['source_signature'] = _signature(slide)
            import importlib.metadata
            frozen['dependencies'] = {name: importlib.metadata.version(name) for name in ('numpy', 'scipy', 'scikit-image', 'pillow')}
            rid = uuid.uuid4().hex
            with lock:
                # The preview becomes discoverable when the run file is
                # written. Block edits to that record until its first commit.
                active.add(rid)
            record = dict(frozen, id=rid, fingerprint=digest(frozen), created_at=now(), status='previewed',
                          completed=[], corrections={}, mask_edits={}, revision=0, field_summaries={}, automatic_field_summaries={}, history=[],
                          review={'her2_score': None, 'note': ''}, summary=combine([], body.settings.profile),
                          denominator='All detected nuclei with centroids inside the selected counting area. Tumour identity is not inferred.',
                          validation='Research prototype; intensity cutoffs and segmentation need local validation.')
            folder(rid).mkdir()
            if tissue:
                tissue.snapshot(folder(rid))
            save(record)
            result = process(record, p['preview_index'], tissue.image if tissue else None)
            add_result(record, p['preview_index'], result)
            save(record)
            return public(record)
        except (ValueError, OSError) as exc:
            if rid and (folder(rid)/'run.json').exists():
                with lock:
                    failed = load(rid)
                    failed.update(status='partial', error=str(exc))
                    save(failed)
            raise HTTPException(400, str(exc))
        finally:
            with lock:
                active.discard('preview')
                active.discard(rid)

    @app.get('/api/ihc/runs')
    def list_runs(slide_id: str | None = None):
        records = [{k: r[k] for k in ('id', 'marker', 'slide_id', 'slide', 'status', 'created_at', 'summary')}
                   for _,r in _saved_runs(root) if slide_id is None or r['slide_id'] == slide_id]
        return sorted(records, key=lambda r: r['created_at'], reverse=True)

    @app.get('/api/ihc/runs/{rid}')
    def status(rid: str):
        with lock:
            return public(load(rid))

    @app.get('/api/ihc/runs/{rid}/areas')
    def areas(rid: str, page: int = Query(default=0, ge=0), limit: int = Query(default=8, ge=1, le=24)):
        record = load(rid)
        completed = list(record['completed']);offset = page*limit
        items = []
        for index in completed[offset:offset+limit]:
            summary = record['field_summaries'][str(index)]
            items.append({'index': index, 'core': checked_field(record, index)['core'],
                          'negative': summary['class_counts'][0], 'positive': summary['positive_cells'],
                          'counted': summary['counted_cells']})
        return {'items': items, 'offset': offset, 'total': len(completed)}

    @app.post('/api/ihc/runs/{rid}/start')
    async def run(rid: str):
        with lock:
            record = load(rid)
            if active:
                raise HTTPException(409, 'An IHC operation is already active')
            if record['settings'].get('sampling') == 'hotspot_1000':
                raise HTTPException(409, 'This is an archived limited hotspot plan. Select the area and create a new preview to count all cells. The saved sample is preserved.')
            if record['status'] == 'complete':
                return public(record)
            if record['algorithm'] != ihc.ALGORITHM:
                raise HTTPException(409, 'Nucleus detection has changed. Create a new preview and count again to include the updated negative-nucleus detection. This saved result is kept; old and new fields will not be mixed.')
            if 'source_signature' in record:
                try:
                    checked_slide(record)
                except (ValueError, OSError) as exc:
                    raise HTTPException(409, str(exc)) from exc
            cancel.discard(rid)
            record.pop('error', None)
            record.pop('finished_at', None)
            record['status'] = 'running'
            save(record)
            active.add(rid)
            pending = asyncio.to_thread(work, rid)
            try:
                start(pending)
            except Exception:
                pending.close()
                active.discard(rid)
                record['status'] = 'interrupted'
                save(record)
                raise
            return public(record)

    @app.post('/api/ihc/runs/{rid}/cancel')
    def stop(rid: str):
        with lock:
            record = load(rid)
            if rid in active:
                cancel.add(rid)
            return {'status': record['status'], 'note': 'Stop requested after the current field. Saved fields can be resumed.'}

    @app.post('/api/ihc/runs/{rid}/fields/{index}/preview')
    def inspect(rid: str, index: int):
        with lock:
            record = load(rid)
            checked_field(record, index)
            if index in record['completed']:
                return public(record)
            if record['status'] == 'complete' and record.get('sample'):
                raise HTTPException(409, 'The hotspot sample is complete and frozen. Create a new preview to select another area.')
            if record['algorithm'] != ihc.ALGORITHM:raise HTTPException(409, 'Create a new preview to use the new IHC algorithm')
            if active:
                raise HTTPException(409, 'Wait for or stop counting before previewing an unprocessed field')
            active.add(rid)
        try:
            # A crash can leave a committed field ahead of the run index.
            if (field_folder(rid, index)/'result.json').exists():
                result = read_result(record,index)
            else:
                result = process(record, index, _read_tissue(folder(rid),record))
            add_result(record, index, result)
            save(record)
            return public(record)
        except (ValueError,OSError) as exc:
            raise HTTPException(409,str(exc)) from exc
        finally:
            with lock:
                active.discard(rid)

    @app.get('/api/ihc/runs/{rid}/fields/{index}')
    def field_result(rid: str, index: int):
        record = load(rid)
        if str(index) not in record['field_summaries']:
            raise HTTPException(404, 'This field has not been committed yet')
        result = read_result(record, index)
        result['cells'] = rows(record, index, result)
        result['summary'] = record['field_summaries'][str(index)]
        result['revision'] = record['revision']
        return result

    @app.get('/api/ihc/runs/{rid}/fields/{index}/{name}')
    def image(rid: str, index: int, name: str, layer: Literal['combined', 'nuclei', 'negative', 'stain', 'compartment'] = 'combined'):
        record = load(rid)
        result = read_result(record, index)
        if name not in {'image.png', 'thumbnail.jpg', 'overlay.png', 'counting-area.png', 'instances.tif', 'rings.tif', 'compartments.tif', 'stain-mask.tif', 'reviewed-stain-mask.tif'}:
            raise HTTPException(404, 'Unknown IHC image')
        target = field_folder(rid, index)
        if name == 'thumbnail.jpg':
            from PIL import Image
            with Image.open(target/'image.png') as source:
                thumb = source.convert('RGB');thumb.thumbnail((180, 140))
                buf = io.BytesIO();thumb.save(buf, 'JPEG', quality=80)
            return Response(buf.getvalue(), media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=3600'})
        if name in {'overlay.png', 'reviewed-stain-mask.tif'}:
            import tifffile
            layers = masks(record, index)
            labels, compartments, stain = layers
            if name == 'reviewed-stain-mask.tif':
                if not (target/'stain-mask.tif').exists():
                    raise HTTPException(404, 'This archived algorithm did not save a stain-positive pixel mask')
                buf = io.BytesIO();tifffile.imwrite(buf, stain, compression='zlib', metadata=None)
                return Response(buf.getvalue(), media_type='image/tiff', headers={'Cache-Control': 'no-store'})
            display = ihc.overlay(labels, rows(record, index, result, layers),
                                  None if layer in {'nuclei', 'negative'} else compartments if layer == 'compartment' else stain,
                                  layer='stain' if layer in {'stain', 'compartment'} else layer)
            buf = io.BytesIO(); display.save(buf, 'PNG')
            return Response(buf.getvalue(), media_type='image/png', headers={'Cache-Control': 'no-store'})
        if not (target/name).exists():
            raise HTTPException(404, 'This mask does not apply to the selected profile')
        return FileResponse(target/name)

    @app.post('/api/ihc/runs/{rid}/fields/{index}/correct')
    def correct(rid: str, index: int, body: Correction):
        with lock:
            record = load(rid)
            if rid in active:
                raise HTTPException(409, 'Stop counting before correcting cells')
            if record['revision'] != body.revision:
                raise HTTPException(409, 'Result changed. Reload before editing.')
            result = read_result(record, index)
            if not any(c['id'] == body.cell_id for c in result['cells']):
                raise HTTPException(404, 'Cell not found')
            change = body.model_dump(exclude={'revision', 'cell_id'}, exclude_unset=True)
            record['corrections'].setdefault(str(index), {}).setdefault(str(body.cell_id), {}).update(change)
            record['history'].append({'time': now(), 'field': index, 'cell_id': body.cell_id, **change})
            record['revision'] += 1
            add_result(record, index, result)
            save(record)
            return public(record)

    @app.post('/api/ihc/runs/{rid}/fields/{index}/mask-edit')
    def edit_mask(rid: str, index: int, body: MaskCorrection):
        with lock:
            record = load(rid)
            if rid in active:raise HTTPException(409, 'Stop counting before editing masks')
            if record['revision'] != body.revision:raise HTTPException(409, 'Result changed. Reload before editing.')
            result = read_result(record, index)
            if record['algorithm'] != ihc.ALGORITHM:raise HTTPException(409, 'Create a new preview to edit stain masks with the updated nucleus detection')
            if not any(c['id'] == body.cell_id for c in result['cells']):raise HTTPException(404, 'Cell not found')
            if not body.strokes and not body.reset:raise HTTPException(400, 'Paint or erase some stain pixels first')
            field = checked_field(record, index);x, y, w, h = field['rect']
            strokes = [s.model_dump() for s in body.strokes]
            if sum(len(s['points']) for s in strokes) > 10000:raise HTTPException(400, 'Too many brush points; save shorter edits')
            for stroke in strokes:
                if any(not (math.isfinite(a) and math.isfinite(b) and x <= a < x+w and y <= b < y+h) for a, b in stroke['points']):
                    raise HTTPException(400, 'Brush points must stay inside this field')
            edits = record.setdefault('mask_edits', {}).setdefault(str(index), {})
            key = str(body.cell_id)
            if body.reset:edits.pop(key, None)
            if strokes:
                updated = edits.get(key, [])+strokes
                if sum(len(s['points']) for s in updated) > 20000:raise HTTPException(400, 'This cell has too many edits. Reset its mask before editing again.')
                edits[key] = updated
            # Mask edits deliberately remeasure intensity/completeness. Keep exclusion
            # and notes, and retain previous manual classes in the audit history.
            overrides = record['corrections'].get(str(index), {}).get(key, {})
            overrides.pop('intensity', None);overrides.pop('membrane_complete', None)
            record['history'].append({'time': now(), 'field': index, 'mask_edit': body.model_dump(exclude={'revision'})})
            record['revision'] += 1
            add_result(record, index, result)
            save(record)
            return public(record)

    @app.post('/api/ihc/runs/{rid}/population-review')
    def population_review(rid: str, body: PopulationReview):
        with lock:
            record = load(rid)
            if rid in active:raise HTTPException(409, 'Stop counting before reviewing the population and controls')
            if body.revision != record['revision']:raise HTTPException(409, 'Result changed. Reload before reviewing.')
            record['population_review'] = {'confirmed': body.confirmed, 'time': now()}
            record['history'].append({'population_review': record['population_review']})
            record['revision'] += 1
            save(record)
            return public(record)

    @app.post('/api/ihc/runs/{rid}/review')
    def review(rid: str, body: Review):
        with lock:
            record = load(rid)
            if rid in active:
                raise HTTPException(409, 'Stop counting before saving review')
            if record['revision'] != body.revision:
                raise HTTPException(409, 'Result changed. Reload before reviewing.')
            if body.her2_score and not record['settings'].get('scoring', '').startswith('her2_breast') and record['settings']['profile'] != 'her2':
                raise HTTPException(400, 'Select the HER2 breast scoring rule for a reviewed HER2 score')
            record['review'] = body.model_dump(exclude={'revision'})
            record['history'].append({'time': now(), 'review': record['review']})
            record['revision'] += 1
            record['review']['assessed_revision'] = record['revision']
            record['review']['assessed_completed_fields'] = len(record['completed'])
            save(record)
            return public(record)

    @app.get('/api/ihc/runs/{rid}/export')
    def export(rid: str):
        with lock:
            record = load(rid)
            if rid in active:
                raise HTTPException(409, 'Stop counting before exporting a consistent snapshot')
        target = folder(rid)/('export-'+uuid.uuid4().hex+'.zip')
        provenance = slide_provenance(record['slide'])
        metadata = [_csv_text(value) if value is not None else '' for value in provenance.values()]
        try:
            with (zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive,
                  tempfile.SpooledTemporaryFile(max_size=4*1024*1024,dir=folder(rid)) as table,
                  io.TextIOWrapper(table,encoding='utf-8',newline='') as text):
                archive.writestr('run.json', canonical(record))
                archive.writestr('README.txt', 'Pathadin AI IHC research export\nCoordinates: uncropped level-zero pixels, x right, y down.\n'
                    'instances.tif: uint32 nucleus instance IDs; 0 is background. IDs are unique within each field.\n'
                    'compartments.tif: nucleus or approximate perinuclear measurement zones. Not verified whole-cell boundaries.\n'
                    'stain-mask.tif: original DAB-positive pixels; reviewed-stain-mask.tif: mask after saved brush edits.\n'
                    'counted-instances.tif and counted-stain-mask.tif: reviewed masks with excluded / outside-sample objects removed.\n'
                    'For hotspot runs, run.json contains the fixed spatial sample; cells.csv flags objects outside that sample.\n'
                    'Original and reviewed masks retain excluded objects; cells.csv records their exclusion.\n'
                    'image.png and counting-area.png: exact counting input and allowed ROI. Overlay reflects review.\n'
                    'cells.csv: reviewed counts; per-field result.json preserves original automatic measurements.\n'
                    'run.json stores settings, source hashes, corrections, frozen ROI and partial/complete status.\n'
                    'HER2 estimates, when enabled, are preliminary pattern-based research outputs. The pathologist score is separate.\n'
                    'No automatic tumour/stroma separation. No validated clinical HER2 score.\n')
                # ZipFile can only have one member open for writing. Spool CSV
                # alongside each field so reviewed segmentation is done once.
                writer = csv.writer(text)
                marker = _csv_text(record['marker'])
                writer.writerow(['field', 'cell_id', 'marker', 'compartment', 'x_level0', 'y_level0', 'area', 'area_unit', 'mean_dab_od', 'automatic_class', 'reviewed_class', 'excluded', 'membrane_coverage', 'membrane_complete', 'membrane_pattern', 'stained_pixels', 'measurement_pixels', 'mask_reviewed', 'outside_hotspot_sample', *provenance])
                for index in sorted(record['completed']):
                    source = field_folder(rid, index)
                    prefix = source.name+'/'
                    result = read_result(record, index)
                    layers = masks(record, index)
                    labels, compartments, stain = layers
                    cells = rows(record, index, result, layers)
                    for c in cells:
                        writer.writerow([index, c['id'], marker, record['settings']['profile'], *c['centroid'], c['area'], result['area_unit'], c['mean_dab_od'], c['automatic_intensity'], c['intensity'], c['excluded'], c['ring_completeness'], c.get('membrane_complete'), c.get('membrane_pattern'), c.get('stained_pixels'), c.get('measurement_pixels'), c.get('mask_reviewed', False), c.get('sampled_out', False), *metadata])
                    for name in ('result.json', 'image.png', 'instances.tif', 'rings.tif', 'compartments.tif', 'stain-mask.tif', 'counting-area.png'):
                        if (source/name).exists():
                            archive.write(source/name, prefix+name)
                    import tifffile
                    has_stain = (source/'stain-mask.tif').exists()
                    if has_stain:
                        buf = io.BytesIO();tifffile.imwrite(buf, stain, compression='zlib', metadata=None)
                        archive.writestr(prefix+'reviewed-stain-mask.tif', buf.getvalue())
                    import numpy as np
                    excluded = [c['id'] for c in cells if c.get('excluded') or c.get('sampled_out')]
                    exports = [('counted-instances.tif', labels)]
                    if has_stain:exports.append(('counted-stain-mask.tif', stain))
                    for name, mask in exports:
                        counted = np.where(np.isin(mask, excluded), 0, mask) if excluded else mask
                        buf = io.BytesIO();tifffile.imwrite(buf, counted, compression='zlib', metadata=None)
                        archive.writestr(prefix+name, buf.getvalue())
                    buf = io.BytesIO(); ihc.overlay(labels, cells, stain).save(buf, 'PNG')
                    archive.writestr(prefix+'overlay.png', buf.getvalue())
                    features = [{'type': 'Feature', 'id': f'{index}:{c["id"]}',
                                 'properties': {k: v for k, v in c.items() if k != 'points'},
                                 'geometry': {'type': 'Polygon', 'coordinates': [c['points'] if c['points'][0] == c['points'][-1] else c['points']+[c['points'][0]]]}}
                                for c in cells]
                    archive.writestr(prefix+'cells.geojson', canonical({'type': 'FeatureCollection',
                        'coordinate_system': 'level-zero pixels; top-left origin', **provenance,
                        'dimensions':record['slide']['dimensions'], 'mpp':record['slide']['mpp'], 'features':features}))
                text.flush()
                table.seek(0)
                with archive.open('cells.csv','w',force_zip64=True) as csv_member:
                    shutil.copyfileobj(table,csv_member)
                if (folder(rid)/'tissue-mask.png').exists():
                    archive.write(folder(rid)/'tissue-mask.png', 'tissue-mask.png')
            return FileResponse(target, filename=f'Pathadin-IHC-{rid[:8]}.zip', background=BackgroundTask(target.unlink, missing_ok=True))
        except Exception:
            target.unlink(missing_ok=True)
            raise
