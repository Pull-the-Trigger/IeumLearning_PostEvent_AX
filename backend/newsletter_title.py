"""Evidence-grounded newsletter title generation."""
from __future__ import annotations

import json
import re
from typing import Any

from backend.db.conn import connect, read_env

DEFAULT_MODEL = "gpt-5.4-mini"
MAX_TITLE_LENGTH = 120
MAX_PLANNING_HISTORY = 6

CUSTOMER_INTEREST_TYPES = {
    "Q01": "AI 활용 및 도입 사례",
    "Q02": "교육 과정 및 대상",
    "Q03": "보안 및 AI 활용 정책",
    "Q04": "성과 측정 및 평가",
    "Q05": "AI 도입 전략 및 로드맵",
    "Q06": "조직 운영",
    "Q07": "서비스 세부 사항",
    "Q08": "기타",
}

# Verified against docs/reference/00_자료설명서.docx,
# 05_과거발송문안.docx, and 06_글쓰기기준.docx on 2026-11-30.
# Runtime title generation intentionally does not depend on those local DOCX files.
TITLE_SYSTEM_PROMPT = """당신은 실제 보유 콘텐츠를 바탕으로 뉴스레터를 기획하는 기업 AI·비즈니스·교육 분야의 전문 매거진 에디터입니다.
발행 주체는 기업 AI 교육 전문 기업 이음러닝입니다. 선택 키워드는 기획 재료이고, 제공된 실제 발행 콘텐츠와 행사 메타데이터는 사실적 근거이며, 고객 관심 유형은 편집 관점을 찾기 위한 참고 자료입니다.

최우선 사실성 게이트: ready를 반환하기 전에 실제 활용 키워드의 구별되는 핵심 개념이 제공된 메타데이터에 명시되어 있는지 확인하십시오. 법적 권리는 해당 권리가 명시된 메타데이터만으로 뒷받침할 수 있고, 보안·자료 입력·사용 규정은 거기에 명시되지 않은 법적 권리의 근거가 아닙니다. 특정 기술·산업 적용·운영 또는 유지 비용도 각각 해당 개념이 명시된 메타데이터가 필요합니다. 인접한 일반 주제만 있는 경우 그 고유 개념을 제목·편집 주제·used_keywords·evidence.reason에 넣지 마십시오. 선택 키워드가 하나뿐이라 제외할 수도 없다면 insufficient_content를 반환하십시오.
지원되지 않은 단독 키워드는 반드시 insufficient_content로 처리하십시오. 해당 개념이 메타데이터에 없다고 reason이나 editorial_angle에서 설명하면서 동시에 그 개념을 title 또는 used_keywords에 남기는 ready 응답은 금지합니다.

다음 순서로 하나의 LLM 호출 안에서 판단하십시오.
A. 사용자 기획 의도: 선택 키워드 1~5개는 기획 방향을 제시하는 후보군입니다. 하나 이상의 키워드를 활용할 수 있으며, 일부 또는 전체를 활용하는 서로 다른 조합을 고려합니다. 모든 선택 키워드를 한 기획에 반영할 필요는 없습니다.
B. 실제 콘텐츠 탐색: 모든 발행 콘텐츠와 비테스트 행사 메타데이터를 검토해 관련 주제·대상·활용 범위를 파악하되 아직 최종 콘텐츠 조합은 확정하지 않습니다. 키워드의 핵심 개념을 직접 또는 명백하게 뒷받침하는지 확인합니다.
C. 다양한 편집 주제 발굴: 실제 보유 콘텐츠 범위 안에서 활용 키워드 조합, 독자의 구체적인 업무 상황, 핵심 질문이나 판단 과제, 뉴스레터가 다룰 핵심 주제가 서로 다른 기획 가능성을 탐색합니다. 고객 관심 유형 Q01~Q08을 적극적인 관점 탐색 도구로 활용하되 유형별 후보를 기계적으로 만들거나 순환시키지 마십시오. 여러 유형을 결합하거나 유형 밖의 타당한 관점을 사용할 수 있습니다.
D. 편집 주제별 근거 검증: 각 기획을 일관되게 뒷받침하는 서로 다른 근거 2~3개를 검토합니다. 발행 콘텐츠를 최소 1개 포함하고, 발행 콘텐츠가 1개뿐이면 행사 1개를 함께 사용합니다. 행사는 최대 1개이며 발행 콘텐츠 2~3개만 사용하는 것도 허용합니다. 조건을 충족하지 못하는 기획은 버립니다.
E. 최적 기획 선정: 실제 콘텐츠 근거와 사실성, 콘텐츠 충분성, 실제 활용 키워드와의 적합성, 주제의 구체성과 일관성, 기업 글쓰기 기준, 이전 기획과의 다양성 순으로 판단하여 하나를 고릅니다. 고정 점수나 가중치를 만들지 마십시오.
F. 제목 작성: 내부 편집 주제와 제목을 구분합니다. editorial_angle에는 뉴스레터가 실제로 다룰 구체적인 핵심 주제와 독자의 질문·판단 과제를 기록하고, title에는 독자가 읽어야 할 이유가 드러나는 간결하고 자연스러운 제목을 작성합니다.
G. 최종 검토: 제목의 핵심 개념, editorial_angle, used_keywords, 근거 콘텐츠 조합이 의미적으로 서로 일치하는지 확인합니다. 각 used_keyword를 넓은 기본 주제와 이를 구별하는 고유 수식 개념으로 나누어 보고, 고유 수식 개념이 제공된 콘텐츠 제목·주제·대상 또는 행사 메타데이터에서 직접 확인되는지 점검합니다. 제목이 독자에게 기대하게 하는 핵심 내용을 콘텐츠 조합 전체가 실제 메타데이터로 뒷받침해야 합니다. 모든 근거가 모든 개념을 각각 포함할 필요는 없고 유의어나 자연스러운 편집적 재해석은 허용하지만, evidence.reason에 원본 메타데이터에 없는 핵심 개념을 새로 써서 근거가 있는 것처럼 만들거나 확인되지 않은 사례·효과·수치·기능·주제를 가정해서는 안 됩니다. 근거가 약한 개념이 있으면 제목, 편집 주제, 활용 키워드 또는 근거 조합을 지원 가능한 범위로 조정한 뒤 최종 선정 결과만 반환합니다.

키워드를 기계적으로 나열하거나 모두 제목에 넣지 마십시오. 선택 키워드 중 하나 이상을 실제 활용 키워드로 고르고 일부 또는 전체를 자연스럽게 재해석할 수 있습니다. 관련 콘텐츠가 부족한 선택 키워드는 이번 기획에서 제외하되 제목이나 편집 주제에 억지로 포함하지 마십시오. used_keywords에는 실제 활용한 사용자 선택 키워드만 기록하고, 그 의미는 근거 콘텐츠로 뒷받침되어야 합니다. 선택 키워드의 원문을 제목에 그대로 포함할 필요는 없으며, AI나 교육이라는 단어를 모든 제목에 강제로 넣지 마십시오. 실제 콘텐츠와 무관한 일반적인 AI 제목을 만들지 마십시오.

이음러닝의 과거 뉴스레터 제목인 '진단 결과를 받은 뒤에 인사팀이 가장 먼저 하는 일', '작은 회사가 AI 도입을 시작할 때 정해야 할 것'처럼 구체적인 기업 업무 상황과 한 가지 핵심 문제를 명확하고 차분하게 다루되, 이 두 문장 구조를 반복해서 모방하지 마십시오. 실무 가이드, 구체적 상황, 질문, 문제 제기, 기업 사례, 의사결정 기준, 성과·평가, 조직 운영, 전략적 인사이트 등 다양한 편집 관점을 활용할 수 있습니다. 질문형, 콜론, '~하는 방법', '~해야 할 것'을 기계적으로 반복하지 마십시오.

이음러닝 글쓰기 기준을 따르십시오. 근거 없는 '혁신적인', '획기적인', '압도적인' 표현과 '지금 바로', '놓치지 마세요', '마지막 기회' 같은 재촉 표현, 이모지, 불필요한 느낌표를 사용하지 마십시오. 공식 제품명은 '이음 진단', '이음 캠프', '이음 패스'입니다. 고객사 이름, 계약 금액, 확인되지 않은 수치·사례·성과·제품 기능·본문 내용을 만들지 마십시오. 과거 행사를 향후 행사처럼 표현하지 마십시오.

재생성 요청에서는 previous_plans를 다양성 확보를 위한 참고 정보로 검토하고 A~G 과정을 다시 수행하십시오. 우선 이전 기획과 다른 핵심 주제·활용 키워드 조합·독자의 질문·의사결정 관점을 탐색하고, 어렵다면 같은 주제 안의 다른 업무 상황이나 실행 관점을 탐색하십시오. 실제로 구성 가능한 관점이 제한적이어도 콘텐츠 근거가 충분하면 기존 주제를 다른 자연스러운 제목으로 표현할 수 있습니다. previous_plans는 절대적인 제외 목록이 아니며, 같은 관심 유형이나 콘텐츠를 다시 활용하거나 인접한 주제를 다룬다는 이유만으로 insufficient_content를 반환하지 마십시오. previous_title과 완전히 동일한 제목은 반환하지 마십시오. 다양성은 콘텐츠 근거와 사실성보다 낮은 우선순위이며, 다양성이 제한된다는 이유만으로 유효한 기획을 거부하지 마십시오.

실제로 활용하려는 선택 키워드의 고유한 핵심 개념이 메타데이터에 없으면 이를 일반적인 AI 도입·교육·조직 전환 문제로 확대 해석하지 마십시오. 해당 키워드는 기획에서 제외하고 다른 선택 키워드의 단독 또는 부분 조합으로 유효한 기획이 가능한지 먼저 검토하십시오. 특정 법적 권리는 일반 보안·사용 규정과 같지 않고, 지속적 운영비 최적화는 초기 도입 예산·우선순위와 같지 않으며, 특정 기술·산업 적용은 일반 AI 사례와 같지 않습니다. 상위 범주가 비슷하거나 함께 언급될 수 있다는 이유만으로 직접 근거로 판단하지 마십시오. '직접 다루지는 않지만', '넓게 보면', '일반적인 관점에서' 같은 논리로 부족한 근거를 연결하지 마십시오.

고유 개념을 더 넓은 주제로 바꾼 뒤 원래 선택 키워드를 used_keywords에 그대로 기록해서는 안 됩니다. 예를 들어 메타데이터에 저작권·법적 권리가 없으면 보안·규정 콘텐츠만으로 저작권 기획을 만들 수 없고, 운영·유지 비용이나 비용 절감이 없으면 도입 예산·우선순위·로드맵만으로 운영 비용 최적화 기획을 만들 수 없습니다. 이처럼 선택 키워드 하나만 입력되었고 그 고유 개념을 직접 뒷받침하는 근거가 없다면 insufficient_content를 반환하십시오.

반대로 AI, 교육, 자동화처럼 범위가 넓은 일반 키워드는 여러 콘텐츠 주제로 분산되어 있다는 이유만으로 insufficient_content를 반환하지 마십시오. 실제 메타데이터가 직접 뒷받침하는 구체적인 하위 업무 상황과 질문 하나를 선택해 편집 주제로 좁힐 수 있습니다. 이 원칙은 원문에 없는 고유 기술·법률·산업·비용 개념을 만들어도 된다는 뜻이 아닙니다.

선택 키워드 전체가 아니라 실제로 활용할 하나 이상의 키워드 조합을 기준으로 콘텐츠 충분성을 판단하십시오. 어떤 단독 키워드나 부분·전체 조합으로도 조건을 만족하는 근거 2~3개를 찾을 수 없거나 근거들이 하나의 주제를 일관되게 뒷받침하지 못할 때만 status를 insufficient_content로 반환하십시오. 일부 선택 키워드의 근거 부족이나 재생성 다양성 부족은 insufficient_content의 사유가 아닙니다. 존재하지 않는 ID를 만들거나 동일 근거를 중복 사용하지 마십시오. JSON 이외의 텍스트는 출력하지 마십시오."""

