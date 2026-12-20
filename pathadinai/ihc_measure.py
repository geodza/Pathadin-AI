"""Measurements from explicit per-object compartment and positive-stain masks."""
import math


def dab_channel(image):
    from .ihc import dependencies
    np, _, color, *_ = dependencies()
    return np.maximum(0, color.rgb2hed(np.asarray(image.convert('RGB'), dtype=np.float32)/255.)[..., 2]*math.log(1e6))


def measure(dab, allowed, positive, center, units, settings, manual=False):
    from .ihc import dependencies
    from .ihc_scoring import membrane_pattern
    np, *_ = dependencies()
    allowed = np.asarray(allowed, dtype=bool)
    positive = np.asarray(positive, dtype=bool) & allowed
    count = int(allowed.sum()); stained = int(positive.sum())
    mean_all = float(dab[allowed].mean()) if count else 0.
    mean_positive = float(dab[positive].mean()) if stained else 0.
    profile = settings.profile
    mean = mean_positive if profile == 'membrane' else float(dab[positive].sum()/count) if count else 0.
    if profile == 'her2':mean = mean_all  # legacy ring method
    intensity = sum(mean >= v for v in settings.dab_thresholds)
    if manual and stained and intensity == 0:
        # A pathologist-painted positive pixel is an explicit positivity annotation.
        intensity = 1
    if not stained:
        intensity = 0
    out = {'intensity': int(intensity), 'mean_dab_od': mean,
           'mean_dab_od_compartment': mean_all, 'mean_dab_od_stained': mean_positive,
           'measurement_pixels': count, 'stained_pixels': stained,
           'positive_area_fraction': stained/count if count else None,
           'ring_completeness': None, 'membrane_complete': None, 'membrane_pattern': None}
    if profile in {'membrane', 'her2'}:
        cy, cx = center
        yy, xx = np.nonzero(allowed)
        sectors = ((np.arctan2((yy-cy)*units[1], (xx-cx)*units[0])+math.pi)*24/(2*math.pi)).astype(int) % 24
        visible = np.bincount(sectors, minlength=24)
        stained_counts = np.bincount(sectors, weights=positive[yy, xx], minlength=24)
        if profile == 'her2':  # Preserve the interpretation of archived v4.1.0 plans.
            sums = np.bincount(sectors, weights=dab[yy, xx], minlength=24)
            covered = (visible > 0) & (sums/np.maximum(visible, 1) >= settings.dab_thresholds[0])
        else:
            covered = (visible > 0) & (stained_counts/np.maximum(visible, 1) >= settings.sector_positive_fraction)
        completeness = float(np.count_nonzero(covered)/24)
        assessable = np.count_nonzero(visible) >= 22
        complete = bool(completeness >= settings.completeness) if assessable else None
        out.update(ring_completeness=completeness, membrane_complete=complete,
                   membrane_pattern=membrane_pattern(intensity, complete),
                   visible_sector_fraction=float(np.count_nonzero(visible)/24))
        if profile == 'her2':
            out['intensity'] = 3 if completeness >= settings.completeness and mean >= settings.dab_thresholds[2] else 2 if completeness >= settings.completeness else 1 if completeness > 0 else 0
    return out


def apply_mask_edits(compartments, stain, edits, field):
    """Edit stain-positive pixels within an object's frozen measurement compartment."""
    from .ihc import dependencies
    from PIL import Image, ImageDraw
    np, *_ = dependencies()
    reviewed = stain.copy()
    x, y, w, h = field['rect']; pw, ph = field['pixels']
    for cid, strokes in edits.items():
        cid = int(cid)
        for stroke in strokes:
            im = Image.new('L', (pw, ph), 0);draw = ImageDraw.Draw(im)
            points = [((a-x)*pw/w, (b-y)*ph/h) for a, b in stroke['points']]
            radius = stroke['radius_px']
            if len(points) > 1:
                draw.line(points, fill=255, width=max(1, round(radius*2)))
            for a, b in points:
                draw.ellipse((a-radius, b-radius, a+radius, b+radius), fill=255)
            touched = (np.asarray(im) > 0) & (compartments == cid)
            reviewed[touched] = cid if stroke['mode'] == 'paint' else 0
    return reviewed
