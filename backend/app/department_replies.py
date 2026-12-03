"""부서 회신 모아보기 화면 API (/requests/department-replies). 표: department_requests, inquiries (backend/db/schema.sql).

문의 하나 = 카드 하나. 부서 확인 요청이 하나라도 있는 문의(맞춤 메일 case_id 요청 포함)를 묶는다.
카드 상태·버튼·기한 지남·끝난 표시는 backend/inquiry/department_requests.py 규칙으로 계산하고,
요청 모양은 부서별 요청함과 같다 (backend/app/department_requests.py _out).
[답변에 반영]·[답변 완료]는 backend/app/inquiries.py 의 /inquiries/{id}/reflect · /close-direct 를 쓴다.
맞춤 메일 건: 고객 요약 = personal_mail.request_subjects, 모든 활성 요청이 회신 완료면 [확인 완료]
(POST /department-replies/{case_id}/confirm → closure_kind 'confirmed', 처리 방식·결과 상관없이).
숫자 박스·필터·검색은 화면에서 계산한다 (GET /department-replies 가 전체를 줌).
카드 순서는 rules.case_sort_key (반영 필요 → 회신 대기 → 완료, 묶음 안 규칙은 그 함수 주석).
"""
from fastapi import APIRouter, HTTPException

from backend.app.department_requests import SUBJECT_FIELDS, _out
from backend.app.inquiries import _close_requests, _load, _now, _open
from backend.app.personal_mail import request_subjects, sync_personal_requests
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
    personal = request_subjects(con, [cid for cid, rows in groups.items() if not rows[0]["inquiry_id"]])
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
        elif cid in personal:
            card["subject"] = personal[cid]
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
        sync_personal_requests(con)
        t, cases = _cases(con)
        return {"today": t.isoformat(), "cases": cases}
    finally:
        con.close()


@router.get("/department-replies/{case_id}")
def get_case(case_id: str):
    """카드 하나 (버튼 처리 뒤 그 카드만 다시 받을 때)."""
    con = _open()
    try:
        sync_personal_requests(con)
        _, cases = _cases(con, case_id)
        if not cases:
            raise HTTPException(404, f"부서 확인 요청이 있는 문의를 찾을 수 없습니다: {case_id}")
        return cases[0]
    finally:
        con.close()


@router.post("/department-replies/{case_id}/confirm")
def confirm_case(case_id: str):
    """[확인 완료] 맞춤 메일 건: 활성 요청이 모두 회신 완료면 처리 방식·결과와 상관없이 끝냄 (closure_kind 'confirmed')."""
    con = _open()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            rows = con.execute("SELECT * FROM department_requests WHERE case_id = ? AND inquiry_id IS NULL"
                               " ORDER BY requested_at, request_id", [case_id]).fetchall()
            if not rows or rows[0]["origin"] != "맞춤 메일":
                raise HTTPException(404, f"맞춤 메일 부서 요청을 찾을 수 없습니다: {case_id}")
            if rules.closure_of(rows):
                raise HTTPException(409, "이미 확인 완료한 건이에요.")
            if not rules.all_replied(rows):
                raise HTTPException(409, "모든 부서가 회신한 뒤에 확인 완료할 수 있어요.")
            _close_requests(con, rows, "confirmed", _now())
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        return _cases(con, case_id)[1][0]
    finally:
        con.close()
