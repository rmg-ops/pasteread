#!/usr/bin/env python3
"""PasteRead counter service v2 — one integer, persisted in the repo.

Bob's free-persistence route (ruled 2026-12-14 ~22:36 MST): NO new
accounts, NO paid tier. This service runs on Render's FREE tier under
the same Render account as the PasteRead site, and the count persists
in the GitHub repo Bob already owns (rmg-ops/pasteread) — a counts
file in the repo, written through the GitHub API. The free tier's
ephermal filesystem is never trusted with the number.

How it works:
  * On start/wake the service reads the counts file from the repo
    (GET contents) and holds the count in memory.
  * Each use is a +1 in memory only — no write per hit.
  * A background flusher writes the count back to the repo in
    batches: every FLUSH_EVERY_N hits or every FLUSH_EVERY_S
    seconds, whichever comes first (defaults 25 hits / 120 s,
    checked every 5 s). One API write per batch, so repo history
    gains roughly one small commit per 25 uses.
  * A spin-down or crash therefore loses at most the unflushed
    tail: under the defaults, fewer than 25 hits (plus whatever
    lands in one 5 s check interval). On SIGTERM the service
    attempts a final flush before exiting (best effort; a hard
    kill cannot run it — that tail loss is the design's price,
    measured in test_counter_v2.py).

Zero retention, absolute — same discipline as v1:
  * The repo file holds ONE integer: {"uses": N}. Nothing else is
    ever written anywhere.
  * No IPs, no user agents, no cookies, no request logs (log_message
    is a no-op), request bodies are read and discarded unread.
  * The GitHub token is read from the environment and never logged,
    never printed, never written to disk by this service.

Endpoints (the V3 page's contract, unchanged):
  GET  /counts        -> {"uses": N}   (read-only)
  POST /hit/uses      -> +1, returns {"uses": N}
  GET  /healthz       -> {"ok": true}
  (POST /hit/disagreeances is retired — Bob's ruling 2026-12-14
  ~22:33 MST removed the community block; it returns 404.)

Configuration (environment):
  PORT            Render sets it (default 8787)
  GITHUB_TOKEN    Fine-grained PAT, Contents read/write on the one
                  repo ONLY. Lives solely in the Render service's
                  environment. Never commit it, never put it in the
                  page. (Described in WIRE-IN.md; created by Bob.)
  GITHUB_REPO     default "rmg-ops/pasteread"
  COUNTS_PATH     default "counter/counts.json" (path in the repo)
  GITHUB_API      default "https://api.github.com" (tests override)
  FLUSH_EVERY_N   default 25     FLUSH_EVERY_S  default 120
  FLUSH_CHECK_S   default 5

Dependencies: Python 3 standard library only.
"""

import base64
import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8787"))
TOKEN = os.environ.get("GITHUB_TOKEN", "")
REPO = os.environ.get("GITHUB_REPO", "rmg-ops/pasteread")
COUNTS_PATH = os.environ.get("COUNTS_PATH", "counter/counts.json")
API = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
FLUSH_N = int(os.environ.get("FLUSH_EVERY_N", "25"))
FLUSH_S = float(os.environ.get("FLUSH_EVERY_S", "120"))
CHECK_S = float(os.environ.get("FLUSH_CHECK_S", "5"))
API_TIMEOUT = 10

_state_lock = threading.Lock()
_flush_lock = threading.Lock()
_base = 0            # value known persisted in the repo
_pending = 0         # hits since _base
_sha = None          # blob sha of the repo file (None = not present)
_loaded = False      # a repo read (or confirmed 404) has succeeded
_last_flush_ok = time.monotonic()


def total():
    with _state_lock:
        return _base + _pending


# ----------------------------------------------------------------
# GitHub contents API (stdlib urllib). The token goes in the
# Authorization header only — it is never logged or printed.
# ----------------------------------------------------------------

def _api(method, path, payload=None):
    url = f"{API}/repos/{REPO}/contents/{path}"
    data = None
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "pasteread-counter",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = {}
        return e.code, body


def _repo_read():
    """Return (uses, sha) from the repo, or None on transient failure.
    A 404 is a success case: the file does not exist yet -> (0, None)."""
    status, body = _api("GET", COUNTS_PATH)
    if status == 404:
        return 0, None
    if status != 200:
        return None
    try:
        raw = base64.b64decode(body["content"]).decode("utf-8")
        return int(json.loads(raw).get("uses", 0)), body.get("sha")
    except Exception:
        return None


