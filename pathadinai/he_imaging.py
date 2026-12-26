"""Calibrated H&E grids shared across views, with immutable lossless inputs.

Coordinates refer to the slide reader's uncropped level zero. Source rectangles use
half-open bounds. Neither the tissue mask nor the locator is a diagnostic label.
"""
from bisect import bisect_right
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import math
import re

import numpy as np
from PIL import Image, ImageChops, ImageDraw
from scipy.ndimage import label

from .fields import render
from .protocol import canonical, digest, slide_provenance
from .slide import png, rgb
from .tissue_mask import encode


_IMAGE_ID = re.compile(r'[a-f0-9]{16}-(?:[a-f0-9]{8}-[0-9]{6}-[0-9]{6}|map)')
_DEFAULT_REQUEST = 20_000_000


def base64_size(n):
    """RFC 4648 without line breaks, including any padding characters."""
    if not isinstance(n, int) or n < 0:
        raise ValueError('Image byte length must be a nonnegative integer.')
    return 4 * ((n + 2) // 3)


def _without(d, key):
    return digest({k: v for k, v in d.items() if k != key})


def _pair(values, name, integral=False):
    if (not isinstance(values, (tuple, list)) or len(values) != 2 or
            not all(isinstance(v, (int, float)) and not isinstance(v, bool) and
                    math.isfinite(v) and v > 0 and (not integral or int(v) == v)
                    for v in values)):
        raise ValueError(f'Check both axes of {name}. Two positive values are required.')
    return [int(v) if integral else float(v) for v in values]


def _axes(length, nominal, overlap):
    # Round both ends from the absolute origin. Even a fractional source field
    # (e.g. 2000 / 0.3) cannot accumulate an extra pixel per step.
    step = nominal * (1 - overlap)
    if step < 1:
        raise ValueError('Overlap and calibration produce a step below one source pixel.')
    start = Fraction(0)
    spans = []
    while True:
        lo, hi = round(start), round(start + nominal)
        if hi <= lo or len(spans) >= 1_000_000:
            raise ValueError('Unrepresentable field geometry. Check the scale and overlap.')
        spans.append((lo, min(length, hi), hi-lo))
        if hi >= length:
            return spans
        start += step


def _grid(spec, mpp, image_plan, dimensions):
    if spec.get('native_px') is not None:
        if spec.get('physical_um') is not None or spec.get('output_mpp') is not None:
            raise ValueError('A native field must keep its original pixel geometry.')
        out = _pair(spec['native_px'], 'native field size', True)
        size = [Fraction(v) for v in out]
        target = mpp
        nominal = [v*m for v, m in zip(out, mpp)]
    else:
        nominal = _pair(spec.get('physical_um'), 'physical field size')
        target = _pair(spec.get('output_mpp'), 'output MPP')
        size = [Fraction(str(v))/Fraction(str(m)) for v, m in zip(nominal, mpp)]
        out = [round(Fraction(str(v))/Fraction(str(m))) for v, m in zip(nominal, target)]
    if min(out) < 1 or max(out) > 8192:
        raise ValueError('Choose an output width and height in 1–8,192 pixels.')
    overlap = spec.get('overlap_fraction')
    if overlap is None:
        overlap = image_plan.get('overlap_fraction', 0.1)
    if not 0 <= overlap < 1:
        raise ValueError('Grid overlap must be in [0, 1).')
    padding = spec.get('edge_padding') or image_plan.get('edge_padding', 'white')
    if padding not in {'clip', 'white'}:
        raise ValueError('Choose white padding or clipped edges.')
    axes = [_axes(n, s, Fraction(str(overlap))) for n, s in zip(dimensions, size)]
    if len(axes[0])*len(axes[1]) > 1_000_000:
        raise ValueError('Over a million candidate fields in one grid. Check units and calibration.')
    return axes, dict(output_px=out, mpp=target, nominal_um=nominal,
                      overlap_fraction=overlap, edge_padding=padding)


def _mask_box(rect, mask):
    x, y, w, h = rect
    mw, mh = mask.image.size
    return (x*mw//mask.width, y*mh//mask.height,
            ((x+w)*mw+mask.width-1)//mask.width, ((y+h)*mh+mask.height-1)//mask.height)


def _field(key, name, grid, i, j, mpp, fragments):
    axes, meta = grid
    x, right, fw = axes[0][j]
    y, bottom, fh = axes[1][i]
    ow, oh = meta['output_px']
    w, h = right-x, bottom-y
    valid = [max(1, round(w*ow/fw)), max(1, round(h*oh/fh))]
    fid = f'{key}-{meta["token"]}-{i:06d}-{j:06d}'
    return dict(id=fid, grid=name, rect=[x, y, w, h], col=j, row=i,
                mpp=meta['mpp'], valid_px=valid,
                output_px=meta['output_px'] if meta['edge_padding']=='white' else valid,
                physical_size_um=[w*mpp[0], h*mpp[1]],
                effective_mpp=[w*mpp[0]/valid[0], h*mpp[1]/valid[1]],
                center_um=[(x+w/2)*mpp[0], (y+h/2)*mpp[1]],
                fragment=fragments[0] if fragments else 0,
                fragments=fragments, context_only=not fragments)


def _link_fields(fields, grids, key, mpp):
    """Resolve the centre of the valid (unpadded) detail region in physical space."""
    if 'architecture' not in grids or 'detail' not in grids:
        raise ValueError('The centre link requires the detail and architecture grids.')
    grid = grids['architecture']
    boundaries = [([lo for lo, _, _ in axis], [hi for _, hi, _ in axis]) for axis in grid[0]]
    links = {}
    weights = [Fraction(str(m))**2 for m in mpp]
    # Compare squared distances with integers in a common physical unit.
    wx, wy = weights[0].numerator*weights[1].denominator, weights[1].numerator*weights[0].denominator
    details = [f for f in fields.values() if f['grid']=='detail']
    for f in details:
        x, y, w, h = f['rect']
        cx, cy = 2*x+w, 2*y+h
        cols, rows = [range(bisect_right(hi, c/2), bisect_right(lo, c/2))
                      for c, (lo, hi) in zip((cx, cy), boundaries)]
        candidates = []
        for i in rows:
            for j in cols:
                parent = _field(key, 'architecture', grid, i, j, mpp, [])
                a, b, u, v = parent['rect']
                distance = (2*a+u-cx)**2*wx + (2*b+v-cy)**2*wy
                candidates.append((distance, parent['id'], parent))
        if not candidates:
            raise ValueError(f'No architectural field contains the valid centre of {f["id"]}.')
        _, aid, parent = min(candidates)
        # A tiny fragment can intersect a detail field while its centre is
        # on glass. Include the same explicit context on architecture-only.
        if aid not in fields:
            parent['fragment'] = f['fragment']
            fields[aid] = parent
        links[f['id']] = aid
    return links


def plan_geometry(slide, mask, protocol, slide_key, views=None):
    """Return all required field geometries before rendering or transport."""
    manifest, _ = _geometry_with_mask(slide, mask, protocol, slide_key, views)
    return manifest


def _geometry_with_mask(slide, mask, protocol, slide_key, views):
    if not isinstance(slide_key, str) or not slide_key.strip():
        raise ValueError('A unique slide key is required.')
    key = sha256(slide_key.encode('utf-8')).hexdigest()[:16]
    if getattr(slide, 'pixel_only', False):
        raise ValueError('Enter measured MPP-X and MPP-Y before preparing a protocol.')
    mpp = _pair(slide.mpp, 'source MPP')
    info = slide.info()
    if info.get('mpp') is not None and list(info['mpp']) != mpp:
        raise ValueError('Conflicting slide calibration. Confirm both measured MPP values.')
    if info.get('mpp_source') == 'metadata' and getattr(slide, 'handle', None) is not None:
        props = slide.handle.properties
        try:
            scanner = [float(props['openslide.mpp-'+axis]) for axis in ('x','y')]
        except (KeyError, ValueError, TypeError):
            raise ValueError('Missing scanner spacing. Enter both measured MPP values.') from None
        if not all(math.isclose(a,b,rel_tol=1e-8) for a,b in zip(mpp,scanner)):
            raise ValueError('Scanner calibration conflict. Confirm both measured MPP values.')
    dimensions = _pair(slide.dimensions, 'slide dimensions', True)
    if mask is None or not mask.metadata.get('reviewed'):
        raise ValueError('Review and save the tissue mask before planning the slide.')
    if dimensions != [mask.width, mask.height]:
        raise ValueError('The mask does not match the slide dimensions.')
    if not mask.image.getbbox():
        raise ValueError('The reviewed tissue mask is empty.')
    mask_data = mask.saved_png()
    if mask_data is None and mask.metadata.get('sha256'):
        mask_data = encode(mask.image)
        if sha256(mask_data).hexdigest() != mask.metadata['sha256']:
            raise ValueError('The reviewed mask no longer matches its saved revision.')
    plan = protocol['image_plan']
    if plan.get('format','png_lossless')!='png_lossless' or plan.get('coverage','all_mask_intersecting')!='all_mask_intersecting':
        raise ValueError('These protocols require lossless PNG and all mask-intersecting fields.')
    selected = list(plan['views'] if views is None else views)
    if not selected or len(set(selected)) != len(selected) or set(selected)-plan['views'].keys():
        raise ValueError('Choose distinct, declared viewing modes.')
    specs = [plan['views'][view] for view in selected]
    requested = set()
    for spec in specs:
        names = spec['grids']
        if not names or len(set(names)) != len(names) or set(names)-plan['grids'].keys():
            raise ValueError('A view must reference one or more distinct declared grids.')
        if spec.get('link') not in {None, '', 'none', 'detail_center_in_architecture'}:
            raise ValueError('Unknown grid linkage rule.')
        if spec.get('link')=='detail_center_in_architecture' and not {'detail','architecture'}.issubset(names):
            raise ValueError('The centre link requires both named grids in this view.')
        requested.update(names)
    linked = any(s.get('link')=='detail_center_in_architecture' for s in plan['views'].values())
    needed = set(requested)
    if linked and 'architecture' in needed:
        needed.add('detail')  # Geometry only if the current request is architecture-only.
    components, n_fragments = label(np.asarray(mask.image)>0, structure=np.ones((3,3),dtype=bool))
    grids, fields, coverage = {}, {}, {}
    for name in sorted(needed):
        if name in {'locator','overview','map'}:
            raise ValueError('Reserved grid name for the slide map.')
        grid = _grid(plan['grids'][name], mpp, plan, dimensions)
        axes, meta = grid
        meta['token'] = digest([name, meta, mpp])[:8]
        if any(g[1]['token']==meta['token'] for g in grids.values()):
            raise ValueError('Grid identifier collision. Rename one grid.')
        grids[name] = grid
        covered = Image.new('L',mask.image.size)
        draw = ImageDraw.Draw(covered)
        selected_count = 0
        for i, (y, bottom, _) in enumerate(axes[1]):
            for j, (x, right, _) in enumerate(axes[0]):
                a,b,c,d = _mask_box((x,y,right-x,bottom-y), mask)
                region = components[b:d,a:c]
                if not region.any():
                    continue
                ids, counts = np.unique(region[region>0], return_counts=True)
                fragments = ids[np.lexsort((ids,-counts))].tolist()
                f = _field(key, name, grid, i, j, mpp, fragments)
                fields[f['id']] = f
                selected_count += 1
                draw.rectangle((a,b,c-1,d-1), fill=255)
        total = len(axes[0])*len(axes[1])
        gaps = ImageChops.subtract(mask.image, covered).histogram()[255]
        if gaps or not selected_count:
            raise ValueError(f'{name} has {gaps} uncovered mask pixels. Verify geometry before running.')
        coverage[name] = dict(meta, candidates=total, selected=selected_count,
                              skipped=total-selected_count, context_fields=0, mask_pixels_uncovered=gaps)
    links = {}
    if linked and 'architecture' in needed:
        links = _link_fields(fields, grids, key, mpp)
        extras = sum(f['context_only'] for f in fields.values())
        coverage['architecture']['context_fields'] = extras
        coverage['architecture']['skipped'] -= extras
    if requested != needed:
        fields = {k:f for k,f in fields.items() if f['grid'] in requested}
        coverage = {k:m for k,m in coverage.items() if k in requested}
        links = {}
    return dict(format_version='he-grids-1', slide_token=key, protocol_hash=digest(protocol),
                slide=dict(dimensions=dimensions, mpp=mpp, **slide_provenance(info)),
                mask={k:mask.metadata.get(k) for k in ('revision','sha256','reviewed','mask_dimensions',
                                                       'slide_dimensions','selected_fraction','algorithm')},
                fragment_count=int(n_fragments), grids=coverage, fields=fields, links=links,
                views={name:{} for name in selected}), mask_data


def _pixels(slide, field):
    x, y, w, h = field['rect']
    ow, oh = field['valid_px']
    ratio = min(w/ow, h/oh)
    if not slide.raster:
        ds = max((d for d in slide.downsamples if d <= ratio), default=1.)
        if math.ceil(w/ds)*math.ceil(h/ds) > 67_108_864:
            raise ValueError(f'{field["id"]} would require a source read over 64 megapixels. '
                             'Use a pyramidal file or revise the scale in a new protocol.')
    if slide.raster or ratio >= 1:
        image = render(slide, field['rect'], (ow, oh))
    else:
        # A sub-pixel sliver at the edge may still need a single output pixel.
        with slide.lock:
            image = rgb(slide.handle.read_region((x,y), 0, (w,h)))
        image = image.resize((ow, oh), Image.Resampling.LANCZOS)
    if [ow, oh] != field['output_px']:
        padded = Image.new('RGB', tuple(field['output_px']), 'white')
        padded.paste(image, (0,0))
        image = padded
    return image


def _save(folder, field, image):
    # Copy pixels onto a fresh surface to strip all source metadata. Pillow
    # copies them directly, without allocating an additional packed RGB buffer.
    clean = Image.new('RGB', image.size)
    clean.paste(rgb(image))
    data = png(clean)
    target = folder/(field['id']+'.png')
    if target.exists():
        if target.read_bytes() != data:
            raise ValueError('This image ID already has different bytes. Prepare a new revision.')
    else:
        target.write_bytes(data)
    field.update(sha256=sha256(data).hexdigest(), bytes=len(data), base64_bytes=base64_size(len(data)))


def _neighbour(a, b):
    x,y,w,h = a['rect']
    u,v,p,q = b['rect']
    return x <= u+p and u <= x+w and y <= v+q and v <= y+h


def _ordered(fields, names, links):
    # Sort linked scales around their common architectural anchor. Within a
    # fragment, only touching/overlapping neighbours are admitted to a batch.
    def key(f):
        parent = fields[links[f['id']]] if f['id'] in links else f
        return (f['fragment'], *reversed(parent['center_um']), parent['id'],
                parent is not f, *reversed(f['center_um']), f['id'])
    return sorted((f for f in fields.values() if f['grid'] in names), key=key)


class PackingError(ValueError):
    """The frozen inputs cannot fit the active limits without loss."""


def _model_id(model):
    return model.get('id') or model.get('provider', 'openai')+'/'+model.get('model','')


def _limits(protocol, models):
    inf = protocol.get('inference', {})
    count = int(inf.get('max_batch_fields', 6))
    request = int(inf.get('max_request_bytes', _DEFAULT_REQUEST))
    images = int(inf.get('max_images', count+1))
    image_bytes = int(inf.get('max_image_base64_bytes', 8*1024**2))
    batch_bytes = int(inf.get('max_batch_base64_bytes', 12*1024**2))
    for model in models:
        request = min(request, int(model.get('max_request_bytes', request)))
        images = min(images, int(model.get('max_images', images)))
        image_bytes = min(image_bytes, int(model.get('max_image_base64_bytes', image_bytes)))
        batch_bytes = min(batch_bytes, int(model.get('max_batch_base64_bytes', batch_bytes)))
    if min(count, request, images, image_bytes, batch_bytes) < 1:
        raise PackingError('All field, image and request limits must be positive.')
    return dict(max_batch_fields=count, max_request_bytes=request, max_images=images,
                max_image_base64_bytes=image_bytes, max_batch_base64_bytes=batch_bytes)


def _batch(protocol, models, manifest, view, fields, number):
    from .he_engine import image_request_bytes
    spec = protocol['image_plan']['views'][view]
    ids = [f['id'] for f in fields]
    image_ids = ids.copy()
    if spec.get('locator') or spec.get('overview'):
        image_ids.insert(0,manifest['slide_token']+'-map')
    limits = manifest['limits']
    length = sum(manifest['fields'][i]['base64_bytes'] for i in image_ids)
    if len(image_ids) > limits['max_images']:
        raise PackingError(f'{len(image_ids)} images including context exceed the '
                           f'{limits["max_images"]} image limit.')
    if length > limits['max_batch_base64_bytes']:
        raise PackingError(f'{length} base64 bytes including context exceed the '
                           f'{limits["max_batch_base64_bytes"]} byte batch limit.')
    max_body = limits['max_request_bytes']
    batch = dict(id=f'b{number:06d}', field_ids=ids, image_ids=image_ids,
                 image_hashes=[manifest['fields'][i]['sha256'] for i in image_ids],
                 fragment=fields[0]['fragment'], base64_bytes=length, request_bytes={},
                 center_um=[sum(f['center_um'][dim] for f in fields)/len(fields) for dim in (0,1)],
                 max_request_bytes=max_body)
    for model in models:
        size = image_request_bytes(protocol, model, manifest, view, batch)
        identity = _model_id(model)
        if identity in batch['request_bytes']:
            raise ValueError('The comparison contains duplicate model IDs.')
        if size > max_body:
            raise PackingError(f'{identity} request requires {size} bytes including prompts and '
                               f'transport JSON. The shared body limit is {max_body} bytes.')
        batch['request_bytes'][identity] = size
    batch['plan_hash'] = digest(batch)
    return batch


def _pack(protocol, models, manifest, view):
    from .he_engine import planned_calls
    spec = protocol['image_plan']['views'][view]
    names = spec['grids']
    links = manifest['links'] if spec.get('link')=='detail_center_in_architecture' else {}
    ordered = _ordered(manifest['fields'], names, links)
    batches = []
    limit = manifest['limits']['max_batch_fields']

    def split_group(group):
        # A previous split can remove the field that connected two regions
        # (for example a shared architecture field). Recheck both halves.
        for i in range(1, len(group)):
            if not any(_neighbour(group[i], other) for other in group[:i]):
                split_group(group[:i])
                split_group(group[i:])
                return
        try:
            batch = _batch(protocol, models, manifest, view, group, len(batches)+1)
        except PackingError as exc:
            if len(group) == 1:
                raise PackingError(f'{view} / {group[0]["id"]} cannot fit as a single field. {exc}') from exc
            middle = len(group)//2
            split_group(group[:middle])
            split_group(group[middle:])
        else:
            batches.append(batch)

    group = []
    for field in ordered:
        if group and (len(group)>=limit or group[0]['fragment']!=field['fragment'] or
                      not any(_neighbour(field, item) for item in group)):
            split_group(group)
            group = []
        group.append(field)
    if group:
        split_group(group)
    ids = [f['id'] for f in ordered]
    if not batches:
        raise ValueError(f'{view} has no eligible fields.')
    v = manifest['views'][view]
    v.update(field_ids=ids, grids=list(names), field_count=len(ids), batches=batches,
             link=spec.get('link') or 'none',
             batch_count=len(batches), base64_bytes=sum(b['base64_bytes'] for b in batches),
             locator=bool(spec.get('locator') or spec.get('overview')))
    v['planned_calls'] = planned_calls(protocol, manifest, view)
    v['plan_hash'] = digest(v)


def prepare(slide, mask, protocol, folder: Path, slide_key: str, views=None, models=None):
    """Freeze one set of PNGs and a common partition before any model calls.

    The caller allocates a fresh folder per revision. A valid manifest is written
    last. No image is silently reduced or re-encoded to satisfy a size limit.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if (folder/'manifest.json').exists():
        raise ValueError('This plan is already frozen. Use a new folder for another revision.')
    manifest, mask_data = _geometry_with_mask(slide, mask, protocol, slide_key, views)
    models = list(models or [])
    manifest['limits'] = _limits(protocol, models)
    manifest['models_hash'] = digest(models)
    manifest['model_hashes'] = {_model_id(m):digest(m) for m in models}
    if mask_data is None:
        mask_data = encode(mask.image)
        manifest['mask']['sha256'] = sha256(mask_data).hexdigest()
    (folder/'tissue-mask.png').write_bytes(mask_data)
    plan = protocol['image_plan']
    specs = [plan['views'][v] for v in manifest['views']]
    if any(v.get('locator') or v.get('overview') for v in specs):
        edge = int(plan.get('locator_edge', 1024))
        if not 1 <= edge <= 4096:
            raise ValueError('Choose a locator edge from 1 to 4,096 pixels.')
        image = slide.overview(edge)
        fid = manifest['slide_token']+'-map'
        size = [n*m for n,m in zip(slide.dimensions, slide.mpp)]
        field = dict(id=fid, grid='locator', rect=[0,0,*slide.dimensions],
                     mpp=[u/n for u,n in zip(size,image.size)], physical_size_um=size,
                     output_px=list(image.size), valid_px=list(image.size), context_only=True,
                     fragment=0, fragments=[], center_um=[u/2 for u in size])
        manifest['fields'][fid] = field
        _save(folder, field, image)
    limit = manifest['limits']['max_image_base64_bytes']
    for f in manifest['fields'].values():
        if f['grid']!='locator':
            _save(folder, f, _pixels(slide, f))
        if f['base64_bytes'] > limit:
            raise PackingError(f'{f["grid"]} image {f["id"]} requires {f["base64_bytes"]} '
                               f'base64 bytes ({f["bytes"]} PNG bytes), above the {limit} byte limit.')
    for view in manifest['views']:
        _pack(protocol, models, manifest, view)
    manifest['fingerprint'] = digest(manifest)
    verify_manifest(manifest)
    (folder/'manifest.json').write_text(canonical(manifest),encoding='utf-8')
    return manifest


def _verify_batch(fields, batch):
    if batch.get('plan_hash') != _without(batch, 'plan_hash'):
        raise ValueError('Batch order or metadata changed after planning.')
    ids = batch['image_ids']
    if (len(set(ids)) != len(ids) or any(i not in fields or not _IMAGE_ID.fullmatch(i) for i in ids)
            or [fields[i]['sha256'] for i in ids] != batch['image_hashes']):
        raise ValueError('Batch image IDs or ordered hashes do not match the manifest.')
    if sum(fields[i]['base64_bytes'] for i in ids) != batch['base64_bytes']:
        raise ValueError('Batch image size does not match the manifest.')


def verify_manifest(manifest):
    """Check plan integrity and complete, nonduplicated field membership."""
    if manifest.get('fingerprint') != _without(manifest, 'fingerprint'):
        raise ValueError('The slide plan changed after preparation.')
    fields = manifest['fields']
    for name, view in manifest['views'].items():
        if view.get('plan_hash') != _without(view, 'plan_hash'):
            raise ValueError(f'{name} plan hash mismatch.')
        planned = []
        for batch in view['batches']:
            _verify_batch(fields, batch)
            expected = ([manifest['slide_token']+'-map'] if view['locator'] else []) + batch['field_ids']
            if expected != batch['image_ids']:
                raise ValueError('Unexpected image composition or locator.')
            planned.extend(batch['field_ids'])
        required = {i for i,f in fields.items() if f['grid'] in view['grids']}
        if planned != view['field_ids'] or set(planned) != required or len(planned) != len(required):
            raise ValueError(f'{name} has missing, duplicated or reordered fields.')
    return True


def verified_images(manifest, folder, batch):
    """Load exact payload bytes and verify their identity immediately before use."""
    images = []
    fields = manifest['fields']
    _verify_batch(fields, batch)
    for fid in batch['image_ids']:
        f = fields[fid]
        try:
            data = (Path(folder)/(fid+'.png')).read_bytes()
        except OSError as exc:
            raise ValueError(f'Cannot read planned field {fid}.') from exc
        if len(data)!=f['bytes'] or base64_size(len(data))!=f['base64_bytes'] or sha256(data).hexdigest()!=f['sha256']:
            raise ValueError(f'PNG hash or size mismatch for {fid}.')
        images.append((fid,data))
    return images
