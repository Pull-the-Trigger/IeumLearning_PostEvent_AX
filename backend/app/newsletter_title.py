"""Newsletter title generation API."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.newsletter_title import generate_title

router = APIRouter(prefix="/newsletter/title", tags=["newsletter"])


class PreviousEvidence(BaseModel):
    id: str
    type: str


class PreviousPlan(BaseModel):
    title: str
    selectedKeywords: list[str] = Field(min_length=1, max_length=5)
    usedKeywords: list[str] = Field(default_factory=list)
    editorialAngle: str
    interestTypes: list[str] = Field(default_factory=list)
    evidence: list[PreviousEvidence] = Field(default_factory=list)


class TitleRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=5)
    previousTitle: str = ""
    regenerate: bool = False
    previousPlans: list[PreviousPlan] = Field(default_factory=list, max_length=6)


@router.post("/generate")
def newsletter_title(request: TitleRequest) -> dict:
    try:
        return generate_title(
            request.keywords,
            previous_title=request.previousTitle,
            regenerate=request.regenerate,
            previous_plans=[{
                "title": item.title,
                "selected_keywords": item.selectedKeywords,
                "used_keywords": item.usedKeywords,
                "editorial_angle": item.editorialAngle,
                "interest_types": item.interestTypes,
                "evidence": [evidence.model_dump() for evidence in item.evidence],
            } for item in request.previousPlans],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="제목 생성 응답을 검증하지 못했습니다.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="뉴스레터 제목을 생성하지 못했습니다.") from exc
