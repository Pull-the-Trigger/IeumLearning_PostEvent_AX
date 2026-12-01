"""부서 확인 요청 규칙: 회신 결과·기한 지남·답변에 반영/답변 완료 판단·정식 답변 초안. DB 는 모름 (행은 sqlite3.Row 또는 dict).

화면 규칙과 같게 맞춤 (frontend/lib/inquiry-data.ts activeRequests · needsMailAnswer · caseStatus · finalDraft · directNote).
API: backend/app/department_requests.py (부서별 요청함), backend/app/department_replies.py (부서 회신 모아보기),
     backend/app/inquiries.py (답변에 반영·답변 완료).
"""
from datetime import date

# 고객에게 직접 연락한 결과. 화면 용어 그대로 저장한다 (코드값 매핑 없음, frontend DIRECT_RESULTS)
CONTACT_RESULTS = ("안내 완료", "추가 진행 예정", "연락 안 닿음")
NO_CONTACT = "연락 안 닿음"
NO_CONTACT_LINE = "담당자가 연락드렸으나 닿지 않아 메일로 안내드립니다."


def replier_name(department: str) -> str:
    """회신한 사람 (department_requests.replied_by).
    로그인을 붙이기 전까지는 "선택한 부서 탭 = 내 부서"라서 사람 이름을 모름 → '<부서> 담당자'로 기록.
    로그인을 붙이면 여기서 로그인 사용자 이름을 돌려주도록 바꾼다."""
    return f"{department} 담당자"


def active(rows):
    """이관되지 않은(지금 살아 있는) 요청."""
    return [r for r in rows if r["status"] != "transferred"]


def all_replied(rows) -> bool:
    """활성 요청이 있고 전부 회신 완료."""
    live = active(rows)
    return bool(live) and all(r["status"] == "replied" for r in live)


def needs_mail_answer(rows) -> bool:
    """마케팅 팀에 회신 또는 연락 안 닿음이 하나라도 있으면 메일로 답변해야 함 → [답변에 반영]. 아니면 [답변 완료]."""
    return any(r["reply_mode"] == "marketing" or (r["reply_mode"] == "direct" and r["contact_result"] == NO_CONTACT)
               for r in active(rows))


def ready_for_review(rows) -> bool:
    """모든 부서가 회신했고 아직 끝내지 않음 → 문의를 검토 대기로 (회신 보낼 때 자동, 처리 방식 상관없음. frontend readyForReview).
    메일 답변 필요(needs_mail_answer)면 안내 띠 + [답변에 반영], 모두 직접 연락이면 안내 띠 + [답변 완료]."""
    return all_replied(rows) and not closure_of(rows)


def overdue(row, today: date) -> bool:
    """확인중인데 회신 기한일이 기준일보다 앞."""
    return row["status"] == "checking" and row["due_date"] < today.isoformat()


def closure_of(rows):
    """끝낸 방식: 활성 요청이 있고 전부 closure_kind 가 있으면 {kind, at(YYYY-MM-DD)}. 아니면 None.
    kind: reflected 답변에 반영 / direct 답변 완료 / confirmed 확인 완료(맞춤 메일 건).
    끝낸 뒤 부서 확인 요청을 다시 보내면 새 요청엔 closure 가 없어서 None 이 됨 (화면 예시 동작과 같음)."""
    live = active(rows)
    if not live or any(not r["closure_kind"] for r in live):
        return None
    last = max(live, key=lambda r: r["closed_at"] or "")
    return {"kind": last["closure_kind"], "at": (last["closed_at"] or "")[:10]}


def _md(value: str) -> str:
    return f"{value[5:7]}.{value[8:10]}" if value else "—"


def direct_summary(row) -> str:
    """직접 연락 결과 한 줄: '추가 진행 예정 · 영업 문의 집계 · 메모'."""
    return " · ".join(p for p in [row["contact_result"] or "", "영업 문의 집계" if row["sales_lead"] else "",
                                  (row["contact_memo"] or "").strip()] if p)


