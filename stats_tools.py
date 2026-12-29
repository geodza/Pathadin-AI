"""Descriptive comparisons using recorded values and exact slide/region identities."""
import csv
import io
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import chain
from statistics import mean, median
from hashlib import sha256
import json


_NUMBER = re.compile(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)\s*([^\d\s+.,-].*)?')


def scalar(value, geometric=False):
    """Return a finite numeric value and its unit, or preserve a category verbatim."""
    text = str(value).strip()
    if not text or text in ('—', '–') or text.lower() in {'nan', 'inf', '-inf', '+inf'}:
        return None, ''
    # Only the geometry formatter is known to emit thousands separators.
    if geometric:
        text = text.replace(',', '')
    m = _NUMBER.fullmatch(text)
    if not m:
        return text, ''
    number, unit = float(m[1]), m[2] or ''
    if not math.isfinite(number):
        return None, ''
    if geometric and unit in ('µm', 'µm²'):
        return number / (1000 if unit == 'µm' else 1_000_000), unit.replace('µ', 'm')
    return number, unit


@dataclass(frozen=True)
class Column:
    method: str
    source: str
    version: str
    name: str
    unit: str
    kind: str


def origin(record):
    method, detail = record['method'], record['details']
    if method == 'model':
        manifest = detail.get('manifest') or {}
        return str(manifest.get('name') or 'ONNX'), str(manifest.get('id') or '')
    if method == 'analysis':
        from analysis_engine import legacy_sampled
        protocol = detail.get('protocol') or {}
        workflow=detail.get('workflow')
        name=str(protocol.get('name') or 'Analysis')
        source=protocol
        if workflow:
            name=f"{workflow['name']} · {workflow['step']} · {name}"
            source=[workflow['revision'],workflow['step'],protocol]
        if legacy_sampled(record):
            name += ' · Downsampled (recheck count)'
            source = ['downsampled', source]
        revision = sha256(json.dumps(source,sort_keys=True).encode()).hexdigest()
        return name, revision
    if method == 'observation':
        revision=record.get('engine')
        version={'slide-metadata/1':'slide-metadata/1','reference-label/1':detail.get('label_set','')}.get(revision,'')
        if revision=='mask-agreement/1':
            version=sha256(json.dumps(detail['comparison'],sort_keys=True).encode()).hexdigest()
            return ' / '.join(v['name'] for v in detail['comparison']),version
        return str(detail.get('feature') or ''), version
    if method == 'stain':
        return 'Stain count', str(detail.get('algorithm') or '')
    return 'Geometry', ''


def field(record):
    contour=json.dumps([record.get('polygon'),record.get('holes')],sort_keys=True)
    return record['slide_id'], record['region_id'], record['signature'], tuple(record['rect']), contour


def metrics(record):
    yield from record['metrics'].items()
    if record['method']=='model':
        detail=record['details']
        for key in ('scores','counts'):
            if isinstance(detail.get(key),dict):
                for label,value in detail[key].items():
                    yield ('Score' if key=='scores' else 'Count')+' · '+str(label),value


def columns(records, categorical=False):
    """Each column maps an exact field to (original result, scalar). Last save wins."""
    out = defaultdict(dict)
    latest = {}
    for record in records:
        source, version = origin(record)
        method = record['method']
        key = field(record)
        latest[method,source,version,key]=record
    with_marks = {source for (method,source,_,_),r in latest.items()
                  if method=='observation' and r.get('points')}
    for (method,source,version,key),record in latest.items():
        for label, raw in metrics(record):
            value, unit = scalar(raw, method == 'geometry')
            if record.get('engine')=='reference-label/1' or record['details'].get('metadata_type') in ('choice','text'):
                value,unit=str(raw),''
            if value is not None:
                # Preserve mixed labels, including ordinal categories with a plus sign.
                if categorical and (not unit or method=='observation' and not record['details'].get('unit')):
                    value, unit = str(raw).strip(), ''
                if method=='model' and label=='Prediction':
                    value, unit = str(raw).strip(), ''
                kind = 'category' if isinstance(value, str) else 'number'
                out[Column(method, source, version, label, unit, kind)][key] = record, value
        detected = method == 'model' and record['details'].get('task') not in ('classification', 'segmentation')
        manual=method=='observation' and record.get('engine')!='reference-label/1' and source in with_marks and record['details'].get('value')=='0' and not record['details'].get('unit')
        measured=method=='analysis' and 'point_count' in record['details']
        if record.get('points') or detected or measured or method == 'stain' or manual:
            out[Column(method, source, version, 'Point count', 'px', 'points')][key] = record, len(record['points'])
    return dict(out)