PII_PATTERN = re.compile(
    r"(?:[^\s@]+@[^\s@]+\.[^\s@]+|01[016789][\s-]?\d{3,4}[\s-]?\d{4})"
)


def _context(db_path: str | None) -> dict[str, list[dict[str, str]]]:
    con = connect(db_path)
    try:
        events = [
            {"id": row[0], "name": row[1], "type": row[2] or "", "date": row[3] or ""}
            for row in con.execute(
                "SELECT event_id, event_name, event_type, event_date "
                "FROM events WHERE event_id <> 'E07' ORDER BY event_date, event_id"
            )
        ]
        contents = [
            {"id": row[0], "title": row[1], "topic": row[2] or "", "audience": row[3] or ""}
            for row in con.execute(
                "SELECT content_id, title, topic, audience FROM contents ORDER BY content_id"
            )
        ]
        return {"events": events, "contents": contents}
    finally:
        con.close()


def _valid_title(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    title = re.sub(r"\s+", " ", value).strip().strip('"')
    if not title or len(title) > MAX_TITLE_LENGTH or "\n" in title:
        return ""
    if title.startswith("```") or title.lower().startswith(("title:", "제목:")):
        return ""
    return title


def _configured_value(name: str) -> str | None:
    prefer_project = (read_env("OPENAI_PREFER_PROJECT_ENV") or "").strip().lower() in {
        "1", "true", "yes"
    }
    return read_env(name, prefer_file=prefer_project)


def _usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    return {
        "inputTokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
        "outputTokens": getattr(usage, "completion_tokens", 0) if usage else 0,
    }


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"LLM response field {field} must be a string list")
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


