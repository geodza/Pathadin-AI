"""Explicit protocol selection and reproducible overview-guided hotspot sampling."""
import math
import re

CAP_BREAST = 'https://www.cap.org/wp-content/uploads/2026/09/Breast.Bmk_1.6.2.0.REL_CAPCP.pdf'
ERPR_SOURCE = 'https://documents.cap.org/documents/erpgr_summaryrecommendations.pdf'


def protocol(marker, organ):
    key = re.sub(r'[^A-Z0-9]', '', marker.upper())
    breast = organ.strip().casefold() in {'breast', 'mammary gland', 'breast carcinoma', 'молочная железа', 'грудь'}
    rule = 'generic'
    if breast:
        if key in {'ER', 'ESR1'}:rule = 'er_breast_2020'
        elif key in {'PR', 'PGR'}:rule = 'pr_breast_2020'
        elif key in {'HER2', 'HER2NEU', 'CERBB2'}:rule = 'her2_breast_2026'
    return {'rule': rule, 'label': {'er_breast_2020': 'Breast ER · ASCO/CAP 2020 criteria',
                                  'pr_breast_2020': 'Breast PR · ASCO/CAP 2020 criteria',
                                  'her2_breast_2026': 'Breast HER2 · CAP September 2026 reporting',
                                  'generic': 'All cells in the selected area · generic measurements'}[rule],
            'source': None if rule == 'generic' else CAP_BREAST,
            'sampling': 'all',
            'note': 'All detected positive and negative cells in the chosen area are counted. Organ is optional context; no matching scoring rule was suggested. You may choose an appropriate rule manually.' if rule == 'generic' else 'All detected cells in the chosen area are counted. This rule is a suggestion from marker and organ context. Confirm the carcinoma population and controls before interpretation.'}


def hormone_estimate(summary, rule, eligible):
    n, positive = summary['counted_cells'], summary['positive_cells']
    result = {'value': None, 'kind': 'research_estimate', 'rule': rule, 'source': ERPR_SOURCE, 'requires_review': True}
    if not eligible:result['reason'] = 'Confirm the intended invasive breast carcinoma population and acceptable controls before interpretation.'
    elif not n:result['reason'] = 'No counted cells; a negative result cannot be inferred.'
    else:
        result['value'] = 'Negative' if positive*100 < n else 'ER low positive' if rule == 'er_breast_2020' and positive*10 <= n else 'Positive'
        result['reason'] = f'{positive}/{n} counted nuclei are positive. Verify cell identity, low/negative staining and controls.'
    return result


def overview_search(slide, settings, regions, tissue=None, *, include_hotspot=True):
    from . import ihc
    from PIL import Image
    np, ndi, color, *_ = ihc.dependencies()
    image = slide.overview(2048)
    rgb = np.asarray(image.convert('RGB'), dtype=np.float32)/255
    hed = np.maximum(0, color.rgb2hed(rgb)*math.log(1e6))
    signal = hed[..., 0]+hed[..., 2]
    gate = np.asarray(ihc.region_mask(image.size, slide.dimensions, regions, settings.scope, settings.region_id, tissue)) > 0
    tissue_pixels = gate & (signal > .04) & (rgb.mean(axis=2) < .98)
    if not tissue_pixels.any():raise ValueError('No tissue was found in the search area. Select a region manually or adjust the image.')
    scheduling = Image.fromarray(tissue_pixels.astype(np.uint8)*255)
    if not include_hotspot:
        return scheduling, None
    # Area-averaged DAB on a fixed overview window, not the strongest isolated pixel.
    g = ihc.geometry(slide, settings)
    window = [max(3, min(image.size[1-i], round(g['requested_field_size_px'][1-i]*image.size[1-i]/slide.dimensions[1-i]))) for i in range(2)]
    numerator = ndi.uniform_filter(np.where(tissue_pixels, hed[..., 2], 0), size=window, mode='constant')
    fraction = ndi.uniform_filter(tissue_pixels.astype(np.float32), size=window, mode='constant')
    score = np.where(tissue_pixels & (fraction >= min(.2, float(fraction.max()))), numerator/np.maximum(fraction, .001), -1)
    y, x = np.unravel_index(np.argmax(score), score.shape)
    center = [(x+.5)*slide.dimensions[0]/image.width, (y+.5)*slide.dimensions[1]/image.height]
    return scheduling, {'center': center, 'method': 'DAB mean in tissue on an overview window; nearest 1,000 nuclei at counting resolution',
                        'overview_pixels': list(image.size), 'window_pixels': window[::-1], 'target_cells': 1000,
                        'note': 'An overview-guided hotspot candidate, not exhaustive cell-level optimization or a whole-slide average.'}


def field_distance(field, center, units):
    x, y, w, h = field['core'];cx, cy = center
    dx, dy = max(x-cx, 0, cx-x-w)*units[0], max(y-cy, 0, cy-y-h)*units[1]
    return dx*dx+dy*dy


def sample_cells(results, center, units, target=1000):
    candidates = []
    for index, result in results.items():
        for c in result['cells']:
            dx, dy = (c['centroid'][0]-center[0])*units[0], (c['centroid'][1]-center[1])*units[1]
            candidates.append((dx*dx+dy*dy, index, c['id']))
    candidates.sort()  # Deterministic tie break; intensity never selects individual cells.
    chosen = candidates[:target]
    selected = {}
    for _, index, cid in chosen:selected.setdefault(str(index), []).append(cid)
    return {'selected': selected, 'available_cells': len(candidates), 'selected_cells': len(chosen),
            'radius_squared': chosen[-1][0] if chosen else 0, 'target_cells': target}
