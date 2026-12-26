import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import threading
import webbrowser
import time
from dotenv import load_dotenv
import uvicorn


class WorkspaceBusy(RuntimeError):
    pass


@contextmanager
def workspace_lock(directory):
    """Reserve this data folder before importing any module that recovers jobs."""
    directory.mkdir(parents=True,exist_ok=True)
    # Keep one stable file. OS locks release on process exit, even after a crash.
    with (directory / '.pathadin.lock').open('a+b') as handle:
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise WorkspaceBusy('Cannot lock the data folder. Check whether Pathadin is already running.') from exc
        yield


def startup_page(slide_path=None, viewer=False):
    if not slide_path:
        return '/' if viewer else '/protocols'
    from fastapi import HTTPException
    from pathadinai.app import OpenInput, open_slide
    try:
        info = open_slide(OpenInput(path=str(slide_path)))
    except (HTTPException, OSError, ValueError):
        print('Unable to open the selected file. Check the slide in the viewer and try again.', flush=True)
        return '/?open_failed=1'
    # Keep workstation paths and file names out of the browser URL.
    return '/?slide=' + info['id']


def serve(args, listener):
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config('pathadinai.app:app',host='127.0.0.1',port=port,log_level='info',access_log=False))
    def show_viewer():
        while not server.started:
            time.sleep(.15)
        page = startup_page(args.slide, args.viewer)
        if not args.no_browser:
            webbrowser.open(f'http://127.0.0.1:{port}{page}')
    if not args.no_browser or args.slide:
        threading.Thread(target=show_viewer, daemon=True).start()
    server.run(sockets=[listener])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8768)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--viewer',action='store_true',help='Start in the slide viewer')
    parser.add_argument('slide',nargs='?',type=Path,help='Local slide to open in the viewer')
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    load_dotenv(base/'.env')
    data = Path(os.environ.get('PATHADINAI_DATA',str(base/'data')))
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        if os.name == 'nt':
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        else:
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:
            listener.bind(('127.0.0.1',args.port))
            listener.listen()
        except (OSError,OverflowError) as exc:
            parser.error(f'Cannot use local port {args.port}. Check for another running instance. ({exc})')
        try:
            with workspace_lock(data):
                serve(args,listener)
        except WorkspaceBusy as exc:
            parser.error(str(exc))
