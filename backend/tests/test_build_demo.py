"""채운 기준본 만들기(backend/db/build_demo.py)의 AI 없이 확인할 수 있는 부분: 이미 있는 DB 거부, 시각 고정 시계, 일정 정렬·구성,
날짜 순서 검사. 전체 빌드는 AI·시간(수 분) 때문에 돌리지 않음."""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from backend.db import build_demo, conn


class FakeDemo:
    """schedule() 이 부르는 Demo 메서드를 그냥 기록만 하는 대역 (속성 접근은 전부 호출 가능한 가짜)."""

    def __getattr__(self, name):
        return mock.MagicMock(name=name)


class BuildDemoGuardsTest(unittest.TestCase):
    def test_refuses_existing_db_and_missing_base(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "demo.db"
            db.write_bytes(b"x")
            with self.assertRaises(build_demo.BuildError):
                build_demo.build(db, folder)
            self.assertEqual(db.read_bytes(), b"x")
            with self.assertRaises(build_demo.BuildError):
                build_demo.build(Path(folder) / "new.db", folder, base=Path(folder) / "없는기준본.db")
            self.assertFalse((Path(folder) / "new.db").exists())

    def test_cli_passes_options(self):
        with mock.patch.object(build_demo, "build") as fake:
            self.assertEqual(build_demo.main(["--db", "/x/demo.db", "--base", "/x/base.db"]), 0)
            self.assertEqual(fake.call_args.args[0], "/x/demo.db")
            self.assertEqual(fake.call_args.args[2], "/x/base.db")
        with mock.patch.object(build_demo, "build", side_effect=build_demo.BuildError("안 됨")):
            self.assertEqual(build_demo.main(["--db", "/x/demo.db"]), 1)


class ClockTest(unittest.TestCase):
    def setUp(self):
        self.real_datetime = conn.datetime
        self.old_env = os.environ.get("DEMO_TODAY")
        self.addCleanup(self.restore)

    def restore(self):
        conn.datetime = self.real_datetime
        build_demo.CLOCK.base = None
        if self.old_env is None:
            os.environ.pop("DEMO_TODAY", None)
        else:
            os.environ["DEMO_TODAY"] = self.old_env

    def test_now_follows_the_set_day_and_time(self):
        build_demo.install_clock()
        build_demo.at("2026-08-14", "10:00")
        self.assertEqual(conn.today().isoformat(), "2026-08-14")
        stamp = conn.now()
        self.assertEqual(stamp.strftime("%Y-%m-%d"), "2026-08-14")
        self.assertEqual(stamp.strftime("%H"), "10")   # 실제 시각과 상관없이 정한 시각부터
        self.assertIsNotNone(stamp.tzinfo)             # 기존 conn.now() 와 같게 tz 포함
        build_demo.at("2026-09-24", "23:00")
        self.assertEqual(conn.now().strftime("%Y-%m-%d %H"), "2026-09-24 23")

    def test_without_set_time_it_is_the_real_clock(self):
        build_demo.install_clock()
        build_demo.CLOCK.base = None
        os.environ["DEMO_TODAY"] = "2026-09-24"
        self.assertLess(abs((datetime.now(conn.TZ) - conn.datetime.now(conn.TZ)).total_seconds()), 5)


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.plan = build_demo.schedule(FakeDemo())
        self.items = self.plan.ordered()

    def test_chronological_and_ends_on_demo_day(self):
        days = [day for day, _, _, _ in self.items]
        self.assertEqual(days, sorted(days))
        self.assertTrue(all(day <= build_demo.DEMO_DAY for day in days))
        self.assertEqual(days[-1], build_demo.DEMO_DAY)

    def test_same_day_steps_keep_their_order(self):
        labels = [label for _, _, label, _ in self.items]
        for issue in ("7월호", "8월호", "9월호", "10월호"):
            steps = [i for i, label in enumerate(labels) if label.startswith(f"2026년 {issue} ") and
                     any(word in label for word in ("만들기", "제목", "콘텐츠 추천", "원고", "검토 요청"))]
            self.assertEqual([labels[i].split(" ", 2)[2] for i in steps], ["만들기", "제목", "콘텐츠 추천", "원고", "검토 요청"], issue)

    def test_every_planned_inquiry_is_distinct(self):
        answered = [i for i, _, _ in build_demo.INQUIRY_ANSWERS]
        reviewed = [i for i, _ in build_demo.INQUIRY_REVIEW]
        requested = [i for i, *_ in build_demo.INQUIRY_REQUESTS]
        everyone = answered + reviewed + requested
        self.assertEqual(len(everyone), len(set(everyone)))
        self.assertEqual((len(answered), len(reviewed), len(requested)), (6, 2, 3))

    def test_inquiry_steps_come_in_review_then_send_order(self):
        order = {label: n for n, (_, _, label, _) in enumerate(self.items)}
        for inquiry_id, _, _ in build_demo.INQUIRY_ANSWERS:
            self.assertLess(order[f"문의 {inquiry_id} 검토 요청"], order[f"문의 {inquiry_id} 승인 후 발송"])

    def test_nothing_in_the_plan_for_e06_or_e05_send(self):
        labels = " ".join(label for _, _, label, _ in self.items)
        self.assertNotIn("E06 승인", labels)
        self.assertNotIn("E05 발송", labels)
        self.assertNotIn("감사 메일 E05", labels)
        self.assertIn("감사 메일 E03 승인·발송", labels)

    def test_newsletter_dates_match_reply_import_config(self):
        import json
        config = json.loads((Path(build_demo.ROOT) / "backend" / "inquiry" / "import_config.json").read_text(encoding="utf-8"))
        sent = {label: day for day, _, label, _ in self.items if label in ("7월호 발송 완료", "8월호 발송 완료")}
        self.assertEqual(config["newsletter_sent_dates"], [sent["7월호 발송 완료"], sent["8월호 발송 완료"]])


class CheckOrderTest(unittest.TestCase):
    def make_db(self, folder):
        path = Path(folder) / "t.db"
        con = sqlite3.connect(path)
        con.executescript(
            "CREATE TABLE inquiries (inquiry_id, received_at, updated_at, answered_at, channel);"
            "CREATE TABLE inquiry_messages (inquiry_id, direction, kind, sent_at);"
            "CREATE TABLE department_requests (request_id, requested_at, replied_at, contacted_at, closed_at);"
            "CREATE TABLE newsletters (id, historical, status, sent_at, scheduled_at);"
            "CREATE TABLE mail_approvals (draft_id, approved_at);"
            "CREATE TABLE personal_mail_drafts (event_id, email, sent_at);"
            "CREATE TABLE events (event_id, event_date);")
        con.commit()
        con.close()
        return path

    def test_empty_ok_and_reply_before_received_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_db(folder)
            build_demo.check_order(path)
            con = sqlite3.connect(path)
            con.execute("INSERT INTO inquiries VALUES ('R01', '2026-09-10 10:00', '2026-09-09 10:00', NULL, '감사 메일')")
            con.commit()
            con.close()
            with self.assertRaises(build_demo.BuildError):
                build_demo.check_order(path)

    def test_future_reply_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_db(folder)
            con = sqlite3.connect(path)
            con.execute("INSERT INTO department_requests VALUES ('Q001', '2026-09-20 09:00:00', '2026-09-25 09:00:00', NULL, NULL)")
            con.commit()
            con.close()
            with self.assertRaises(build_demo.BuildError):
                build_demo.check_order(path)


if __name__ == "__main__":
    unittest.main()
