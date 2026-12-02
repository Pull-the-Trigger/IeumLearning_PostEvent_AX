"""GET /events 의 행사별 감사 메일·맞춤 메일 현황과 설문 응답 수가 각 화면(/thanks, /personal-mail, 감사 메일 응답 수)과
같은 값인지 (backend/app/main.py events). main 은 import 할 때 DB_PATH 에 표를 만들므로, 임시 DB 를 지정한 뒤에 가져옴."""
import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app import mail_approvals as ma
from backend.app import personal_mail as pm
from backend.app import thanks
from backend.app import uploads as up
from backend.db.conn import connect, today
from backend.db.event_data import SCHEMA_PATH, ensure_schema


class EventsSummaryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.executemany("INSERT INTO events (event_id, event_name, event_date, event_type, thanks_mail_date, thanks_mail_sent)"
                        " VALUES (?, ?, ?, '특강', ?, ?)",
                        [("E01", "기록 발송 행사", "2026-07-09", "2026-07-10", "Y"),
                         ("E02", "명단 없는 행사", "2026-08-03", None, "N"),
                         ("E03", "아직 안 한 행사", "2026-10-20", None, "N"),
                         ("E04", "명단 있는 행사", "2026-09-10", None, "N")])
        con.execute("INSERT INTO customers (email, name) VALUES ('a@example.com', '가')")
        con.execute("INSERT INTO participation (event_id, email, name, attended) VALUES ('E04', 'a@example.com', '가', 'Y')")
        con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                    " VALUES ('E04', 'attendance', 'a.xlsx', 1, '2026-09-11 10:00:00', 'upload')")
        con.executemany("INSERT INTO surveys (survey_id, event_id, response_date, matched) VALUES (?, ?, ?, 'N')",
                        [("R1", "E01", "2026-07-10"), ("R2", "E01", "2026-07-12"), ("R3", "E01", "2026-10-01")])  # R3 은 기준일 뒤
        con.commit()
        con.close()
        self.main = importlib.import_module("backend.app.main")

    def by_event(self):
        return {r["eventId"]: r for r in self.main.events()}

    def test_thanks_mail_matches_thanks_list(self):
        rows = self.by_event()
        for item in thanks.thanks_list():
            got = rows[item["eventId"]]["thanksMail"]
            self.assertEqual((got["status"], got["phase"], got.get("sendBy"), got.get("sendByPassed"), got.get("sentAt")),
                             (item["status"], item["phase"], item.get("sendBy"), item.get("sendByPassed"), item.get("sentAt")),
                             item["eventId"])
        self.assertEqual(rows["E01"]["thanksMail"]["status"], "sent")      # 원본 기록 발송
        self.assertEqual(rows["E01"]["thanksMail"]["sentSource"], "record")
        self.assertEqual(rows["E03"]["thanksMail"]["phase"], "before")
        self.assertEqual(rows["E02"]["thanksMail"]["sendBy"], "2026-08-04 12:00")   # 행사 다음 날 12:00

    def test_personal_mail_matches_event_summaries(self):
        rows = self.by_event()
        con = ma.open_db()
        try:
            summaries = pm.event_summaries(con, today(), ma.now_str())
        finally:
            con.close()
        self.assertEqual({s["eventId"] for s in summaries}, set(rows))
        for s in summaries:
            got = rows[s["eventId"]]["personalMail"]
            for key in ("status", "phase", "finalCount", "sentCount", "targetBy", "targetPassed", "sendBy", "sendByPassed"):
                self.assertEqual(got[key], s[key], f"{s['eventId']} {key}")
        # 목표 3영업일(발송 늦음 기준)·기한 5영업일은 mail_approvals 한 곳의 규칙: 2026-08-03(월) → 08-06 / 08-10
        self.assertEqual(rows["E02"]["personalMail"]["targetBy"][:10], ma.personal_mail_target("2026-08-03").isoformat())
        self.assertEqual(rows["E02"]["personalMail"]["sendBy"][:10], ma.personal_mail_deadline("2026-08-03").isoformat())

    def test_survey_count_is_db_count_until_today(self):
        rows = self.by_event()
        con = ma.open_db()
        try:
            for eid, row in rows.items():
                self.assertEqual(row["surveyCount"], up._response_count(con, eid, today()), eid)
        finally:
            con.close()
        self.assertEqual(rows["E01"]["surveyCount"], 2)

    def test_mail_tables_missing_still_lists_events(self):
        con = connect()
        con.execute("DROP TABLE mail_approvals")
        con.commit()
        con.close()
        rows = self.by_event()
        self.assertEqual(len(rows), 4)
        self.assertIsNone(rows["E01"]["thanksMail"])
        self.assertIsNone(rows["E01"]["personalMail"])


if __name__ == "__main__":
    unittest.main()
