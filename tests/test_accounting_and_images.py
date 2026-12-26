import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pathadinai import queue
from pathadinai.slide import Slide
from pathadinai.study_stats import evaluate


class StudyCostTests(unittest.TestCase):
    def row(self, provider, usage):
        study = dict(
            reference_locked=True,
            fields=[dict(id='f', patient_id='p', case_id='c', marker='test', stratum='')],
            reference={'f': {'summary': {'status': 'unable_to_assess'}}},
            experiment=dict(repeats=1, models=[dict(provider=provider, model='test',
                                                    input_price=2, output_price=10)]),
            calls={'c': dict(field_id='f', model_index=0, repeat=1, status='complete',
                             attempts=1, usage=usage)})
        return evaluate(study)['rows'][0]

    def test_gemini_output_includes_thinking_once(self):
        row = self.row('gemini', dict(promptTokenCount=1000, candidatesTokenCount=200,
                                      thoughtsTokenCount=4000, totalTokenCount=5200))
        self.assertEqual(row['output_tokens'], 4200)
        self.assertAlmostEqual(row['estimated_cost_usd'], 0.044)

    def test_ordinary_and_missing_usage(self):
        ordinary = self.row('gemini', dict(promptTokenCount=1000, candidatesTokenCount=200))
        self.assertAlmostEqual(ordinary['estimated_cost_usd'], 0.004)
        other = self.row('openai', dict(input_tokens=1000, output_tokens=200,
                                        output_tokens_details={'reasoning_tokens': 100}))
        self.assertAlmostEqual(other['estimated_cost_usd'], 0.004)
        self.assertIsNone(self.row('gemini', {})['estimated_cost_usd'])


class QueueErrorTests(unittest.TestCase):
    def test_only_status_codes_signal_account_errors(self):
        for code in ('401', '403', '429'):
            self.assertFalse(queue._account_or_limit_error(f'Unreadable tile t0000{code}.png'))
            self.assertFalse(queue._account_or_limit_error(f'Invalid image {code}.png'))
            self.assertTrue(queue._account_or_limit_error(f'openai: HTTP {code}: rejected'))
        self.assertFalse(queue._account_or_limit_error('HTTP 4290'))
        self.assertTrue(queue._account_or_limit_error('gemini: HTTP 429 after 4 attempts'))
        self.assertTrue(queue._account_or_limit_error('Queue request cap reached'))
        self.assertTrue(queue._account_or_limit_error('openai: HTTP 400: insufficient_quota'))
        self.assertTrue(queue._account_or_limit_error('API key is not configured for gemini'))


class GrayscaleTests(unittest.TestCase):
    def test_16_bit_png_preserves_full_range_and_exact_transparency(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'gradient.png'
            pixels = [0, 257, 16384, 16385, 32768, 65535]
            image = Image.new('I;16', (len(pixels), 1))
            for x, value in enumerate(pixels):
                image.putpixel((x, 0), value)
            for key, gray in [(None, 64), (16384, 255)]:
                image.save(path, transparency=key)
                slide = Slide(path)
                expected = [(v,) * 3 for v in [0, 1, gray, 64, 128, 255]]
                self.assertEqual(slide.image.mode, 'RGB')
                self.assertEqual(slide.image.info, {})
                tile = slide.deepzoom_tile(3, 0, 0)
                self.assertEqual([tile.getpixel((x, 0)) for x in range(len(pixels))], expected)
