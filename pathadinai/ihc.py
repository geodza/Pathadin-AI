"""Local, auditable DAB/haematoxylin measurements. Not a tumour classifier.

Counts belong to non-overlapping cores; a read halo supplies segmentation context.
All exported coordinates are uncropped level-zero slide pixels.
"""
import math
import re
from typing import Literal

from PIL import Image, ImageDraw
from pydantic import BaseModel, Field, model_validator

ALGORITHM = 'ihc-independent-nuclei-v3'
COLORS = [(67, 133, 224, 160), (255, 202, 58, 180), (243, 130, 43, 185), (220, 55, 83, 195)]


def dependencies():
    try:
        import numpy as np
        from scipy import ndimage as ndi
        from skimage import color, filters, measure, segmentation, feature
    except ImportError as exc:
        raise ValueError('IHC needs NumPy, SciPy and scikit-image. Close the app and run Setup again.') from exc
    return np, ndi, color, filters, measure, segmentation, feature


def markers(text):
    names = [s.strip() for s in re.split('[,;，\n]', text) if s.strip()]
    result = []
    for name in names:
        if len(name) > 80:
            raise ValueError('Each marker name must be at most 80 characters')
        if name.casefold() not in {r['name'].casefold() for r in result}:
            key = re.sub(r'[^A-Z0-9]', '', name.upper())
            her2 = key in {'HER2', 'HER2NEU', 'CERBB2'}
            profile = 'membrane' if her2 else 'nuclear' if key in {'ER', 'PR', 'KI67', 'ESR1', 'PGR'} else None
            result.append({'name': name, 'suggested_profile': profile, 'suggested_scoring': 'her2_breast' if her2 else 'generic'})
    if not 1 <= len(result) <= 30:
        raise ValueError('Enter 1–30 marker names, separated by commas')
    return result


class Settings(BaseModel):
    profile: Literal['nuclear', 'membrane', 'cytoplasmic', 'her2'] = 'nuclear'
    scoring: Literal['generic', 'her2_breast', 'her2_breast_2026', 'er_breast_2020', 'pr_breast_2020'] = 'generic'
    workflow_mode: Literal['manual', 'automatic'] = 'manual'
    organ: str = Field(default='', max_length=120)
    sampling: Literal['all', 'hotspot_1000'] = 'all'
    protocol_context_confirmed: bool = False
    her2_context_confirmed: bool = False
    scope: Literal['tumour', 'region', 'tissue', 'whole'] = 'tumour'
    region_id: str | None = None
    resolution: Literal['native', 'mpp', 'magnification'] = 'native'
    target_mpp: float = Field(default=0.5, ge=0.05, le=5)
    magnification: float = Field(default=20, ge=1, le=100)
    field_unit: Literal['um', 'px'] = 'um'
    field_size: float = Field(default=1000, ge=128, le=10000)
    # Morphology units are microns / square microns on calibrated slides,
    # analysis pixels / square analysis pixels otherwise. Never invent MPP.
    min_area: float = Field(default=12, ge=2, le=1000)
    max_area: float = Field(default=350, ge=10, le=5000)
    seed_distance: float = Field(default=3, ge=0.5, le=30)
    signal_floor: float = Field(default=0.08, ge=0.005, le=3)
    threshold_mode: Literal['auto', 'fixed'] = 'auto'
    dab_thresholds: tuple[float, float, float] = (0.10, 0.25, 0.50)
    ring_inner: float = Field(default=1, ge=0, le=20)
    ring_outer: float = Field(default=4, ge=0.5, le=30)
    completeness: float = Field(default=0.85, ge=0.5, le=1)
    sector_positive_fraction: float = Field(default=0.10, ge=0.01, le=1)

    @model_validator(mode='after')
    def ordered(self):
        if self.max_area <= self.min_area:
            raise ValueError('Maximum nucleus area must exceed minimum area')
        a, b, c = self.dab_thresholds
        if not all(math.isfinite(v) for v in (a, b, c)) or not 0 < a < b < c <= 5:
            raise ValueError('DAB thresholds must increase: 0 < weak < moderate < strong ≤ 5')
        if self.ring_outer <= self.ring_inner:
            raise ValueError('Outer membrane-ring distance must exceed inner distance')
        if self.scoring.startswith('her2_breast') and self.profile != 'membrane':
            raise ValueError('The HER2 breast rule requires the membrane compartment')
        if self.scoring in {'er_breast_2020', 'pr_breast_2020'} and self.profile != 'nuclear':
            raise ValueError('ER/PR breast scoring requires nuclear measurement')
        return self


