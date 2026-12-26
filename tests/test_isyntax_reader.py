"""Reader edge cases independent of proprietary files and native libraries."""
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from pathadinai import isyntax_reader as reader, isyntax_worker as worker
from pathadinai.slide import Slide


class ISyntaxReaderTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root/'mixed.iSyNtAx'
        self.path.write_bytes(b'<DataObject ObjectType="DPUfsImport">Test</DataObject>')
        self.status = self.enterContext(patch.object(reader, 'reader_status',
            return_value=dict(available=True, version='test')))
        self.meta = dict(dimensions=[(11,9),(5,4),(2,2)], downsamples=[1,2,4], mpp=[.25,.25])
        self.decode = self.enterContext(patch.object(reader._DECODER, 'request', side_effect=self.read))

    def read(self, path, stamp, region=None):
        self.assertEqual(self.path, path)
        self.assertEqual(stamp, reader.signature(path))
        if region is None:
            return self.meta
        level,x,y,w,h = region
        dims = self.meta['dimensions'][level]
        self.assertTrue(0 <= x < x+w <= dims[0] and 0 <= y < y+h <= dims[1])
        self.assertLessEqual(w*h, worker.MAX_CHUNK)
        shade = 25 + level*50
        return Image.new('RGBA',(w,h),(shade,shade,shade,255)).tobytes()

    def test_isyntax_independent_of_openslide_and_optional_reader(self):
        with patch('pathadinai.slide.openslide',None):
            slide = Slide('"' + str(self.path) + '"')
        self.assertEqual(slide.info()['reader'], 'pyisyntax')
        self.status.return_value = dict(available=False)
        with self.assertRaisesRegex(ValueError, 'UPDATE DEPENDENCIES'):
            Slide(self.path)
        ordinary = self.root/'ordinary.png'
        Image.new('RGB',(16,12)).save(ordinary)
        self.assertEqual(Slide(ordinary).dimensions, (16,12))

    def test_bad_header_never_reaches_native_code(self):
        self.path.write_bytes(b'Not a slide')
        with self.assertRaisesRegex(ValueError, 'header'):
            Slide(self.path)
        self.decode.assert_not_called()

    def test_launcher_uses_only_registered_id_in_browser_url(self):
        from launch import startup_page
        from fastapi import HTTPException
        self.assertEqual(startup_page(),'/protocols')
        self.assertEqual(startup_page(viewer=True),'/')
        with patch('pathadinai.app.open_slide',return_value={'id':'e'*32}) as register:
            self.assertEqual(startup_page(self.path),'/?slide='+'e'*32)
            self.assertEqual(register.call_args.args[0].path,str(self.path))
            register.side_effect=HTTPException(400,'private file name')
            with patch('builtins.print') as report:
                self.assertEqual(startup_page(self.path),'/?open_failed=1')
                self.assertNotIn('private file name',str(report.call_args))

    def test_replaced_or_unavailable_file_rejected(self):
        slide = Slide(self.path)
        self.path.write_bytes(b'Changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            slide.overview()
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            slide.handle.read_region((0,0),0,(2,2))
        self.assertEqual(self.decode.call_count,1)

    def test_registration_rejects_replacement_during_open(self):
        from pathadinai.app import OpenInput, open_slide
        from fastapi import HTTPException
        slide = Slide(self.path)
        self.path.write_bytes(b'changed during registration')
        with patch('pathadinai.app.Slide', return_value=slide):
            with self.assertRaises(HTTPException) as err:
                open_slide(OpenInput(path=str(self.path)))
        self.assertEqual(err.exception.status_code,409)

    def test_missing_mpp_allows_display_and_requires_calibration_for_physical_scale(self):
        self.meta['mpp'] = [None, .5]
        slide = Slide(self.path)
        self.assertEqual(slide.info()['mpp_source'],'missing')
        self.assertEqual(slide.overview().size,(11,9))
        with self.assertRaisesRegex(ValueError,'Missing MPP'):
            slide.tile([0,0,8,8],.5)
        slide = Slide(self.path,(.25,.5))
        self.assertEqual(slide.info()['mpp_source'],'manual override')
        self.assertEqual(slide.level_for_mpp(1.),1)
        self.assertEqual(slide.tile([0,0,8,8],1.)[1:],([2,4],1))

    def test_fractional_last_cells_are_read_from_finer_level(self):
        slide = Slide(self.path)
        image = slide.handle.render((0,0,12,12),(3,3))
        self.assertEqual(image.getpixel((1,1)),(125,)*3)
        for pos in ((2,0),(0,2),(2,2)):
            self.assertEqual(image.getpixel(pos),(25,)*3)
        # Rounding 7 / 4 to two pixels must preserve the requested level.
        image,valid,level = slide.tile((0,0,7,7),1.,edge=4)
        self.assertEqual((valid,level),([2,2],2))
        self.assertEqual(image.getpixel((1,1)),(125,)*3)
        self.assertEqual(image.getpixel((3,3)),(255,)*3)

    def test_boundary_padding_is_white_and_outside_reads_are_transparent(self):
        handle = Slide(self.path).handle
        pixels = handle.read_region((-2,-1),0,(5,3))
        self.assertEqual(pixels.getchannel('A').getbbox(),(2,1,5,3))
        self.assertEqual(handle.render((-2,-1,5,3),(5,3)).getpixel((0,0)),(255,)*3)
        self.assertIsNone(handle.read_region((20,30),1,(5,5)).getbbox())
        with self.assertRaisesRegex(ValueError,'level'):
            handle.read_region((0,0),-1,(1,1))
        with self.assertRaisesRegex(ValueError,'size'):
            handle.render((0,0,10,9),(10000,10000))

    def test_bounded_reads_reassemble_without_gaps(self):
        self.meta.update(dimensions=[(2071,1040)],downsamples=[1])
        handle = Slide(self.path).handle
        image = handle.read_region((0,0),0,handle.dimensions)
        self.assertEqual(image.getextrema(),((25,25),)*3+((255,255),))
        self.assertEqual(self.decode.call_count,5)

    def test_split_overview_when_source_exceeds_budget(self):
        self.meta.update(dimensions=[(11,9)],downsamples=[1])
        with patch.object(reader,'MAX_PIXELS',32):
            image = Slide(self.path).overview(4)
        self.assertEqual(image.size,(4,3))
        self.assertEqual(image.getextrema(),((25,25),)*3)

    def test_worker_geometry_and_metadata_allowlist(self):
        obj = SimpleNamespace(level_count=2,level_dimensions=[(50,61),(25,30)],
            level_downsamples=[1,2],mpp_x=None,mpp_y=float('nan'),barcode='private',offset_x=20)
        info = worker.metadata(obj)
        self.assertEqual(set(info),{'dimensions','downsamples','mpp'})
        self.assertEqual(info['mpp'],[None,None])
        obj.level_dimensions[1]=(10,25)
        with self.assertRaisesRegex(ValueError,'geometry'):
            worker.metadata(obj)

    def test_worker_bounds_and_return_layout(self):
        native = Mock()
        native.read_region.return_value = np.zeros((3,4,4),dtype=np.uint8)
        pool = worker.Readers()
        with patch.object(pool,'get',return_value=(native,self.meta)):
            for region in ([0,-1,0,1,1],[0,9,0,3,1],[1,0,4,1,1],[3,0,0,1,1]):
                with self.assertRaises(ValueError):
                    pool.execute(dict(region=region))
            native.read_region.assert_not_called()
            self.assertEqual(len(pool.execute(dict(region=[1,0,0,4,3]))[1]),48)
            with self.assertRaisesRegex(ValueError,'pixel layout'):
                pool.execute(dict(region=[1,0,0,3,4]))

    def test_worker_crash_redacts_details_and_restarts(self):
        local = reader.LocalDecoder()
        self.addCleanup(local.close)
        processes=[]
        for payload in (b'private native error\n',b'{}\nAB',b'{}\nABCD'):
            processes.append(Mock(stdin=io.BytesIO(),stdout=io.BytesIO(payload)))
        with patch.dict(reader.os.environ,{'OPENAI_API_KEY':'excluded'}), \
                patch.object(reader.subprocess,'Popen',side_effect=processes) as start:
            for _ in range(2):
                with self.assertRaises(ValueError) as err:
                    local.request(self.path,[0,0],[0,0,0,1,1])
                self.assertEqual(str(err.exception),reader.DECODE)
                self.assertIsNone(local.process)
            self.assertEqual(local.request(self.path,[0,0],[0,0,0,1,1]),b'ABCD')
            self.assertEqual(start.call_count,3)
            self.assertNotIn('OPENAI_API_KEY',start.call_args.kwargs['env'])
