"""All files, recovery copies and subprocesses are isolated test fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import workspace as ws
import workspace_guard as guard


class GuardTests(unittest.TestCase):
    def setUp(self):
        session=tempfile.TemporaryDirectory()
        self.addCleanup(session.cleanup)
        self.root=Path(session.name).resolve()
        self.dest=self.root/'field.pathadin.json'
        self.doc=ws.empty()
        self.doc['note']='a'
        home=patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.root/'home'))
        home.start()
        self.addCleanup(home.stop)

    def test_exact_input_and_separate_windows(self):
        self.dest.write_text(json.dumps(self.doc,indent=2),encoding='utf-8')
        first,base=guard.load(self.dest)
        other,old=guard.load(self.dest)
        first['note']='b'
        mine=guard.save(self.dest,first,base)
        self.assertEqual(guard.load(self.dest),(first,mine))
        data=self.dest.read_bytes()
        other['note']='c'
        with self.assertRaises(guard.Conflict):
            guard.save(self.dest,other,old)
        self.assertEqual(self.dest.read_bytes(),data)
        second=self.root/'separate.pathadin.json'
        branch=guard.save(second,other,old,save_as=True)
        self.assertEqual(guard.load(second),(other,branch))
        for existing in (self.dest,second):
            with self.assertRaises(guard.Conflict):
                guard.save(existing,other,old,save_as=True)
        guard.save(second,other,branch)
        guard.save(self.dest,first,mine)
        self.assertEqual(ws.load(self.dest),first)
        self.assertEqual(set(self.root.iterdir()),{self.dest,second})

    def test_changed_bytes_same_length_and_timestamp(self):
        base=guard.save(self.dest,self.doc)
        st=self.dest.stat()
        changed=ws.encode(dict(self.doc,note='z'))
        self.dest.write_bytes(changed)
        os.utime(self.dest,ns=(st.st_atime_ns,st.st_mtime_ns))
        self.assertEqual(guard._identity(self.dest.stat()),base.identity)
        self.assertEqual(self.dest.stat().st_size,base.size)
        with self.assertRaises(guard.Conflict):
            guard.save(self.dest,self.doc,base)
        self.assertEqual(self.dest.read_bytes(),changed)

    def test_deleted_replaced_new_and_retargeted(self):
        old=guard.save(self.dest,self.doc)
        with self.assertRaises(guard.Conflict):
            guard.save(self.dest,self.doc)
        self.dest.unlink()
        with self.assertRaises(guard.Conflict):
            guard.save(self.dest,self.doc,old)
        self.assertFalse(self.dest.exists())
        replacement=guard.save(self.dest,dict(self.doc,note='replacement'))
        with self.assertRaises(guard.Conflict):
            guard.save(self.dest,self.doc,old)
        new=self.root/'new.pathadin.json'
        with self.assertRaises(guard.Conflict):
            guard.save(new,self.doc,replacement)
        self.assertFalse(new.exists())
        self.assertEqual(ws.load(self.dest)['note'],'replacement')

    def test_validation_and_atomic_failure(self):
        before=guard.save(self.dest,self.doc)
        with self.assertRaises(ValueError):
            guard.save(self.dest,dict(self.doc,format='unrecognized'),before)
        with patch.object(ws,'LIMIT',10):
            with self.assertRaises(ValueError):
                guard.save(self.dest,self.doc,before)
            with self.assertRaises(ValueError):
                guard.load(self.dest)
        with patch.object(os,'replace',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                guard.save(self.dest,dict(self.doc,note='b'),before)
        self.assertEqual(guard.load(self.dest),(self.doc,before))
        self.assertEqual(list(self.root.iterdir()),[self.dest])
        guard.save(self.dest,dict(self.doc,note='retry'),before)
        self.assertEqual(ws.load(self.dest)['note'],'retry')

    def test_reentrant_and_crashed_writer(self):
        rev=guard.save(self.dest,self.doc)
        with guard._writer(self.root):
            with self.assertRaises(guard.Busy):
                guard.save(self.dest,self.doc,rev)
        script="""
import sys, os
from pathlib import Path
import workspace_guard
with workspace_guard._writer(Path(sys.argv[1])):
    print('held',flush=True)
    sys.stdin.readline()
    os._exit(37)
