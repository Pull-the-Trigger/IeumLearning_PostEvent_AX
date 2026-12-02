"""업로드 뒤 자동 분석과 설문 [분석하기] (backend/app/auto_analysis.py). 임시 DB, AI 호출은 가짜."""
import importlib
import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from fastapi import HTTPException, UploadFile

from backend.custom_mail import generate
from backend.app import auto_analysis as auto
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema
from backend.question_analysis import run as questions
from backend.survey_analysis import topic_analysis


def attendance_file(*names):
    rows = [{"이메일": f"p{i}@example.com", "이름": name, "회사": "가나", "직함": "팀장", "사전 질문": question,
             "출석": "Y", "수신 동의": "Y"} for i, (name, question) in enumerate(names)]
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
    buf.seek(0)
    return UploadFile(buf, filename="E08_참가자명단.xlsx")


def fake_batch(client, model, question_code, responses, catalog):
    # '없음' 은 의미 없는 응답, 나머지는 주제 하나
    return {"responses": [{"response_key": r.response_key, "meaningful": r.text != "없음",
                           "topics": [{"name": "AI 활용"}] if r.text != "없음" else []} for r in responses]}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)   # 업로드 뒤 맞춤 메일 초안에 실제 AI 를 부르지 않음
        ai.start()
        self.addCleanup(ai.stop)
        self.addCleanup(auto.wait_idle)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.execute("INSERT INTO events (event_id, event_name, event_date) VALUES ('E08', '시험 특강', '2026-09-10')")
        con.commit()
        con.close()

    def rows(self, sql):
        con = connect()
        try:
            return [tuple(r) for r in con.execute(sql)]
        finally:
            con.close()

    def add_surveys(self, *answers):
        con = connect()
        for i, (q4, q5) in enumerate(answers):
            con.execute("INSERT INTO surveys (survey_id, event_id, response_date, q4_helpful_content, q5_wanted_topic)"
                        " VALUES (?, 'E08', '2026-09-11', ?, ?)", [f"S{i}", q4, q5])
        con.commit()
        con.close()


