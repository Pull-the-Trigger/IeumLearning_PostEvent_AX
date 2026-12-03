"""뉴스레터 테스트용 임시 DB 만들기. 실제 data/processed/ieum.db 를 읽거나 복사하지 않는다.

빈 DB(schema.sql + ensure_schema)에 테스트가 확인하는 내용에 필요한 최소 데이터만 넣는다:
- 행사 E01~E05 (이미 지난 행사), include_test_event 이면 테스트 행사 E07 (뉴스레터 근거에서 빠져야 함)
- 발행 글 C001~C014 (실제 03 파일의 앞부분과 같은 제목·주제·대상, 기준일 2026-12-01 보다 이전)
- 참가자·설문 (사전 질문·희망 주제 문장, E07 테스트 참가자 1명)
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.db import event_data as ed
from backend.db.conn import connect

EVENTS = [
    ("E01", "CEO 인사이트 특강 (서울)", "2026-07-09", "대표 특강"),
    ("E02", "HR 담당자 AI 특강", "2026-07-23", "HR 특강"),
    ("E03", "AI 빌더톤 데모데이", "2026-08-13", "빌더톤"),
    ("E04", "CEO 인사이트 특강 (부산)", "2026-08-27", "대표 특강"),
    ("E05", "실무자 AI 교육 설명회", "2026-09-10", "교육 설명회"),
]
TEST_EVENT = ("E07", "테스트 행사", "2026-11-26", "테스트")

CONTENTS = [
    ("C001", "2026-07-05", "블로그", "비개발 직군 교육에서 중도 이탈이 생기는 구간", "직무별 AI 교육 과정", "교육 담당자"),
    ("C002", "2026-07-06", "블로그", "HR 담당자 특강에서 가장 많이 나온 고민", "행사 후기", "HR 담당자"),
    ("C003", "2026-07-11", "링크드인", "7월 CEO 인사이트 특강에서 나온 질문 정리", "행사 후기", "경영진"),
    ("C004", "2026-07-14", "블로그", "대표가 직접 챙겨야 하는 결정 세 가지", "AI 전환 로드맵", "경영진"),
    ("C005", "2026-07-15", "링크드인", "작은 회사가 AI 도입을 시작할 때 정해야 할 것", "AI 도입 우선순위", "경영진"),
    ("C006", "2026-07-16", "블로그", "자동화 과제를 고르는 점수표", "현업 부서 자동화", "DX 담당자"),
    ("C007", "2026-07-21", "링크드인", "규정을 만들고도 지켜지지 않는 경우", "생성형 AI 보안·규정", "DX 담당자"),
    ("C008", "2026-07-23", "블로그", "현업이 만든 자동화가 석 달 뒤에 멈추는 이유", "현업 부서 자동화", "DX 담당자"),
    ("C009", "2026-07-24", "블로그", "주간 보고서 작성 시간을 줄인 재무팀 사례", "현업 부서 자동화", "현업 팀장"),
    ("C010", "2026-07-25", "블로그", "예산 3천만 원으로 시작한 중견기업의 1년", "AI 도입 우선순위", "경영진"),
    ("C011", "2026-07-26", "블로그", "만족도 점수가 높아도 성과가 없는 교육", "교육 효과 측정", "교육 담당자"),
    ("C012", "2026-07-27", "블로그", "1년 계획을 분기별로 나누는 방법", "AI 전환 로드맵", "경영진"),
    ("C013", "2026-07-30", "블로그", "AI를 쓰게 한 코딩 테스트에서 무엇을 평가하는가", "개발자 채용 평가", "개발팀장"),
    ("C014", "2026-07-31", "블로그", "교육 전후 차이를 숫자로 보여 주는 방법", "교육 효과 측정", "교육 담당자"),
]

# (event_id, email, name, company, title, pre_question)
PARTICIPANTS = [
    ("E01", "a@example.com", "가", "가나", "대표", "AI 도입을 시작할 때 예산을 어떻게 잡아야 하나요?"),
    ("E01", "b@example.com", "나", "다라", "팀장", "현업 부서 자동화를 석 달 넘게 유지하려면 어떻게 해야 하나요?"),
    ("E02", "c@example.com", "다", "마바", "HR 담당자", "교육 효과 측정을 어떻게 설계하면 좋을까요?"),
    ("E02", "d@example.com", "라", "사아", "교육 담당자", ""),
]
# (survey_id, event_id, q4, q5)
SURVEYS = [
    ("S001", "E01", "AI 도입 로드맵 사례", "생성형 AI 보안·규정"),
    ("S002", "E02", "교육 효과 측정 사례", "직무별 AI 교육 과정"),
]


def create_newsletter_db(path: str | Path, *, include_test_event: bool = False, keywords: bool = False) -> Path:
    """path 에 임시 DB 를 만들어 돌려줌. keywords=True 면 키워드 후보도 한 번 만들어 둠(실제 서버가 쓰던 상태와 같게)."""
    path = Path(path)
    con = connect(path)
    try:
        con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
        ed.ensure_schema(con)
        events = [*EVENTS, *([TEST_EVENT] if include_test_event else [])]
        for event_id, name, date, kind in events:
            con.execute("INSERT INTO events (event_id, event_name, event_date, event_type) VALUES (?, ?, ?, ?)", (event_id, name, date, kind))
        for row in CONTENTS:
            con.execute("INSERT INTO contents (content_id, published_date, channel, title, topic, audience) VALUES (?, ?, ?, ?, ?, ?)", row)
        for event_id, email, name, company, title, question in PARTICIPANTS:
            key = company.casefold()
            con.execute("INSERT OR IGNORE INTO companies (company_key, company_name) VALUES (?, ?)", (key, company))
            con.execute("INSERT OR IGNORE INTO customers (email, name, company, company_key, title) VALUES (?, ?, ?, ?, ?)", (email, name, company, key, title))
            con.execute("INSERT INTO participation (event_id, email, name, company, title, pre_question, attended, is_test) VALUES (?, ?, ?, ?, ?, ?, 'Y', 0)",
                        (event_id, email, name, company, title, question))
        for survey_id, event_id, q4, q5 in SURVEYS:
            con.execute("INSERT INTO surveys (survey_id, event_id, response_date, q4_helpful_content, q5_wanted_topic) VALUES (?, ?, '2026-07-31', ?, ?)",
                        (survey_id, event_id, q4, q5))
        if include_test_event:   # 테스트 행사의 참가자·사전 질문은 키워드 근거에서 빠져야 함
            con.execute("INSERT OR IGNORE INTO companies (company_key, company_name) VALUES ('테스트회사', '테스트회사')")
            con.execute("INSERT OR IGNORE INTO customers (email, name, company, company_key, title) VALUES ('t@example.com', '테', '테스트회사', '테스트회사', '팀장')")
            con.execute("INSERT INTO participation (event_id, email, name, company, title, pre_question, attended, is_test) VALUES ('E07', 't@example.com', '테', '테스트회사', '팀장', '테스트 전용 양자컴퓨팅 질문', 'Y', 1)")
        con.commit()
    finally:
        con.close()
    if keywords:
        from backend.newsletter_keyword_simple import build
        build(path)
    return path


class FixtureDbMixin:
    """setUp 에서 임시 DB 를 만들고 DB_PATH 를 그 파일로 돌림 (끝나면 원래대로). self.fixture_db 로 경로를 씀."""

    fixture_options: dict = {}

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture_db = create_newsletter_db(Path(folder.name) / "newsletter.db", **self.fixture_options)
        env = mock.patch.dict(os.environ, {"DB_PATH": str(self.fixture_db)})
        env.start()
        self.addCleanup(env.stop)
