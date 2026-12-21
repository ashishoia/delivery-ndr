# Discovery note
**Users:** COD customers, the NDR desk, the ops head.
**Today:** about 18% of COD shipments fail first attempt; 40 agents call from a spreadsheet and reach about 35%.
**Metrics:** RTO on pilot brands 31% to below 24%; re-attempt success above 70%; median resolve under 2 hours; cost per rescue under INR 10.
**Scope:** chat outreach, reschedule, address fix, prepaid switch, RTO confirm, opt-out, takeover.
**Not in scope:** refunds, discounts, voice calls, real WhatsApp.
**Risks:** double booking (idempotency keys), lost webhooks (poll), PII (no LLM, masked logs), misread intent (confirm first), TMS outage (flag for ops).
**Week 1:** reply rate, wrong-write rate, share handed to ops, re-attempt success.
