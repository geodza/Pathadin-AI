"""Local model runs. All public coordinates use uncropped slide level-zero pixels.

Each SQLite transaction commits an entire tile, its detections, and the next
checkpoint. A run can be resumed after a crash without double counting. Tiling
reads a context margin on all sides and gives each centre exactly one owner.
"""
import csv
import io
import json
import math
import re
import sqlite3
import threading
import uuid
from bisect import bisect_right
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .protocol import canonical, digest, same_reader, slide_provenance
from .regions import validate_polygon
from .sources import source_digest as _signature
from .tissue_mask import MaskStore


MAX_VISIBLE = 5000
SCORE_BOUNDARIES = tuple(i / 100 for i in range(101))
ACTIVE = ('running', 'pausing')
SCHEMA = """
CREATE TABLE run (summary TEXT NOT NULL, plan TEXT NOT NULL);
CREATE TABLE tiles (
    i INTEGER PRIMARY KEY, x INT, y INT, w INT, h INT,
    first_id INT, last_id INT, histogram TEXT
);
CREATE TABLE detections (
    id INTEGER PRIMARY KEY, tile INT, x REAL, y REAL, w REAL, h REAL,
    score REAL, original INT, label INT, excluded INT DEFAULT 0, revision INT DEFAULT 0
);
CREATE TABLE edits (
    id INTEGER PRIMARY KEY, detection_id INT, revision INT,
    label INT, excluded INT, edited_at TEXT
);
"""


class RequestRun(BaseModel):
    slide_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    model_id: str = Field(min_length=1, max_length=200)
    device: Literal['cpu', 'cuda'] = 'cpu'
    scope: Literal['preview', 'region', 'tissue', 'whole']
    center: tuple[float, float] | None = None
    region_id: str | None = None
    region_revision: str | None = None
    mask_revision: str | None = None


class Review(BaseModel):
    id: int = Field(ge=1, le=2**63 - 1)
    revision: int = Field(ge=0)
    label: int = Field(ge=0)
    excluded: bool


def _now():
    return datetime.now(timezone.utc).isoformat()


def _inside(x, y, polygon):
    """Vectorized even-odd rule. Include points on polygon edges."""
    inside = np.zeros_like(x, dtype=bool)
    edge = np.zeros_like(x, dtype=bool)
    for (a, b), (c, d) in zip(polygon, polygon[1:] + polygon[:1]):
        on = (x >= min(a, c)) & (x <= max(a, c)) & (y >= min(b, d)) & (y <= max(b, d))
        edge |= on & (np.abs((x-a)*(d-b) - (y-b)*(c-a)) <= 1e-8)
        if b != d:
            inside ^= ((b > y) != (d > y)) & (x < (c-a)*(y-b)/(d-b) + a)
    return inside | edge


def _polygon_overlaps(poly, x, y, w, h):
    # Conservative scheduling. If no boundary segment's envelope can touch
    # the core, testing one point suffices for the entire core.
    inside = False
    for (a, b), (c, d) in zip(poly, poly[1:] + poly[:1]):
        if min(a, c) <= x+w and max(a, c) >= x and min(b, d) <= y+h and max(b, d) >= y:
            return True
        if (b > y) != (d > y) and x < (c-a)*(y-b)/(d-b) + a:
            inside = not inside
    return inside


