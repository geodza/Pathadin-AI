"""All inputs here are generated arithmetic fixtures marked synthetic."""
from pathlib import Path
import tempfile
import zipfile
import unittest
import json
import csv
import hashlib
import subprocess
import sys
import xml.etree.ElementTree as ET

from pathadinai.he_analysis import analysis, make_plan, write_tables, example_design


CLASSES = ["a","b","c"]


def row(i, dx="a", ref="a", status="classified", **overrides):
    result = dict(study_id="test", case_id=str(i), model_id="m", source="s",
                  material="biopsy", reference=ref, ref1=ref, ref2=ref,
                  view="combined", repeat_index=1, diagnosis=dx, status=status,
                  invalid_reference=False, comparable=True, synthetic=True,
                  evidence_status="pass", rating1="pass", rating2="pass")
    result.update(overrides)
    return result


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.design = example_design()
        self.cases = [dict(case_id=k+str(i),reference=k,synthetic=True)
                      for k,n in self.design["quotas"]["primary"].items() for i in range(n)]
        self.models=[dict(id="M"+str(i)) for i in range(3)]

    def test_exact_design_and_frozen_ids(self):
        plan=make_plan("s",self.cases,self.models,self.design)
        preview=make_plan("s",self.cases,self.models,self.design,count_only=True)
        self.assertNotIn("observations",preview)
        self.assertEqual(preview["counts"],plan["counts"])
        self.assertEqual(preview["selection"],plan["selection"])
        self.assertEqual(plan["counts"],dict(primary=2109,comparison=1080,repeatability=540,total=3729))
        alloc=plan["selection"]
        self.assertEqual(alloc["totals"],self.design["quotas"])
        self.assertEqual(len(set(alloc["comparison"])),180)
        self.assertEqual(len(set(alloc["repeatability"])),90)
        self.assertEqual(set(alloc["overlap"]),set(alloc["comparison"]) & set(alloc["repeatability"]))
        keys={(r["study_id"],r["case_id"],r["model_id"],r["view"],r["repeat_index"])
              for r in plan["observations"]}
        self.assertEqual(3729,len(keys))
        self.assertEqual(plan,make_plan("s",self.cases,self.models,self.design))
        changed=make_plan("s",self.cases,self.models,{**self.design,"seed":5})
        self.assertNotEqual(changed["selection"]["comparison"],alloc["comparison"])
        imported={arm:alloc[arm] for arm in self.design["quotas"]}
        replay=make_plan("s",list(reversed(self.cases)),self.models,
                         {**self.design,"seed":1,"fixed":imported})
        self.assertEqual(replay["observations"],plan["observations"])
        self.assertNotEqual(alloc["input_ids"],replay["selection"]["input_ids"])

    def test_flexible_strata_and_one_case(self):
        plan=make_plan("t",[{"case_id":"a","reference":None}],[{"id":"m"}],dict(primary_view="custom"))
        self.assertEqual(1,plan["counts"]["total"])
        self.assertEqual("custom",plan["observations"][0]["view"])
        self.assertFalse(analysis(plan["observations"],CLASSES)["complete"])
        cases=[dict(case_id=str(i),source="A" if i%2 else "B",reference="a") for i in range(10)]
        d=dict(strata=["source","reference"],quotas={"primary":{"A|a":2,"B|a":3}},
               primary_view="custom",comparison_views=["other"],readings=2)
        plan=make_plan("t",cases,[{"id":"m"}],d)
        self.assertEqual(15,plan["counts"]["total"])
        self.assertEqual(5,len(plan["selection"]["overlap"]))

    def test_invalid_cohorts(self):
        with self.assertRaises(ValueError):
            make_plan("s",self.cases[:-1],self.models,self.design)
        with self.assertRaises(ValueError):
            make_plan("s",self.cases*2,self.models,self.design)
        with self.assertRaises(ValueError):
            make_plan("s",self.cases,self.models*2,self.design)
        with self.assertRaises(ValueError):
            make_plan("s",[dict(case_id=str(i),patient_id="same") for i in range(2)],self.models,{})
        for d in (dict(comparison_views=["combined"]),dict(fixed={"primary":["missing"]}),
                  dict(readings=1,quotas={"repeatability":{"a":1}}),
                  dict(fixed={"primary":["x","x"]}),dict(quotas={"primary":{"a":-1}}),
                  dict(strata=["unknown"]),dict(quotas={"primary":{"a":3}},fixed={"primary":[]}),
                  dict(quotas={"primary":{"a":3}},fixed={"primary":[self.cases[0]["case_id"]]})):
            with self.assertRaises(ValueError):
                make_plan("s",self.cases,self.models,d)


