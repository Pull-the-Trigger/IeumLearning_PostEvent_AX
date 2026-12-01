import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.newsletter_copy import COPY_SYSTEM_PROMPT, generate_copy


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Message(content)


class _Usage:
    prompt_tokens = 100
    completion_tokens = 50


class _Response:
    usage = _Usage()

    def __init__(self, content):
        self.choices = [_Choice(content)]


class _Completions:
    def __init__(self, content):
        self.content = content
        self.kwargs = None
        self.call_count = 0

    def create(self, **kwargs):
        self.kwargs = kwargs
        self.call_count += 1
        return _Response(self.content)


class _Client:
    def __init__(self, content):
        self.completions = _Completions(content)
        self.chat = type("Chat", (), {"completions": self.completions})()


def _response(ids):
    return json.dumps({
        "editorialMessage": "기준을 세운 뒤 실행 절차로 이어지는 흐름입니다.",
        "readerQuestion": "사내 AI 활용 기준을 어떻게 실제 업무에 연결할까요?",
        "storyFlow": "자료 기준을 정하고 도구 사용 절차를 살펴본 뒤 시사점을 정리합니다.",
        "contentRoles": [{"id": item_id, "role": f"{index + 1}번째 편집 역할"} for index, item_id in enumerate(ids)],
        "intro": "안녕하세요, 이음러닝입니다.\n\nAI를 업무에 활용할수록 조직의 기준을 함께 고민하게 됩니다.",
        "contentCopies": [{"id": item_id, "copy": f"{index + 1}번째 콘텐츠를 앞선 고민과 연결해 소개합니다.\n\n독자가 생각해 볼 관점을 제안합니다."} for index, item_id in enumerate(ids)],
        "closing": "업무에 맞는 기준을 차분히 정해 보시기 바랍니다.\n\n감사합니다.\n이음러닝 드림",
    }, ensure_ascii=False)


class NewsletterCopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "copy.db"
        con = sqlite3.connect(self.db_path)
        try:
            con.executescript("""
                CREATE TABLE contents (
                    content_id TEXT PRIMARY KEY,
                    published_date TEXT,
                    channel TEXT,
                    title TEXT,
                    topic TEXT,
                    audience TEXT,
                    url TEXT
                );
                CREATE TABLE events (
                    event_id TEXT PRIMARY KEY,
                    event_name TEXT NOT NULL,
                    event_date TEXT,
                    event_type TEXT
                );
            """)
            con.executemany(
                "INSERT INTO contents VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    ("C001", "2026-07-01", "블로그", "사내 자료 활용 기준", "생성형 AI 보안·규정", "DX 담당자", "https://example.test/1"),
                    ("C002", "2026-08-01", "블로그", "외부 도구 사용 절차", "생성형 AI 보안·규정", "IT 담당자", "https://example.test/2"),
                ],
            )
            con.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?)",
                ("E90", "기업 AI 활용 기준 세미나", "2027-01-20", "세미나"),
            )
            con.commit()
        finally:
            con.close()

    def tearDown(self):
        self.temp.cleanup()

    def test_generates_one_structured_draft_and_preserves_official_metadata(self):
        client = _Client(_response(["C001", "C002"]))
        result = generate_copy(
            "사내 자료를 AI에 넣을 때 먼저 정해야 할 기준",
            "2026년 12월호",
            ["사내 자료", "보안"],
            [
                {"id": "C001", "type": "publication", "relevanceReason": "관련", "usageAngle": "기준"},
                {"id": "C002", "type": "publication", "relevanceReason": "관련", "usageAngle": "절차"},
            ],
            db_path=str(self.db_path),
            client=client,
        )
        self.assertEqual(client.completions.call_count, 1)
        self.assertEqual(result["contentIds"], ["C001", "C002"])
        self.assertEqual(result["contents"][0]["title"], "사내 자료 활용 기준")
        self.assertEqual(result["contents"][0]["url"], "https://example.test/1")
        self.assertEqual(result["usage"], {"inputTokens": 100, "outputTokens": 50})
        payload = json.loads(client.completions.kwargs["messages"][1]["content"])
        self.assertNotIn("url", payload["selectedContents"][0])
        self.assertNotIn("https://", client.completions.kwargs["messages"][1]["content"])

    def test_event_must_be_last_and_is_preserved(self):
        client = _Client(_response(["C001", "E90"]))
        result = generate_copy(
            "AI 활용 기준을 함께 논의하는 자리",
            "2026년 12월호",
            ["AI 활용"],
            [{"id": "C001", "type": "publication"}, {"id": "E90", "type": "event"}],
            db_path=str(self.db_path),
            client=client,
        )
        self.assertEqual(result["contents"][-1]["type"], "event")
        with self.assertRaisesRegex(ValueError, "final"):
            generate_copy(
                "AI 활용 기준을 함께 논의하는 자리",
                "2026년 12월호",
                ["AI 활용"],
                [{"id": "E90", "type": "event"}, {"id": "C001", "type": "publication"}],
                db_path=str(self.db_path),
                client=client,
            )

    def test_response_ids_must_match_selected_order(self):
        client = _Client(_response(["C002", "C001"]))
        with self.assertRaisesRegex(ValueError, "preserve every selected id and order"):
            generate_copy(
                "사내 AI 활용 기준",
                "2026년 12월호",
                ["보안"],
                [{"id": "C001", "type": "publication"}, {"id": "C002", "type": "publication"}],
                db_path=str(self.db_path),
                client=client,
            )

    def test_unknown_or_duplicate_ids_are_rejected_before_llm_call(self):
        client = _Client(_response(["C001", "C002"]))
        with self.assertRaisesRegex(ValueError, "does not exist"):
            generate_copy(
                "사내 AI 활용 기준",
                "2026년 12월호",
                ["보안"],
                [{"id": "C001", "type": "publication"}, {"id": "C999", "type": "publication"}],
                db_path=str(self.db_path),
                client=client,
            )
        self.assertEqual(client.completions.call_count, 0)

    def test_request_type_must_match_official_source(self):
        client = _Client(_response(["C001", "C002"]))
        with self.assertRaisesRegex(ValueError, "type does not match"):
            generate_copy(
                "사내 AI 활용 기준",
                "2026년 12월호",
                ["보안"],
                [{"id": "C001", "type": "event"}, {"id": "C002", "type": "publication"}],
                db_path=str(self.db_path),
                client=client,
            )
        self.assertEqual(client.completions.call_count, 0)

    def test_regeneration_sends_only_previous_editorial_plan(self):
        client = _Client(_response(["C001", "C002"]))
        generate_copy(
            "사내 자료를 AI에 넣을 때 먼저 정해야 할 기준",
            "2026년 12월호",
            ["사내 자료", "보안"],
            [
                {"id": "C001", "type": "publication"},
                {"id": "C002", "type": "publication"},
            ],
            regenerate=True,
            previous_draft={
                "editorialMessage": "기존 편집 메시지",
                "readerQuestion": "기존 독자 질문",
                "storyFlow": "기존 이야기 흐름",
                "contentRoles": [
                    {"id": "C001", "role": "기존 첫 역할"},
                    {"id": "C002", "role": "기존 둘째 역할"},
                ],
                "intro": "기존 도입부 전문",
                "contents": [
                    {"id": "C001", "copy": "기존 소개 전문"},
                    {"id": "C002", "copy": "기존 소개 전문"},
                ],
                "closing": "기존 마무리 전문",
            },
            db_path=str(self.db_path),
            client=client,
        )
        payload = json.loads(client.completions.kwargs["messages"][1]["content"])
        self.assertNotIn("previousDraft", payload)
        self.assertEqual(
            payload["previousEditorialPlan"],
            {
                "previousEditorialMessage": "기존 편집 메시지",
                "previousReaderQuestion": "기존 독자 질문",
                "previousStoryFlow": "기존 이야기 흐름",
                "previousContentRoles": [
                    {"id": "C001", "role": "기존 첫 역할"},
                    {"id": "C002", "role": "기존 둘째 역할"},
                ],
            },
        )
        serialized = client.completions.kwargs["messages"][1]["content"]
        self.assertNotIn("기존 도입부 전문", serialized)
        self.assertNotIn("기존 소개 전문", serialized)
        self.assertNotIn("기존 마무리 전문", serialized)

    def test_prompt_carries_brand_and_factuality_rules(self):
        for text in (
            "이음러닝의 뉴스레터 편집장",
            "콘텐츠 본문은 제공되지 않았습니다",
            "전문적이면서 친근한 합니다체",
            "예정 행사가 선택된 경우 반드시 마지막 contentCopies 항목",
            "내부 편집 기획의 본문 노출 방지",
            "previousEditorialPlan",
            "새로운 편집 방향에서 처음부터 원고를 작성",
            "이음러닝 드림",
            "추상적인 '관점', '흐름', '출발점', '연결', '기준'만 이어 붙이지 말고",
            "담당자가 실제로 판단하거나 질문하거나 준비해야 하는 상황",
            "최종 응답 전에 다음을 점검하십시오",
        ):
            self.assertIn(text, COPY_SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
