from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from backend.db.conn import db_path
from backend.newsletter_content import classify_relevance, generate_content_recommendations, recommend_combinations, source_catalog


class FakeClient:
    def __init__(self, payloads: list[dict]):
        self.payloads = list(payloads)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        payload = self.payloads.pop(0)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload, ensure_ascii=False)))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )


def source_by_id(sources: dict, item_id: str) -> dict:
    return next(item for item in [*sources["publications"], *sources["events"]] if item["id"] == item_id)


def supported_analysis(sources: dict, item_id: str, element: str = "AI 교육") -> dict:
    item = source_by_id(sources, item_id)
    return {
        "coreQuestion": "기업 AI 교육을 어떻게 구성할 것인가?",
        "requiredElements": [element],
        "supported": True,
        "elementEvidence": [{"elementIndex": 0, "contentId": item_id, "field": "title", "value": item["title"]}],
        "missingElements": [],
        "unsupportedReason": "",
    }


def candidate_payload(sources: dict, item_id: str, relevance: str = "direct", element: str = "AI 교육") -> dict:
    item = source_by_id(sources, item_id)
    return {
        "id": item_id,
        "relevanceType": relevance,
        "reason": "실제 메타데이터가 제목 요소를 뒷받침합니다.",
        "usageAngle": "실제 사례 또는 비교 자료로 활용합니다.",
        "metadataEvidence": [{"field": "title", "value": item["title"]}],
        "supportsElements": [element],
    }


class NewsletterContentTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.fixture_db = Path(self.temp_dir.name) / "newsletter-content.db"
        shutil.copy2(db_path(), self.fixture_db)
        con = sqlite3.connect(self.fixture_db)
        try:
            con.execute("INSERT INTO events(event_id, event_name, event_date, event_type) VALUES (?, ?, ?, ?)", ("E90", "기업 AI 교육 포럼", "2027-03-15", "포럼"))
            con.execute("INSERT INTO events(event_id, event_name, event_date, event_type) VALUES (?, ?, ?, ?)", ("E07", "테스트 미래 행사", "2027-04-01", "테스트"))
            con.commit()
        finally:
            con.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_source_catalog_filters_dates_and_test_event(self):
        result = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        self.assertEqual([item["id"] for item in result["events"]], ["E90"])
        self.assertTrue(all(item["date"] <= "2026-12-01" for item in result["publications"]))

    def test_initial_flow_uses_two_calls_and_official_metadata(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        client = FakeClient([
            {"titleAnalysis": supported_analysis(sources, "C001"), "candidates": [
                candidate_payload(sources, "C001"),
                candidate_payload(sources, "C002", "supplementary"),
                candidate_payload(sources, "E90", "supplementary"),
            ]},
            {"combinations": [{"name": "교육 설계와 실무 참고", "ids": ["C001", "C002", "E90"], "reason": "설계 기준에서 행사 안내로 이어집니다.", "itemReasons": {"C001": "핵심 기준", "C002": "실무 보완", "E90": "후속 행사"}, "supportedElements": ["AI 교육"]}]},
        ])
        result = generate_content_recommendations("기업 AI 교육은 어디서 시작할까", ["AI 교육"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(result["calls"], {"relevance": 1, "combination": 1})
        self.assertEqual(result["recommendations"][0]["ids"][-1], "E90")
        self.assertTrue(result["candidates"][0]["title"])
        self.assertNotIn('"url":', client.calls[0]["messages"][1]["content"])
        self.assertNotIn('"url":', client.calls[1]["messages"][1]["content"])

    def test_invalid_eventless_combination_is_rejected(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in [*sources["publications"], *sources["events"]]}
        candidates = [
            {**official["C001"], "relevanceType": "direct", "reason": "직접", "usageAngle": "핵심"},
            {**official["C002"], "relevanceType": "supplementary", "reason": "보완", "usageAngle": "보완"},
            {**official["E90"], "relevanceType": "supplementary", "reason": "행사", "usageAngle": "안내"},
        ]
        client = FakeClient([{"combinations": [{"name": "잘못된 조합", "ids": ["C001", "C002"], "reason": "행사 누락", "itemReasons": {"C001": "핵심", "C002": "보완"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["status"], "no_valid_combination")
        self.assertEqual(result["recommendations"], [])

    def test_rerun_calls_only_combination(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in sources["publications"]}
        candidates = [{**official["C001"], "relevanceType": "direct", "reason": "직접", "usageAngle": "핵심"}, {**official["C002"], "relevanceType": "supplementary", "reason": "보완", "usageAngle": "보완"}]
        client = FakeClient([{"combinations": [{"name": "새 조합", "ids": ["C002", "C001"], "reason": "다른 흐름", "itemReasons": {"C002": "도입", "C001": "정리"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, [{"ids": ["C001", "C002"]}], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["recommendations"][0]["ids"], ["C002", "C001"])

    def test_one_valid_combination_is_returned_as_a(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in sources["publications"]}
        candidates = [{**official["C001"], "relevanceType": "direct", "reason": "직접", "usageAngle": "핵심"}, {**official["C002"], "relevanceType": "supplementary", "reason": "보완", "usageAngle": "보완"}]
        client = FakeClient([{"combinations": [{"name": "유일 조합", "ids": ["C001", "C002"], "reason": "유효한 조합", "itemReasons": {"C001": "핵심", "C002": "보완"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["status"], "ready")
        self.assertEqual([item["id"] for item in result["recommendations"]], ["A"])

    def test_unsupported_title_keeps_empty_candidates_and_skips_combination(self):
        client = FakeClient([{"titleAnalysis": {"coreQuestion": "양자컴퓨팅 전환을 어떻게 준비할까?", "requiredElements": ["양자컴퓨팅"], "supported": False, "elementEvidence": [], "missingElements": ["양자컴퓨팅"], "unsupportedReason": "원천 메타데이터에 근거가 없습니다."}, "candidates": []}])
        result = generate_content_recommendations("양자컴퓨팅 조직 전환", ["양자컴퓨팅"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["status"], "insufficient_candidates")
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["calls"], {"relevance": 1, "combination": 0})

    def test_single_related_candidate_is_preserved_without_combination_call(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        client = FakeClient([{"titleAnalysis": supported_analysis(sources, "C001"), "candidates": [candidate_payload(sources, "C001")]}])
        result = generate_content_recommendations("기업 AI 교육", ["교육"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual([item["id"] for item in result["candidates"]], ["C001"])
        self.assertEqual(result["calls"]["combination"], 0)

    def test_nonexistent_metadata_quote_is_rejected(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        candidate = candidate_payload(sources, "C001")
        candidate["metadataEvidence"] = [{"field": "title", "value": "원문에 없는 양자컴퓨팅"}]
        client = FakeClient([{"titleAnalysis": supported_analysis(sources, "C001"), "candidates": [candidate]}])
        with self.assertRaises(ValueError):
            classify_relevance("기업 AI 교육", ["교육"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)

    def test_quote_from_wrong_metadata_field_is_rejected(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        item = source_by_id(sources, "C001")
        candidate = candidate_payload(sources, "C001")
        candidate["metadataEvidence"] = [{"field": "topic", "value": item["title"]}]
        client = FakeClient([{"titleAnalysis": supported_analysis(sources, "C001"), "candidates": [candidate]}])
        with self.assertRaises(ValueError):
            classify_relevance("기업 AI 교육", ["교육"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)

    def test_two_events_in_combination_are_rejected(self):
        con = sqlite3.connect(self.fixture_db)
        try:
            con.execute("INSERT INTO events(event_id, event_name, event_date, event_type) VALUES (?, ?, ?, ?)", ("E91", "AI 교육 실무 세미나", "2027-05-01", "세미나"))
            con.commit()
        finally:
            con.close()
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in [*sources["publications"], *sources["events"]]}
        candidates = [{**official[item_id], "relevanceType": "direct", "reason": "관련", "usageAngle": "활용"} for item_id in ("C001", "E90", "E91")]
        client = FakeClient([{"combinations": [{"name": "행사 과다", "ids": ["C001", "E90", "E91"], "reason": "잘못된 구성", "itemReasons": {"C001": "핵심", "E90": "행사", "E91": "행사"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["recommendations"], [])

    def test_event_in_middle_is_rejected(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in [*sources["publications"], *sources["events"]]}
        candidates = [{**official[item_id], "relevanceType": "direct", "reason": "관련", "usageAngle": "활용"} for item_id in ("C001", "C002", "E90")]
        client = FakeClient([{"combinations": [{"name": "행사 중간", "ids": ["C001", "E90", "C002"], "reason": "잘못된 순서", "itemReasons": {"C001": "핵심", "E90": "행사", "C002": "보완"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["recommendations"], [])

    def test_event_only_candidates_skip_combination(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        event = source_by_id(sources, "E90")
        candidates = [{**event, "relevanceType": "direct", "reason": "관련", "usageAngle": "행사"}]
        result = recommend_combinations("기업 AI 교육 행사", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=FakeClient([]))
        self.assertEqual(result["status"], "insufficient_candidates")
        self.assertFalse(result["llmCalled"])

    def test_order_only_duplicate_combinations_are_not_two_options(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in sources["publications"]}
        candidates = [{**official[item_id], "relevanceType": "direct", "reason": "관련", "usageAngle": "활용"} for item_id in ("C001", "C002")]
        client = FakeClient([{"combinations": [
            {"name": "첫 조합", "ids": ["C001", "C002"], "reason": "첫 순서", "itemReasons": {"C001": "핵심", "C002": "보완"}},
            {"name": "순서만 변경", "ids": ["C002", "C001"], "reason": "둘째 순서", "itemReasons": {"C002": "보완", "C001": "핵심"}},
        ]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(len(result["recommendations"]), 1)

    def test_repeated_rerun_is_classified_without_discarding_valid_result(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        official = {item["id"]: item for item in sources["publications"]}
        candidates = [{**official[item_id], "relevanceType": "direct", "reason": "관련", "usageAngle": "활용"} for item_id in ("C001", "C002")]
        previous = [{"ids": ["C001", "C002"]}]
        client = FakeClient([{"combinations": [{"name": "기존 유효 조합", "ids": ["C002", "C001"], "reason": "새 조합 없음", "itemReasons": {"C002": "보완", "C001": "핵심"}}]}])
        result = recommend_combinations("기업 AI 교육", ["교육"], candidates, previous, db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)
        self.assertEqual(result["diversityStatus"], "repeated_only")
        self.assertTrue(result["recommendations"][0]["isRepeated"])

    def test_relevance_rejects_unknown_ids(self):
        sources = source_catalog(str(self.fixture_db), date(2026, 12, 1))
        invalid = candidate_payload(sources, "C001")
        invalid["id"] = "missing"
        client = FakeClient([{"titleAnalysis": supported_analysis(sources, "C001"), "candidates": [invalid]}])
        with self.assertRaises(ValueError):
            classify_relevance("기업 AI 교육", ["교육"], db_path=str(self.fixture_db), as_of=date(2026, 12, 1), client=client)


if __name__ == "__main__":
    unittest.main()
