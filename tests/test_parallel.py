import asyncio
import tempfile
import unittest
from unittest.mock import patch
from offline_fixtures import fixture_slide, mock_call
from pathadinai.engine import Engine
from pathadinai import adapters

class ParallelTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_forced_repeat_does_not_mix_old_reads_or_overlays(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine=Engine(tmp)
            jid=engine.new('s','organ','open',1,4,False)
            engine.prepare(jid,fixture_slide())
            models=[{'provider':'openai','model':'fixture'}]
            with patch('pathadinai.adapters.call',mock_call):
                await engine.run(jid,models*2,200,8000)
            original=engine.get(jid)
            self.assertEqual(len(original['models']),1)
            self.assertEqual(original['models'][0]['request_attempts'],original['estimated_calls_per_model'])
            with patch('pathadinai.adapters.call',side_effect=ValueError('offline')):
                await engine.run(jid,models,200,8000,reuse_completed=False)
            result=engine.get(jid)['models'][0]
            self.assertEqual(result['status'],'failed')
            self.assertEqual(list(result['calls']),['batch-000000'])
            self.assertNotIn('geojson',result)
            self.assertNotIn('final',result)
            self.assertNotIn('finished_at',result)
            self.assertEqual(result['previous_runs'][0]['calls'],original['models'][0]['calls'])
            with patch('pathadinai.adapters.call',mock_call):
                await Engine(tmp).run(jid,models,200,8000)
            resumed=Engine(tmp).get(jid)['models'][0]
            self.assertEqual(resumed['status'],'complete')
            self.assertEqual(resumed['request_attempts'],original['estimated_calls_per_model']*2)

    @patch('pathadinai.adapters.call', mock_call)
    async def test_parallel_limit_order_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine=Engine(tmp);jid=engine.new('s','organ','open',1,1,False)
            engine.prepare(jid,fixture_slide())
            original=adapters.call;active=0;peak=0
            async def tracked(*args,**kwargs):
                nonlocal active,peak
                active+=1;peak=max(peak,active)
                try: return await original(*args,**kwargs)
                finally: active-=1
            models=[{'provider':'openai','model':'fixture'}]
            with patch.object(adapters,'call',tracked):
                await engine.run(jid,models,200,8000,4)
            result=engine.get(jid)['models'][0]
            self.assertEqual(result['status'],'complete');self.assertGreater(peak,1);self.assertLessEqual(peak,4)
            for i,ids in enumerate(engine.get(jid)['manifest']['batches']):
                self.assertEqual(result['calls'][f'batch-{i:06d}']['read']['assessed_tile_ids'],ids)
            count=result['request_attempts']
            await engine.run(jid,models,200,8000,2)
            self.assertEqual(engine.get(jid)['models'][0]['request_attempts'],count)
            await engine.run(jid,models,200,8000,4,False)
            self.assertGreater(engine.get(jid)['models'][0]['request_attempts'],count)