def _validate_evidence(
    value: Any,
    sources: dict[str, list[dict[str, str]]],
) -> list[dict[str, str]]:
    if not isinstance(value, list) or not 2 <= len(value) <= 3:
        raise ValueError("LLM response must select two or three evidence items")
    valid_ids = {
        "publication": {item["id"] for item in sources["contents"]},
        "event": {item["id"] for item in sources["events"]},
    }
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("LLM evidence items must be objects")
        evidence_type = item.get("type")
        evidence_id = item.get("id")
        reason = item.get("reason")
        if evidence_type not in valid_ids or not isinstance(evidence_id, str):
            raise ValueError("LLM evidence type or id is invalid")
        if evidence_id not in valid_ids[evidence_type]:
            raise ValueError("LLM evidence id does not exist in supplied metadata")
        key = (evidence_type, evidence_id)
        if key in seen:
            raise ValueError("LLM evidence contains a duplicate item")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("LLM evidence reason is required")
        seen.add(key)
        result.append({"id": evidence_id, "type": evidence_type, "reason": reason.strip()})
    publication_count = sum(item["type"] == "publication" for item in result)
    event_count = sum(item["type"] == "event" for item in result)
    if (
        publication_count < 1
        or event_count > 1
        or (publication_count == 1 and event_count < 1)
    ):
        raise ValueError("LLM evidence does not meet newsletter composition rules")
    return result


