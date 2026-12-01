import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.newsletter_keyword_simple import build, extract_keywords


class _FailingConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, *args):
        if "INSERT INTO newsletter_keyword_evidence" in sql:
            raise sqlite3.OperationalError("forced evidence write failure")
        return self.connection.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.connection, name)


class SimpleKeywordBuilderTests(unittest.TestCase):
    def test_merges_contiguous_compound_morphemes_from_source_span(self):
        self.assertIn("저작권", extract_keywords("저작권"))
        self.assertNotIn("저작", extract_keywords("저작권"))
        self.assertIn("멀티모달", extract_keywords("멀티모달 AI"))
        self.assertNotIn("멀티", extract_keywords("멀티모달 AI"))
        self.assertIn("현업 부서 자동화", extract_keywords("현업 부서 자동화"))
        self.assertIn("빌더톤", extract_keywords("빌더톤"))

    def test_extracts_new_terms_without_llm_or_pii(self):
        cases = {
            "AI \uc5d0\uc774\uc804\ud2b8\ub97c \uc0ac\ub0b4 \uc2dc\uc2a4\ud15c\uacfc \uc5f0\uacb0\ud558\ub824\uba74 \uc5b4\ub5bb\uac8c \ud574\uc57c \ud558\ub098\uc694?": "AI \uc5d0\uc774\uc804\ud2b8",
            "AI\uac00 \uc0dd\uc131\ud55c \uacb0\uacfc\ubb3c\uc758 \uc800\uc791\uad8c\uc740 \uc5b4\ub5bb\uac8c \uad00\ub9ac\ud558\ub098\uc694?": "\uc800\uc791\uad8c",
            "\uc81c\uc870 \ud604\uc7a5\uc5d0\uc11c\ub3c4 \uba40\ud2f0\ubaa8\ub2ec AI\ub97c \ud65c\uc6a9\ud560 \uc218 \uc788\ub098\uc694?": "\uba40\ud2f0\ubaa8\ub2ec AI",
            "AI \uc11c\ube44\uc2a4 \uc6b4\uc601 \ube44\uc6a9\uc744 \uc904\uc774\ub294 \ubc29\ubc95\uc774 \uc788\ub098\uc694?": "AI \uc11c\ube44\uc2a4 \uc6b4\uc601 \ube44\uc6a9",
        }
        for text, expected in cases.items():
            keywords = extract_keywords(text)
            self.assertIn(expected, keywords)
            self.assertFalse(any("@" in keyword or "010" in keyword for keyword in keywords))

    def test_empty_and_meaningless_text_is_ignored(self):
        self.assertEqual(extract_keywords(""), [])
        self.assertEqual(extract_keywords("\uc548\ub155\ud558\uc138\uc694. \uac10\uc0ac\ud569\ub2c8\ub2e4."), [])

    def test_build_is_repeatable_and_excludes_test_event(self):
        source = Path(__file__).parents[2] / "data" / "processed" / "ieum.db"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "test.db"
            shutil.copy2(source, target)
            first = build(target)
            second = build(target)
            self.assertEqual(first["active_count"], second["active_count"])
            self.assertEqual(first["evidence_count"], second["evidence_count"])
            self.assertEqual(first["llm_calls"], 0)
            con = sqlite3.connect(target)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence WHERE source_record_key LIKE 'E07%'").fetchone()[0], 0)
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            con.close()

    def test_new_source_and_update_delete_evidence(self):
        source = Path(__file__).parents[2] / "data" / "processed" / "ieum.db"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "test.db"
            shutil.copy2(source, target)
            con = sqlite3.connect(target)
            con.execute("INSERT INTO participation(event_id,email,name,pre_question,attended,consent,is_test) VALUES('E01','fixture@example.com','fixture','\uc2e0\uaddc\uc5b4 \ud14c\uc2a4\ud2b8 \uc9c8\ubb38','Y','Y',0)")
            con.execute("INSERT INTO participation(event_id,email,name,pre_question,attended,consent,is_test) VALUES('E01','fixture2@example.com','fixture2','\uc2e0\uaddc\uc5b4 \ud14c\uc2a4\ud2b8 \uc9c8\ubb38','Y','Y',0)")
            con.commit()
            con.close()
            build(target)
            con = sqlite3.connect(target)
            self.assertGreater(con.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence WHERE evidence_text LIKE '%\uc2e0\uaddc\uc5b4%'").fetchone()[0], 0)
            con.execute("UPDATE participation SET pre_question='\ubcc0\uacbd\uc5b4 \ud14c\uc2a4\ud2b8 \uc9c8\ubb38' WHERE email='fixture@example.com'")
            con.commit()
            con.close()
            build(target)
            con = sqlite3.connect(target)
            self.assertGreater(con.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence WHERE evidence_text LIKE '%\uc2e0\uaddc\uc5b4%'").fetchone()[0], 0)
            self.assertGreater(con.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence WHERE evidence_text LIKE '%\ubcc0\uacbd\uc5b4%'").fetchone()[0], 0)
            con.execute("DELETE FROM participation WHERE email='fixture2@example.com'")
            con.commit()
            con.close()
            build(target)
            con = sqlite3.connect(target)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence WHERE evidence_text LIKE '%\uc2e0\uaddc\uc5b4%'").fetchone()[0], 0)
            con.close()

    def test_forced_failure_rolls_back_candidate_and_evidence_changes(self):
        source = Path(__file__).parents[2] / "data" / "processed" / "ieum.db"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "test.db"
            shutil.copy2(source, target)
            before = sqlite3.connect(target)
            snapshot = before.execute("SELECT keyword_id, keyword_name, active, occurrence_count FROM newsletter_keyword_candidates ORDER BY keyword_id").fetchall()
            evidence_count = before.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence").fetchone()[0]
            before.close()
            original_connect = __import__("backend.newsletter_keyword_simple", fromlist=["connect"]).connect
            def failing_connect(path):
                return _FailingConnection(original_connect(path))
            with patch("backend.newsletter_keyword_simple.connect", side_effect=failing_connect):
                with self.assertRaises(sqlite3.OperationalError):
                    build(target)
            after = sqlite3.connect(target)
            self.assertEqual(after.execute("SELECT keyword_id, keyword_name, active, occurrence_count FROM newsletter_keyword_candidates ORDER BY keyword_id").fetchall(), snapshot)
            self.assertEqual(after.execute("SELECT COUNT(*) FROM newsletter_keyword_evidence").fetchone()[0], evidence_count)
            after.close()


if __name__ == "__main__":
    unittest.main()
