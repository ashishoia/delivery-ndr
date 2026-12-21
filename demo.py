"""Drives the running app end to end against the mock TMS."""
import httpx
APP, TMS = "http://127.0.0.1:8000", "http://127.0.0.1:9000"
key = httpx.post(TMS + "/v1/sandbox/tenants", json={"name": "demo"}).json()["api_key"]
r = httpx.post(APP + "/api/eval/conversations", json={"awb": "DLVSAMPLE100000", "tms_api_key": key}, timeout=200).json()
print(r)
for text in ["Deliver tomorrow evening", "Yes"]:
    print(text, "->", httpx.post(f"{APP}/api/eval/conversations/{r['conversation_id']}/messages", json={"text": text}, timeout=200).json())
print("TMS writes:", httpx.get(TMS + "/debug/writes").json())
