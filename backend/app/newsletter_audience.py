"""Read-only newsletter audience queries backed by the unified customer data."""

import hashlib
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.personal_content import role_of
from backend.db.conn import connect

router = APIRouter(prefix="/newsletter/audience", tags=["newsletter"])

ROLE_OPTIONS = tuple((value, value) for value in ("경영진", "HR", "교육", "DX·AX", "IT", "개발", "현업", "기타(미확인)"))
INTEREST_OPTIONS = (("Q01", "Q01 AI 활용 및 도입 사례"), ("Q02", "Q02 교육 과정 및 대상"), ("Q03", "Q03 보안 및 AI 활용 정책"), ("Q04", "Q04 성과 측정 및 평가"), ("Q05", "Q05 AI 도입 전략 및 로드맵"), ("Q06", "Q06 조직 운영"), ("Q07", "Q07 서비스 세부 사항"), ("Q08", "Q08 기타"), ("UNKNOWN", "관심사 미확인"))
KSIC_MAJOR_OPTIONS = (("A", "농업, 임업 및 어업"), ("B", "광업"), ("C", "제조업"), ("D", "전기, 가스, 증기 및 공기 조절 공급업"), ("E", "수도, 하수 및 폐기물 처리, 원료 재생업"), ("F", "건설업"), ("G", "도매 및 소매업"), ("H", "운수 및 창고업"), ("I", "숙박 및 음식점업"), ("J", "정보통신업"), ("K", "금융 및 보험업"), ("L", "부동산업"), ("M", "전문, 과학 및 기술 서비스업"), ("N", "사업시설 관리, 사업 지원 및 임대 서비스업"), ("O", "공공 행정, 국방 및 사회보장 행정"), ("P", "교육 서비스업"), ("Q", "보건업 및 사회복지 서비스업"), ("R", "예술, 스포츠 및 여가관련 서비스업"), ("S", "협회 및 단체, 수리 및 기타 개인 서비스업"), ("T", "가구 내 고용활동 및 달리 분류되지 않은 자가 소비 생산활동"), ("U", "국제 및 외국기관"), ("UNKNOWN", "산업군 미확인"))


class AudienceConditions(BaseModel):
    roles: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)


class AudiencePreviewRequest(AudienceConditions):
    search: str = ""


class AudienceProfile(BaseModel):
    id: str
    name: str
    company: str
    title: str
    email: str
    consent: Literal["Y", "N"]
    role: str
    industry: str
    interests: list[str] = Field(default_factory=list)


class AudiencePreviewResponse(BaseModel):
    status: Literal["ready", "no_match", "error"]
    count: int
    profiles: list[AudienceProfile]
    conditions: AudienceConditions
    source: str


def _question_key(event_id: str, email: str) -> str:
    normalized = re.sub(r"\s+", " ", email.strip().lower())
    return hashlib.sha256(f"{event_id}|{normalized}".encode("utf-8")).hexdigest()


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    con = connect()
    try:
        return [dict(row) for row in con.execute(sql, params)]
    finally:
        con.close()


def _load_profiles() -> list[AudienceProfile]:
    customers = _rows("""SELECT c.email, c.name, c.company, c.title, c.consent, COALESCE(co.industry_major, '') AS industry_major FROM customers c LEFT JOIN companies co ON co.company_key = c.company_key WHERE TRIM(COALESCE(c.email, '')) <> '' ORDER BY c.email""")
    response_rows = _rows("""SELECT r.response_key, r.question_code FROM question_response_types r JOIN question_analysis_items i ON i.response_key = r.response_key WHERE i.status = 'completed'""")
    participation_rows = _rows("""SELECT p.email, p.event_id FROM participation p JOIN customers c ON c.email = p.email WHERE p.attended = 'Y'""")
    response_by_key = {row["response_key"]: row["question_code"] for row in response_rows}
    interest_by_email: dict[str, set[str]] = {}
    for row in participation_rows:
        code = response_by_key.get(_question_key(row["event_id"], row["email"]))
        if code:
            interest_by_email.setdefault(row["email"], set()).add(code)
    return [AudienceProfile(id=row["email"], name=row["name"] or "", company=row["company"] or "", title=row["title"] or "", email=row["email"], consent="Y" if row["consent"] == "Y" else "N", role=role_of(row["title"] or ""), industry=row["industry_major"] or "UNKNOWN", interests=sorted(interest_by_email.get(row["email"], set())) or ["UNKNOWN"]) for row in customers]


def _matches(profile: AudienceProfile, conditions: AudienceConditions) -> bool:
    return (not conditions.roles or profile.role in conditions.roles) and (not conditions.industries or profile.industry in conditions.industries) and (not conditions.interests or set(profile.interests).intersection(conditions.interests))


def _option(value: str, label: str, profiles: list[AudienceProfile]) -> dict:
    matched = [profile for profile in profiles if value in (profile.role, profile.industry, *profile.interests)]
    return {"value": value, "label": label, "fullLabel": label, "totalCustomerCount": len(matched), "eligibleCustomerCount": sum(profile.consent == "Y" for profile in matched)}


@router.get("/options")
def audience_options() -> dict:
    profiles = _load_profiles()
    industry_values = {profile.industry[:1]: profile.industry for profile in profiles if profile.industry != "UNKNOWN"}
    return {"roles": [_option(value, label, profiles) for value, label in ROLE_OPTIONS], "industries": [_option(industry_values.get(value, value if value == "UNKNOWN" else f"{value} {label}"), label if value == "UNKNOWN" else f"{value} {label}", profiles) for value, label in KSIC_MAJOR_OPTIONS], "interests": [_option(value, label, profiles) for value, label in INTEREST_OPTIONS], "companySizes": [], "companySizeStatus": "unavailable", "source": "customers+companies+question_analysis"}


@router.post("/preview", response_model=AudiencePreviewResponse)
def audience_preview(payload: AudiencePreviewRequest) -> AudiencePreviewResponse:
    valid_roles = {value for value, _ in ROLE_OPTIONS}
    valid_industries = {value for value, _ in KSIC_MAJOR_OPTIONS} | {f"{value} {label}" for value, label in KSIC_MAJOR_OPTIONS if value != "UNKNOWN"}
    valid_interests = {value for value, _ in INTEREST_OPTIONS}
    if invalid := set(payload.roles) - valid_roles:
        raise HTTPException(status_code=400, detail=f"알 수 없는 직무 코드: {sorted(invalid)}")
    if invalid := set(payload.industries) - valid_industries:
        raise HTTPException(status_code=400, detail=f"알 수 없는 산업군 코드: {sorted(invalid)}")
    if invalid := set(payload.interests) - valid_interests:
        raise HTTPException(status_code=400, detail=f"알 수 없는 관심 주제 코드: {sorted(invalid)}")
    profiles = [profile for profile in _load_profiles() if profile.consent == "Y" and _matches(profile, payload)]
    search = payload.search.strip().lower()
    if search:
        profiles = [profile for profile in profiles if search in profile.name.lower() or search in profile.company.lower() or search in profile.email.lower()]
    return AudiencePreviewResponse(status="ready" if profiles else "no_match", count=len(profiles), profiles=profiles, conditions=payload, source="customers+companies+question_analysis")
