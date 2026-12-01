"""뉴스레터 저장 API (/newsletters). 화면의 NewsletterRecord(frontend/lib/newsletter-data.ts)를 record_json 에 통째로 두고,
목록에 쓰는 값만 따로 칸에 저장합니다. 실제 메일은 보내지 않고 상태만 기록합니다.

서버가 정하는 값: id(경로), historical, createdAt·updatedAt(backend.db.conn.today()), recipient_count(작성 창과 같은
audience_preview). 지난 호는 recipient_count·날짜 칸이 NULL 입니다.
sentAt·reviewRequestedAt 도 저장할 때 서버가 정합니다 (now_str: 기준일 + 실제 시각).
만든 지 하루가 지난 빈 초안은 목록을 불러올 때 지웁니다.
지난 호·발송 완료는 고칠 수 없고(409), 삭제는 작성 대기 초안만 됩니다.
"""
import json
import sqlite3
import time
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.mail_approvals import now_str
from backend.app.newsletter_audience import AudiencePreviewRequest, audience_preview
from backend.db.conn import connect, today

router = APIRouter(prefix="/newsletters", tags=["newsletter"])

STATUSES = ("draft", "review", "scheduled", "sent")
DEFAULT_SENDER = "이음러닝 마케팅본부장 한서윤"


def _audience():
    return {"mode": "all-consent", "roles": [], "industries": [], "companySizes": [], "interests": []}


def _history_record(record_id, issue, title):
    return {"id": record_id, "title": f"{issue}: {title}", "purpose": "과거 발송 문안", "issue": issue,
            "createdAt": "미확인", "updatedAt": "미확인", "status": "sent", "audience": _audience(),
            "publicationIds": [], "customLinks": [], "intro": "과거 발송 문안에서 확인된 뉴스레터입니다.",
            "sender": DEFAULT_SENDER, "subject": issue, "body": "원문 발송 이력은 참고 문서에서 확인하세요.",
            "attachments": [], "history": [], "historical": True}


HISTORICAL_NEWSLETTERS = (
    _history_record("newsletter-history-may", "2026년 5월호", "진단 결과를 받은 뒤에 인사팀이 가장 먼저 하는 일"),
    _history_record("newsletter-history-june", "2026년 6월호", "작은 회사가 AI 도입을 시작할 때 정해야 할 것"),
)


def seed_history(con):
    """지난 호 초기 데이터. 이미 있으면 그대로 (backend/db/event_data.py ensure_schema 가 부름)."""
    for record in HISTORICAL_NEWSLETTERS:
        con.execute("INSERT OR IGNORE INTO newsletters (id, title, issue, status, historical, record_json)"
                    " VALUES (?, ?, ?, 'sent', 1, ?)",
                    [record["id"], record["title"], record["issue"], json.dumps(record, ensure_ascii=False)])


def is_empty_draft(record):
    """아무것도 입력하지 않은 작성 대기 초안. frontend/lib/newsletter-data.ts isEmptyDraft 와 같은 기준."""
    return (record.get("status") == "draft" and not record.get("historical")
            and not any(record.get(k) for k in ("keywords", "publicationIds", "upcomingEventIds", "customLinks"))
            and not any((record.get(k) or "").strip() for k in ("title", "issue", "intro", "body", "closing")))


def _summary(row):
    record = json.loads(row["record_json"])
    audience = record.get("audience") or {}
    return {"id": row["id"], "title": row["title"], "issue": row["issue"], "status": row["status"],
            "historical": bool(row["historical"]), "recipientCount": row["recipient_count"],
            "scheduledAt": row["scheduled_at"], "sentAt": row["sent_at"],
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            # record_json 을 보내지 않고도 목록 표시·빈 초안 정리를 하려고 뽑은 값
            "audienceConditional": bool(audience.get("roles") or audience.get("interests")),
            "contentCount": len(record.get("publicationIds") or []) + len(record.get("customLinks") or []),
            "empty": is_empty_draft(record)}


def _recipient_count(record):
    """작성 창 4단계(POST /newsletter/audience/preview)와 같은 함수·조건. 조건 값이 잘못됐으면 None."""
    audience = record.get("audience") or {}
    try:
        request = AudiencePreviewRequest(**{k: audience.get(k) or [] for k in ("roles", "industries", "interests")})
        return audience_preview(request).count
    except (HTTPException, ValueError):
        return None


def _columns(record, recipient_count):
    status = record["status"]
    scheduled = None  # 목록은 상태와 상관없이 고른 예약 날짜를 보여 줌
    if record.get("scheduledDate"):
        scheduled = f"{record['scheduledDate']} {record.get('scheduledTime') or ''}".strip()
    return {"title": record.get("title") or "", "issue": record.get("issue") or "", "status": status,
            "recipient_count": recipient_count, "scheduled_at": scheduled, "sent_at": record.get("sentAt"),
            "created_at": record["createdAt"], "updated_at": record["updatedAt"],
            "record_json": json.dumps(record, ensure_ascii=False)}


