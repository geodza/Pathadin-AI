from unittest.mock import patch
import json
import tempfile
import unittest
from offline_fixtures import fixture_slide, mock_call
from pathadinai.fields import plan, central_batch
from pathadinai.engine import Engine, synthesis_calls

SETTINGS = dict(mode='physical',size=500,output_edge=512,detail=False,batch_size=4)

class SecondPassTests(unittest.IsolatedAsyncioTestCase):
    def test_optional_geometry_and_preview(self):
        s=fixture_slide();s.objective=40
        single=plan(s,SETTINGS)
        self.assertNotIn('passes',single)
        for mag in (5,10):
            p=plan(s,{**SETTINGS,'second_pass':mag})
            primary=[f for f in p['fields'] if f['pass']=='primary']
            architecture=[f for f in p['fields'] if f['pass']=='architecture']
            self.assertEqual([f['rect'] for f in primary],[f['rect'] for f in single['fields']])
            self.assertEqual(architecture[0]['rect'][2],min(s.dimensions[0],1024*40//mag))
            self.assertTrue(all('detail_rect' not in f for f in architecture))
            self.assertEqual(len({f['id'] for f in p['fields']}),len(p['fields']))
            self.assertTrue(p['batches'][central_batch(p,pass_id='architecture')][0].startswith('a'))
            self.assertEqual(p['planned_calls'],len(p['batches'])+synthesis_calls(len(p['batches'])))
        s.objective=None
        with self.assertRaisesRegex(ValueError,'objective'):plan(s,{**SETTINGS,'second_pass':10})

    @patch('pathadinai.adapters.call', mock_call)
    async def test_both_scales_reach_synthesis_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=fixture_slide();s.objective=40;e=Engine(tmp)
            jid=e.new('slide','testis','open','native',4,False)
            e.jobs[jid]['settings']['field_settings']={**SETTINGS,'second_pass':10}
            e.prepare(jid,s)
            self.assertEqual(e.get(jid)['status'],'prepared')
            models=[{'provider':'openai','model':'fixture'}]
            await e.run(jid,models,100,8000,4)
            j=e.get(jid);self.assertEqual(j['status'],'complete',j)
            calls=j['models'][0]['calls'];tasks=[json.loads(c['user_prompt']) for c in calls.values()]
            self.assertEqual({t['pass_id'] for t in tasks if t['stage']=='batch'},{'primary','architecture'})
            sources={r.get('source_pass') for t in tasks if t['stage']=='synthesis' for r in t['reports']}
            self.assertTrue({'primary','architecture'}<=sources)
            count=j['models'][0]['request_attempts']
            await e.run(jid,models,100,8000,4)
            self.assertEqual(e.get(jid)['models'][0]['request_attempts'],count)
