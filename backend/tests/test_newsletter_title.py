import json
import sqlite3
import unittest

from backend.newsletter_title import TITLE_SYSTEM_PROMPT, generate_title
from backend.tests.newsletter_fixture import FixtureDbMixin


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Message(content)


class _Usage:
    prompt_tokens = 10
    completion_tokens = 5


class _Response:
    usage = _Usage()

    def __init__(self, content):
        self.choices = [_Choice(content)]


class _Completions:
    def __init__(self, content):
        self.content = content
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.content, list):
            return _Response(self.content.pop(0))
        return _Response(self.content)


class _Client:
    def __init__(self, content):
        self.completions = _Completions(content)
        self.chat = type("Chat", (), {"completions": self.completions})()


def _ready_response(**overrides):
    value = {
        "status": "ready",
        "title": "교육을 시작하기 전에 조직이 먼저 정해야 할 기준",
        "reason": "교육 과정과 성과 측정을 함께 다룰 수 있습니다.",
        "used_keywords": ["AI 교육"],
        "editorial_angle": "교육 도입 전 의사결정 기준",
        "interest_types": ["Q02", "Q04"],
        "evidence": [
            {"id": "C001", "type": "publication", "reason": "직무별 AI 교육 과정을 다룹니다."},
            {"id": "C011", "type": "publication", "reason": "교육 효과 측정을 다룹니다."},
        ],
    }
    value.update(overrides)
    return json.dumps(value, ensure_ascii=False)


