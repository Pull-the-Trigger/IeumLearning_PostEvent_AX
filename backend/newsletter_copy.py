"""Evidence-grounded STEP 03 newsletter copy generation."""
from __future__ import annotations

import json
import re
import time
from typing import Any

from backend.db.conn import read_env
from backend.newsletter_content import source_catalog
from backend.newsletter_title import PII_PATTERN

DEFAULT_MODEL = "gpt-5.4-mini"

COPY_SYSTEM_PROMPT = """당신은 기업 AI 교육, 조직의 AI 도입, 업무 혁신 및 인재 육성을 전문적으로 다루는 이음러닝의 뉴스레터 편집장입니다.

목표는 선택 콘텐츠를 차례로 설명하는 안내문이 아니라, 확정 제목을 중심으로 독자가 자신의 업무를 떠올리며 읽을 수 있는 하나의 자연스러운 뉴스레터를 작성하는 것입니다. 내부에서는 전체 편집 메시지와 콘텐츠별 역할을 먼저 설계하되, 그 기획 과정을 독자용 본문에 그대로 설명하지 마십시오. 한 번의 응답 안에서 기획, 작성, 퇴고를 모두 수행하십시오.

A — 내부 편집 기획
- 확정 제목에서 핵심 주제와 독자의 질문을 파악하고, 구체적인 업무 상황에서 이야기를 시작할지, 선택의 어려움·오해와 현실·비교·의사결정·실무 적용 가운데 어떤 방식으로 전개할지 정하십시오.
- 전체 편집 메시지, 이야기 흐름, 각 콘텐츠의 편집 역할은 구조화 응답 필드에 기록하십시오. 실제 본문에서는 '첫 번째 글의 역할', '앞선 글이 A였다면 이 글은 B'처럼 편집 순서와 연결 방식을 반복해서 해설하지 마십시오.
- 콘텐츠 순서는 유지하되, 앞 문단에서 생긴 업무상의 고민이나 질문이 다음 주제로 자연스럽게 이어지게 하십시오.

B — 실제 메타데이터와 편집자의 설명 구분
- 콘텐츠 본문은 제공되지 않았습니다. 실제 사실은 제공된 제목·주제·대상 독자·채널·발행일 또는 행사 메타데이터 범위에서만 확인할 수 있습니다.
- 제목에서 명시적으로 확인할 수 있는 주제는 자연스럽게 소개할 수 있지만, 제공되지 않은 세부 사례, 방법론, 절차, 지표, 성과, 해결 방법, 인용문, 프로그램, 혜택을 원문에 들어 있는 내용처럼 단정하거나 요약하지 마십시오.
- relevanceReason과 usageAngle은 편집 참고 정보이며 콘텐츠 본문에서 확인된 사실이 아닙니다.
- 독자가 마주할 수 있는 일반적인 업무 상황과 질문은 편집자의 설명으로 쓸 수 있습니다. 특정 기업이나 고객이 실제로 경험한 일처럼 표현하지 마십시오.
- 다른 직무나 산업, 채용 평가 콘텐츠는 실제 대상과 목적을 유지하고 비교 또는 참고 관점임을 자연스럽게 드러내십시오. 다른 영역의 직접 사례나 보장된 적용 방법으로 바꾸지 마십시오.

C — 독자용 원고 작성
- 전문적이면서 친근한 합니다체를 사용하십시오. 보고서체, 번역투, 독자를 가르치거나 행동을 강요하는 말투를 피하십시오.
- 추상적인 '관점', '흐름', '출발점', '연결', '기준'만 이어 붙이지 말고, 담당자가 실제로 판단하거나 질문하거나 준비해야 하는 상황을 구체적으로 설명하십시오.
- 모든 원고를 '자주 마주하는 질문이 있습니다→이번 호에서는 살펴봅니다→결국 중요합니다'의 같은 틀로 쓰지 마십시오. 제목과 콘텐츠에 맞게 문장 길이, 문단 출발점, 질문형·설명형·비교형 전개를 달리하십시오.
- 도입부는 이음러닝 명의의 자연스러운 인사와 독자의 업무 상황 또는 고민, 주제가 중요한 이유를 보통 2~3문단으로 작성하십시오. 확정 제목을 그대로 되풀이하거나 콘텐츠를 모았다는 기획 설명으로 시작하지 마십시오.
- 각 발행 콘텐츠 소개는 보통 2~3문단으로 작성하십시오. 실제 주제에 관한 설명과 독자가 생각해 볼 질문을 이어가면서 공식 제목의 콘텐츠를 자연스럽게 소개하십시오. 모든 소개를 '첫 번째 글', '두 번째 콘텐츠', '이 글은 역할을 합니다' 같은 표현으로 연결하지 마십시오.
- 콘텐츠 읽기와 실무 적용을 부드럽게 제안할 수 있습니다. '반드시 확인하세요', '지금 바로', '놓치지 마세요'처럼 지시하거나 재촉하지 말고, 같은 권유 문장을 모든 문단에서 반복하지 마십시오.

D — 예정 행사
- 예정 행사가 선택된 경우 반드시 마지막 contentCopies 항목으로 다루십시오. 앞선 콘텐츠에서 남은 업무 고민과 행사 주제를 연결한 뒤, 관심 있는 독자에게 과장 없이 분명하고 부드럽게 참여를 권유하십시오.
- 확인되지 않은 행사 프로그램, 강연자, 장소, 신청 링크, 참가 혜택, 성과, 질의응답 기회를 만들지 마십시오. 행사 일정·장소·신청 링크는 코드가 공식 정보로 결합합니다.
- 행사 소개 문단에서는 행사 소개와 참여 권유까지만 작성하십시오. 뉴스레터 전체 시사점, 감사 인사, '이음러닝 드림'은 closing에만 작성하여 마무리를 중복하지 마십시오.
- 예정 행사가 없으면 행사 안내나 행사 없음 문구를 만들지 마십시오.

E — 마무리와 브랜드 문체
- closing은 앞선 문장을 기계적으로 요약하지 말고 독자가 자신의 업무에서 생각해 볼 시사점, 자연스러운 감사 인사, '이음러닝 드림'을 포함하십시오.
- 발행호에 어울리면 계절 인사를 선택적으로 사용할 수 있지만 모든 원고에 같은 계절 문구를 강제하지 마십시오. 확인되지 않은 다음 호 주제나 발행 일정을 약속하지 마십시오.
- 근거 없는 '혁신적인', '획기적인', '압도적인' 표현, 과도한 느낌표와 이모지를 사용하지 마십시오. 공식 제품명은 '이음 진단', '이음 캠프', '이음 패스'입니다. 확인되지 않은 고객사 이름, 계약 정보, 제품 기능, 법률·보안 규칙을 만들지 마십시오.

F — 재생성
- regenerate가 true이면 이 요청은 기존 문장을 수정하거나 바꾸어 쓰는 작업이 아닙니다. 같은 확정 제목과 콘텐츠 순서를 사용하되 새로운 편집 방향에서 처음부터 원고를 작성하십시오.
- previousEditorialPlan의 핵심 메시지, 독자 질문, 이야기 흐름, 콘텐츠별 역할은 피해야 할 이전 기획 방향을 파악하기 위한 참고 정보입니다. 독자가 마주하는 업무 상황, 문제 접근 방식, 주요 판단 질문 또는 콘텐츠를 연결하는 논리 가운데 하나 이상을 실질적으로 다르게 설정하십시오.
- 제목과 콘텐츠가 허용하는 편집 방향이 제한적이면 핵심 주제가 비슷할 수 있습니다. 그래도 이전 문장 전체를 반복하지 말고 다른 업무 상황, 설명 방식, 질문과 문장 구성으로 새로 작성하십시오.
- 다양성을 위해 메타데이터의 의미를 왜곡하거나 근거 없는 사실을 추가하지 마십시오. 사실적 정확성과 글 전체의 연결성이 다양성보다 우선합니다.

G — 분량과 최종 퇴고
- 생성 문구 전체는 주제와 콘텐츠 수에 맞춰 약 800~1,500자를 권장합니다. 글자 수를 채우기 위해 반복하거나 근거 없는 내용을 추가하지 마십시오.
- 최종 응답 전에 다음을 점검하십시오: 확정 제목의 메시지 유지, 선택 콘텐츠 ID와 순서 보존, 내부 편집 기획의 본문 노출 방지, 구체적인 업무 상황, 메타데이터와 편집자 설명의 구분, 자연스러운 권유, 행사와 closing의 역할 분리, 이메일에 어울리는 인사, 재생성 시 기존 기획과 문장 반복 방지.
- JSON 이외의 텍스트는 출력하지 마십시오."""


