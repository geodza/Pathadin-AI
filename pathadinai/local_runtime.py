"""Local ONNX detectors. Coordinates are centres in the input tile, in pixels.

SoftCTM 20x implements the two-stage WSI recipe described by Schoenpflug
and Koelzer (https://github.com/lely475/SoftCTM, arXiv:2312.12151).
Pathadin decodes each tile independently and keeps the central predictions.
It does not build the reference pipeline's slide-sized probability arrays.
"""
import os
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

import numpy as np
from PIL import Image


_DLL_DIRS = []
_PROVIDER = 'CUDAExecutionProvider'
_FLOOR = 0.05
_IOU = 0.50


def _ort():
    try:
        import onnxruntime as ort
    except (ImportError, OSError) as exc:
        raise ValueError('Install ONNX Runtime in the Pathadin environment, then restart.') from exc
    return ort


@lru_cache(maxsize=1)
def _load_cuda():
    ort = _ort()
    if _PROVIDER not in ort.get_available_providers():
        raise ValueError('The installed ONNX Runtime has no CUDA support. Choose CPU.')
    if os.name == 'nt':
        # Keep these handles alive for libraries cuDNN loads on first convolution.
        # Optional NVIDIA wheels can live in a different site-packages directory.
        nvidia = find_spec('nvidia')
        roots = nvidia.submodule_search_locations if nvidia else []
        for root in roots or []:
            for component in ('cuda_runtime', 'cublas', 'cudnn', 'cufft', 'cuda_nvrtc',
                              'curand', 'nvjitlink', 'cu13'):
                folder = Path(root) / component / 'bin'
                for directory in (folder, folder / 'x86_64'):
                    if directory.is_dir():
                        _DLL_DIRS.append(os.add_dll_directory(str(directory)))
    if hasattr(ort, 'preload_dlls'):
        ort.preload_dlls()


def _session(model, device):
    ort = _ort()
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(6, os.cpu_count() or 1)
    options.log_severity_level = 3  # Routine CPU shape-operator placement is expected on CUDA.
    options.add_session_config_entry('session.intra_op.allow_spinning', '0')
    if device == 'cpu':
        providers = ['CPUExecutionProvider']
    elif device == 'cuda':
        _load_cuda()
        # Avoid rounding float32 convolutions to TF32 near review score thresholds.
        providers = [(_PROVIDER, {'use_tf32': 0, 'cudnn_conv_algo_search': 'HEURISTIC',
                                  'arena_extend_strategy': 'kSameAsRequested'})]
    else:
        raise ValueError('Choose CPU or CUDA for local inference.')
    session = ort.InferenceSession(model, sess_options=options, providers=providers)
    if device == 'cuda' and _PROVIDER not in session.get_providers():
        raise ValueError('CUDA could not initialize. Check the NVIDIA runtime or choose CPU.')
    session.disable_fallback()
    return session


@lru_cache(maxsize=1)
def _cuda_works():
    """Wheel metadata alone does not establish that the driver and DLLs work."""
    try:
        _load_cuda()
        from onnx import TensorProto, helper
        x = helper.make_tensor_value_info('x', TensorProto.FLOAT, [2])
        y = helper.make_tensor_value_info('y', TensorProto.FLOAT, [2])
        node = helper.make_node('Relu', ['x'], ['y'])
        graph = helper.make_graph([node], 'device_check', [x], [y])
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
        session = _session(model.SerializeToString(), 'cuda')
        output = session.run(None, {'x': np.array([-1, 1], np.float32)})[0]
        return bool(np.array_equal(output, [0, 1]))
    except Exception:
        # A missing GPU or optional GPU dependency must not disable CPU inference.
        return False


def describe_devices():
    try:
        providers = _ort().get_available_providers()
    except ValueError:
        return []
    devices = []
    if 'CPUExecutionProvider' in providers:
        devices.append({'id': 'cpu', 'name': 'CPU'})
    if _PROVIDER in providers and _cuda_works():
        devices.append({'id': 'cuda', 'name': 'NVIDIA GPU (CUDA)'})
    return devices


def _check_input(session, channels, edge):
    inputs = session.get_inputs()
    if len(inputs) != 1 or inputs[0].type != 'tensor(float)':
        raise ValueError('Expected one float32 input in NCHW layout.')
    dims = inputs[0].shape
    expected = [1, channels, edge, edge]
    if not dims or len(dims) != 4 or any(
        isinstance(d, int) and d != required for d, required in zip(dims, expected)
    ):
        raise ValueError(f'ONNX input dimensions {dims} do not match {expected}.')


