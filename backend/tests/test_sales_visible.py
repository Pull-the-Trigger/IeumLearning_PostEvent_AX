"""영업 후보 목록은 맞춤 메일이 발송된 뒤에만 보임 (personal_mail.mail_stages, backend/app/sales.py). 임시 DB, AI 없음."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.app import personal_mail as pm, sales
from backend.custom_mail import generate
from backend.db import event_data as ed
from backend.db.conn import connect, now, today

KNOWN = "현업이 직접 만들 수 있는 수준인지 궁금합니다."   # 질문 사전 → SALES


class VisibleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)
        ai.start()
        self.addCleanup(ai.stop)
        con = connect()
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        stamp = now().strftime("%Y-%m-%d %H:%M:%S")
        ed.upsert_event(con, {"event_id": "E08", "event_name": "시험 특강", "event_date": "2026-09-10"}, today(), stamp)
        ed.upsert_event(con, {"event_id": "E10", "event_name": "옛 특강", "event_date": "2026-08-03"}, today(), stamp)
        ed.upsert_event(con, {"event_id": "E11", "event_name": "다가올 특강", "event_date": "2026-09-30"}, today(), stamp)
        con.commit()
        con.close()

    def sql(self, query, args=()):
        con = connect()
        try:
            with con:
                return [dict(r) for r in con.execute(query, args)]
        finally:
            con.close()

    def attend(self, event_id, names):
        con = connect()
        with con:
            ed.replace_event_participation(con, event_id, [
                {"event_id": event_id, "email": f"{name}@x.example", "name": name, "company": "가나", "company_raw": "가나",
                 "title": "팀장", "pre_question": KNOWN, "attended": "Y", "consent": "Y", "note": None,
                 "source_file": "t.xlsx", "source_row": i + 2, "is_test": False}
                for i, name in enumerate(names)])
        con.close()

    def uploaded(self, event_id):
        self.sql("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                 " VALUES (?, 'attendance', 'a.xlsx', 1, '2026-09-11 09:00:00', 'upload')", [event_id])

    def state(self, event_id, name, **cols):
        self.sql("INSERT INTO personal_mail_drafts (event_id, email, updated_at) VALUES (?, ?, 'x')", [event_id, f"{name}@x.example"])
        for key, value in cols.items():
            self.sql(f"UPDATE personal_mail_drafts SET {key} = ? WHERE event_id = ? AND email = ?", [value, event_id, f"{name}@x.example"])

    def stages(self):
        con = connect()
        try:
            return {(e, m.split("@")[0]): v for (e, m), v in pm.mail_stages(con).items()}
        finally:
            con.close()

    def shown(self, event_id):
        return {i["customerEmail"].split("@")[0] for i in self._list(event_id)}

    def _list(self, event_id):
        # 라우터 함수를 직접 부름 (Query 기본값이 아니라 값을 모두 넘김)
        return sales.list_candidates(event_id=event_id, search=None, type_code=None, source_type=None, handoff_status=None,
                                     contact_status=None, contact_mode=None, analysis_status=None, assignee=None,
                                     reviewable=None, page=1, page_size=100, sort_by="updated_at", sort_order="desc")["items"]

    def test_only_sent_mails_show_up_and_every_view_uses_the_same_rule(self):
        names = ["sent", "past", "future", "excluded", "approved", "plain"]
        self.attend("E08", names)
        generate.run()
        self.assertEqual(len(self.sql("SELECT 1 FROM sales_candidates")), 6)
        self.assertEqual(self.shown("E08"), set())              # 명단 업로드 기록 없음 → 전부 대기
        self.uploaded("E08")
        self.state("E08", "sent", status="sent", sent_at="2026-09-12 09:00:00")
        self.state("E08", "past", status="scheduled", scheduled_at="2026-09-13 09:00:00")
        self.state("E08", "future", status="scheduled", scheduled_at="2026-09-30 09:00:00")
        self.state("E08", "excluded", excluded=1)
        self.state("E08", "approved", approved=1)
        self.assertEqual(self.stages(), {("E08", "sent"): "reviewable", ("E08", "past"): "reviewable", ("E08", "future"): "waiting",
                                         ("E08", "excluded"): "hold", ("E08", "approved"): "waiting", ("E08", "plain"): "waiting"})
        self.assertEqual(self.shown("E08"), {"sent", "past"})
        perf = sales.sales_performance("E08")
        self.assertEqual((perf["candidateCount"], perf["uniqueCustomerCount"]), (2, 2))
        self.assertEqual({k: v for k, v in perf["processingStatus"].items() if v}, {"reviewable": 2})
        self.assertEqual(sum(s["candidateCount"] for s in perf["evidenceSources"]) >= 2, True)
        self.assertTrue(all(i["prerequisiteStatus"] == "reviewable" for i in self._list("E08")))
        shown_id = self._list("E08")[0]["candidateId"]
        self.assertEqual(sales.get_candidate(shown_id)["prerequisiteStatus"], "reviewable")
        hidden_id = self.sql("SELECT candidate_id FROM sales_candidates WHERE customer_email = 'plain@x.example'")[0]["candidate_id"]
        with self.assertRaises(HTTPException) as caught:
            sales.get_candidate(hidden_id)
        self.assertEqual(caught.exception.status_code, 404)

    def test_sending_a_mail_makes_the_person_appear(self):
        self.attend("E08", ["a"])
        generate.run()
        self.uploaded("E08")
        self.assertEqual(self.shown("E08"), set())
        self.state("E08", "a", status="sent", sent_at="2026-09-16 10:00:00")
        self.assertEqual(self.shown("E08"), {"a"})

    def test_event_with_record_of_sent_mails_shows_everyone_but_excluded(self):
        self.attend("E10", ["a", "b"])
        generate.run()
        self.uploaded("E10")
        self.sql("UPDATE event_mail_settings SET personal_mail_record_sent = 'Y' WHERE event_id = 'E10'")
        self.state("E10", "b", excluded=1)
        self.assertEqual(self.shown("E10"), {"a"})
        self.assertEqual(self.stages()[("E10", "b")], "hold")

    def test_event_before_its_date_has_no_visible_candidates(self):
        self.attend("E11", ["a"])
        generate.run()
        self.uploaded("E11")
        self.assertEqual(self.shown("E11"), set())

    def test_without_draft_table_rows_everything_is_hidden(self):
        self.attend("E08", ["a"])
        generate.run()
        self.sql("DELETE FROM custom_mail_rows")
        self.uploaded("E08")
        self.assertEqual(self.shown("E08"), set())


if __name__ == "__main__":
    unittest.main()
