import hashlib, hmac, json, os, random, sqlite3, statistics, threading, time, uuid
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse, RedirectResponse
import core, tms

app, lock = FastAPI(), threading.RLock()  # run ONE worker: the lock is per process
db = sqlite3.connect(os.getenv("DB", "ndr.db"), check_same_thread=False)
db.executescript("""create table if not exists conv(id text primary key, state text);
create table if not exists optout(phone text primary key);
create table if not exists timeline(cid text, at real, event text);""")
ADMIN, KEY = os.getenv("ADMIN_TOKEN"), os.getenv("TMS_API_KEY")
REMIND = int(os.getenv("REMIND_SECONDS", "900"))
KEYS = {}  # keys supplied by the test hooks; memory only, never written to the database
def key_for(i, c):
    """A conversation opened with its own key may use only that key. After a restart it fails closed
    (flagged for the desk) rather than writing into a different tenant with the default key."""
    return KEYS.get(i) if c.get("own_key") else KEY

PEPPER = os.getenv("PHONE_PEPPER", "")
if not PEPPER: print("WARNING: PHONE_PEPPER is not set, so phone hashes can be guessed. Set it in production.")
def h(s): return hmac.new(PEPPER.encode() or b"dev-only", s.encode(), hashlib.sha256).hexdigest()
if os.getenv("WEB_CONCURRENCY", "1") != "1": print("WARNING: run ONE worker; locks, keys and reminders live inside one process")
def log(i, who, text):
    if who == "customer" and core.understand(text)["action"] == "address_update": text = "[address shared]"
    db.execute("insert into timeline values(?,?,?)", (i, time.time(), f"{who}: {core.mask(text)}"))
def save(i, c): db.execute("replace into conv values(?,?)", (i, json.dumps(c))); db.commit()
def load(i):
    r = db.execute("select state from conv where id=?", (i,)).fetchone()
    if not r: raise HTTPException(404)
    return json.loads(r[0])
def opted(c): return db.execute("select 1 from optout where phone=?", (c["phone"],)).fetchone()

def open_conv(key, ndr, own=False):
    i = uuid.uuid5(uuid.NAMESPACE_URL, h(key) + ndr["ndr_id"]).hex  # one per NDR
    if own: KEYS[i] = key
    with lock:
        phone = h(ndr["customer"]["phone"])
        if opted({"phone": phone}): return None, []
        l = "en"
        text = core.opening(l, ndr) + " " + core.LANG_ASK
        row = db.execute("select state from conv where id=?", (i,)).fetchone()
        fresh = not row or not json.loads(row[0]).get("talked")  # a repeated start gets the same reply until the customer answers
        if not row:
            log(i, "agent", text)
            save(i, {"lang": l, "own_key": own, "phone": phone, "status": "open", "start": time.time(), "last": time.time(),
                     "ndr": {**{k: ndr[k] for k in ("ndr_id", "awb", "brand")}, "city": ndr.get("address", {}).get("city", ""), "reason_code": ndr.get("reason_code"), "items": ndr.get("items", [])}})
    return i, ([{"text": text}] if fresh else [])

LABELS = {"en": ("Status", "Next attempt", "No attempt is scheduled yet. Send a day and slot.", "Order", "Reply ONLINE and we'll send a payment link."),
          "hinglish": ("Status", "Agla attempt", "Abhi koi attempt schedule nahi hai. Din aur time bhejein.", "Order", "ONLINE likhein, hum payment link bhejenge."),
          "hi": ("स्थिति", "अगला प्रयास", "अभी कोई प्रयास तय नहीं है। दिन और समय भेजें।", "ऑर्डर", "ONLINE लिखें, हम पेमेंट लिंक भेजेंगे।"),
          "ta": ("நிலை", "அடுத்த முயற்சி", "இன்னும் முயற்சி திட்டமிடப்படவில்லை. நாள், நேரம் அனுப்புங்கள்.", "ஆர்டர்", "ONLINE என அனுப்புங்கள், பணம் செலுத்தும் இணைப்பு அனுப்புவோம்.")}

