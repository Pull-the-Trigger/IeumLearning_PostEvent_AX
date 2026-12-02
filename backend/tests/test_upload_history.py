"""데이터 관리 등록 이력 (backend/app/upload_history.py). 임시 DB 에 라우트 함수를 직접 부름."""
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
from backend.app import event_registry as er
from backend.app import upload_history as uh
from backend.app import uploads
from backend.custom_mail import generate
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema
from backend.tests.test_auto_analysis import attendance_file
from backend.tests.test_data_uploads import CONTACT, CONTENT, upload


class UploadHistoryTest(unittest.TestCase):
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

    def history(self, kinds=""):
        return uh.data_uploads(kinds)

    def test_each_save_adds_one_row_with_same_numbers(self):
        later = {**CONTENT, "번호": 2, "발행일": "2026-09-18"}   # 기준일 뒤
        saved = du.contents_save(upload(CONTENT, later))
        du.contents_save(upload(CONTENT, later))
        rows = self.history("contents")
        self.assertEqual(len(rows), 2)
        first = rows[1]   # 최신순이라 처음 저장이 뒤
        self.assertEqual((first["newRows"], first["changedRows"], first["sameRows"], first["skippedRows"], first["fileRows"]),
                         (saved["newRows"], saved["updatedRows"], saved["unchangedRows"], saved["futureRows"], saved["rowCount"]))
        self.assertEqual(first["result"], "저장됨 · 새 1 · 바뀜 0 · 그대로 0 · 1행 제외")
        self.assertEqual(rows[0]["result"], "저장됨 · 새 0 · 바뀜 0 · 그대로 1 · 1행 제외")
        self.assertEqual(first["kindLabel"], "발행 글")

    def test_failed_save_leaves_no_history(self):
        with self.assertRaises(HTTPException):
            du.interactions_save(upload({**CONTACT, "연락일": "2026-10-06"}))
        self.assertEqual(self.history(), [])

    def test_events_attendance_interactions_are_recorded(self):
        buf = io.BytesIO()
        pd.DataFrame([{"행사 ID": "E09", "행사명": "새 행사", "개최일": "2026-09-01"}]).to_excel(buf, index=False)
        buf.seek(0)
        with mock.patch.object(er, "_refresh_mails"):
            er.events_file_save(UploadFile(buf, filename="events.xlsx"))
        uploads.attendance_save("E08", attendance_file(("김하나", ""), ("이두리", "")))
        du.interactions_save(upload(CONTACT))
        by_kind = {r["kind"]: r for r in self.history()}
        self.assertEqual(set(by_kind), {"events", "attendance", "interactions"})
        self.assertEqual(by_kind["events"]["result"], "저장됨 · 새 1 · 바뀜 0 · 그대로 0")
        self.assertEqual((by_kind["attendance"]["eventId"], by_kind["attendance"]["eventName"], by_kind["attendance"]["result"]),
                         ("E08", "시험 특강", "저장됨 · 새 2 · 바뀜 0 · 그대로 0"))
        self.assertEqual(by_kind["interactions"]["fileName"], "upload.xlsx")
        self.assertEqual([r["kind"] for r in self.history("attendance,survey")], ["attendance"])

    def test_old_event_uploads_are_merged_without_duplicates(self):
        con = connect()
        con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                    " VALUES ('E08', 'attendance', '원본.xlsx', 30, '2026-07-01 09:00:00', 'initial_load')")
        con.commit()
        con.close()
        uploads.attendance_save("E08", attendance_file(("김하나", "")))   # event_uploads 와 upload_history 에 모두 남음
        rows = self.history("attendance")
        self.assertEqual([r["result"] for r in rows], ["저장됨 · 새 1 · 바뀜 0 · 그대로 0", "처음 적재"])   # 새 저장은 한 번만 (겹치지 않음)
        self.assertEqual(rows[1]["fileName"], "원본.xlsx")

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(HTTPException):
            self.history("nope")


if __name__ == "__main__":
    unittest.main()
