import json, sys, collections as C, core
n, ok = C.Counter(), C.Counter()
for line in open(sys.argv[1]):
    x = json.loads(line); g = x["gold"]; c = {"lang": x["language"]}; got = {"action": "no_reply"}; written = None
    for t in x["customer_turns"]:
        u = core.understand(t); _, w = core.step(c, t); written = w or written
        if not core.is_yes(t): got = u
    got = written or got
    keys = [k for k in ("action", "day_offset", "slot", "line1", "landmark", "pincode") if k in g]
    n[g["action"]] += 1; ok[g["action"]] += all(got.get(k) == g[k] for k in keys)
for a in n: print(f"{a:16}{ok[a]}/{n[a]}")
print("total", sum(ok.values()), "/", sum(n.values()))