class MetricTests(unittest.TestCase):
    def test_five_responses(self):
        rows=[row(1),row(2,"b","b",invalid_reference=True,evidence_status="fail",rating1=None,rating2=None),
              row(3,"a","b"),row(4,"indeterminate","c","indeterminate"),row(5,None,"c","technical_failure")]
        result=analysis(rows,CLASSES,draws=100)
        o=result["overall"]
        self.assertEqual((o["N"],o["C"],o["K"],o["E"]),(5,3,2,1))
        self.assertEqual((o["coverage"],o["accuracy"],o["correct_all"],o["supported_all"]),
                         (3/5,2/3,2/5,1/5))
        self.assertEqual(o["valid_link_all"],1/5)
        self.assertEqual(o["confusion"]["c"]["indeterminate"],1)
        self.assertEqual(o["confusion"]["c"]["technical_failure"],1)
        self.assertEqual(o["recall"],{"a":1,"b":.5,"c":0})
        self.assertEqual(o["balanced_accuracy"],.5)
        self.assertEqual(result["kappa"]["evidence"]["n"],2)
        self.assertEqual(o["missing_human_pair"],1)
        self.assertFalse(result["complete"])
        self.assertTrue(result["summary"]["synthetic"])
        # No human agreement coefficient for a single occupied category.
        self.assertIsNone(result["kappa"]["evidence"]["value"])

    def test_unfinished_and_undefined(self):
        r=analysis([row(0,evidence_status="pending",rating1=None,rating2=None)],CLASSES,draws=20)
        self.assertFalse(r["complete"])
        self.assertIsNone(r["overall"]["supported_all"])
        self.assertEqual(r["overall"]["pending_evidence"],1)
        self.assertEqual(r["overall"]["correct_all"],1)
        self.assertIsNone(r["overall"]["balanced_accuracy"])
        self.assertIsNone(r["overall"]["recall"]["b"])
        self.assertTrue(r["overall"]["recall_details"]["b"]["absent"])
        self.assertIsNone(analysis([row(1,None,"a","technical_failure")],CLASSES)["overall"]["accuracy"])
        self.assertIsNone(analysis([row(1,ref=None)],CLASSES)["overall"]["correct_all"])
        self.assertIsNone(analysis([row(1,status="pending")],CLASSES)["overall"]["coverage"])
        self.assertFalse(analysis([],CLASSES)["complete"])
        self.assertFalse(analysis([row(1,ref2=None)],CLASSES)["complete"])
        with self.assertRaises(ValueError):
            analysis([row(1,"undeclared")],CLASSES)
        with self.assertRaises(ValueError):
            analysis([row(1),row(1)],CLASSES)
        with self.assertRaises(ValueError):
            analysis([row(1),row(2,synthetic=False)],CLASSES)

    def test_equal_models_and_wilson(self):
        rows=[row(1),row(2,dx="b"),row(1,model_id="n"),row(2,None,"a","technical_failure",model_id="n")]
        result=analysis(rows,CLASSES,draws=60)
        self.assertEqual(result["overall"]["accuracy"],2/3)
        self.assertEqual(result["equal_weight"]["accuracy"],.75)
        ci=result["subgroups"]["agreement"]["agree"]["by_model"]["m"]["recall_details"]["a"]["wilson95"]
        self.assertAlmostEqual(ci[0],.0945312,6)
        self.assertAlmostEqual(ci[1],.9054688,6)

    def test_transition_and_version_drift(self):
        rows=[row(1,"b"), row(1,"c",view="detail_only"),
              row(2,"a"), row(2,"b",view="detail_only",comparable=False)]
        result=analysis(rows,CLASSES,draws=50)
        comp=result["paired"][0]
        self.assertEqual(comp["transitions"]["incorrect"]["incorrect"],1)
        self.assertEqual(comp["pairs"],1)
        self.assertEqual(comp["excluded_incomparable"],1)
        self.assertEqual(comp["difference"],0)
        first=result["transitions"][0]
        self.assertEqual(first["from_diagnosis"],"b")
        self.assertEqual(first["to_diagnosis"],"c")
        self.assertFalse(result["transitions"][1]["comparable"])

    def test_repeat_runs(self):
        rows=[]
        for i,answers in enumerate([("a","a","a"),("b","b","b"),("b","a","b"),("a",None,"a"),("c","c","c")]):
            for j,dx in enumerate(answers):
                rows.append(row(i,dx,repeat_index=j+1,readings=3,comparable=i!=4,
                                status="classified" if dx else "technical_failure"))
        result=analysis(rows,CLASSES,draws=30)["repeatability"]
        rep=result["overall"]
        self.assertEqual((rep["planned"],rep["series"],rep["complete"],rep["stable"],rep["stable_wrong"]),
                         (5,4,3,2,1))
        self.assertEqual(rep["stability_all"],.5)
        self.assertEqual(rep["stability_complete"],2/3)
        self.assertEqual(result["by_model"]["m"]["by_class"]["a"]["stable"],2)

    def test_case_bootstrap_and_kappa(self):
        rows=[]
        for i,(r1,r2) in enumerate([("a","a"),("a","a"),("a","b"),("b","b")]):
            for model in ["x","y"]:
                rows.append(row(i,"a",ref1=r1,ref2=r2,rating1="pass" if r1=="a" else "fail",
                                rating2="pass" if r2=="a" else "fail",model_id=model))
                rows.append(row(i,"a" if model=="x" else "b",view="detail_only",model_id=model,
                                ref1=r1,ref2=r2))
        r=analysis(rows,CLASSES)
        self.assertEqual(r,analysis(rows,CLASSES))
        self.assertEqual(r["kappa"]["reference"]["n"],4)
        self.assertEqual(r["kappa"]["evidence"]["n"],8)
        self.assertAlmostEqual(r["kappa"]["reference"]["value"],.5)
        self.assertEqual(r["kappa"]["reference"]["ci95"],r["kappa"]["evidence"]["ci95"])
        self.assertEqual(r["kappa"]["evidence"]["cases"],4)
        self.assertEqual(r["paired"][-1]["cases"],4)
        self.assertEqual(r["paired"][-1]["pairs"],8)
        self.assertEqual(r["paired"][-1]["ci95"],[-.5,-.5])
        self.assertEqual(r["paired"][-1]["valid_draws"],5000)

    def test_multistratum_resampling(self):
        rows=[]
        for i in range(4):
            ref="a" if i%2 else "b"
            source="S1" if i<2 else "S2"
            rows.extend([row(i,ref,ref,source=source),row(i,"a",ref,source=source,view="single")])
        r=analysis(rows,["a","b"],draws=100)
        self.assertEqual(r["paired"][0]["singleton_strata"],4)
        self.assertEqual(r["paired"][0]["ci95"],[-.5,-.5])

    def test_archive_recalculation(self):
        data=dict(rows=[row(1,"b",source="=1+1"),row(1,"a",view="detail_only",source="=1+1"),
                        row(2,"b","b"),row(2,"a","b",view="detail_only")],classes=CLASSES,seed=1,draws=80)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            write_tables(analysis(**data),path/"tables")
            ET.parse(path/"tables/paired_differences.svg")
            with zipfile.ZipFile(path/"audit.zip","w") as archive:
                raw=json.dumps(data,sort_keys=True).encode()
                hashes={"analysis_input.json":hashlib.sha256(raw).hexdigest()}
                archive.writestr("analysis_input.json",raw)
                for f in (path/"tables").iterdir():
                    archive.write(f,"tables/"+f.name)
                    hashes["tables/"+f.name]=hashlib.sha256(f.read_bytes()).hexdigest()
                archive.writestr("SHA256.json",json.dumps(hashes))
            proc=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/"he-recalculate.py"),
                                 str(path/"audit.zip"),"--output",str(path/"new"),"--verify"],
                                text=True,capture_output=True,timeout=30)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertIn("Matched",proc.stdout)
            self.assertIn("Synthetic software test",proc.stdout)
            with zipfile.ZipFile(path/"incomplete.zip","w") as archive:
                archive.writestr("analysis_input.json",raw)
                archive.write(path/"tables/report.json","tables/report.json")
                archive.writestr("SHA256.json",json.dumps(hashes))
            proc=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/"he-recalculate.py"),
                                 str(path/"incomplete.zip"),"--output",str(path/"new"),"--verify"],
                                text=True,capture_output=True,timeout=30)
            self.assertNotEqual(proc.returncode,0)
            self.assertIn("SHA-256 index",proc.stderr)
            for f in (path/"tables").iterdir():
                self.assertEqual(f.read_bytes(),(path/"new"/f.name).read_bytes(),f.name)
            with (path/"new/transitions.csv").open("r",encoding="utf-8-sig",newline="") as file:
                record=next(csv.DictReader(file))
                self.assertEqual(record["source"],"'=1+1")
            with zipfile.ZipFile(path/"changed.zip","w") as archive:
                archive.writestr("analysis_input.json",raw+b" ")
                archive.writestr("SHA256.json",json.dumps(hashes))
            proc=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/"he-recalculate.py"),
                                 str(path/"changed.zip"),"--output",str(path/"changed")],
                                text=True,capture_output=True,timeout=30)
            self.assertNotEqual(proc.returncode,0)
            self.assertIn("SHA-256",proc.stderr)
