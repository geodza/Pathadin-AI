"""Private, offline FastAPI bridge used only by the isolated JS harness."""
import sys
import os
import base64
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
ROOT=Path(__file__).parent.resolve()
sys.path.insert(0,str(ROOT.parent.parent))
os.environ['PYTHON_DOTENV_DISABLED']='1'
for k in list(os.environ):
    if any(t in k.upper() for t in ['OPENAI','ANTHROPIC','GEMINI','GOOGLE_API_KEY']):
        del os.environ[k]
def deny(*args,**kwargs):
    raise AssertionError('Network calls are disabled for the isolated UI test.')
with tempfile.TemporaryDirectory(dir=ROOT) as folder:
    os.environ['PATHADINAI_DATA']=folder
    from fastapi.testclient import TestClient
    from pathadinai.app import app
    sys.path.insert(0,str(ROOT.parent))
    from he_fixtures import install_fixtures
    install_fixtures(app)
    with TestClient(app) as client, patch('pathadinai.he_engine.httpx.post',side_effect=deny) as network,patch('socket.create_connection',side_effect=deny):
        for row in sys.stdin.buffer:
            item=json.loads(row)
            path=item['url']
            assert path.startswith('/') and not path.startswith('//') and '..' not in path
            payload=item.get('body')
            if payload and path=='/api/he/studies':
                assert json.loads(payload)['mode']=='synthetic'
            if payload and path.endswith('/actions'):
                assert not json.loads(payload).get('permission')
            response=client.request(item['method'],path,headers=item['headers'],content=(payload or '').encode())
            print(json.dumps(dict(id=item['id'],status=response.status_code,
                   body=base64.b64encode(response.content).decode(),mime=response.headers.get('content-type'))),
                   flush=True)
        network.assert_not_called()