def geometry(slide, settings):
    mpp = slide.info()['mpp']
    calibrated = bool(mpp and all(v and v > 0 for v in mpp))
    if settings.resolution == 'native':
        scale = [1., 1.]
    elif settings.resolution == 'mpp':
        if not calibrated:
            raise ValueError('Target MPP needs measured slide calibration. Use native pixels or reopen with MPP.')
        scale = [max(1., settings.target_mpp / v) for v in mpp]
    else:
        try:
            objective = float(slide.info().get('objective') or 0)
        except (TypeError, ValueError):
            objective = 0
        if not calibrated or objective <= 0:
            raise ValueError('Nominal magnification needs scanner objective and MPP. Use native or measured MPP.')
        scale = [max(1., objective / settings.magnification)] * 2
    effective = [mpp[i] * scale[i] for i in range(2)] if calibrated else None
    if settings.field_unit == 'um' and not calibrated:
        raise ValueError('Micron field size needs calibration. Select source pixels for uncalibrated images.')
    requested = [max(1, round(settings.field_size / v)) for v in mpp] if settings.field_unit == 'um' else [round(settings.field_size)] * 2
    # Subdivide large requested fields without changing resolution or coverage.
    core = [max(1, min(requested[i], int(1536 * scale[i]))) for i in range(2)]
    unit = effective or [1., 1.]
    radius = max(16., math.sqrt(settings.max_area / math.pi) * 2 + settings.ring_outer)
    halo = [math.ceil(max(16, radius / unit[i]) * scale[i]) for i in range(2)]
    if any(halo[i] / scale[i] > 512 for i in range(2)):
        raise ValueError('Nucleus/halo size is too large at this resolution; reduce maximum nucleus area or use coarser MPP.')
    return {'scale': scale, 'mpp': mpp if calibrated else None, 'effective_mpp': effective,
            'core_size': core, 'requested_field_size_px': requested, 'subdivided': core != requested,
            'halo': halo, 'morphology_units': 'µm / µm²' if calibrated else 'analysis px / px²'}


def region_mask(size, dimensions, regions, scope, region_id=None, tissue=None):
    """Conservative overview is for scheduling only; exact polygons gate centroids."""
    sx, sy = size[0] / dimensions[0], size[1] / dimensions[1]
    out = Image.new('L', size, 0)
    if scope == 'whole':
        out.paste(255, (0, 0, *size))
    elif scope == 'tissue':
        if tissue is None:
            raise ValueError('Save a reviewed tissue mask first')
        out = tissue.resize(size, Image.Resampling.BOX).point([0]+[255]*255)
    else:
        selected = [r for r in regions if r['kind'] == 'tumour'] if scope == 'tumour' else [r for r in regions if r['id'] == region_id and r['kind'] not in {'exclusion', 'artifact'}]
        if not selected:
            raise ValueError('Save tumour regions first, or select a saved region / reviewed tissue mask')
        draw = ImageDraw.Draw(out)
        for r in selected:
            draw.polygon([(x * sx, y * sy) for x, y in r['points']], fill=255)
    draw = ImageDraw.Draw(out)
    for r in regions:
        if r['kind'] in {'exclusion', 'artifact'}:
            draw.polygon([(x * sx, y * sy) for x, y in r['points']], fill=0)
    return out


