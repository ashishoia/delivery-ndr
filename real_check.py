"""Read-only look at the real sandbox. Personal fields are hidden so the output is safe to share."""
import json, tms
def hide(x):
    if isinstance(x, dict): return {k: "[hidden]" if k in ("phone", "name", "customer_name", "line1", "landmark", "api_key", "key") else hide(v) for k, v in x.items()}
    return [hide(v) for v in x] if isinstance(x, list) else x

t = tms.httpx.post(tms.BASE + "/v1/sandbox/tenants", json={"name": "ndr-check"}, timeout=30).json()
print("tenant fields:", list(t))
key = t.get("api_key") or t.get("key")
for path in ("/v1/ndr?status=open&page=1&per_page=1", "/v1/pincodes/400013", "/v1/pincodes/999999", "/v1/shipments/DLVSAMPLE100000"):
    r = tms.request(key, "GET", path)
    print(path, r.status_code, json.dumps(hide(r.json()))[:1500])
