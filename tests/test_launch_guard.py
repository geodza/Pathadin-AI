"""A failed second launch must never touch a live workspace."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

from launch import workspace_lock


class LaunchGuardTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.home/'Pathadin AI'/'data'
        self.root = Path(__file__).resolve().parents[1]
        rid = 'a'*32
        self.record = self.data/'ihc'/rid/'run.json'
        self.record.parent.mkdir(parents=True)
        self.original = json.dumps(dict(id=rid, marker='', slide_id='s', slide={},
                                        created_at='test', status='running', summary={})).encode()
        self.record.write_bytes(self.original)

    def invoke(self, *args):
        env = dict(os.environ,PATHADINAI_DATA=str(self.data),LOCALAPPDATA=str(self.home),
                   PYTHON_DOTENV_DISABLED='1',
                   PYTHONPATH=os.pathsep.join((str(self.root),os.environ.get('PYTHONPATH',''))))
        result = subprocess.run([sys.executable,'-B',*args],cwd=self.root,env=env,
                                stdin=subprocess.DEVNULL,capture_output=True,timeout=20,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.assertEqual(self.record.read_bytes(),self.original)
        return result

    def test_busy_port_rejected_before_job_recovery(self):
        with socket.socket() as busy:
            busy.bind(('127.0.0.1',0))
            busy.listen()
            result = self.invoke('launch.py','--no-browser','--port',str(busy.getsockname()[1]))
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b'Cannot use local port',result.stderr)
        self.assertFalse((self.data/'.pathadin.lock').exists())

    def test_other_port_cannot_bypass_workspace_guard(self):
        with workspace_lock(self.data):
            result = self.invoke('launch.py','--no-browser','--port','0')
            self.assertNotEqual(result.returncode,0)
            self.assertIn(b'Cannot lock the data folder',result.stderr)
            with workspace_lock(self.home/'unrelated'):
                pass
        # A stale lock file must not prevent a restart.
        with workspace_lock(self.data):
            pass
