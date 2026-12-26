"""Cumulative request caps for the slide analysis API, without provider traffic."""
import asyncio
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from offline_fixtures import mock_call
from pathadinai.engine import Engine
from pathadinai.slide import Slide


class RepeatBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'PATHADINAI_DATA': str(root)}))
        source = Path(__file__).resolve().parents[1] / 'pathadinai' / 'app.py'
        spec = importlib.util.spec_from_file_location('pathadinai._budget_test_app', source)
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)
        self.enterContext(patch.object(self.api, 'configured', return_value={'openai': {'configured': True}}))
        self.provider = self.enterContext(patch('pathadinai.adapters.call', side_effect=mock_call))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.api.app), base_url='http://testserver',
            headers={'x-pathadinai-token': self.api.TOKEN}))
        self.engine = self.api.engine
        image = root / 'grid.png'
        Image.new('RGB', (2048, 1536), 'pink').save(image)
        self.jid = self.engine.new('slide', '', 'open', 1, 1, False)
        self.engine.prepare(self.jid, Slide(image, (1, 1)))
        self.assertEqual(self.engine.get(self.jid)['estimated_calls_per_model'], 16)
        self.model = dict(provider='openai', model='fixture')
        self.other = dict(provider='openai', model='other')

    async def start(self, cap, *, models=None, reuse=False, context=None):
        response = await self.client.post(f'/api/runs/{self.jid}/start', json={
            'models': models or [self.model], 'max_calls': cap, 'reuse_completed': reuse,
            'additional_context': context, 'concurrency': 4})
        if self.api.tasks:
            await asyncio.gather(*list(self.api.tasks))
        return response

    async def test_forced_repeat_refused_before_any_model_or_report_changes(self):
        self.assertEqual((await self.start(20)).status_code, 200)
        before = self.engine.get(self.jid)
        self.assertEqual(before['status'], 'complete')
        self.assertIn('final', before['models'][0])
        self.provider.reset_mock()
        response = await self.start(20, models=[self.other, self.model])
        self.assertEqual(response.status_code, 400)
        self.assertIn('32', response.json()['detail'])
        self.assertIn('openai:fixture', response.json()['detail'])
        with self.assertRaisesRegex(ValueError, '32'):
            await self.engine.run(self.jid, [self.model], 20, 8000, reuse_completed=False)
        self.provider.assert_not_called()
        self.assertEqual(self.engine.get(self.jid), before)
        self.assertEqual(Engine(self.engine.root).get(self.jid), before)

    async def test_exact_cap_reuse_other_models_and_new_context(self):
        self.assertEqual((await self.start(16)).status_code, 200)
        self.assertEqual((await self.start(16, reuse=True)).status_code, 200)
        self.assertEqual(self.provider.await_count, 16)
        self.assertEqual((await self.start(16, models=[self.other])).status_code, 200)
        self.assertEqual((await self.start(32)).status_code, 200)
        job = self.engine.get(self.jid)
        self.assertEqual(job['status'], 'complete')
        self.assertEqual([m['request_attempts'] for m in job['models']], [32, 16])
        self.assertEqual((await self.start(15, context='new')).status_code, 400)
        self.assertEqual(self.engine.get(self.jid), job)
        self.assertEqual((await self.start(16, context='new')).status_code, 200)
        self.assertEqual(self.engine.get(self.jid)['context_history'][0]['models'], job['models'])

    async def test_resume_credits_saved_reads_but_counts_failed_attempts(self):
        await self.engine.run(self.jid, [self.model], 3, 8000)
        result = self.engine.jobs[self.jid]['models'][0]
        self.assertEqual(result['request_attempts'], 3)
        # A previous transport retry consumed one more attempt than the saved reads.
        result['request_attempts'] += 1
        self.provider.reset_mock()
        self.assertEqual((await self.start(16, reuse=True)).status_code, 400)
        self.provider.assert_not_called()
        self.assertEqual((await self.start(17, reuse=True)).status_code, 200)
        self.assertEqual(self.provider.await_count, 13)
        self.assertEqual(self.engine.get(self.jid)['status'], 'complete')
