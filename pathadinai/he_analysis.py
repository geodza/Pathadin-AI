"""Case-level design and offline analysis for configurable H&E studies.

No app imports, provider calls, file-path lookup or inference. Input rows are the
left join of the full observation plan to completed work and locked reviews.
"""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from statistics import NormalDist

import numpy as np


SEED = 7031220
ARMS = ("primary", "comparison", "repeatability")
TERMINAL = ("classified", "indeterminate", "technical_failure")
RATES = ("coverage", "accuracy", "correct_all", "supported_all", "valid_link_all",
         "pending_evidence", "balanced_accuracy", "balanced_accuracy_present")
STATES = ("correct", "incorrect", "indeterminate", "technical_failure")
BLANK = (None, "")
ALL = "All models"


def example_design():
    """Editable quotas only. No findings or observed outcomes are attached."""
    return dict(primary_view="combined", comparison_views=["detail_only", "architecture_only"],
                readings=3, strata=["reference"], seed=SEED, fixed={},
                quotas={
                    "primary": {"nonmalignant": 292, "AH_EIN": 119, "carcinoma": 292},
                    "comparison": {"nonmalignant": 70, "AH_EIN": 40, "carcinoma": 70},
                    "repeatability": {"nonmalignant": 35, "AH_EIN": 20, "carcinoma": 35},
                })


def _integer(value, name, lo=0, hi=2**63 - 1):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{name} must be an integer between {lo} and {hi}.")
    return value


def _identifier(value, label):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"Expected a non-empty {label} without surrounding spaces.")
    return value


def _unique(values, label):
    values = [_identifier(v, label) for v in values]
    if len(set(values)) != len(values):
        raise ValueError(f"Duplicate {label}.")
    return values