class NewsletterTitleTests(FixtureDbMixin, unittest.TestCase):
    fixture_options = {"include_test_event": True}   # 임시 DB (DB_PATH 가 그 파일). E07 은 근거에서 빠져야 함

    def test_prompt_allows_supported_keyword_subset(self):
        self.assertIn("하나 이상의 키워드", TITLE_SYSTEM_PROMPT)
        self.assertIn("부분 조합", TITLE_SYSTEM_PROMPT)
        self.assertIn("일부 선택 키워드의 근거 부족", TITLE_SYSTEM_PROMPT)
        self.assertNotIn(
            "선택 키워드에 고유한 핵심 개념이 메타데이터에 없으면",
            TITLE_SYSTEM_PROMPT,
        )

    def test_prompt_separates_regeneration_diversity_from_sufficiency(self):
        self.assertIn("previous_plans는 절대적인 제외 목록이 아니며", TITLE_SYSTEM_PROMPT)
        self.assertIn("다양성이 제한된다는 이유만으로", TITLE_SYSTEM_PROMPT)
        self.assertNotIn("이번 기획에서 제외할 대상으로 간주", TITLE_SYSTEM_PROMPT)
        self.assertNotIn(
            "다른 직접 근거 기반 기획을 찾을 수 없다면",
            TITLE_SYSTEM_PROMPT,
        )

    def test_prompt_requires_semantic_alignment(self):
        self.assertIn("최우선 사실성 게이트", TITLE_SYSTEM_PROMPT)
        self.assertIn("보안·자료 입력·사용 규정", TITLE_SYSTEM_PROMPT)
        self.assertIn("지원되지 않은 단독 키워드는 반드시", TITLE_SYSTEM_PROMPT)
        self.assertIn(
            "제목의 핵심 개념, editorial_angle, used_keywords, 근거 콘텐츠 조합",
            TITLE_SYSTEM_PROMPT,
        )
        self.assertIn("독자에게 기대하게 하는 핵심 내용", TITLE_SYSTEM_PROMPT)
        self.assertIn("넓은 기본 주제와 이를 구별하는 고유 수식 개념", TITLE_SYSTEM_PROMPT)
        self.assertIn("evidence.reason에 원본 메타데이터에 없는 핵심 개념", TITLE_SYSTEM_PROMPT)
        self.assertIn("저작권·법적 권리가 없으면", TITLE_SYSTEM_PROMPT)
        self.assertIn("운영 비용 최적화 기획을 만들 수 없습니다", TITLE_SYSTEM_PROMPT)

    def test_payload_uses_complete_safe_metadata_and_editorial_context(self):
        client = _Client(_ready_response())
        result = generate_title(["AI 교육"], db_path=str(self.fixture_db), client=client)
        payload = json.loads(client.completions.kwargs["messages"][1]["content"])
        con = sqlite3.connect(self.fixture_db)
        content_count = con.execute("SELECT COUNT(*) FROM contents").fetchone()[0]
        event_count = con.execute(
            "SELECT COUNT(*) FROM events WHERE event_id != ?", ("E07",)
        ).fetchone()[0]
        con.close()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(payload["source_metadata"]["contents"]), content_count)
        self.assertEqual(len(payload["source_metadata"]["events"]), event_count)
        self.assertTrue(all(item["id"] != "E07" for item in payload["source_metadata"]["events"]))
        self.assertEqual(set(payload["customer_interest_types"]), {f"Q0{i}" for i in range(1, 9)})
        serialized = json.dumps(payload["source_metadata"], ensure_ascii=False)
        for forbidden in (
            "pre_question", "q4_helpful_content", "q5_wanted_topic", "email",
            "participation", "http://", "https://",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual(result["usedKeywords"], ["AI 교육"])
        self.assertEqual([item["id"] for item in result["evidence"]], ["C001", "C011"])
        self.assertEqual(result["usage"]["inputTokens"], 10)

    def test_pii_keyword_is_rejected(self):
        with self.assertRaises(ValueError):
            generate_title(["person@example.com"], client=_Client("{}"))

    def test_regeneration_passes_previous_title_and_supports_insufficient_content(self):
        client = _Client(json.dumps({
            "status": "insufficient_content",
            "title": None,
            "reason": "not enough",
            "used_keywords": [],
            "editorial_angle": "",
            "interest_types": [],
            "evidence": [],
        }))
        result = generate_title(
            ["신규 기술"], client=client, previous_title="이전 제목", regenerate=True
        )
        payload = json.loads(client.completions.kwargs["messages"][1]["content"])
        self.assertEqual(result["status"], "insufficient_content")
        self.assertEqual(result["evidence"], [])
        self.assertEqual(payload["previous_title"], "이전 제목")
        self.assertTrue(payload["regenerate"])
        self.assertEqual(result["usage"]["outputTokens"], 5)

    def test_regeneration_passes_only_same_keyword_valid_planning_history(self):
        client = _Client(_ready_response())
        plans = [
            {
                "title": "기존 AI 교육 기획",
                "selected_keywords": ["AI 교육"],
                "used_keywords": ["AI 교육"],
                "editorial_angle": "교육 전 과정 설계에서 담당자가 결정할 기준",
                "interest_types": ["Q02"],
                "evidence": [
                    {"id": "C001", "type": "publication"},
                    {"id": "C011", "type": "publication"},
                ],
            },
            {
                "title": "다른 키워드의 기획",
                "selected_keywords": ["보안"],
                "used_keywords": ["보안"],
                "editorial_angle": "다른 기획",
                "interest_types": ["Q03"],
                "evidence": [{"id": "C030", "type": "publication"}],
            },
        ]
        generate_title(
            ["AI 교육"],
            client=client,
            previous_title="기존 AI 교육 기획",
            regenerate=True,
            previous_plans=plans,
        )
        payload = json.loads(client.completions.kwargs["messages"][1]["content"])
        self.assertEqual(len(payload["previous_plans"]), 1)
        self.assertEqual(payload["previous_plans"][0]["title"], "기존 AI 교육 기획")
        self.assertEqual(payload["previous_plans"][0]["evidence"][0]["id"], "C001")

    def test_unknown_or_duplicate_evidence_is_rejected(self):
        unknown = json.loads(_ready_response())
        unknown["evidence"][0]["id"] = "C999"
        with self.assertRaisesRegex(ValueError, "does not exist"):
            generate_title(["AI 교육"], client=_Client(json.dumps(unknown, ensure_ascii=False)))

        duplicate = json.loads(_ready_response())
        duplicate["evidence"][1] = duplicate["evidence"][0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            generate_title(["AI 교육"], client=_Client(json.dumps(duplicate, ensure_ascii=False)))

    def test_composition_rules_are_enforced(self):
        only_one = json.loads(_ready_response())
        only_one["evidence"] = only_one["evidence"][:1]
        with self.assertRaisesRegex(ValueError, "two or three"):
            generate_title(["AI 교육"], client=_Client(json.dumps(only_one, ensure_ascii=False)))

        event_only = json.loads(_ready_response())
        event_only["evidence"] = [
            {"id": "E01", "type": "event", "reason": "행사 근거"},
            {"id": "E02", "type": "event", "reason": "행사 근거"},
        ]
        with self.assertRaisesRegex(ValueError, "composition"):
            generate_title(["AI 교육"], client=_Client(json.dumps(event_only, ensure_ascii=False)))

        too_many_events = json.loads(_ready_response())
        too_many_events["evidence"] = [
            {"id": "C001", "type": "publication", "reason": "발행 콘텐츠 근거"},
            {"id": "E01", "type": "event", "reason": "행사 근거"},
            {"id": "E02", "type": "event", "reason": "행사 근거"},
        ]
        with self.assertRaisesRegex(ValueError, "composition"):
            generate_title(["AI 교육"], client=_Client(json.dumps(too_many_events, ensure_ascii=False)))

    def test_used_keywords_and_interest_types_are_validated(self):
        invalid_keyword = json.loads(_ready_response())
        invalid_keyword["used_keywords"] = ["입력하지 않은 키워드"]
        with self.assertRaisesRegex(ValueError, "outside"):
            generate_title(["AI 교육"], client=_Client(json.dumps(invalid_keyword, ensure_ascii=False)))

        invalid_interest = json.loads(_ready_response())
        invalid_interest["interest_types"] = ["Q09"]
        with self.assertRaisesRegex(ValueError, "interest"):
            generate_title(["AI 교육"], client=_Client(json.dumps(invalid_interest, ensure_ascii=False)))

    def test_regeneration_retries_once_when_title_is_identical(self):
        repeated = json.loads(_ready_response())
        repeated["title"] = "이전 제목과 같은 결과"
        changed = json.loads(_ready_response())
        changed["title"] = "교육 효과를 확인하기 전에 먼저 정할 기준"
        client = _Client([
            json.dumps(repeated, ensure_ascii=False),
            json.dumps(changed, ensure_ascii=False),
        ])
        result = generate_title(
            ["AI 교육"], client=client, previous_title="이전 제목과 같은 결과", regenerate=True
        )
        self.assertEqual(result["title"], changed["title"])
        self.assertEqual(result["attemptCount"], 2)
        self.assertEqual(result["usage"], {"inputTokens": 20, "outputTokens": 10})


if __name__ == "__main__":
    unittest.main()
