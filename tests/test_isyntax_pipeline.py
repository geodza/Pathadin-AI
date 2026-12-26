"""Optional, read-only integration checks for a locally supplied iSyntax WSI.

Set PATHADINAI_TEST_ISYNTAX to an authorised .isyntax file with scanner MPP.
No downloads, model inference, patient registration outside the temporary app,
or full-resolution slide sweeps. The small test window has no clinical meaning.
"""
import importlib.util
import io
import math
import os
from hashlib import sha256
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from PIL import Image, ImageChops


SOURCE = os.environ.get('PATHADINAI_TEST_ISYNTAX', '').strip().strip('"')
FRAME = 'isyntax_uncropped_level_zero'
EDGE = 512


def _window(overview, dimensions):
    """Choose one full, grid-aligned square near coloured tissue on the overview."""
    w, h = dimensions
    columns, rows = w // EDGE, h // EDGE
    if not columns or not rows:
        raise ValueError('The test slide must contain a complete 512 px field.')
    box = (0, 0, columns * EDGE * overview.width / w, rows * EDGE * overview.height / h)
    sample = overview.resize((columns, rows), Image.Resampling.BOX, box=box)
    r, g, b = sample.split()
    high = ImageChops.lighter(r, ImageChops.lighter(g, b))
    low = ImageChops.darker(r, ImageChops.darker(g, b))
    chroma = ImageChops.subtract(high, low)
    # Prefer chromatic regions over uniform black or white scanner margins.
    midtones = ImageChops.multiply(high, ImageChops.invert(high))
    scores = ImageChops.add(chroma, midtones, scale=2).tobytes()
    row, col = divmod(scores.index(max(scores)), columns)
    return [col * EDGE, row * EDGE, EDGE, EDGE]


