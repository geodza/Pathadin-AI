"""Private Windows desktop server. The launcher owns this process over stdin."""
import base64
import http.client
import os
from pathlib import Path
import queue
import socket
import sys
import tempfile
import threading
import time


def bind_local():
    # Keep the familiar URL when possible. A port in use belongs to someone else.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", 8768))
    except OSError:
        sock.bind(("127.0.0.1", 0))
    return sock


def verify(port, token):
    # A positive reply must come from this instance, even on a busy workstation.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        for path in ("/", "/protocols"):
            connection.request("GET", path)
            response = connection.getresponse()
            if response.status != 200 or token.encode("ascii") not in response.read():
                raise RuntimeError("Unexpected server response")
    finally:
        connection.close()


def receive(commands):
    try:
        for raw in sys.stdin.buffer:
            # .NET may write an encoding preamble before the first ASCII command.
            commands.put(raw.removeprefix(b"\xef\xbb\xbf").strip())
    finally:
        # Windows closes the pipe if the launcher exits unexpectedly.
        commands.put(b"exit")


def run(home, self_test):
    try:
        from dotenv import load_dotenv
        if not self_test:
            load_dotenv(home / ".env", encoding="utf-8-sig")
        os.environ["PATHADINAI_DATA"] = str(home / "data")
        (home / "data").mkdir(parents=True, exist_ok=True)
    except OSError:
        return 13

    from launch import workspace_lock, WorkspaceBusy
    try:
        with workspace_lock(home / "data"):
            return serve(self_test)
    except WorkspaceBusy:
        return 19
    except OSError:
        return 13


def serve(self_test):
    import uvicorn
    from launch import startup_page
    try:
        listener = bind_local()
    except OSError:
        return 15
    with listener:
        from pathadinai.app import app, TOKEN
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="warning",
            access_log=False, timeout_graceful_shutdown=25))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
        thread.start()
        try:
            deadline = time.monotonic() + 60
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    return 15
                time.sleep(.05)
            try:
                verify(port, TOKEN)
            except (OSError, RuntimeError, http.client.HTTPException):
                return 16
            if self_test:
                import onnx
                import onnxruntime
                from pathadinai.isyntax_reader import reader_status
                from pathadinai.slide import OPENSLIDE_ERROR
                if (OPENSLIDE_ERROR or not reader_status()["available"]
                        or "CPUExecutionProvider" not in onnxruntime.get_available_providers()):
                    return 17
                return 0
            commands = queue.Queue()
            threading.Thread(target=receive, args=(commands,), daemon=True).start()
            print("READY", flush=True)
            while thread.is_alive():
                try:
                    command = commands.get(timeout=.5)
                except queue.Empty:
                    continue
                if command == b"exit":
                    return 0
                try:
                    if command.startswith(b"slide "):
                        path = base64.b64decode(command[6:], validate=True).decode("utf-8")
                        page = startup_page(path)
                    elif command in (b"viewer", b"protocols"):
                        page = startup_page(viewer=command == b"viewer")
                    else:
                        continue
                    if thread.is_alive():
                        os.startfile(f"http://127.0.0.1:{port}{page}")
                except (OSError, ValueError):
                    print("OPEN_FAILED", flush=True)
            return 15
        finally:
            server.should_exit = True
            thread.join()


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        with tempfile.TemporaryDirectory(prefix="Pathadin-test-") as temp:
            return run(Path(temp), True)
    return run(Path(os.environ["LOCALAPPDATA"]) / "Pathadin AI", False)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # Never pass file contents, keys or slide paths through desktop notifications.
        sys.exit(14)
