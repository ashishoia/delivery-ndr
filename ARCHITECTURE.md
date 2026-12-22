# Architecture

A chat agent that contacts customers after a failed cash-on-delivery attempt, fixes the problem (new slot, corrected address, prepaid, return) and writes the result back to the transport system (TMS). Staff watch every conversation on a console and can take over.

```mermaid
flowchart LR
  TMS[(TMS API)] -- NDR feed, polled --> App
  Customer[Customer chat page] <--> App
  Desk[Ops console] <--> App
  subgraph App[FastAPI app, one worker]
    Core[core.py: language and intent rules] --> Conv[conversation state]
    Conv --> Client[tms.py: retries, rate limit, idempotent writes]
  end
  Client -- writes with Idempotency-Key --> TMS
  App --- DB[(SQLite: conversations, opt-outs, timeline)]
```

## Components

| File | Job |
|---|---|
| `core.py` | Pure functions, no network. Detects language, turns a message into an intent, and walks the ask, confirm, write steps. Easy to unit test. |
| `tms.py` | The only code that talks to the TMS: pagination, retries with backoff, a 30-per-minute limiter, pincode check, idempotent writes. |
| `app.py` | HTTP routes, SQLite storage, locking, reminders, the NDR poller, console and chat APIs, the two evaluation hooks. |
| `chat.html` | Customer chat page, with a sidebar for order, customer and status. |
| `ui.html` | Ops console: metrics, filter, timeline, takeover. |
| `eval.py`, `mock_tms.py`, `test_app.py` | Accuracy on 300 sample conversations, a local fake TMS with random 500s and lost responses, unit tests. |

## Life of a conversation

1. An NDR arrives (poller with `POLL=1`, or the evaluation hook). One conversation is created per NDR; its id is derived from the API key and `ndr_id`, so a repeat never creates a second one.
2. The opening message names the product, asks a question matching the failure reason, and offers four languages. English is the default.
3. Each customer message goes through `core.step`: language, then intent, then a reply. **Nothing is written to the TMS until the customer confirms with "yes".** STOP is the exception and acts at once.
4. On confirmation, `tms.write` sends the change. The outcome is stored separately from the status, so a later takeover cannot erase a rescue.
5. No reply: one reminder after `REMIND_SECONDS`, then the shipment is flagged `needs_ops`.

Statuses: `open`, `needs_ops`, `takeover`, `rescued`, `rto`, `closed`, `opted_out`.

## Failure handling

- **TMS errors and timeouts:** up to 5 attempts, exponential backoff with jitter, `Retry-After` honoured on 429.
- **No double bookings:** every write carries an `Idempotency-Key`, a hash of the NDR, the action and the request body. A retry after a lost response reuses the same key, so the TMS ignores the repeat.
- **Uncertain writes:** if all retries fail, the customer is told our team will help and the shipment is flagged for the desk. The booking may still have succeeded; today the desk must check.
- **One message at a time:** a process-wide lock serialises handling, so a double send cannot write twice.

## Safety and privacy

- **No language model is called.** Customer text never leaves this service.
- **Stored:** phone number only as a SHA-256 hash (used for opt-outs), plus AWB, brand, city, items and reason. Name, phone and address are read live from the TMS when the sidebar opens, and never stored.
- **Logs and timeline:** long digit runs are masked; addresses typed by customers show as "[address shared]".
- **STOP** is recorded locally first, then sent to the TMS. Opted-out customers are never contacted again, and the desk cannot message them.
- **Promises:** refund, discount and free-delivery messages always get a fixed refusal.
- **Access:** the console needs `ADMIN_TOKEN` (constant-time comparison). Chat links are unguessable but not authenticated.

## Configuration

`ADMIN_TOKEN`, `TMS_API_KEY`, `POLL`, `REMIND_SECONDS`, `DB`, `TMS_URL`. Feature flags: `EVAL_HOOKS` adds the test routes, `DEMO` adds `/demo`.

## Limits and what I would do next

- **Accuracy:** 261 of 300 on the sample set, with address parsing and off-topic messages weakest. The matcher is rules and patterns, so unusual phrasing gets a generic reply.
- **Scale:** one worker and one SQLite file. Move to Postgres and a shared lock to scale out.
- **Persistence:** API keys for evaluation conversations are held in memory. A restart loses them, and on a host without a persistent disk the database is lost too.
- **Auth:** one shared admin token and no login attempt limit. Real rollout needs per-agent logins and expiring chat links.
- **Channel:** the chat page stands in for WhatsApp. Nothing sends the link to customers yet.
- **Not built:** per-brand settings, cost per rescued shipment, voice calls, translated confirmation wording in Hindi and Tamil (the details still show English words).
- **Week 1 measures in a real rollout:** reply rate, wrong-write rate, share handed to the desk, re-attempt success, time to resolve.
