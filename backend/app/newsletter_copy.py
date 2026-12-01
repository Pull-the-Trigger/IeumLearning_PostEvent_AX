"""STEP 03 newsletter copy generation API."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.newsletter_copy import generate_copy

router = APIRouter(prefix="/newsletter/copy", tags=["newsletter"])


class SelectedContent(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    type: Literal["publication", "event"]
    relevanceReason: str = Field(default="", max_length=2000)
    usageAngle: str = Field(default="", max_length=2000)


class PreviousContentCopy(BaseModel):
    id: str
    copy_text: str = Field(alias="copy")


class PreviousContentRole(BaseModel):
    id: str
    role: str = Field(max_length=1000)


class PreviousDraft(BaseModel):
    editorialMessage: str = ""
    readerQuestion: str = ""
    storyFlow: str = ""
    contentRoles: list[PreviousContentRole] = Field(default_factory=list)
    # Accepted for compatibility with drafts created before regeneration payloads
    # were reduced. The generator intentionally excludes this prose from the LLM.
    intro: str = ""
    contents: list[PreviousContentCopy] = Field(default_factory=list)
    closing: str = ""


class CopyRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    issue: str = Field(min_length=1, max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=5)
    usedKeywords: list[str] = Field(default_factory=list, max_length=5)
    editorialAngle: str = Field(default="", max_length=2000)
    selectedContents: list[SelectedContent] = Field(min_length=2, max_length=3)
    regenerate: bool = False
    previousDraft: PreviousDraft | None = None


@router.post("/generate")
def newsletter_copy(request: CopyRequest) -> dict[str, Any]:
    try:
        return generate_copy(
            request.title,
            request.issue,
            request.keywords,
            [item.model_dump() for item in request.selectedContents],
            used_keywords=request.usedKeywords,
            editorial_angle=request.editorialAngle,
            regenerate=request.regenerate,
            previous_draft=request.previousDraft.model_dump(by_alias=True) if request.previousDraft else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="뉴스레터 원고 응답을 검증하지 못했습니다.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="뉴스레터 원고를 생성하지 못했습니다.") from exc
