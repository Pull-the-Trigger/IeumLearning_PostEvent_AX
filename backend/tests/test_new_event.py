"""config.json 에 없는 새 행사(빈 링크·승인 막기)와 맞춤 메일 기존 발송 간주의 행사별 설정. 임시 DB."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.custom_mail import generate
from backend.app import auto_analysis, event_registry, personal_mail, thanks, uploads
from backend.db import event_data as ed
from backend.db.conn import connect, now, today
from backend.tests.test_auto_analysis import attendance_file


class NewEventTest(unittest.TestCase):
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
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        for event_id, date in (("E01", "2026-07-09"), ("E08", "2026-09-10")):
            ed.upsert_event(con, {"event_id": event_id, "event_name": "특강", "event_date": date}, today(),
                            now().strftime("%Y-%m-%d %H:%M:%S"))
        con.commit()
        con.close()

    def row(self, sql):
        con = connect()
        try:
            r = con.execute(sql).fetchone()
            return dict(r) if r else None
        finally:
            con.close()

    def refused(self):
        with self.assertRaises(HTTPException) as raised:
            thanks.thanks_approve("E08", thanks.ApproveBody(mode="now"))
        return raised.exception.status_code, raised.exception.detail

    def save_settings(self, survey, slides=""):
        thanks.thanks_settings_save("E08", thanks.MailSettingsBody(
            surveyUrl=survey, slidesUrl=slides, slidesShared=bool(slides), unsharedReason=None if slides else "other"))

    def test_new_event_has_blank_links_and_cannot_be_approved_until_filled(self):
        m = self.row("SELECT * FROM event_mail_settings WHERE event_id = 'E08'")
        self.assertEqual((m["survey_url"], m["slides_url"], m["slides_shared"], m["personal_mail_record_sent"]),
                         ("", "", "Y", "N"))
        saved = uploads.attendance_save("E08", attendance_file(("김하나", ""), ("이두리", "")))
        self.assertEqual(saved["draftCount"], 2)
        self.assertEqual(self.refused(), (409, "설문 링크를 넣어 주세요."))
        con = connect()
        con.execute("UPDATE event_mail_settings SET survey_url = 'https://example.com/s' WHERE event_id = 'E08'")
        con.commit()
        con.close()
        self.assertEqual(self.refused(), (409, "발표 자료 링크를 넣어 주세요."))
        self.save_settings("https://example.com/s")
        self.assertEqual(thanks.thanks_approve("E08", thanks.ApproveBody(mode="now"))["status"], "sent")

    def test_record_sent_is_per_event_and_old_db_gets_the_same_values(self):
        con = connect()
        self.addCleanup(con.close)
        self.assertEqual(personal_mail.record_sent_events(con), {"E01"})
        con.execute("ALTER TABLE event_mail_settings DROP COLUMN personal_mail_record_sent")  # 칸이 없던 기존 DB
        con.commit()
        ed.ensure_schema(con)
        self.assertEqual(personal_mail.record_sent_events(con), {"E01"})
        con.execute("UPDATE event_mail_settings SET personal_mail_record_sent = 'N' WHERE event_id = 'E01'")
        con.commit()
        ed.ensure_schema(con)   # 다시 불러도 DB 값을 덮지 않음
        self.assertEqual(personal_mail.record_sent_events(con), set())


if __name__ == "__main__":
    unittest.main()
