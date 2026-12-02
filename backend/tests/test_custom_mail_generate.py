"""DB 기준 맞춤 메일 초안 (backend/custom_mail/generate.py): 동결·대상 선정·빈 데이터. 임시 DB, AI 는 가짜."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.custom_mail import generate, store
from backend.db.conn import connect, now, today
from backend.db import event_data as ed

KNOWN = "현업이 직접 만들 수 있는 수준인지 궁금합니다."   # 질문 사전 → SALES, 글 C008
NEW = "AI 도구 라이선스는 몇 명부터 사는 게 좋을까요?"       # 사전에 없음


class GenerateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.db), "DEMO_TODAY": "2026-09-17"})
        env.start()
        self.addCleanup(env.stop)
        ai = mock.patch.object(generate, "ai_available", return_value=False)
        ai.start()
        self.addCleanup(ai.stop)
        con = connect()
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        ed.upsert_event(con, {"event_id": "E08", "event_name": "시험 특강", "event_date": "2026-09-10"}, today(),
                        now().strftime("%Y-%m-%d %H:%M:%S"))
        con.commit()
        con.close()

    def sql(self, query, args=()):
        con = connect()
        try:
            with con:
                return [dict(r) for r in con.execute(query, args)]
        finally:
            con.close()

    def attend(self, *people):
        """(이메일 앞부분, 직함, 질문)."""
        con = connect()
        with con:
            ed.replace_event_participation(con, "E08", [
                {"event_id": "E08", "email": f"{name}@x.example", "name": name, "company": "가나", "company_raw": "가나",
                 "title": title, "pre_question": question, "attended": "Y", "consent": "Y", "note": None,
                 "source_file": "t.xlsx", "source_row": i + 2, "is_test": False}
                for i, (name, title, question) in enumerate(people)])
        con.close()

    def rows(self):
        return {r["email"].split("@")[0]: json.loads(r["row_json"])
                for r in self.sql("SELECT email, row_json FROM custom_mail_rows")}

    def state(self, name, **cols):
        self.sql("INSERT INTO personal_mail_drafts (event_id, email, updated_at) VALUES ('E08', ?, 'x')", [f"{name}@x.example"])
        for key, value in cols.items():
            self.sql(f"UPDATE personal_mail_drafts SET {key} = ? WHERE email = ?", [value, f"{name}@x.example"])

    def test_empty_database_and_no_attendees(self):
        self.assertEqual(generate.run()["rows"], 0)
        self.assertEqual(self.rows(), {})

    def test_unknown_question_and_missing_article_do_not_stop(self):
        self.attend(("a", "팀장", KNOWN), ("b", "팀장", NEW))   # 발행 글이 하나도 없음
        self.assertEqual(generate.run()["created"], 2)
        self.assertEqual({r["branch"] for r in self.rows().values()}, {"SALES", "STAFF"})

    def test_same_input_changes_nothing(self):
        self.attend(("a", "팀장", KNOWN))
        generate.run()
        again = generate.run()
        self.assertEqual((again["created"], again["updated"], again["removed"]), (0, 0, 0))

    def test_touched_mails_are_kept_and_untouched_ones_follow_the_input(self):
        names = ["approved", "scheduled", "sent", "excluded", "edited", "request", "plain"]
        self.attend(*[(n, "팀장", KNOWN) for n in names])
        generate.run()
        before = self.rows()
        self.state("approved", approved=1)
        self.state("scheduled", status="scheduled", scheduled_at="2026-09-30 09:00:00")
        self.state("sent", status="sent", sent_at="2026-09-12 09:00:00")
        self.state("excluded", excluded=1)
        self.state("edited", body_edited="직접 고침")
        self.state("request", request_send=0)
        self.attend(*[(n, "대표", NEW) for n in names])
        out = generate.run()
        after = self.rows()
        for name in names[:5]:
            self.assertEqual(after[name], before[name], name)
        for name in names[5:]:
            self.assertNotEqual(after[name]["body"], before[name]["body"], name)
        self.assertEqual((out["frozen"], out["updated"]), (5, 2))
        self.attend()   # 명단에서 모두 빠짐: 손댄 메일만 남음
        generate.run()
        self.assertEqual(set(self.rows()), set(names[:5]))

    def test_ai_is_called_only_for_new_or_changed_people_and_failures_are_retried(self):
        classify_calls, line_calls = [], []
        _, _, writer, classify = generate._modules()
        original = classify.classify

        def fake_classify(question, use_llm=True):
            if not use_llm:
                return original(question, use_llm=False)
            classify_calls.append(question)
            return {"branch": "STAFF", "reason": "AI", "source": "llm", "confidence": 0.9}

        def fake_lines(branch, title, q, art, label):
            line_calls.append(q)
            return {**writer.fallback(branch, q, art, label), "ack": "AI 문장입니다.",
                    "source": "template (AI 실패: X)" if fail else "ai"}

        fail = True
        self.attend(("a", "팀장", NEW))
        with mock.patch.object(generate, "ai_available", return_value=True), \
                mock.patch.object(classify, "classify", fake_classify), mock.patch.object(writer, "lines_for", fake_lines):
            self.assertEqual(generate.run()["failed"], 1)
            fail = False
            self.assertEqual(generate.run()["updated"], 1)          # 실패한 사람은 다시
            self.assertEqual(generate.run()["aiCalls"], 0)          # 같은 입력
            self.assertEqual((len(classify_calls), len(line_calls)), (1, 2))
        self.assertIn("AI 문장입니다.", self.rows()["a"]["body"])

    def test_import_records_input_hash_so_nothing_is_remade(self):
        self.attend(("a", "팀장", KNOWN))
        generate.run()
        self.sql("UPDATE custom_mail_rows SET input_hash = NULL, row_json = replace(row_json, '안녕하세요', '옮긴 문장')")
        generate.run(adopt_only=True)
        self.assertEqual(generate.run()["updated"], 0)
        self.assertIn("옮긴 문장", self.rows()["a"]["body"])


if __name__ == "__main__":
    unittest.main()
