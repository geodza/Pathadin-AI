"""Versioned H&E research protocols. Study membership and credentials never belong here."""
import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .protocol import digest

VERSION = '5.2.1'
FORMAT = 'he-study-1'
SAMPLE = Path(__file__).parent/'profiles'/'endometrium.yaml'
STAGES = ['image_batch','adjacent_aggregation','final_slide']
CODE = r'^[A-Za-z][A-Za-z0-9_-]{0,62}$'
Code = Annotated[str, Field(pattern=CODE)]
Text = Annotated[str, Field(min_length=1,max_length=512)]
Limit = Annotated[int, Field(ge=1,le=8192)]
Micron = Annotated[float, Field(gt=0,le=100000)]
Spacing = Annotated[float, Field(ge=.001,le=100)]
Ratio = Annotated[float, Field(ge=0,lt=.9)]


def utc():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class SafeProtocol(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or self.peek_event().anchor:
            raise ValueError('YAML aliases and anchors are not supported.')
        return super().compose_node(parent,index)

    def construct_mapping(self,node,deep=False):
        result={}
        for k,v in node.value:
            key=self.construct_object(k,deep=True)
            if not isinstance(key,str) or key in result:
                raise ValueError('Only unique string property names are accepted.')
            result[key]=self.construct_object(v,deep=deep)
        return result


# YAML 1.2 boolean behaviour keeps unquoted "yes" and "no" rubric values as text.
SafeProtocol.yaml_implicit_resolvers={k:[i for i in v if i[0]!='tag:yaml.org,2002:bool']
                                    for k,v in yaml.SafeLoader.yaml_implicit_resolvers.items()}
SafeProtocol.add_implicit_resolver('tag:yaml.org,2002:bool',re.compile('^(?:true|false)$',re.I),list('TtFf'))


def parse_text(text):
    if not isinstance(text,str) or len(text.encode())>512_000:
        raise ValueError('Choose a JSON or YAML protocol under 500 KiB.')
    try:
        raw=yaml.load(text,Loader=SafeProtocol)
        if not isinstance(raw,dict):
            raise ValueError('A protocol must be a mapping.')
        if 'protocol' in raw:
            if raw.get('hash') and raw['hash']!=digest(raw['protocol']):
                raise ValueError('Protocol hash does not match the exported snapshot.')
            raw=raw['protocol']
        return validate(raw)
    except (yaml.YAMLError,RecursionError,TypeError) as e:
        raise ValueError('Invalid or excessively nested YAML or JSON.') from e


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)


class Grid(Strict):
    native_px: tuple[Limit,Limit]|None=None
    resolution: Literal['native']|None=None
    physical_um: tuple[Micron,Micron]|None=None
    output_mpp: tuple[Spacing,Spacing]|None=None
    overlap_fraction: Ratio|None=None

    @model_validator(mode='after')
    def sizes(self):
        if self.native_px is not None:
            if self.physical_um or self.output_mpp:
                raise ValueError('A native grid cannot also specify a physical size or output spacing.')
            self.resolution='native'
        elif not self.physical_um or not self.output_mpp or self.resolution:
            raise ValueError('Specify native pixels or both physical size and output spacing.')
        elif any(not 1<=round(u/m)<=8192 for u,m in zip(self.physical_um,self.output_mpp)):
            raise ValueError('Output dimensions must be 1–8192 pixels.')
        return self


class View(Strict):
    grids:list[Code]=Field(min_length=1,max_length=8)
    locator:bool=False
    overview:bool=False
    link:Literal['detail_center_in_architecture']|None=None


