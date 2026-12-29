"""QuPath import must preserve exclusions and ask before adding a valid subset."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QLabel, QMainWindow,
                               QPlainTextEdit, QPushButton)

import annotations as ann
import workspace as ws


BOX = [[0,0],[12,0],[12,12],[0,12],[0,0]]
HOLE = [[1,1],[4,1],[4,4],[1,4],[1,1]]
# The tip of this notch lies half a pixel above the opposite edge.
TOUCH = [[0,0],[12,0],[12,12],[10,12],[6.5,.5],[3.5,12],[0,12],[0,0]]
# Both sides of a one-pixel notch round to x=4.
PINCH = [[0,0],[12,0],[12,12],[4.5,12],[4.5,3],[3.5,3],[3.5,12],[0,12],[0,0]]


def feature(rings, name='Field', kind='Polygon', **props):
    return dict(type='Feature', properties=dict(name=name,**props),
                geometry=dict(type=kind,coordinates=rings))


class QuPathImport(unittest.TestCase):
    def setUp(self):
        self.card = dict(stamp='local',info=dict(dimensions=[64,64],coordinate_frame='pixels'),regions=[])
        self.issues = []

    def preview(self, root):
        return ann.read_geojson(json.dumps(root).encode(), self.card, issues=self.issues)

    def test_rounding_failures_do_not_discard_neighbors(self):
        root = dict(type='FeatureCollection',features=[
            feature([BOX,HOLE], 'First', classification=dict(name='Tissue',color=[12,15,37])),
            feature([TOUCH],'Tip'), feature([PINCH],'Narrow'), feature([BOX],'Last')])
        regions = self.preview(root)
        self.assertEqual([r['name'] for r in regions], ['First','Last'])
        self.assertEqual(regions[0]['label'],'Tissue')
        self.assertEqual(regions[0]['color'],'#0c0f25')
        self.assertEqual(regions[0]['holes'],[HOLE[:-1]])
        self.assertEqual(self.issues,[ann.ImportIssue(2,None,'Tip',ann.INTERSECTION,True),
                                      ann.ImportIssue(3,None,'Narrow',ann.INTERSECTION,True)])
        self.assertEqual(self.card['regions'],[])
        with self.assertRaises(ValueError):
            ann.read_geojson(json.dumps(root),self.card)

    def test_bad_exclusion_skips_only_its_multipolygon_member(self):
        collapsed = [[2,2],[2.1,2],[2.1,3],[2,2]]
        outside = [[13,1],[14,1],[14,3],[13,1]]
        touching = [[.2,3],[1,2],[1,4],[.2,3]]
        groups = [[BOX,HOLE],[BOX,collapsed],[BOX,outside],[BOX,touching],[BOX]]
        regions = self.preview(feature(groups,'Group','MultiPolygon',color=-65536))
        self.assertEqual([r['holes'] for r in regions],[[HOLE[:-1]],[]])
        self.assertEqual([i.part for i in self.issues],[2,3,4])
        self.assertEqual([i.reason for i in self.issues],
                         [ann.COLLAPSED,ann.MISPLACED_HOLE,ann.INTERSECTION])
        self.assertEqual([i.rounded for i in self.issues],[True,False,True])
        self.assertTrue(all(r['color']=='#ff0000' for r in regions))
        self.assertNotEqual(regions[0]['id'],regions[1]['id'])

    def test_invalid_source_cannot_be_hidden_by_rounding(self):
        crossed = [[0,0],[.2,.2],[.2,.1],[.1,.2],*BOX[1:]]
        self.assertEqual(self.preview(feature([crossed])),[])
        self.assertEqual(self.issues[0].reason,ann.INTERSECTION)
        self.assertFalse(self.issues[0].rounded)

    def test_fractional_vertices_are_rounded_and_adjacent_duplicates_removed(self):
        ring = [[.5,.5],[.6,.5],[.9,.5],[12.1,.2],[12.2,12.1],[.2,11.9],[.5,.5]]
        regions = self.preview(dict(type='Polygon',coordinates=[ring]))
        self.assertEqual(self.issues,[])
        self.assertEqual(regions[0]['polygon'], [[0,0],[1,0],[12,0],[12,12],[0,12]])
        ann.validate_geometry(regions[0],[64,64])

    def test_bad_coordinates_unsupported_and_malformed_items(self):
        bad = [None,dict(type='Point',coordinates=[2,2]),feature(None),feature([None]),
               feature([BOX],classification=['invalid'])]
        for value in (True, None, -.1, 64.1, float('inf'), float('nan'), 10**400):
            bad.append(feature([[[value,1],*BOX[1:]]]))
        regions = self.preview([*bad,feature([BOX])])
        self.assertEqual(len(regions),1)
        self.assertEqual(len(self.issues),len(bad))
        self.assertIn('Polygon',self.issues[1].reason)
        self.assertIn('coordinate',self.issues[-1].reason)

    def test_mismatch_and_document_errors_are_fatal_even_after_partial_success(self):
        for metadata in (dict(signature='other'),dict(dimensions=[65,64]),dict(coordinate_frame='other')):
            with self.subTest(metadata=metadata), self.assertRaisesRegex(ValueError,'slide has changed'):
                self.preview([feature([BOX]),feature([PINCH]),feature([BOX],pathadin=metadata)])
            self.assertEqual(self.issues,[])
        for data in (b'{',b'null',b'[]',b'{"type":"FeatureCollection","features":{}}'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                ann.read_geojson(data,self.card,issues=self.issues)

    def test_limits_apply_to_skipped_polygons_too(self):
        regions = self.preview([feature([BOX]+[HOLE]*129), feature([[[x%64,0] for x in range(8194)]]),
                                feature([BOX])])
        self.assertEqual(len(regions),1)
        self.assertTrue(all('8192' in issue.reason for issue in self.issues))
        for data in (b' '*((16<<20)+1), json.dumps(feature([[]]*5001,kind='MultiPolygon')),
                     json.dumps([feature([BOX]),feature([[[1,2]]*100002])])):
            with self.assertRaisesRegex(ValueError,'limits exceeded'):
                ann.read_geojson(data,self.card,issues=self.issues)
        self.assertEqual(len(self.issues),2)


class QuPathDialog(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, QT_QPA_PLATFORM='offscreen',
                                     PATHADIN_WORKSPACE_HOME=str(home/'profile'),
                                     PATHADINAI_DATA=str(home/'data')))
        self.app = QApplication.instance() or QApplication([])
        path = home/'slide.png'
        Image.new('RGB',(64,64),'white').save(path)
        win = self.win = QMainWindow()
        win.t = lambda text: text
        win.warn = self.fail
        win.region = None
        win.card, win.slide = ws.register(path)
        self.addCleanup(ws.release,win.slide)
        self.addCleanup(win.close)
        self.editor = ann.Editor(win)
        self.addCleanup(self.editor.canvas.set_slide,None)
        self.addCleanup(self.editor.close)
        self.file = home/'regions.geojson'
        self.enterContext(patch.object(QFileDialog,'getOpenFileName',return_value=(str(self.file),'')))

    def review(self, features, action):
        self.file.write_bytes(ws.encode(features))
        def choose(dialog):
            self.summary = dialog.findChild(QLabel,'title').text()
            self.details = dialog.findChild(QPlainTextEdit).toPlainText()
            buttons = {b.text():b for b in dialog.findChildren(QPushButton)}
            self.assertTrue(buttons['Close' if action=='Close' else 'Cancel'].isDefault())
            self.assertEqual('Import' in buttons,action!='Close')
            self.assertEqual(self.win.card['regions'],[])
            buttons[action].click()
            return dialog.result()
        with patch.object(QDialog,'exec',new=choose):
            self.editor.load_file()

    def test_cancel_then_confirm_and_round_trip(self):
        features = [feature([[BOX],[PINCH]],'Mixed','MultiPolygon'),feature([BOX,HOLE])]
        self.review(features,'Cancel')
        self.assertIn('Ready to import  2',self.summary)
        self.assertIn('Skipped  1',self.summary)
        self.assertIn('Feature 1  ·  Part 2  ·  Mixed',self.details)
        self.assertIn('After rounding to whole pixels',self.details)
        self.assertIn(ann.INTERSECTION,self.details)
        self.assertIsNone(self.editor.saved)
        self.review(features,'Import')
        card = self.win.card
        self.assertEqual(len(card['regions']),2)
        self.assertEqual(self.editor.saved,card['regions'][0]['id'])
        ws.validate(dict(ws.empty(),slides=[card]))
        self.assertEqual(ann.read_geojson(ann.geojson(card),card)[1]['holes'],[HOLE[:-1]])

    def test_all_invalid_has_no_import_action(self):
        self.review([feature([TOUCH])],'Close')
        self.assertIn('Ready to import  0',self.summary)
        self.assertIn('Skipped  1',self.summary)
        self.assertEqual(self.win.card['regions'],[])
        self.assertIsNone(self.editor.saved)

    def test_slide_change_before_confirmation_prevents_append(self):
        warnings = []
        self.win.warn = warnings.append
        existing = ws.add_region(self.win.card,[0,0,10,10],'Existing')
        self.file.write_bytes(ws.encode([feature([BOX]),feature([PINCH])]))
        with patch.object(ann,'confirm_import',return_value=True), \
                patch.object(ws,'check_source',side_effect=ValueError('Changed')):
            self.editor.load_file()
        self.assertEqual(warnings,['Changed'])
        self.assertEqual(self.win.card['regions'],[existing])
        self.assertIsNone(self.editor.saved)

    def test_localized_report(self):
        for lang in ('en','et','ru','ka','de','fr','es','it'):
            self.win.lang = lang
            t = ann.translator(self.win,ann.TEXT)
            for key in ('Ready to import','Skipped','Feature','Part','After rounding to whole pixels',
                        ann.COLLAPSED,ann.MISPLACED_HOLE,ann.INTERSECTION,ann.IMPORT_LIMIT,ann.INVALID_FILE):
                if lang!='en':
                    self.assertNotEqual(t(key),key)
