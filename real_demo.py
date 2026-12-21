"""One write test on the real sandbox. The app must be running WITHOUT TMS_URL set."""
import json, httpx, tms
from real_check import hide  # note: importing also re-runs the read-only check

APP = "http://127.0.0.1:8000"
key = httpx.post(tms.BASE + "/v1/sandbox/tenants", json={"name": "ndr-demo"}, timeout=30).json()["api_key"]
awb = tms.request(key, "GET", "/v1/ndr?status=open&page=1&per_page=1").json()["data"][0]["awb"]
print("testing", awb)

def post(path, body):
    r = httpx.post(APP + path, json=body, timeout=200)
    if r.status_code != 200: raise SystemExit(f"app returned {r.status_code}: check the app window")
    return r.json()

r = post("/api/eval/conversations", {"awb": awb, "tms_api_key": key})
print(r["messages"])
for text in ["Deliver tomorrow evening", "Yes"]:
    print(text, "->", post(f"/api/eval/conversations/{r['conversation_id']}/messages", {"text": text}))

shipment = tms.request(key, "GET", f"/v1/shipments/{awb}").json()
print("REAL TMS shows:", json.dumps(hide(shipment))[:2000])
