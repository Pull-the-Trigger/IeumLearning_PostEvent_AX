"""부서별 요청함 화면 API (/requests/collaboration). 표: department_requests (backend/db/schema.sql).

요청은 문의 답변의 [부서 확인 요청](backend/app/inquiries.py)과 맞춤 메일 발송(담당자 연결 + 요청함에 보내기,
backend/app/personal_mail.py)으로 만들어진다. 여기서는 열람·회신·이관만 (맞춤 메일 건도 같음).
맞춤 메일 건의 고객 요약은 personal_mail.request_subjects (문의 원문 자리 = 보낸 맞춤 메일).
응답 필드는 화면 타입(frontend/lib/inquiry-data.ts DepartmentRequest)과 같은 camelCase + 문의 요약(subject).
탭 숫자·숫자 박스·필터·검색은 화면에서 계산한다 (GET /department-requests 가 전체를 줌).
규칙(연락 결과·기한 지남·회신한 사람)은 backend/inquiry/department_requests.py.

상태 흐름 (DESIGN_RULES.md 용어표)
  checking 확인중 --[회신 보내기]--> replied 회신 완료 (마케팅 팀에 회신 / 고객에게 직접 연락)
  checking --[다른 부서로 이관]--> transferred 이관됨 + 받은 부서에 새 요청(확인중, N)
  회신으로 그 문의의 활성 요청이 전부 회신 완료(rules.ready_for_review, 처리 방식 상관없음)가 되면
  문의를 부서 확인중 → 검토 대기로 바꿈 (초안은 그대로, [답변에 반영]·[답변 완료]는 사람이 누름)
"""
import sqlite3
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.inquiries import _load, _next_id, _now, _open, _request_out
from backend.app.personal_mail import request_subjects, sync_personal_requests
from backend.config import org
from backend.db.conn import today
from backend.inquiry import department_requests as rules

router = APIRouter()

# 요청함 상세의 고객 근거(CustomerEvidence)·문의 원문에 쓰는 문의 필드 (맞춤 메일 건은 request_subjects 가 같은 모양 + contactLog·bodyLabel·sentAt)
SUBJECT_FIELDS = ("id", "name", "title", "company", "email", "consent", "eventId", "eventName", "preQuestion",
                  "surveyAnswer", "channel", "sentContacts", "body", "interimSentAt")


class ReplyBody(BaseModel):
    mode: Literal["marketing", "direct"]
    text: str = Field(default="", max_length=20000)
    contactedAt: str = ""
    result: str = ""
    salesLead: bool = False
    memo: str = Field(default="", max_length=2000)


class TransferBody(BaseModel):
    to: str
    reason: str = Field(default="", max_length=2000)


def _out(row, t, subjects=None):
    out = {**_request_out(row), "overdue": rules.overdue(row, t)}
    if subjects is not None and subjects.get(out["caseId"]):
        out["subject"] = subjects[out["caseId"]]
    return out


def _row(con, request_id):
    row = con.execute("SELECT * FROM department_requests WHERE request_id = ?", [request_id]).fetchone()
    if not row:
        raise HTTPException(404, f"요청을 찾을 수 없습니다: {request_id}")
    return row


def _write(fn):
    """BEGIN IMMEDIATE 안에서 fn(con) → 바뀐 요청 ID 목록, 그 요청들을 돌려줌."""
    con = _open()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            ids = fn(con)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        t = today()
        return [_out(_row(con, i), t) for i in ids]
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"DB에 저장하지 못했습니다 ({e}).")
    finally:
        con.close()


def _checking(row, action):
    if row["status"] != "checking":
        raise HTTPException(409, f"확인중인 요청만 {action} 수 있어요.")


def _auto_review(con, inquiry_id, at):
    """모든 부서 회신(처리 방식 상관없음) → 문의 부서 확인중 → 검토 대기 (맞춤 메일 case_id 요청은 문의가 없어서 안 함)."""
    if not inquiry_id:
        return
    rows = con.execute("SELECT * FROM department_requests WHERE inquiry_id = ?", [inquiry_id]).fetchall()
    if rules.ready_for_review(rows):
        con.execute("UPDATE inquiries SET status = 'review', updated_at = ? WHERE inquiry_id = ? AND status = 'department'",
                    [at, inquiry_id])


