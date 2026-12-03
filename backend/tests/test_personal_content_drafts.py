"""맞춤 콘텐츠 메일 초안 저장 API. 임시 DB 에 라우트 함수를 직접 부름 (main 을 import 하지 않아 실제 DB 를 건드리지 않음)."""
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from backend.app import dashboard
from backend.app import personal_content_drafts as pcd
from backend.db.conn import connect
from backend.db.event_data import SCHEMA_PATH, ensure_schema


def draft(person="a", **change):
    values = {"recommendationId": f"C01:{person}@example.com", "sender": "보내는 사람", "subject": "제목", "body": "본문",
              "status": "review", "reviewed": False, "excluded": False, **change}
    return pcd.ContentMailDraft(**values)


class ContentDraftApiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(Path(folder.name) / "test.db"), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        con = connect()
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        con.execute("DROP TABLE content_mail_drafts")  # 표가 없던 기존 DB 처럼 만든 뒤 서버 시작 때 함수로 생성
        ensure_schema(con)
        con.commit()
        con.close()

    def items(self):
        return {item["recommendationId"]: item for item in pcd.list_drafts()["items"]}

    def save(self, value):
        return pcd.save_draft(value.recommendationId, value)

    def assert_status(self, code, call, *args):
        with self.assertRaises(HTTPException) as caught:
            call(*args)
        self.assertEqual(caught.exception.status_code, code)

    def test_save_one(self):
        saved = self.save(draft(body="고친 본문"))
        self.assertTrue(saved["updatedAt"].startswith("2026-09-17 "))
        self.assertEqual(self.items(), {saved["recommendationId"]: saved})

    def test_save_many_is_one_transaction(self):
        pcd.save_drafts(pcd.SaveDrafts(drafts=[draft("a"), draft("b")]))
        self.assertEqual(len(self.items()), 2)
        broken = pcd.SaveDrafts(drafts=[draft("c"), draft("d", status="scheduled", scheduledAt="2026-09-16 09:00")])
        self.assert_status(422, pcd.save_drafts, broken)
        self.assertEqual(len(self.items()), 2)

    def test_sent_time_follows_demo_today(self):
        saved = self.save(draft(status="sent", reviewed=True, sentAt="2020-01-01 00:00"))
        self.assertTrue(saved["sentAt"].startswith("2026-09-17 "))
        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-09-20"}):
            self.assertEqual(self.save(draft(status="sent", reviewed=True))["sentAt"], saved["sentAt"])

    def test_sent_cannot_go_back(self):
        saved = self.save(draft(status="sent", reviewed=True))
        self.assert_status(409, self.save, draft(status="review"))
        self.assertEqual(self.items()[saved["recommendationId"]], saved)

    def test_schedule_before_today_is_rejected(self):
        self.assert_status(422, self.save, draft(status="scheduled", scheduledAt="2026-09-16 09:00"))
        self.assert_status(422, self.save, draft(status="scheduled"))
        self.assertEqual(self.items(), {})
        saved = self.save(draft(status="scheduled", reviewed=True, scheduledAt="2026-09-17 09:00"))
        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-09-20"}):
            self.save(draft(status="scheduled", reviewed=True, scheduledAt=saved["scheduledAt"]))

    def test_send_requires_reviewed_and_not_excluded(self):
        for status, extra in (("sent", {}), ("scheduled", {"scheduledAt": "2026-09-18 09:00"})):
            self.assert_status(409, self.save, draft(status=status, reviewed=False, **extra))
            self.assert_status(409, self.save, draft(status=status, reviewed=True, excluded=True, **extra))
        self.assertEqual(self.items(), {})
        # 검토 완료(저장만)는 제외·미검토여도 막지 않음
        self.save(draft(excluded=True, status="draft"))

    def test_two_week_rule_blocks_other_publication(self):
        def other(**change):
            return draft(recommendationId="C02:a@example.com", reviewed=True, **change)

        self.save(other(status="sent"))  # 오늘 발송
        self.assert_status(409, self.save, draft(status="sent", reviewed=True))
        self.assert_status(409, self.save, draft(status="scheduled", reviewed=True, scheduledAt="2026-09-20 09:00"))
        self.save(draft(status="review", reviewed=True))  # 검토 완료 저장은 가능
        self.save(draft("b", status="sent", reviewed=True))  # 다른 사람은 가능
        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-10-01"}):  # 14일 이상 떨어지면 통과
            self.assertEqual(self.save(draft(status="sent", reviewed=True))["status"], "sent")

    def test_two_week_rule_counts_scheduled_and_unknown_dates(self):
        self.save(draft("a", recommendationId="C02:a@example.com", status="scheduled", reviewed=True, scheduledAt="2026-09-25 10:00"))
        self.assert_status(409, self.save, draft(status="sent", reviewed=True))
        con = connect()
        con.execute("UPDATE content_mail_drafts SET scheduled_at = NULL, draft_json = json_remove(draft_json, '$.scheduledAt')")
        con.commit()
        con.close()
        self.assert_status(409, self.save, draft(status="sent", reviewed=True))  # 날짜를 모르면 막음

    def test_bulk_review_then_send_or_schedule(self):
        people = "abcd"
        pcd.save_drafts(pcd.SaveDrafts(drafts=[draft(p, reviewed=True) for p in people]))
        sent = pcd.save_drafts(pcd.SaveDrafts(drafts=[draft(p, status="sent", reviewed=True) for p in "ab"]))["items"]
        self.assertTrue(all(item["sentAt"].startswith("2026-09-17 ") for item in sent))
        pcd.save_drafts(pcd.SaveDrafts(drafts=[draft(p, status="scheduled", reviewed=True, scheduledAt="2026-09-20 09:00") for p in "cd"]))
        self.assertEqual({k[4]: v["status"] for k, v in self.items().items()}, {"a": "sent", "b": "sent", "c": "scheduled", "d": "scheduled"})
        # 이미 발송된 사람이 섞인 일괄: 보낸 내용은 그대로, 새 건만 반영
        self.assertEqual(pcd.save_drafts(pcd.SaveDrafts(drafts=[draft("a", status="sent", reviewed=True)]))["items"][0]["sentAt"], sent[0]["sentAt"])

    def test_bulk_with_one_blocked_cancels_all(self):
        self.save(draft("z", recommendationId="C02:b@example.com", status="sent", reviewed=True))
        batch = pcd.SaveDrafts(drafts=[draft("a", status="sent", reviewed=True), draft("b", status="sent", reviewed=True)])
        self.assert_status(409, pcd.save_drafts, batch)
        self.assertNotIn("C01:a@example.com", self.items())

    def test_legacy_import_keeps_existing_and_times(self):
        existing = self.save(draft("a", subject="DB 값"))
        pcd.save_drafts(pcd.SaveDrafts(drafts=[
            draft("a", subject="브라우저 값"), draft("b", status="sent", sentAt="2026-09-10 10:00"),
            draft("c", status="scheduled", scheduledAt="2026-09-01 09:00")]), legacy=True)
        items = self.items()
        self.assertEqual(items[existing["recommendationId"]]["subject"], "DB 값")
        self.assertEqual(items["C01:b@example.com"]["sentAt"], "2026-09-10 10:00")
        self.assertEqual(items["C01:c@example.com"]["scheduledAt"], "2026-09-01 09:00")

    def test_dashboard_counts_people_not_handled_this_round(self):
        # 회차 기간 09-10 ~ 09-23, 기준일 09-17. 홈 추천 글(C01)과 다른 글(C02)에서 처리해도 사람 기준으로 뺌
        def other(person, **change):
            return draft(person, recommendationId=f"C02:{person}@example.com", **change)

        with mock.patch.dict(os.environ, {"DEMO_TODAY": "2026-09-01"}):  # 지난 회차
            self.save(other("d", status="draft", excluded=True))
            self.save(other("e", status="sent", reviewed=True))
        self.save(other("a", status="sent", reviewed=True))
        self.save(other("b", status="scheduled", reviewed=True, scheduledAt="2026-09-23 09:00"))
        self.save(other("c", status="draft", excluded=True))
        self.save(other("f", status="scheduled", reviewed=True, scheduledAt="2026-09-24 09:00"))  # 다음 회차 예약
        self.save(other("g"))
        rows = [{"id": f"C01:{p}@example.com", "primary": True, "customer": {"id": f"{p}@example.com"}} for p in "abcdefg"]
        con = connect()
        self.addCleanup(con.close)
        with mock.patch.object(dashboard, "build_personal_content", return_value={"recommendations": {"C01": rows}}):
            left = dashboard._content_recommendations(con, date(2026, 9, 17), date(2026, 9, 10), date(2026, 9, 23))
        self.assertEqual([r["customer"]["id"][0] for r in left], list("defg"))


if __name__ == "__main__":
    unittest.main()
