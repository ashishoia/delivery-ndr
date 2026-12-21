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
unittest.main()