def direct_note(row) -> str:
    """답변 초안 아래 참고 줄 (frontend directNote)."""
    return f"{row['department']} · {_md(row['contacted_at'] or '')} 고객에게 직접 연락 · {direct_summary(row)}"


def final_draft(name: str, title: str, rows, signature: str) -> str:
    """[답변에 반영] 정식 답변 초안 (frontend finalDraft).
    연락 안 닿음이 있으면 첫 문단에 메일로 안내한다는 말 + 그 부서 메모, 그 뒤 마케팅 팀에 회신한 내용."""
    live = active(rows)
    memos = [(r["contact_memo"] or "").strip() for r in live if r["reply_mode"] == "direct" and r["contact_result"] == NO_CONTACT]
    blocks = ["\n".join([NO_CONTACT_LINE, *[m for m in memos if m]])] if memos else []
    blocks += [(r["reply_text"] or "").strip() for r in live if r["reply_mode"] == "marketing"]
    honorific = f"{name}{f' {title}' if title else ''}님"
    return f"{honorific}, 문의 주셔서 감사합니다.\n\n" + "\n\n".join(blocks) + f"\n\n더 궁금하신 점이 있으면 편하게 회신 주세요.\n\n{signature}"


def case_status(rows) -> str:
    """부서 회신 모아보기 카드 상태 (frontend caseStatus): done 완료(끝냄) / reflect 반영 필요(모두 회신) / waiting 회신 대기."""
    if closure_of(rows):
        return "done"
    return "reflect" if all_replied(rows) else "waiting"


def case_action(rows):
    """반영 필요 카드의 버튼: 'reflect' [답변에 반영] / 'close' [답변 완료] / 'confirm' [확인 완료](맞춤 메일 건, 처리 방식 상관없이).
    반영 필요가 아니면 None."""
    if case_status(rows) != "reflect":
        return None
    if rows[0]["origin"] == "맞춤 메일":
        return "confirm"
    return "reflect" if needs_mail_answer(rows) else "close"


def case_overdue(rows, today: date) -> bool:
    """끝내지 않은 카드에서 살아 있는 요청 중 하나라도 기한 지남."""
    return case_status(rows) != "done" and any(overdue(r, today) for r in active(rows))


# 모아보기 카드 정렬 (frontend/lib/department-replies-api.ts compareReplyCases 와 같은 규칙. 화면 필터는 이 순서에서 거르기만 함)
#   1) 상태 묶음: 반영 필요(reflect) → 회신 대기(waiting) → 완료(done)
#   2) 묶음 안
#      반영 필요: 마지막 회신일(활성 요청 repliedAt 최댓값) 최신순
#      회신 대기: 기한 지남 먼저 → 확인중 요청 중 가장 이른 회신 기한 순 → 마지막 요청일 최신순
#      완료: 끝낸 날(closure.at) 최신순
#   3) 그래도 같으면 마지막 요청일 최신순, 그다음 카드 ID 순
CASE_GROUP = {"reflect": 0, "waiting": 1, "done": 2}


def _desc(value: str) -> str:
    """문자열(YYYY-MM-DD 등)을 거꾸로 정렬되게 바꿈 (큰 값 먼저)."""
    return "".join(chr(0x10FFFF - ord(c)) for c in value) + chr(0x10FFFF)


def case_sort_key(card) -> tuple:
    """모아보기 카드(backend/app/department_replies.py _cases 의 dict: status, overdue, requests, closure, lastSentAt, id) 정렬 키."""
    live = [r for r in card["requests"] if r["status"] != "transferred"]
    if card["status"] == "reflect":
        key = (_desc(max((r.get("repliedAt") or "" for r in live), default="")),)
    elif card["status"] == "waiting":
        due = min((r["dueDate"] for r in live if r["status"] == "checking"), default="")
        key = (0 if card["overdue"] else 1, due)
    else:
        key = (_desc((card.get("closure") or {}).get("at") or ""),)
    return (CASE_GROUP[card["status"]], key, _desc(card["lastSentAt"]), card["id"])