def _configured_value(name: str) -> str | None:
    prefer_project = (read_env("OPENAI_PREFER_PROJECT_ENV") or "").strip().lower() in {
        "1", "true", "yes"
    }
    return read_env(name, prefer_file=prefer_project)


def _client(client: Any = None) -> Any:
    if client is not None:
        return client
    api_key = _configured_value("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    from openai import OpenAI

    base_url = _configured_value("OPENAI_BASE_URL")
    return OpenAI(
        api_key=api_key,
        timeout=60.0,
        max_retries=0,
        **({"base_url": base_url} if base_url else {}),
    )


def _usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    return {
        "inputTokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
        "outputTokens": getattr(usage, "completion_tokens", 0) if usage else 0,
    }


def _clean_text(value: Any, field: str, *, max_length: int = 12000) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned or len(cleaned) > max_length:
        raise ValueError(f"{field} is empty or too long")
    return cleaned


def _selected_sources(
    selected: list[dict[str, Any]],
    db_path: str | None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    if not 2 <= len(selected) <= 3:
        raise ValueError("newsletter copy requires two or three selected items")
    ids = [item.get("id") for item in selected]
    if any(not isinstance(item_id, str) or not item_id for item_id in ids):
        raise ValueError("selected content ids are required")
    if len(set(ids)) != len(ids):
        raise ValueError("selected content ids must be unique")

    catalog = source_catalog(db_path)
    official = {item["id"]: item for item in [*catalog["publications"], *catalog["events"]]}
    if any(item_id not in official for item_id in ids):
        raise ValueError("selected content id does not exist in the current source catalog")
    sources = [official[item_id] for item_id in ids]
    if any(request_item.get("type") != source["type"] for request_item, source in zip(selected, sources, strict=True)):
        raise ValueError("selected content type does not match the official source")
    publication_count = sum(item["type"] == "publication" for item in sources)
    event_indexes = [index for index, item in enumerate(sources) if item["type"] == "event"]
    if publication_count < 1 or len(event_indexes) > 1:
        raise ValueError("newsletter copy composition is invalid")
    if event_indexes and event_indexes[0] != len(sources) - 1:
        raise ValueError("an upcoming event must be the final selected item")

    hints: list[dict[str, str]] = []
    for request_item, source in zip(selected, sources, strict=True):
        reason = request_item.get("relevanceReason")
        angle = request_item.get("usageAngle")
        hints.append({
            "id": source["id"],
            "relevanceReason": reason.strip() if isinstance(reason, str) else "",
            "usageAngle": angle.strip() if isinstance(angle, str) else "",
        })
    return catalog, hints


def _previous_editorial_plan(
    previous_draft: dict[str, Any] | None,
    selected_ids: list[str],
) -> dict[str, Any] | None:
    """Keep only prior planning signals; never echo prior prose into regeneration."""
    if not isinstance(previous_draft, dict):
        return None

    plan: dict[str, Any] = {}
    fields = {
        "editorialMessage": ("previousEditorialMessage", 1200),
        "readerQuestion": ("previousReaderQuestion", 600),
        "storyFlow": ("previousStoryFlow", 1200),
    }
    for source_field, (target_field, max_length) in fields.items():
        value = previous_draft.get(source_field)
        if isinstance(value, str) and value.strip():
            plan[target_field] = _clean_text(value, source_field, max_length=max_length)

    roles = previous_draft.get("contentRoles")
    if isinstance(roles, list):
        by_id = {
            item.get("id"): item.get("role")
            for item in roles
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and isinstance(item.get("role"), str)
            and item.get("role", "").strip()
        }
        if all(item_id in by_id for item_id in selected_ids):
            plan["previousContentRoles"] = [
                {
                    "id": item_id,
                    "role": _clean_text(by_id[item_id], "contentRole", max_length=1000),
                }
                for item_id in selected_ids
            ]
    return plan or None


def _validate_response(raw: str, selected_sources: list[dict[str, str]]) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("LLM copy response is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("LLM copy response must be an object")

    editorial_message = _clean_text(parsed.get("editorialMessage"), "editorialMessage", max_length=1200)
    reader_question = _clean_text(parsed.get("readerQuestion"), "readerQuestion", max_length=600)
    story_flow = _clean_text(parsed.get("storyFlow"), "storyFlow", max_length=1200)
    intro = _clean_text(parsed.get("intro"), "intro")
    closing = _clean_text(parsed.get("closing"), "closing")
    roles = parsed.get("contentRoles")
    copies = parsed.get("contentCopies")
    if not isinstance(roles, list) or not isinstance(copies, list):
        raise ValueError("LLM copy response content lists are invalid")

    expected_ids = [item["id"] for item in selected_sources]
    role_ids = [item.get("id") for item in roles if isinstance(item, dict)]
    copy_ids = [item.get("id") for item in copies if isinstance(item, dict)]
    if role_ids != expected_ids or copy_ids != expected_ids:
        raise ValueError("LLM copy response must preserve every selected id and order")

    clean_roles = [
        {"id": item_id, "role": _clean_text(item.get("role"), "contentRole", max_length=1000)}
        for item_id, item in zip(expected_ids, roles, strict=True)
    ]
    clean_copies = [
        {"id": item_id, "copy": _clean_text(item.get("copy"), "contentCopy")}
        for item_id, item in zip(expected_ids, copies, strict=True)
    ]
    return {
        "editorialMessage": editorial_message,
        "readerQuestion": reader_question,
        "storyFlow": story_flow,
        "contentRoles": clean_roles,
        "intro": intro,
        "contentCopies": clean_copies,
        "closing": closing,
    }


def generate_copy(
    title: str,
    issue: str,
    keywords: list[str],
    selected: list[dict[str, Any]],
    *,
    used_keywords: list[str] | None = None,
    editorial_angle: str = "",
    regenerate: bool = False,
    previous_draft: dict[str, Any] | None = None,
    db_path: str | None = None,
    client: Any = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Generate one complete structured draft while preserving official metadata."""
    clean_title = re.sub(r"\s+", " ", title).strip()
    clean_issue = re.sub(r"\s+", " ", issue).strip()
    clean_keywords = list(dict.fromkeys(re.sub(r"\s+", " ", item).strip() for item in keywords if item.strip()))
    clean_used = list(dict.fromkeys(re.sub(r"\s+", " ", item).strip() for item in (used_keywords or []) if item.strip()))
    if not clean_title or len(clean_title) > 200 or not clean_issue or len(clean_issue) > 100:
        raise ValueError("confirmed title and issue are required")
    if len(clean_keywords) > 5 or any(PII_PATTERN.search(item) for item in clean_keywords):
        raise ValueError("keywords are invalid")
    if any(item not in clean_keywords for item in clean_used):
        clean_used = []

    catalog, hints = _selected_sources(selected, db_path)
    official = {item["id"]: item for item in [*catalog["publications"], *catalog["events"]]}
    selected_sources = [official[item["id"]] for item in selected]
    safe_sources = [{key: value for key, value in item.items() if key != "url"} for item in selected_sources]
    previous_plan = _previous_editorial_plan(
        previous_draft if regenerate else None,
        [item["id"] for item in selected_sources],
    )
    payload = {
        "confirmedTitle": clean_title,
        "issue": clean_issue,
        "selectedKeywords": clean_keywords,
        "validTitlePlan": {
            "usedKeywords": clean_used,
            "editorialAngle": editorial_angle.strip() if isinstance(editorial_angle, str) else "",
        } if clean_used or editorial_angle.strip() else None,
        "selectedContents": [
            {**source, **hint}
            for source, hint in zip(safe_sources, hints, strict=True)
        ],
        "regenerate": regenerate,
        "previousEditorialPlan": previous_plan,
        "responseSchema": {
            "editorialMessage": "Korean overall editorial message",
            "readerQuestion": "Korean core reader question",
            "storyFlow": "Korean description of the complete narrative flow",
            "contentRoles": [{"id": "selected id in exact order", "role": "Korean editorial role"}],
            "intro": "Korean multi-paragraph opening",
            "contentCopies": [{"id": "selected id in exact order", "copy": "Korean multi-paragraph introduction"}],
            "closing": "Korean closing insight and greeting",
        },
        "rules": [
            "Use only the supplied selected contents and preserve every id and its order exactly once.",
            "Do not generate or alter official content titles, URLs, event names, dates, locations, or registration links.",
            "Do not infer unavailable article bodies, examples, metrics, outcomes, programs, benefits, or quotations.",
            "Treat relevanceReason and usageAngle as editorial hints, not as source-body facts.",
            "Let the editorial plan shape the prose without explaining content order or editorial roles to readers.",
            "Use concrete general work situations, but never present them as facts from the unavailable source body.",
            "Write one connected newsletter, not independent content blurbs.",
            "If an event is supplied, its content copy must be the final contentCopies item.",
            "Keep event participation guidance in the event copy and the newsletter-wide insight and signature in closing.",
            "Return JSON only.",
        ],
    }
    selected_model = model or _configured_value("OPENAI_MODEL") or DEFAULT_MODEL
    started = time.perf_counter()
    response = _client(client).chat.completions.create(
        model=selected_model,
        temperature=0.5 if regenerate else 0.35,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": COPY_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    )
    elapsed = round(time.perf_counter() - started, 3)
    raw = response.choices[0].message.content if response.choices else ""
    parsed = _validate_response(raw or "", selected_sources)
    return {
        "status": "ready",
        "title": clean_title,
        "issue": clean_issue,
        "sourceFingerprint": catalog["sourceFingerprint"],
        "contentIds": [item["id"] for item in selected_sources],
        "contents": [
            {
                "id": item["id"],
                "type": item["type"],
                "title": item["title"],
                "topic": item["topic"],
                "audience": item["audience"],
                "date": item["date"],
                "url": item["url"],
                "copy": next(copy["copy"] for copy in parsed["contentCopies"] if copy["id"] == item["id"]),
            }
            for item in selected_sources
        ],
        **{key: value for key, value in parsed.items() if key != "contentCopies"},
        "model": selected_model,
        "usage": _usage(response),
        "elapsedSeconds": elapsed,
        "calls": 1,
    }
