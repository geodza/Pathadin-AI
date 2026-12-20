import argparse
import threading
import webbrowser
import time
import uvicorn

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8766)
    parser.add_argument('--no-browser',action='store_true')
    args = parser.parse_args()
    server = uvicorn.Server(uvicorn.Config('pathadinai.app:app',host='127.0.0.1',port=args.port,log_level='info'))
    def show_viewer():
        while not server.started:
            time.sleep(.15)
        webbrowser.open(f'http://127.0.0.1:{args.port}/?workspace=local')
    if not args.no_browser:
        threading.Thread(target=show_viewer, daemon=True).start()
    server.run()