class Imaging(Strict):
    format:Literal['png_lossless']='png_lossless'
    coverage:Literal['all_mask_intersecting']='all_mask_intersecting'
    overlap_fraction:Ratio=.1
    edge_padding:Literal['white','clip']='white'
    locator_edge:int=Field(default=1024,ge=64,le=4096)
    grids:dict[Code,Grid]=Field(min_length=1,max_length=8)
    views:dict[Code,View]=Field(min_length=1,max_length=12)

    @model_validator(mode='after')
    def known(self):
        if set(self.grids)&{'locator','map','overview'}:
            raise ValueError('Reserved map name used as a grid.')
        for name,v in self.views.items():
            if not set(v.grids)<=self.grids.keys() or len(set(v.grids))!=len(v.grids):
                raise ValueError(f'{name} has missing or repeated grids.')
            if v.link and not {'detail','architecture'}<=set(v.grids):
                raise ValueError('Centre links require both detail and architecture.')
            if v.locator and v.overview:
                raise ValueError('Choose one map per view.')
        return self


class Pipeline(Strict):
    stages:list[str]=Field(default_factory=lambda:STAGES.copy())
    max_final_claims:int=Field(default=3,ge=1,le=20)
    invalid_evidence_policy:Literal['retain_class_and_fail_support']='retain_class_and_fail_support'
    no_majority_vote:Literal[True]=True


class Inference(Strict):
    max_image_base64_bytes:int=Field(default=8388608,ge=1,le=64*1024**2)
    max_batch_base64_bytes:int=Field(default=12582912,ge=1,le=96*1024**2)
    max_request_bytes:int=Field(default=20000000,ge=256,le=120*1024**2)
    max_batch_fields:int=Field(default=6,ge=1,le=100)
    max_tokens:int=Field(default=4096,ge=256,le=65536)
    aggregation_size:int=Field(default=6,ge=2,le=32)
    transport_retries:int=Field(default=2,ge=0,le=2)
    format_repair_passes:int=Field(default=1,ge=0,le=1)
    temperature_if_supported:float=Field(default=0,ge=0,le=2)
    reuse_answers_across_repeats:Literal[False]=False
    disable_provider_prompt_cache_if_supported:bool=True
    total_readings_for_repeatability:int=Field(default=3,ge=1,le=20)
    min_interval_hours:float=Field(default=24,ge=24,le=8760)
    default_max_calls:int=Field(default=1000,ge=1,le=10000000)

    @model_validator(mode='after')
    def limits(self):
        if self.max_image_base64_bytes>self.max_batch_base64_bytes:
            raise ValueError('Image limit must fit inside the batch limit.')
        return self


class ModelSpec(Strict):
    id:Code
    provider:Literal['openai','anthropic','gemini']
    model:str=Field(pattern=r'^[A-Za-z0-9._:/-]{1,180}$')
    max_request_bytes:int=Field(default=20000000,ge=256,le=120*1024**2)
    max_images:int=Field(default=12,ge=1,le=1000)
    supports_temperature:bool=False
    supports_seed:bool=False
    seed:int|None=Field(default=None,ge=0,le=2147483647)
    estimate_per_call:float|None=Field(default=None,ge=0)

    @model_validator(mode='after')
    def compatible(self):
        if self.seed is not None and (not self.supports_seed or self.provider!='gemini'):
            raise ValueError('A seed requires a supporting Gemini endpoint.')
        return self


class Review(Strict):
    reference_reviewers:Literal[2]=2
    evidence_reviewers:Literal[2]=2
    independent_adjudicator:Literal[True]=True
    evidence_blind_to:list[str]
    rubric:dict[str,list[str]|str]
    report_rating:list[str]
    instructions:str=Field(default='',max_length=2000)
    require_comments:bool=False


class Analysis(Strict):
    bootstrap_unit:Literal['case']='case'
    bootstrap_strata:list[str]
    bootstrap_draws:int=Field(default=5000,ge=1,le=20000)
    ci_percentiles:tuple[float,float]=(2.5,97.5)
    exports:list[Literal['csv','json','svg']]=Field(default_factory=lambda:['csv','json','svg'])
    metrics:list[Literal['diagnosis','evidence','paired','repeatability','agreement']]=Field(
        default_factory=lambda:['diagnosis','evidence','paired','repeatability','agreement'])


