"""후속 연락 기록 한 건 저장 (backend/app/data_uploads.py POST /interactions). 임시 DB 에 라우트 함수를 직접 부름."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.app import auto_analysis
from backend.app import data_uploads as du
from backend.custom_mail import generate
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema


def body(**kw):
    base = {"eventId": "E01", "email": "h@example.com", "contactDate": "2026-07-16", "method": "전화",
            "memo": "첫 메모", "result": "회신 없음"}
    return du.InteractionBody(**{**base, **kw})


class InteractionCreateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)
        ai.start()
        self.addCleanup(ai.stop)
        self.addCleanup(auto_analysis.wait_idle)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.executemany("INSERT INTO events (event_id, event_name, event_date) VALUES (?, ?, ?)",
                        [("E01", "특강", "2026-07-09"), ("E02", "다른 특강", "2026-08-09")])
        con.executemany("INSERT INTO customers (email, name, company) VALUES (?, ?, '가나')",
                        [("h@example.com", "김하나"), ("h2@example.com", "김하나")])   # 이름·회사가 같은 두 사람
        con.executemany("INSERT INTO participation (event_id, email, name, company, attended) VALUES ('E01', ?, '김하나', '가나', 'Y')",
                        [("h@example.com",), ("h2@example.com",)])
        con.commit()
        con.close()

    def rows(self, sql="SELECT interaction_id, event_id, name, company, contact_date, method, memo, result, email FROM interactions"):
        con = connect()
        try:
            return [tuple(r) for r in con.execute(sql)]
        finally:
            con.close()

    def test_saves_with_event_and_chosen_participant_even_for_namesakes(self):
        result = du.interaction_create(body(email="H2@example.com"))
        self.assertEqual((result["id"], result["created"]), ("I001", True))
        self.assertEqual(self.rows(), [("I001", "E01", "김하나", "가나", "2026-07-16", "전화", "첫 메모", "회신 없음", "h2@example.com")])
        self.assertIn("맞춤 메일 초안을 만드는 중이에요.", result["autoAnalysis"]["lines"])   # 업로드 뒤와 같은 자동 실행
        self.assertNotIn("뉴스레터 키워드 후보를 다시 만드는 중이에요.", result["autoAnalysis"]["lines"])

    def test_same_key_updates_memo_and_result(self):
        du.interaction_create(body())
        again = du.interaction_create(body(memo="바뀐 메모", result="미팅 잡음"))
        self.assertEqual((again["id"], again["created"]), ("I001", False))
        self.assertEqual(self.rows("SELECT memo, result FROM interactions"), [("바뀐 메모", "미팅 잡음")])

    def test_same_table_and_key_as_file_upload(self):
        from backend.tests.test_data_uploads import upload
        du.interactions_save(upload({"행사 ID": "E01", "이름": "김하나", "회사": "가나", "연락일": "2026-07-16", "방법": "전화",
                                     "메모": "파일 메모", "결과": ""}))
        du.interaction_create(body(email="h@example.com", memo="직접 고친 메모"))
        self.assertEqual(self.rows("SELECT interaction_id, memo FROM interactions"), [("I001", "직접 고친 메모")])

    def test_rejects_bad_input_and_saves_nothing(self):
        for kw, message in ((dict(contactDate="2026-09-18"), "기준일(2026-09-17) 뒤"), (dict(eventId="E09"), "등록되지 않은 행사"),
                            (dict(eventId="E02"), "참가자가 아니에요"), (dict(email="x@example.com"), "참가자가 아니에요"),
                            (dict(memo="  "), "메모"), (dict(contactDate="어제"), "연락일")):
            with self.assertRaises(HTTPException, msg=str(kw)) as caught:
                du.interaction_create(body(**kw))
            self.assertIn(message, caught.exception.detail, str(kw))
        self.assertEqual(self.rows(), [])

    def test_base_date_itself_is_allowed(self):
        du.interaction_create(body(contactDate="2026-09-17"))
        self.assertEqual(self.rows("SELECT contact_date FROM interactions"), [("2026-09-17",)])


if __name__ == "__main__":
    unittest.main()