def lookup_reply(kind, c, key):
    L = LABELS[c["lang"]]; fallback = core.HOLD[c["lang"]]
    try:
        s = tms.request(key, "GET", f"/v1/shipments/{c['ndr']['awb']}") if key else None
        if not s or not s.is_success: return fallback
        s = s.json()
    except RuntimeError: return fallback
    if kind == "payment_info":
        return f"{L[3]}: {s.get('payment_mode')} ₹{s.get('cod_amount')}. " + (L[4] if s.get("payment_mode") == "COD" else "")
    n = s.get("next_attempt")
    return f"{L[0]}: {str(s.get('status', '')).replace('_', ' ').title()}. " + (f"{L[1]}: {n['date']} {n['slot']}." if n else L[2])

def receive(i, text):
    with lock:
        c = load(i); log(i, "customer", text); c["last"] = time.time(); c["talked"] = True
        u = core.understand(text); reply = action = None
        if c["status"] != "takeover" or u["action"] == "opt_out":
            reply, action = core.step(c, text)
        look = c.pop("lookup", None)
        if look:
            reply = lookup_reply(look, c, key_for(i, c))
        if c.pop("flag", None): c["status"] = "needs_ops"; log(i, "system", "flagged for the desk")
        if action:
            a = action["action"]
            if a == "opt_out": db.execute("insert or ignore into optout values(?)", (c["phone"],)); db.commit()
            try: ok = tms.write(key_for(i, c), c["ndr"], action) if key_for(i, c) else False
            except RuntimeError: ok = False
            if ok == "bad_pin":  # not served: reopen and ask again
                c.update(closed=False, partial=action)
                reply = core.ASK_PIN[c["lang"]]; log(i, "agent", reply); save(i, c)
                return [{"text": reply}]
            log(i, "system", f"write {a}: {'ok' if ok else 'FAILED'}")
            c["status"] = {"opt_out": "opted_out", "rto": "rto"}.get(a, "rescued") if ok else "needs_ops"
            c["end"] = time.time(); c["outcome"] = c["status"]
            if not ok and a != "opt_out": reply = core.SAY[c["lang"]][4]
        elif c.get("closed") and c["status"] == "open": c["status"] = "closed"
        if reply: log(i, "agent", reply)
        save(i, c)
    return [{"text": reply}] if reply else []

if os.getenv("EVAL_HOOKS") == "1":
    @app.post("/api/eval/conversations")
    def start(b: dict):
        ndr = tms.find_ndr(b["tms_api_key"], b["awb"])
        if not ndr: raise HTTPException(404, "No NDR for that AWB")
        i, m = open_conv(b["tms_api_key"], ndr, own=True)
        return {"conversation_id": i, "messages": m}

    @app.post("/api/eval/conversations/{i}/messages")
    def message(i: str, b: dict): return {"messages": receive(i, b["text"])}

if os.getenv("DEMO") == "1":  # public test link: sandbox data only
    LAST = [0.0]
    @app.get("/demo")
    def demo():
        if time.time() - LAST[0] < 5: raise HTTPException(429, "Please wait a few seconds and retry")
        LAST[0] = time.time()
        try:
            key = tms.httpx.post(tms.BASE + "/v1/sandbox/tenants", json={"name": "web-demo"}, timeout=30).json()["api_key"]
            r = tms.request(key, "GET", "/v1/ndr", params={"status": "open", "per_page": 50}); r.raise_for_status()
            for ndr in random.sample(tms.rows(r.json()), 5):
                i, _ = open_conv(key, ndr, own=True)
                if i: return RedirectResponse(f"/chat/{i}", status_code=303)  # None means opted out
        except Exception as e: print("demo failed:", type(e).__name__)
        raise HTTPException(503, "Sandbox unavailable, please retry")

def thread(i):
    return [{"at": a, "text": e} for a, e in db.execute("select at,event from timeline where cid=? order by at", (i,))]
def admin(t):
    if not ADMIN or not hmac.compare_digest((t or "").encode(), ADMIN.encode()): raise HTTPException(401)

@app.get("/api/chat/{i}")
def chat(i: str):
    with lock: load(i); return [m for m in thread(i) if not m["text"].startswith("system")]
@app.post("/api/chat/{i}")
def chat_send(i: str, b: dict): return receive(i, str(b["text"])[:1000])

