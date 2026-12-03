"""문의 처리 공통 규칙: 영업일·답변 기한·추천 부서·분류 이름. 들여오기와 API 가 같이 씀.

값은 backend/config/org.json (deadline, departments, holidays), 기준일은 backend.db.conn.today().
"""
from datetime import date, timedelta

from backend.config import org

# 분류기 코드 → 화면 분류 이름 (frontend/lib/inquiry-data.ts INQUIRY_CATEGORIES)
CATEGORY_NAME = {
    "SALES": "영업 문의", "MATERIAL": "자료 요청", "FACT": "사실 확인", "STAFF": "담당자 확인",
    "UNSUBSCRIBE": "수신 거부", "AUTO_REPLY": "자동 회신", "THANKS_ONLY": "감사 인사",
}
CATEGORIES = list(CATEGORY_NAME.values())
# 답변하지 않는 분류 → 처음 상태 '답변 불필요'
NO_REPLY_CATEGORIES = {"자동 회신", "감사 인사", "수신 거부"}
CHANNELS = ["감사 메일", "맞춤 메일", "뉴스레터", "기타"]
CHANNEL_OF = {"thank_you": "감사 메일", "custom_followup": "맞춤 메일", "periodic": "뉴스레터"}


def deadline_rules():
    d = org.load().get("deadline", {})
    return {
        "late": int(d.get("inquiry_late_business_days", 3)),
        "overdue": int(d.get("inquiry_overdue_business_days", 5)),
        "holidays": list(d.get("holidays", [])),
    }


def is_business_day(day: date, holidays=None) -> bool:
    holidays = deadline_rules()["holidays"] if holidays is None else holidays
    return day.weekday() < 5 and day.isoformat() not in holidays


def add_business_days(day: date, n: int, holidays=None) -> date:
    """day 다음 영업일부터 n 영업일 뒤 (frontend addBusinessDays 와 같음)."""
    holidays = deadline_rules()["holidays"] if holidays is None else holidays
    while n > 0:
        day += timedelta(days=1)
        if is_business_day(day, holidays):
            n -= 1
    return day


def deadline_of(received: date, today: date, status: str | None = None, rules=None):
    """'overdue'(기한 지남) / 'late'(답변 늦음) / None. 답변 완료·답변 불필요면 None.
    frontend inquiryDeadline 과 같은 규칙: 오늘 > 접수 + N 영업일."""
    if status in ("answered", "no_reply"):
        return None
    rules = rules or deadline_rules()
    if today > add_business_days(received, rules["overdue"], rules["holidays"]):
        return "overdue"
    if today > add_business_days(received, rules["late"], rules["holidays"]):
        return "late"
    return None


def recommend_department(category: str, body: str) -> str:
    """추천 부서. 영업 문의 → 영업. 담당자 확인·사실 확인은 본문을 org.json 부서 handles 낱말과 맞춰 봄
    (기본 부서가 아닌 부서 먼저). 나머지·못 찾으면 기본 부서(마케팅)."""
    default = org.default_department()
    if category == "영업 문의":
        return "영업"
    if category in ("담당자 확인", "사실 확인"):
        text = body or ""
        for dept in sorted(org.departments(), key=lambda d: d["name"] == default):
            if any(word in text for word in dept["handles"]):
                return dept["name"]
    return default
