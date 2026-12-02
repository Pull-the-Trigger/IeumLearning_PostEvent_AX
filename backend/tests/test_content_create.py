"""발행 글 한 건 저장 (backend/app/data_uploads.py POST /contents). 임시 DB 에 라우트 함수를 직접 부름."""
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
from backend.tests.test_data_uploads import CONTENT, upload


def body(**kw):
    base = {"publishedDate": "2026-09-01", "channel": "블로그", "title": "새 글", "topic": "주제", "audience": "교육 담당자",
            "url": "https://example.com/new"}
    return du.ContentBody(**{**base, **kw})


class ContentCreateTest(unittest.TestCase):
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
        con.commit()
        con.close()

    def rows(self, sql="SELECT content_id, published_date, channel, title, topic, audience, url FROM contents ORDER BY 1"):
        con = connect()
        try:
            return [tuple(r) for r in con.execute(sql)]
        finally:
            con.close()

    def test_ids_start_at_c101_and_ignore_file_numbers(self):
        du.contents_save(upload({**CONTENT, "번호": 36}))   # 03 파일 번호(1~100)는 직접 등록 번호에 영향 없음
        first, second = du.content_create(body()), du.content_create(body(title="또 새 글"))
        self.assertEqual((first["contentId"], second["contentId"]), ("C101", "C102"))
        self.assertEqual(self.rows()[1], ("C101", "2026-09-01", "블로그", "새 글", "주제", "교육 담당자", "https://example.com/new"))

    def test_file_upload_cannot_use_direct_registration_numbers(self):
        du.content_create(body())   # C101
        later = {**CONTENT, "번호": 101, "제목": "겹치는 글"}
        preview = du.contents_preview(upload(CONTENT, later))
        self.assertFalse(preview["canSave"])
        self.assertTrue(any("번호는 100 이하" in e for e in preview["errors"]))
        self.assertEqual([(i["line"], i["reason"]) for i in preview["rowsPreview"]["skipped"]], [(3, "번호가 100 보다 큼")])
        with self.assertRaises(HTTPException):
            du.contents_save(upload(CONTENT, later))
        self.assertEqual(self.rows("SELECT content_id, title FROM contents"), [("C101", "새 글")])   # 직접 등록한 글은 그대로
        self.assertTrue(du.contents_preview(upload({**CONTENT, "번호": 100}))["canSave"])   # 100 은 파일 번호

    def test_blank_optional_fields_are_null(self):
        du.content_create(body(channel=" ", topic="", audience=None, url=""))
        self.assertEqual(self.rows(), [("C101", "2026-09-01", None, "새 글", None, None, None)])

    def test_keyword_candidates_refresh_like_file_upload(self):
        with mock.patch.object(auto_analysis, "schedule_keywords") as keywords:
            result = du.content_create(body())
        keywords.assert_called_once()
        self.assertIn("뉴스레터 키워드 후보를 다시 만드는 중이에요.", result["autoAnalysis"]["lines"])

    def test_rejects_future_date_bad_url_and_blank_title(self):
        for kw, message in ((dict(publishedDate="2026-09-18"), "기준일(2026-09-17) 뒤"), (dict(publishedDate="어제"), "발행일"),
                            (dict(url="javascript:alert(1)"), "http"), (dict(title=" "), "제목")):
            with self.assertRaises(HTTPException, msg=str(kw)) as caught:
                du.content_create(body(**kw))
            self.assertIn(message, caught.exception.detail, str(kw))
        self.assertEqual(self.rows(), [])

    def test_base_date_itself_is_allowed(self):
        du.content_create(body(publishedDate="2026-09-17"))
        self.assertEqual(len(self.rows()), 1)


if __name__ == "__main__":
    unittest.main()
