"""행사 등록 API (데이터 관리 › 행사): 한 건 등록, 00 행사목록 파일 업로드(미리보기 → 저장).

같은 행사 ID 가 있으면 갱신합니다. 한 건 등록은 보낸 칸만, 파일 업로드는 파일에 있는 열을 갱신합니다.
저장하면 backend/db/event_data.py upsert_event 가 행사별 기본 설정(event_mail_settings), 신청·참석 인원(명단이 있으면),
후속 연락 기록 연결, 감사 메일 초안을 맞춥니다. 참석 명단은 따로 업로드합니다 (backend/app/uploads.py).
00 파일의 감사 메일 발송일은 events.thanks_mail_date · thanks_mail_sent 에 저장합니다 (load.py 와 같은 칸).
발송일이 기준일(today()) 뒤이면 아직 안 나간 메일이라 발송 기록을 넣지 않습니다: 파일은 그 행의 두 칸만 빼고 저장하고
(새 행사는 발송 안 함, 이미 있는 행사는 저장된 값 그대로) 안내 줄을 보여 주며, 단건 등록은 오류로 돌려보냅니다.
"""
import io
import logging
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.app import auto_analysis
from backend.app import mail_approvals as ma
from backend.app import upload_history as uh
from backend.app import uploads as up
from backend.db import event_data as ed
from backend.db.conn import today
from backend.thanks_mail import build_thanks as bt

bp = ed.bp
log = logging.getLogger(__name__)
router = APIRouter()

ID_RE = re.compile(r"E\d{2,}")
# API 칸 → events 열
FIELDS = {"eventName": "event_name", "eventDate": "event_date", "eventType": "event_type",
          "appliedCount": "applied_count", "attendedCount": "attended_count", "thanksMailDate": "thanks_mail_date",
          "surveyCount": "survey_count", "note": "note"}
REQUIRED_LABELS = {"event_id": "행사 ID", "event_name": "행사명", "event_date": "개최일"}
COUNT_COLS = ("applied_count", "attended_count", "survey_count")


class EventBody(BaseModel):
    eventId: Optional[str] = None          # 비우면 다음 번호
    eventName: str
    eventDate: str
    eventType: Optional[str] = None
    appliedCount: Optional[int] = Field(None, ge=0)
    attendedCount: Optional[int] = Field(None, ge=0)
    thanksMailDate: Optional[str] = None
    surveyCount: Optional[int] = Field(None, ge=0)
    note: Optional[str] = None


def excluded_ids():
    """테스트·감사 메일 제외로 정해진 행사 ID (E07)."""
    return set(bt.read_config().get("exclude_events", [])) | set(bp.MAP["test_events"])


def next_event_id(con):
    numbers = [int(i[1:]) for (i,) in con.execute("SELECT event_id FROM events") if ID_RE.fullmatch(i)]
    number = max(numbers, default=0) + 1
    while f"E{number:02d}" in excluded_ids():
        number += 1
    return f"E{number:02d}"


def _is_date(value):
    try:
        return len(value) == 10 and bool(date.fromisoformat(value))
    except ValueError:
        return False


def check_event(event):
    """events 열 dict 검사 → 문제 문구 목록."""
    errors = []
    if not ID_RE.fullmatch(event.get("event_id") or ""):
        errors.append(f"행사 ID 는 E01 처럼 적어 주세요: {event.get('event_id') or '(빈 칸)'}")
    if not event.get("event_name"):
        errors.append("행사명이 비어 있어요.")
    if not event.get("event_date"):
        errors.append("개최일이 비어 있어요.")
    for col, label in (("event_date", "개최일"), ("thanks_mail_date", "감사 메일 발송일")):
        if event.get(col) and not _is_date(event[col]):
            errors.append(f"{label}은 2026-07-09 처럼 적어 주세요: {event[col]}")
    return errors


def _is_future(day, t):
    """기준일(t) 뒤 날짜인가 (둘 다 YYYY-MM-DD 문자열 비교)."""
    return bool(day) and day > t.isoformat()


def _excluded_warning(event_id):
    return f"{event_id} 는 테스트 행사 번호라 참석 명단 업로드와 감사 메일에서 빠져요."


def _refresh_mails():
    """행사가 바뀌면 맞춤 메일 초안도 다시 맞춤 (백그라운드, 실패해도 행사 저장은 그대로)."""
    try:
        auto_analysis.schedule_custom_mails()
    except Exception:
        log.exception("맞춤 메일 초안 만들기 시작 실패")