"""
        env=dict(os.environ)
        env['PYTHONPATH']=os.pathsep.join(str(path) for path in sys.path if path)
        with subprocess.Popen([sys.executable,'-B','-u','-c',script,str(self.root)],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,
                              env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(),'held')
                with self.assertRaises(guard.Busy):
                    guard.save(self.dest,self.doc,rev)
                self.assertEqual(ws.load(self.dest),self.doc)
            finally:
                proc.communicate(input='stop\n',timeout=15)
            self.assertEqual(proc.returncode,37)
        guard.save(self.dest,dict(self.doc,note='after crash'),rev)
        self.assertEqual(ws.load(self.dest)['note'],'after crash')
        self.assertEqual(list(self.root.iterdir()),[self.dest])

    def test_recovery_conflict_rotation_and_safe_cleanup(self):
        folder=self.root/'home'/'recovery'
        folder.mkdir(parents=True)
        path=folder/(ws.uid()+'.pathadin.json')
        p,rev=guard.save_recovery(path,self.doc)
        self.assertEqual(p,path)
        p,rev=guard.save_recovery(p,dict(self.doc,note='fresh'),rev)
        self.assertEqual(ws.load(path)['note'],'fresh')
        doc,normal=guard.load(path)
        self.assertFalse(guard.discard_recovery(path,normal))
        self.assertFalse(guard.discard_recovery(path,None))
        self.assertTrue(path.exists())
        path.write_bytes(b'changed elsewhere')
        self.assertFalse(guard.discard_recovery(path,rev))
        p,newrev=guard.save_recovery(path,doc,rev)
        self.assertNotEqual(p,path)
        self.assertEqual(ws.load(p),doc)
        self.assertEqual(path.read_bytes(),b'changed elsewhere')
        self.assertFalse(guard.discard_recovery(path,newrev))
        self.assertTrue(guard.discard_recovery(p,newrev))
        self.assertFalse(p.exists())
        self.assertEqual(path.read_bytes(),b'changed elsewhere')

    def test_no_overwrite_on_racing_first_save(self):
        contender=self.root/'other.pathadin.json'
        contender.write_bytes(b'keep this document')
        for p in (contender,self.dest):
            if p==self.dest:
                p.write_bytes(b'first writer')
            before=p.read_bytes()
            with self.assertRaises(guard.Conflict):
                guard.save(p,self.doc,None)
            self.assertEqual(p.read_bytes(),before)

    def test_two_native_windows_and_save_as(self):
        os.environ['QT_QPA_PLATFORM']='offscreen'
        from desktop_main import Window,application
        from PySide6.QtWidgets import QFileDialog
        app=application()
        guard.save(self.dest,self.doc)
        first,other=Window(),Window()
        errors=[]
        for w in (first,other):
            w.warn=errors.append
            w.show()
            w.open_doc(str(self.dest))
            w._autosave=True
        app.processEvents()
        try:
            first.doc['note']='mine'
            other.doc['note']='theirs'
            first.mark()
            other.mark()
            other.autosave()
            recovery=other._recovery
            self.assertTrue(recovery.is_file(),errors)
            self.assertTrue(first.save(),errors)
            self.assertFalse(other.save())
            self.assertTrue(other.dirty)
            self.assertIsInstance(errors.pop(),guard.Conflict)
            self.assertTrue(recovery.exists())
            self.assertEqual(ws.load(self.dest)['note'],'mine')
            self.assertEqual(ws.load(recovery)['note'],'theirs')
            path=self.root/'review.pathadin.json'
            with patch.object(QFileDialog,'getSaveFileName',return_value=(str(path),'')):
                self.assertTrue(other.save(copy=True),errors)
            self.assertFalse(recovery.exists())
            self.assertEqual(ws.load(path)['note'],'theirs')
            other.open_doc(new=True)
            self.assertIsNone(other._workspace_rev)
            self.assertIsNone(other.path)
            self.assertFalse(errors,errors)
        finally:
            for w in (first,other):
                w.mark(False)
                w.close()
            app.processEvents()


if __name__=='__main__':
    unittest.main(verbosity=2)
