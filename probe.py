import httpx
for p in ("/", "/openapi.json"):
    r = httpx.get("https://d1koyi9gmfyw6w.cloudfront.net" + p, timeout=30)
    print(p, r.status_code, r.text[:20000])
