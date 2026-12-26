"""Generated detector output and real, generated ONNX graph checks."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from pathadinai import local_runtime as rt


class TileDecoderTests(unittest.TestCase):
    def test_exact_area_downsample(self):
        tile = np.zeros((1024, 1024, 3), dtype=np.uint8)
        tile[:, :1, 0] = 128
        tile[1:2, :, 1] = 64
        tile[..., 2] = 255
        data = rt._area_20x(tile)
        self.assertEqual(data.shape, (3, 640, 640))
        self.assertEqual(data.dtype, np.float32)
        np.testing.assert_allclose(data[:, 0, 0], np.array([80, 24, 255]) / 255)
        np.testing.assert_allclose(data[:, 1, 1], np.array([0, 16, 255]) / 255)

    def test_heatmap_peak_order_and_empty_class(self):
        logits = np.zeros((1, 3, 112, 112), np.float32)
        logits[:, 0] = 2.
        with patch('scipy.ndimage.gaussian_filter') as smooth:
            self.assertEqual(rt._cells(logits), [])
            smooth.assert_not_called()
        logits[0, 1, 33, 72] = 8.
        logits[0, 2, 77, 10] = 7.
        logits[0, 2, 11, 55] = 1.99  # Empty score wins
        result = rt._cells(logits)
        self.assertEqual(sorted((r['label'], r['x'], r['y']) for r in result),
                         [(0, 72.5, 33.5), (1, 10.5, 77.5)])
        self.assertTrue(all(.99 < r['score'] < 1. for r in result))

    def test_xyxy_nms_floor_and_boundaries(self):
        rows = np.array([[0, 0, 20, 10, .7, 1], [1, 0, 21, 10, .9, 1],
                         [1, 0, 21, 10, .6, 0], [1, 1, 2, 2, .04, 0],
                         [62, 1, 66, 4, .9, 0], [3, 4, 3, 5, .99, 0]])
        result = rt._boxes(rows[None], 'xyxy', 64, 2)
        self.assertEqual(result, [
            dict(x=11., y=5., w=20., h=10., label=1, score=.9),
            dict(x=11., y=5., w=20., h=10., label=0, score=.6)])
        self.assertEqual(rt._boxes(rows[:0], 'xyxy', 64, 2), [])

    def test_yolo_layouts_are_equivalent(self):
        rows = np.array([[12, 21, 10, 4, .3, .7], [47, 42, 4, 3, .8, .2]])
        out = rt._boxes(rows.T[None], 'yolo', 64, 2)
        self.assertEqual(out, rt._boxes(rows[None], 'yolo', 64, 2))
        self.assertEqual(out[0], dict(x=47., y=42., w=4., h=3., label=0, score=.8))
        self.assertEqual(out[1]['label'], 1)

    def test_indexed_suppression_matches_all_pairs(self):
        rng = np.random.default_rng(42)
        centres = rng.uniform(0, 100, (300, 2))
        sizes = rng.uniform(4, 80, (300, 2))
        area = sizes.prod(axis=1)
        boxes = np.column_stack((centres - sizes / 2, centres + sizes / 2))
        classes = rng.integers(0, 2, len(area))
        scores = rng.integers(1, 100, len(area)) / 100
        keep = []
        for i in np.argsort(-scores, kind='stable'):
            overlap = (np.minimum(boxes[i, 2:], boxes[keep, 2:])
                       - np.maximum(boxes[i, :2], boxes[keep, :2]))
            inter = np.maximum(0, overlap).prod(axis=1)
            iou = inter / (area[i] + area[keep] - inter)
            if not np.any((classes[keep] == classes[i]) & (iou > .50)):
                keep.append(i)
        self.assertEqual(list(rt._nms(boxes, centres, scores, classes)), keep)

    def test_unknown_classes_and_shapes_fail_loudly(self):
        for fmt, matrix in [('xyxy', [[1, 2, 3, 4, .9, 2]]),
                            ('xyxy', [[1, 2, 3, 4, .9, .8]]),
                            ('xyxy', [[1, 2, 3, 4, 22, 1]]),
                            ('xyxy', [[1, 2, 3]]),
                            ('yolo', [[1, 2, 3, 4, .5, .9, .1]]),
                            ('yolo', [[1, 2, 3, 4, -.1, .9]])]:
            with self.subTest(fmt=fmt, matrix=matrix), self.assertRaises(ValueError):
                rt._boxes(np.array(matrix), fmt, 64, 2)
        with self.assertRaises(ValueError):
            rt._normalization(dict(std=[1, 0, 1]))

    def test_cpu_remains_available_if_cuda_probe_fails(self):
        with patch.object(rt, '_ort') as ort, patch.object(rt, '_cuda_works', return_value=False):
            ort.return_value.get_available_providers.return_value = ['CPUExecutionProvider', 'CUDAExecutionProvider']
            self.assertEqual([d['id'] for d in rt.describe_devices()], ['cpu'])
            with patch.object(rt, '_load_cuda'), self.assertRaisesRegex(ValueError, 'CUDA'):
                rt._session('unused', 'cuda')


@unittest.skipUnless(importlib.util.find_spec('onnxruntime') and importlib.util.find_spec('onnx'),
                     'Requires optional local inference dependencies')
class RealONNXTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def write(self, name, input_name, input_shape, output_shape, nodes):
        from onnx import TensorProto, helper, checker, save
        x = helper.make_tensor_value_info(input_name, TensorProto.FLOAT, input_shape)
        y = helper.make_tensor_value_info('out', TensorProto.FLOAT, output_shape)
        graph = helper.make_graph(nodes, 'generated_fixture', [x], [y])
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
        checker.check_model(model)
        save(model, self.folder / name)

    def test_custom_rgb_and_normalization(self):
        from onnx import TensorProto, helper
        # A generated XYXY detector whose score depends on the input tensor.
        prefix = helper.make_tensor('box', TensorProto.FLOAT, [1, 4], [8, 3, 16, 7])
        label = helper.make_tensor('label', TensorProto.FLOAT, [1, 1], [0])
        self.write('model.onnx', 'pixels', [1, 3, 32, 32], [1, 6], [
            helper.make_node('Constant', [], ['coords'], value=prefix),
            helper.make_node('Constant', [], ['label'], value=label),
            helper.make_node('ReduceMean', ['pixels'], ['confidence'], axes=[1, 2, 3], keepdims=0),
            helper.make_node('Flatten', ['confidence'], ['score'], axis=1),
            helper.make_node('Concat', ['coords', 'score', 'label'], ['out'], axis=1),
        ])
        manifest = dict(format='xyxy', edge=32, labels=['candidate'], mpp=.5,
                        mean=[.1, 0., 0.], std=[.5, 1., 1.], scale=.01)
        detector = rt.LocalRuntime(self.folder, manifest, 'cpu')
        result = detector.predict(Image.new('RGB', (32, 32), (40, 20, 10)))
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]['score'], .3, places=5)
        self.assertEqual((result[0]['x'], result[0]['y']), (12., 5.))
        with self.assertRaisesRegex(ValueError, 'dimensions'):
            rt.LocalRuntime(self.folder, dict(manifest, edge=64), 'cpu')
        with self.assertRaisesRegex(ValueError, 'tile'):
            detector.predict(Image.new('RGB', (32, 30)))

    def test_two_stage_softctm_contract(self):
        from onnx import helper
        self.write('tissue_sgm.onnx', 'tissue_rgb', [1, 3, 640, 640], [1, 2, 640, 640], [
            helper.make_node('Split', ['tissue_rgb'], ['r', 'g', 'b'], axis=1),
            helper.make_node('Concat', ['g', 'b'], ['out'], axis=1)])
        self.write('cell_detection_20x.onnx', 'combined', [1, 5, 1024, 1024], [1, 3, 1024, 1024], [
            helper.make_node('Split', ['combined'], ['r', 'g', 'b', 't0', 't1'], axis=1),
            helper.make_node('Add', ['g', 't0'], ['g1']),
            helper.make_node('Add', ['b', 't1'], ['b1']),
            helper.make_node('Concat', ['r', 'g1', 'b1'], ['out'], axis=1)])
        manifest = dict(format='softctm', edge=1024, labels=['background cell', 'tumour cell'], mpp=.5)
        detector = rt.LocalRuntime(self.folder, manifest, 'cpu')
        image = Image.new('RGB', (1024, 1024), 'red')
        draw = ImageDraw.Draw(image)
        draw.ellipse((91, 191, 109, 209), fill='blue')
        draw.ellipse((391, 791, 409, 809), fill='lime')
        result = sorted(detector.predict(image), key=lambda r: r['label'])
        self.assertEqual([r['label'] for r in result], [0, 1])
        for r, xy in zip(result, [(400.5, 800.5), (100.5, 200.5)]):
            np.testing.assert_allclose([r['x'], r['y']], xy, atol=1)
            self.assertGreater(r['score'], .6)