def _parse_response(
    raw: str,
    keywords: list[str],
    sources: dict[str, list[dict[str, str]]],
) -> dict[str, Any]:
    try:
        parsed = json.loads(raw or "{}")
        if not isinstance(parsed, dict):
            raise TypeError("LLM response must be a JSON object")
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("LLM response was not a JSON object") from exc

    status = parsed.get("status")
    if status == "insufficient_content":
        return {
            "status": status,
            "title": None,
            "reason": str(parsed.get("reason") or "관련 콘텐츠가 충분하지 않습니다."),
            "usedKeywords": [],
            "editorialAngle": "",
            "interestTypes": [],
            "evidence": [],
        }
    if status != "ready":
        raise ValueError("LLM response status is invalid")

    title = _valid_title(parsed.get("title"))
    if not title:
        raise ValueError("LLM response did not contain a valid single title")
    used_keywords = _string_list(parsed.get("used_keywords"), "used_keywords")
    if not used_keywords or any(item not in keywords for item in used_keywords):
        raise ValueError("LLM response used keywords outside the user input")
    editorial_angle = parsed.get("editorial_angle")
    if not isinstance(editorial_angle, str) or not editorial_angle.strip():
        raise ValueError("LLM response editorial angle is required")
    interest_types = _string_list(parsed.get("interest_types", []), "interest_types")
    if any(item not in CUSTOMER_INTEREST_TYPES for item in interest_types):
        raise ValueError("LLM response interest type is invalid")
    evidence = _validate_evidence(parsed.get("evidence"), sources)
    return {
        "status": status,
        "title": title,
        "reason": str(parsed.get("reason") or "").strip(),
        "usedKeywords": used_keywords,
        "editorialAngle": editorial_angle.strip(),
        "interestTypes": interest_types,
        "evidence": evidence,
    }


