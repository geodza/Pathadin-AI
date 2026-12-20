import unittest
from pathadinai.coverage import audit

class CoverageTests(unittest.TestCase):
    def fixture(self):
        return {'id':'run','manifest':{'tiles':[{'id':'t0','pass':'primary'},{'id':'t1','pass':'primary'},{'id':'a0','pass':'architecture'}],
            'batches':[['t0'],['t1'],['a0']]},'models':[{'key':'a','status':'running','calls':{
            'batch-000000':{'read':{'primary_dx':'benign'}},'batch-000001':{'error':'timeout'},
            'batch-000002':{'started_at':'now'}}},{'key':'b','status':'complete','calls':{}}]}
    def test_model_specific_counts_and_missing_reports(self):
        j=self.fixture();a=audit(j)
        self.assertEqual([b['status'] for b in a['batches']],['complete','failed','running'])
        self.assertEqual(a['passes'][0]['fields'],2)
        self.assertEqual(a['passes'][0]['complete'],1)
        self.assertEqual(a['passes'][0]['labels'],{'benign':1})
        self.assertTrue(all(b['status']=='pending' for b in audit(j,1)['batches']))
        j['models'][0]['status']='interrupted'
        self.assertEqual(audit(j)['batches'][2]['status'],'pending')
    def test_difference_is_not_claimed_as_diagnostic_disagreement(self):
        j=self.fixture();j['models'][0]['calls']['batch-000002']={'read':{'primary_dx':'other'}}
        self.assertIn('not proof',audit(j)['comparison'])
        j['models'][0]['calls']['batch-000002']['read']['primary_dx']='benign'
        self.assertIn('do not establish accuracy',audit(j)['comparison'])
    def test_unanalyzed_and_legacy_runs(self):
        j=self.fixture();j['models']=[]
        for t in j['manifest']['tiles']:t.pop('pass')
        a=audit(j);self.assertEqual(len(a['passes']),1)
        self.assertEqual(a['passes'][0]['pending'],3)
