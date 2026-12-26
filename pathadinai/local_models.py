"""Local-only ONNX library. Each entry is immutable and identified by its entire recipe."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import threading
from uuid import uuid4
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .local_runtime import LocalRuntime, describe_devices

SOFT = {
    'name': 'SoftCTM 20×', 'format': 'softctm', 'edge': 1024, 'mpp': 0.5,
    'stain': 'H&E', 'labels': ['Background cell', 'Tumour cell'],
    'version': 'OCELOT · 20x', 'source': 'https://github.com/lely475/SoftCTM',
}
SOFT_FILES = ('cell_detection_20x.onnx', 'tissue_sgm.onnx')
SOFT_SHA = {
    'cell_detection_20x.onnx':'728ab46fd1a1d5f76c5aa62705aeeabf0cddecf8fab6424283572962d488f368',
    'tissue_sgm.onnx':'2d879ed64118161debca3389ed8cbcbb4d4a61f8d2b9bc1d44c2d7dca03c7dc9',
}
LIMIT = 1024 * 1024 * 1024


class Detector(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=80)
    version: str = Field(default='1', min_length=1, max_length=60)
    stain: str = Field(default='H&E', min_length=1, max_length=40)
    format: Literal['xyxy', 'yolo']
    edge: int = Field(ge=128, le=2048, strict=True)
    mpp: float = Field(ge=.01, le=25)
    labels: list[str] = Field(min_length=1, max_length=128)
    scale: float = Field(default=1/255, gt=0, le=255)
    mean: tuple[float, float, float] = (0., 0., 0.)
    std: tuple[float, float, float] = (1., 1., 1.)

    @field_validator('labels')
    @classmethod
    def names(cls, values):
        if any(not v or len(v)>64 or not v.isprintable() or v[0] in '=+-@' for v in values):
            raise ValueError('Use plain class names of 1–64 characters.')
        if len(set(v.casefold() for v in values)) != len(values):
            raise ValueError('Class names must be distinct.')
        return values

    @field_validator('name','stain','version')
    @classmethod
    def text(cls, value):
        if not value.isprintable() or value[0] in '=+-@':
            raise ValueError('Use a plain text name.')
        return value

    @field_validator('std')
    @classmethod
    def positive(cls, values):
        if min(values) <= 0:
            raise ValueError('Normalization deviations must be positive.')
        return values


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def validate_file(path):
    import onnx
    # Inspect before ORT can resolve any on-disk sidecar references.
    model = onnx.load(path, load_external_data=False)
    def inspect(message):
        if isinstance(message, onnx.TensorProto) and (
            message.data_location == onnx.TensorProto.EXTERNAL or message.external_data
        ):
            raise ValueError('Use a self-contained ONNX file. External data files are unsupported.')
        if isinstance(message, onnx.NodeProto) and message.domain not in ('', 'ai.onnx','ai.onnx.ml','com.microsoft'):
            raise ValueError('This model requires unsupported custom operators.')
        for field, value in message.ListFields():
            if field.type == field.TYPE_MESSAGE:
                for child in (value if field.is_repeated else (value,)):
                    inspect(child)
    inspect(model)
    onnx.checker.check_model(model)


def identity(manifest):
    payload = {k:v for k,v in manifest.items() if k != 'id'}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',',':')).encode()).hexdigest()[:24]


class Library:
    def __init__(self, base: Path):
        self.base = base
        self.lock = threading.Lock()
        base.mkdir(parents=True, exist_ok=True)

    def resolve(self, key: str, verify=True):
        if not re.fullmatch('[a-f0-9]{24}', key):
            raise ValueError('Invalid model identifier.')
        folder = self.base / key
        try:
            manifest = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
            if not isinstance(manifest, dict) or manifest.get('id') != key or identity(manifest) != key:
                raise ValueError('Model settings have changed. Reimport the original file.')
            files = SOFT_FILES if manifest['format']=='softctm' else ('model.onnx',)
            if manifest['format']=='softctm' and manifest.get('sha256')!=SOFT_SHA:
                raise ValueError('This SoftCTM model differs from the supported 20× release.')
            for name in files:
                if not (folder/name).is_file() or (verify and sha(folder/name) != manifest['sha256'][name]):
                    raise ValueError('Model file changed or missing. Check the original installation.')
            return folder, manifest
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError('Model is missing or damaged.') from exc

    def entries(self):
        for folder in sorted(self.base.iterdir()):
            if re.fullmatch('[a-f0-9]{24}',folder.name):
                try:
                    yield self.resolve(folder.name, verify=False)[1]
                except ValueError:
                    continue

    def install(self, recipe, streams):
        from PIL import Image
        spec = SOFT.copy() if recipe.get('format')=='softctm' else {
            **Detector.model_validate(recipe).model_dump(mode='json'), 'file':'model.onnx'}
        names = SOFT_FILES if spec['format']=='softctm' else ('model.onnx',)
        if set(streams) != set(names):
            raise ValueError('Provide the required ONNX files for this model.')
        with tempfile.TemporaryDirectory(dir=self.base, prefix='import-') as tmp:
            stage = Path(tmp)/'model'
            stage.mkdir()
            spec['sha256'] = {}
            for name in names:
                path = stage/name
                checksum = hashlib.sha256()
                with path.open('wb') as out:
                    while chunk := streams[name].read(1024**2):
                        if out.tell()+len(chunk) > LIMIT:
                            raise ValueError('The maximum size per ONNX file is 1 GiB.')
                        checksum.update(chunk)
                        out.write(chunk)
                if not path.stat().st_size:
                    raise ValueError('Empty model file.')
                spec['sha256'][name] = checksum.hexdigest()
                if spec['format']=='softctm' and spec['sha256'][name]!=SOFT_SHA[name]:
                    raise ValueError('Expected the original '+name+' from the supported SoftCTM 20× release.')
            spec['id'] = identity(spec)
            dest = self.base/spec['id']
            if dest.exists():
                try:
                    return self.resolve(spec['id'])[1]
                except ValueError:
                    pass  # Revalidate the replacement before moving the damaged entry aside.
            # A byte-identical installed entry was already validated above by
            # comparing its full recipe and verifying every installed hash.
            for name in names:
                validate_file(stage/name)
            # Reject an incompatible shape or decoder before saving a broken entry.
            runtime = LocalRuntime(stage, spec, 'cpu')
            runtime.predict(Image.new('RGB',(spec['edge'],)*2,'white'))
            del runtime
            (stage/'manifest.json').write_text(json.dumps(spec,indent=2,ensure_ascii=False),encoding='utf-8')
            with self.lock:
                backup=None
                if dest.exists():
                    try:
                        return self.resolve(spec['id'])[1]
                    except ValueError:
                        backup=self.base/('damaged-'+uuid4().hex)
                        dest.rename(backup)
                try:
                    stage.rename(dest)
                except OSError:
                    if backup is not None:
                        backup.rename(dest)
                    raise
            return self.resolve(spec['id'])[1]


@lru_cache(maxsize=1)
def devices():
    return describe_devices()


def register_local_models(app, data):
    library = Library(data/'local-models')

    @app.get('/api/local/models')
    def models():
        return {'models':list(library.entries()), 'devices':devices()}

    @app.post('/api/local/models')
    def add_model(recipe:str=Form(...), model:UploadFile=File(...), tissue:UploadFile|None=File(None)):
        try:
            if len(recipe)>16384:
                raise ValueError('Model settings are too long.')
            settings=json.loads(recipe)
            if not isinstance(settings,dict):
                raise ValueError('Expected JSON model settings.')
            if settings.get('format')=='softctm':
                if tissue is None:
                    raise ValueError('Select both the 20× cell detector and tissue model.')
                files = {SOFT_FILES[0]:model.file, SOFT_FILES[1]:tissue.file}
            else:
                files={'model.onnx':model.file}
            return library.install(settings,files)
        except ValidationError as exc:
            problem=exc.errors()[0]
            raise HTTPException(422,' '.join(map(str,problem['loc']))+' • '+problem['msg']) from exc
        except Exception as exc:
            raise HTTPException(400,'Could not import model. '+str(exc)[:400]) from exc
    return library
