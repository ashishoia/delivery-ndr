import hashlib, json, os, random, time, httpx
BASE = os.getenv("TMS_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
# Paths and bodies follow the sandbox docs at /
PATHS = {"feed": "/v1/ndr", "pincode": "/v1/pincodes/{pin}", "opt_out": "/v1/shipments/{awb}/opt-out",
         "reattempt": "/v1/shipments/{awb}/reattempt", "address_update": "/v1/shipments/{awb}/address",
         "prepaid": "/v1/shipments/{awb}/payment-mode", "rto": "/v1/shipments/{awb}/rto"}
_calls = {}

def request(key, method, path, **kw):
    for attempt in range(5):
        q = _calls.setdefault(key, [])
        q[:] = [t for t in q if time.time() - t < 60]
        if len(q) >= 30: time.sleep(60 - (time.time() - q[0]))
        q.append(time.time())
        try:
            r = httpx.request(method, BASE + path, timeout=15, **{**kw, "headers": {"Authorization": f"Bearer {key}", **kw.get("headers", {})}})
            if r.status_code == 429: time.sleep(int(r.headers.get("Retry-After", 5))); continue
            if r.status_code < 500: return r
        except httpx.TransportError: pass
        time.sleep(2 ** attempt + random.random())
    raise RuntimeError("TMS unavailable")

def write(key, ndr, u):
    a, awb = u["action"], ndr["awb"]
    if a == "address_update":
        r = request(key, "GET", PATHS["pincode"].format(pin=u["pincode"]))
        if r.status_code != 200 or r.json().get("serviceable") is False: return "bad_pin"
        body = {"line1": u["line1"], "landmark": u["landmark"], "city": ndr.get("city", ""), "pincode": u["pincode"]}
    elif a == "reattempt": body = {"date": u["date"], "slot": u["slot"], "note": u.get("note") or "confirmed on chat"}
    elif a == "prepaid": body = {"mode": "prepaid"}
    elif a == "rto": body = {"reason": "customer cancelled on chat"}
    else: body = {}
    # same intent gives same key, so a retry after a lost response cannot double-book
    idem = hashlib.sha256(json.dumps([ndr["ndr_id"], a, body], sort_keys=True).encode()).hexdigest()
    return request(key, "POST", PATHS[a].format(awb=awb), json=body, headers={"Idempotency-Key": idem}).is_success

def rows(body):
    if isinstance(body, list): return body
    for k in ("data", "items", "events", "results"):
        if k in body: return body[k]
    return [body] if "awb" in body else []

def feed(key, **params):
    """Open NDRs, following next_page until it is null."""
    page = 1
    while page:
        r = request(key, "GET", PATHS["feed"], params={"status": "open", "per_page": 50, **params, "page": page}); r.raise_for_status()
        body = r.json(); yield from rows(body)
        page = body.get("next_page") if isinstance(body, dict) else None

def find_ndr(key, awb):
    return next((e for e in feed(key, awb=awb) if e["awb"] == awb), None)
