import os
import unittest
from unittest.mock import Mock, patch

import httpx

from pathadinai.adapters import call


class ProviderDisconnectTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, disconnects, on_attempt):
        self.bodies = []

        def respond(request):
            self.bodies.append(request.content)
            if len(self.bodies) <= disconnects:
                raise httpx.RemoteProtocolError('Server disconnected', request=request)
            return httpx.Response(200, json={'content': [{'type': 'text', 'text': '{}'}]})

        async def no_wait(seconds):
            pass

        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'offline-only'}), \
                patch('pathadinai.adapters.asyncio.sleep', no_wait):
            return await call('anthropic', 'model', 'system', '{"stage":"ihc_study"}',
                              [('field', b'png')], 1000, lambda: False,
                              transport=httpx.MockTransport(respond), on_attempt=on_attempt)

    async def test_disconnect_retries_same_reading_and_counts_each_send(self):
        attempt = Mock()
        result = await self.request(1, attempt)
        self.assertEqual(result['raw'], '{}')
        self.assertEqual(result['attempts'], 2)
        self.assertEqual(attempt.call_count, 2)
        self.assertEqual(self.bodies, [self.bodies[0]] * 2)

    async def test_repeated_disconnects_stop_after_four_attempts(self):
        attempt = Mock()
        with self.assertRaisesRegex(ValueError, 'after 4 attempts') as failure:
            await self.request(4, attempt)
        self.assertIsInstance(failure.exception.__cause__, httpx.RemoteProtocolError)
        self.assertEqual(attempt.call_count, 4)
        self.assertEqual(len(self.bodies), 4)

    async def test_budget_can_stop_a_retry_before_resending(self):
        attempt = Mock(side_effect=[None, InterruptedError('Attempt budget exhausted')])
        with self.assertRaisesRegex(InterruptedError, 'budget exhausted'):
            await self.request(1, attempt)
        self.assertEqual(len(self.bodies), 1)
