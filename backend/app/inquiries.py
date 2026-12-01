"""문의 답변 화면 API (/requests/replies). 표: inquiries, inquiry_messages, department_requests (backend/db/schema.sql).

응답 필드는 화면 타입(frontend/lib/inquiry-data.ts Inquiry·DepartmentRequest)과 같은 camelCase.
목록 필터·검색은 화면에서 한다 (GET /inquiries 가 전체를 줌).
실제 메일은 보내지 않는다: 승인 후 발송·중간 답변은 '보냄' 기록 + 주고받은 내용 추가만 (발송 시뮬레이션).
첨부는 파일 이름·크기만 저장한다 (실제 업로드 없음).
기준일·시각은 backend.db.conn.today()/now(), 기한 규칙은 backend/config/org.json deadline.
들여오기: python -m backend.inquiry.import_replies (docs/reply-classifier.md)

상태 흐름 (DESIGN_RULES.md 용어표)
  answer_pending 답변 대기 --[검토 요청]--> review 검토 대기 --[승인 후 발송]--> answered 답변 완료
  review --[수정 요청]--> answer_pending (+ 메모)
  answer_pending·review --[부서 확인 요청]--> department 부서 확인중 (--[중간 답변 보내기] 한 번만)
  answer_pending·review --[답변 불필요]--> no_reply
  department --(모든 부서 회신 + 메일 답변 필요, 요청함 회신 때 자동)--> review (초안 그대로)
      answer_pending·review --[답변에 반영]--> 상태 그대로, 정식 답변 초안으로 채움 (답변 대기면 다시 검토 요청)
  department --(모든 부서가 직접 연락: 안내 완료·추가 진행 예정)--> [답변 완료] answered (메일 안 보냄)
"""
import json
import re
import sqlite3
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.users import current_user_name
from backend.config import org
from backend.db.conn import connect, now, today
from backend.inquiry import department_requests as dept_rules
from backend.inquiry import rules

router = APIRouter()

KIND_LABEL = {"thanks_mail": "보낸 메일", "custom_mail": "보낸 메일", "newsletter": "보낸 메일",
              "inquiry": "문의", "interim": "중간 답변", "answer": "답변"}
SENT_LABEL = {"thanks_mail": "감사 메일", "custom_mail": "맞춤 메일", "newsletter": "뉴스레터"}
EDITABLE = ("answer_pending", "review")
REGISTERED_TODO = ["직접 등록한 문의 — 담당자 확인 후 답변"]


# ---------------------------------------------------------------------------
# 요청 본문
# ---------------------------------------------------------------------------

class AttachmentIn(BaseModel):
    id: str = Field(max_length=200)
    name: str = Field(min_length=1, max_length=300)
    size: int | None = Field(default=None, ge=0)


class DraftBody(BaseModel):
    draft: str = Field(max_length=20000)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=20)


class RevisionBody(DraftBody):
    note: str = Field(min_length=1, max_length=500)


class InterimBody(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=20)


class RequestItem(BaseModel):
    department: str
    ask: str = Field(min_length=1, max_length=2000)


class DepartmentRequestBody(BaseModel):
    items: list[RequestItem] = Field(min_length=1, max_length=10)
    dueDate: str


class RegisterBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    company: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=100)
    email: str = Field(default="", max_length=200)
    channel: str
    category: str
    receivedAt: str
    body: str = Field(min_length=1, max_length=20000)
    eventId: str | None = None


# ---------------------------------------------------------------------------
# DB
# ---------------------------------------------------------------------------

def _open():
    con = connect()
    con.isolation_level = None
    try:
        con.execute("SELECT 1 FROM inquiries LIMIT 1")
        con.execute("SELECT 1 FROM department_requests LIMIT 1")
    except sqlite3.OperationalError as e:
        con.close()
        raise HTTPException(503, f"문의 표를 읽지 못했습니다 ({e}). 서버를 다시 시작하거나 python backend/db/load.py 를 먼저 실행해 주세요.")
    return con


def _now():
    return now().strftime("%Y-%m-%d %H:%M:%S")


def _write(inquiry_id, fn):
    """BEGIN IMMEDIATE 안에서 fn(con, row) 실행 후 바뀐 문의를 돌려줌."""
    con = _open()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            row = _row(con, inquiry_id)
            fn(con, row)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        return _detail(con, inquiry_id)
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"DB에 저장하지 못했습니다 ({e}).")
    finally:
        con.close()


