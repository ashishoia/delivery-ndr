import hashlib, json, os, random, threading, time, httpx
BASE = os.getenv("TMS_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
# Paths and bodies follow the sandbox docs at /
PATHS = {"feed": "/v1/ndr", "pincode": "/v1/pincodes/{pin}", "opt_out": "/v1/shipments/{awb}/opt-out",
         "reattempt": "/v1/shipments/{awb}/reattempt", "address_update": "/v1/shipments/{awb}/address",
         "prepaid": "/v1/shipments/{awb}/payment-mode", "rto": "/v1/shipments/{awb}/rto"}
LIMIT, _calls, _lock = 30, {}, threading.Lock()

def _take_slot(key):
    """Reserve one of the 30 requests per minute. The check and the reservation happen under one lock,
    and after sleeping we loop and check again, so threads cannot slip past the limit."""
    while True:
        with _lock:
            now = time.time()
            q = _calls[key] = [t for t in _calls.get(key, []) if now - t < 60]
            if len(q) < LIMIT: q.append(now); return
            wait = 60 - (now - q[0]) + 0.05
        time.sleep(wait)

def _retry_after(r, default=5):
    try: return min(max(float(r.headers.get("Retry-After", default)), 1), 60)
    except (TypeError, ValueError): return default  # missing, empty or malformed header

def _json(r):
    try: return r.json()
    except ValueError: return None

def request(key, method, path, **kw):
    """GETs are retried. A POST is retried only if it carries an Idempotency-Key, because without one a retry could double-book."""
    safe = method == "GET" or "Idempotency-Key" in (kw.get("headers") or {})
    for attempt in range(5 if safe else 1):
        _take_slot(key)
        try:
            r = httpx.request(method, BASE + path, timeout=15, **{**kw, "headers": {"Authorization": f"Bearer {key}", **(kw.get("headers") or {})}})
            if r.status_code == 429: time.sleep(_retry_after(r)); continue
            if r.status_code < 500: return r
        except httpx.TransportError: pass
        time.sleep(2 ** attempt + random.random())
    raise RuntimeError("TMS unavailable")

def check_pincode(key, pin):
    """True if serviceable, False if not. Anything unexpected raises, so a bad reply can never pass as 'serviceable'."""
    r = request(key, "GET", PATHS["pincode"].format(pin=pin))
    if r.status_code == 404: return False
    j = _json(r)
    if r.status_code == 200 and isinstance(j, dict):
        if j.get("valid") is False or j.get("serviceable") is False: return False
        if j.get("serviceable") is True: return True
    raise RuntimeError("Unexpected pincode response")

def write(key, ndr, u):
    a, awb = u["action"], ndr["awb"]
    if a == "address_update":
        if not check_pincode(key, u["pincode"]): return "bad_pin"
        body = {"line1": u["line1"], "landmark": u["landmark"], "city": ndr.get("city", ""), "pincode": u["pincode"]}
    elif a == "reattempt": body = {"date": u["date"], "slot": u["slot"], "note": u.get("note") or "confirmed on chat"}
    elif a == "prepaid": body = {"mode": "prepaid"}
    elif a == "rto": body = {"reason": "customer cancelled on chat"}
    else: body = {}
    # same intent gives same key, so a retry after a lost response cannot double-book
    idem = hashlib.sha256(json.dumps([ndr["ndr_id"], a, body], sort_keys=True).encode()).hexdigest()
    return request(key, "POST", PATHS[a].format(awb=awb), json=body, headers={"Idempotency-Key": idem}).is_success

def rows(body):
    """The list of events in a response, or an error if the shape is not recognised."""
    if isinstance(body, list): found = body
    elif isinstance(body, dict):
        found = next((body[k] for k in ("data", "items", "events", "results") if isinstance(body.get(k), list)), None)
        if found is None and "awb" in body: found = [body]
    else: found = None
    if not isinstance(found, list) or not all(isinstance(e, dict) for e in found): raise RuntimeError("Unexpected feed format")
    return found

def feed(key, **params):
    """Open NDRs, following next_page until it is null."""
    page = 1
    for _ in range(100):
        r = request(key, "GET", PATHS["feed"], params={"status": "open", "per_page": 50, **params, "page": page})
        r.raise_for_status(); body = _json(r)
        if body is None: raise RuntimeError("Feed did not return JSON")
        yield from rows(body)
        nxt = body.get("next_page") if isinstance(body, dict) else None
        if not isinstance(nxt, int) or nxt <= page: return
        page = nxt

def find_ndr(key, awb):
    return next((e for e in feed(key, awb=awb) if e.get("awb") == awb), None)
