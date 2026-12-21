"""Local stand-in for the TMS. Paths follow the sandbox docs; response shapes are assumed.
Run: python mock_tms.py   (env: FAIL=0.1 LOSE=0.1 PORT=9000)"""
import json, os, random, re, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
FAIL, LOSE = float(os.getenv("FAIL", "0.1")), float(os.getenv("LOSE", "0.1"))
EVENTS = [json.loads(l) for l in open(os.getenv("EVENTS", "ndr_events.jsonl"), encoding="utf-8")]
PINS = {e["address"]["pincode"] for e in EVENTS}  # "served" = seen in the data
CALLS, SEEN, WRITES = {}, set(), []

class H(BaseHTTPRequestHandler):
    def send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def guard(self):
        key = self.headers.get("Authorization", "")
        if not key.startswith("Bearer "): return self.send(401, {"error": "no key"})
        q = [t for t in CALLS.get(key, []) if time.time() - t < 60]
        CALLS[key] = q + [time.time()]
        if len(q) >= 30: return self.send(429, {"error": "rate limit"})
        if random.random() < FAIL: return self.send(500, {"error": "random"})
        return key

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/debug/writes": return self.send(200, WRITES)
        if not self.guard(): return
        if url.path == "/v1/ndr":
            p = max(int(parse_qs(url.query).get("page", ["1"])[0]), 1)
            awb = parse_qs(url.query).get("awb")
            found = [e for e in EVENTS if not awb or e["awb"] == awb[0]]
            return self.send(200, {"data": found[(p - 1) * 50:p * 50], "next_page": p + 1 if len(found) > p * 50 else None})
        if url.path.startswith("/v1/pincodes/"):
            return self.send(200 if url.path.split("/")[-1] in PINS else 404, {})
        self.send(404, {})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/v1/sandbox/tenants": return self.send(201, {"api_key": uuid.uuid4().hex})
        key = self.guard()
        if not key: return
        if not re.fullmatch(r"/v1/shipments/[^/]+/(reattempt|address|payment-mode|rto|opt-out)", self.path):
            return self.send(404, {})
        idem = self.headers.get("Idempotency-Key")
        if not idem or (key, idem) not in SEEN:
            SEEN.add((key, idem)); WRITES.append({"path": self.path, "body": json.loads(body or b"{}")})
        if random.random() < LOSE: self.close_connection = True; return  # applied, reply lost
        self.send(200, {"ok": True})

ThreadingHTTPServer(("127.0.0.1", int(os.getenv("PORT", "9000"))), H).serve_forever()
