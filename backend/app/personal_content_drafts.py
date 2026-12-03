"""맞춤 콘텐츠 메일 초안 저장 API (/personal-content/drafts). 화면의 ContentMailDraft(frontend/lib/personal-content-data.ts)를
draft_json 에 통째로 두고, 조회·집계에 쓰는 값만 따로 칸에 저장합니다. 실제 메일은 보내지 않고 상태만 기록합니다.

서버가 정하는 값: updatedAt, sentAt (발송 완료로 바뀌는 저장에서 now_str: 기준일 + 실제 시각, 화면이 보낸 값은 무시).
예약은 scheduledAt 이 기준일 이후여야 합니다(422). 발송 완료인 초안은 다른 상태로 되돌릴 수 없습니다(409).
발송 완료·예약으로 새로 바꾸는 저장은 발송 제외·검토 전·2주 안에 다른 글 발송·예약(REQ-B04)이면 409.
"""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.mail_approvals import now_str
from backend.db.conn import connect, today

router = APIRouter(prefix="/personal-content/drafts", tags=["personal-content"])


class ContentMailDraft(BaseModel):
    recommendationId: str
    sender: str
    subject: str
    body: str
    status: Literal["draft", "review", "scheduled", "sent"]
    reviewed: bool
    excluded: bool = False
    scheduledAt: str | None = None
    sentAt: str | None = None


class SaveDrafts(BaseModel):
    drafts: list[ContentMailDraft]


def _stored(con, recommendation_id):
    row = con.execute("SELECT draft_json FROM content_mail_drafts WHERE recommendation_id = ?", [recommendation_id]).fetchone()
    return json.loads(row["draft_json"]) if row else None


def _check_schedule(scheduled_at):
    try:
        when = datetime.strptime(scheduled_at or "", "%Y-%m-%d %H:%M")
    except ValueError:
        raise HTTPException(status_code=422, detail="예약 시각이 필요합니다 (YYYY-MM-DD HH:MM).") from None
    if when.date() < today():
        raise HTTPException(status_code=422, detail="기준일 이후로만 예약할 수 있습니다.")


def _check_sendable(con, saved):
    """발송 완료·예약으로 새로 바뀌는 저장의 규칙 (화면 개별 발송과 같게): 발송 제외 · 검토 전 · 2주에 1편(REQ-B04)."""
    if saved.get("excluded"):
        raise HTTPException(status_code=409, detail="발송 제외한 메일은 보낼 수 없습니다.")
    if not saved.get("reviewed"):
        raise HTTPException(status_code=409, detail="검토 완료한 메일만 보낼 수 있습니다.")
    email = saved["recommendationId"].partition(":")[2]
    rows = con.execute("SELECT sent_at, scheduled_at FROM content_mail_drafts WHERE customer_email = ? AND recommendation_id != ? "
                       "AND status IN ('sent', 'scheduled')", [email, saved["recommendationId"]]).fetchall()
    for row in rows:
        try:  # 날짜를 모르면 안전하게 막음
            gap = abs((datetime.strptime((row["sent_at"] or row["scheduled_at"] or "")[:10], "%Y-%m-%d").date() - today()).days)
        except ValueError:
            gap = 0
        if gap < 14:
            raise HTTPException(status_code=409, detail="2주 안에 다른 글을 받았거나 받을 예정이라 보낼 수 없습니다.")


def _write(con, saved):
    publication_id, _, email = saved["recommendationId"].partition(":")
    if not publication_id or not email:
        raise HTTPException(status_code=400, detail="추천 ID 형식이 아닙니다.")
    values = {"recommendation_id": saved["recommendationId"], "publication_id": publication_id, "customer_email": email,
              "status": saved["status"], "reviewed": int(saved["reviewed"]), "excluded": int(saved["excluded"]),
              "scheduled_at": saved.get("scheduledAt"), "sent_at": saved.get("sentAt"), "updated_at": saved["updatedAt"],
              "draft_json": json.dumps(saved, ensure_ascii=False)}
    con.execute(f"INSERT OR REPLACE INTO content_mail_drafts ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                list(values.values()))


def _save(con, draft):
    """한 건 저장. 쓰기 트랜잭션 안에서 부름. 돌려주는 값 = 저장된 초안."""
    previous = _stored(con, draft.recommendationId)
    if previous and previous["status"] == "sent":
        if draft.status != "sent":
            raise HTTPException(status_code=409, detail="발송 완료한 메일은 되돌릴 수 없습니다.")
        return previous  # 보낸 내용은 바꾸지 않음
    saved = draft.model_dump(exclude_none=True)
    saved.pop("sentAt", None)
    if draft.status == "sent":
        saved["sentAt"] = now_str()
    # 이미 저장된 예약을 그대로 다시 저장하는 것은 검사하지 않음 (기준일이 지나가도 저장할 수 있게)
    unchanged = previous and previous["status"] == "scheduled" and previous.get("scheduledAt") == draft.scheduledAt
    if draft.status == "scheduled" and not unchanged:
        _check_schedule(draft.scheduledAt)
    if draft.status in ("scheduled", "sent") and not unchanged:
        _check_sendable(con, saved)
    saved["updatedAt"] = now_str()
    _write(con, saved)
    return saved


def _import_legacy(con, draft):
    """브라우저에 남은 초안 옮기기: DB 에 없는 것만 넣고, 그때의 발송·예약 시각을 그대로 둠."""
    previous = _stored(con, draft.recommendationId)
    if previous:
        return previous
    saved = {**draft.model_dump(exclude_none=True), "updatedAt": now_str()}
    if draft.status == "sent":
        saved.setdefault("sentAt", saved["updatedAt"])
    _write(con, saved)
    return saved


def _in_transaction(work):
    con = connect()
    try:
        with con:  # 하나라도 오류면 전부 취소
            con.execute("BEGIN IMMEDIATE")
            return work(con)
    finally:
        con.close()


@router.get("")
def list_drafts():
    con = connect()
    try:
        rows = con.execute("SELECT draft_json FROM content_mail_drafts ORDER BY recommendation_id").fetchall()
        return {"items": [json.loads(r["draft_json"]) for r in rows]}
    finally:
        con.close()


@router.put("")
def save_drafts(payload: SaveDrafts, legacy: bool = False):
    """여러 건 한 번에 (일괄 생성). legacy=true 는 브라우저에 남은 초안을 옮길 때만."""
    save = _import_legacy if legacy else _save
    return {"items": _in_transaction(lambda con: [save(con, draft) for draft in payload.drafts])}


@router.put("/{recommendation_id}")
def save_draft(recommendation_id: str, draft: ContentMailDraft):
    if recommendation_id != draft.recommendationId:
        raise HTTPException(status_code=400, detail="주소와 본문의 추천 ID가 다릅니다.")
    return _in_transaction(lambda con: _save(con, draft))
