"""Serve the review pages on the LAN and save the choices made in them.

  python -I tools/review_server.py [--host 0.0.0.0] [--port 8765]   (default host: review_host in config.local.json)
Serves the review/ folder and, read-only, the generated audio for the line browser:
  GET /audio/en/<game path>.wav  ->  work/wav/...     GET /audio/ko/<game path>.wav  ->  work/ko/...
  GET /audio/cand/<id>.wav  ->  work/cands/... (line_candidates.py)
A page saves its choices with
  POST /save/<name>   (JSON body)  ->  review/choices/<name>.json
where <name> must be one of SAVE_NAMES; nothing else can be written.
"""
import argparse, functools, http.server, json, os, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (config.local.json)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, "review")
SAVE_NAMES = {"wordless", "casting", "npc_pool", "line_notes", "line_picks"}
AUDIO = {"en": os.path.join(ROOT, "work", "wav"), "ko": os.path.join(ROOT, "work", "ko"),
         "cand": os.path.join(ROOT, "work", "cands")}
MAX_BODY = 2_000_000


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self.path.startswith("/audio/"):
            return super().do_GET()
        kind, _, rel = self.path[len("/audio/"):].partition("/")
        rel = urllib.parse.unquote(rel.split("?")[0])
        base = AUDIO.get(kind)
        path = os.path.realpath(os.path.join(base, rel)) if base else ""
        if not base or not path.endswith(".wav") or not path.startswith(os.path.realpath(base) + os.sep) \
                or not os.path.isfile(path):
            return self.send_error(404)
        data = open(path, "rb").read()
        self.send_response(200); self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        name = self.path.removeprefix("/save/")
        n = int(self.headers.get("Content-Length") or 0)
        if name not in SAVE_NAMES or not 0 < n <= MAX_BODY:
            return self.send_error(403)
        try:
            data = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send_error(400)
        os.makedirs(os.path.join(REVIEW, "choices"), exist_ok=True)
        path = os.path.join(REVIEW, "choices", name + ".json")
        tmp = path + ".tmp"
        json.dump({"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "choices": data}, open(tmp, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
        self.wfile.write(b"saved")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=config.get("review_host"))
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer((a.host, a.port), functools.partial(Handler, directory=REVIEW))
    print(f"review server on http://{a.host}:{a.port}/  (serving {REVIEW})", flush=True)
    srv.serve_forever()
