"""Masks retain the exact stored PNG even across encoder changes."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from pathadinai import he_imaging, ihc_api, tissue_mask
from pathadinai.slide import Slide


def uncompressed(image):
    output = BytesIO()
    image.save(output, 'PNG', compress_level=0)
    return output.getvalue()


class MaskBytesTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = tissue_mask.MaskStore(self.root/'masks')
        self.sid = 'f'*32
        image = self.root/'image.png'
        Image.new('RGB',(64,64),'pink').save(image)
        self.slide = Slide(image,(1.,1.))
        self.profile = {'image_plan': {'grids': {'detail': {'native_px': [64,64]}},
                                       'views': {'single': {'grids': ['detail']}}},
                        'inference': {}}
        with patch.object(tissue_mask, 'encode', uncompressed):
            self.mask = self.store.save(self.sid, Image.new('L',(32,32),255),
                                        self.slide.dimensions, reviewed=True)
        self.file = self.store.folder(self.sid)/(self.mask.metadata['revision']+'.png')
        self.saved = self.file.read_bytes()
        self.assertNotEqual(tissue_mask.encode(self.mask.image), self.saved)

    def test_exact_bytes_on_save_reload_he_and_ihc(self):
        loaded = self.store.load(self.sid)
        with patch.object(tissue_mask, 'encode', side_effect=AssertionError), \
                patch.object(he_imaging, 'encode', side_effect=AssertionError):
            for mask in [self.mask, loaded]:
                metadata = mask.snapshot(self.root)
                self.assertEqual((self.root/'tissue-mask.png').read_bytes(), self.saved)
                frozen = ihc_api._read_tissue(self.root, {'tissue_mask': metadata, 'slide': self.slide.info()})
                self.assertEqual(frozen.tobytes(), mask.image.tobytes())
            manifest = he_imaging.prepare(self.slide, loaded, self.profile, self.root/'he', self.sid)
        self.assertEqual((self.root/'he/tissue-mask.png').read_bytes(), self.saved)
        self.assertEqual(manifest['mask']['sha256'], sha256(self.saved).hexdigest())

    def test_edited_pixels_and_modified_digest_are_rejected_before_freezing(self):
        for change in ['image', 'digest']:
            with self.subTest(change=change):
                mask = self.store.load(self.sid)
                if change == 'image':
                    mask.image.putpixel((0,0), 0)
                else:
                    mask.metadata['sha256'] = '0'*64
                with self.assertRaises(ValueError):
                    mask.snapshot(self.root)
                with self.assertRaises(ValueError):
                    he_imaging.plan_geometry(self.slide, mask, self.profile, self.sid)
                self.assertFalse((self.root/'tissue-mask.png').exists())

    def test_replacing_saved_file_with_same_pixels_still_fails_integrity_check(self):
        self.file.write_bytes(tissue_mask.encode(self.mask.image))
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.store.load(self.sid)