@app.get("/api/chat/{i}/details")
def details(i: str):
    """Personal data is read live from the TMS and never stored or logged."""
    with lock: c = load(i)
    n, key = c["ndr"], key_for(i, c)
    out = {"Order": {"Brand": n["brand"], "Tracking no.": n["awb"], "Items": ", ".join(x["name"] for x in n.get("items", []))},
           "Customer": {}, "Status": {"Chat": c["status"].replace("_", " ")}}
    if not key: return out
    try:
        s = tms.request(key, "GET", f"/v1/shipments/{n['awb']}")
        if s.is_success:
            s = s.json(); a = s.get("address", {}); nxt = s.get("next_attempt") or {}
            out["Order"]["Payment"] = f"{s.get('payment_mode')} ₹{s.get('cod_amount')}"
            out["Customer"]["Address"] = ", ".join(str(a[k]) for k in ("line1", "city", "pincode") if a.get(k))
            out["Status"]["Shipment"] = str(s.get("status", "")).replace("_", " ").title()
            if nxt: out["Status"]["Next attempt"] = f"{nxt.get('date')} {nxt.get('slot')}"
        r = tms.request(key, "GET", "/v1/ndr", params={"awb": n["awb"]})
        if r.is_success:
            for e in tms.rows(r.json())[:1]:
                who = e.get("customer", {})
                out["Customer"].update(Name=who.get("name"), Phone="••••••" + str(who.get("phone", ""))[-4:])
    except RuntimeError: out["Status"]["Note"] = "Order system is busy. Try again shortly."
    return out

@app.get("/api/admin")
def overview(x_token: str = Header(None)):
    admin(x_token)
    with lock:
        rows = [{"id": i, **json.loads(s)} for i, s in db.execute("select * from conv")]
    n = lambda o: sum(r.get("outcome") == o for r in rows)
    final = [r for r in rows if r.get("outcome") in ("rescued", "rto")]  # a decision about the parcel was made
    return {"metrics": {"contacted": len(rows), "rescued": n("rescued"), "rescued_pct": round(100 * n("rescued") / len(rows), 1) if rows else 0,
                        "returned_rto": n("rto"), "opted_out": n("opted_out"), "write_failed": n("needs_ops"),
                        "needs_desk": sum(r["status"] == "needs_ops" and "outcome" not in r for r in rows),
                        "in_progress": sum(r["status"] in ("open", "takeover") and "outcome" not in r for r in rows),
                        "median_minutes_to_resolve": round(statistics.median([(r["end"] - r["start"]) / 60 for r in final]), 1) if final else 0},
            "rows": [{"id": r["id"], "awb": r["ndr"]["awb"], "brand": r["ndr"]["brand"], "status": r["status"]} for r in rows]}

@app.get("/api/admin/{i}")
def detail(i: str, x_token: str = Header(None)):
    admin(x_token)
    with lock: return thread(i)
@app.post("/api/admin/{i}")
def takeover(i: str, b: dict, x_token: str = Header(None)):
    admin(x_token)
    with lock:
        c = load(i)
        if opted(c): raise HTTPException(409, "Customer opted out")
        c["status"] = "takeover"
        if b.get("text"): log(i, "agent", b["text"])
        save(i, c)

def html(name): return FileResponse(os.path.join(os.path.dirname(os.path.abspath(__file__)), name))
@app.get("/")
def desk(): return html("ui.html")
@app.get("/chat/{i}")
def chat_page(i: str): return html("chat.html")

def remind():
    with lock:
        for i, s in db.execute("select * from conv").fetchall():
            c = json.loads(s)
            if c["status"] != "open" or opted(c) or time.time() - c["last"] < REMIND: continue
            if c.get("reminded"): c["status"] = "needs_ops"
            else: c["reminded"] = True; log(i, "agent", core.SAY[c["lang"]][0].format(brand=c["ndr"]["brand"]))
            c["last"] = time.time(); save(i, c)

def every(seconds, fn):
    def run():
        while True:
            try: fn()
            except Exception as e: print("job failed:", type(e).__name__)
            time.sleep(seconds)
    threading.Thread(target=run, daemon=True).start()

every(30, remind)
if os.getenv("POLL") == "1" and KEY:
    every(300, lambda: [open_conv(KEY, n) for n in tms.feed(KEY)])
