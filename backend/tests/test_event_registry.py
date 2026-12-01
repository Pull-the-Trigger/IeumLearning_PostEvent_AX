"""행사 등록 API (backend/app/event_registry.py). 임시 DB 에 라우트 함수를 직접 부름."""
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from fastapi import HTTPException, UploadFile

from backend.app import auto_analysis
from backend.custom_mail import generate
from backend.app import event_registry as reg
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema

ROW = {"행사 ID": "E01", "행사명": "특강", "개최일": "2026-07-09", "유형": "대표 특강", "신청 인원": 96,
       "참석 인원": 80, "감사 메일 발송일": "2026-07-12", "설문 응답 수": 14, "비고": None}


def upload(*rows):
    buf = io.BytesIO()
    pd.DataFrame(list(rows)).to_excel(buf, index=False)
    buf.seek(0)
    return UploadFile(buf, filename="00_행사목록.xlsx")


class EventRegistryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)   # 업로드 뒤 맞춤 메일 초안에 실제 AI 를 부르지 않음
        ai.start()
        self.addCleanup(ai.stop)
        self.addCleanup(auto_analysis.wait_idle)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        ensure_schema(con)
        con.commit()
        con.close()

    def row(self, sql, *args):
        con = connect()
        try:
            r = con.execute(sql, args).fetchone()
            return dict(r) if r else None
        finally:
            con.close()

    def event(self, event_id="E01"):
        return self.row("SELECT * FROM events WHERE event_id = ?", event_id)

    def test_file_preview_does_not_save_then_save(self):
        preview = reg.events_file_preview(upload(ROW))
        self.assertEqual((preview["newEvents"], preview["canSave"]), (1, True))
        self.assertIsNone(self.event())
        reg.events_file_save(upload(ROW))
        saved = self.event()
        self.assertEqual((saved["applied_count"], saved["thanks_mail_date"], saved["thanks_mail_sent"]),
                         (96, "2026-07-12", "Y"))
        self.assertIsNotNone(self.row("SELECT * FROM event_mail_settings WHERE event_id = 'E01'"))

    def test_same_id_is_updated(self):
        reg.events_file_save(upload(ROW))
        changed = {**ROW, "행사명": "바뀐 특강", "감사 메일 발송일": None}
        self.assertEqual(reg.events_file_preview(upload(changed))["updatedEvents"], 1)
        reg.events_file_save(upload(changed))
        saved = self.event()
        self.assertEqual((saved["event_name"], saved["thanks_mail_date"], saved["thanks_mail_sent"]),
                         ("바뀐 특강", None, "N"))
        self.assertEqual(self.row("SELECT COUNT(*) AS n FROM events")["n"], 1)

    def test_columns_missing_from_file_are_kept(self):
        reg.events_file_save(upload(ROW))
        reg.events_file_save(upload({"행사 ID": "E01", "행사명": "특강", "개최일": "2026-07-10"}))
        saved = self.event()
        self.assertEqual((saved["event_date"], saved["applied_count"], saved["thanks_mail_sent"]), ("2026-07-10", 96, "Y"))

    def test_bad_rows_block_the_whole_file(self):
        with self.assertRaises(HTTPException) as caught:
            reg.events_file_save(upload(ROW, {**ROW, "행사 ID": "행사2", "개최일": "7월"}))
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIsNone(self.event())

    def test_single_registration_skips_test_event_number(self):
        reg.events_file_save(upload({**ROW, "행사 ID": "E06"}))
        made = reg.create_event(reg.EventBody(eventName="새 행사", eventDate="2026-10-01"))
        self.assertEqual((made["eventId"], made["created"]), ("E08", True))
        self.assertEqual(self.event("E08")["thanks_mail_sent"], "N")

    def test_single_update_changes_only_sent_fields(self):
        reg.events_file_save(upload(ROW))
        made = reg.create_event(reg.EventBody(eventId="E01", eventName="특강", eventDate="2026-07-09", note="메모"))
        self.assertFalse(made["created"])
        saved = self.event()
        self.assertEqual((saved["note"], saved["applied_count"], saved["thanks_mail_date"]), ("메모", 96, "2026-07-12"))


    def test_future_thanks_mail_date_is_not_recorded(self):
        future = {**ROW, "행사 ID": "E06", "개최일": "2026-09-17", "감사 메일 발송일": "2026-09-28"}   # 기준일 9/17 뒤
        preview = reg.events_file_preview(upload(future))
        self.assertEqual((preview["newEvents"], preview["futureRows"], preview["canSave"]), (1, 1, True))
        self.assertIn("감사 메일 발송일이 기준일(2026-09-17) 뒤인 1행은 발송 기록을 넣지 않아요.", preview["warnings"])
        reg.events_file_save(upload(future))
        saved = self.event("E06")
        self.assertEqual((saved["event_name"], saved["thanks_mail_date"], saved["thanks_mail_sent"]), ("특강", None, "N"))

    def test_future_thanks_mail_date_keeps_stored_record_of_existing_event(self):
        reg.events_file_save(upload(ROW))
        reg.events_file_save(upload({**ROW, "행사명": "바뀐 특강", "감사 메일 발송일": "2026-09-28"}))
        saved = self.event()
        self.assertEqual((saved["event_name"], saved["thanks_mail_date"], saved["thanks_mail_sent"]),
                         ("바뀐 특강", "2026-07-12", "Y"))

    def test_past_and_same_day_thanks_mail_date_is_recorded(self):
        reg.events_file_save(upload({**ROW, "감사 메일 발송일": "2026-09-17"}))
        self.assertEqual(self.event()["thanks_mail_sent"], "Y")
        self.assertEqual(reg.events_file_preview(upload(ROW))["futureRows"], 0)

    def test_single_registration_rejects_future_thanks_mail_date(self):
        with self.assertRaises(HTTPException) as caught:
            reg.create_event(reg.EventBody(eventName="새 행사", eventDate="2026-09-17", thanksMailDate="2026-09-28"))
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIn("기준일(2026-09-17) 뒤", caught.exception.detail)
        self.assertIsNone(self.event("E08"))
        made = reg.create_event(reg.EventBody(eventName="새 행사", eventDate="2026-09-17", thanksMailDate="2026-09-17"))
        self.assertEqual(self.event(made["eventId"])["thanks_mail_sent"], "Y")


if __name__ == "__main__":
    unittest.main()
