"""Optimistic workspace revisions with a short, process-owned writer lock.

Reading and editing remain concurrent. Cooperating writers serialize the final
check and workspace.write() in a directory. No lock marker is created on disk.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from offline import data_root, local_path
import workspace as ws


class Conflict(OSError):
    """The bytes currently on disk are not the ones this window opened."""


class Busy(OSError):
    """Another writer owns the directory lock. Retrying is safe."""


CHANGED = ('The workspace changed or was removed since you opened it. '
           'Use Save as… with a new name to keep your changes, then reopen the original to compare.')
EXISTS = 'This file already exists. Use Save as… with a new name to keep both copies.'
BUSY = 'Another session is saving in this folder. Retry shortly or use Save as… in another folder.'
UNAVAILABLE = 'Cannot lock this folder for saving. Use Save as… in another local folder.'


@dataclass(frozen=True)
class Revision:
    path: Path
    size: int
    digest: bytes
    identity: tuple
    recovery: bool = False


def _identity(st):
    return st.st_dev, st.st_ino, st.st_mtime_ns


@contextmanager
def _windows_writer(directory):
    import ctypes
    from ctypes import wintypes

    # A stable directory identity survives destination replacement, case and
    # path aliases. There is no workspace name or clinical data in the mutex.
    st = directory.stat()
    key = f'{st.st_dev}:{st.st_ino}' if st.st_ino else os.path.normcase(str(directory))
    name = 'Global\\PathadinWorkspaceWriter-1-' + hashlib.sha256(os.fsencode(key)).hexdigest()
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    release, close = kernel.ReleaseMutex, kernel.CloseHandle
    for func in (release, close):
        func.argtypes = [wintypes.HANDLE]
        func.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    handle = create(None, True, name)
    error = ctypes.get_last_error()
    if not handle:
        raise OSError(UNAVAILABLE) from ctypes.WinError(error)
    # An existing object already has a writer. Do not retain a waiter handle.
    if error == 183:  # ERROR_ALREADY_EXISTS
        close(handle)
        raise Busy(BUSY)
    try:
        yield
    finally:
        release(handle)
        close(handle)


@contextmanager
def _posix_writer(directory):
    import fcntl

    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Busy(BUSY) from exc
        except OSError as exc:
            raise OSError(UNAVAILABLE) from exc
        yield
    finally:
        # Closing the descriptor releases the lock even after an exception.
        os.close(fd)


def _writer(directory):
    return _windows_writer(directory) if os.name == 'nt' else _posix_writer(directory)


def load(path):
    """Return a validated document and a revision of the very same byte stream."""
    dest = local_path(path)
    with dest.open('rb') as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > ws.LIMIT:
            raise ValueError('Workspace exceeds 128 MiB')
        data = stream.read(st.st_size + 1)
        if len(data) != st.st_size or _identity(st) != _identity(os.fstat(stream.fileno())):
            raise Conflict(CHANGED)
    doc = json.loads(data)
    ws.encode(doc)
    revision = Revision(dest, len(data), hashlib.sha256(data).digest(), _identity(st))
    return ws.validate(doc), revision


def _check(dest, previous):
    if previous is None:
        if os.path.lexists(dest):
            raise Conflict(EXISTS)
        return
    if previous.path != dest:
        raise Conflict(CHANGED)
    try:
        with dest.open('rb') as stream:
            st = os.fstat(stream.fileno())
            if (not stat.S_ISREG(st.st_mode) or st.st_size != previous.size
                    or _identity(st) != previous.identity):
                raise Conflict(CHANGED)
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
            if (digest.digest() != previous.digest or
                    _identity(os.fstat(stream.fileno())) != previous.identity):
                raise Conflict(CHANGED)
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise Conflict(CHANGED) from exc


def _commit(dest, doc, previous, recovery):
    # Validate and encode outside the critical section. Keep workspace.write's
    # protections for source slides, temporary-file fsync and atomic replacement.
    data = ws.encode(ws.validate(doc))
    if len(data) > ws.LIMIT:
        raise ValueError('Workspace exceeds 128 MiB. Export results before continuing.')
    digest = hashlib.sha256(data).digest()
    with _writer(dest.parent):
        if local_path(dest) != dest:
            raise Conflict(CHANGED)
        _check(dest, previous)
        ws.write(dest, data, doc)
        st = dest.stat()
        return Revision(dest, len(data), digest, _identity(st), recovery)


def save(path, doc, previous=None, *, save_as=False):
    """Save As is create-only. A normal overwrite requires its prior revision."""
    dest = local_path(path)
    if previous is not None and previous.recovery:
        raise Conflict(CHANGED)
    return _commit(dest, doc, None if save_as else previous, False)


def _recovery_path(path):
    folder = local_path(data_root() / 'recovery')
    original = Path(path)
    p = local_path(path)
    if (original.is_symlink() or p.parent != folder or
            not re.fullmatch(r'[0-9a-f]{32}\.pathadin\.json', p.name)):
        raise Conflict(CHANGED)
    return p


def save_recovery(path, doc, previous=None):
    """If the recovery file changed, leave it in place and start a fresh copy."""
    try:
        p = _recovery_path(path)
        if previous is not None and not previous.recovery:
            raise Conflict(CHANGED)
        return p, _commit(p, doc, previous, True)
    except Conflict:
        p = _recovery_path(data_root() / 'recovery' / (ws.uid() + '.pathadin.json'))
        return p, _commit(p, doc, None, True)


def discard_recovery(path, previous):
    """Remove only an unchanged recovery file created by this window."""
    if previous is None or not previous.recovery:
        return False
    try:
        dest = _recovery_path(path)
        with _writer(dest.parent):
            _check(dest, previous)
            dest.unlink()
            return True
    except (OSError, ValueError):
        # A failed cleanup leaves an extra recoverable copy. Never force it.
        return False
