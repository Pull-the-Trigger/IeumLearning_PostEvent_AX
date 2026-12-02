"""고객을 직무·산업군·관심 주제로 나누는 공통 기준 + 뉴스레터 수신 대상 API (GET /newsletter/audience).

뉴스레터와 개인 맞춤 콘텐츠가 같은 기준을 쓴다 (화면은 판단하지 않고 값만 보여 줌, 요구사항 U04).

- 직무: 직함 사전(TITLE_ROLE). 데이터에 있는 직함 27개를 사람이 정한 표로 나눈다.
        글자 규칙으로 짐작하지 않으므로, 표에 없는 새 직함만 '기타(미확인)'으로 나오고 사람이 표에 추가하면 된다.
- 산업군: 회사의 KSIC 중분류 번호를 화면의 산업군 13개로 묶는다. 분류 안 된 회사는 '미확인'.
- 관심 주제: 사전 질문(question → Q01~Q08)과 설문 Q5 '듣고 싶은 주제'(글 주제 → Q01~Q08). 둘 다 없으면 '관심사 미확인'.
- 회사 규모: 데이터에 없어 모두 '기타(미확인)' (REQ-B02: 데이터 없는 조건은 시연용 표시).
수신 대상은 마케팅 수신 동의자만 (REQ-B01).
"""
import re
import sqlite3

from fastapi import APIRouter, HTTPException

from backend.app.personal_mail import question_topic
from backend.db.conn import connect

router = APIRouter()

UNKNOWN_ROLE = "기타(미확인)"
# 직함 → 직무 (11/28 팀 확인: 공장장·기획팀 차장 → 현업, 데이터 직군 → DX·AX, 조직문화팀장 → HR, HRD 파트장 → 교육)
TITLE_ROLE = {
    "대표": "경영진", "대표이사": "경영진", "부사장": "경영진", "전무": "경영진", "상무": "경영진",
    "경영기획실장": "경영진", "경영지원본부장": "경영진",
    "인사팀장": "HR", "인사 담당 과장": "HR", "HR팀장": "HR", "조직문화팀장": "HR",
    "교육팀장": "교육", "교육 담당 과장": "교육", "HRD 파트장": "교육",
    "DX추진팀장": "DX·AX", "데이터 분석가": "DX·AX", "데이터팀장": "DX·AX",
    "IT팀장": "IT",
    "개발팀장": "개발", "개발자": "개발", "선임 개발자": "개발", "CTO": "개발",
    "프로덕트 매니저": "현업", "영업기획팀장": "현업", "생산기술팀 과장": "현업", "공장장": "현업", "기획팀 차장": "현업",
}

# KSIC 중분류 번호 → 화면 산업군 (frontend/lib/newsletter-data.ts newsletterIndustries)
INDUSTRY_GROUP = [
    ({21, 27}, "의료·바이오"), ({58, 61, 62, 63}, "IT·소프트웨어"), ({59, 60}, "미디어·콘텐츠"),
    ({64, 65, 66}, "금융·보험"), ({45, 46, 47}, "유통·커머스"), ({85}, "교육"),
    ({70, 71, 72, 73, 74, 75}, "전문서비스·컨설팅"), ({41, 42, 68}, "건설·부동산"), ({84, 94}, "공공·비영리"),
    ({49, 50, 51, 52}, "물류·운송"), (set(range(10, 35)), "제조"),
]

# 설문 Q5 주제(= 발행 글 주제) → Q01~Q08 (화면 관심 주제)
TOPIC_INTEREST = {
    "현업 부서 자동화": "Q01", "직무별 AI 교육 과정": "Q02", "생성형 AI 보안·규정": "Q03",
    "교육 효과 측정": "Q04", "임직원 AI 역량 진단": "Q04", "AI 전환 로드맵": "Q05", "AI 도입 우선순위": "Q05",
    "개발자 채용 평가": "Q07",
}
INTEREST_LABEL = {"Q01": "Q01 AI 활용 및 도입 사례", "Q02": "Q02 교육 과정 및 대상", "Q03": "Q03 보안 및 AI 활용 정책",
                  "Q04": "Q04 성과 측정 및 평가", "Q05": "Q05 AI 도입 전략 및 로드맵", "Q06": "Q06 조직 운영",
                  "Q07": "Q07 서비스 세부 사항", "Q08": "Q08 기타"}


def role_of(title):
    return TITLE_ROLE.get((title or "").strip(), UNKNOWN_ROLE)


def industry_group(industry_mid):
    m = re.match(r"\s*(\d{2})", industry_mid or "")
    if not m:
        return "미확인"
    code = int(m.group(1))
    return next((group for codes, group in INDUSTRY_GROUP if code in codes), "기타")


def question_interest(question):
    return question_topic(question)


def build_audience():
    con = connect()
    try:
        customers = [dict(r) for r in con.execute("""
            SELECT c.email, c.name, c.company, c.title, c.consent, co.industry_mid
            FROM customers c LEFT JOIN companies co ON co.company_key = c.company_key
            WHERE c.consent = 'Y' ORDER BY c.email""")]
        questions = [dict(r) for r in con.execute(
            "SELECT email, pre_question FROM participation WHERE is_test = 0 AND TRIM(COALESCE(pre_question, '')) <> ''")]
        topics = [dict(r) for r in con.execute(
            "SELECT email, TRIM(q5_wanted_topic) AS topic FROM surveys WHERE email IS NOT NULL AND TRIM(COALESCE(q5_wanted_topic, '')) <> ''")]
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"DB를 읽지 못했습니다 ({e}). 빈 DB는 python -m backend.db.init --db <경로>, 기준본은 python -m backend.db.build_base --db <경로> 로 만들고, 시연 DB는 python backend/db/reset_demo.py 로 되돌려 주세요.")
    finally:
        con.close()

    interests, sources = {}, {}
    for q in questions:
        code = question_interest(q["pre_question"])
        interests.setdefault(q["email"], set()).add(code)
        sources.setdefault(q["email"], []).append(f"사전 질문: {q['pre_question']} → {code}")
    for t in topics:
        code = TOPIC_INTEREST.get(t["topic"], "Q08")
        interests.setdefault(t["email"], set()).add(code)
        sources.setdefault(t["email"], []).append(f"설문 Q5: {t['topic']} → {code}")

    rows = []
    for c in customers:
        codes = sorted(interests.get(c["email"], set()))
        rows.append({
            "id": c["email"], "email": c["email"], "name": c["name"], "company": c["company"], "title": c["title"] or "",
            "consent": "Y", "attended": True, "attendanceCount": 0, "surveyResponded": False,
            "role": role_of(c["title"]), "industryGroup": industry_group(c["industry_mid"]), "industry": c["industry_mid"],
            "companySize": "기타(미확인)",
            "interests": [INTEREST_LABEL[x] for x in codes] or ["관심사 미확인"],
            "interestSources": sources.get(c["email"], []),
        })
    return rows


@router.get("/newsletter/audience")
def newsletter_audience():
    return build_audience()