@unittest.skipUnless(SOURCE, 'Set PATHADINAI_TEST_ISYNTAX to a local iSyntax WSI')
class ISyntaxPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from pathadinai.isyntax_reader import LocalDecoder

        cls.path = Path(SOURCE).expanduser().resolve()
        if not cls.path.is_file():
            raise unittest.SkipTest('The requested local iSyntax test slide is unavailable.')
        if cls.path.suffix.lower() != '.isyntax':
            raise ValueError('PATHADINAI_TEST_ISYNTAX must point to an .isyntax file.')
        cls.before = cls.path.stat()
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(patch.dict(os.environ, {'PATHADINAI_DATA': str(cls.root / 'private')}))
        decoder = LocalDecoder()
        cls.enterClassContext(patch('pathadinai.isyntax_reader._DECODER', decoder))
        cls.addClassCleanup(decoder.close)
        # TestClient dispatches in process. Any attempt to contact an external
        # HTTP provider through the installed adapters must fail the test.
        for transport in ('HTTPTransport.handle_request', 'AsyncHTTPTransport.handle_async_request'):
            guard = cls.enterClassContext(patch('httpx.' + transport, side_effect=AssertionError))
            cls.addClassCleanup(guard.assert_not_called)
        # Never reuse the application singleton or its slide registry.
        source = Path(__file__).resolve().parents[1] / 'pathadinai' / 'app.py'
        spec = importlib.util.spec_from_file_location('pathadinai._isyntax_test_app', source)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.client = cls.enterClassContext(TestClient(cls.module.app))
        cls.client.headers['x-pathadinai-token'] = cls.module.TOKEN
        opened = cls.client.post('/api/slides', json={'path': str(cls.path)})
        if opened.status_code != 200:
            raise AssertionError(f'Could not open iSyntax slide through the API ({opened.status_code}).')
        cls.info = opened.json()
        cls.sid = cls.info['id']
        cls.url = '/api/slides/' + cls.sid
        cls.slide = cls.module.get_slide(cls.sid)
        closer = getattr(cls.slide, 'close', None) or getattr(cls.slide.handle, 'close', None)
        if closer:
            cls.addClassCleanup(closer)
        cls.overview = cls.slide.overview(1024)
        cls.rect = _window(cls.overview, cls.slide.dimensions)

    @classmethod
    def tearDownClass(cls):
        after = cls.path.stat()
        if (after.st_size, after.st_mtime_ns) != (cls.before.st_size, cls.before.st_mtime_ns):
            raise AssertionError('The test slide changed during read-only checks.')

    def get(self, suffix):
        reply = self.client.get(self.url + suffix)
        self.assertEqual(reply.status_code, 200, suffix)
        return reply

    def assert_same_bytes(self, a, b):
        # Report only digests on a mismatch, never slide-derived image bytes.
        self.assertEqual(sha256(a).hexdigest(), sha256(b).hexdigest())

    def test_api_metadata_and_level_coordinates(self):
        from importlib.metadata import version
        from isyntax import ISyntax
        from pathadinai.fields import render
        from pathadinai.slide import rgb

        self.assertEqual(self.get('').json(), self.info)
        self.assertEqual(self.info['coordinate_frame'], FRAME)
        self.assertEqual(self.info['vendor'], 'Philips iSyntax')
        self.assertEqual(self.info['reader'], 'pyisyntax')
        self.assertEqual(self.info['reader_version'], version('pyisyntax'))
        self.assertEqual(self.info['mpp_source'], 'metadata')
        self.assertFalse(self.info['raster'] or self.info['pixel_only'])
        self.assertTrue(all(math.isfinite(v) and v > 0 for v in self.info['mpp']))
        # pyisyntax takes origins in the requested pyramid level. Pathadin's
        # reader accepts level-zero origins. Check the conversion against the file.
        x, y, w, h = self.rect
        with ISyntax.open(self.path, cache_size=384) as original:
            self.assertEqual(self.info['dimensions'], list(original.dimensions))
            self.assertEqual(self.info['mpp'], [original.mpp_x, original.mpp_y])
            self.assertEqual(self.info['levels'], len(original.level_dimensions))
            self.assertGreater(self.info['levels'], 1)
            for level in (0, 1):
                with self.subTest(level=level):
                    ds = original.level_downsamples[level]
                    expected = original.read_region(x // ds, y // ds, w // ds, h // ds, level)
                    actual = self.slide.handle.read_region((x, y), level, (w // ds, h // ds))
                    self.assert_same_bytes(rgb(actual).tobytes(), rgb(Image.fromarray(expected)).tobytes())
            # At a fractional level origin, retaining both fractional offsets
            # matters for links and detector coordinates in the resized field.
            ds = original.level_downsamples[1]
            sx, sy, sw, sh = x + 17, y + 31, 246, 170
            x0, y0 = sx // ds, sy // ds
            size = (sw // ds, sh // ds)
            crop = original.read_region(x0, y0, math.ceil((sx + sw) / ds) - x0,
                                        math.ceil((sy + sh) / ds) - y0, 1)
            box = (sx/ds - x0, sy/ds - y0, (sx+sw)/ds - x0, (sy+sh)/ds - y0)
            expected = rgb(Image.fromarray(crop)).resize(size, Image.Resampling.LANCZOS, box=box)
            actual = render(self.slide, [sx, sy, sw, sh], size)
            self.assert_same_bytes(actual.tobytes(), expected.tobytes())

    def test_deep_zoom_pyramid_and_edges(self):
        tree = ElementTree.fromstring(self.get('/slide.dzi').content)
        size = tree.find('{*}Size')
        w, h = self.slide.dimensions
        self.assertEqual((int(size.get('Width')), int(size.get('Height'))), (w, h))
        self.assertEqual(tree.get('Format'), 'jpeg')
        step, overlap = int(tree.get('TileSize')), int(tree.get('Overlap'))
        self.assertEqual((step, overlap), (254, 1))
        top = (max(w, h) - 1).bit_length()
        x, y = [v + EDGE // 2 for v in self.rect[:2]]
        for level, u, v in ((0, 0, 0), (top - 1, x // (2*step), y // (2*step)),
                            (top, x // step, y // step), (top, (w-1) // step, (h-1) // step)):
            with self.subTest(level=level, column=u, row=v):
                scale = 1 << (top - level)
                bounds = []
                for pos, length in ((u, w), (v, h)):
                    start = max(0, pos * step - overlap)
                    end = min(math.ceil(length / scale), (pos + 1) * step + overlap)
                    bounds.append((start, end - start))
                data = self.get(f'/slide_files/{level}/{u}_{v}.jpeg').content
                with Image.open(io.BytesIO(data)) as tile:
                    tile.load()
                    self.assertEqual(tile.format, 'JPEG')
                    self.assertEqual(tile.size, tuple(n for _, n in bounds))
                    if level == top:
                        from pathadinai.fields import render
                        rect = [bounds[0][0], bounds[1][0], *tile.size]
                        encoded = io.BytesIO()
                        render(self.slide, rect, tile.size).save(encoded, 'JPEG', quality=90)
                        self.assert_same_bytes(data, encoded.getvalue())
        for key in (f'{top}/-1_0', f'{top}/{math.ceil(w/step)}_0', f'{top+1}/0_0'):
            self.assertEqual(self.client.get(self.url + '/slide_files/' + key + '.jpeg').status_code, 404)

    def test_registration_rechecks_source_and_recovers_after_decoder_exit(self):
        from pathadinai import isyntax_reader

        # Mutate only the temporary registry, without writing to the WSI.
        with patch.dict(self.module.registry[self.sid], {'source_signature':[0,0]}):
            self.assertEqual(self.client.get(self.url).status_code,409)
            self.assertEqual(self.client.get(self.url + '/slide.dzi').status_code,409)
        decoder = isyntax_reader._DECODER
        x,y = self.rect[:2]
        before = self.slide.handle.read_region((x,y),0,(64,64))
        decoder.process.kill()
        decoder.process.wait(timeout=10)
        after = self.slide.handle.read_region((x,y),0,(64,64))
        self.assert_same_bytes(before.tobytes(),after.tobytes())
        self.assertEqual(self.get('').json(),self.info)

    def test_folder_preflight_registers_same_slide_without_provider_calls(self):
        payload = dict(entries=[dict(path=str(self.path),organ='')],
                       fields=dict(mode='relative',size=100,output_edge=256,detail=False,batch_size=1),
                       models=[dict(provider='openai',model='local-preflight')],
                       mask_mode='review',request_cap=1)
        with patch('pathadinai.tissue_mask.MAX_EDGE', 1024):
            created = self.client.post('/api/queues',json=payload)
            self.assertEqual(created.status_code,200)
            url = '/api/queues/'+created.json()['id']
            result = self.client.post(url+'/control',json=dict(action='preflight',request_cap=1))
            self.assertEqual(result.status_code,200)
            deadline = time.monotonic()+45
            while time.monotonic() < deadline:
                status = self.client.get(url).json()
                if status['status']=='attention' or status['entries'][0]['status']=='failed':
                    break
                time.sleep(.05)
            [entry] = status['entries']
            self.assertEqual(entry.get('slide_id'),self.sid)
            self.assertEqual(entry['status'],'needs_review')
            self.assertEqual(status['attempts'],0)
            self.assertGreater(entry['fields'],0)

    def test_thumbnail_and_tissue_mask(self):
        self.assertEqual(self.overview.mode, 'RGB')
        self.assertLessEqual(max(self.overview.size), 1024)
        self.assertTrue(any(hi > lo for lo, hi in self.overview.getextrema()))
        with patch('pathadinai.tissue_mask.MAX_EDGE', 1024):
            result = self.client.post(self.url + '/mask/generate', json={})
        self.assertEqual(result.status_code, 200)
        meta = result.json()
        self.assertEqual(meta['slide_dimensions'], self.info['dimensions'])
        self.assertEqual(meta['mask_dimensions'], list(self.overview.size))
        self.assertFalse(meta['reviewed'])
        self.assertGreater(meta['selected_fraction'], 0)
        with Image.open(io.BytesIO(self.get('/mask.png').content)) as mask:
            self.assertEqual(mask.mode, 'RGBA')
            self.assertEqual(mask.size, self.overview.size)
            self.assertIsNotNone(mask.getchannel('A').getbbox())

    def test_one_native_field_and_protocol_png(self):
        from pathadinai import fields, he_imaging, he_protocol
        from pathadinai.tissue_mask import TissueMask

        image, valid, level = self.slide.tile(self.rect, 'native', EDGE)
        self.assertEqual((valid, level), ([EDGE, EDGE], 0))
        self.assertTrue(any(hi > lo for lo, hi in image.getextrema()), 'No variation in the native test field.')
        field = dict(id='sample', rect=self.rect, content_pixels=[EDGE, EDGE])
        [(name, raw)] = fields.field_images(self.slide, field)
        self.assertEqual(name, 'sample')
        with Image.open(io.BytesIO(raw)) as crop:
            self.assert_same_bytes(crop.tobytes(), image.tobytes())
        # An in-memory test aperture selects exactly one grid square. The
        # application's generated mask remains unreviewed and unchanged.
        dimensions = self.slide.dimensions
        size = tuple(math.ceil(d * 4 / EDGE) for d in dimensions)
        aperture = Image.new('L', size)
        aperture.putpixel(tuple(int((c + EDGE/2) * m/d)
                                for c, m, d in zip(self.rect[:2], size, dimensions)), 255)
        mask = TissueMask(aperture, dict(slide_dimensions=list(dimensions), reviewed=True,
                                        mask_dimensions=list(size), revision='test-window'))
        protocol = he_protocol.templates()[1]
        protocol['image_plan']['grids']['detail'].update(native_px=[EDGE, EDGE], overlap_fraction=0)
        folder = self.root / 'bounded'
        manifest = he_imaging.prepare(self.slide, mask, protocol, folder, self.sid, ['detail_only'])
        for key in ('coordinate_frame', 'mpp', 'reader', 'reader_version', 'vendor', 'mpp_source'):
            self.assertEqual(manifest['slide'][key], self.info[key])
        self.assertEqual(len(manifest['fields']), 1)
        [batch] = manifest['views']['detail_only']['batches']
        [(fid, payload)] = he_imaging.verified_images(manifest, folder, batch)
        self.assertEqual(manifest['fields'][fid]['rect'], self.rect)
        self.assertEqual(manifest['fields'][fid]['physical_size_um'], [EDGE*m for m in self.slide.mpp])
        self.assert_same_bytes(payload, raw)

    def test_ihc_region_input_without_scoring(self):
        import numpy as np
        from pathadinai import fields, ihc, ihc_measure

        x, y = self.rect[:2]
        points = [[x + dx * EDGE/4, y + dy * EDGE/4] for dx, dy in ((1,1),(3,1),(3,3),(1,3))]
        regions = [dict(id='window', kind='tissue', points=points)]
        settings = ihc.Settings(scope='region', region_id='window', field_unit='px', field_size=EDGE)
        plan = ihc.plan(self.slide, settings, regions, None)
        field = next(f for f in plan['fields'] if f['core'] == self.rect)
        for actual, expected in zip(field['effective_mpp'], self.info['mpp'], strict=True):
            self.assertAlmostEqual(actual, expected)
        source = fields.render(self.slide, field['rect'], field['pixels'])
        gate = ihc.gate_for_field(field, self.slide.dimensions, regions, settings, None)
        self.assertEqual(source.size, gate.size)
        dx, dy = x - field['rect'][0], y - field['rect'][1]
        self.assertEqual(gate.getpixel((dx, dy)), 0)
        self.assertEqual(gate.getpixel((dx + EDGE//2, dy + EDGE//2)), 255)
        core = source.crop((dx, dy, dx + EDGE, dy + EDGE))
        self.assert_same_bytes(core.tobytes(), fields.render(self.slide, self.rect, core.size).tobytes())
        channel = ihc_measure.dab_channel(source)
        self.assertEqual(channel.shape, (source.height, source.width))
        self.assertTrue(np.isfinite(channel).all())

    def test_local_detector_preview_input_without_inference(self):
        from pathadinai import fields, local_jobs

        center = [v + EDGE // 2 for v in self.rect[:2]]
        request = local_jobs.RequestRun(slide_id=self.sid, model_id='input-check',
                                        scope='preview', center=center)
        spec = dict(edge=EDGE//2, mpp=2*max(self.slide.mpp))
        plan, mask = local_jobs._plan(self.module.DATA, request, self.slide, spec)
        [tile] = local_jobs._tiles(plan, mask)
        self.assertEqual(plan['slide_mpp'], self.info['mpp'])
        for key in ('coordinate_frame', 'reader', 'reader_version', 'vendor', 'mpp_source'):
            self.assertEqual(plan[key], self.info[key])
        self.assertEqual(list(tile[1:]), plan['bounds'])
        expected = fields.render(self.slide, plan['bounds'], [spec['edge']] * 2)

        class InputReady(Exception):
            pass

        class Capture:
            def predict(self, image):
                raise InputReady(image)

        with self.assertRaises(InputReady) as caught:
            local_jobs._infer(self.slide, Capture(), spec, plan, mask, tile)
        image = caught.exception.args[0]
        self.assertEqual(image.mode, 'RGB')
        self.assertEqual(image.size, expected.size)
        self.assert_same_bytes(image.tobytes(), expected.tobytes())