def _run(session, pixels):
    tensor = np.ascontiguousarray(pixels[None, ...], dtype=np.float32)
    output = session.run([session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor})[0]
    if not isinstance(output, np.ndarray) or output.dtype.kind != 'f' or not np.isfinite(output).all():
        raise ValueError('The model must return finite floating-point values.')
    return output.astype(np.float32, copy=False)


def _normalization(manifest):
    scale = float(manifest.get('scale', 1 / 255))
    mean = np.asarray(manifest.get('mean', [0.] * 3), dtype=np.float32)
    std = np.asarray(manifest.get('std', [1.] * 3), dtype=np.float32)
    if (mean.shape != (3,) or std.shape != (3,) or not np.isfinite(scale) or scale <= 0
            or not np.isfinite(mean).all() or not np.isfinite(std).all() or np.any(std <= 0)):
        raise ValueError('Use positive image scale, three RGB means and three positive RGB deviations.')
    return scale, mean, std


def _nms(boxes, centres, scores, classes):
    """Greedy per-class suppression. Equal scores retain the earlier model row."""
    left, top, right, bottom = boxes.T
    area = (right - left) * (bottom - top)
    # IoU > 0.50 requires the other centre to be inside both axis intervals:
    # otherwise intersection covers at most half of the other box. Index by
    # centre x so a tile full of small cells doesn't need all pair comparisons.
    x, y = centres.T
    by_x = np.argsort(x)
    sorted_x = x[by_x]
    starts = np.searchsorted(sorted_x, left)
    stops = np.searchsorted(sorted_x, right, side='right')
    pending = np.ones(len(boxes), dtype=bool)
    for i in np.argsort(-scores, kind='stable'):
        if not pending[i]:
            continue
        yield i
        pending[i] = False
        nearby = by_x[starts[i]:stops[i]]
        j = nearby[pending[nearby] & (classes[nearby] == classes[i])
                   & (y[nearby] >= top[i]) & (y[nearby] <= bottom[i])]
        if j.size:
            dx = np.minimum(right[i], right[j]) - np.maximum(left[i], left[j])
            dy = np.minimum(bottom[i], bottom[j]) - np.maximum(top[i], top[j])
            inter = dx * dy
            pending[j[inter > _IOU * (area[i] + area[j] - inter)]] = False


def _boxes(out, fmt, edge, n_classes):
    if out.ndim == 3 and out.shape[0] == 1:
        out = out[0]
    if out.ndim != 2:
        raise ValueError('Expected a detection matrix for one image.')
    if fmt == 'xyxy':
        if out.shape[1] != 6:
            raise ValueError('XYXY output must have six columns: x1, y1, x2, y2, score, class.')
        boxes, scores, classes = out[:, :4], out[:, 4], out[:, 5]
    elif fmt == 'yolo':
        # Raw YOLOv8 detection head, one class probability per class, no objectness.
        if out.shape[0] == 4 + n_classes:
            out = out.T
        if out.shape[1] != 4 + n_classes:
            raise ValueError('YOLO output channels must equal four coordinates plus the number of labels.')
        probs = out[:, 4:]
        if np.any((probs < 0) | (probs > 1)):
            raise ValueError('Expected YOLO class probabilities in the range [0, 1].')
        classes = np.argmax(probs, axis=1)
        scores = np.max(probs, axis=1)
        xy, half = out[:, :2], out[:, 2:4] * 0.5
        boxes = np.column_stack((xy - half, xy + half))
    else:
        raise ValueError('Unsupported local model format.')
    if np.any((scores < 0) | (scores > 1)):
        raise ValueError('Detection scores must be probabilities in the range [0, 1].')
    keep = scores >= _FLOOR
    boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    if np.any((classes != np.floor(classes)) | (classes < 0) | (classes >= n_classes)):
        raise ValueError('A predicted class is outside the zero-based label list.')
    if len(boxes) > 65536:
        raise ValueError('Too many candidate detections in one tile. Check output format and tile size.')
    centres = (boxes[:, 2:] + boxes[:, :2]) * 0.5
    sizes = boxes[:, 2:] - boxes[:, :2]
    keep = np.all((centres >= 0) & (centres < edge) & (sizes > 0), axis=1)
    boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    centres, sizes = centres[keep], sizes[keep]
    return [{'x': float(centres[i, 0]), 'y': float(centres[i, 1]),
             'w': float(sizes[i, 0]), 'h': float(sizes[i, 1]),
             'score': float(scores[i]), 'label': int(classes[i])}
            for i in _nms(boxes, centres, scores, classes)]


@lru_cache(maxsize=1)
def _area_weights():
    # Integral overlaps of eight source intervals with five destination intervals.
    source = np.arange(8)[:, None] * 5
    dest = np.arange(5)[None, :] * 8
    weights = np.maximum(0, np.minimum(source + 5, dest + 8) - np.maximum(source, dest))
    weights = weights.astype(np.float32) / 8
    weights.setflags(write=False)
    return weights


