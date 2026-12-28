"""Independent test fixtures for the Cells by structure analysis."""
import csv
import io
import math
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow

import compartments as cp
import review
import workspace as ws


def rows(content):
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))


class Structures(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PATHADIN_WORKSPACE_HOME=str(self.home/"private"),
                                      PATHADINAI_DATA=str(self.home/"scratch"), QT_QPA_PLATFORM="offscreen"))
        field = self.home/"fixture.png"
        Image.new("RGB", (240,160), "white").save(field)
        self.card, self.slide = ws.register(field, [.25,2])
        self.addCleanup(ws.release, self.slide)
        self.region = self.add([20,20,180,120],"Source")
        self.a = self.add([10,20,100,100],"A")
        self.a.update(polygon=[[10,20],[110,20],[110,120],[10,120]],
                      holes=[[[30,30],[50,30],[50,50],[30,50]]])
        self.b = self.add([90,20,70,100],"B")
        self.source = self.record([[25,25],[45,45],[55,55],[90,30],[110,30],[145,60],[170,100]],
                                  ["one","one","two","one","one","one","two"])
        self.doc = ws.empty()
        self.doc["slides"].append(self.card)
        self.doc["results"].append(self.source)
        self.assertIs(ws.validate(self.doc), self.doc)

    def add(self, rect, name):
        return ws.add_region(self.card, rect, name)

    def record(self, points, labels):
        return dict(id=ws.uid(),time=ws.now(),method="observation", engine="review/1",
                    **ws.snapshot(self.card,self.region), metrics={"Reviewed count":len(points)}, points=points,
                    details=dict(labels=labels, point_count=len(points), value=str(len(points)), feature="Reviewed count"))

    def compute(self, parents=None):
        return cp.compute(self.card,self.source,[self.a,self.b] if parents is None else parents)

    def test_exact_clipping_holes_overlap_and_anisotropic_scale(self):
        report=self.compute()
        self.assertEqual(report["owners"], [1,0,1,-1,2,2,0])
        self.assertEqual([report[k] for k in ("assigned","ambiguous","unassigned")],[4,1,2])
        a,b=report["rows"]
        self.assertEqual(a["counts"], {"one":1,"two":1})
        self.assertEqual(b["counts"], {"one":2})
        self.assertEqual(a["area"],4800)
        self.assertEqual(a["covered_area"],4300)
        self.assertEqual(a["exclusive_area"],3300)
        self.assertAlmostEqual(a["equivalent_diameter"], math.sqrt(19200/math.pi))
        self.assertAlmostEqual(a["density"], 2_000_000/3300)
        self.assertEqual(b["exclusive_area"],2500)
        self.assertTrue(a["overlap"] and b["overlap"] and a["partial"])
        self.assertFalse(b["partial"])
        self.assertEqual(self.compute([self.a])["rows"][0]["count"],3)

    def test_three_way_overlap_counts_once(self):
        c=self.add([90,25,15,20],"C")
        r=self.compute([self.a,self.b,c])
        self.assertEqual(r["ambiguous"],1)
        self.assertEqual(r["rows"][2]["count"],0)
        self.assertEqual(r["rows"][2]["exclusive_area"],0)
        self.assertIsNone(r["rows"][2]["density"])
        self.assertEqual(r["rows"][1]["exclusive_area"],2500)

    def test_source_exclusion_and_partial_without_mpp(self):
        self.card["info"]["mpp"] = [None,None]
        self.region.update(polygon=[[20,20],[200,20],[200,140],[20,140]],
                           holes=[[[130,70],[150,70],[150,90],[130,90]]])
        self.source=self.record([[151,73]],["one"])
        r=self.compute([self.b])
        self.assertEqual(r["units"],"px")
        self.assertEqual(r["rows"][0]["covered_area"],6600)
        self.assertTrue(r["rows"][0]["partial"])
        self.assertAlmostEqual(r["rows"][0]["density"],1/6600)
        self.source["points"][0]=[132,72]
        with self.assertRaises(ValueError):
            self.compute()

    def test_triangle_clipped_to_field(self):
        s=self.add([0,20,100,100],"Triangle")
        s.update(polygon=[[0,20],[100,20],[0,120]])
        r=self.compute([s])["rows"][0]
        self.assertEqual(r["area"],2500)
        self.assertEqual(r["covered_area"],1600)

    def test_tubule_revisions_keep_partial_flag(self):
        self.b.update(label="Tubule",tubule=dict(partial=True,channel="outer",threshold=50))
        newer=self.add([90,20,58,86],"Revision")
        newer.update(revision_of=self.b["id"],label="Tubule")
        r=self.compute([newer])["rows"][0]
        self.assertTrue(r["partial"])
        self.assertEqual(r["structure"]["tubule"]["channel"],"outer")
        row=rows(cp.summary_csv(self.source,self.compute([newer])))[0]
        self.assertEqual(row["outline_threshold_percent"],"50")
        self.assertEqual(row["revision_of"],self.b["id"])

    def test_csv_counts_fractions_scope_and_formula_protection(self):
        self.a["name"]="=TEST()"
        self.source["details"]["labels"][0]="+cell"
        report=self.compute()
        table=rows(cp.summary_csv(self.source,report))
        self.assertEqual(len(table),6)
        self.assertEqual(table[0]["structure_name"],"'=TEST()")
        self.assertEqual(table[0]["cell_class"],"'+cell")
        self.assertEqual(float(table[0]["class_fraction"]),.5)
        self.assertAlmostEqual(float(table[0]["class_density"]),1_000_000/3300)
        self.assertEqual(table[0]["density_units"],"cells/mm²")
        self.assertEqual(table[0]["source_result"],self.source["id"])
        points=rows(cp.points_csv(self.source,report))
        self.assertEqual(len(points),7)
        self.assertEqual(points[3]["assignment"],"ambiguous")
        self.assertFalse(points[3]["structure_id"])
        self.assertEqual(points[6]["assignment"],"unassigned")

    def test_save_reload_immutable_history(self):
        report=self.compute()
        saved=cp.result(self.card,self.source,report)
        self.doc["results"].append(saved)
        self.card["regions"].remove(self.b)
        self.a["name"]="Renamed"
        path=self.home/"data.pathadin.json"
        ws.save(path,self.doc)
        loaded=ws.load(path)
        self.assertEqual(loaded["results"][-1]["details"]["structure_report"],report)
        self.assertEqual(report["rows"][0]["structure"]["name"],"A")
        with patch.dict(saved["details"]["structure_report"],assigned=27),self.assertRaises(ValueError):
            ws.validate(self.doc)
        self.source["details"]["labels"][0]="changed"
        with self.assertRaises(ValueError):
            ws.validate(self.doc)

    def test_foreign_geometry_and_incompatible_source(self):
        for other in ([],[self.a,self.a],[self.region],[dict(self.b,rect=[91,20,70,100])]):
            with self.assertRaises(ValueError):
                self.compute(other)
        for key in ("slide_id","signature","region_id"):
            with patch.dict(self.source,{key:"other"}),self.assertRaises(ValueError):
                self.compute()
        self.assertFalse(cp.available(None))

    def test_manual_correction_changes_assignments(self):
        reviewed=review.Layer(self.source)
        self.assertTrue(reviewed.change("remove",90,30,"",1))
        self.assertTrue(reviewed.change("relabel",55,55,"new",1))
        self.source=reviewed.record(self.card,self.region,"manual corrections")
        r=self.compute()
        self.assertEqual(r["ambiguous"],0)
        self.assertEqual(r["rows"][0]["counts"]["new"],1)
        self.assertEqual(rows(cp.points_csv(self.source,r))[3]["review_source_index"],"4")

    def test_detector_classes_include_zero_count_classes(self):
        self.source.update(method="model",engine="5.2.1",
                           details=dict(manifest=dict(labels=["A","B","C"]),label_indices=[1]*7))
        self.assertEqual(self.compute()["classes"],["A","B","C"])
        self.source["points"]=[]
        self.source["details"]["label_indices"]=[]
        self.assertTrue(cp.available(self.source))
        self.assertTrue(all(not row["class_fraction"] for row in rows(cp.summary_csv(self.source,self.compute()))))

    def test_primary_v9_keeps_five_populations(self):
        import ready_models
        labels=list(ready_models.V9_LABELS)
        self.source.update(method="model",engine="5.2.1",
                           details=dict(manifest=dict(labels=labels+["auxiliary"]),
                                        detection_filter=dict(profile=ready_models.V9_KEY),
                                        label_indices=[0,1,2,3,4,0,1]))
        with patch.object(ready_models,"v9_profile",return_value=True):
            report=self.compute()
            self.assertEqual(report["classes"],labels)
            self.assertEqual(report["rows"][1]["counts"][labels[4]],1)
            self.assertEqual(len(rows(cp.summary_csv(self.source,report))),10)

    def test_qt_select_sort_include_save_and_reopen(self):
        app=QApplication.instance() or QApplication(["compartments"])
        win=QMainWindow()
        win.resize(1180,720)
        win.t=str
        win.short=lambda text,width:text
        win.record=lambda result:self.doc["results"].append(result)
        win.warn=self.fail
        win.card=self.card
        win.doc=self.doc
        win.slide=self.slide
        win.region=self.region
        win.result=self.source
        self.addCleanup(win.close)

        def open_dialog():
            dialog=cp.Compartments(win)
            self.addCleanup(dialog.deleteLater)
            self.addCleanup(dialog.close)
            self.addCleanup(dialog.canvas.set_slide,None)
            dialog.show()
            app.processEvents()
            return dialog

        for lang in ("en","et","ru","ka","de","fr","es","it"):
            win.lang=lang
            dialog=open_dialog()
            self.assertEqual(dialog.report["assigned"],4)
            dialog.population.setCurrentIndex(1)
            dialog.table.sortItems(1,Qt.DescendingOrder)
            dialog.table.item(0,0).setCheckState(Qt.Unchecked)
            self.assertEqual(len(dialog.report["rows"]),1)
            dialog.select_group()
            dialog.complete_only()
            self.assertEqual(dialog.report["rows"][0]["structure"]["name"],"B")
            dialog.close()
        dialog.save()
        self.assertTrue(dialog.saved)
        self.card["regions"].remove(self.b)
        win.result=dialog.saved
        saved=open_dialog()
        self.assertTrue(saved.frozen)
        saved.locate(0,0)
        self.assertEqual(saved.jump["id"],self.b["id"])


if __name__=="__main__":
    unittest.main()