def pair(left, right=None):
    """No joins by filename, case label, nearest section or row order."""
    return [(record, value, *(right[key] if right is not None else (None, None)))
            for key, (record, value) in left.items() if right is None or key in right]


def describe(values):
    return dict(n=len(values), mean=mean(values), median=median(values), minimum=min(values), maximum=max(values))


def pearson(x, y):
    if len(x) < 2 or len(x) != len(y):
        return None
    mx, my = mean(x), mean(y)
    dx, dy = [v-mx for v in x], [v-my for v in y]
    ax, ay = math.hypot(*dx), math.hypot(*dy)
    if not ax or not ay:
        return None
    return max(-1, min(1, math.fsum((a/ax)*(b/ay) for a, b in zip(dx, dy))))


def agreement(x, y):
    """Exact agreement and unweighted Cohen's kappa among paired categories."""
    if not x or len(x) != len(y):
        raise ValueError('Choose two measurements on the same regions.')
    a, b = Counter(x), Counter(y)
    n = len(x)
    same = sum(i == j for i, j in zip(x, y))
    chance = sum(a[i]*b[i] for i in a)
    return dict(n=n, same=same, agreement=same/n,
                kappa=(n*same-chance)/(n*n-chance) if chance != n*n else None,
                confusion=[dict(a=i, b=j, n=k) for (i, j), k in Counter(zip(x, y)).items()])


def roc(labels, scores, threshold):
    """Binary A and continuous B. Use entire tied groups at each threshold."""
    if len(scores) != len(labels) or set(labels) != {0, 1}:
        raise ValueError('Reference needs both 0 and 1.')
    groups = defaultdict(Counter)
    cells = Counter()
    for target, score in zip(labels, scores):
        groups[score][target] += 1
        cells[target, int(score >= threshold)] += 1
    pos = sum(labels)
    neg = len(labels)-pos
    points = [(0., 0.)]
    tp = fp = area = 0
    for value in sorted(groups, reverse=True):
        tp += groups[value][1]
        fp += groups[value][0]
        x, y = fp/neg, tp/pos
        area += (x-points[-1][0])*(y+points[-1][1])/2
        points.append((x, y))
    return dict(auc=area, threshold=threshold, TP=cells[1, 1], TN=cells[0, 0],
                FP=cells[0, 1], FN=cells[1, 0]), points


def survival(rows):
    """One explicit non-negative time and binary event per unique case."""
    seen, groups = set(), defaultdict(Counter)
    for rec, time, other, event in rows:
        case = rec.get('case', '').strip()
        if not case or case in seen or case != other.get('case', '').strip():
            raise ValueError('Use one region per case with a distinct case ID.')
        if time < 0 or event not in (0, 1):
            raise ValueError('Use non-negative time and 0 or 1 for event.')
        seen.add(case)
        groups[time][event] += 1
    risk = len(rows)
    prob, half, observations = 1., None, []
    for time in sorted(groups):
        failures, censored = groups[time][1], groups[time][0]
        prob *= (risk-failures)/risk
        if half is None and prob <= .5:
            half = time
        observations.append(dict(time=time, risk=risk, events=failures, censored=censored, survival=prob))
        risk -= failures+censored
    return dict(cases=len(rows), events=sum(r[3] for r in rows), median=half, table=observations)


def point_matches(a, b, radius):
    """One-to-one nearest available centre, in A order, then lowest B index."""
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError('Choose a positive distance.')
    bins = defaultdict(set)
    for j, (x, y) in enumerate(b):
        bins[math.floor(x/radius), math.floor(y/radius)].add(j)
    matches, work = [], 0
    for i, (x, y) in enumerate(a):
        u, v = math.floor(x/radius), math.floor(y/radius)
        best = None
        for bx in range(u-1, u+2):
            for by in range(v-1, v+2):
                indices = bins.get((bx, by), ())
                work += len(indices)
                if work > 2_000_000:
                    raise ValueError('Choose a smaller region or point tolerance.')
                for j in indices:
                    d = math.hypot(x-b[j][0], y-b[j][1])
                    if d <= radius and (best is None or (d, j) < best[:2]):
                        best = (d, j, bx, by)
        if best:
            d, j, bx, by = best
            bins[bx, by].remove(j)
            matches.append((i, j, d))
    return matches


def csv_bytes(headers, rows):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    for row in chain((headers,),rows):
        writer.writerow(["'" + s if isinstance(s, str) and s.lstrip().startswith(('=', '+', '@', '-'))
                         else s for s in row])
    return stream.getvalue().encode('utf-8-sig')