def _row(con, inquiry_id):
    row = con.execute("SELECT * FROM inquiries WHERE inquiry_id = ?", [inquiry_id]).fetchone()
    if not row:
        raise HTTPException(404, f"문의를 찾을 수 없습니다: {inquiry_id}")
    return row


def _guard(row, allowed, message):
    if row["status"] not in allowed:
        raise HTTPException(409, message)


def _loads(value):
    try:
        return json.loads(value) if value else []
    except ValueError:
        return []


def _attachments(items):
    return json.dumps([a.model_dump(exclude_none=True) for a in items], ensure_ascii=False)


def _next_id(con, table, column, prefix):
    rows = con.execute(f"SELECT {column} FROM {table} WHERE {column} LIKE ?", [f"{prefix}%"]).fetchall()
    nums = [int(m.group(1)) for (v,) in rows if (m := re.fullmatch(rf"{prefix}(\d+)", v or ""))]
    return f"{prefix}{(max(nums) if nums else 0) + 1:03d}"


def _add_message(con, inquiry_id, direction, kind, subject, body, attachments="[]"):
    at = _now()
    con.execute("INSERT INTO inquiry_messages (inquiry_id, direction, kind, subject, body, sent_at, attachments, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [inquiry_id, direction, kind, subject, body, at[:16], attachments, at])
    return at


def _signature():
    name = current_user_name()
    return f"이음러닝 {name} 드림" if name else "이음러닝 드림"


def _honorific(name, title):
    return f"{name}{f' {title}' if title else ''}님"


# ---------------------------------------------------------------------------
# 응답 모양
# ---------------------------------------------------------------------------

def _drop_none(d):
    return {k: v for k, v in d.items() if v is not None}


def _request_out(r):
    reply = None
    if r["reply_mode"] == "marketing":
        reply = {"mode": "marketing", "text": r["reply_text"] or ""}
    elif r["reply_mode"] == "direct":
        reply = {"mode": "direct", "contactedAt": r["contacted_at"] or "", "result": r["contact_result"] or "",
                 "salesLead": bool(r["sales_lead"]), "memo": r["contact_memo"] or ""}
    return _drop_none({
        "id": r["request_id"], "caseId": r["inquiry_id"] or r["case_id"], "origin": r["origin"], "requester": r["requester"],
        "department": r["department"], "ask": r["ask"], "dueDate": r["due_date"], "sentAt": r["requested_at"][:10],
        "status": r["status"], "unread": bool(r["unread"]), "reply": reply,
        "repliedAt": r["replied_at"][:10] if r["replied_at"] else None,
        "repliedBy": r["replied_by"],
        "transferredTo": r["transferred_to"], "transferredFrom": r["transferred_from"], "transferReason": r["transfer_reason"],
    })


def _context(con):
    """참석·설문·동의·행사 이름 (문의 근거 표). {(event_id, email): ...}"""
    t = today().isoformat()
    events = {r["event_id"]: r["event_name"] for r in con.execute("SELECT event_id, event_name FROM events")}
    pre = {(r["event_id"], r["email"]): r["pre_question"]
           for r in con.execute("SELECT event_id, email, pre_question FROM participation WHERE pre_question IS NOT NULL AND pre_question != ''")}
    consent = {r["email"]: r["consent"] for r in con.execute("SELECT email, consent FROM customers")}
    survey = {}
    for r in con.execute("SELECT event_id, email, q1_satisfaction, q4_helpful_content, q5_wanted_topic FROM surveys"
                         " WHERE email IS NOT NULL AND (response_date IS NULL OR response_date <= ?)", [t]):
        parts = [f"만족도 {r['q1_satisfaction']}/5" if r["q1_satisfaction"] is not None else "",
                 f"도움 된 내용: {r['q4_helpful_content']}" if r["q4_helpful_content"] else "",
                 f"듣고 싶은 주제: {r['q5_wanted_topic']}" if r["q5_wanted_topic"] else ""]
        survey[(r["event_id"], (r["email"] or "").lower())] = " · ".join(p for p in parts if p)
    return {"events": events, "pre": pre, "consent": consent, "survey": survey}


def _inquiry_out(row, messages, requests, ctx, t, dl):
    key = (row["event_id"], row["email"])
    received = row["received_at"]
    msgs = [_drop_none({
        "id": f"{row['inquiry_id']}-m{m['message_id']}", "at": m["sent_at"],
        "direction": "inbound" if m["direction"] == "in" else "outbound", "kind": KIND_LABEL[m["kind"]],
        "subject": m["subject"] or None, "body": m["body"], "attachments": _loads(m["attachments"]) or None,
    }) for m in messages]
    sent = []
    for m in messages:
        label = SENT_LABEL.get(m["kind"])
        if label and m["sent_at"] <= received and label not in sent:
            sent.append(label)
    consent = ctx["consent"].get(row["email"])
    closure = dept_rules.closure_of(requests)
    notes = [dept_rules.direct_note(r) for r in dept_rules.active(requests) if r["reply_mode"] == "direct"] \
        if closure and closure["kind"] == "reflected" else []
    return _drop_none({
        "id": row["inquiry_id"], "name": row["name"] or "", "title": row["title"] or "", "company": row["company"] or "",
        "email": row["email"], "consent": None if consent is None else consent == "Y",
        "eventId": row["event_id"], "eventName": ctx["events"].get(row["event_id"]),
        "preQuestion": ctx["pre"].get(key) or None, "surveyAnswer": ctx["survey"].get(key) or None,
        "channel": row["channel"], "sentContacts": sent, "body": row["body"],
        "category": row["category"], "receivedAt": received[:10], "receivedAtTime": received[:16],
        "subject": row["subject"] or "", "status": row["status"], "messages": msgs,
        "aiTodo": _loads(row["ai_todo"]), "aiReasons": _loads(row["ai_reasons"]), "checks": _loads(row["ai_checks"]),
        "classifiedBy": row["classified_by"], "confidence": row["confidence"],
        "recommendedDepartment": row["recommended_department"] or org.default_department(),
        "draft": row["draft_body"] or "", "draftAttachments": _loads(row["draft_attachments"]),
        "revisionNote": {"note": row["revision_note"], "at": (row["revision_at"] or "")[:10]} if row["revision_note"] else None,
        "interimSentAt": row["interim_sent_at"][:10] if row["interim_sent_at"] else None,
        "answeredAt": row["answered_at"], "answeredBy": row["answered_by"],
        "deadline": rules.deadline_of(date.fromisoformat(received[:10]), t, row["status"], dl),
        "requests": [_request_out(r) for r in requests],
        "closure": closure,
        "directNotes": notes or None,
    })


def _load(con, inquiry_id=None):
    t, dl, ctx = today(), rules.deadline_rules(), _context(con)
    cond, args = ("inquiry_id = ?", [inquiry_id]) if inquiry_id else ("1 = 1", [])
    rows = con.execute(f"SELECT * FROM inquiries WHERE {cond} ORDER BY received_at DESC", args).fetchall()
    msgs, reqs = {}, {}
    for m in con.execute(f"SELECT * FROM inquiry_messages WHERE {cond} ORDER BY sent_at, message_id", args):
        msgs.setdefault(m["inquiry_id"], []).append(m)
    for r in con.execute(f"SELECT * FROM department_requests WHERE inquiry_id IS NOT NULL AND {cond}"
                         " ORDER BY requested_at, request_id", args):
        reqs.setdefault(r["inquiry_id"], []).append(r)
    return [_inquiry_out(r, msgs.get(r["inquiry_id"], []), reqs.get(r["inquiry_id"], []), ctx, t, dl) for r in rows]


def _detail(con, inquiry_id):
    found = _load(con, inquiry_id)
    if not found:
        raise HTTPException(404, f"문의를 찾을 수 없습니다: {inquiry_id}")
    return found[0]


def _meta():
    dl = rules.deadline_rules()
    return {"today": today().isoformat(), "deadline": {"lateBusinessDays": dl["late"], "overdueBusinessDays": dl["overdue"]},
            "holidays": dl["holidays"], "signature": _signature(), "requester": f"마케팅 · {current_user_name()}".rstrip(" ·")}


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------

@router.get("/inquiries")
def list_inquiries():
    """문의 전체 (주고받은 내용·요청 현황 포함) + 기준일·기한 규칙·서명."""
    con = _open()
    try:
        return {**_meta(), "inquiries": _load(con)}
    finally:
        con.close()


@router.get("/inquiries/attendees")
def attendees():
    """문의 등록의 기존 참석자 검색 재료: 사람 + 행사 한 줄씩 (participation, 기준일까지 열린 행사, 테스트 행 제외)."""
    con = _open()
    try:
        rows = con.execute(
            """SELECT p.name, p.title, p.company, p.email, COALESCE(c.consent, p.consent) AS consent,
                      p.event_id, e.event_name, p.pre_question
               FROM participation p JOIN events e ON e.event_id = p.event_id
               LEFT JOIN customers c ON c.email = p.email
               WHERE COALESCE(p.is_test, 0) = 0 AND e.event_date <= ?
               ORDER BY e.event_date DESC, p.name""", [today().isoformat()]).fetchall()
        return {"attendees": [_drop_none({
            "name": r["name"], "title": r["title"] or "", "company": r["company"] or "", "email": r["email"] or "",
            "consent": None if r["consent"] is None else r["consent"] == "Y", "eventId": r["event_id"],
            "eventName": r["event_name"], "preQuestion": r["pre_question"] or None}) for r in rows]}
    finally:
        con.close()


@router.get("/inquiries/{inquiry_id}")
def get_inquiry(inquiry_id: str):
    con = _open()
    try:
        return _detail(con, inquiry_id)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 답변 초안 흐름
# ---------------------------------------------------------------------------

@router.put("/inquiries/{inquiry_id}/draft")
def save_draft(inquiry_id: str, body: DraftBody):
    """[임시 저장] 초안·첨부만 저장 (상태 그대로)."""
    def fn(con, row):
        _guard(row, EDITABLE, "답변 대기·검토 대기 문의만 초안을 저장할 수 있어요.")
        con.execute("UPDATE inquiries SET draft_body = ?, draft_attachments = ?, updated_at = ? WHERE inquiry_id = ?",
                    [body.draft, _attachments(body.attachments), _now(), inquiry_id])
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/review")
def request_review(inquiry_id: str, body: DraftBody):
    """[검토 요청] 답변 대기 → 검토 대기. 수정 요청 메모는 지움."""
    def fn(con, row):
        _guard(row, ("answer_pending",), "답변 대기 문의만 검토 요청할 수 있어요.")
        if not body.draft.strip():
            raise HTTPException(400, "답변 초안을 적어 주세요.")
        con.execute("UPDATE inquiries SET status = 'review', draft_body = ?, draft_attachments = ?, revision_note = NULL,"
                    " revision_at = NULL, updated_at = ? WHERE inquiry_id = ?",
                    [body.draft, _attachments(body.attachments), _now(), inquiry_id])
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/revision")
def request_revision(inquiry_id: str, body: RevisionBody):
    """[수정 요청] 검토 대기 → 답변 대기 + 메모 한 줄. 그때 보던 초안도 저장."""
    def fn(con, row):
        _guard(row, ("review",), "검토 대기 문의만 수정 요청할 수 있어요.")
        at = _now()
        con.execute("UPDATE inquiries SET status = 'answer_pending', draft_body = ?, draft_attachments = ?, revision_note = ?,"
                    " revision_at = ?, updated_at = ? WHERE inquiry_id = ?",
                    [body.draft, _attachments(body.attachments), body.note.strip(), at, at, inquiry_id])
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/send")
def send_answer(inquiry_id: str, body: DraftBody):
    """[승인 후 발송] 검토 대기에서만 → 답변 완료. 실제 메일은 안 보내고 '답변' 기록만 추가 (발송 시뮬레이션)."""
    def fn(con, row):
        _guard(row, ("review",), "검토 요청 후 발송할 수 있어요.")
        text = body.draft.strip()
        if not text:
            raise HTTPException(400, "답변 초안을 적어 주세요.")
        subject = row["subject"] or ""
        subject = subject if subject.upper().startswith("RE:") else f"RE: {subject}".strip()
        attachments = _attachments(body.attachments)
        at = _add_message(con, inquiry_id, "out", "answer", subject, text, attachments)
        con.execute("UPDATE inquiries SET status = 'answered', draft_body = ?, draft_attachments = ?, revision_note = NULL,"
                    " revision_at = NULL, answered_at = ?, answered_by = ?, updated_at = ? WHERE inquiry_id = ?",
                    [text, attachments, at, current_user_name() or None, at, inquiry_id])
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/no-reply")
def mark_no_reply(inquiry_id: str):
    """[답변 불필요]"""
    def fn(con, row):
        _guard(row, EDITABLE, "답변 대기·검토 대기 문의만 답변 불필요로 바꿀 수 있어요.")
        con.execute("UPDATE inquiries SET status = 'no_reply', updated_at = ? WHERE inquiry_id = ?", [_now(), inquiry_id])
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/interim")
def send_interim(inquiry_id: str, body: InterimBody):
    """[중간 답변 보내기] 부서 확인중일 때 한 번만 (발송 시뮬레이션)."""
    def fn(con, row):
        _guard(row, ("department",), "부서 확인중인 문의만 중간 답변을 보낼 수 있어요.")
        if row["interim_sent_at"]:
            raise HTTPException(409, "중간 답변은 이미 보냈어요.")
        at = _add_message(con, inquiry_id, "out", "interim", None, body.text.strip(), _attachments(body.attachments))
        con.execute("UPDATE inquiries SET interim_sent_at = ?, updated_at = ? WHERE inquiry_id = ?", [at, at, inquiry_id])
    return _write(inquiry_id, fn)


def _case_requests(con, inquiry_id):
    """[답변에 반영]·[답변 완료] 공통 검사: 모든 활성 요청 회신 완료 + 아직 안 끝냄 (문의 상태는 각 API 가 봄). 요청들을 돌려줌."""
    rows = con.execute("SELECT * FROM department_requests WHERE inquiry_id = ? ORDER BY requested_at, request_id",
                       [inquiry_id]).fetchall()
    if dept_rules.closure_of(rows):
        raise HTTPException(409, "이미 처리한 문의예요.")
    if not dept_rules.all_replied(rows):
        raise HTTPException(409, "모든 부서가 회신한 뒤에 처리할 수 있어요.")
    return rows


def _close_requests(con, rows, kind, at):
    for r in dept_rules.active(rows):
        con.execute("UPDATE department_requests SET closure_kind = ?, closed_at = ?, updated_at = ? WHERE request_id = ?",
                    [kind, at, at, r["request_id"]])


@router.post("/inquiries/{inquiry_id}/reflect")
def reflect_replies(inquiry_id: str):
    """[답변에 반영] 부서 회신(마케팅 팀에 회신·연락 안 닿음)으로 정식 답변 초안을 채움. 상태는 그대로
    (모든 부서 회신 때 이미 검토 대기로 바뀜, 반영 전에 수정 요청했으면 답변 대기 그대로 → 다시 검토 요청)."""
    def fn(con, row):
        _guard(row, EDITABLE, "답변 대기·검토 대기 문의만 답변에 반영할 수 있어요.")
        rows = _case_requests(con, inquiry_id)
        if not dept_rules.needs_mail_answer(rows):
            raise HTTPException(409, "모든 부서가 고객에게 직접 연락했어요. [답변 완료]로 처리해 주세요.")
        at = _now()
        draft = dept_rules.final_draft(row["name"] or "", row["title"] or "", rows, _signature())
        con.execute("UPDATE inquiries SET draft_body = ?, updated_at = ? WHERE inquiry_id = ?",
                    [draft, at, inquiry_id])
        _close_requests(con, rows, "reflected", at)
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/close-direct")
def close_direct(inquiry_id: str):
    """[답변 완료] 모든 부서가 고객에게 직접 연락(안내 완료·추가 진행 예정) → 검토 대기에서 답변 완료. 고객에게 메일은 안 보냄
    (answered_at 은 발송 시각 칸이라 비워 둠. 끝낸 날은 요청의 closed_at → 응답 closure.at).
    부서 확인중도 받음: 규칙을 바꾸기 전(모두 직접 연락이면 부서 확인중에 남김) 데이터용."""
    def fn(con, row):
        _guard(row, ("review", "department"), "검토 대기 문의만 답변 완료로 바꿀 수 있어요.")
        rows = _case_requests(con, inquiry_id)
        if dept_rules.needs_mail_answer(rows):
            raise HTTPException(409, "메일로 답변해야 하는 회신이 있어요. [답변에 반영]으로 처리해 주세요.")
        at = _now()
        con.execute("UPDATE inquiries SET status = 'answered', updated_at = ? WHERE inquiry_id = ?", [at, inquiry_id])
        _close_requests(con, rows, "direct", at)
    return _write(inquiry_id, fn)


@router.post("/inquiries/{inquiry_id}/department-requests")
def send_department_request(inquiry_id: str, body: DepartmentRequestBody):
    """[부서 확인 요청] 부서마다 요청 한 건 → 문의는 부서 확인중. 부서별 요청함(backend/app/department_requests.py)에 N 으로 뜸."""
    names = org.department_names()
    errors = [f"없는 부서예요: {i.department}" for i in body.items if i.department not in names]
    if len({i.department for i in body.items}) != len(body.items):
        errors.append("같은 부서를 두 번 골랐어요.")
    if any(not i.ask.strip() for i in body.items):
        errors.append("부서마다 요청 사항을 적어 주세요.")
    try:
        due = date.fromisoformat(body.dueDate)
        if due < today():
            errors.append("회신 기한은 기준일 이후로 골라 주세요.")
    except ValueError:
        errors.append("회신 기한 형식이 틀렸어요 (YYYY-MM-DD).")
    if errors:
        raise HTTPException(400, " / ".join(errors))

    def fn(con, row):
        _guard(row, EDITABLE, "답변 대기·검토 대기 문의만 부서 확인 요청을 보낼 수 있어요.")
        at, requester = _now(), _meta()["requester"]
        for item in body.items:
            rid = _next_id(con, "department_requests", "request_id", "Q")
            con.execute("INSERT INTO department_requests (request_id, inquiry_id, origin, requester, department, ask, due_date,"
                        " requested_at, status, unread, created_at, updated_at) VALUES (?, ?, '문의 답변', ?, ?, ?, ?, ?, 'checking', 1, ?, ?)",
                        [rid, inquiry_id, requester, item.department, item.ask.strip(), body.dueDate, at, at, at])
        con.execute("UPDATE inquiries SET status = 'department', updated_at = ? WHERE inquiry_id = ?", [at, inquiry_id])
    return _write(inquiry_id, fn)


# ---------------------------------------------------------------------------
# 문의 등록
# ---------------------------------------------------------------------------

@router.post("/inquiries")
def register_inquiry(body: RegisterBody):
    """[문의 등록] 메일 밖이나 직접 받은 문의. 답변 대기로 추가. 기존 참석자면 email·eventId 로 연결."""
    errors = []
    if body.channel not in rules.CHANNELS:
        errors.append(f"접수 경로는 {', '.join(rules.CHANNELS)} 중 하나예요.")
    if body.category not in rules.CATEGORIES:
        errors.append("없는 분류예요.")
    try:
        received_day = date.fromisoformat(body.receivedAt)
        if received_day > today():
            errors.append("접수일은 기준일 이전으로 골라 주세요.")
    except ValueError:
        errors.append("접수일 형식이 틀렸어요 (YYYY-MM-DD).")
    if errors:
        raise HTTPException(400, " / ".join(errors))

    email = body.email.strip().lower()
    con = _open()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            if body.eventId and not con.execute("SELECT 1 FROM events WHERE event_id = ?", [body.eventId]).fetchone():
                raise HTTPException(400, f"없는 행사예요: {body.eventId}")
            at = _now()
            received = f"{body.receivedAt} {at[11:16]}"
            text = body.body.strip()
            subject = f"{'' if body.channel == '기타' else 'RE: '}{text.splitlines()[0][:30]}"
            inquiry_id = _next_id(con, "inquiries", "inquiry_id", "N")
            draft = f"{_honorific(body.name.strip(), body.title.strip())}, 문의 주셔서 감사합니다.\n\n\n\n{_signature()}"
            con.execute(
                """INSERT INTO inquiries (inquiry_id, email, name, company, title, event_id, channel, subject, body, received_at,
                       category, classified_by, ai_todo, recommended_department, draft_subject, draft_body, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?, ?, 'answer_pending', ?, ?)""",
                [inquiry_id, email, body.name.strip(), body.company.strip(), body.title.strip(), body.eventId, body.channel,
                 subject, text, received, body.category, json.dumps(REGISTERED_TODO, ensure_ascii=False),
                 rules.recommend_department(body.category, text), subject if subject.startswith("RE:") else f"RE: {subject}",
                 draft, at, at])
            con.execute("INSERT INTO inquiry_messages (inquiry_id, direction, kind, subject, body, sent_at, attachments, created_at)"
                        " VALUES (?, 'in', 'inquiry', ?, ?, ?, '[]', ?)", [inquiry_id, subject, text, received, at])
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        return _detail(con, inquiry_id)
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"DB에 저장하지 못했습니다 ({e}).")
    finally:
        con.close()
