import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

import local_review_app as app


class LocalReviewHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        app.DB = Path(cls.tmp.name) / "test.sqlite3"
        app.init()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.server.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def post(self, path, payload, expected=200):
        req = Request(self.base + path, data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
        try:
            with urlopen(req) as res:
                self.assertEqual(res.status, expected)
                return json.loads(res.read())
        except HTTPError as exc:
            self.assertEqual(exc.code, expected)
            return json.loads(exc.read())

    def get(self, path):
        with urlopen(self.base + path) as res:
            return json.loads(res.read())

    def test_consent_gate_confirm_and_cycle_review(self):
        denied = self.post("/api/intake", {"member_id":"TEST-1","raw_text":"腰背僵硬","consent":False}, 403)
        self.assertIn("授权", denied["error"])
        created = self.post("/api/intake", {"member_id":"TEST-1","raw_text":"久坐腰背僵硬，睡眠不好，每周想训练三次","consent":True})
        self.assertEqual(created["draft_count"], 3)
        data = self.get("/api/data")
        record = data["records"][0]
        self.assertEqual(len(record["drafts"]), 3)
        self.assertTrue(all(x["status"] == "draft" for x in record["drafts"]))
        self.post("/api/action", {"record_id":record["id"],"index":0,"action":"confirm"})
        self.post("/api/revoke", {"member_id":"TEST-1"})
        self.post("/api/action", {"record_id":record["id"],"index":1,"action":"confirm"}, 403)
        self.post("/api/action", {"record_id":record["id"],"index":2,"action":"reject"})
        data = self.get("/api/data")
        self.assertEqual(len(data["needs"]), 1)
        need = data["needs"][0]
        self.post("/api/cycle", {"need_id":need["id"]})
        data = self.get("/api/data")
        cycle = data["needs"][0]["cycle"]
        self.assertIsNotNone(cycle)
        self.post("/api/review", {"cycle_id":cycle["id"],"observation":"本周训练两次"})
        data = self.get("/api/data")
        self.assertEqual(data["needs"][0]["cycle"]["review_count"], 1)
        self.assertTrue(any(x["action"] == "consent.revoked" for x in data["audit"]))


if __name__ == "__main__":
    unittest.main()
