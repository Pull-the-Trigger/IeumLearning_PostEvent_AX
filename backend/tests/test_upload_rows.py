"""참가자 명단·후속 연락 기록·발행 글 업로드의 행 단위 미리보기 (rowsPreview). 미리보기 숫자 = 저장 결과 숫자."""
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from fastapi import HTTPException, UploadFile

from backend.app import auto_analysis
from backend.app import data_uploads as du
from backend.app import uploads
from backend.custom_mail import generate
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema
from backend.tests.test_data_uploads import CONTACT, CONTENT, upload


def roster(*people):
    rows = [{"이메일": email, "이름": name, "회사": "가나", "직함": title, "사전 질문": "", "출석": attended, "수신 동의": "Y"}
            for email, name, title, attended in people]
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
    buf.seek(0)
    return UploadFile(buf, filename="E08_참가자명단.xlsx")


class RowsPreviewTest(unittest.TestCase):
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
        con.execute("INSERT INTO events (event_id, event_name, event_date) VALUES ('E08', '시험 특강', '2026-09-10')")
        con.commit()
        con.close()

    def numbers(self, rp):
        return (rp["fileRows"], rp["newRows"], rp["changedRows"], rp["sameRows"], rp["skippedRows"], rp["saveRows"])

    def test_contents_new_changed_same_and_skipped(self):
        du.contents_save(upload(CONTENT, {**CONTENT, "번호": 2, "제목": "둘째"}))
        file = (CONTENT, {**CONTENT, "번호": 2, "제목": "바뀐 둘째"}, {**CONTENT, "번호": 3, "제목": "셋째"},
                {**CONTENT, "번호": 4, "발행일": "2026-09-18"})
        preview = du.contents_preview(upload(*file))["rowsPreview"]
        self.assertEqual(self.numbers(preview), (4, 1, 1, 1, 1, 3))
        self.assertEqual(preview["changedSamples"][0]["changes"], [{"field": "제목", "before": "둘째", "after": "바뀐 둘째"}])
        self.assertEqual([(i["line"], i["reason"]) for i in preview["skipped"]], [(5, "발행일이 기준일(2026-09-17) 뒤")])
        saved = du.contents_save(upload(*file))
        self.assertEqual(saved["rowsPreview"], preview)   # 미리보기와 저장 결과가 같은 값
        self.assertEqual((saved["newRows"], saved["updatedRows"], saved["unchangedRows"]), (1, 1, 1))

    def test_contents_error_rows_are_listed_and_block_save(self):
        file = (CONTENT, {**CONTENT, "제목": "번호 중복"}, {**CONTENT, "번호": 3, "제목": ""})
        preview = du.contents_preview(upload(*file))
        self.assertFalse(preview["canSave"])
        rp = preview["rowsPreview"]
        self.assertEqual((rp["saveRows"], rp["skippedRows"]), (0, 2))
        self.assertEqual([i["line"] for i in rp["skipped"]], [3, 4])
        self.assertIn("번호가 앞에 이미 나옴", rp["skipped"][0]["reason"])
        self.assertIn("제목 빈 칸", rp["skipped"][1]["reason"])
        with self.assertRaises(HTTPException):
            du.contents_save(upload(*file))

    def test_interactions_changed_fields_and_future_rows(self):
        du.interactions_save(upload(CONTACT))
        file = ({**CONTACT, "메모": "바뀐 메모"}, {**CONTACT, "이름": "이둘"}, {**CONTACT, "이름": "박셋", "연락일": "2026-09-30"})
        preview = du.interactions_preview(upload(*file))
        rp = preview["rowsPreview"]
        self.assertEqual(self.numbers(rp), (3, 1, 1, 0, 1, 2))
        self.assertEqual(rp["changedSamples"][0]["changes"], [{"field": "메모", "before": "첫 메모", "after": "바뀐 메모"}])
        self.assertEqual(rp["skipped"][0]["line"], 4)
        saved = du.interactions_save(upload(*file))
        self.assertEqual(saved["rowsPreview"], rp)
        self.assertEqual((saved["newRows"], saved["updatedRows"]), (1, 1))

    def test_attendance_new_changed_same_and_skipped(self):
        uploads.attendance_save("E08", roster(("a@x.com", "가", "팀장", "Y"), ("b@x.com", "나", "과장", "Y"),
                                              ("c@x.com", "다", "대리", "Y")))
        file = roster(("a@x.com", "가", "본부장", "Y"), ("b@x.com", "나", "과장", "Y"), ("d@x.com", "라", "사원", "Y"),
                      ("", "마", "사원", "Y"), ("d@x.com", "라", "사원", "Y"))
        preview = uploads.attendance_preview("E08", file)
        rp = preview["rowsPreview"]
        self.assertEqual(self.numbers(rp), (5, 1, 1, 1, 2, 3))
        self.assertEqual(rp["changedSamples"][0]["changes"], [{"field": "직함", "before": "팀장", "after": "본부장"}])
        self.assertEqual([i["reason"] for i in rp["skipped"]][0], "이메일 빈 칸")
        self.assertEqual(rp["saveRows"], preview["validRows"])
        self.assertTrue(any("명단에서 빠져요" in w for w in preview["warnings"]))   # c@x.com
        file.file.seek(0)
        saved = uploads.attendance_save("E08", file)
        self.assertEqual(saved["rowsPreview"], rp)


if __name__ == "__main__":
    unittest.main()