def plan(slide, settings, regions, tissue):
    from .tissue_mask import TissueMask
    g = geometry(slide, settings)
    w, h = slide.dimensions
    size = (max(1, round(w * min(1, 2048 / max(w, h)))), max(1, round(h * min(1, 2048 / max(w, h)))))
    # Do not let a coarse exclusion raster erase adjacent included tissue.
    scheduling_regions = [r for r in regions if r['kind'] not in {'exclusion', 'artifact'}]
    overview_mask = tissue.resize(size, Image.Resampling.NEAREST) if settings.scope == 'whole' and tissue is not None else region_mask(size, (w, h), scheduling_regions, settings.scope, settings.region_id, tissue)
    bbox = overview_mask.getbbox()
    if not bbox:
        raise ValueError('The selected counting area is empty')
    schedule = TissueMask(overview_mask, {'slide_dimensions': [w, h]})
    cw, ch = g['core_size']
    # Use the overview only to reject definite background; expand one pixel for
    # conservative scheduling. The per-field gate uses original polygons/mask.
    from PIL import ImageFilter
    schedule.image = schedule.image.filter(ImageFilter.MaxFilter(3))
    x0 = max(0, math.floor(bbox[0] * w / size[0] / cw) * cw - cw)
    y0 = max(0, math.floor(bbox[1] * h / size[1] / ch) * ch - ch)
    x1 = min(w, math.ceil(bbox[2] * w / size[0]) + cw)
    y1 = min(h, math.ceil(bbox[3] * h / size[1]) + ch)
    fields = []
    if math.ceil((x1-x0)/cw) * math.ceil((y1-y0)/ch) > 1000000:
        raise ValueError('This plan is too large. Choose larger fields or smaller saved counting regions.')
    for y in range(y0, y1, ch):
        for x in range(x0, x1, cw):
            core = [x, y, min(cw, w-x), min(ch, h-y)]
            if not schedule.intersects(core):
                continue
            hx, hy = g['halo']
            left, top = max(0, x-hx), max(0, y-hy)
            rect = [left, top, min(w, x+core[2]+hx)-left, min(h, y+core[3]+hy)-top]
            pixels = [max(1, round(rect[2+i] / g['scale'][i])) for i in range(2)]
            fields.append({'index': len(fields), 'core': core, 'rect': rect, 'pixels': pixels,
                           'effective_mpp': [rect[i+2]*g['mpp'][i]/pixels[i] for i in range(2)] if g['mpp'] else None})
            if len(fields) > 20000:
                raise ValueError('More than 20,000 fields. Use larger regions in separate runs or a coarser counting resolution.')
    np, *_ = dependencies()
    # Median coordinates from two marginal histograms avoid allocating two
    # full int64 arrays of selected pixel coordinates on large tissue masks.
    pixels = np.asarray(overview_mask)
    def median(axis):
        counts = np.count_nonzero(pixels, axis=axis).cumsum()
        n = int(counts[-1])
        return float(np.searchsorted(counts, [(n+1)//2, n//2+1]).mean())
    center = [median(0)*w/size[0], median(1)*h/size[1]]
    # Prefer a tissue-rich core, then distance to the selected tissue's center.
    def priority(f):
        x, y, fw, fh = f['core']
        box = (int(x*size[0]/w), int(y*size[1]/h), max(int(x*size[0]/w)+1, math.ceil((x+fw)*size[0]/w)), max(int(y*size[1]/h)+1, math.ceil((y+fh)*size[1]/h)))
        crop = overview_mask.crop(box)
        fraction = crop.histogram()[255] / (crop.width*crop.height)
        return (fraction < .5, (x+fw/2-center[0])**2+(y+fh/2-center[1])**2)
    preview = min(fields, key=priority)['index']
    return {'geometry': g, 'fields': fields, 'preview_index': preview}


def gate_for_field(field, dimensions, regions, settings, tissue):
    x, y, w, h = field['rect']
    pw, ph = field['pixels']
    out = Image.new('L', (pw, ph), 0)
    if settings.scope == 'whole':
        out.paste(255, (0, 0, pw, ph))
    elif settings.scope == 'tissue':
        tw, th = tissue.size
        out = tissue.resize((pw, ph), Image.Resampling.NEAREST,
                            box=(x*tw/dimensions[0], y*th/dimensions[1], (x+w)*tw/dimensions[0], (y+h)*th/dimensions[1]))
    else:
        selected = [r for r in regions if r['kind'] == 'tumour'] if settings.scope == 'tumour' else [r for r in regions if r['id'] == settings.region_id]
        draw = ImageDraw.Draw(out)
        for r in selected:
            draw.polygon([((a-x)*pw/w, (b-y)*ph/h) for a, b in r['points']], fill=255)
    draw = ImageDraw.Draw(out)
    for r in regions:
        if r['kind'] in {'exclusion', 'artifact'}:
            draw.polygon([((a-x)*pw/w, (b-y)*ph/h) for a, b in r['points']], fill=0)
    return out


def quantify(image, field, gate, settings):
    np, ndi, color, filters, measure, segmentation, feature = dependencies()
    rgb = np.asarray(image.convert('RGB'), dtype=np.float32) / 255.
    hed = color.rgb2hed(rgb) * math.log(1e6)
    h, dab = np.maximum(0, hed[..., 0]), np.maximum(0, hed[..., 2])
    units = field['effective_mpp'] or [1., 1.]
    pixel_area = units[0]*units[1]
    sigma = [max(.5, .45/units[1]), max(.5, .45/units[0])]
    gate_array = np.asarray(gate) > 0
    # Detect the haematoxylin population independently of brown stain strength.
    # A single Otsu threshold on H + DAB can select only the dark brown nuclei
    # and discard pale negative nuclei from the denominator. Nuclear DAB can
    # obscure H, so it supplies a separate candidate mask, not a shared cutoff.
    channels = {'hematoxylin': h}
    if settings.profile == 'nuclear':channels['nuclear_dab'] = dab
    thresholds = {}
    foreground = np.zeros(h.shape, dtype=bool)
    for name, channel in channels.items():
        smooth = ndi.gaussian_filter(channel, sigma)
        sample = smooth[gate_array]
        cutoff = settings.signal_floor
        if settings.threshold_mode == 'auto' and sample.size > 16 and float(sample.max()-sample.min()) > .001:
            cutoff = max(cutoff, float(filters.threshold_otsu(sample)))
        thresholds[name] = float(cutoff)
        foreground |= smooth >= cutoff
    # Merge candidates before watershed: a nucleus visible in both channels
    # is one object. Membrane/cytoplasmic DAB never creates nuclear candidates.
    foreground = ndi.binary_fill_holes(foreground)
    foreground = ndi.binary_opening(foreground, iterations=1)
    distance = ndi.distance_transform_edt(foreground, sampling=(units[1], units[0]))
    # Elliptical footprint keeps seed spacing physical even for anisotropic MPP.
    rx, ry = [max(1, math.ceil(settings.seed_distance/u)) for u in units]
    gy, gx = np.ogrid[-ry:ry+1, -rx:rx+1]
    footprint = (gx*units[0])**2+(gy*units[1])**2 <= settings.seed_distance**2
    coords = feature.peak_local_max(distance, footprint=footprint, labels=foreground, exclude_border=False)
    seeds = np.zeros(foreground.shape, dtype=np.int32)
    if len(coords):
        seeds[tuple(coords.T)] = np.arange(1, len(coords)+1)
    labels = segmentation.watershed(-distance, seeds, mask=foreground)
    objects = measure.regionprops(labels, intensity_image=dab)
    rect = field['rect']; core = field['core']
    sx, sy = rect[2]/image.width, rect[3]/image.height
    cells = []
    keep = np.zeros(int(labels.max())+1, dtype=np.uint32)
    rejected = {'size': 0, 'outside_core_or_roi': 0, 'read_edge': 0}
    # Expanded zones are measurement compartments, not inferred true cell boundaries.
    ring_map = np.zeros_like(labels)
    if settings.profile in {'membrane', 'cytoplasmic', 'her2'} and labels.max():
        dist, indices = ndi.distance_transform_edt(labels == 0, sampling=(units[1], units[0]), return_indices=True)
        nearest = labels[tuple(indices)]
        ring_map = np.where((dist >= settings.ring_inner) & (dist <= settings.ring_outer) & (labels == 0), nearest, 0)
    compartment_map = labels if settings.profile == 'nuclear' else ring_map
    stain_map = np.where(dab >= settings.dab_thresholds[0], compartment_map, 0)
    from .ihc_measure import measure as measure_compartment
    for obj in objects:
        cy, cx = obj.centroid
        gx, gy = rect[0]+(cx+.5)*sx, rect[1]+(cy+.5)*sy
        if not (core[0] <= gx < core[0]+core[2] and core[1] <= gy < core[1]+core[3] and gate_array[min(int(cy), image.height-1), min(int(cx), image.width-1)]):
            rejected['outside_core_or_roi'] += 1
            continue
        if not settings.min_area <= obj.area*pixel_area <= settings.max_area:
            rejected['size'] += 1
            continue
        miny, minx, maxy, maxx = obj.bbox
        if minx == 0 or miny == 0 or maxx == image.width or maxy == image.height:
            rejected['read_edge'] += 1
            continue
        pad = 0 if settings.profile == 'nuclear' else math.ceil(settings.ring_outer/min(units))+2
        ax, ay = max(0, minx-pad), max(0, miny-pad)
        bx, by = min(image.width, maxx+pad), min(image.height, maxy+pad)
        metrics = measure_compartment(dab[ay:by, ax:bx], compartment_map[ay:by, ax:bx] == obj.label,
                                      stain_map[ay:by, ax:bx] == obj.label, (cy-ay, cx-ax), units, settings)
        contour = max(measure.find_contours(np.pad(obj.image, 1), .5), key=len)
        contour = measure.approximate_polygon(contour, tolerance=.75)
        points = [[round(rect[0]+(float(px)+minx-.5)*sx, 3), round(rect[1]+(float(py)+miny-.5)*sy, 3)] for py, px in contour]
        cid = int(obj.label)
        keep[cid] = cid
        cells.append({'id': cid, 'centroid': [round(gx, 4), round(gy, 4)], 'area': float(obj.area*pixel_area),
                      **metrics, 'measurement_bbox_pixels': [ax, ay, bx, by],
                      'points': points, 'origin': 'automatic'})
    kept = keep[labels]
    ring_map = keep[compartment_map]
    stain_map = keep[stain_map]
    return {'cells': cells, 'threshold_used': thresholds['hematoxylin'],
            'detection': {'method': 'independent H and nuclear-DAB candidates; unified watershed',
                          'thresholds': thresholds, 'mode': settings.threshold_mode,
                          'note': 'Detection thresholds are independent of DAB positivity cutoffs.'}, 'rejected': rejected,
            'area_unit': 'µm²' if field['effective_mpp'] else 'analysis px²',
            'measurement_method': 'HED thresholded stain in '+settings.profile+' measurement compartments'}, kept, ring_map, stain_map


def corrected_cells(result, corrections):
    rows = []
    for original in result['cells']:
        c = dict(original)
        change = corrections.get(str(c['id']))
        c['automatic_intensity'] = c.get('automatic_intensity', c['intensity'])
        c['automatic_membrane_complete'] = c.get('automatic_membrane_complete', c.get('membrane_complete'))
        c['excluded'] = False
        if change:
            c.update({k: change[k] for k in ('intensity', 'excluded', 'membrane_complete') if k in change})
            c['reviewed'] = True
            c['review_note'] = change.get('note', '')
        if c.get('membrane_pattern') is not None:
            from .ihc_scoring import membrane_pattern
            c['membrane_pattern'] = membrane_pattern(c['intensity'], c.get('membrane_complete'))
        rows.append(c)
    return rows


def aggregate(rows, profile):
    from .ihc_scoring import PATTERNS
    counts = [0, 0, 0, 0]
    patterns = {key: 0 for key in PATTERNS}
    measurement_pixels = stained_pixels = 0
    od_sum = 0.
    excluded = 0
    for c in rows:
        if c.get('sampled_out'):
            continue
        if c.get('excluded'):
            excluded += 1
            continue
        counts[c['intensity']] += 1
        od_sum += c['mean_dab_od']
        if c.get('membrane_pattern') in patterns:patterns[c['membrane_pattern']] += 1
        measurement_pixels += c.get('measurement_pixels', 0)
        stained_pixels += c.get('stained_pixels', 0)
    n = sum(counts)
    positive = sum(counts[1:])
    result = {'counted_cells': n, 'excluded_cells': excluded, 'class_counts': counts,
              'positive_cells': positive, 'pooled_positive_percent': positive/n*100 if n else None,
              'mean_dab_od_all_counted': od_sum/n if n else None,
              'mean_intensity_positive': sum(i*counts[i] for i in range(1, 4))/positive if positive and profile != 'her2' else None,
              'h_score': sum(i*counts[i] for i in range(1, 4))/n*100 if n and profile != 'her2' else None,
              'measurement_pixels': measurement_pixels, 'stained_pixels': stained_pixels,
              'stained_area_percent': stained_pixels/measurement_pixels*100 if measurement_pixels else None,
              'membrane_patterns': patterns}
    if profile == 'her2':
        # Proximity rings are a research proxy. This is explicitly NOT a HER2 score.
        result['ring_pattern_percent'] = [v/n*100 for v in counts] if n else [None]*4
        result['her2_score'] = None
        result['her2_note'] = 'Ring patterns are experimental proximity measurements. Assign 0/1+/2+/3+ only after review of actual tumour-cell membranes; 2+ requires ISH assessment.'
    return result


def overlay(labels, rows, ring_map=None, layer='combined'):
    np, _, _, _, _, segmentation, _ = dependencies()
    lut = np.zeros((int(labels.max())+1, 4), dtype=np.uint8)
    for c in rows:
        if layer == 'negative' and (c['intensity'] != 0 or c.get('excluded') or c.get('sampled_out')):continue
        lut[c['id']] = (120, 120, 120, 55) if c.get('excluded') or c.get('sampled_out') else COLORS[c['intensity']]
    rgba = lut[labels] if layer != 'stain' else np.zeros((*labels.shape, 4), dtype=np.uint8)
    if layer == 'combined':rgba[..., 3] = np.minimum(rgba[..., 3], 90)
    if layer != 'negative' and ring_map is not None and ring_map.max():
        painted = ring_map > 0
        rgba[painted] = lut[ring_map[painted]]
    if layer in {'combined', 'nuclei', 'negative'}:
        # Opaque contours distinguish counted blue nuclei from the blue stain
        # underneath. Stain-only display deliberately has no negative mask.
        boundary = segmentation.find_boundaries(labels, mode='inner') & (labels > 0)
        visible = boundary & (lut[labels, 3] > 55)
        rgba[visible] = lut[labels[visible]]
        rgba[visible, 3] = 235
    return Image.fromarray(rgba, 'RGBA')
