"""Actual handoff-based sales performance.  Temporary DB only; no LLM calls."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app import department_requests, sales
from backend.db import event_data as ed
from backend.db.conn import connect
from backend.sales import performance
from backend.sales import analyze as sales_analyze


class SalesPerformanceSourceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-24"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        for event_id in ("E01", "E02"):
            con.execute("INSERT INTO events(event_id,event_name,event_date) VALUES (?,?,?)",
                        (event_id, event_id + " 행사", "2026-09-01"))
        for email, name, company in (("a@example.com", "가", "가나"), ("b@example.com", "나", "다라")):
            key = company.casefold()
            con.execute("INSERT OR IGNORE INTO companies(company_key,company_name) VALUES (?,?)", (key, company))
            con.execute("INSERT INTO customers(email,name,company,company_key,title) VALUES (?,?,?,?,?)",
                        (email, name, company, key, "팀장"))
            con.execute("INSERT INTO participation(event_id,email,name,company,title,attended,is_test) VALUES ('E01',?,?,?,?, 'Y',0)",
                        (email, name, company, "팀장"))
        con.commit()
        con.close()

    def sql(self, sql, params=()):
        con = connect()
        try:
            with con:
                return [dict(row) for row in con.execute(sql, params)]
        finally:
            con.close()

    def request(self, request_id, *, email="a@example.com", event_id="E01", origin="문의 답변",
                status="checking", sales_lead=None, contacted_at=None, reply_mode=None, contact_result=None,
                department="영업", inquiry_id=None, case_id=None):
        inquiry_id = inquiry_id or ("R" + request_id[1:] if origin == "문의 답변" else None)
        case_id = case_id or (None if inquiry_id else "PM-" + event_id + "-" + email)
        if inquiry_id:
            self.sql("""INSERT OR IGNORE INTO inquiries
                (inquiry_id,email,name,company,event_id,channel,body,received_at,category,status,created_at,updated_at)
                VALUES (?,?,?,?,?,'기타','고객 문의 원문','2026-09-10 09:00','영업 문의','department','x','x')""",
                (inquiry_id, email, "가", "가나", event_id))
        self.sql("""INSERT INTO department_requests
            (request_id,inquiry_id,case_id,origin,requester,department,ask,due_date,requested_at,status,unread,
             reply_mode,contacted_at,contact_result,sales_lead,replied_at,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (request_id, inquiry_id, case_id, origin, "마케팅", department, "실제 요청", "2026-09-30",
             "2026-09-20 10:00:00", status, 0, reply_mode, contacted_at, contact_result,
             sales_lead, "2026-09-23 10:00:00" if status == "replied" else None,
             "2026-09-20 10:00:00", "2026-09-23 10:00:00" if status != "checking" else "2026-09-20 10:00:00"))

    def perf(self, event_id="E01"):
        return sales.sales_performance(event_id)

    def test_automatic_candidate_is_not_performance_handoff(self):
        self.sql("""INSERT INTO sales_candidates
            (candidate_id,event_id,customer_email,company_key,source_type,sales_status_raw,contact_mode_raw,
             sales_triggers_raw,created_at,updated_at)
            VALUES ('SC:auto','E01','a@example.com','가나','sales_handoff_csv','자동 후보','메일','설문','x','x')""")
        self.assertEqual(self.perf()["handoffCustomerCount"], 0)

    def test_performance_endpoint_does_not_load_or_run_demand_analysis(self):
        self.request("Q001", inquiry_id="R001")
        with mock.patch.object(sales, "_groups_with_demand", side_effect=AssertionError("analysis must not run")):
            self.assertEqual(self.perf()["totalRequestCount"], 1)

    def test_actual_routes_deduplicate_customer_but_keep_records(self):
        self.request("Q001", inquiry_id="R001")
        self.request("Q002", origin="맞춤 메일", inquiry_id=None, case_id="PM-E01-a@example.com")
        stats = self.perf()
        self.assertEqual((stats["handoffCustomerCount"], stats["handoffRecordCount"]), (1, 2))
        self.assertEqual(stats["routes"], {"custom_mail": 1, "inquiry_reply": 1, "historical_followup": 0})

    def test_new_work_performance_matrix(self):
        cases = (
            ("Q001", "checking", None, None, None, 0, 0),
            ("Q002", "replied", "direct", "안내 완료", 1, 1, 0),
            ("Q003", "replied", "direct", "추가 진행 예정", 0, 1, 1),
            ("Q004", "replied", "direct", "연락 안 닿음", 1, 1, 0),
            ("Q005", "replied", "marketing", None, 1, 1, 0),
            ("Q006", "transferred", None, None, 1, 0, 0),
        )
        for request_id, status, mode, result, sales_lead, completed, performance_count in cases:
            with self.subTest(request_id=request_id):
                self.request(request_id, status=status, reply_mode=mode, contact_result=result,
                             contacted_at="2026-09-23" if mode == "direct" else None,
                             sales_lead=sales_lead, inquiry_id="R" + request_id[1:])
                stats = self.perf()
                self.assertEqual(stats["totalRequestCount"], int(request_id[1:]))
                self.assertEqual(stats["completedRequestCount"], sum(row[5] for row in cases[:int(request_id[1:])]))
                self.assertEqual(stats["salesPerformanceCount"], sum(row[6] for row in cases[:int(request_id[1:])]))

    def test_additional_progress_requires_completed_direct_reply_but_not_sales_lead(self):
        self.request("Q001", status="replied", reply_mode="direct", contact_result="추가 진행 예정",
                     contacted_at="2026-09-23", sales_lead=0, inquiry_id="R001")
        stats = self.perf()
        self.assertEqual((stats["completedRequestCount"], stats["salesPerformanceCount"]), (1, 1))
        self.assertEqual(stats["salesPerformanceConversionRate"], 100.0)

    def test_additional_progress_without_completed_reply_is_not_performance(self):
        self.request("Q001", status="checking", reply_mode="direct", contact_result="추가 진행 예정",
                     contacted_at="2026-09-23", sales_lead=1, inquiry_id="R001")
        self.assertEqual(self.perf()["salesPerformanceCount"], 0)

    def test_same_customer_separate_requests_count_separately(self):
        self.request("Q001", inquiry_id="R001")
        self.request("Q002", origin="맞춤 메일", inquiry_id=None, case_id="PM-E01-a@example.com")
        self.assertEqual(self.perf()["totalRequestCount"], 2)
        listed = sales.list_sales_requests(event_id="E01", search=None, source_type=None,
                                           page=1, page_size=20, sort_order="desc")
        self.assertEqual((listed["total"], {item["requestId"] for item in listed["items"]}),
                         (2, {"request:Q001", "request:Q002"}))

    def test_direct_reply_api_does_not_require_sales_lead_checkbox(self):
        self.request("Q001", inquiry_id="R001")
        body = department_requests.ReplyBody(
            mode="direct", contactedAt="2026-09-24", result="추가 진행 예정", memo="후속 상담 예정"
        )
        department_requests.reply_request("Q001", body)
        stored = self.sql("SELECT status,reply_mode,contact_result,sales_lead FROM department_requests WHERE request_id='Q001'")[0]
        self.assertEqual(stored, {"status": "replied", "reply_mode": "direct",
                                  "contact_result": "추가 진행 예정", "sales_lead": 0})
        self.assertEqual(self.perf()["salesPerformanceCount"], 1)

    def test_historical_handoff_and_quote_are_conservative(self):
        self.sql("""INSERT INTO interactions
            (interaction_id,event_id,name,company,contact_date,method,memo,result,email,source_event_id)
            VALUES ('I1','E01','가','가나','2026-09-01','전화','답변만 전달함','영업팀에 전달','a@example.com','E01')""")
        self.sql("""INSERT INTO interactions
            (interaction_id,event_id,name,company,contact_date,method,memo,result,email,source_event_id)
            VALUES ('I2','E01','나','다라','2026-09-02','전화','진단 견적을 요청함','소개서 발송','b@example.com','E01')""")
        stats = self.perf()
        self.assertEqual((stats["totalRequestCount"], stats["salesPerformanceCount"]), (1, 1))
        self.assertEqual(stats["salesPerformanceConversionRate"], 0.0)

    def test_meeting_coordination_and_future_records_are_excluded(self):
        self.sql("""INSERT INTO interactions
            (interaction_id,event_id,name,company,contact_date,method,memo,result,email,source_event_id)
            VALUES ('I1','E01','가','가나','2026-09-01','전화','미팅 관심','미팅 일정 조율 중','a@example.com','E01')""")
        self.sql("""INSERT INTO interactions
            (interaction_id,event_id,name,company,contact_date,method,memo,result,email,source_event_id)
            VALUES ('I2','E01','나','다라','2026-10-01','전화','견적을 요청함','영업팀에 전달','b@example.com','E01')""")
        self.assertEqual(self.perf()["salesInquiryCount"], 0)
        self.assertEqual(self.perf()["handoffCustomerCount"], 0)

    def test_zero_denominator_is_unavailable(self):
        self.sql("""INSERT INTO interactions
            (interaction_id,event_id,name,company,contact_date,method,memo,result,email,source_event_id)
            VALUES ('I1','E01','나','다라','2026-09-02','전화','견적을 요청함','소개서 발송','b@example.com','E01')""")
        self.assertIsNone(self.perf()["salesPerformanceConversionRate"])

    def test_event_link_does_not_duplicate_across_attendance(self):
        self.sql("INSERT INTO participation(event_id,email,name,company,title,attended,is_test) VALUES ('E02','a@example.com','가','가나','팀장','Y',0)")
        self.request("Q001", inquiry_id="R001", event_id="E01")
        self.assertEqual(self.perf("E01")["handoffCustomerCount"], 1)
        self.assertEqual(self.perf("E02")["handoffCustomerCount"], 0)

    def test_analysis_cache_preparation_does_not_change_inquiry_outcome(self):
        self.request("Q001", inquiry_id="R001")
        con = connect()
        try:
            with con:
                ids = performance.prepare_analysis_candidates(con, "E01")
        finally:
            con.close()
        self.assertEqual(len(ids), 1)
        self.assertEqual(self.perf()["salesInquiryCount"], 0)
        self.assertEqual(len(self.sql("SELECT * FROM sales_candidate_evidence WHERE source_record_key LIKE 'performance:%'")), 1)
        con = connect()
        try:
            with con:
                sales_analyze.link_source_records(con)
            row = con.execute("SELECT source_payload_json FROM sales_candidate_evidence WHERE source_record_key LIKE 'performance:%'").fetchone()
            self.assertIn("고객 문의 원문", row["source_payload_json"])
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