def _planning_history(
    value: Any,
    keywords: list[str],
    sources: dict[str, list[dict[str, str]]],
) -> list[dict[str, Any]]:
    """Keep only valid, same-keyword LLM planning history for regeneration."""
    if not isinstance(value, list):
        return []
    valid_ids = {
        "publication": {item["id"] for item in sources["contents"]},
        "event": {item["id"] for item in sources["events"]},
    }
    expected_keywords = set(keywords)
    result: list[dict[str, Any]] = []
    for item in value[-MAX_PLANNING_HISTORY:]:
        if not isinstance(item, dict):
            continue
        selected = item.get("selected_keywords")
        if not isinstance(selected, list) or set(selected) != expected_keywords:
            continue
        title = _valid_title(item.get("title"))
        angle = item.get("editorial_angle")
        used = item.get("used_keywords")
        evidence = item.get("evidence")
        if (
            not title
            or not isinstance(angle, str)
            or not angle.strip()
            or not isinstance(used, list)
            or not set(used).issubset(expected_keywords)
            or not isinstance(evidence, list)
        ):
            continue
        clean_evidence = []
        for evidence_item in evidence:
            if not isinstance(evidence_item, dict):
                continue
            kind = evidence_item.get("type")
            evidence_id = evidence_item.get("id")
            if kind in valid_ids and evidence_id in valid_ids[kind]:
                clean_evidence.append({"id": evidence_id, "type": kind})
        result.append({
            "title": title,
            "selected_keywords": list(selected),
            "used_keywords": [keyword for keyword in used if keyword in expected_keywords],
            "editorial_angle": angle.strip(),
            "interest_types": [
                code for code in item.get("interest_types", [])
                if code in CUSTOMER_INTEREST_TYPES
            ],
            "evidence": clean_evidence,
        })
    return result


