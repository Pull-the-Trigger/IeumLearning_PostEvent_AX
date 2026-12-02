"""영업 수요 [분석하기] (backend/app/auto_analysis.py sales-analysis, backend/sales/analyze.py). 임시 DB, AI 는 가짜."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException

from backend.app import auto_analysis as auto
from backend.custom_mail import generate
from backend.db import event_data as ed
from backend.db.conn import connect, now, today
from backend.sales import analyze as sales_analyze

KNOWN = "현업이 직접 만들 수 있는 수준인지 궁금합니다."   # 질문 사전 → SALES


class FakeClient:
    """OpenAI 대신: 받은 근거 전부를 S03 으로 분류. gate 가 있으면 열릴 때까지 기다림, fail 이면 오류."""

    def __init__(self, fail=False, gate=None):
        self.calls, self.fail, self.gate = 0, fail, gate
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        if self.gate:
            self.gate.wait(10)
        if self.fail:
            raise RuntimeError("down")
        payload = json.loads(kwargs["messages"][1]["content"])
        results = [{"evidence_id": r["evidence_id"], "type_codes": ["S03"], "reason": "가짜 이유", "status": "completed"}
                   for r in payload["responses"]]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"results": results})))], usage=None)


class SalesAnalysisTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        self.key = "test-key"
        self.client = FakeClient()
        for patcher in (mock.patch.object(generate, "ai_available", return_value=False),
                        mock.patch.object(auto, "read_env", side_effect=lambda name: self.key),
                        mock.patch.object(sales_analyze, "_client", side_effect=lambda *a, **k: (self.client, "fake"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        con = connect()
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        stamp = now().strftime("%Y-%m-%d %H:%M:%S")
        for event_id, name in (("E08", "시험 특강"), ("E09", "다른 특강")):
            ed.upsert_event(con, {"event_id": event_id, "event_name": name, "event_date": "2026-09-01"}, today(), stamp)
        con.commit()
        con.close()
        self.attend("E08", [("a", KNOWN), ("b", KNOWN), ("c", KNOWN)])
        self.attend("E09", [("d", KNOWN)])
        self.sql("INSERT INTO surveys (survey_id, event_id, response_date, q7_contact_wish, email, matched)"
                 " VALUES ('S1', 'E08', '2026-09-02', 'Y', 'a@x.example', 'Y')")
        generate.run()
        self.mark_sent([("E08", "a"), ("E08", "b"), ("E09", "d")])   # c 는 메일을 안 보냄 → 영업 목록에 안 보임
        self.handoff("E08", "a", "Q001", "R001")
        self.handoff("E08", "b", "Q002", "R002")
        self.handoff("E09", "d", "Q003", "R003")

    def handoff(self, event_id, name, request_id, inquiry_id):
        email = f"{name}@x.example"
        self.sql("""INSERT INTO inquiries
            (inquiry_id,email,name,company,event_id,channel,body,received_at,category,status,created_at,updated_at)
            VALUES (?,?,?,'가나',?,'기타','교육 도입 조건을 문의합니다.','2026-09-03 09:00','영업 문의','department','x','x')""",
            [inquiry_id, email, name, event_id])
        self.sql("""INSERT INTO department_requests
            (request_id,inquiry_id,origin,requester,department,ask,due_date,requested_at,status,unread,created_at,updated_at)
            VALUES (?,?,'문의 답변','마케팅','영업','고객 문의 확인','2026-09-20','2026-09-04 09:00','checking',1,'x','x')""",
            [request_id, inquiry_id])

    def mark_sent(self, people):
        for event_id in {event_id for event_id, _ in people}:
            self.sql("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                     " VALUES (?, 'attendance', 'a.xlsx', 1, '2026-09-02 09:00:00', 'upload')", [event_id])
        for event_id, name in people:
            self.sql("INSERT INTO personal_mail_drafts (event_id, email, status, sent_at, updated_at)"
                     " VALUES (?, ?, 'sent', '2026-09-03 09:00:00', 'x')", [event_id, f"{name}@x.example"])

    def sql(self, query, args=()):
        con = connect()
        try:
            with con:
                return [dict(r) for r in con.execute(query, args)]
        finally:
            con.close()

    def attend(self, event_id, people):
        con = connect()
        with con:
            ed.replace_event_participation(con, event_id, [
                {"event_id": event_id, "email": f"{name}@x.example", "name": name, "company": "가나", "company_raw": "가나",
                 "title": "팀장", "pre_question": question, "attended": "Y", "consent": "Y", "note": None,
                 "source_file": "t.xlsx", "source_row": i + 2, "is_test": False}
                for i, (name, question) in enumerate(people)])
        con.close()

    def refused(self, event_id="E08"):
        with self.assertRaises(HTTPException) as raised:
            auto.sales_analysis_start(event_id)
        return raised.exception.status_code, raised.exception.detail

    def types(self):
        return {(r["e"], r["t"]) for r in self.sql(
            "SELECT sc.customer_email e, et.type_code t FROM sales_evidence_types et"
            " JOIN sales_candidate_evidence ev USING (evidence_id) JOIN sales_candidates sc USING (candidate_id)")}

    def test_counts_only_visible_candidates_of_that_event(self):
        status = auto.sales_analysis_status("E08")
        self.assertEqual((status["pendingCount"], status["aiCount"], status["aiAvailable"], status["job"]), (3, 2, True, None))
        self.assertEqual(auto.sales_analysis_status("E09")["pendingCount"], 1)

    def test_without_key_ai_work_is_refused(self):
        self.key = None
        self.assertEqual(auto.sales_analysis_status("E08")["aiAvailable"], False)
        self.assertEqual(self.refused(), (409, auto.NO_KEY_MESSAGE))
        self.assertEqual(self.sql("SELECT COUNT(*) n FROM analysis_jobs")[0]["n"], 0)

    def test_runs_once_for_that_event_only_and_reuses_results(self):
        status = auto.sales_analysis_start("E08")
        self.assertEqual(status["job"]["status"], "running")
        auto.wait_idle()
        status = auto.sales_analysis_status("E08")
        self.assertEqual((status["pendingCount"], status["job"]["status"], status["job"]["requestedCount"]), (0, "completed", 5))
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(self.types(), {("a@x.example", "S01"), ("a@x.example", "S03"), ("b@x.example", "S03")})
        self.assertEqual(auto.sales_analysis_status("E09")["pendingCount"], 1)
        self.assertEqual(self.refused(), (409, "새로 분석할 근거가 없어요."))
        self.assertEqual(self.client.calls, 1)
        row = self.sql("SELECT result_json FROM analysis_jobs WHERE kind = 'sales_ai'")[0]
        self.assertEqual(json.loads(row["result_json"]), {"analyzed": 5, "failed": 0, "llmCalls": 1})

    def test_actual_handoff_text_requires_key_even_when_survey_is_rule_based(self):
        con = connect()
        ed.upsert_event(con, {"event_id": "E10", "event_name": "설문만 특강", "event_date": "2026-09-01"}, today(), "2026-09-01 00:00:00")
        con.commit()
        con.close()
        self.attend("E10", [("e", "")])
        self.sql("INSERT INTO surveys (survey_id, event_id, response_date, q7_contact_wish, email, matched)"
                 " VALUES ('S2', 'E10', '2026-09-02', 'Y', 'e@x.example', 'Y')")
        generate.run()
        self.mark_sent([("E10", "e")])
        self.handoff("E10", "e", "Q010", "R010")
        self.key = None
        status = auto.sales_analysis_status("E10")
        self.assertEqual((status["pendingCount"], status["aiCount"]), (1, 0))
        self.assertEqual(self.refused("E10"), (409, auto.NO_KEY_MESSAGE))
        self.assertEqual(self.client.calls, 0)

    def test_second_start_while_running_is_refused(self):
        gate = threading.Event()
        self.client = FakeClient(gate=gate)
        auto.sales_analysis_start("E08")
        self.assertEqual(self.refused(), (409, "이미 분석하고 있어요."))
        self.assertEqual(auto.sales_analysis_status("E08")["job"]["status"], "running")
        gate.set()
        auto.wait_idle()
        self.assertEqual(auto.sales_analysis_status("E08")["job"]["status"], "completed")

    def test_failure_is_recorded_and_can_be_retried(self):
        self.client = FakeClient(fail=True)
        auto.sales_analysis_start("E08")
        auto.wait_idle()
        status = auto.sales_analysis_status("E08")
        self.assertEqual(status["job"]["status"], "failed")
        self.assertEqual(self.sql("SELECT error FROM analysis_jobs WHERE kind = 'sales_ai'")[0]["error"], "4건 분석 실패")
        self.assertEqual(status["pendingCount"], 4)   # 실패한 근거는 다시 대상
        self.client = FakeClient()
        auto.sales_analysis_start("E08")
        auto.wait_idle()
        self.assertEqual(auto.sales_analysis_status("E08")["job"]["status"], "completed")

    def test_unknown_event_and_stale_job(self):
        with self.assertRaises(HTTPException) as raised:
            auto.sales_analysis_status("E99")
        self.assertEqual(raised.exception.status_code, 404)
        auto._start_job(os.environ["DB_PATH"], "sales_ai", "E08", 1)
        auto.fail_stale_jobs()
        self.assertEqual(auto.sales_analysis_status("E08")["job"]["status"], "failed")

    def test_old_analysis_jobs_table_accepts_sales_ai(self):
        con = connect()
        con.execute("DROP TABLE analysis_jobs")
        con.execute("CREATE TABLE analysis_jobs (job_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('keywords', 'survey_ai', 'custom_mails')),"
                    " event_id TEXT, status TEXT NOT NULL, requested_count INTEGER NOT NULL DEFAULT 0, result_json TEXT, error TEXT,"
                    " started_at TEXT NOT NULL, completed_at TEXT)")
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j1', 'custom_mails', 'completed', 'x')")
        con.commit()
        ed.ensure_schema(con)
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j2', 'sales_ai', 'running', 'x')")
        self.assertEqual([tuple(r) for r in con.execute("SELECT job_id, kind FROM analysis_jobs ORDER BY job_id")],
                         [("j1", "custom_mails"), ("j2", "sales_ai")])
        ed.ensure_schema(con)   # 이미 넓힌 표는 그대로
        con.close()


if __name__ == "__main__":
    unittest.main()
