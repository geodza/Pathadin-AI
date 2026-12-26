import argparse
from pathlib import Path
import threading
import webbrowser
import time
import uvicorn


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


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8768)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--viewer',action='store_true',help='Start in the slide viewer')
    parser.add_argument('slide',nargs='?',type=Path,help='Local slide to open in the viewer')
    args = parser.parse_args()
    server = uvicorn.Server(uvicorn.Config('pathadinai.app:app',host='127.0.0.1',port=args.port,log_level='info',access_log=False))
    def show_viewer():
        while not server.started:
            time.sleep(.15)
        page = startup_page(args.slide, args.viewer)
        if not args.no_browser:
            webbrowser.open(f'http://127.0.0.1:{args.port}{page}')
    if not args.no_browser or args.slide:
        threading.Thread(target=show_viewer, daemon=True).start()
    server.run()
