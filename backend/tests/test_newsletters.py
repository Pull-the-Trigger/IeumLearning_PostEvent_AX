"""뉴스레터 저장 API. 임시 DB 에 라우트 함수를 직접 부름 (main 을 import 하지 않아 실제 DB 를 건드리지 않음)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.app import newsletters as nl
from backend.app.dashboard import _newsletter_task
from backend.app.newsletter_audience import AudiencePreviewRequest, audience_preview
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema


class NewsletterApiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        for i, (title, consent) in enumerate([("대표이사", "Y"), ("HR 담당", "Y"), ("개발팀장", "Y"), ("대표", "N")]):
            con.execute("INSERT INTO customers (email, name, title, consent) VALUES (?, ?, ?, ?)",
                        [f"p{i}@example.com", f"고객{i}", title, consent])
        con.commit()
        ensure_schema(con)
        con.close()

    def items(self):
        return {item["id"]: item for item in nl.list_newsletters()["items"]}

    def assert_status(self, code, call, *args):
        with self.assertRaises(HTTPException) as caught:
            call(*args)
        self.assertEqual(caught.exception.status_code, code)

    def test_history_is_seeded_once(self):
        con = connect()
        ensure_schema(con)
        con.close()
        items = nl.list_newsletters()["items"]
        self.assertEqual([i["id"] for i in items], ["newsletter-history-may", "newsletter-history-june"])
        self.assertTrue(all(i["historical"] and i["recipientCount"] is None and i["updatedAt"] is None for i in items))

    def test_create_uses_today_and_is_empty(self):
        record = nl.create_newsletter()
        self.assertEqual((record["status"], record["createdAt"], record["updatedAt"]), ("draft", "2026-09-17", "2026-09-17"))
        item = self.items()[record["id"]]
        self.assertTrue(item["empty"])
        self.assertEqual(item["recipientCount"], 3)
        self.assertEqual(nl.list_newsletters()["items"][0]["id"], record["id"])

    def test_save_and_list(self):
        record = nl.create_newsletter()
        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-09-20"}):
            saved = nl.save_newsletter(record["id"], {**record, "title": "9월호", "wizardStep": 2, "keywordsConfirmed": True,
                                                     "createdAt": "1999-01-01", "publicationIds": ["a", "b"]})
        self.assertEqual((saved["createdAt"], saved["updatedAt"]), ("2026-09-17", "2026-09-20"))
        self.assertEqual(nl.get_newsletter(record["id"]), saved)
        item = self.items()[record["id"]]
        self.assertEqual((item["title"], item["contentCount"], item["empty"], item["updatedAt"]), ("9월호", 2, False, "2026-09-20"))
        self.assertNotIn("record_json", item)
        self.assertNotIn("wizardStep", item)

    def test_recipient_count_matches_audience_preview(self):
        record = nl.create_newsletter()
        audience = {**record["audience"], "mode": "conditions", "roles": ["경영진"]}
        nl.save_newsletter(record["id"], {**record, "audience": audience})
        item = self.items()[record["id"]]
        self.assertEqual(item["recipientCount"], audience_preview(AudiencePreviewRequest(roles=["경영진"])).count)
        self.assertEqual(item["recipientCount"], 1)
        self.assertTrue(item["audienceConditional"])

    def test_history_and_sent_cannot_change(self):
        history = nl.get_newsletter("newsletter-history-may")
        self.assert_status(409, nl.save_newsletter, history["id"], {**history, "title": "x"})
        self.assert_status(409, nl.delete_newsletter, history["id"])
        record = nl.create_newsletter()
        nl.save_newsletter(record["id"], {**record, "status": "sent", "sentAt": "2026-09-17T01:00:00.000Z"})
        self.assert_status(409, nl.save_newsletter, record["id"], record)
        self.assert_status(409, nl.delete_newsletter, record["id"])

    def test_only_drafts_can_be_deleted(self):
        record = nl.create_newsletter()
        nl.save_newsletter(record["id"], {**record, "status": "review"})
        self.assert_status(409, nl.delete_newsletter, record["id"])
        draft = nl.create_newsletter(nl.CreateNewsletter(record={"id": "draft-2", "title": "초안"}))
        nl.delete_newsletter(draft["id"])
        self.assert_status(404, nl.get_newsletter, draft["id"])

    def test_create_from_browser_draft(self):
        given = {"id": "newsletter-1", "title": "옛 초안", "historical": True, "wizardStep": 3, "updatedAt": "2026-11-26"}
        record = nl.create_newsletter(nl.CreateNewsletter(record=given))
        self.assertEqual((record["id"], record["wizardStep"], record["updatedAt"]), ("newsletter-1", 3, "2026-09-17"))
        self.assertFalse(self.items()["newsletter-1"]["historical"])
        self.assert_status(409, nl.create_newsletter, nl.CreateNewsletter(record=given))
        self.assert_status(400, nl.save_newsletter, "newsletter-1", {**record, "status": "oops"})

    def test_sent_time_is_set_by_server(self):
        record = nl.create_newsletter()
        saved = nl.save_newsletter(record["id"], {**record, "status": "sent", "sentAt": "2026-12-01T01:00:00.000Z"})
        self.assertRegex(saved["sentAt"], r"^2026-09-17 \d\d:\d\d:\d\d$")
        self.assertEqual(self.items()[record["id"]]["sentAt"], saved["sentAt"])

    def test_review_request_time_is_set_once(self):
        record = nl.create_newsletter()
        first = nl.save_newsletter(record["id"], {**record, "status": "review", "reviewRequestedAt": "1999-01-01"})
        self.assertRegex(first["reviewRequestedAt"], r"^2026-09-17 ")
        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-09-20"}):
            again = nl.save_newsletter(record["id"], {**first, "title": "x", "reviewRequestedAt": "1999-01-01"})
        self.assertEqual(again["reviewRequestedAt"], first["reviewRequestedAt"])

    def test_scheduled_back_to_review_is_not_a_request(self):
        record = nl.create_newsletter()
        nl.save_newsletter(record["id"], {**record, "status": "scheduled"})
        saved = nl.save_newsletter(record["id"], {**record, "status": "review"})
        self.assertNotIn("reviewRequestedAt", saved)

    def test_list_deletes_only_day_old_empty_drafts(self):
        for day, record_id, title in (("2026-09-15", "old-empty", ""), ("2026-09-15", "old-written", "초안"),
                                      ("2026-09-16", "yesterday", ""), ("2026-09-17", "today", "")):
            with mock.patch.dict(os.environ, {"DEMO_TODAY": day}):
                nl.create_newsletter(nl.CreateNewsletter(record={"id": record_id, "title": title}))
        items = self.items()
        self.assertNotIn("old-empty", items)
        self.assertTrue(items["yesterday"]["empty"] and items["today"]["empty"])
        self.assertIn("old-written", items)
        self.assertIn("newsletter-history-may", items)

    def test_dashboard_counts_review_and_scheduled(self):
        con = connect()
        self.addCleanup(con.close)
        self.assertEqual((_newsletter_task(con)["count"], _newsletter_task(con)["tone"]), (0, "complete"))
        for status in ("draft", "review", "scheduled", "sent"):
            nl.create_newsletter(nl.CreateNewsletter(record={"id": status, "status": status}))
        self.assertEqual((_newsletter_task(con)["count"], _newsletter_task(con)["tone"]), (2, "pending"))


if __name__ == "__main__":
    unittest.main()
