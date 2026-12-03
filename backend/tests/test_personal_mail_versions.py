"""맞춤 메일 승인·예약 때 화면이 본 초안 버전 비교 (backend/app/personal_mail.py). 임시 DB."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.app import personal_mail as pm
from backend.custom_mail import store
from backend.db import event_data as ed
from backend.db.conn import connect, now, today

STAMP = "2026-09-11 10:00:00"


def row(email, subject="제목", body="본문"):
    return {"event_id": "E08", "event_name": "시험 특강", "email": email, "name": email[:1], "company": "가나", "title": "팀장",
            "consent": "Y", "branch": "ARTICLE", "approval": "묶음 승인", "send_by": "", "pre_question": "", "survey_topic": "",
            "subject": subject, "body": body, "sentence_source": "template", "answer": "", "assigned_staff": "", "contact_mode": "",
            "promise_due": "", "article": "", "article_reason": "", "note": "", "lint": ""}


class VersionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        ed.upsert_event(con, {"event_id": "E08", "event_name": "시험 특강", "event_date": "2026-09-10"}, today(),
                        now().strftime("%Y-%m-%d %H:%M:%S"))
        people = ["a", "b", "c"]
        ed.replace_event_participation(con, "E08", [
            {"event_id": "E08", "email": f"{n}@x.example", "name": n, "company": "가나", "company_raw": "가나", "title": "팀장",
             "pre_question": None, "attended": "Y", "consent": "Y", "note": None, "source_file": "t.xlsx", "source_row": i + 2, "is_test": False}
            for i, n in enumerate(people)])
        con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                    " VALUES ('E08', 'attendance', 't.xlsx', 3, ?, 'upload')", [STAMP])
        for n in people:
            store.save_row(con, row(f"{n}@x.example"), "h", STAMP)
        con.commit()
        con.close()

    def regenerate(self, name, body="새 본문", at="2026-09-11 11:00:00"):
        con = connect()
        with con:
            store.save_row(con, row(f"{name}@x.example", body=body), "h2", at)
        con.close()

    def person(self, name):
        return next(r for r in pm.personal_mail_detail("E08")["recipients"] if r["email"] == f"{name}@x.example")

    def refused(self, call):
        with self.assertRaises(HTTPException) as raised:
            call()
        return raised.exception

    def test_detail_carries_the_draft_version(self):
        self.assertEqual(self.person("a")["version"], STAMP)
        self.regenerate("a")
        self.assertEqual(self.person("a")["version"], "2026-09-11 11:00:00")

    def test_same_version_approves(self):
        v = self.person("a")["version"]
        out = pm.personal_mail_approve("E08", "a@x.example", pm.VersionBody(version=v))
        self.assertEqual(out["result"], {"approved": 1})
        self.assertTrue(self.person("a")["approved"])

    def test_different_version_is_refused_and_nothing_changes(self):
        seen = self.person("a")["version"]
        self.regenerate("a")
        error = self.refused(lambda: pm.personal_mail_approve("E08", "a@x.example", pm.VersionBody(version=seen)))
        self.assertEqual(error.status_code, 409)
        self.assertEqual(error.detail["code"], "stale_draft")
        self.assertEqual(error.detail["emails"], ["a@x.example"])
        con = connect()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM personal_mail_drafts").fetchone()[0], 0)
        con.close()
        fresh = self.person("a")
        self.assertEqual(fresh["body"], "새 본문")
        self.assertFalse(fresh["approved"])
        self.assertEqual(pm.personal_mail_approve("E08", "a@x.example", pm.VersionBody(version=fresh["version"]))["result"], {"approved": 1})

    def test_without_a_version_it_works_as_before(self):
        self.regenerate("a")
        self.assertEqual(pm.personal_mail_approve("E08", "a@x.example")["result"], {"approved": 1})
        self.assertEqual(pm.personal_mail_approve("E08", "b@x.example", pm.VersionBody())["result"], {"approved": 1})

    def test_bulk_approves_matching_rows_and_lists_the_rest(self):
        seen = {f"{n}@x.example": self.person(n)["version"] for n in "abc"}
        self.regenerate("b")
        out = pm.personal_mail_approve_selected("E08", pm.SelectedBody(emails=list(seen), versions=seen))
        self.assertEqual(out["result"], {"approved": 2, "skipped": 0, "stale": ["b@x.example"]})
        self.assertEqual([self.person(n)["approved"] for n in "abc"], [True, False, True])
        # 모두 달라졌으면 409
        self.regenerate("b", body="또 새 본문", at="2026-09-11 12:00:00")
        error = self.refused(lambda: pm.personal_mail_approve_selected("E08", pm.SelectedBody(emails=["b@x.example"], versions=seen)))
        self.assertEqual((error.status_code, error.detail["emails"]), (409, ["b@x.example"]))
        # 버전을 안 보내면 지금처럼
        self.assertEqual(pm.personal_mail_approve_selected("E08", pm.SelectedBody(emails=["b@x.example"]))["result"]["approved"], 1)

    def test_send_skips_rows_whose_draft_changed(self):
        for n in "ab":
            pm.personal_mail_approve("E08", f"{n}@x.example")
        seen = {f"{n}@x.example": self.person(n)["version"] for n in "ab"}
        con = connect()   # 승인된 행은 보통 다시 만들지 않음. 문장은 같고 버전만 달라진 경우를 직접 만든다 (문장이 달라지면 승인 자체가 풀림)
        with con:
            store.save_row(con, row("b@x.example"), "h2", "2026-09-11 11:00:00")
        con.close()
        out = pm.personal_mail_send("E08", pm.SendBody(mode="now", versions=seen))
        self.assertEqual((out["result"]["count"], out["result"]["stale"]), (1, ["b@x.example"]))
        self.assertEqual(self.person("a")["status"], "sent")
        self.assertEqual(self.person("b")["status"], "review")
        error = self.refused(lambda: pm.personal_mail_send("E08", pm.SendBody(mode="now", versions=seen)))
        self.assertEqual(error.status_code, 409)

    def test_editing_and_excluding_ignore_versions(self):
        self.regenerate("a")
        pm.personal_mail_edit("E08", "a@x.example", pm.DraftBody(subject="직접", body="고침"))
        self.assertTrue(self.person("a")["edited"])
        pm.personal_mail_exclude("E08", "b@x.example", pm.ExcludedBody(excluded=True))
        self.assertTrue(self.person("b")["excluded"])


if __name__ == "__main__":
    unittest.main()