@router.get("/department-requests")
def list_requests():
    """요청 전체 (부서 상관없이) + 문의 요약 + 기준일."""
    con = _open()
    try:
        sync_personal_requests(con)
        t = today()
        subjects = {i["id"]: {k: i[k] for k in SUBJECT_FIELDS if k in i} for i in _load(con)}
        rows = con.execute("SELECT * FROM department_requests ORDER BY requested_at, request_id").fetchall()
        subjects.update(request_subjects(con, [r["case_id"] for r in rows if not r["inquiry_id"]]))
        return {"today": t.isoformat(), "requests": [_out(r, t, subjects) for r in rows]}
    finally:
        con.close()


@router.post("/department-requests/{request_id}/open")
def open_request(request_id: str):
    """요청을 열면 읽음 (빨간 N 사라짐)."""
    def fn(con):
        _row(con, request_id)
        con.execute("UPDATE department_requests SET unread = 0, updated_at = ? WHERE request_id = ? AND unread = 1",
                    [_now(), request_id])
        return [request_id]
    return _write(fn)[0]


@router.post("/department-requests/{request_id}/reply")
def reply_request(request_id: str, body: ReplyBody):
    """[회신 보내기] 확인중 → 회신 완료. 마케팅 팀에 회신(회신 내용) 또는 고객에게 직접 연락(연락한 날·결과)."""
    errors = []
    if body.mode == "marketing":
        if not body.text.strip():
            errors.append("회신 내용을 적어 주세요.")
    else:
        try:
            if date.fromisoformat(body.contactedAt) > today():
                errors.append("연락한 날은 기준일 이전으로 골라 주세요.")
        except ValueError:
            errors.append("연락한 날을 골라 주세요 (YYYY-MM-DD).")
        if body.result not in rules.CONTACT_RESULTS:
            errors.append(f"결과는 {' / '.join(rules.CONTACT_RESULTS)} 중 하나예요.")
    if errors:
        raise HTTPException(400, " / ".join(errors))

    def fn(con):
        row = _row(con, request_id)
        _checking(row, "회신할")
        at = _now()
        marketing = body.mode == "marketing"
        con.execute(
            """UPDATE department_requests SET status = 'replied', unread = 0, reply_mode = ?, reply_text = ?, contacted_at = ?,
                   contact_result = ?, sales_lead = ?, contact_memo = ?, replied_at = ?, replied_by = ?, updated_at = ?
               WHERE request_id = ?""",
            [body.mode, body.text.strip() if marketing else None, None if marketing else body.contactedAt,
             None if marketing else body.result, None if marketing else int(body.salesLead),
             None if marketing else body.memo.strip(), at, rules.replier_name(row["department"]), at, request_id])
        _auto_review(con, row["inquiry_id"], at)
        return [request_id]
    return _write(fn)[0]


@router.post("/department-requests/{request_id}/transfer")
def transfer_request(request_id: str, body: TransferBody):
    """[다른 부서로 이관] 확인중만. 원래 요청은 이관됨, 받은 부서에 같은 요청 사항·기한으로 새 요청(확인중, N)."""
    reason = body.reason.strip()

    def fn(con):
        row = _row(con, request_id)
        _checking(row, "이관할")
        errors = []
        if body.to not in org.department_names():
            errors.append(f"없는 부서예요: {body.to}")
        elif body.to == row["department"]:
            errors.append("지금 부서가 아닌 다른 부서를 골라 주세요.")
        if not reason:
            errors.append("이관 사유를 적어 주세요.")
        if errors:
            raise HTTPException(400, " / ".join(errors))
        at = _now()
        con.execute("UPDATE department_requests SET status = 'transferred', unread = 0, transferred_to = ?, transfer_reason = ?,"
                    " updated_at = ? WHERE request_id = ?", [body.to, reason, at, request_id])
        new_id = _next_id(con, "department_requests", "request_id", "Q")
        con.execute(
            """INSERT INTO department_requests (request_id, inquiry_id, case_id, origin, requester, department, ask, due_date,
                   requested_at, status, unread, transferred_from, transfer_reason, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'checking', 1, ?, ?, ?, ?)""",
            [new_id, row["inquiry_id"], row["case_id"], row["origin"], row["requester"], body.to, row["ask"], row["due_date"],
             at, row["department"], reason, at, at])
        return [request_id, new_id]
    return {"requests": _write(fn)}
