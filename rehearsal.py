"""Synthetic, loopback-only release rehearsal; not the production client."""

import hashlib
import http.server
import json
import os
import threading
import urllib.request

marker = os.environ.pop("FALLBACK_CANARY", "")
if not marker.startswith("rehearsal-") or len(marker) < 48:
    raise SystemExit("Missing disposable rehearsal environment marker.")

reports = {"zh-Hans": "fixture Chinese", "en": "fixture English"}
payload = json.dumps({"reports": reports}, sort_keys=True).encode()
ident = hashlib.sha256(payload).hexdigest()
results = {}


class API(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path != "/fixture/imports" or self.headers.get("Authorization") != "Bearer " + marker:
            return self.reply(403, {})
        if raw != payload:
            return self.reply(400, {})
        results.setdefault(ident, json.loads(raw)["reports"])
        self.reply(202, {"id": ident})

    def do_GET(self):
        parts = self.path.strip("/").split("/")
        if parts == ["fixture", "imports", ident] and ident in results:
            return self.reply(200, {"status": "complete", "published": len(results[ident])})
        if len(parts) == 3 and parts[:2] == ["fixture", "current"] and parts[2] in results.get(ident, {}):
            return self.reply(200, {"markdown": results[ident][parts[2]], "revision": ident})
        self.reply(404, {})


def run():
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), API) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:" + str(server.server_port)
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def request(path, data=None, token=None):
            headers = {"Authorization": "Bearer " + token} if token is not None else {}
            with client.open(urllib.request.Request(base + path, data, headers), timeout=3) as response:
                return json.load(response)

        try:
            doc = request("/fixture/imports", payload, marker)
            duplicate = request("/fixture/imports", payload, marker)
            assert doc == duplicate == {"id": ident} and len(results) == 1
            assert request("/fixture/imports/" + ident) == {"status": "complete", "published": 2}
            for lang, expected in reports.items():
                assert request("/fixture/current/" + lang) == {"markdown": expected, "revision": ident}
        finally:
            server.shutdown()
            thread.join()
    print("Rehearsal passed: protected marker, idempotent submit, terminal result, and two reader responses.")


if __name__ == "__main__":
    run()
