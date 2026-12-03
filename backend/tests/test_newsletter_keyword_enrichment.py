from __future__ import annotations

import unittest

from backend.newsletter_keyword_enrichment import _validate_keywords, _validate_refinement


class NewsletterKeywordEnrichmentTests(unittest.TestCase):
    def test_virtual_cases_cover_new_duplicate_multiple_broad_empty_and_pii(self):
        cases = [
            ("new-agent", ["AI 에이전트 연동"]),
            ("new-copyright", ["생성형 AI 저작권"]),
            ("new-multimodal", ["제조업 멀티모달 AI"]),
            ("new-cost", ["AI 운영 비용 최적화"]),
            ("new-governance", ["AI 거버넌스"]),
            ("new-workflow", ["업무 프로세스 자동화"]),
            ("new-prompt", ["프롬프트 설계"]),
            ("new-evaluation", ["AI 결과 품질 평가"]),
            ("new-privacy", ["생성형 AI 개인정보 보호"]),
            ("new-education", ["관리자 AI 교육"]),
            ("duplicate-roadmap", ["AI 도입 로드맵"]),
            ("duplicate-security", ["사내 데이터 보안"]),
            ("multiple", ["AI 에이전트 연동", "사내 데이터 보안"]),
            ("multiple-two", ["AI 운영 비용 최적화", "AI 거버넌스"]),
            ("broad", []),
            ("greeting", []),
            ("meaningless", []),
            ("pii-email", []),
            ("pii-phone", []),
            ("unknown", []),
            ("independent-budget", ["AI 도입 예산"]),
            ("independent-priority", ["AI 도입 우선순위"]),
        ]
        payload = {
            "results": [
                {
                    "source_record_key": key,
                    "keywords": [
                        {"name": name, "type": "topic", "evidence": "제공된 원문 근거"}
                        for name in names
                    ],
                }
                for key, names in cases
            ]
        }
        result = _validate_keywords(payload, {key for key, _ in cases})
        self.assertEqual(len(result["results"]), len(cases))
        self.assertEqual(result["results"][0]["keywords"][0]["name"], "AI 에이전트 연동")
        self.assertEqual(len(result["results"][12]["keywords"]), 2)
        self.assertEqual(result["results"][14]["keywords"], [])

    def test_unknown_source_key_is_rejected(self):
        with self.assertRaises(ValueError):
            _validate_keywords({"results": [{"source_record_key": "not-allowed", "keywords": []}]}, {"allowed"})

    def test_pii_in_evidence_is_rejected(self):
        result = _validate_keywords(
            {"results": [{"source_record_key": "safe", "keywords": [{"name": "AI 운영 비용", "type": "topic", "evidence": "[email]"}]}]},
            {"safe"},
        )
        self.assertEqual(result["results"][0]["keywords"], [])

    def test_refinement_allows_new_target_for_review(self):
        result = _validate_refinement(
            {"items": [{"action": "merge", "current": "AI 도입 로드맵", "target": "AI 운영 비용 최적화", "reason": "검토가 필요한 새 표현"}]},
            {"AI 도입 로드맵"},
            {"AI 운영 비용 최적화"},
        )
        self.assertEqual(result["items"][0]["target"], "AI 운영 비용 최적화")

    def test_refinement_accepts_evidence_review_proposal(self):
        result = _validate_refinement(
            {"items": [{"action": "merge", "current": "AI 전환 로드맵", "target": "AI 도입 로드맵", "reason": "원천 근거를 함께 검토할 제안"}]},
            {"AI 전환 로드맵", "AI 도입 로드맵"},
            set(),
        )
        self.assertEqual(result["items"][0]["action"], "merge")


if __name__ == "__main__":
    unittest.main()
