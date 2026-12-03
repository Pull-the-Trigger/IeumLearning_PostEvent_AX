"""행사 후기 글 → 행사 연결 (personal_content.review_event). 행사 표의 단어로 찾음."""
import itertools
import unittest

from backend.app.personal_content import review_event

EVENTS = {
    "E01": {"event_name": "CEO 인사이트 특강 (서울)", "event_type": "대표 특강", "event_date": "2026-07-09"},
    "E02": {"event_name": "HR 담당자 AI 특강", "event_type": "HR 특강", "event_date": "2026-07-23"},
    "E03": {"event_name": "AI 빌더톤 데모데이", "event_type": "빌더톤", "event_date": "2026-08-13"},
    "E04": {"event_name": "CEO 인사이트 특강 (부산)", "event_type": "대표 특강", "event_date": "2026-08-27"},
    "E05": {"event_name": "실무자 AI 교육 설명회", "event_type": "교육 설명회", "event_date": "2026-09-10"},
    "E06": {"event_name": "여성 개발자 커뮤니티 밋업", "event_type": "커뮤니티", "event_date": "2026-09-24"},
}
REVIEWS = [("HR 담당자 특강에서 가장 많이 나온 고민", "2026-07-06", "E02"),
           ("7월 CEO 인사이트 특강에서 나온 질문 정리", "2026-07-11", "E01"),
           ("부산 특강 현장의 질의응답", "2026-08-06", "E04"),
           ("빌더톤 참가팀이 만든 결과물 다섯 가지", "2026-08-09", "E03")]


class ReviewEventTest(unittest.TestCase):
    def test_current_reviews_link_to_the_same_events_as_before(self):
        for title, published, expected in REVIEWS:
            self.assertEqual(review_event(title, published, EVENTS), expected, title)

    def test_partly_registered_events_never_link_to_another_event(self):
        for size in range(len(EVENTS) + 1):
            for ids in itertools.combinations(EVENTS, size):
                events = {i: EVENTS[i] for i in ids}
                for title, published, expected in REVIEWS:
                    self.assertIn(review_event(title, published, events), (expected, None), (title, ids))

    def test_one_shared_word_or_unknown_title_is_not_a_link(self):
        self.assertIsNone(review_event("특강 후기", "2026-09-01", EVENTS))
        self.assertIsNone(review_event("신제품 출시 소식", "2026-09-01", EVENTS))

    def test_same_title_for_two_events_picks_the_latest_one_before_publication(self):
        self.assertEqual(review_event("CEO 인사이트 특강 후기", "2026-09-01", EVENTS), "E04")
        self.assertEqual(review_event("CEO 인사이트 특강 후기", "2026-07-20", EVENTS), "E01")
        self.assertIsNone(review_event("CEO 인사이트 특강 후기", "2026-06-01", EVENTS))


if __name__ == "__main__":
    unittest.main()
