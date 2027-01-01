"""Starts Semesterly and opens it in the browser. run.bat calls this."""
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

HOST = "127.0.0.1"      # local installation, never expose it on the LAN


def is_free(port):
    with socket.socket() as s:
        return s.connect_ex((HOST, port)) != 0


def is_semesterly(port):
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/", timeout=2) as page:
            return b"<title>Semesterly</title>" in page.read(2000)
    except OSError:
        return False


if __name__ == "__main__":
    ports = range(8000, 8020)
    running = next((p for p in ports if not is_free(p) and is_semesterly(p)), None)
    if running:
        print(f"Semesterly is already running at http://localhost:{running}")
        webbrowser.open(f"http://localhost:{running}")
        sys.exit()
    port = next(p for p in ports if is_free(p))
    print(f"Semesterly is starting at http://localhost:{port}\nKeep this window open. Press Ctrl+C to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{port}"]).start()
    # "run.bat dev" restarts the server whenever a Python file changes.
    uvicorn.run("app.main:app", host=HOST, port=port, log_level="warning", reload="dev" in sys.argv, reload_dirs=["app"] if "dev" in sys.argv else None)
