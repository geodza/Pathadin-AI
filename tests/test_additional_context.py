import json
import tempfile
import unittest
from unittest.mock import patch
from offline_fixtures import fixture_slide, mock_call
from pathadinai.engine import Engine
from pathadinai import adapters


class AdditionalContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_context_sent_to_all_stages_and_changes_do_not_reuse_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine(tmp)
            jid = engine.new('slide', 'testis', 'open', 2, 8, False)
            engine.prepare(jid, fixture_slide())
            original = mock_call
            requests = []
            async def capture(provider, model, system, user, *args, **kwargs):
                requests.append(json.loads(user))
                return await original(provider, model, system, user, *args, **kwargs)
            models = [{'provider': 'openai', 'model': 'fixture'}]
            question = 'Окраска H&E. Сохранена ли архитектура?'
            engine.set_context(jid, question)
            fingerprint = engine.get(jid)['manifest']['fingerprint']
            with patch.object(adapters, 'call', capture):
                await engine.run(jid, models, 200, 8000)
                self.assertEqual(engine.get(jid)['status'], 'complete')
                self.assertEqual({r['stage'] for r in requests}, {'batch', 'synthesis'})
                self.assertTrue(all(r['additional_context'] == question for r in requests))
                calls = len(requests)
                engine.set_context(jid, '  ' + question + '  ')
                await engine.run(jid, models, 200, 8000)
                self.assertEqual(len(requests), calls)
                engine.set_context(jid, 'Describe the stroma.')
                await engine.run(jid, models, 200, 8000)
                self.assertGreater(len(requests), calls)
                self.assertTrue(all(r['additional_context'] == 'Describe the stroma.' for r in requests[calls:]))
            saved = Engine(tmp).get(jid)
            self.assertEqual(saved['manifest']['fingerprint'], fingerprint)
            self.assertEqual(saved['additional_context'], 'Describe the stroma.')
            self.assertEqual(saved['context_history'][0]['additional_context'], question)
            self.assertEqual(saved['context_history'][0]['models'][0]['status'], 'complete')
            engine.set_context(jid, '')
            self.assertEqual(engine.get(jid)['models'], [])

    def test_limit(self):
        from pydantic import ValidationError
        from pathadinai.app import RunInput
        with self.assertRaises(ValidationError):
            RunInput(models=[{'provider':'openai','model':'fixture'}], additional_context='x'*6001)
