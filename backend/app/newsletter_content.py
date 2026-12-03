"""STEP 02 newsletter content relevance and combination APIs."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.newsletter_content import (
    generate_content_recommendations,
    recommend_combinations,
    source_catalog,
)

router = APIRouter(prefix="/newsletter/content", tags=["newsletter"])


class TitlePlan(BaseModel):
    validForTitle: bool = False
    usedKeywords: list[str] = Field(default_factory=list)
    editorialAngle: str = ""
    evidence: list[dict[str, Any]] = Field(default_factory=list)


class MetadataEvidence(BaseModel):
    field: Literal["title", "topic", "audience", "channel", "date", "type"]
    value: str


class TitleElementEvidence(MetadataEvidence):
    element: str
    contentId: str


class TitleAnalysis(BaseModel):
    coreQuestion: str
    requiredElements: list[str]
    supported: bool
    elementEvidence: list[TitleElementEvidence] = Field(default_factory=list)
    missingElements: list[str] = Field(default_factory=list)
    unsupportedReason: str = ""


class Candidate(BaseModel):
    id: str
    type: Literal["publication", "event"]
    relevanceType: Literal["direct", "supplementary"]
    reason: str
    usageAngle: str
    metadataEvidence: list[MetadataEvidence] | None = None
    supportsElements: list[str] | None = None


class Recommendation(BaseModel):
    id: str
    name: str
    ids: list[str]
    reason: str
    itemReasons: dict[str, str] = Field(default_factory=dict)
    supportedElements: list[str] = Field(default_factory=list)
    isRepeated: bool = False


class InitialRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    keywords: list[str] = Field(default_factory=list, max_length=5)
    titlePlan: TitlePlan | None = None


class RerunRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    keywords: list[str] = Field(default_factory=list, max_length=5)
    candidates: list[Candidate]
    titleAnalysis: TitleAnalysis | None = None
    previousRecommendations: list[Recommendation] = Field(default_factory=list, max_length=2)


@router.get("/version")
def content_version() -> dict[str, str]:
    sources = source_catalog()
    return {"asOfDate": sources["asOfDate"], "sourceFingerprint": sources["sourceFingerprint"]}


@router.post("/recommend")
def content_recommend(request: InitialRequest) -> dict[str, Any]:
    try:
        return generate_content_recommendations(
            request.title,
            request.keywords,
            request.titlePlan.model_dump() if request.titlePlan else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="콘텐츠 추천 응답을 검증하지 못했습니다.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="콘텐츠 추천을 생성하지 못했습니다.") from exc


@router.post("/recommendations")
def content_rerun(request: RerunRequest) -> dict[str, Any]:
    try:
        return recommend_combinations(
            request.title,
            request.keywords,
            [item.model_dump(exclude_none=True) for item in request.candidates],
            [item.model_dump() for item in request.previousRecommendations],
            title_analysis=request.titleAnalysis.model_dump() if request.titleAnalysis else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="콘텐츠 후보군 또는 추천 응답을 검증하지 못했습니다.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="콘텐츠 조합을 다시 추천하지 못했습니다.") from exc
