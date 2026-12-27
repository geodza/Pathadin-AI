"""Application-level offline policy for native Pathadin. Never changes the host firewall."""
import os
import sys
import re
from pathlib import Path, PureWindowsPath

_enabled = False
_denied = 0


def _check_name(name):
    name = os.fsdecode(name)
    if not name or '\0' in name or name.strip().startswith(('//','\\\\','\\/','/\\')) or (
        re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', name.strip()) and
        not re.match(r'^[A-Za-z]:[\\/]',name.strip())
    ):
        raise ValueError('Offline mode requires a local file.')
    if os.name=='nt' and (':' in name[2:] or PureWindowsPath(name).drive.startswith('\\\\')):
        raise ValueError('Offline mode requires a local file.')


def _drive(p):
    if os.name=='nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) not in (2,3,5,6):
            raise ValueError('Choose a local disk or removable drive.')


def local_path(path):
    _check_name(path)
    p=Path(os.path.abspath(os.path.expanduser(os.fspath(path))))
    _check_name(p)
    _drive(p)
    # Inspect links before following them, including Windows directory junctions.
    if os.name=='nt':
        for parent in [*reversed(p.parents),p]:
            if parent.is_symlink() or getattr(parent,'is_junction',lambda:False)():
                target=os.readlink(parent)
                if target.startswith('\\\\?\\') and len(target)>6 and target[5]==':':
                    target=target[4:]
                _check_name(target)
                if os.path.isabs(target):
                    _drive(Path(target))
    resolved=p.resolve()
    _check_name(resolved)
    _drive(resolved)
    return resolved


def data_root():
    override=os.getenv('PATHADIN_WORKSPACE_HOME')
    if override:
        return local_path(override)
    if os.name=='nt':
        base=Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData'/'Local'))
    elif sys.platform=='darwin':
        base=Path.home()/'Library'/'Application Support'
    else:
        base=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local'/'share'))
    return local_path(base/'Pathadin Workspace')


def _audit(event,args):
    global _denied
    if event.startswith('socket.') and event in (
        'socket.connect','socket.bind','socket.getaddrinfo','socket.gethostbyname',
        'socket.gethostbyaddr','socket.getnameinfo','socket.sendto','socket.sendmsg',
        'socket.getservbyname','socket.getservbyport'):
        _denied+=1
        raise PermissionError('Network access disabled in Pathadin Workspace.')
    if event in ('open','os.listdir','os.scandir') and args and isinstance(args[0],(str,bytes)):
        value=os.fsdecode(args[0])
        if value.lstrip().startswith(('\\\\','//','\\/','/\\')):
            _denied+=1
            raise PermissionError('Network shares disabled in Pathadin Workspace.')


def enable():
    global _enabled
    if _enabled:
        return
    for key in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','GEMINI_API_KEY','GOOGLE_API_KEY','OPENSLIDE_PATH'):
        os.environ.pop(key,None)
    os.environ.update(PYTHON_DOTENV_DISABLED='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
    sys.addaudithook(_audit)
    _enabled=True


def status():
    return dict(network_guard=_enabled,blocked_requests=_denied,cloud_providers=False,
                automatic_updates=False,models='local files only',home=str(data_root()))
