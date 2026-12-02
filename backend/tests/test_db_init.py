"""빈 DB 초기화(backend/db/init.py)와 후속 연락 기록 연결. 엑셀 없이 init 이 끝나는지, 04 파일은 임시 폴더에 만들어 업로드 저장 함수로 넣음."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

from backend.db import event_data as ed
from backend.db import init
from backend.db.conn import connect

INTERACTION = {"행사 ID": "E01", "이름": "김하나", "회사": "(주)가나", "연락일": "2026-07-16",
               "방법": "전화", "메모": "첫 메모", "결과": "회신 없음"}


def load_interactions(con, folder, rows=(INTERACTION,)):
    """04 파일을 만들어 업로드 저장 함수(ed.upsert_interactions)로 넣음. init 은 04 를 넣지 않는다."""
    path = Path(folder) / "04_후속연락기록.xlsx"
    pd.DataFrame(list(rows)).to_excel(path, index=False)
    parsed, _ = ed.interaction_rows(path, path.name)
    ed.upsert_interactions(con, parsed)
    con.commit()


class InitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = self.folder / "new.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)

    def open(self):
        con = connect(self.db)
        self.addCleanup(con.close)
        return con

    def interaction(self, con):
        return dict(con.execute("SELECT * FROM interactions").fetchone())

    def add_event(self, con):
        con.execute("INSERT INTO events (event_id, event_name, event_date) VALUES ('E01', '특강', '2026-07-09')")

    def add_participant(self, con, email, name="김하나"):
        con.execute("INSERT INTO customers (email, name, company) VALUES (?, ?, '가나')", [email, name])
        con.execute("INSERT INTO participation (event_id, email, name, company, attended)"
                    " VALUES ('E01', ?, ?, '가나', 'Y')", [email, name])

    def test_only_newsletter_history_is_filled_and_no_excel_needed(self):
        self.assertEqual(list(self.folder.glob("*.xlsx")), [])
        counts = init.init_db(self.db)
        self.assertEqual({t: n for t, n in counts.items() if n}, {"newsletters": 2})
        self.assertEqual(init.main(["--db", str(self.folder / "cli.db")]), 0)

    def test_old_analysis_jobs_table_is_widened_to_current_kinds(self):
        """예전 CHECK(keywords·survey_ai·custom_mails 만)로 만든 analysis_jobs 표도 ensure_schema 가 현재 종류를 받게 넓히고 행은 그대로 둠."""
        init.init_db(self.db)
        con = self.open()
        con.execute("DROP TABLE IF EXISTS analysis_jobs")
        con.execute("CREATE TABLE analysis_jobs (job_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('keywords', 'survey_ai', 'custom_mails')),"
                    " event_id TEXT, status TEXT NOT NULL, requested_count INTEGER NOT NULL DEFAULT 0, result_json TEXT, error TEXT,"
                    " started_at TEXT NOT NULL, completed_at TEXT)")
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j1', 'custom_mails', 'completed', 'x')")
        con.commit()
        ed.ensure_schema(con)
        con.execute("INSERT INTO analysis_jobs (job_id, kind, status, started_at) VALUES ('j2', 'sales_ai', 'running', 'x')")
        self.assertEqual([tuple(r) for r in con.execute("SELECT job_id, kind FROM analysis_jobs ORDER BY job_id")],
                         [("j1", "custom_mails"), ("j2", "sales_ai")])
        ed.ensure_schema(con)   # 이미 넓힌 표는 그대로
        self.assertEqual(con.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0], 2)

    def test_refuses_db_with_data(self):
        init.init_db(self.db)
        before = self.db.read_bytes()
        with self.assertRaises(init.InitError):
            init.init_db(self.db)
        self.assertEqual(self.db.read_bytes(), before)

    def test_failure_leaves_nothing(self):
        with mock.patch.object(init, "build", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                init.init_db(self.db)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_uploaded_interaction_keeps_source_event(self):
        init.init_db(self.db)
        con = self.open()
        load_interactions(con, self.folder)
        row = self.interaction(con)
        self.assertEqual((row["interaction_id"], row["event_id"], row["source_event_id"], row["company"], row["email"]),
                         ("I001", None, "E01", "가나", None))

    def test_links_when_event_and_roster_arrive(self):
        init.init_db(self.db)
        con = self.open()
        load_interactions(con, self.folder)
        self.add_event(con)
        self.assertEqual(ed.link_interactions(con, "E01"), 0)
        self.assertEqual(self.interaction(con)["event_id"], "E01")
        self.add_participant(con, "hana@example.com")
        self.assertEqual(ed.link_interactions(con, "E01"), 1)
        self.assertEqual(self.interaction(con)["email"], "hana@example.com")

    def test_two_people_with_same_name_are_not_linked(self):
        init.init_db(self.db)
        con = self.open()
        load_interactions(con, self.folder)
        self.add_event(con)
        self.add_participant(con, "a@example.com")
        self.add_participant(con, "b@example.com")
        self.assertEqual(ed.link_interactions(con), 0)
        self.assertIsNone(self.interaction(con)["email"])


if __name__ == "__main__":
    unittest.main()
