# NDR rescue
Run: `pip install -r requirements.txt`, then `EVAL_HOOKS=1 ADMIN_TOKEN=<long secret> uvicorn app:app`.
Console at `/`, customer chat at `/chat/<conversation id>`. Tests: `python test_app.py`.
Env: TMS_API_KEY, POLL=1 (contacts every NDR in the feed), REMIND_SECONDS, DB (put on a persistent disk).
Limits: one worker; TMS paths in tms.py are unverified; no brand config; chat links are not authenticated beyond the random-looking id.

## Local mock TMS (three terminals, PowerShell, from this folder)
Copy ndr_events.jsonl here first.
1. `python mock_tms.py`
2. `$env:TMS_URL="http://127.0.0.1:9000"; $env:EVAL_HOOKS="1"; $env:ADMIN_TOKEN="local-secret"; python -m uvicorn app:app`
3. `python demo.py` (tomorrow being a Sunday is rejected by design)