class UploadTest(Base):
    def upload(self):
        from backend.app import uploads
        return uploads.attendance_save("E08", attendance_file(("김하나", "AI 도입 사례가 궁금합니다"), ("이두리", "없음")))

    def test_attendance_upload_classifies_questions_and_builds_keywords(self):
        saved = self.upload()
        auto.wait_idle()
        self.assertEqual(saved["autoAnalysis"]["lines"][0], "사전 질문 1건 분류함 (분류 못 함 1건).")
        self.assertFalse(saved["autoAnalysis"]["failed"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM question_analysis_items"), [(2,)])
        self.assertEqual(saved["autoAnalysis"]["lines"][1:], ["뉴스레터 키워드 후보를 다시 만드는 중이에요.", "맞춤 메일 초안을 만드는 중이에요."])
        self.assertEqual(self.rows("SELECT kind, status FROM analysis_jobs ORDER BY rowid"),
                         [("keywords", "completed"), ("custom_mails", "completed")])
        self.assertGreater(self.rows("SELECT COUNT(*) FROM newsletter_keyword_candidates")[0][0], 0)

    def test_upload_stays_saved_when_analysis_fails(self):
        with mock.patch.object(questions, "question_topic", side_effect=RuntimeError("boom")):
            saved = self.upload()
        self.assertTrue(saved["autoAnalysis"]["failed"])
        self.assertEqual(saved["autoAnalysis"]["lines"][0], "자동 분석 실패: boom")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM participation"), [(2,)])

    def test_failed_classification_keeps_run_record(self):
        self.upload()
        con = connect()
        con.execute("UPDATE participation SET pre_question = '성과 측정은 어떻게 하나요' WHERE email = 'p0@example.com'")
        con.execute("CREATE TRIGGER fail_types BEFORE INSERT ON question_response_types BEGIN SELECT RAISE(ABORT, 'x'); END")
        con.commit()
        con.close()
        with self.assertRaises(Exception):
            questions.analyze(event_id="E08")
        self.assertIn(("failed", "classification failed"), self.rows("SELECT status, error FROM question_analysis_runs"))

    def test_upload_stays_saved_when_custom_mail_generation_fails(self):
        with mock.patch.object(generate, "run", side_effect=RuntimeError("boom")):
            saved = self.upload()
            auto.wait_idle()
        self.assertFalse(saved["autoAnalysis"]["failed"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM participation"), [(2,)])
        self.assertEqual(self.rows("SELECT status, error FROM analysis_jobs WHERE kind = 'custom_mails'"), [("failed", "boom")])

    def test_old_analysis_jobs_table_accepts_custom_mails(self):
        con = connect()
        con.execute("DROP TABLE analysis_jobs")
        con.execute("CREATE TABLE analysis_jobs (job_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('keywords', 'survey_ai')),"
                    " event_id TEXT, status TEXT NOT NULL, requested_count INTEGER NOT NULL DEFAULT 0, result_json TEXT, error TEXT,"
                    " started_at TEXT NOT NULL, completed_at TEXT)")
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j1', 'keywords', 'completed', 'x')")
        con.commit()
        ensure_schema(con)
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j2', 'custom_mails', 'running', 'x')")
        self.assertEqual([tuple(r) for r in con.execute("SELECT job_id, kind FROM analysis_jobs ORDER BY job_id")],
                         [("j1", "keywords"), ("j2", "custom_mails")])
        con.close()

    def test_keyword_requests_while_running_are_merged(self):
        release, calls = threading.Event(), []

        def slow_build(path):
            calls.append(path)
            release.wait(10)
            return {"active_count": 0}

        with mock.patch.object(auto, "build_keywords", side_effect=slow_build):
            for _ in range(4):
                auto.schedule_keywords()
            release.set()
            auto.wait_idle()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.rows("SELECT status FROM analysis_jobs WHERE kind = 'keywords'"), [("completed",), ("completed",)])


class SurveyAnalysisTest(Base):
    def setUp(self):
        super().setUp()
        self.add_surveys(("실무 사례", "AI 활용"), ("없음", ""))
        self.key = "test-key"
        for patcher in (mock.patch.object(auto, "read_env", side_effect=lambda name: self.key),
                        mock.patch.object(topic_analysis, "_client", return_value=(None, "fake")),
                        mock.patch.object(topic_analysis, "_analyze_batch", side_effect=fake_batch)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def refused(self):
        with self.assertRaises(HTTPException) as raised:
            auto.survey_analysis_start("E08")
        return raised.exception.status_code, raised.exception.detail

    def test_without_key(self):
        self.key = None
        self.assertEqual(auto.survey_analysis_status("E08")["aiAvailable"], False)
        self.assertEqual(self.refused(), (409, auto.NO_KEY_MESSAGE))

    def test_analyzes_once_and_only_new_responses_again(self):
        self.assertEqual(auto.survey_analysis_status("E08")["pendingCount"], 3)
        auto.survey_analysis_start("E08")
        auto.wait_idle()
        status = auto.survey_analysis_status("E08")
        self.assertEqual((status["pendingCount"], status["job"]["status"], status["job"]["requestedCount"]),
                         (0, "completed", 3))
        self.assertEqual(self.refused()[0], 409)
        con = connect()
        con.execute("INSERT INTO surveys (survey_id, event_id, response_date, q5_wanted_topic)"
                    " VALUES ('S9', 'E08', '2026-09-12', '조직 문화')")
        con.commit()
        con.close()
        self.assertEqual(auto.survey_analysis_status("E08")["pendingCount"], 1)

    def test_empty_answers_do_not_leave_status_partial(self):
        main = importlib.import_module("backend.app.main")
        auto.survey_analysis_start("E08")
        auto.wait_idle()
        self.assertEqual(self.rows("SELECT status FROM survey_analysis_items WHERE question_code = 'Q4' ORDER BY status"),
                         [("completed",), ("empty",)])
        self.assertEqual(main.stored_survey_topics("E08", "Q4")["status"], "completed")

    def test_stale_running_job_fails_on_start(self):
        auto._start_job(os.environ["DB_PATH"], "survey_ai", "E08", 1)
        auto.fail_stale_jobs()
        self.assertEqual(auto.survey_analysis_status("E08")["job"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
