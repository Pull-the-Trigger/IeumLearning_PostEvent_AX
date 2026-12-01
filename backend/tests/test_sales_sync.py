"""영업 후보 자동 맞춤 (backend/sales/load.py sync_rows, backend/custom_mail/generate.py). 임시 DB, AI 없음."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from backend.custom_mail import generate
from backend.db import event_data as ed
from backend.db.conn import connect, now, today
from backend.sales import load as sales_load

KNOWN = "현업이 직접 만들 수 있는 수준인지 궁금합니다."   # 질문 사전 → SALES
OTHER_SALES = "비개발 직군도 따라갈 수 있는 과정이 있나요?"


class SalesSyncTest(unittest.TestCase):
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
        ed.upsert_event(con, {"event_id": "E09", "event_name": "두 번째 특강", "event_date": "2026-09-15"}, today(), stamp)
        con.commit()
        con.close()

    def sql(self, query, args=()):
        con = connect()
        try:
            with con:
                return [dict(r) for r in con.execute(query, args)]
        finally:
            con.close()

    def attend(self, event_id, *people):
        """(이메일 앞부분, 직함, 질문)."""
        con = connect()
        with con:
            ed.replace_event_participation(con, event_id, [
                {"event_id": event_id, "email": f"{name}@x.example", "name": name, "company": "가나", "company_raw": "가나",
                 "title": title, "pre_question": question, "attended": "Y", "consent": "Y", "note": None,
                 "source_file": "t.xlsx", "source_row": i + 2, "is_test": False}
                for i, (name, title, question) in enumerate(people)])
        con.close()

    def candidates(self):
        return {(r["event_id"], r["customer_email"].split("@")[0]): r for r in self.sql("SELECT * FROM sales_candidates")}

    def snapshot(self):
        return [self.sql(f"SELECT * FROM {t} ORDER BY 1, 2") for t in ("sales_candidates", "sales_candidate_evidence")]

    def test_creates_candidates_by_event_id_and_second_run_changes_nothing(self):
        self.attend("E08", ("a", "팀장", KNOWN), ("b", "팀장", "AI 도구 라이선스는 몇 명부터 사는 게 좋을까요?"))
        out = generate.run()["sales"]
        self.assertEqual((out["inserted"], out["skipped"], out["removed"]), (1, 0, 0))
        self.assertEqual(set(self.candidates()), {("E08", "a")})
        self.assertEqual(self.sql("SELECT prerequisite_status, handoff_status FROM sales_candidates")[0],
                         {"prerequisite_status": "waiting", "handoff_status": "review_pending"})
        before = self.snapshot()
        again = generate.run()["sales"]
        self.assertEqual((again["inserted"], again["updated"], again["removed"]), (0, 1, 0))
        self.assertEqual(self.snapshot(), before)   # 값·갱신 시각까지 그대로

    def test_touched_candidates_stay_and_untouched_ones_are_removed(self):
        self.attend("E08", ("a", "팀장", KNOWN), ("b", "팀장", KNOWN), ("c", "팀장", KNOWN), ("d", "팀장", KNOWN))
        generate.run()
        self.sql("UPDATE sales_candidates SET handoff_status = 'transferred' WHERE customer_email = 'a@x.example'")
        self.sql("UPDATE sales_candidates SET current_assignee = '다른 담당' WHERE customer_email = 'b@x.example'")
        self.sql("INSERT INTO sales_activities (activity_id, candidate_id, activity_type, occurred_at, execution_mode, created_at)"
                 " SELECT 'A1', candidate_id, 'review', 'x', 'mock', 'x' FROM sales_candidates WHERE customer_email = 'c@x.example'")
        self.attend("E08")   # 명단에서 모두 빠짐
        out = generate.run()["sales"]
        self.assertEqual((out["removed"], out["kept"]), (1, 3))
        self.assertEqual({k[1] for k in self.candidates()}, {"a", "b", "c"})
        evidence_owners = {r["candidate_id"] for r in self.sql("SELECT candidate_id FROM sales_candidate_evidence")}
        self.assertEqual(evidence_owners, {r["candidate_id"] for r in self.candidates().values()})

    def test_old_evidence_goes_only_for_untouched_candidates(self):
        self.attend("E08", ("a", "팀장", KNOWN), ("b", "팀장", KNOWN))
        generate.run()
        self.sql("UPDATE sales_candidates SET handoff_status = 'excluded' WHERE customer_email = 'b@x.example'")
        old = self.sql("SELECT reason_text FROM sales_candidate_evidence LIMIT 1")[0]["reason_text"]
        self.attend("E08", ("a", "팀장", OTHER_SALES), ("b", "팀장", OTHER_SALES))
        generate.run()
        texts = {}
        for r in self.sql("SELECT sc.customer_email e, ev.reason_text t FROM sales_candidate_evidence ev"
                          " JOIN sales_candidates sc USING (candidate_id)"):
            texts.setdefault(r["e"][0], []).append(r["t"])
        self.assertNotIn(old, texts["a"])                 # 손대지 않은 후보: 옛 근거 정리
        self.assertIn(old, texts["b"])                    # 손댄 후보: 옛 근거 유지
        self.assertGreater(len(texts["b"]), len(texts["a"]))

    def test_previous_candidate_is_linked_and_stays_linked(self):
        self.attend("E08", ("a", "팀장", KNOWN))
        self.attend("E09", ("a", "팀장", KNOWN))
        generate.run()
        generate.run()
        c = self.candidates()
        self.assertEqual(c[("E09", "a")]["previous_event"], "시험 특강")
        self.assertEqual(c[("E09", "a")]["previous_candidate_id"], c[("E08", "a")]["candidate_id"])
        self.assertIsNone(c[("E08", "a")]["previous_candidate_id"])

    def test_removing_the_earlier_candidate_clears_the_link(self):
        self.attend("E08", ("a", "팀장", KNOWN))
        self.attend("E09", ("a", "팀장", KNOWN))
        generate.run()
        self.sql("UPDATE sales_candidates SET handoff_status = 'transferred' WHERE event_id = 'E09'")
        self.attend("E08")
        generate.run()
        c = self.candidates()
        self.assertEqual(set(c), {("E09", "a")})
        self.assertIsNone(c[("E09", "a")]["previous_candidate_id"])

    def test_unknown_customer_or_event_is_skipped(self):
        row = {"event_id": "E08", "email": "nobody@x.example", "sales_triggers": "설문 연락 희망", "sales_status": "신규", "contact_mode": "먼저 연락"}
        con = connect()
        try:
            with con:
                out = sales_load.sync_rows(con, [row, {**row, "event_id": "E99"}])
        finally:
            con.close()
        self.assertEqual((out["skipped"], out["inserted"]), (2, 0))

    def test_mismatched_handoff_does_not_touch_candidates(self):
        self.attend("E08", ("a", "팀장", KNOWN))
        generate.run()
        build = SimpleNamespace(rows=[{"branch": "SALES", "email": "a@x.example", "event_name": "시험 특강", "event_id": "E08"}], handoff=[])
        self.assertIn("error", generate._sync_sales(self.db, build))
        self.assertEqual(set(self.candidates()), {("E08", "a")})

    def test_sync_failure_does_not_fail_the_mail_run(self):
        self.attend("E08", ("a", "팀장", KNOWN))
        with mock.patch.object(sales_load, "sync_rows", side_effect=RuntimeError("boom")):
            out = generate.run()
        self.assertEqual(out["created"], 1)
        self.assertIn("boom", out["sales"]["error"])


if __name__ == "__main__":
    unittest.main()