def load_from_repo():
    """Merge the repo value into memory. Hits counted before the
    first successful load are all new, so they stay as pending on
    top of whatever the repo already holds."""
    global _base, _sha, _loaded
    got = _repo_read()
    if got is None:
        return False
    value, sha = got
    with _state_lock:
        if value > _base:
            _base = value
        _sha = sha
        _loaded = True
    return True


def flush():
    """Write base+pending back to the repo. Returns True on success.
    Never writes before a successful load — an unloaded service must
    not clobber a repo value it has never seen."""
    global _base, _pending, _sha, _last_flush_ok
    with _flush_lock:
        with _state_lock:
            if not _loaded or _pending <= 0:
                return True
            snap_base, snap_pending, snap_sha = _base, _pending, _sha
        snap_total = snap_base + snap_pending
        content = base64.b64encode(
            json.dumps({"uses": snap_total}).encode("utf-8")).decode("ascii")
        payload = {"message": f"PasteRead counter: uses {snap_total}",
                   "content": content}
        if snap_sha:
            payload["sha"] = snap_sha
        status, body = _api("PUT", COUNTS_PATH, payload)
        if status in (200, 201):
            new_sha = (body.get("content") or {}).get("sha")
            with _state_lock:
                _pending -= snap_pending
                _base = snap_total
                if new_sha:
                    _sha = new_sha
            _last_flush_ok = time.monotonic()
            return True
        if status in (409, 422):
            # Sha moved under us (another writer / manual edit):
            # re-read, adopt the repo value as the base, retry once.
            got = _repo_read()
            if got is not None:
                value, sha = got
                with _state_lock:
                    if value > _base:
                        _base = value
                    _sha = sha
                return flush_locked_retry()
            return False
        print(f"counter: flush failed (HTTP {status}); will retry",
              file=sys.stderr, flush=True)
        return False


def flush_locked_retry():
    """Second half of flush()'s conflict path (flush lock held)."""
    global _base, _pending, _sha, _last_flush_ok
    with _state_lock:
        if _pending <= 0:
            return True
        snap_base, snap_pending, snap_sha = _base, _pending, _sha
    snap_total = snap_base + snap_pending
    content = base64.b64encode(
        json.dumps({"uses": snap_total}).encode("utf-8")).decode("ascii")
    payload = {"message": f"PasteRead counter: uses {snap_total}",
               "content": content}
    if snap_sha:
        payload["sha"] = snap_sha
    status, body = _api("PUT", COUNTS_PATH, payload)
    if status in (200, 201):
        new_sha = (body.get("content") or {}).get("sha")
        with _state_lock:
            _pending -= snap_pending
            _base = snap_total
            if new_sha:
                _sha = new_sha
        _last_flush_ok = time.monotonic()
        return True
    print(f"counter: flush retry failed (HTTP {status}); will retry",
          file=sys.stderr, flush=True)
    return False


def loader_loop():
    while True:
        with _state_lock:
            done = _loaded
        if done:
            return
        if load_from_repo():
            print(f"counter: loaded uses={total()} from repo", flush=True)
            return
        time.sleep(10)


def flusher_loop():
    while True:
        time.sleep(CHECK_S)
        with _state_lock:
            pending, loaded = _pending, _loaded
        if loaded and pending > 0 and (
                pending >= FLUSH_N
                or time.monotonic() - _last_flush_ok >= FLUSH_S):
            flush()


# ----------------------------------------------------------------
# HTTP surface — identical discipline to v1.
# ----------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PasteReadCounter/2.0"

    def log_message(self, format, *args):
        # Zero retention: no request log, ever.
        pass

    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/counts", "/"):
            self._send_json(200, {"uses": total()})
        elif path == "/healthz":
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 0:
            self.rfile.read(length)
        path = self.path.split("?", 1)[0]
        if path == "/hit/uses":
            global _pending
            with _state_lock:
                _pending += 1
                now_total = _base + _pending
            self._send_json(200, {"uses": now_total})
        else:
            self._send_json(404, {"error": "not found"})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)

    def _sigterm(_signum, _frame):
        def _bye():
            try:
                flush()
            except Exception:
                pass
            server.shutdown()
        threading.Thread(target=_bye, daemon=True).start()

    signal.signal(signal.SIGTERM, _sigterm)
    threading.Thread(target=loader_loop, daemon=True).start()
    threading.Thread(target=flusher_loop, daemon=True).start()
    print(f"pasteread-counter v2 listening on :{PORT}, repo={REPO}, "
          f"counts_path={COUNTS_PATH}, flush every {FLUSH_N} hits "
          f"or {FLUSH_S:.0f}s", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
