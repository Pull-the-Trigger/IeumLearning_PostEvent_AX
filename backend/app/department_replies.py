"""부서 회신 모아보기 화면 API (/requests/department-replies). 표: department_requests, inquiries (backend/db/schema.sql).

문의 하나 = 카드 하나. 부서 확인 요청이 하나라도 있는 문의(맞춤 메일 case_id 요청 포함)를 묶는다.
카드 상태·버튼·기한 지남·끝난 표시는 backend/inquiry/department_requests.py 규칙으로 계산하고,
요청 모양은 부서별 요청함과 같다 (backend/app/department_requests.py _out).
[답변에 반영]·[답변 완료]는 backend/app/inquiries.py 의 /inquiries/{id}/reflect · /close-direct 를 쓴다.
숫자 박스·필터·검색은 화면에서 계산한다 (GET /department-replies 가 전체를 줌).
카드 순서는 rules.case_sort_key (반영 필요 → 회신 대기 → 완료, 묶음 안 규칙은 그 함수 주석).
"""
from fastapi import APIRouter, HTTPException

from backend.app.department_requests import SUBJECT_FIELDS, _out
from backend.app.inquiries import _load, _open
from backend.db.conn import today
from backend.inquiry import department_requests as rules

router = APIRouter()


def _subject(inquiry):
    """고객 요약 + 문의 원문 + 접수일 (카드 머리·펼친 본문)."""
    return {**{k: inquiry[k] for k in SUBJECT_FIELDS if k in inquiry}, "receivedAt": inquiry["receivedAt"]}


def _cases(con, case_id=None):
    t = today()
    cond, args = ("COALESCE(inquiry_id, case_id) = ?", [case_id]) if case_id else ("1 = 1", [])
    groups = {}
    for r in con.execute(f"SELECT * FROM department_requests WHERE {cond} ORDER BY requested_at, request_id", args):
        groups.setdefault(r["inquiry_id"] or r["case_id"], []).append(r)
    inquiries = {i["id"]: i for i in _load(con, case_id)}
    cases = []
    for cid, rows in groups.items():
        inquiry = inquiries.get(cid) if rows[0]["inquiry_id"] else None
        sent = [r["requested_at"][:10] for r in rows]
        card = {
            "id": cid, "origin": rows[0]["origin"], "isInquiry": inquiry is not None,
            "requests": [_out(r, t) for r in rows],
            "status": rules.case_status(rows), "action": rules.case_action(rows), "overdue": rules.case_overdue(rows, t),
            "firstSentAt": min(sent), "lastSentAt": max(sent),
        }
        if inquiry:
            card["subject"] = _subject(inquiry)
        closure = rules.closure_of(rows)
        if closure:
            card["closure"] = closure
        cases.append(card)
    cases.sort(key=rules.case_sort_key)
    return t, cases


@router.get("/department-replies")
def list_cases():
    """카드 전체 (rules.case_sort_key 순서) + 기준일."""
    con = _open()
    try:
        t, cases = _cases(con)
        return {"today": t.isoformat(), "cases": cases}
    finally:
        con.close()


@router.get("/department-replies/{case_id}")
def get_case(case_id: str):
    """카드 하나 (버튼 처리 뒤 그 카드만 다시 받을 때)."""
    con = _open()
    try:
        _, cases = _cases(con, case_id)
        if not cases:
            raise HTTPException(404, f"부서 확인 요청이 있는 문의를 찾을 수 없습니다: {case_id}")
        return cases[0]
    finally:
        con.close()