@router.post("/events")
def create_event(body: EventBody):
    sent = body.model_dump(exclude_unset=True)
    event = {FIELDS[k]: (v.strip() or None) if isinstance(v, str) else v for k, v in sent.items() if k in FIELDS}
    if "thanks_mail_date" in event:
        event["thanks_mail_sent"] = "Y" if event["thanks_mail_date"] else "N"
    con = ma.open_db()
    try:
        def work():
            eid = (body.eventId or "").strip() or next_event_id(con)
            row = {"event_id": eid, **event}
            errors = check_event(row)
            if _is_future(row.get("thanks_mail_date"), today()):
                errors.append(f"감사 메일 발송일이 기준일({today().isoformat()}) 뒤예요. 아직 안 나간 메일이라 비워 주세요.")
            if errors:
                raise HTTPException(400, " / ".join(errors))
            if not con.execute("SELECT 1 FROM events WHERE event_id = ?", [eid]).fetchone():
                row.setdefault("thanks_mail_sent", "N")
            return eid, ed.upsert_event(con, row, today(), ma.now_str())

        eid, kind = up._transaction(con, work)
        _refresh_mails()
        warnings = [_excluded_warning(eid)] if eid in excluded_ids() else []
        return {"eventId": eid, "created": kind == "new", "warnings": warnings}
    finally:
        con.close()


# ---- 00 행사목록 파일 ----

def _analyze(con, fname, data):
    """파일 → (미리보기, 저장할 events 열 dict 목록). 저장 안 함."""
    errors, warnings = [], []
    start = len(bp.errors)
    try:
        df, columns = bp.parse_events_file(io.BytesIO(data), fname)
    except Exception as e:  # 엑셀이 아니거나 깨진 파일
        bp.take_errors(start)
        raise HTTPException(400, f"엑셀 파일을 읽지 못했어요: {e}")
    bp.take_errors(start)  # 쓰지 않는 열은 columns 에 나옴

    mapped = {f for f in columns.values() if f}
    missing = [label for col, label in REQUIRED_LABELS.items() if col not in mapped]
    errors += [f"{label} 열을 찾지 못했어요." for label in missing]
    unused = [c for c, f in columns.items() if not f]
    if unused:
        warnings.append(f"쓰지 않는 열: {', '.join(unused)}")
    # 파일에 있는 열만 갱신 (없는 열의 저장된 값은 그대로)
    keep = [c for c in bp.EVENT_FIELDS if c in mapped or (c == "thanks_mail_sent" and "thanks_mail_date" in mapped)]

    rows, seen, future, t = [], set(), 0, today()
    if not missing:
        for i, r in enumerate(bp.records(df)):
            line = i + 2
            if not any(r[c] for c in keep if c != "thanks_mail_sent"):
                continue
            event = {c: int(r[c]) if c in COUNT_COLS and r[c] is not None else r[c] for c in keep}
            for c in ("event_date", "thanks_mail_date"):
                if c in event:
                    event[c] = ed.date_text(event[c])
            problems = check_event(event)
            if event["event_id"] in seen:
                problems.append(f"행사 ID {event['event_id']} 가 두 번 나와요.")
            seen.add(event["event_id"])
            errors += [f"{line}행: {p}" for p in problems]
            if not problems:
                if _is_future(event.get("thanks_mail_date"), t):   # 아직 안 나간 메일: 발송 기록만 빼고 저장
                    event.pop("thanks_mail_date"), event.pop("thanks_mail_sent", None)
                    future += 1
                rows.append(event)
    if not errors and not rows:
        errors.append("저장할 수 있는 행이 없어요.")
    if future:
        warnings.append(f"감사 메일 발송일이 기준일({t.isoformat()}) 뒤인 {future}행은 발송 기록을 넣지 않아요.")
    warnings += [_excluded_warning(r["event_id"]) for r in rows if r["event_id"] in excluded_ids()]

    kinds = [ed.event_change(con, r) for r in rows]
    preview = {
        "fileName": fname, "rowCount": len(df), "newEvents": kinds.count("new"), "updatedEvents": kinds.count("update"),
        "unchangedEvents": kinds.count("same"), "futureRows": future, "columns": columns, "missingColumns": missing,
        "rows": [{"eventId": r["event_id"], "eventName": r["event_name"], "eventDate": r["event_date"], "change": k}
                 for r, k in zip(rows, kinds)],
        "errors": errors, "warnings": warnings, "canSave": not errors,
    }
    return preview, rows


@router.post("/events/upload/preview")
def events_file_preview(file: UploadFile = File(...)):
    fname, data = up._read_upload(file)
    con = ma.open_db()
    try:
        return _analyze(con, fname, data)[0]
    finally:
        con.close()


@router.post("/events/upload")
def events_file_save(file: UploadFile = File(...)):
    fname, data = up._read_upload(file)
    con = ma.open_db()
    try:
        def work():
            preview, rows = _analyze(con, fname, data)
            if preview["errors"]:
                raise HTTPException(400, " / ".join(preview["errors"]))
            t, now = today(), ma.now_str()
            for r in rows:
                if "thanks_mail_sent" not in r and ed.event_change(con, {"event_id": r["event_id"]}) == "new":
                    r = {**r, "thanks_mail_sent": "N"}
                ed.upsert_event(con, r, t, now)
            uh.record(con, "events", fname, preview["rowCount"], new=preview["newEvents"], changed=preview["updatedEvents"],
                      same=preview["unchangedEvents"], now=now)
            return preview

        saved = up._transaction(con, work)
        _refresh_mails()
        return saved
    finally:
        con.close()