def _check_status(record):
    if record.get("status") not in STATUSES:
        raise HTTPException(status_code=400, detail="알 수 없는 상태입니다.")


def _row(con, newsletter_id):
    row = con.execute("SELECT * FROM newsletters WHERE id = ?", [newsletter_id]).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="뉴스레터를 찾을 수 없습니다.")
    return row


def _delete_stale_empty_drafts(con):
    """어제보다 전에 만든 빈 초안. 방금 만든 것(작성 창이 열려 있을 수 있음)은 남김."""
    limit = (today() - timedelta(days=1)).isoformat()
    with con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute("SELECT id, record_json FROM newsletters WHERE historical = 0 AND status = 'draft'"
                           " AND created_at < ?", [limit]).fetchall()
        con.executemany("DELETE FROM newsletters WHERE id = ?",
                        [[r["id"]] for r in rows if is_empty_draft(json.loads(r["record_json"]))])


def _stamp_times(saved, row):
    """발송·검토 요청 시각. 화면이 보낸 값은 버리고 저장돼 있던 값을 쓰며, 상태가 바뀌는 저장에서만 새로 찍음."""
    previous = json.loads(row["record_json"])
    for key in ("sentAt", "reviewRequestedAt"):
        saved.pop(key, None)
        if previous.get(key):
            saved[key] = previous[key]
    if saved["status"] == "sent":
        saved["sentAt"] = now_str()
    # 예약 건을 고쳐 검토 대기로 돌아가는 것은 검토 요청이 아님
    if saved["status"] == "review" and row["status"] == "draft":
        saved["reviewRequestedAt"] = now_str()


class CreateNewsletter(BaseModel):
    record: dict | None = None  # 브라우저에 남은 초안을 옮길 때만. 없으면 빈 초안


@router.get("")
def list_newsletters():
    con = connect()
    try:
        _delete_stale_empty_drafts(con)
        # 새로 만든 것이 위, 지난 호는 아래에 5월 → 6월
        rows = con.execute("SELECT * FROM newsletters ORDER BY historical,"
                           " CASE WHEN historical = 0 THEN -rowid ELSE rowid END").fetchall()
        return {"items": [_summary(r) for r in rows]}
    finally:
        con.close()


@router.get("/{newsletter_id}")
def get_newsletter(newsletter_id: str):
    con = connect()
    try:
        return json.loads(_row(con, newsletter_id)["record_json"])
    finally:
        con.close()


@router.post("")
def create_newsletter(payload: CreateNewsletter | None = None):
    given = (payload.record if payload else None) or {}
    day = today().isoformat()
    record = {"title": "", "purpose": "", "issue": "", "status": "draft", "audience": _audience(),
              "publicationIds": [], "customLinks": [], "intro": "", "sender": DEFAULT_SENDER, "subject": "",
              "body": "", "attachments": [], "history": [], **given,
              "id": str(given.get("id") or f"newsletter-{time.time_ns() // 1_000_000}"),
              "createdAt": day, "updatedAt": day}
    record.pop("historical", None)
    _check_status(record)
    values = {"id": record["id"], "historical": 0, **_columns(record, _recipient_count(record))}
    con = connect()
    try:
        with con:
            con.execute(f"INSERT INTO newsletters ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                        list(values.values()))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="이미 저장된 뉴스레터입니다.") from None
    finally:
        con.close()
    return record


@router.put("/{newsletter_id}")
def save_newsletter(newsletter_id: str, record: dict):
    _check_status(record)
    count = _recipient_count(record)  # 쓰기 트랜잭션 전에 (따로 연결해서 읽음)
    con = connect()
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            row = _row(con, newsletter_id)
            if row["historical"]:
                raise HTTPException(status_code=409, detail="지난 호는 고칠 수 없습니다.")
            if row["status"] == "sent":
                raise HTTPException(status_code=409, detail="발송 완료한 뉴스레터는 고칠 수 없습니다.")
            saved = {**record, "id": newsletter_id, "createdAt": row["created_at"], "updatedAt": today().isoformat()}
            saved.pop("historical", None)
            _stamp_times(saved, row)
            values = _columns(saved, count)
            con.execute(f"UPDATE newsletters SET {', '.join(k + ' = ?' for k in values)} WHERE id = ?",
                        [*values.values(), newsletter_id])
        return saved
    finally:
        con.close()


@router.delete("/{newsletter_id}")
def delete_newsletter(newsletter_id: str):
    con = connect()
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            row = _row(con, newsletter_id)
            if row["historical"] or row["status"] != "draft":
                raise HTTPException(status_code=409, detail="작성 대기 초안만 삭제할 수 있습니다.")
            con.execute("DELETE FROM newsletters WHERE id = ?", [newsletter_id])
        return {"id": newsletter_id}
    finally:
        con.close()