class ClassDetail(Strict):
    name:Text
    criteria:str=Field(default='',max_length=1500)


class ResearchProtocol(Strict):
    id:Code
    name:Text
    version:str=Field(pattern=r'^\d{1,5}\.\d{1,5}\.\d{1,5}$')
    organ:Text
    material:Text='Index H&E slide'
    stain:Text='H&E'
    task:Text='slide_classification'
    unit:Text='index_slide'
    allowed_metadata:list[Literal['organ','stain','material','task','unit']]=Field(default_factory=lambda:['organ'])
    zero_shot:Literal[True]=True
    class_mode:Literal['open','closed']='closed'
    diagnostic_classes:list[Code]=Field(max_length=60)
    class_rules:dict[str,str|list[str]|None]
    class_details:dict[Code,ClassDetail]=Field(default_factory=dict)
    abstention:Code|None='indeterminate'
    technical_failure_is_diagnostic_label:Literal[False]=False
    image_plan:Imaging
    pipeline:Pipeline
    inference:Inference
    review:Review
    analysis:Analysis
    prompts:dict[str,str]
    model_presets:list[ModelSpec]=Field(default_factory=list,max_length=16)

    @model_validator(mode='after')
    def check_content(self):
        codes=self.diagnostic_classes
        self.class_rules.setdefault('priority',codes.copy())
        self.class_rules.setdefault('insufficient_morphology',self.abstention)
        keys={c.casefold() for c in codes}
        reserved={'technical_failure','failed','technical_error','pending','classified'}
        if len(keys)!=len(codes) or keys&(reserved|{'priority','insufficient_morphology','indeterminate','__proto__','constructor','prototype'}) or (self.abstention and self.abstention.casefold() in keys|reserved):
            raise ValueError('Use distinct class codes. Status and abstention values cannot be classes.')
        if self.class_mode=='closed' and len(codes)<2:
            raise ValueError('Closed classification requires at least two categories.')
        priority=self.class_rules.get('priority',codes)
        if not isinstance(priority,list) or sorted(priority)!=sorted(codes):
            raise ValueError('Priority must include each diagnostic class exactly once.')
        if set(self.class_rules)-set(codes)-{'priority','insufficient_morphology'} or set(self.class_details)-set(codes):
            raise ValueError('Remove obsolete class metadata.')
        if self.class_rules.get('insufficient_morphology',self.abstention)!=self.abstention:
            raise ValueError('The abstention rule conflicts with the configured label.')
        for c in codes:
            text=self.class_rules.get(c)
            if not isinstance(text,str) or not text.strip() or len(text)>4000:
                raise ValueError(f'Define {c} in plain text.')
        if not self.name.strip() or not self.organ.strip() or not self.material.strip() or not self.stain.strip() or not self.unit.strip() or not self.task.strip():
            raise ValueError('Fill in the general settings.')
        if 'organ' not in self.allowed_metadata or len(self.allowed_metadata)!=len(set(self.allowed_metadata)):
            raise ValueError('Include organ once. Only protocol-level metadata is permitted.')
        if self.pipeline.stages!=STAGES or set(self.prompts)!=set(STAGES):
            raise ValueError('Specify all three stages exactly once in order.')
        for k,text in self.prompts.items():
            if not text.strip() or len(text)>24000 or re.search(r'\{\{|\}\}|\$\{|<%(?:=)?|\x00',text):
                raise ValueError(f'{k} needs a literal prompt without executable placeholders.')
        if len({m.id for m in self.model_presets})!=len(self.model_presets):
            raise ValueError('Duplicate model preset ID.')
        if self.analysis.bootstrap_strata!=['source','reference_class'] or self.analysis.ci_percentiles!=(2.5,97.5):
            raise ValueError('Use source × reference-class strata and percentile limits 2.5 and 97.5.')
        if not self.analysis.exports or not self.analysis.metrics:
            raise ValueError('Choose export formats and summary measures.')
        if self.review.evidence_blind_to!=['model_identity','reference_diagnosis','other_ratings'] or self.review.report_rating!=['pass','fail']:
            raise ValueError('Blinding and pass/fail review requirements must be retained.')
        if self.review.rubric!=defaults()['review']['rubric']:
            raise ValueError('The four core review scales and comment field must be preserved.')
        return self


