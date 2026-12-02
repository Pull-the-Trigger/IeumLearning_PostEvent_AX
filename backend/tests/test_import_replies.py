"""회신 들여오기 (backend/inquiry/import_replies.py): 회신 원본의 received_at 처리. 임시 DB 에 직접 돌림."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema
from backend.inquiry import import_replies as ir

RESULT = {"category": "SALES", "source": "rule", "confidence": 0.9, "reasons": [], "actions": [], "flags": [],
          "approval": None, "needs_human": False, "draft_reply": ""}


def reply(rid, **extra):
    return {"reply_id": rid, "event_id": "E01", "in_reply_to": "thank_you", "sender_email": "h@example.com",
            "subject": "RE: 참석해 주셔서 감사합니다", "body": "안녕하세요. 견적을 받고 싶습니다.", **extra}


class ImportRepliesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.dir / "test.db"), "DEMO_TODAY": "2026-09-24"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.execute("INSERT INTO events (event_id, event_name, event_date, thanks_mail_date, thanks_mail_sent)"
                    " VALUES ('E01', '특강', '2026-07-09', '2026-07-12', 'Y')")
        con.execute("INSERT INTO customers (email, name, company) VALUES ('h@example.com', '김하나', '가나')")
        con.commit()
        con.close()

    def run_import(self, *replies):
        results = self.dir / "results.json"
        source = self.dir / "replies.json"
        results.write_text(json.dumps([{"reply_id": r["reply_id"], "sender_email": "h@example.com", **RESULT}
                                       for r in replies]), encoding="utf-8")
        source.write_text(json.dumps({"replies": list(replies)}, ensure_ascii=False), encoding="utf-8")
        return ir.run(results, source, log=lambda *_: None)

    def received(self):
        con = connect()
        try:
            return {r[0]: r[1] for r in con.execute("SELECT inquiry_id, received_at FROM inquiries")}
        finally:
            con.close()

    def test_received_at_from_file_is_used(self):
        added, skipped = self.run_import(reply("R01", received_at="2026-09-10 10:20"))
        self.assertEqual((len(added), skipped), (1, []))
        self.assertEqual(self.received(), {"R01": "2026-09-10 10:20"})
        self.assertEqual(added[0][7], "overdue")   # 9/10 + 7영업일 = 9/21 < 기준일 9/24

    def test_received_at_after_base_date_or_before_mail_is_skipped(self):
        added, skipped = self.run_import(reply("R01", received_at="2026-09-25 09:00"),
                                         reply("R02", received_at="2026-07-12 09:00"),
                                         reply("R03", received_at="9월 10일"))
        self.assertEqual(added, [])
        self.assertEqual([rid for rid, _ in skipped], ["R01", "R02", "R03"])
        self.assertIn("기준일", skipped[0][1])
        self.assertIn("발송일", skipped[1][1])
        self.assertIn("형식", skipped[2][1])
        self.assertEqual(self.received(), {})

    def test_without_received_at_it_is_assigned_before_base_date(self):
        added, _ = self.run_import(reply("R01"))
        self.assertEqual(len(added), 1)
        day = self.received()["R01"][:10]
        self.assertTrue("2026-07-12" < day <= "2026-09-24")


if __name__ == "__main__":
    unittest.main()
