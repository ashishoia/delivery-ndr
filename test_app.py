import time
import os, unittest
from unittest import mock
os.environ.update(DB=":memory:", EVAL_HOOKS="1", ADMIN_TOKEN="t")
import httpx, app, core, tms
NDR = {"ndr_id": "N1", "awb": "A1", "brand": "Plum", "customer": {"phone": "9000000000"}}

class T(unittest.TestCase):
    def test_retry_reuses_idempotency_key(self):
        with mock.patch("httpx.request", side_effect=[httpx.ReadTimeout("lost"), httpx.Response(200)]) as r, mock.patch("time.sleep"):
            self.assertTrue(tms.write("k", NDR, {"action": "rto"}))
        a, b = [c.kwargs["headers"]["Idempotency-Key"] for c in r.call_args_list]
        self.assertEqual(a, b)
    def test_stop_blocks_new_messages(self):
        with mock.patch("tms.write", return_value=True):
            i, _ = app.open_conv("k", NDR); app.receive(i, "STOP")
            self.assertEqual(app.open_conv("k", {**NDR, "ndr_id": "N2"}), (None, []))
    def test_admin_needs_token(self):
        with self.assertRaises(Exception): app.admin("wrong")
    def test_mask(self): self.assertNotIn("9000000000", core.mask("call 9000000000"))
    def test_bad_retry_after_and_pincode_shapes(self):
        with mock.patch("httpx.request", side_effect=[httpx.Response(429, headers={"Retry-After": "soon"}), httpx.Response(200)]), mock.patch("time.sleep") as nap:
            self.assertEqual(tms.request("k2", "GET", "/x").status_code, 200)
            self.assertEqual(nap.call_args_list[0].args[0], 5)  # malformed header falls back to 5s
        with mock.patch("tms.request", return_value=httpx.Response(200, json={"hello": 1})):
            with self.assertRaises(RuntimeError): tms.check_pincode("k", "400013")
    def test_post_without_key_is_not_retried(self):
        with mock.patch("httpx.request", side_effect=httpx.ReadTimeout("x")) as r, mock.patch("time.sleep"):
            with self.assertRaises(RuntimeError): tms.request("k3", "POST", "/x", json={})
        self.assertEqual(r.call_count, 1)
    def test_rate_limit_waits_then_rechecks(self):
        tms._calls["k4"] = [time.time()] * 30
        def nap(s): tms._calls["k4"] = []  # time passes
        with mock.patch("time.sleep", side_effect=nap) as n: tms._take_slot("k4")
        self.assertEqual(n.call_count, 1); self.assertEqual(len(tms._calls["k4"]), 1)
    def test_restart_never_borrows_another_tenant_key(self):
        i, _ = app.open_conv("tenant-key", {**NDR, "ndr_id": "N9"}, own=True)
        app.KEYS.clear()  # simulates a restart
        with mock.patch("tms.write") as w:
            app.receive(i, "tomorrow evening"); app.receive(i, "yes")
        w.assert_not_called()
        self.assertEqual(app.load(i)["status"], "needs_ops")
    def test_second_start_does_not_repeat_opening_after_customer_replied(self):
        first = app.open_conv("k", {**NDR, "ndr_id": "N8"}, own=True)
        self.assertTrue(first[1]); self.assertTrue(app.open_conv("k", {**NDR, "ndr_id": "N8"}, own=True)[1])
        app.receive(first[0], "hello")
        self.assertEqual(app.open_conv("k", {**NDR, "ndr_id": "N8"}, own=True)[1], [])
unittest.main()
