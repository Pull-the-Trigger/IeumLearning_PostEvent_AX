"""빈 DB 초기화(backend/db/init.py)와 후속 연락 기록 연결. 임시 폴더에 만든 세팅값 파일만 씀."""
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
CONTENT = {"번호": 1, "발행일": "2026-07-05", "채널": "블로그", "제목": "글 하나", "주제": "주제",
           "대상 독자": "교육 담당자", "링크": "https://example.com/1"}


def write_seed(folder, contents=(CONTENT,), interactions=(INTERACTION,)):
    pd.DataFrame(list(contents)).to_excel(Path(folder) / "03_발행글목록.xlsx", index=False)
    pd.DataFrame(list(interactions)).to_excel(Path(folder) / "04_후속연락기록.xlsx", index=False)


class InitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = self.folder / "new.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        write_seed(self.folder)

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

    def test_only_seed_tables_are_filled(self):
        counts = init.init_db(self.db, self.folder)
        self.assertEqual({t: n for t, n in counts.items() if n}, {"contents": 1, "interactions": 1, "newsletters": 2})
        row = self.interaction(self.open())
        self.assertEqual((row["interaction_id"], row["event_id"], row["source_event_id"], row["company"], row["email"]),
                         ("I001", None, "E01", "가나", None))

    def test_refuses_db_with_data(self):
        init.init_db(self.db, self.folder)
        before = self.db.read_bytes()
        with self.assertRaises(init.InitError):
            init.init_db(self.db, self.folder)
        self.assertEqual(self.db.read_bytes(), before)

    def test_failure_leaves_nothing(self):
        (self.folder / "04_후속연락기록.xlsx").unlink()
        with self.assertRaises(init.InitError):
            init.init_db(self.db, self.folder)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["03_발행글목록.xlsx"])

    def test_links_when_event_and_roster_arrive(self):
        init.init_db(self.db, self.folder)
        con = self.open()
        self.add_event(con)
        self.assertEqual(ed.link_interactions(con, "E01"), 0)
        self.assertEqual(self.interaction(con)["event_id"], "E01")
        self.add_participant(con, "hana@example.com")
        self.assertEqual(ed.link_interactions(con, "E01"), 1)
        self.assertEqual(self.interaction(con)["email"], "hana@example.com")

    def test_two_people_with_same_name_are_not_linked(self):
        init.init_db(self.db, self.folder)
        con = self.open()
        self.add_event(con)
        self.add_participant(con, "a@example.com")
        self.add_participant(con, "b@example.com")
        self.assertEqual(ed.link_interactions(con), 0)
        self.assertIsNone(self.interaction(con)["email"])


if __name__ == "__main__":
    unittest.main()