def _plan(data, body, slide, manifest):
    width, height = slide.dimensions
    edge, target = manifest['edge'], manifest['mpp']
    level = slide.level_for_mpp(target)
    fw, fh = [round(edge*target/m) for m in slide.mpp]
    if min(fw, fh) < 1:
        raise ValueError('Slide resolution is too low for this model.')
    ds = slide.downsamples[level]
    if math.ceil(min(fw, width)/ds) * math.ceil(min(fh, height)/ds) > 64_000_000:
        raise ValueError('One input field would exceed 64 million source pixels. Check the slide and model calibration.')
    path = data/'regions'/body.slide_id/'latest.json'
    saved = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'regions': []}
    if saved.get('slide_dimensions', [width, height]) != [width, height]:
        raise ValueError('Saved regions belong to different slide dimensions.')
    if body.region_revision and saved.get('revision') != body.region_revision:
        raise ValueError('The saved regions have changed. Reload the slide before starting.')
    exclusion = [r['points'] for r in saved['regions'] if r['kind'] in {'artifact', 'exclusion'}]
    area = [0, 0, width, height]
    mask = polygon = None
    if body.scope == 'preview':
        if not body.center or not all(math.isfinite(v) for v in body.center):
            raise ValueError('Choose a preview centre on the slide.')
        cx, cy = body.center
        if not (0 <= cx <= width and 0 <= cy <= height):
            raise ValueError('Move the centre of the viewer onto the slide.')
        area = [max(0, min(width-fw, round(cx-fw/2))),
                max(0, min(height-fh, round(cy-fh/2))), min(width, fw), min(height, fh)]
    elif body.scope == 'tissue':
        try:
            mask = MaskStore(data/'masks').load(body.slide_id)
        except FileNotFoundError:
            raise ValueError('Detect tissue, review the mask and save it first.') from None
        if not mask.metadata['reviewed']:
            raise ValueError('Review and save the tissue mask before running this model.')
        if body.mask_revision and body.mask_revision != mask.metadata['revision']:
            raise ValueError('The tissue mask changed. Reload the slide before starting.')
        if (width, height) != (mask.width, mask.height):
            raise ValueError('The reviewed mask does not match the size of this slide.')
        bounds = mask.image.getbbox()
        if not bounds:
            raise ValueError('The reviewed tissue mask is empty. Review and save it again.')
        l, t, r, b = bounds
        sx, sy = width/mask.image.width, height/mask.image.height
        x, y = math.floor(l*sx), math.floor(t*sy)
        area = [x, y, math.ceil(r*sx)-x, math.ceil(b*sy)-y]
    elif body.scope == 'region':
        polygon = next((r['points'] for r in saved['regions'] if r['id'] == body.region_id
                        and r['kind'] not in {'artifact', 'exclusion'}), None)
        if not polygon:
            raise ValueError('Select a saved, non-excluded polygon.')
        xs, ys = zip(*polygon)
        x, y = math.floor(min(xs)), math.floor(min(ys))
        area = [x, y, math.ceil(max(xs))-x, math.ceil(max(ys))-y]
    for poly in exclusion + ([polygon] if polygon else []):
        validate_polygon(poly, slide.dimensions)

    # Keep one full-size core if the requested area already fits the model.
    cw = fw if area[2] <= fw else fw - 2*(fw//16)
    ch = fh if area[3] <= fh else fh - 2*(fh//16)
    if math.ceil(area[2]/cw)*math.ceil(area[3]/ch) > 1_000_000:
        raise ValueError('Over one million input tiles. Check calibration or choose a smaller region.')
    signature = _signature(slide)
    if signature and (data/'slides.json').is_file():
        registry = json.loads((data/'slides.json').read_text(encoding='utf-8'))
        stamp = registry.get(body.slide_id, {}).get('source_signature')
        if stamp and digest(stamp) != signature:
            raise ValueError('The source file changed since opening. Reopen the slide first.')
    plan = dict(source=signature, dimensions=[width, height], slide_mpp=list(slide.mpp),
                **slide_provenance(slide),
                field=[fw, fh], step=[cw, ch], bounds=area, exclusions=exclusion,
                region_id=body.region_id if polygon else None, region_revision=saved.get('revision'),
                polygon=polygon, mask=mask.metadata if mask else None, model_hash=digest(manifest))
    return plan, mask


def _tiles(plan, mask):
    x0, y0, w0, h0 = plan['bounds']
    cw, ch = plan['step']
    n = 0
    for y in range(y0, y0+h0, ch):
        for x in range(x0, x0+w0, cw):
            core = (x, y, min(cw, x0+w0-x), min(ch, y0+h0-y))
            if mask and not mask.intersects(core):
                continue
            if plan['polygon'] and not _polygon_overlaps(plan['polygon'], *core):
                continue
            yield (n, *core)
            n += 1


def _infer(slide, model, job, plan, mask, tile, cache=None):
    """Read one square at the model resolution, retaining only owned detections."""
    i, cx, cy, cw, ch = tile
    fw, fh = plan['field']
    sw, sh = plan['dimensions']
    left = max(0, min(sw-fw, cx - (fw-cw)//2))
    top = max(0, min(sh-fh, cy - (fh-ch)//2))
    rw, rh = min(fw, sw), min(fh, sh)
    window = (left, top, rw, rh)
    # Clipping the input at the slide edge can map two consecutive cores to
    # exactly the same window. Reuse only that prediction, still filtering
    # centres separately for each core. The cache belongs to one worker.
    if cache is not None and window in cache:
        valid_w, valid_h, preds = cache[window]
    else:
        if cache is not None:
            cache.clear()
        image, (valid_w, valid_h), _ = slide.tile(window, job['mpp'], job['edge'])
        preds = model.predict(image)
        if cache is not None:
            cache[window] = (valid_w, valid_h, preds)
    if not preds:
        return []
    sx, sy = rw/valid_w, rh/valid_h
    x = left + np.asarray([p['x'] for p in preds], dtype=float)*sx
    y = top + np.asarray([p['y'] for p in preds], dtype=float)*sy
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError('The model produced non-finite detection coordinates.')
    keep = (x >= cx) & (x < cx+cw) & (y >= cy) & (y < cy+ch)
    if mask:
        indices = np.flatnonzero(keep)
        mx = np.minimum((x[indices]*mask.image.width/sw).astype(int), mask.image.width-1)
        my = np.minimum((y[indices]*mask.image.height/sh).astype(int), mask.image.height-1)
        pix = mask.image.load()
        keep[indices] = [bool(pix[a, b]) for a, b in zip(mx, my)]
    if plan['polygon']:
        keep &= _inside(x, y, plan['polygon'])
    for poly in plan['exclusions']:
        keep &= ~_inside(x, y, poly)
    detections = []
    for k in np.flatnonzero(keep):
        p = preds[k]
        label = int(p['label'])
        score = float(p['score'])
        w, h = float(p.get('w') or 0)*sx, float(p.get('h') or 0)*sy
        if (not 0 <= label < len(job['labels']) or not 0 <= score <= 1 or
                not 0 <= w < math.inf or not 0 <= h < math.inf):
            raise ValueError('The model produced an invalid score, label or bounding box.')
        detections.append((i, float(x[k]), float(y[k]), w, h, score, label, label))
    return detections


@contextmanager
def _db(path, *, streaming=False):
    # StreamingResponse advances one iterator serially but successive chunks
    # may be requested on different Starlette thread-pool threads.
    conn = sqlite3.connect(path, timeout=15, check_same_thread=not streaming)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _read(conn, column='summary'):
    row = conn.execute('SELECT '+column+' FROM run').fetchone()
    if not row:
        raise HTTPException(404, 'Unknown model run.')
    return json.loads(row[0])


def _save(conn, job):
    job['revision'] += 1
    conn.execute('UPDATE run SET summary=?', (canonical(job),))


def _histogram(rows):
    # Sparse 1% score histogram. Full-slide overviews need only these summaries.
    return [[*key, count] for key, count in Counter(
        (bisect_right(SCORE_BOUNDARIES, score)-1, label, excluded) for score, label, excluded in rows).items()]


def _commit_tile(conn, i, rows):
    conn.execute('BEGIN IMMEDIATE')
    with conn:
        job = _read(conn)
        if job['done'] != i:
            raise ValueError('Checkpoint changed. Reopen this run.')
        conn.executemany('INSERT INTO detections(tile,x,y,w,h,score,original,label) VALUES(?,?,?,?,?,?,?,?)', rows)
        last = conn.execute('SELECT last_insert_rowid()').fetchone()[0] if rows else 0
        histogram = _histogram((row[5], row[6], 0) for row in rows)
        conn.execute('UPDATE tiles SET first_id=?,last_id=?,histogram=? WHERE i=?',
                     (last-len(rows)+1, last, canonical(histogram), i))
        for _, label, _, count in histogram:
            job['raw_counts'][label] += count
            job['counts'][label] += count
        job['done'] += 1
        if job['done'] == job['total']:
            job['status'] = 'complete'
        _save(conn, job)
        return job


def _edit(conn, body):
    conn.execute('BEGIN IMMEDIATE')
    with conn:
        job = _read(conn)
        if body.label >= len(job['labels']):
            raise HTTPException(400, 'Unknown class for this model.')
        row = conn.execute('SELECT * FROM detections WHERE id=?', (body.id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Unknown detection.')
        if row['revision'] != body.revision:
            raise HTTPException(409, 'This detection has changed. Refresh the overlay before editing.')
        params = (body.label, int(body.excluded), body.id)
        conn.execute('UPDATE detections SET label=?,excluded=?,revision=revision+1 WHERE id=?', params)
        conn.execute('INSERT INTO edits(detection_id,revision,label,excluded,edited_at) VALUES(?,?,?,?,?)',
                     (body.id, body.revision+1, body.label, int(body.excluded), _now()))
        job['excluded'] += int(body.excluded)-row['excluded']
        if not row['excluded']:
            job['counts'][row['label']] -= 1
        if not body.excluded:
            job['counts'][body.label] += 1
        # A review changes one bin's class or exclusion flag, never its score.
        # Avoid rereading every detection in a dense tile on every click.
        old, new = (row['label'],row['excluded']), (body.label,int(body.excluded))
        if old != new:
            stored = conn.execute('SELECT histogram FROM tiles WHERE i=?', (row['tile'],)).fetchone()[0]
            bins = {(p,l,e):n for p,l,e,n in json.loads(stored)}
            pct = bisect_right(SCORE_BOUNDARIES, row['score'])-1
            bins[pct,*old] -= 1
            bins[pct,*new] = bins.get((pct,*new),0)+1
            hist = [[*key,count] for key,count in bins.items() if count]
            conn.execute('UPDATE tiles SET histogram=? WHERE i=?', (canonical(hist), row['tile']))
        _save(conn, job)
        return job


def _point(row):
    d = dict(row)
    d['excluded'] = bool(d['excluded'])
    return d


def _viewport(conn, x, y, w, h, threshold, density, excluded):
    # A read snapshot keeps the view and the tile histograms consistent with
    # one another even if the worker adds another tile during this request.
    conn.execute('BEGIN')
    job = _read(conn)
    n = len(job['labels'])
    right, bottom = x+w, y+h
    if not all(math.isfinite(v) for v in (x, y, right, bottom)) or right <= x or bottom <= y:
        raise HTTPException(400, 'Invalid viewport.')
    def tiles():
        return conn.execute('SELECT * FROM tiles WHERE last_id>0 AND x<? AND x+w>? AND y<? AND y+h>?',
                            (right, x, bottom, y))

    def rows(tile):
        if threshold and not any((pct+1)/100 > threshold and (excluded or not hidden)
                                 for pct, _, hidden, _ in json.loads(tile['histogram'])):
            return ()
        return conn.execute('''SELECT id,x,y,w,h,score,original,label,excluded,revision FROM detections
            WHERE id BETWEEN ? AND ? AND x>=? AND x<? AND y>=? AND y<? AND score>=? AND excluded<=?''',
            (tile['first_id'], tile['last_id'], x, right, y, bottom, threshold, int(excluded)))

    if not density:
        points = []
        for tile in tiles():
            for row in rows(tile):
                points.append(_point(row))
                if len(points) > MAX_VISIBLE:
                    break
            if len(points) > MAX_VISIBLE:
                break
        if len(points) <= MAX_VISIBLE:
            return dict(points=points, bins=[], density=False, revision=job['revision'])

    # Tile granularity at large scales, finer bins at high magnification.
    # At most ~48 x 48 nonempty rectangles are returned.
    bx, by, bw, bh = job['bounds']
    cw, ch = _read(conn, 'plan')['step']
    detail = min(w, bw)/cw * (min(h, bh)/ch) < 64
    if detail:
        dx, dy = max(1., w/48), max(1., h/48)
        bx, by = x, y
    else:
        dx, dy = cw*math.ceil(w/cw/48), ch*math.ceil(h/ch/48)
    grid = {}
    def add(px, py, label, count):
        key = (math.floor((px-bx)/dx), math.floor((py-by)/dy))
        if key not in grid:
            grid[key] = [0]*n
        grid[key][label] += count
    for tile in tiles():
        tx, ty, tw, th = (tile[k] for k in ('x', 'y', 'w', 'h'))
        if (not detail and round(threshold*100)/100 == threshold
                and x <= tx and y <= ty and tx+tw <= right and ty+th <= bottom):
            for pct, label, hidden, count in json.loads(tile['histogram']):
                if pct >= round(threshold*100) and (excluded or not hidden):
                    add(tx, ty, label, count)
        else:
            for row in rows(tile):
                add(row['x'], row['y'], row['label'], 1)
    bins = []
    for (col, row), counts in grid.items():
        px, py = bx+col*dx, by+row*dy
        left, top = max(x, px, job['bounds'][0]), max(y, py, job['bounds'][1])
        bins.append(dict(x=left, y=top, w=min(px+dx, right, job['bounds'][0]+bw)-left,
                         h=min(py+dy, bottom, job['bounds'][1]+bh)-top, counts=counts))
    return dict(points=[], bins=bins, density=True, revision=job['revision'])


def _csv_text(value):
    # Don't allow a class name from an imported model to become a spreadsheet formula.
    s = str(value)
    return "'"+s if s.strip().startswith(('=', '+', '-', '@')) or s.startswith(('\t', '\r')) else s


def _export(path, geojson):
    """Stream a single transaction. Include excluded points and both labels."""
    with _db(path, streaming=True) as conn:
        conn.execute('BEGIN')
        job = _read(conn)
        # A local runtime error can include machine-specific paths.
        job.pop('error', None)
        labels = job['labels']
        provenance = slide_provenance(job)
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        if geojson:
            output.write('{"type":"FeatureCollection","coordinate_frame":'+canonical(provenance['coordinate_frame'])+',"run":')
            output.write(canonical(job))
            output.write(',"features":[')
        else:
            cols = ['run_id', 'slide_id', 'model_id', 'model_hash', 'scope', 'status', 'done', 'total']
            writer.writerow(cols + ['model_mpp', 'id', 'x_lvl0', 'y_lvl0', 'width_lvl0', 'height_lvl0',
                                    'score', 'original_label', 'reviewed_label', 'excluded', 'edit_revision',
                                    *provenance, 'slide_mpp_x', 'slide_mpp_y'])
            header = [_csv_text(job['id' if key == 'run_id' else key]) for key in cols] + [job['mpp']]
            metadata = [_csv_text(v) if v is not None else '' for v in provenance.values()]
            metadata.extend(job.get('slide_mpp') or [None, None])
        first = True
        for row in conn.execute('SELECT * FROM detections ORDER BY id'):
            orig, reviewed = labels[row['original']], labels[row['label']]
            if geojson:
                if not first:
                    output.write(',')
                first = False
                props = _point(row)
                props.update(original_label=orig, reviewed_label=reviewed, classification={'name': reviewed})
                output.write(canonical(dict(type='Feature', id=row['id'], properties=props,
                                            geometry=dict(type='Point', coordinates=[row['x'], row['y']]))))
            else:
                writer.writerow(header + [row[k] for k in ('id', 'x', 'y', 'w', 'h', 'score')]
                                + [_csv_text(orig), _csv_text(reviewed), row['excluded'], row['revision']]
                                + metadata)
            if output.tell() >= 65536:
                yield output.getvalue()
                output.seek(0)
                output.truncate()
        if geojson:
            output.write(']}')
        yield output.getvalue()


def _make_model(*args):
    from .local_runtime import LocalRuntime
    return LocalRuntime(*args)


class _Runs:
    """One local inference worker per app, independent from remote API jobs."""
    def __init__(self, data, get_slide, resolve_model):
        self.data = Path(data)
        self.root = self.data/'local_runs'
        self.root.mkdir(parents=True, exist_ok=True)
        self.get_slide, self.resolve_model = get_slide, resolve_model
        self.lock = threading.RLock()
        self.active = None

    def path(self, jid):
        path = self.root/(jid+'.sqlite')
        if not re.fullmatch('[a-f0-9]{32}', jid) or not path.is_file():
            raise HTTPException(404, 'Unknown model run.')
        return path

    def status(self, jid):
        with self.lock, _db(self.path(jid)) as conn:
            job = _read(conn)
            if self.active == jid and job['status'] not in ACTIVE:
                self.active = None
            if job['status'] in ACTIVE and self.active != jid:
                with conn:
                    job.update(status='paused', error='Interrupted. Resume from the last committed tile.')
                    _save(conn, job)
            return job

    def summaries(self):
        # Ignore interrupted imports and damaged databases in both history
        # lists. Keep the underlying files in place for recovery.
        for path in self.root.glob('*.sqlite'):
            try:
                job = self.status(path.stem)
                if all(k in job for k in ('id','slide_id','created_at','model_name','scope')):
                    yield job
            except (HTTPException, sqlite3.DatabaseError, ValueError, KeyError, TypeError):
                continue

    def _available(self):
        if self.active:
            raise HTTPException(409, 'Another local model is running. Pause it or wait for completion.')

    def create(self, body):
        slide = self.get_slide(body.slide_id)
        with self.lock:
            self._available()
        folder, manifest = self.resolve_model(body.model_id)
        plan, mask = _plan(self.data, body, slide, manifest)
        jid = uuid.uuid4().hex
        labels = manifest['labels']
        job = dict(id=jid, slide_id=body.slide_id, model_id=body.model_id, model_name=manifest['name'],
                   model_version=manifest.get('version'), model_format=manifest['format'],
                   stain=manifest.get('stain'), model_files=manifest.get('sha256', {}),
                   model_hash=plan['model_hash'], labels=labels, device=body.device, scope=body.scope,
                   bounds=plan['bounds'], mpp=manifest['mpp'], slide_mpp=plan['slide_mpp'],
                   **slide_provenance(plan),
                   upsampled=any(v > manifest['mpp']*1.01 for v in slide.mpp),
                   edge=manifest['edge'], created_at=_now(), status='running', error=None, done=0,
                   counts=[0]*len(labels), raw_counts=[0]*len(labels), excluded=0, revision=0,
                   region_id=plan['region_id'], region_revision=plan['region_revision'],
                   mask_revision=mask.metadata['revision'] if mask else None)
        with self.lock:
            self._available()
            temporary = self.root/(jid+'.tmp')
            try:
                with _db(temporary) as conn, conn:
                    conn.execute('PRAGMA journal_mode=WAL')
                    conn.executescript(SCHEMA)
                    conn.executemany('INSERT INTO tiles(i,x,y,w,h) VALUES(?,?,?,?,?)', _tiles(plan, mask))
                    job['total'] = conn.execute('SELECT count(*) FROM tiles').fetchone()[0]
                    if not job['total']:
                        raise ValueError('No eligible tiles in the selected area.')
                    conn.execute('INSERT INTO run VALUES(?,?)', (canonical(job), canonical(plan)))
                temporary.replace(self.root/(jid+'.sqlite'))
            finally:
                temporary.unlink(missing_ok=True)
            self._start(jid, slide, folder, manifest, mask)
        return job

    def pause(self, jid):
        with self.lock:
            job = self.status(jid)
            if job['status'] == 'running':
                with _db(self.path(jid)) as conn, conn:
                    conn.execute('BEGIN IMMEDIATE')
                    job = _read(conn)
                    if job['status'] == 'running':
                        job['status'] = 'pausing'
                        _save(conn, job)
            return job

    def resume(self, jid):
        job = self.status(jid)
        if job['status'] not in ('paused', 'failed'):
            raise HTTPException(409, 'Only paused or interrupted runs can be resumed.')
        slide = self.get_slide(job['slide_id'])
        folder, manifest = self.resolve_model(job['model_id'])
        with _db(self.path(jid)) as conn:
            plan = _read(conn, 'plan')
        if plan['model_hash'] != digest(manifest):
            raise HTTPException(409, 'The model changed. Start a new run to avoid mixing predictions.')
        if (plan['dimensions'] != list(slide.dimensions) or plan['slide_mpp'] != list(slide.mpp)
                or plan['source'] != _signature(slide) or not same_reader(plan, slide)):
            raise HTTPException(409, 'The source slide, reader or calibration changed. Start a new run.')
        mask = None
        if plan['mask']:
            mask = MaskStore(self.data/'masks').load(job['slide_id'], plan['mask']['revision'])
            if mask.metadata != plan['mask']:
                raise HTTPException(409, 'The saved tissue mask changed. Start a new run.')
        with self.lock:
            self._available()
            with _db(self.path(jid)) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                job = _read(conn)
                if job['status'] not in ('paused', 'failed'):
                    raise HTTPException(409, 'Run status changed. Refresh first.')
                job.update(status='running', error=None)
                _save(conn, job)
            self._start(jid, slide, folder, manifest, mask)
        return job

    def _start(self, jid, slide, folder, manifest, mask):
        self.active = jid
        thread = threading.Thread(target=self._worker, args=(jid, slide, folder, manifest, mask),
                                  name='pathadin-local-'+jid[:8], daemon=True)
        self.active_thread = thread
        try:
            thread.start()
        except Exception:
            self.active = None
            raise

    def _worker(self, jid, slide, folder, manifest, mask):
        try:
            with _db(self.path(jid)) as conn:
                conn.execute('PRAGMA synchronous=NORMAL')
                plan = _read(conn, 'plan')
                runtime = _make_model(folder, manifest, _read(conn)['device'])
                prediction_cache = {}
                while True:
                    job = _read(conn)
                    if job['status'] == 'pausing':
                        with conn:
                            conn.execute('BEGIN IMMEDIATE')
                            job = _read(conn)
                            job['status'] = 'paused'
                            _save(conn, job)
                        return
                    if job['status'] != 'running':
                        return
                    i = job['done']
                    tile = conn.execute('SELECT i,x,y,w,h FROM tiles WHERE i=?', (i,)).fetchone()
                    rows = _infer(slide, runtime, job, plan, mask, tile, prediction_cache)
                    if _commit_tile(conn, i, rows)['status'] == 'complete':
                        return
        except Exception as exc:
            with _db(self.path(jid)) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                job = _read(conn)
                job.update(status='failed', error=(str(exc) or type(exc).__name__)[:1000])
                _save(conn, job)
        finally:
            with self.lock:
                if self.active_thread is threading.current_thread():
                    self.active = None


def register_local_jobs(app, data: Path, get_slide, resolve_model, *, registry=None):
    runs = _Runs(data, get_slide, resolve_model)
    prefix = '/api/local/jobs'

    def checked(fn, *args):
        try:
            return fn(*args)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post(prefix)
    def create(body: RequestRun):
        return checked(runs.create, body)

    @app.get(prefix)
    def history(slide_id: str):
        result = [job for job in runs.summaries() if job['slide_id'] == slide_id]
        return {'jobs': sorted(result, key=lambda j: j['created_at'], reverse=True)}

    @app.get(prefix+'/{jid}')
    def status(jid: str):
        return runs.status(jid)

    @app.get('/api/local/recent')
    def recent():
        # A summary can be listed without opening the slide, even if its drive is offline.
        records = registry
        if records is None:
            registry_path = Path(data)/'slides.json'
            if not registry_path.exists():
                return {'runs': []}
            records = json.loads(registry_path.read_text(encoding='utf-8'))
        items = []
        for job in runs.summaries():
            slide = records.get(job['slide_id'])
            if slide and slide.get('name'):
                items.append(dict(id=job['id'], name=slide['name'], model=job['model_name'],
                                  scope=job['scope'], status=job['status'], created_at=job['created_at']))
        return {'runs':sorted(items, key=lambda x:x['created_at'], reverse=True)}

    @app.get(prefix+'/{jid}/slide')
    def reopen(jid: str):
        job = runs.status(jid)
        sid = job['slide_id']
        slide = runs.get_slide(sid)
        with _db(runs.path(jid)) as conn:
            plan = _read(conn, 'plan')
        if (plan['source'] != checked(_signature, slide)
                or plan['dimensions'] != list(slide.dimensions) or plan['slide_mpp'] != list(slide.mpp)
                or not same_reader(plan, slide)):
            raise HTTPException(409, 'The source, reader or calibration changed. Open the slide and start a new run.')
        return {'id':sid, 'name':Path(slide.path).name, **slide.info()}

    @app.post(prefix+'/{jid}/pause')
    def pause(jid: str):
        return runs.pause(jid)

    @app.post(prefix+'/{jid}/resume')
    def resume(jid: str):
        return checked(runs.resume, jid)

    @app.get(prefix+'/{jid}/points')
    def points(jid: str, x: float, y: float, w: float = Query(gt=0), h: float = Query(gt=0),
               threshold: float = Query(default=0, ge=0, le=1),
               density: bool = False, excluded: bool = False):
        with _db(runs.path(jid)) as conn:
            return _viewport(conn, x, y, w, h, threshold, density, excluded)

    @app.post(prefix+'/{jid}/review')
    def review(jid: str, body: Review):
        with _db(runs.path(jid)) as conn:
            return _edit(conn, body)

    def download(jid, fmt):
        path = runs.path(jid)
        geo = fmt == 'geojson'
        filename = 'pathadin-local-'+jid[:12]+'.'+fmt
        return StreamingResponse(_export(path, geo), media_type='application/geo+json' if geo else 'text/csv',
                                 headers={'Content-Disposition': 'attachment; filename="'+filename+'"'})

    @app.get(prefix+'/{jid}/export.csv')
    def csv_export(jid: str):
        return download(jid, 'csv')

    @app.get(prefix+'/{jid}/export.geojson')
    def geojson_export(jid: str):
        return download(jid, 'geojson')