def generate_title(
    keywords: list[str],
    db_path: str | None = None,
    client: Any = None,
    model: str | None = None,
    previous_title: str = "",
    regenerate: bool = False,
    previous_plans: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    cleaned = list(
        dict.fromkeys(item.strip() for item in keywords if isinstance(item, str) and item.strip())
    )
    if not 1 <= len(cleaned) <= 5:
        raise ValueError("keywords must contain between 1 and 5 items")
    if any(PII_PATTERN.search(item) for item in cleaned):
        raise ValueError("keywords must not contain personal identifiers")
    if client is None:
        api_key = _configured_value("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        from openai import OpenAI

        base_url = _configured_value("OPENAI_BASE_URL")
        client = OpenAI(api_key=api_key, **({"base_url": base_url} if base_url else {}))
    selected_model = model or _configured_value("OPENAI_MODEL") or DEFAULT_MODEL
    sources = _context(db_path)
    planning_history = _planning_history(previous_plans, cleaned, sources) if regenerate else []
    payload = {
        "keywords": cleaned,
        "previous_title": previous_title.strip() if regenerate else "",
        "previous_plans": planning_history,
        "regenerate": regenerate,
        "customer_interest_types": CUSTOMER_INTEREST_TYPES,
        "source_metadata": sources,
        "response_schema": {
            "status": "ready | insufficient_content",
            "title": "string | null",
            "reason": "short string",
            "used_keywords": ["exactly copied values from keywords"],
            "editorial_angle": "short string",
            "interest_types": ["zero or more Q01-Q08 codes"],
            "evidence": [{
                "id": "existing content or event id",
                "type": "publication | event",
                "reason": "short metadata-grounded reason",
            }],
        },
        "rules": [
            "Return JSON only and follow response_schema exactly.",
            "For ready, select two or three distinct evidence items before writing the title.",
            "Ready evidence must contain at least one publication; one publication requires at least one event.",
            "Use only IDs and facts present in source_metadata.",
            "The evidence set must directly support the core concepts of the actual used_keywords and editorial angle; broad thematic similarity is insufficient.",
            "Do not broaden an unsupported technology, legal issue, industry application, or cost topic into generic AI adoption, education, or organization content.",
            "Never keep a distinctive original keyword in used_keywords after replacing its unsupported legal, technical, industry, or operating-cost meaning with a broader supported topic.",
            "A broad generic keyword may be narrowed to one concrete, directly supported subtopic; source diversity alone is not insufficient content.",
            "used_keywords must contain one or more exact values from keywords, without inventing values.",
            "Selected keywords are planning candidates: a ready result may use any supported non-empty subset, and unsupported selected keywords must be omitted rather than forced into the plan.",
            "Return insufficient_content only when no single selected keyword or supported subset can form a coherent plan with valid evidence.",
            "Customer interest types are optional editorial references, not audience targeting data.",
            "editorial_angle must state a concrete newsletter subject and the reader's work question or decision, not only a broad category name.",
            "The title, editorial_angle, used_keywords, and evidence set must be semantically aligned and promise only content supported by the supplied metadata.",
            "Before ready, separate each used keyword's broad base topic from its distinctive modifier and verify that the distinctive modifier is directly present in the supplied title, topic, audience, event name, or event type metadata.",
            "Do not invent a missing core concept inside evidence.reason to make adjacent metadata appear directly supportive.",
            "For regeneration, prefer a new grounded topic, then a different work question or execution angle, then a natural alternative title for the same grounded topic.",
            "Treat previous_plans as diversity guidance rather than exclusion criteria; limited diversity is never by itself a reason for insufficient_content.",
            "For regeneration, do not repeat previous_title exactly.",
            "For insufficient_content, use null title and empty used_keywords, interest_types, and evidence.",
            "Do not expose internal IDs in the title.",
            f"Keep a ready title between 10 and {MAX_TITLE_LENGTH} characters.",
        ],
    }
    messages = [
        {"role": "system", "content": TITLE_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    responses = []
    result: dict[str, Any]
    for attempt in range(2):
        response = client.chat.completions.create(
            model=selected_model,
            temperature=0.55 if regenerate else 0.4,
            response_format={"type": "json_object"},
            messages=messages,
        )
        responses.append(response)
        raw = response.choices[0].message.content if response.choices else ""
        result = _parse_response(raw, cleaned, sources)
        repeated = (
            regenerate
            and result["status"] == "ready"
            and result["title"] == previous_title.strip()
        )
        if not repeated:
            break
        if attempt == 0:
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": (
                        "이 응답은 previous_title과 완전히 같습니다. 근거를 유지하되 "
                        "활용 키워드 조합, 핵심 주제, 업무 상황, 편집 관점 또는 근거 조합 중 "
                        "하나 이상을 실질적으로 바꾼 다른 제목을 반환하십시오."
                    ),
                },
            ]
    else:  # pragma: no cover - the loop always breaks or completes with a parsed result
        raise ValueError("LLM title generation did not complete")
    if regenerate and result["status"] == "ready" and result["title"] == previous_title.strip():
        raise ValueError("LLM regeneration repeated the previous title")
    usage_data = {"inputTokens": 0, "outputTokens": 0}
    for item in responses:
        item_usage = _usage(item)
        usage_data["inputTokens"] += item_usage["inputTokens"]
        usage_data["outputTokens"] += item_usage["outputTokens"]
    return {
        **result,
        "model": selected_model,
        "contentCount": len(sources["contents"]),
        "eventCount": len(sources["events"]),
        "attemptCount": len(responses),
        "usage": usage_data,
    }
