#!/usr/bin/env python3
"""Wait for a web request, then run reload.sh.

Other systems can use this to say "there's new data". It needs no extra packages:

    RELOAD_TOKEN=a-long-secret python3 webhook.py

It only listens on this computer. To let other computers use it, put it behind a
web server that provides HTTPS, so nobody can read the token on the way.
"""

import hmac
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Anyone who knows this can start a reload, so make it long and random.
TOKEN = os.environ["RELOAD_TOKEN"]
if not TOKEN:
    raise SystemExit("RELOAD_TOKEN is empty")
PORT = int(os.environ.get("WEBHOOK_PORT", "9000"))
SCRIPT = Path(__file__).resolve().with_name("reload.sh")

# A flag that says "someone asked for a reload".
reload_wanted = threading.Event()


def reload_when_asked():
    """Run in the background, doing one reload at a time."""
    while True:
        reload_wanted.wait()
        # Lower the flag first. If another request arrives during this reload, it
        # raises the flag again and we reload once more. Ten requests during one
        # reload still only cause one more.
        reload_wanted.clear()
        result = subprocess.run([SCRIPT])
        print("Reload finished" if result.returncode == 0 else "Reload FAILED", flush=True)


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # don't wait forever for a slow or broken request

    def do_POST(self):
        # Check the secret. compare_digest avoids giving away clues about it
        # through how long the comparison takes.
        sent = self.headers.get("Authorization", "")
        if not hmac.compare_digest(sent.encode(), f"Bearer {TOKEN}".encode()):
            self.send_error(401)
        elif self.path != "/reload":
            self.send_error(404)
        else:
            reload_wanted.set()
            # Loading can take a long time, so answer now instead of making the
            # caller wait. 202 means "accepted, but not finished yet".
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()


threading.Thread(target=reload_when_asked, daemon=True).start()
print(f"Waiting for requests on port {PORT}", flush=True)
ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
