"""Opens a fresh customer chat for a random shipment. The app must be running."""
import random, sys, webbrowser, httpx, tms
APP = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
key = httpx.post(tms.BASE + "/v1/sandbox/tenants", json={"name": "chat"}, timeout=30).json()["api_key"]
r = tms.request(key, "GET", "/v1/ndr?status=open&per_page=50"); r.raise_for_status()
ndr = random.choice(r.json()["data"])
c = httpx.post(APP + "/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": key}, timeout=200)
c.raise_for_status()
url = f"{APP}/chat/{c.json()['conversation_id']}"
print(ndr["brand"], ndr["reason_code"], url)
webbrowser.open(url)
