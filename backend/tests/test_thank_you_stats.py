"""행사 성과 감사 메일 통계의 원본 발송 기록 반영 (backend/app/main.py thank_you_stats).
main 은 import 할 때 DB_PATH 에 표를 만들므로, 임시 DB 를 지정한 뒤에 가져옴."""
import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema


class ThankYouStatsRecordTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.execute("INSERT INTO events (event_id, event_name, event_date, thanks_mail_date, thanks_mail_sent)"
                    " VALUES ('E01', '특강', '2026-07-09', '2026-07-12', 'Y')")
        for email in ("a@example.com", "b@example.com"):
            con.execute("INSERT INTO customers (email, name) VALUES (?, '가')", [email])
            con.execute("INSERT INTO participation (event_id, email, name, attended) VALUES ('E01', ?, '가', 'Y')", [email])
        con.commit()
        con.close()
        self.main = importlib.import_module("backend.app.main")

    def draft(self, email):
        con = connect()
        con.execute("INSERT INTO mail_drafts (draft_id, mail_type, event_id, email, send_by, body_hash, created_at)"
                    " VALUES (?, 'thanks', 'E01', ?, '2026-07-10 12:00', 'h', 'now')", [f"thanks:E01:{email}", email])
        con.commit()
        con.close()

    def run_sql(self, sql):
        con = connect()
        con.execute(sql)
        con.commit()
        con.close()

    def stats(self, *keys):
        result = self.main.thank_you_stats("E01")
        return tuple(result[k] for k in keys)

    def test_record_counts_all_targets_as_sent(self):
        self.draft("a@example.com")
        self.draft("b@example.com")
        self.assertEqual(self.stats("status", "completedCount", "targetCount", "completionRate", "sentAt",
                                    "durationDays", "deadlineStatus"),
                         ("sent", 2, 2, 100.0, "2026-07-12", 3, "overdue"))

    def test_record_on_deadline_day_is_compliant(self):
        self.run_sql("UPDATE events SET thanks_mail_date = '2026-07-10'")
        self.draft("a@example.com")
        self.draft("b@example.com")
        self.assertEqual(self.stats("durationDays", "deadlineStatus"), (1, "compliant"))

    def test_partial_drafts_stay_partial(self):
        self.draft("a@example.com")
        self.assertEqual(self.stats("status", "completedCount", "targetCount"), ("partial", 0, None))

    def test_future_record_is_ignored(self):
        self.run_sql("UPDATE events SET thanks_mail_date = '2026-09-28'")
        self.draft("a@example.com")
        self.draft("b@example.com")
        self.assertEqual(self.stats("status", "completedCount"), ("review", 0))


if __name__ == "__main__":
    unittest.main()
