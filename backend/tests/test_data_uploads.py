"""03 발행 글·04 후속 연락 기록 업로드 (backend/app/data_uploads.py). 임시 DB 에 라우트 함수를 직접 부름."""
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from fastapi import HTTPException, UploadFile

from backend.custom_mail import generate
from backend.app import auto_analysis
from backend.app import data_uploads as du
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema

CONTENT = {"번호": 1, "발행일": "2026-07-05", "채널": "블로그", "제목": "글 하나", "주제": "주제",
           "대상 독자": "교육 담당자", "링크": "https://example.com/1"}
CONTACT = {"행사 ID": "E01", "이름": "김하나", "회사": "가나", "연락일": "2026-07-16", "방법": "전화",
           "메모": "첫 메모", "결과": "회신 없음"}


def upload(*rows):
    buf = io.BytesIO()
    pd.DataFrame(list(rows)).to_excel(buf, index=False)
    buf.seek(0)
    return UploadFile(buf, filename="upload.xlsx")


class DataUploadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)   # 업로드 뒤 맞춤 메일 초안에 실제 AI 를 부르지 않음
        ai.start()
        self.addCleanup(ai.stop)
        self.addCleanup(auto_analysis.wait_idle)  # 발행 글 저장 뒤 키워드 후보를 백그라운드로 만듦
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.commit()
        con.close()

    def rows(self, sql):
        con = connect()
        try:
            return [tuple(r) for r in con.execute(sql)]
        finally:
            con.close()

    def counts(self, result):
        return result["newRows"], result["updatedRows"], result["unchangedRows"]

    def test_contents_same_number_updates(self):
        self.assertEqual(self.counts(du.contents_save(upload(CONTENT))), (1, 0, 0))
        changed = {**CONTENT, "제목": "바뀐 제목"}
        second = {**CONTENT, "번호": 2}
        self.assertEqual(self.counts(du.contents_preview(upload(changed, second))), (1, 1, 0))
        self.assertEqual(self.rows("SELECT title FROM contents"), [("글 하나",)])
        du.contents_save(upload(changed, second))
        self.assertEqual(self.rows("SELECT content_id, title FROM contents ORDER BY 1"),
                         [("C001", "바뀐 제목"), ("C002", "글 하나")])

    def test_contents_error_saves_nothing(self):
        with self.assertRaises(HTTPException):
            du.contents_save(upload(CONTENT, {**CONTENT, "번호": None}))
        self.assertEqual(self.rows("SELECT * FROM contents"), [])

    def test_interactions_same_record_updates_and_reupload_adds_nothing(self):
        twice = (CONTACT, {**CONTACT, "메모": "같은 날 두 번째"})
        self.assertEqual(self.counts(du.interactions_save(upload(*twice))), (2, 0, 0))
        self.assertEqual(self.counts(du.interactions_save(upload(*twice))), (0, 0, 2))
        changed = ({**CONTACT, "결과": "미팅 잡음"}, twice[1], {**CONTACT, "연락일": "2026-07-20"})
        self.assertEqual(self.counts(du.interactions_save(upload(*changed))), (1, 1, 1))
        self.assertEqual(self.rows("SELECT interaction_id, result, event_id, source_event_id FROM interactions ORDER BY 1"),
                         [("I001", "미팅 잡음", None, "E01"), ("I002", "회신 없음", None, "E01"),
                          ("I003", "회신 없음", None, "E01")])

    def test_interactions_link_to_registered_roster(self):
        con = connect()
        con.execute("INSERT INTO events (event_id, event_name, event_date) VALUES ('E01', '특강', '2026-07-09')")
        con.execute("INSERT INTO customers (email, name, company) VALUES ('h@example.com', '김하나', '가나')")
        con.execute("INSERT INTO participation (event_id, email, name, company, attended)"
                    " VALUES ('E01', 'h@example.com', '김하나', '가나', 'Y')")
        con.commit()
        con.close()
        preview = du.interactions_preview(upload(CONTACT))
        self.assertEqual((preview["linkedRows"], preview["unlinkedRows"]), (1, 0))
        du.interactions_save(upload(CONTACT))
        self.assertEqual(self.rows("SELECT event_id, email FROM interactions"), [("E01", "h@example.com")])


    def test_contents_after_base_date_are_not_added(self):
        later = {**CONTENT, "번호": 2, "발행일": "2026-09-18"}   # 기준일 9/17 뒤
        same_day = {**CONTENT, "번호": 3, "발행일": "2026-09-17"}
        preview = du.contents_preview(upload(CONTENT, later, same_day))
        self.assertEqual((preview["rowCount"], preview["futureRows"], self.counts(preview)), (3, 1, (2, 0, 0)))
        self.assertIn("발행일이 기준일(2026-09-17) 뒤인 1행은 넣지 않아요.", preview["warnings"])
        saved = du.contents_save(upload(CONTENT, later, same_day))
        self.assertEqual((saved["futureRows"], self.counts(saved)), (1, (2, 0, 0)))
        self.assertEqual(self.rows("SELECT content_id FROM contents ORDER BY 1"), [("C001",), ("C003",)])

    def test_interactions_after_base_date_are_not_added(self):
        later = {**CONTACT, "연락일": "2026-09-30"}
        blank = {**CONTACT, "이름": "이둘", "연락일": None}
        preview = du.interactions_preview(upload(CONTACT, later, blank))
        self.assertEqual((preview["rowCount"], preview["futureRows"], self.counts(preview)), (3, 1, (2, 0, 0)))
        self.assertIn("연락일이 기준일(2026-09-17) 뒤인 1행은 넣지 않아요.", preview["warnings"])
        du.interactions_save(upload(CONTACT, later, blank))
        self.assertEqual(self.rows("SELECT name, contact_date FROM interactions ORDER BY 1"),
                         [("김하나", "2026-07-16"), ("이둘", None)])

    def test_file_with_only_later_rows_cannot_be_saved(self):
        with self.assertRaises(HTTPException):
            du.interactions_save(upload({**CONTACT, "연락일": "2026-10-06"}))
        self.assertEqual(self.rows("SELECT * FROM interactions"), [])


if __name__ == "__main__":
    unittest.main()
