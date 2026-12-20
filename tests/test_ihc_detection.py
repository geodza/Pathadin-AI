"""Negative-nucleus detection must not depend on the strength of brown nuclei."""
import math
import unittest

import numpy as np
from PIL import Image
from skimage.color import hed2rgb

from pathadinai import ihc


def mixed_nuclei(dab_strength=2.5, double_stained=False):
    stains = np.zeros((256, 384, 3), dtype=float)
    yy, xx = np.ogrid[:256, :384]
    centers = []
    for y in (40, 96, 160, 216):
        for col, x in enumerate((48, 128, 224, 336)):
            nucleus = (xx-x)**2+(yy-y)**2 <= 7**2
            stains[nucleus, 0] = .18 if col < 3 or double_stained else .02
            stains[nucleus, 2] = 0 if col < 3 else dab_strength
            centers.append((x, y, col == 3))
    image = Image.fromarray(np.clip(hed2rgb(stains/math.log(1e6))*255, 0, 255).astype('uint8'))
    return image, centers


def count(image, **settings):
    field = {'rect': [0, 0, *image.size], 'core': [0, 0, *image.size],
             'pixels': list(image.size), 'effective_mpp': [.5, .5]}
    return ihc.quantify(image, field, Image.new('L', image.size, 255), ihc.Settings(**settings))


class NegativeDetectionTests(unittest.TestCase):
    def test_pale_negative_nuclei_survive_strong_dab(self):
        image, centers = mixed_nuclei()
        result, labels, _, _ = count(image)
        summary = ihc.aggregate(result['cells'], 'nuclear')
        self.assertEqual(summary['class_counts'], [12, 0, 0, 4])
        self.assertEqual(summary['pooled_positive_percent'], 25)
        for x, y, positive in centers:
            cell = next(c for c in result['cells'] if c['id'] == labels[y, x])
            self.assertEqual(cell['intensity'] > 0, positive)

    def test_brown_strength_does_not_remove_blue_nuclei(self):
        for strength in (.3, .8, 2.5):
            with self.subTest(strength=strength):
                image, _ = mixed_nuclei(strength)
                result, _, _, _ = count(image)
                self.assertEqual(len(result['cells']), 16)
                self.assertEqual(ihc.aggregate(result['cells'], 'nuclear')['class_counts'][0], 12)

    def test_dual_stained_nucleus_is_counted_once(self):
        image, _ = mixed_nuclei(double_stained=True)
        result, _, _, _ = count(image)
        self.assertEqual(len(result['cells']), 16)
        self.assertEqual(ihc.aggregate(result['cells'], 'nuclear')['class_counts'], [12, 0, 0, 4])

    def test_dab_does_not_seed_nuclei_for_non_nuclear_profiles(self):
        image, centers = mixed_nuclei()
        for profile in ('membrane', 'cytoplasmic'):
            with self.subTest(profile=profile):
                result, labels, _, _ = count(image, profile=profile)
                self.assertEqual(len(result['cells']), 12)
                for x, y, positive in centers:
                    self.assertEqual(labels[y, x] > 0, not positive)

    def test_blank_and_low_noise_do_not_invent_nuclei(self):
        pixels = np.random.default_rng(7).integers(250, 256, (256, 384, 3), dtype=np.uint8)
        for image in (Image.new('RGB', (384, 256), 'white'), Image.fromarray(pixels)):
            result, _, _, _ = count(image)
            self.assertEqual(result['cells'], [])

    def test_fixed_threshold_does_not_ignore_negative_nuclei(self):
        image, _ = mixed_nuclei()
        result, _, _, _ = count(image, threshold_mode='fixed')
        self.assertEqual(ihc.aggregate(result['cells'], 'nuclear')['class_counts'], [12, 0, 0, 4])

    def test_display_layers_show_negative_nuclei_without_changing_counts(self):
        image, centers = mixed_nuclei()
        result, labels, _, stain = count(image)
        rows = result['cells']
        before = ihc.aggregate(rows, 'nuclear')
        negative = np.asarray(ihc.overlay(labels, rows, layer='negative'))
        combined = np.asarray(ihc.overlay(labels, rows, stain))
        stain_only = np.asarray(ihc.overlay(labels, rows, stain, layer='stain'))
        for x, y, positive in centers:
            self.assertEqual(negative[y, x, 3] > 0, not positive)
            self.assertGreater(combined[y, x, 3], 0)
            self.assertEqual(stain_only[y, x, 3] > 0, positive)
        self.assertTrue(np.any(combined[..., 3] == 235), 'All-nucleus contours should be clearly visible')
        self.assertEqual(ihc.aggregate(rows, 'nuclear'), before)
        cid = int(labels[40, 48])
        next(c for c in rows if c['id'] == cid)['excluded'] = True
        reviewed = np.asarray(ihc.overlay(labels, rows, layer='negative'))
        self.assertEqual(reviewed[40, 48, 3], 0)

    def test_positivity_thresholds_do_not_change_nucleus_detection(self):
        image, _ = mixed_nuclei()
        first, labels, _, _ = count(image)
        second, other, _, _ = count(image, dab_thresholds=(.4, .8, 1.5))
        np.testing.assert_array_equal(labels, other)
        self.assertEqual(first['detection'], second['detection'])


if __name__ == '__main__':unittest.main()
