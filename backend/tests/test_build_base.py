"""기준본 만들기(backend/db/build_base.py)의 파일 다루기: 기본은 행사를 안 뺌(E01~E06 전부), --exclude 로 준 행 빼기(원본 그대로), 파일 찾기, 이미 있는 DB 거부. 전체 빌드는 AI·시간 때문에 돌리지 않음."""
import io
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from backend.db import build_base


class BuildBaseFilesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.events = self.folder / "00_행사목록.xlsx"
        pd.DataFrame({"행사 ID": ["E01", "E02", "E06"], "행사명": ["가", "나", "다"],
                      "개최일": ["2026-07-09", "2026-07-23", "2026-09-24"]}).to_excel(self.events, index=False)

    def test_default_excludes_nothing(self):
        import inspect
        self.assertEqual(inspect.signature(build_base.build).parameters["exclude"].default, ())
        data, ids = build_base.events_file_without(self.events, set())
        self.assertEqual(ids, ["E01", "E02", "E06"])
        self.assertEqual(list(pd.read_excel(io.BytesIO(data))["행사 ID"]), ["E01", "E02", "E06"])

    def test_cli_exclude_default_is_empty(self):
        from unittest import mock
        with mock.patch.object(build_base, "build") as fake:
            self.assertEqual(build_base.main(["--db", str(self.folder / "x.db")]), 0)
            self.assertEqual(fake.call_args.args[3], ())
            build_base.main(["--db", str(self.folder / "x.db"), "--exclude", "E06"])
            self.assertEqual(fake.call_args.args[3], ("E06",))

    def test_excluded_event_row_is_dropped_in_memory(self):
        before = self.events.read_bytes()
        data, ids = build_base.events_file_without(self.events, {"E06"})
        self.assertEqual(ids, ["E01", "E02"])
        self.assertEqual(list(pd.read_excel(io.BytesIO(data))["행사 ID"]), ["E01", "E02"])
        self.assertEqual(self.events.read_bytes(), before)

    def test_missing_event_id_column(self):
        pd.DataFrame({"이름": ["가"]}).to_excel(self.events, index=False)
        with self.assertRaises(build_base.BuildError):
            build_base.events_file_without(self.events, set())

    def test_find_file_needs_exactly_one(self):
        self.assertEqual(build_base.find_file(self.folder, "00_"), self.events)
        with self.assertRaises(build_base.BuildError):
            build_base.find_file(self.folder, "03_")

    def test_refuses_existing_db_and_missing_folder(self):
        db = self.folder / "base.db"
        db.write_bytes(b"x")
        with self.assertRaises(build_base.BuildError):
            build_base.build(db, self.folder)
        with self.assertRaises(build_base.BuildError):
            build_base.build(self.folder / "new.db", self.folder / "없는폴더")
        self.assertEqual(db.read_bytes(), b"x")


if __name__ == "__main__":
    unittest.main()
