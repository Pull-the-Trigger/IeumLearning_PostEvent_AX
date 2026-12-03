"""질문 유형 Q01~Q08 (backend/app/personal_mail.py question_topic ← question_map.json 규칙의 topic)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app import audience, personal_mail as pm

# 예전 코드 사전(QUESTION_TOPIC)과 같은 짝짓기. question_map.json 의 topic 이 이와 같아야 결과가 그대로
EXPECTED = {
    "현업이 직접 만들 수 있는": "Q01", "반복 보고서": "Q01", "영업 조직에 맞는 실습": "Q01",
    "비개발 직군": "Q02", "교육 시간을 업무 시간": "Q02",
    "사내 자료를 넣어도": "Q03", "사용 규정을 어떻게": "Q03", "코딩 테스트에 AI": "Q03",
    "교육 전후 차이": "Q04", "경영진 보고용 지표": "Q04", "부서별 수준 차이": "Q04",
    "1년 계획": "Q05", "어느 부서부터": "Q05", "예산이 한정": "Q05", "작은 회사는 무엇부터": "Q05",
    "전담 조직": "Q06", "인사 평가와 연결": "Q06",
    "경력직 평가 문항": "Q07", "전 직원 대상으로 진단": "Q07",
}


class QuestionTopicTest(unittest.TestCase):
    def rules(self):
        return json.loads(pm.QUESTION_MAP_PATH.read_text(encoding="utf-8"))["rules"]

    def test_every_rule_has_the_same_topic_as_the_old_dictionary(self):
        self.assertEqual({r["match"]: r.get("topic") for r in self.rules()}, EXPECTED)

    def test_examples_get_their_rule_topic_and_never_match_two_topics(self):
        for rule in self.rules():
            self.assertEqual(pm.question_topic(rule["example"]), rule["topic"], rule["match"])
            self.assertEqual({t for m, t in pm._topic_rules() if m in rule["example"]}, {rule["topic"]}, rule["match"])

    def test_new_question_empty_question_and_audience(self):
        self.assertEqual(pm.question_topic("AI 도구 라이선스는 몇 명부터 사는 게 좋을까요?"), "Q08")
        self.assertIsNone(pm.question_topic(""))
        self.assertIsNone(pm.question_topic(None))
        self.assertEqual(audience.question_interest("반복 보고서를 줄이고 싶어요"), "Q01")
        self.assertIsNone(audience.question_interest(""))

    def test_new_rule_without_topic_is_other_and_file_changes_are_picked_up(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "question_map.json"
            path.write_text(json.dumps({"rules": [{"match": "새 질문", "branch": "STAFF"}, {"match": "다른 질문", "topic": "Q03"}]}), encoding="utf-8")
            with mock.patch.object(pm, "QUESTION_MAP_PATH", path):
                self.assertEqual((pm.question_topic("새 질문입니다"), pm.question_topic("다른 질문입니다")), ("Q08", "Q03"))
                path.write_text(json.dumps({"rules": [{"match": "새 질문", "topic": "Q05"}]}), encoding="utf-8")
                self.assertEqual(pm.question_topic("새 질문입니다"), "Q05")


if __name__ == "__main__":
    unittest.main()