def _area_20x(rgb):
    """Exact 8:5 area resampling of the 0.5 µm/px cell tile to 0.8 µm/px."""
    weights = _area_weights()
    result = rgb.astype(np.float32)
    for axis in (0, 1):
        rows = np.moveaxis(result, axis, -1)
        compact = rows.reshape(-1, 8) @ weights
        result = np.moveaxis(compact.reshape(*rows.shape[:-1], 640), -1, axis)
    return np.rint(result).transpose(2, 0, 1) / 255


def _cells(logits):
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter
    from scipy.special import softmax

    if logits.ndim != 4 or logits.shape[:2] != (1, 3):
        raise ValueError('Expected SoftCTM logits for empty space, background cells and tumour cells.')
    probabilities = softmax(logits[0], axis=0)
    # At 0.5 µm/px, the published 3 µm centre separation is 6 pixels.
    # Discard empty and completely flat neighbourhoods before tie suppression.
    # A blank padded tile can otherwise create >1 million equal peak candidates.
    valid = np.maximum(probabilities[1], probabilities[2]) > probabilities[0]
    if not valid.any():
        return []
    foreground = gaussian_filter(1 - probabilities[0], sigma=3, mode='mirror')
    valid &= foreground == maximum_filter(foreground, size=13, mode='nearest')
    valid &= foreground > minimum_filter(foreground, size=13, mode='nearest')
    ys, xs = np.nonzero(valid)
    cells = []
    for i in np.argsort(-foreground[ys, xs], kind='stable'):
        y, x = int(ys[i]), int(xs[i])
        if valid[y, x]:
            label = int(probabilities[2, y, x] > probabilities[1, y, x])
            cells.append({'x': x + .5, 'y': y + .5, 'label': label,
                          'score': float(probabilities[1 + label, y, x])})
            valid[max(0, y - 5):y + 6, max(0, x - 5):x + 6] = False
    return cells


class LocalRuntime:
    """Load a trusted detector once per run and reuse its sessions across tiles."""
    def __init__(self, folder: Path, manifest: dict, device: str):
        folder = Path(folder)
        self.device = device
        self.edge = int(manifest['edge'])
        self.fmt = manifest['format']
        self.n_classes = len(manifest['labels'])
        if self.fmt == 'softctm':
            if self.edge != 1024 or manifest['mpp'] != 0.5 or self.n_classes != 2:
                raise ValueError('SoftCTM 20× requires 1024 pixels at 0.5 µm/px and two labels.')
            self.tissue = _session(str(folder / 'tissue_sgm.onnx'), device)
            _check_input(self.tissue, 3, 640)
            self.cell = _session(str(folder / 'cell_detection_20x.onnx'), device)
            _check_input(self.cell, 5, 1024)
        elif self.fmt in ('yolo', 'xyxy') and self.n_classes:
            if manifest.get('file', 'model.onnx') != 'model.onnx':
                raise ValueError('Use model.onnx for a custom detector.')
            self.scale, self.mean, self.std = _normalization(manifest)
            self.detector = _session(str(folder / 'model.onnx'), device)
            _check_input(self.detector, 3, self.edge)
        else:
            raise ValueError('Expected SoftCTM, XYXY or YOLO detections with named classes.')

    def predict(self, image: Image.Image) -> list[dict]:
        if image.size != (self.edge, self.edge):
            raise ValueError(f'Expected an input tile of {self.edge} × {self.edge} pixels.')
        rgb = np.asarray(image.convert('RGB') if image.mode != 'RGB' else image)
        if self.fmt != 'softctm':
            pixels = (rgb.astype(np.float32) * self.scale - self.mean) / self.std
            out = _run(self.detector, pixels.transpose(2, 0, 1))
            return _boxes(out, self.fmt, self.edge, self.n_classes)

        from scipy.special import softmax
        tissue = _run(self.tissue, _area_20x(rgb))
        if tissue.shape != (1, 2, 640, 640):
            raise ValueError('Unexpected SoftCTM tissue output. Check the 20× model pair.')
        data = np.empty((5, self.edge, self.edge), dtype=np.float32)
        np.divide(rgb.transpose(2, 0, 1), 255., out=data[:3])
        for channel, plane in enumerate(softmax(tissue[0], axis=0), 3):
            data[channel] = np.asarray(Image.fromarray(plane).resize(image.size, Image.Resampling.BILINEAR))
        logits = _run(self.cell, data)
        if logits.shape != (1, 3, self.edge, self.edge):
            raise ValueError('Unexpected SoftCTM cell output. Check the 20× model pair.')
        return _cells(logits)