def defaults():
    return yaml.load(SAMPLE.read_text(encoding='utf-8'),Loader=SafeProtocol)


def validate(raw):
    p=ResearchProtocol.model_validate(raw).model_dump(mode='json',exclude_none=True)
    p['abstention']=raw.get('abstention','indeterminate')
    return p


def templates():
    original=validate(defaults())
    p=defaults()
    p.update(id='custom_he',name='Custom H&E',organ='Specify organ',class_rules={'class_a':'Define the first category.',
             'class_b':'Define the second category.','priority':['class_a','class_b'],'insufficient_morphology':'indeterminate'},
             diagnostic_classes=['class_a','class_b'],prompts=dict(
        image_batch='Examine only the supplied H&E fields and metadata. Describe visible morphology and relevant alternatives. Distinguish observation from interpretation. Cite the supplied field identifiers for every claim. State uncertainty and follow the response schema.',
        adjacent_aggregation='Integrate adjacent reports from this slide. Preserve disagreement, uncertainty and links to original fields. Do not vote across overlapping images or add findings. Account for each child report.',
        final_slide='Classify this slide using the supplied definitions and response schema. Cite original fields for decisive claims. Describe uncertainty. Do not infer stage, treatment or molecular findings.'))
    p['inference']['total_readings_for_repeatability']=1
    p['image_plan']['grids'].pop('architecture')
    p['image_plan']['views']={'detail_only':p['image_plan']['views']['detail_only']}
    return [original,validate(p)]


def warnings_for(p,previous=None):
    removed=set((previous or {}).get('diagnostic_classes',[]))|set(defaults()['diagnostic_classes'])
    removed-=set(p['diagnostic_classes'])
    warnings=[]
    for stage,text in p['prompts'].items():
        for code in sorted(removed):
            if re.search(r'\b'+re.escape(code)+r'\b',text,re.I):
                warnings.append(f'{stage} still mentions {code}.')
        if 'endomet' not in p['organ'].lower() and re.search(r'endometri|\bAH/?EIN\b',text,re.I):
            warnings.append(f'{stage} still contains organ-specific wording.')
    return warnings


class ProtocolStore:
    def __init__(self, base):
        self.base=Path(base)/'profiles'
        self.base.mkdir(exist_ok=True,parents=True)
        self.lock=threading.RLock()

    def get(self, key):
        if not re.fullmatch('[a-f0-9]{64}',key): raise ValueError('Unknown protocol hash.')
        obj=json.loads((self.base/(key+'.json')).read_text(encoding='utf-8'))
        if obj['hash']!=key or digest(obj['protocol'])!=key:
            raise ValueError('Frozen protocol integrity check failed.')
        return obj

    def all(self):
        return [self.get(p.stem) for p in sorted(self.base.glob('*.json'))]

    def freeze(self, raw):
        p=validate(raw)
        with self.lock:
            for old in self.all():
                if p==old['protocol']:return old
            versions={v['protocol']['version'] for v in self.all() if v['protocol']['id']==p['id']}
            if p['version'] in versions:
                a,b,c=map(int,p['version'].split('.'))
                while f'{a}.{b}.{c}' in versions:c+=1
                p['version']=f'{a}.{b}.{c}'
            key=digest(p)
            obj=dict(protocol=p,hash=key,frozen_at=utc(),app_version=VERSION,format_version=FORMAT)
            save_json(self.base/(key+'.json'),obj)
            return obj