def _rank(seed, arm, stratum, case_id):
    message = json.dumps([seed, arm, stratum, case_id], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(message.encode("utf-8")).digest()


def make_plan(study_id: str, cases: list[dict], models: list[dict], design: dict,
              *, count_only: bool=False) -> dict:
    """Allocate arms independently by domain-separated ranks, preserving fixed imports."""
    _identifier(study_id, "study ID")
    if not cases or not models:
        raise ValueError("A study needs at least one case and one model.")
    if not isinstance(design, dict):
        raise ValueError("The sampling design must be an object.")
    case_ids = _unique([row.get("case_id") for row in cases], "case ID")
    _unique([row["patient_id"] for row in cases if row.get("patient_id") not in BLANK], "patient ID")
    ids = _unique([m.get("id") for m in models], "model ID")
    primary = _identifier(design.get("primary_view", "combined"), "primary view")
    views = design.get("comparison_views", [])
    if not isinstance(views, list):
        raise ValueError("comparison_views must be a list.")
    _unique([primary, *views], "view")
    readings = _integer(design.get("readings", 1), "Readings", 1, 100)
    seed = _integer(design.get("seed", SEED), "Seed", 0, 2**64 - 1)
    quotas = design.get("quotas") or {}
    fixed = design.get("fixed") or {}
    for kind, values in (("fixed", fixed), ("quotas", quotas)):
        if not isinstance(values, dict) or set(values).difference(ARMS):
            raise ValueError(f"{kind} keys must be primary, comparison or repeatability.")
    strata = design.get("strata", ["reference"])
    if not isinstance(strata, list):
        raise ValueError("strata must be a list of column names.")
    _unique(strata, "stratum column")
    if set(strata).difference({"source", "material", "reference", "scanner", "stratum"}):
        raise ValueError("Unknown sampling stratum. Choose reference, source, material, scanner or stratum.")
    keys = {}
    for row in cases:
        parts = [str(row.get(col) or "") for col in strata]
        if any("|" in p for p in parts) and len(parts) > 1:
            raise ValueError("Combined stratum values cannot contain |.")
        keys[row["case_id"]] = "|".join(parts) if parts else "all"

    def choose(arm, pool, enabled=True):
        target = quotas.get(arm, {})
        if not isinstance(target, dict):
            raise ValueError(f"{arm} quotas must map strata to non-negative counts.")
        for s, n in target.items():
            _identifier(s, "quota stratum")
            _integer(n, f"{arm} quota")
        fixed_ids = fixed.get(arm)
        if fixed_ids is not None and not isinstance(fixed_ids, list):
            raise ValueError(f"{arm} fixed IDs must be a list.")
        if not enabled:
            if fixed_ids or any(target.values()):
                raise ValueError(f"{arm} selection requested but the arm is disabled.")
            return [], "disabled"
        if target and any("" in keys[c].split("|") for c in pool):
            raise ValueError(f"Complete the selected strata before allocating {arm} quotas.")
        if fixed_ids is not None:
            selection = _unique(fixed_ids, f"{arm} fixed case ID")
            if set(selection).difference(pool):
                raise ValueError(f"Fixed {arm} list contains ineligible cases.")
            if target and Counter(keys[c] for c in selection) != Counter(target):
                raise ValueError(f"Fixed {arm} list does not match the requested strata.")
            return selection, "fixed"
        if not target:
            return list(pool), "all"
        groups = defaultdict(list)
        for c in pool:
            groups[keys[c]].append(c)
        selection = []
        for s, n in sorted(target.items()):
            if len(groups[s]) < n:
                raise ValueError(f"Insufficient eligible cases for {arm} / {s}: "
                                 f"requested {n}, available {len(groups[s])}.")
            ranked = sorted(groups[s], key=lambda c: (_rank(seed, arm, s, c), c))
            selection.extend(ranked[:n])
        return selection, "ranked"

    main, main_method = choose("primary", case_ids)
    if not main:
        raise ValueError("The primary cohort cannot be empty.")
    comparison, cmp_method = choose("comparison", main, bool(views))
    repeatability, rep_method = choose("repeatability", main, readings > 1)
    paired, repeated = set(comparison), set(repeatability)
    overlap = [cid for cid in main if cid in paired and cid in repeated]
    selection = dict(
        algorithm="SHA-256 rank without replacement", generator_version="he-rank-v1",
        seed=seed, input_ids=case_ids, strata=strata, stratum_by_case=keys,
        primary=main, comparison=comparison, repeatability=repeatability, overlap=overlap,
        overlap_count=len(overlap),
        methods=dict(primary=main_method, comparison=cmp_method, repeatability=rep_method),
        totals={arm: dict(Counter(keys[c] for c in cohort))
                for arm, cohort in zip(ARMS, (main, comparison, repeatability))},
    )
    counts = dict(primary=len(main)*len(ids), comparison=len(comparison)*len(views)*len(ids),
                  repeatability=len(repeatability)*(readings-1)*len(ids))
    counts["total"] = sum(counts.values())
    if count_only:
        # A preview has no runnable observations. Large designs stay proportional
        # to registry size, even with many repeated readings and model aliases.
        return dict(preview=True, selection=selection, counts=counts)
    observations = []
    seen = set()

    def schedule(cid, model, view, index, arm):
        key = (study_id, cid, model, view, index)
        if key in seen:
            raise ValueError("Duplicate observation key.")
        seen.add(key)
        observations.append(dict(study_id=study_id, case_id=cid, model_id=model,
                                 view=view, repeat_index=index, arm=arm, primary=arm == "primary",
                                 readings=readings if cid in repeated and view == primary else 1))

    for cid, model in itertools.product(main, ids):
        schedule(cid, model, primary, 1, "primary")
    for cid, model, view in itertools.product(comparison, ids, views):
        schedule(cid, model, view, 1, "comparison")
    for i in range(2, readings + 1):
        for cid, model in itertools.product(repeatability, ids):
            schedule(cid, model, primary, i, "repeatability")
    if len(observations) != counts["total"]:
        raise ValueError("Scheduled observations do not match the preview count.")
    return dict(study_id=study_id, design={**design, "seed": seed, "readings": readings,
                                        "primary_view": primary, "comparison_views": views,
                                        "quotas": quotas, "fixed": fixed, "strata": strata},
                selection=selection, counts=counts, observations=observations)


def _ratio(num, den):
    return num / den if den else None


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values and None not in values else None


def _wilson(k, n):
    if not n:
        return None
    z = NormalDist().inv_cdf(.975)
    centre = k + z*z/2
    margin = z*math.sqrt(k*(1-k/n) + z*z/4)
    return [max(0., (centre-margin)/(n+z*z)), min(1., (centre+margin)/(n+z*z))]


def _group(rows, *columns):
    groups = defaultdict(list)
    for row in rows:
        key = tuple(row[c] for c in columns)
        groups[key[0] if len(columns) == 1 else key].append(row)
    return dict(groups)


def _normalize(rows, classes):
    """Use only the declared locked reference and each row's own prespecified outcome."""
    if len({r.get("study_id") for r in rows}) > 1:
        raise ValueError("Analyse one study at a time.")
    if len({bool(r.get("synthetic", False)) for r in rows}) > 1:
        raise ValueError("Keep synthetic and real studies separate.")
    if len({r.get("protocol_hash") for r in rows if r.get("protocol_hash")}) > 1:
        raise ValueError("Do not pool different protocol snapshots.")
    out, keys, case_info = [], set(), {}
    primary_views = {r["view"] for r in rows if r.get("primary") or r.get("arm") == "primary"}
    if len(primary_views)>1:
        raise ValueError("A study can have only one primary view.")
    view = next(iter(primary_views), "combined" if any(r["view"] == "combined" for r in rows)
                else (rows[0]["view"] if rows else None))
    for row in rows:
        cid = _identifier(row.get("case_id"), "case ID")
        model = _identifier(row.get("model_id"), "model ID")
        mode = _identifier(row.get("view"), "view")
        index = _integer(row.get("repeat_index", 1), "Reading index", 1)
        key = (cid, model, mode, index)
        if key in keys:
            raise ValueError("Duplicate observation. Supply one row per planned result, without retries.")
        keys.add(key)
        primary = mode==view and index==1
        if row.get("primary",primary) != primary:
            raise ValueError("Primary flags conflict with the selected view and reading index.")
        status = row.get("status", "pending")
        if status not in TERMINAL:
            status = "pending"
        ref = row.get("reference") or None
        dx = row.get("diagnosis") or None
        if status == "classified" and (not dx or dx in ("indeterminate","technical_failure","pending")):
            raise ValueError("A classified observation requires a valid diagnostic label.")
        if status == "classified" and classes and dx not in classes:
            raise ValueError("Classified diagnosis absent from the declared diagnostic classes.")
        if ref and classes and ref not in classes:
            raise ValueError("Reference class absent from the declared diagnostic classes.")
        initial = [row.get(c) or None for c in ("ref1", "ref2")]
        evidence = row.get("evidence_status")
        invalid = bool(row.get("invalid_reference"))
        if status == "classified":
            evidence = "fail" if invalid else evidence if evidence in ("pass","fail") else "pending"
        else:
            evidence = None
        item = dict(study_id=row.get("study_id"), case_id=cid, model_id=model, view=mode,
                    repeat_index=index, primary=primary, readings=row.get("readings"),
                    diagnosis=dx, reference=ref, status=status,
                    rating1=row.get("rating1"), rating2=row.get("rating2"),
                    ref1=initial[0], ref2=initial[1], evidence_status=evidence, invalid_reference=invalid,
                    comparable=row.get("comparable",True) is True,
                    source=row.get("source") or None, material=row.get("material") or None)
        current=case_info.setdefault(cid,{})
        for column in ("source","material","reference","ref1","ref2"):
            if item[column] is not None:
                if column in current and item[column]!=current[column]:
                    raise ValueError("Inconsistent case-level metadata or locked references.")
                current[column]=item[column]
        out.append(item)
    for item in out:
        item.update(case_info[item["case_id"]])
        a,b = item["ref1"],item["ref2"]
        item["agreement"] = "unknown" if not a or not b else "agree" if a==b else "disagree"
        status=item["status"]
        if status=="classified":
            if item["reference"] is None:
                status="reference_pending"
            else:
                status="correct" if item["reference"]==item["diagnosis"] else "incorrect"
        item["outcome"]=status
    return out,view


def _summary(rows, classes, wilson=False):
    n=len(rows)
    c=sum(r["status"]=="classified" for r in rows)
    k=sum(r["outcome"]=="correct" for r in rows)
    e=sum(r["outcome"]=="correct" and r["evidence_status"]=="pass" for r in rows)
    linked=sum(r["outcome"]=="correct" and not r["invalid_reference"] for r in rows)
    pending=sum(r["status"]=="pending" for r in rows)
    missing=sum(r["reference"] is None for r in rows)
    unchecked=sum(r["evidence_status"]=="pending" for r in rows)
    unrated=sum(r["status"]=="classified" and not _two_ratings(r) for r in rows)
    unsigned=sum(not r["ref1"] or not r["ref2"] for r in rows)
    incorrect=sum(r["outcome"]=="incorrect" for r in rows)
    columns = list(dict.fromkeys(classes+sorted({r["diagnosis"] for r in rows if r["status"]=="classified"})
                                  +["indeterminate","technical_failure","pending"]))
    cm={code:dict.fromkeys(columns,0) for code in classes}
    for r in rows:
        if r["reference"] is not None:
            col = r["diagnosis"] if r["status"]=="classified" else r["status"]
            cm[r["reference"]][col]+=1
    recalls,details={},{ }
    for code,counts in cm.items():
        total=sum(counts.values())
        rate=_ratio(counts[code],total) if not counts["pending"] else None
        recalls[code]=rate
        details[code]=dict(correct=counts[code], total=total, pending=counts["pending"],
                           absent=not total, recall=rate,
                           wilson95=_wilson(counts[code],total) if wilson and rate is not None else None)
    answered=not pending and bool(n)
    scored=answered and not missing
    return dict(N=n, C=c, K=k, E=e, K_no_invalid=linked, incorrect=incorrect,
                cases=len({r["case_id"] for r in rows}), reference_pending=missing,
                pending=pending, unreviewed=unchecked, missing_human_pair=unrated,
                indeterminate=sum(r["status"]=="indeterminate" for r in rows),
                technical_failure=sum(r["status"]=="technical_failure" for r in rows),
                invalid_references=sum(r["invalid_reference"] for r in rows if r["status"]=="classified"),
                missing_reference_pair=unsigned,
                complete=scored and not (unchecked or unrated or unsigned), diagnosis_complete=scored,
                coverage=_ratio(c,n) if answered else None,
                accuracy=_ratio(k,c) if scored else None,
                correct_all=_ratio(k,n) if scored else None,
                supported_all=_ratio(e,n) if scored and not unchecked else None,
                valid_link_all=_ratio(linked,n) if scored else None,
                pending_evidence=_ratio(unchecked,c), missing_human_fraction=_ratio(unrated,c),
                balanced_accuracy=_mean(recalls.values()) if scored else None,
                balanced_accuracy_present=_mean(v for v in recalls.values() if v is not None) if scored else None,
                recall=recalls, recall_details=details, confusion=cm)


def _two_ratings(row):
    return row.get("rating1") in ("pass","fail") and row.get("rating2") in ("pass","fail")


def _equal(summaries, classes):
    details=list(summaries.values())
    stats={field:_mean(r[field] for r in details) for field in RATES}
    stats["recall"]={label:_mean(r["recall"][label] for r in details) for label in classes}
    stats["models"]=len(details)
    return stats


def _breakdown(rows, classes, wilson=False):
    models={m:_summary(part,classes,wilson) for m,part in _group(rows,"model_id").items()}
    return dict(overall=_summary(rows,classes), by_model=models, equal_weight=_equal(models,classes))


def _number(value):
    return float(value) if math.isfinite(value) else None


def _resample(rows, vectors, function, draws, seed):
    """Resample sufficient statistics in blocks, keeping every case intact.

    The case order and the order in which strata first appear, rather than a
    lexical sort of case labels, keep draws invariant under pseudonymisation.
    """
    lookup, strata = {}, defaultdict(list)
    for row in rows:
        key=row["case_id"]
        if key not in lookup:
            index=len(lookup)
            lookup[key]=index
            strata[(row["source"],row["reference"])].append(index)
    matrix=np.zeros((len(lookup), len(vectors[0])), dtype=np.float64)
    for row, vector in zip(rows, vectors):
        matrix[lookup[row["case_id"]]]+=vector
    info=dict(cases=len(lookup), strata=len(strata),
              singleton_strata=sum(len(g)==1 for g in strata.values()), draws=draws)
    with np.errstate(divide="ignore", invalid="ignore"):
        point=function(matrix.sum(axis=0,keepdims=True))[0]
    result=[dict(value=_number(v), ci95=None, valid_draws=0) for v in point]
    if len(lookup)<2 or not draws:
        return info,result
    rng=np.random.Generator(np.random.PCG64(seed))
    groups=[np.asarray(g) for g in strata.values()]
    block=max(1,min(256,2_000_000//len(lookup)))
    samples=np.empty((draws,len(point)))
    for offset in range(0,draws,block):
        size=min(block,draws-offset)
        counts=np.empty((size,len(lookup)),dtype=np.int32)
        for group in groups:
            n=len(group)
            if n==1:
                counts[:,group]=1
                continue
            idx=rng.integers(0,n,(size,n))
            idx+=n*np.arange(size).reshape(-1,1)
            counts[:,group]=np.bincount(idx.ravel(),minlength=size*n).reshape(size,n)
        sums=np.einsum("bc,cf->bf", counts, matrix,optimize=False)
        with np.errstate(divide="ignore", invalid="ignore"):
            samples[offset:offset+size]=function(sums)
    for col,stat in enumerate(result):
        valid=samples[:,col]
        valid=valid[np.isfinite(valid)]
        stat["valid_draws"]=int(len(valid))
        if len(valid) and stat["value"] is not None:
            stat["ci95"]=[float(v) for v in np.percentile(valid,[2.5,97.5],method="linear")]
    return info,result


def _kappa(rows, first, second, draws, seed):
    # For unweighted kappa only the diagonal total and two margins are needed.
    eligible=[r for r in rows if r.get(first) and r.get(second) and r["reference"] is not None]
    counts=Counter((r[first],r[second]) for r in eligible)
    base=dict(n=len(eligible), omitted=len(rows)-len(eligible),
              observed_agreement=_ratio(sum(n for (a,b),n in counts.items() if a==b),len(eligible)),
              cross_tab=[dict(first=a,second=b,n=n) for (a,b),n in sorted(counts.items())])
    if not eligible:
        return dict(**base,value=None, ci95=None, valid_draws=0, cases=0, strata=0, singleton_strata=0,draws=draws)
    codes=sorted({r[first] for r in eligible} & {r[second] for r in eligible})
    k=len(codes)
    vectors=[[1,r[first]==r[second]]+[r[first]==c for c in codes]+[r[second]==c for c in codes]
             for r in eligible]

    def statistic(matrix):
        n=matrix[:,0]
        chance=(matrix[:,2:2+k]*matrix[:,2+k:]).sum(axis=1)
        return ((matrix[:,1]*n-chance)/(n*n-chance)).reshape(-1,1)

    info,stats=_resample(eligible,vectors,statistic,draws,seed)
    return dict(**base,**info,**stats[0])


def _contrast(items, classes, draws, seed):
    ineligible=sum(not t["comparable"] for t in items)
    pending=sum(t["comparable"] and not t["resolved"] for t in items)
    eligible=[t for t in items if t["comparable"] and t["resolved"]]
    cross={a:dict.fromkeys(STATES,0) for a in STATES}
    for t in eligible:
        cross[t["from_outcome"]][t["to_outcome"]]+=1
    base=dict(from_view=items[0]["from_view"],to_view=items[0]["to_view"],
              planned_pairs=len(items), excluded_incomparable=ineligible, pending=pending,
              pairs=len(eligible), cases=len({t["case_id"] for t in eligible}), transitions=cross)
    fields=("correct_all","coverage","accuracy","balanced_accuracy")
    empty={name:dict(value=None,ci95=None,valid_draws=0) for name in fields}
    if not eligible or pending:
        return dict(**base,difference=None,ci95=None,deltas=empty,
                    strata=None, singleton_strata=None, draws=draws, valid_draws=0)
    # Pooled paired contrasts use equal model weights. Each row vector belongs
    # to one case, so a case's entire set of paired predictions moves together.
    models=list(dict.fromkeys(t["model_id"] for t in eligible))
    num=len(models)
    k=len(classes)
    size=5+2*k
    vectors=[]
    for t in eligible:
        vector=np.zeros(num*size)
        idx=models.index(t["model_id"])*size
        correct=[int(t[f"{side}_outcome"]=="correct") for side in ("from","to")]
        classified=[int(t[f"{side}_status"]=="classified") for side in ("from","to")]
        vector[idx:idx+5]=[1,*correct,*classified]
        j=classes.index(t["reference"])
        vector[idx+5+j]=1
        vector[idx+5+k+j]=correct[1]-correct[0]
        vectors.append(vector)

    def contrasts(matrix):
        v=matrix.reshape(-1,num,size)
        result=np.stack(((v[:,:,2]-v[:,:,1])/v[:,:,0],
                         (v[:,:,4]-v[:,:,3])/v[:,:,0],
                         v[:,:,2]/v[:,:,4]-v[:,:,1]/v[:,:,3],
                         (v[:,:,5+k:]/v[:,:,5:5+k]).mean(axis=2)),axis=2)
        return result.mean(axis=1)

    info,stats=_resample(eligible,vectors,contrasts,draws,seed)
    return dict(**base,difference=stats[0]["value"],ci95=stats[0]["ci95"],
                valid_draws=stats[0]["valid_draws"],deltas=dict(zip(fields,stats)),
                strata=info["strata"],singleton_strata=info["singleton_strata"],draws=draws)


def _pair_views(rows, primary_view, classes, draws, seed):
    pairs,details=[],[]
    first=[r for r in rows if r["repeat_index"]==1]
    modes=[primary_view]+sorted({r["view"] for r in first if r["view"]!=primary_view})
    lookup={m:{(r["case_id"],r["model_id"]):r for r in first if r["view"]==m} for m in modes}
    for a,b in itertools.combinations(modes,2):
        joined=[]
        for key,x in lookup[a].items():
            y=lookup[b].get(key)
            if not y:
                continue
            joined.append(dict(case_id=x["case_id"],model_id=x["model_id"],
                               source=x["source"],reference=x["reference"],
                               from_view=a,to_view=b,from_diagnosis=x["diagnosis"],to_diagnosis=y["diagnosis"],
                               from_status=x["status"],to_status=y["status"],
                               from_outcome=x["outcome"],to_outcome=y["outcome"],
                               comparable=x["comparable"] and y["comparable"],
                               resolved=(x["reference"] is not None and x["outcome"] in STATES and
                                         y["outcome"] in STATES)))
        if not joined:
            continue
        details.extend(joined)
        for m,part in _group(joined,"model_id").items():
            pairs.append(dict(model_id=m,**_contrast(part,classes,draws,seed)))
        if len({r["model_id"] for r in joined})>1:
            pairs.append(dict(model_id=None,**_contrast(joined,classes,draws,seed)))
    return pairs,details


def _repeatability(rows):
    details=[]
    for (cid,mid,mode),group in _group(rows,"case_id","model_id","view").items():
        group.sort(key=lambda r:r["repeat_index"])
        expected={_integer(r["readings"],"Readings",1,100) for r in group if r["readings"] is not None}
        if len(expected)>1:
            raise ValueError("Inconsistent series length for repeated readings.")
        n=next(iter(expected),group[-1]["repeat_index"])
        if group[-1]["repeat_index"]>n:
            raise ValueError("Repeat index exceeds expected series length.")
        if n==1:
            continue
        comparable=all(r["comparable"] for r in group)
        done=len(group)==n and all(r["status"] in TERMINAL for r in group)
        complete=done and all(r["status"]=="classified" for r in group)
        stable=complete and len({r["diagnosis"] for r in group})==1
        ref=group[0]["reference"]
        details.append(dict(case_id=cid,model_id=mid,view=mode,reference=ref,readings=n,
                            comparable=comparable,finished=done,complete=complete,stable=stable,
                            stable_wrong=bool(stable and ref is not None and ref!=group[0]["diagnosis"]),
                            series=[dict(index=r["repeat_index"],diagnosis=r["diagnosis"],status=r["status"])
                                    for r in group]))

    def evaluate(group):
        valid=[g for g in group if g["comparable"]]
        complete=sum(g["complete"] for g in valid)
        stable=sum(g["stable"] for g in valid)
        pending=sum(not g["finished"] for g in valid)
        missing=sum(g["reference"] is None for g in valid)
        return dict(planned=len(group),excluded_incomparable=len(group)-len(valid),
                    cases=len({g["case_id"] for g in valid}),series=len(valid),
                    complete=complete,pending=pending,stable=stable,reference_pending=missing,
                    stable_wrong=sum(g["stable_wrong"] for g in valid) if not missing else None,
                    stability_all=_ratio(stable,len(valid)) if not pending else None,
                    stability_complete=_ratio(stable,complete) if not pending else None)

    def by_class(group):
        ref_groups=_group(group,"reference")
        return dict(**evaluate(group),by_class={ref:evaluate(g) for ref,g in ref_groups.items() if ref is not None})

    return dict(overall=by_class(details),by_model={m:by_class(g) for m,g in _group(details,"model_id").items()},
                series=details)


def analysis(rows: list[dict], classes: list[str], draws: int=5000, seed: int=SEED) -> dict:
    """Calculate planned-denominator metrics. Null is undefined or still pending."""
    _integer(draws,"Bootstrap draws",0,100000)
    _integer(seed,"Bootstrap seed",0,2**64-1)
    classes=_unique(list(classes),"diagnostic class")
    if set(classes).intersection({"technical_failure","indeterminate","pending"}):
        raise ValueError("Technical status and abstention cannot be diagnostic classes.")
    normalized,primary_view=_normalize(rows,classes)
    if not classes:
        classes=sorted({r["reference"] for r in normalized if r["reference"] is not None})
    main=[r for r in normalized if r["primary"]]
    grouped=_breakdown(main,classes)
    subgroups={}
    for attr in ("source","material","agreement"):
        subgroups[attr]={str(value) if value is not None else "(missing)":_breakdown(group,classes,attr=="agreement")
                         for value,group in _group(main,attr).items()}
    reference=[part[0] for part in _group(main,"case_id").values()]
    human=[r for r in main if r["status"]=="classified"]

    def rating_kappa(group):
        available=[r for r in group if _two_ratings(r)]
        item=_kappa(available,"rating1","rating2",draws,seed)
        item["omitted"]+=len(group)-len(available)
        return item

    kappa=dict(reference=_kappa(reference,"ref1","ref2",draws,seed),evidence=rating_kappa(human),
               evidence_by_model={m:rating_kappa(g) for m,g in _group(human,"model_id").items()})
    paired,transitions=_pair_views(normalized,primary_view,classes,draws,seed)
    repeatability=_repeatability(normalized)
    pending=sum(r["status"]=="pending" for r in normalized)
    incomplete_series=sum(not g["finished"] for g in repeatability["series"])
    overall=grouped["overall"]
    complete=overall["complete"] and not pending and not incomplete_series
    summary=dict(synthetic=bool(rows and rows[0].get("synthetic")),planned=len(rows),pending=pending,
                 primary=len(main),cases=len(reference),missing_reference_pair=overall["missing_reference_pair"],
                 unreviewed=overall["unreviewed"],pending_reference=overall["reference_pending"],
                 missing_human_pair=overall["missing_human_pair"],incomplete_series=incomplete_series,
                 incomparable=sum(not r["comparable"] for r in normalized))
    return dict(format_version="he-analysis-1",classes=classes,primary_view=primary_view,
                complete=complete,summary=summary,**grouped,subgroups=subgroups,
                paired=paired,transitions=transitions,repeatability=repeatability,kappa=kappa,
                method=dict(bootstrap="stratified case percentile",strata=["source","reference"],
                            generator="NumPy PCG64",draws=draws,seed=seed,percentiles=[2.5,97.5],
                            paired_direction="to_view minus from_view",
                            undefined="NA",human_kappa="initial ratings, before adjudication"))


def _csv_value(v):
    if v is None:
        return "NA"
    if isinstance(v,(dict,list)):
        return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    if isinstance(v,str) and (v.lstrip().startswith(("=","+","-","@")) or v.startswith(("\n","\r","\t"))):
        return "'"+v
    return v


def _csv(folder, name, columns, records):
    with (folder/(name+".csv")).open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.writer(file,lineterminator="\n")
        writer.writerow(columns)
        writer.writerows([_csv_value(row.get(col)) for col in columns] for row in records)


def _plot(report):
    """Dependency-free, deterministic forest plot. Bounds are differences, not odds ratios."""
    pairs=report["paired"]
    top,inc=133,62
    bottom=top+max(1,len(pairs))*inc
    width,height=1060,bottom+78
    extrema=[abs(v) for p in pairs for v in [p["difference"],*(p["ci95"] or [])] if v is not None]
    span=max(.1,math.ceil(max(extrema or [.1])*10)/10)
    if not any(extrema):
        span=1
    centre,half=596,185
    def pos(v):
        return centre+v*half/span
    def label(x,y,txt,size=13,weight=400,anchor="start",fill="#233c39"):
        return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                f'font-weight="{weight}" fill="{fill}">{escape(str(txt))}</text>')
    def short(t):
        return t if len(t)<44 else t[:41]+"…"
    def pp(v):
        return "NA" if v is None else f"{100*v:+.1f}"
    parts=[
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="Segoe UI, Arial, sans-serif">',
        '<title>Paired difference in correct results among all matched observations</title>',
        '<rect width="100%" height="100%" fill="white"/>',
        label(28,38,"Paired change in correct results",24,650),
        label(28,63,"Second view minus first view · percentage points · case bootstrap within source and reference class",14),
        label(28,101,"Model and views",13,650),label(342,101,"Cases",13,650),
        label(810,101,"Δ pp   [95% interval]",13,650),
        f'<path d="M28 115 H1030 M28 {bottom} H1030" stroke="#bfcfca"/>',
    ]
    for fraction in (-1,-.5,0,.5,1):
        x=centre+fraction*half
        color="#617575" if not fraction else "#d7e1dc"
        parts.append(f'<path d="M{x} 115 V{bottom}" stroke="{color}" stroke-dasharray="4 4"/>')
        parts.append(label(x,bottom+22,f"{100*fraction*span:g}",12,anchor="middle"))
    if not pairs:
        parts.append(label(28,top+22,"No paired views are available.",14))
    for i,r in enumerate(pairs):
        y=top+i*inc+13
        model=r["model_id"] or "Equal model weights"
        comparison=r["from_view"]+" → "+r["to_view"]
        parts.append("<g><title>"+escape(model+" · "+comparison)+"</title>")
        parts.extend([label(28,y-4,short(model),13,600), label(28,y+15,short(comparison),12),
                      label(361,y+4,r["cases"],13,anchor="middle")])
        value,interval=r["difference"],r["ci95"]
        colour="#176456" if value is not None and value>=0 else "#91462e"
        if interval:
            a,b=map(pos, interval)
            parts.append(f'<path d="M{a:.2f} {y} H{b:.2f} M{a:.2f} {y-5} v10 M{b:.2f} {y-5} v10" stroke="{colour}" stroke-width="2"/>')
        if value is not None:
            parts.append(f'<circle cx="{pos(value):.2f}" cy="{y}" r="5" fill="{colour}"/>')
        iv=", ".join(pp(v) for v in interval) if interval else "NA"
        parts.append(label(810,y+4,f"{pp(value)}   [{iv}]",13,600))
        parts.append("</g>")
    state="Final" if report["complete"] else "Provisional"
    if report["summary"].get("synthetic"):
        state="Synthetic software test · "+state
    draws=report["method"]["draws"]
    parts.append(label(28,bottom+54,f"{state} · {draws:,} draws requested · NA means unavailable. Non-comparable pairs are excluded.",12))
    return "\n".join(parts+["</svg>"])+"\n"


def write_tables(report, folder: Path):
    """Write all tables in a stable order. Nothing is fetched or uploaded."""
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2,
                                              allow_nan=False)+"\n",encoding="utf-8",newline="\n")
    (folder/"paired_differences.svg").write_text(_plot(report),encoding="utf-8",newline="\n")
    info=dict(final=report["complete"], primary_view=report["primary_view"],**report["summary"],
              **report["method"])
    _csv(folder,"summary",list(info),[info])
    groups=[("all",None,report)]
    for field,breakdown in report["subgroups"].items():
        groups.extend((field,name,part) for name,part in breakdown.items())
    metric_rows,recall_rows,confusion_rows=[],[],[]
    for field,name,part in groups:
        for scope,mid,s in [("pooled",None,part["overall"]),("equal_weights",None,part["equal_weight"]),
                            *(("model",m,v) for m,v in part["by_model"].items())]:
            index=dict(group=field,level=name,scope=scope,model_id=mid)
            metric_rows.append(dict(**index,**s))
            for ref,v in s["recall"].items():
                detail=s.get("recall_details",{}).get(ref,{})
                low,high=detail.get("wilson95") or [None,None]
                recall_rows.append({**index,**detail,"reference":ref,"recall":v,"low":low,"high":high})
            for ref,counts in s.get("confusion",{}).items():
                for label,n in counts.items():
                    confusion_rows.append(dict(**index,reference=ref,prediction=label,n=n))
    keys=["group","level","scope","model_id"]
    _csv(folder,"metrics",keys+["N","C","K","E","K_no_invalid","cases","complete","diagnosis_complete",
                               "reference_pending","pending","incorrect","indeterminate","technical_failure",
                               "invalid_references","unreviewed","missing_human_pair","missing_human_fraction",
                               "missing_reference_pair",
                               *RATES],metric_rows)
    _csv(folder,"recall",keys+["reference","total","correct","pending","absent","recall","low","high"],recall_rows)
    _csv(folder,"confusion",keys+["reference","prediction","n"],confusion_rows)
    paired,cross=[],[]
    for item in report["paired"]:
        for metric,est in item["deltas"].items():
            low,high=est["ci95"] or [None,None]
            paired.append({**item,"metric":metric,"delta":est["value"],"low":low,"high":high,
                           "valid_draws":est["valid_draws"]})
        for a,cols in item["transitions"].items():
            for b,n in cols.items():
                cross.append({**item,"before":a,"after":b,"n":n})
    keys=["model_id","from_view","to_view","planned_pairs","excluded_incomparable","pending","pairs","cases"]
    _csv(folder,"paired",keys+["metric","delta","low","high","draws","valid_draws","strata","singleton_strata"],paired)
    _csv(folder,"paired_transitions",keys+["before","after","n"],cross)
    _csv(folder,"transitions",["case_id","model_id","source","reference","from_view","to_view","from_status",
                               "to_status","from_diagnosis","to_diagnosis","from_outcome","to_outcome",
                               "comparable","resolved"],report["transitions"])
    rep=report["repeatability"]
    rows=[]
    for mid,summary in [(None,rep["overall"]),*rep["by_model"].items()]:
        rows.append(dict(model_id=mid,reference=None,**summary))
        rows.extend(dict(model_id=mid,reference=ref,**s) for ref,s in summary["by_class"].items())
    _csv(folder,"repeatability",["model_id","reference","planned","excluded_incomparable","cases","series",
                                 "pending","reference_pending","complete","stable","stable_wrong",
                                 "stability_all","stability_complete"],rows)
    _csv(folder,"series",["case_id","model_id","view","reference","readings","comparable","finished",
                          "complete","stable","stable_wrong","series"],rep["series"])
    k=report["kappa"]
    rows,cross=[],[]
    for task,mid,item in [("reference",None,k["reference"]),("evidence",None,k["evidence"]),
                          *(("evidence",m,s) for m,s in k["evidence_by_model"].items())]:
        low,high=item["ci95"] or [None,None]
        rows.append(dict(task=task,model_id=mid,low=low,high=high,**item))
        cross.extend(dict(task=task,model_id=mid,**entry) for entry in item["cross_tab"])
    _csv(folder,"kappa",["task","model_id","n","cases","omitted","observed_agreement","value","low","high",
                         "draws","valid_draws","strata","singleton_strata"],rows)
    _csv(folder,"initial_ratings",["task","model_id","first","second","n"],cross)
