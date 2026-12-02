"""감사 메일 승인 API (/thanks).

초안은 DB의 mail_drafts(mail_type='thanks')를 씁니다. 먼저 실행 (저장소 루트):
    python backend/thanks_mail/build_thanks.py
    python backend/db/load.py

행사 상태는 event_status(), 발송 기한·기한 지남은 send_by_info() 로 계산하고 홈(/dashboard)도 같은 함수를 씁니다.
  phase      before(행사일 > 기준일) / after
  명단 없음  event_uploads 에 참석 명단 기록이 없으면 DB 초안이 있어도 무시 → draft (초안 0건, 받는 사람 없음)
  sent       원본 기록(events.thanks_mail_sent='Y' 이고 thanks_mail_date <= 기준일) 또는 시스템 승인 sent
             sentSource = 'approval' (시스템 승인이 우선) / 'record'
  그 밖      backend/app/mail_approvals.py event_state 그대로 (draft / review / scheduled)
실제 메일은 보내지 않고 승인 상태만 기록합니다.

문안 수정 (/thanks/{event_id}/template): 제목·본문·설문 요청 문단 → thanks_settings
발송 대상 제외 (PUT /thanks/{event_id}/exclusions): [적용] 때 thanks_exclusions 에 저장, 승인 때 이 목록을 씀.
  명단을 수정해도 지우지 않고, 읽을 때 지금 초안에 있는 사람만 씀. 발송 예정·완료 행사는 고칠 수 없음(409).
승인자: mail_approvals.approved_by = backend/app/users.py current_user_name() (사람 이름만, 원본 기록 발송은 없음).
자료·설문 설정 (/thanks/{event_id}/settings): 설문 링크·발표 자료 링크·공유 여부·미공유 사유 → event_mail_settings
저장하면 그 행사 초안 전체를 backend/thanks_mail/build_thanks.py 의 render_with_settings 로 다시 만듭니다.
제목·본문이 바뀐 사람만 body_hash 가 달라져 승인이 무효가 됩니다. 발송 완료 행사(원본 기록 포함)는 고칠 수 없습니다(409).
"""
import json
import sqlite3
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app import mail_approvals as ma
from backend.app.users import current_user_display, current_user_name
from backend.db.conn import body_hash, today
from backend.thanks_mail import build_thanks as bt

router = APIRouter()
MAIL_TYPE = "thanks"
EVENT_COLS = "event_id, event_name, event_date, thanks_mail_date, thanks_mail_sent"


class ApproveBody(BaseModel):
    mode: Literal["now", "scheduled"]
    scheduledAt: Optional[str] = None   # 'YYYY-MM-DD HH:MM' (mode='scheduled' 일 때 필수)
    # 제외 목록은 받지 않음: PUT /thanks/{id}/exclusions 로 저장한 목록을 씀


class ExclusionsBody(BaseModel):
    excludedEmails: list[str]


class TemplateBody(BaseModel):
    subjectTemplate: str
    bodyTemplate: str
    surveyAskBlock: str
    # 링크는 event_mail_settings 에 저장 (보내면 반영, 안 보내면 그대로). /settings 로도 고칠 수 있음
    slidesUrl: Optional[str] = None
    surveyUrl: Optional[str] = None


class MailSettingsBody(BaseModel):
    surveyUrl: str
    slidesUrl: Optional[str] = None
    slidesShared: bool
    unsharedReason: Optional[Literal["instructor", "other"]] = None   # 강사 요청 / 기타 (공유하지 않을 때만)


# thanks_settings 문안 열 ↔ 화면 필드 이름
TEXT_KEYS = {"subject_template": "subjectTemplate", "body_template": "bodyTemplate",
             "survey_ask_block": "surveyAskBlock"}


def _drop_none(d):
    return {k: v for k, v in d.items() if v is not None}


def _d(value):
    return date.fromisoformat(value[:10]) if value else None


# ---- 상태 계산 (/thanks, /dashboard 공통) ----

def load_uploads(con, kind="attendance"):
    """행사별 가장 최근 업로드 기록 {event_id: row}. 표가 아직 없으면(load.py 전) 빈 dict."""
    try:
        rows = con.execute("SELECT * FROM event_uploads WHERE kind = ? ORDER BY uploaded_at, upload_id", [kind])
        return {r["event_id"]: dict(r) for r in rows}
    except sqlite3.OperationalError:
        return {}


def load_slides_shared(con):
    """행사별 발표 자료 공유 여부 {event_id: bool}. 행이 없으면 기본(공유)."""
    try:
        return {r["event_id"]: r["slides_shared"] == "Y"
                for r in con.execute("SELECT event_id, slides_shared FROM event_mail_settings")}
    except sqlite3.OperationalError:
        return {}


def event_status(ev, rows, upload, t, now):
    """감사 메일 행사 상태 하나로 계산.

    ev: events 행 (event_date, thanks_mail_date, thanks_mail_sent), rows: ma.load_rows 결과 (그 행사),
    upload: 참석 명단 업로드 기록 (없으면 None), t: 기준일(date), now: 기준 시각 문자열.
    돌려주는 값: ma.event_state 결과 + phase, attendanceUploaded, sentSource, rows(화면에 쓸 초안 행).
    """
    used = rows if upload is not None else []
    s = ma.event_state(used, now)
    event_day = _d(ev["event_date"])
    s["phase"] = "before" if event_day and event_day > t else "after"
    s["attendanceUploaded"] = upload is not None
    s["rows"] = used
    record_day = _d(ev["thanks_mail_date"])
    if s["status"] == "sent":
        s["sentSource"] = "approval"
    elif ev["thanks_mail_sent"] == "Y" and record_day and record_day <= t:
        s.pop("scheduledAt", None)
        s.pop("approvedBy", None)
        s.update({"status": "sent", "sentSource": "record", "sentAt": ev["thanks_mail_date"]})
    return s


def load_context(con, event_id=None):
    """event_status 에 넘길 재료: (events 목록, 행사별 초안 행, 행사별 명단 업로드 기록)."""
    sql = f"SELECT {EVENT_COLS} FROM events"
    args = []
    if event_id is not None:
        sql += " WHERE event_id = ?"
        args.append(event_id)
    events = [dict(e) for e in con.execute(sql + " ORDER BY event_id", args)]
    by_event = {}
    for r in ma.load_rows(con, MAIL_TYPE, event_id):
        by_event.setdefault(r["event_id"], []).append(r)
    return events, by_event, load_uploads(con)


def _status_of(con, ev, now):
    _, by_event, uploads = load_context(con, ev["event_id"])
    eid = ev["event_id"]
    return event_status(ev, by_event.get(eid, []), uploads.get(eid), today(), now)


def _attendance(upload):
    if upload is None:
        return {"uploaded": False}
    return _drop_none({"uploaded": True, "fileName": upload["file_name"], "rowCount": upload["row_count"],
                       "uploadedAt": upload["uploaded_at"], "source": upload["source"]})


def _default_send_by(event_date):
    """초안이 없을 때의 발송 기한: config.json send_by_days_after·send_by_time (build_thanks 와 같은 규칙)."""
    if not event_date:
        return None
    cfg = bt.read_config()
    day = date.fromisoformat(event_date[:10]) + timedelta(days=int(cfg.get("send_by_days_after", 1)))
    return f"{day.isoformat()} {cfg.get('send_by_time', '12:00')}"


def send_by_info(event, s, now):
    """발송 기한과 지났는지 (send_by 'YYYY-MM-DD HH:MM' 또는 None, 지남 여부 또는 None). /thanks 와 홈(/dashboard) 공통.
    s: event_status 결과. 초안의 send_by 가 없으면 config.json 기본 규칙(행사일 + 1일 12:00)."""
    send_by = s.get("sendBy") or _default_send_by(event["event_date"])
    return send_by, ((now[:16] > send_by) if send_by else None)


def _summary(event, s, upload, shared, now):
    send_by, send_by_passed = send_by_info(event, s, now)
    pm_day = ma.personal_mail_deadline(event["event_date"])   # 맞춤 메일 기한 (/personal-mail · 홈과 같은 함수)
    return _drop_none({
        "eventId": event["event_id"], "eventName": event["event_name"], "eventDate": event["event_date"],
        "draftCount": s["draftCount"], "excludedCount": s["excludedCount"], "status": s["status"],
        "sendBy": send_by,
        "sendByPassed": send_by_passed,
        "scheduledAt": s.get("scheduledAt"), "sentAt": s.get("sentAt"), "approvedBy": s.get("approvedBy"),
        "phase": s["phase"], "sentSource": s.get("sentSource"),
        "attendance": _attendance(upload), "slidesShared": shared,
        "personalMailDeadline": pm_day.isoformat() if pm_day else None,
    })


def _event(con, event_id):
    ev = con.execute(f"SELECT {EVENT_COLS} FROM events WHERE event_id = ?", [event_id]).fetchone()
    if ev is None:
        raise HTTPException(404, f"행사 {event_id} 가 없습니다.")
    return dict(ev)


def _detail(con, event_id, now):
    ev = _event(con, event_id)
    _, by_event, uploads = load_context(con, event_id)
    s = event_status(ev, by_event.get(event_id, []), uploads.get(event_id), today(), now)
    out = _summary(ev, s, uploads.get(event_id), load_slides_shared(con).get(event_id, True), now)
    recipients = []
    for r in s["rows"]:
        item = ma.recipient(r, now)
        extra = json.loads(r["extra"]) if r["extra"] else {}
        item["surveyIncluded"] = extra.get("survey_included") == "Y"
        recipients.append(item)
    out["recipients"] = recipients
    if s["status"] in ("scheduled", "sent"):   # 실제 승인 기록 기준
        out["exclusions"] = [p["email"] for p in recipients if p["approvalStatus"] == "excluded"]
    else:
        current = {p["email"] for p in recipients}
        out["exclusions"] = sorted(load_exclusions(con, event_id) & current)
    return out


def load_exclusions(con, event_id):
    """저장된 제외 이메일 (참석 명단 수정으로 빠진 사람 포함, 부르는 쪽이 지금 초안과 겹치는 사람만 씀)."""
    try:
        return {r[0] for r in con.execute("SELECT email FROM thanks_exclusions WHERE event_id = ?", [event_id])}
    except sqlite3.OperationalError:
        return set()


@router.get("/thanks")
def thanks_list():
    now = ma.now_str()
    t = today()
    con = ma.open_db()
    try:
        events, by_event, uploads = load_context(con)
        shared = load_slides_shared(con)
        out = []
        for e in events:
            eid = e["event_id"]
            s = event_status(e, by_event.get(eid, []), uploads.get(eid), t, now)
            out.append(_summary(e, s, uploads.get(eid), shared.get(eid, True), now))
        return out
    finally:
        con.close()


@router.get("/thanks/{event_id}")
def thanks_detail(event_id: str):
    con = ma.open_db()
    try:
        return _detail(con, event_id, ma.now_str())
    finally:
        con.close()


def _guard_approvable(s):
    if s["status"] == "sent" and s.get("sentSource") == "record":
        raise HTTPException(409, "원본 기록상 이미 감사 메일을 보낸 행사입니다.")
    if not s["attendanceUploaded"]:
        raise HTTPException(409, "참석 명단이 아직 업로드되지 않아 보낼 초안이 없어요.")


def _guard_links(con, event_id):
    """메일에 들어갈 링크가 비어 있으면 승인·발송을 막음."""
    m, _ = _mail_settings(con, event_id)
    if not (m["survey_url"] or "").strip():
        raise HTTPException(409, "설문 링크를 넣어 주세요.")
    if m["slides_shared"] == "Y" and not (m["slides_url"] or "").strip():
        raise HTTPException(409, "발표 자료 링크를 넣어 주세요.")


@router.post("/thanks/{event_id}/approve")
def thanks_approve(event_id: str, body: ApproveBody):
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        now = ma.now_str()
        s = _status_of(con, ev, now)
        _guard_approvable(s)
        _guard_links(con, event_id)
        excluded = load_exclusions(con, event_id) & {r["email"] for r in s["rows"]}
        warnings = ma.approve(con, MAIL_TYPE, event_id, body.mode, body.scheduledAt, excluded, now,
                              approved_by=current_user_name())
        out = _detail(con, event_id, now)
        out.pop("recipients")
        out["warnings"] = warnings
        return out
    finally:
        con.close()


@router.put("/thanks/{event_id}/exclusions")
def thanks_exclusions_save(event_id: str, body: ExclusionsBody):
    """발송 대상 제외 저장 (그 행사 목록을 통째로 바꿈). 검토 대기일 때만."""
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        now = ma.now_str()
        con.execute("BEGIN IMMEDIATE")
        try:
            s = _status_of(con, ev, now)
            if s["status"] in ("scheduled", "sent"):
                raise HTTPException(409, "발송 예정·발송 완료 행사는 발송 대상을 고칠 수 없습니다. 예약이면 승인을 먼저 취소해 주세요.")
            if not s["attendanceUploaded"] or not s["rows"]:
                raise HTTPException(409, "참석 명단이 아직 업로드되지 않아 발송 대상이 없어요.")
            emails = {ma.norm_email(e) for e in body.excludedEmails}
            current = {r["email"] for r in s["rows"]}
            unknown = sorted(emails - current)
            if unknown:
                raise HTTPException(400, f"이 행사 초안에 없는 이메일입니다: {', '.join(unknown)}")
            if emails and emails == current:
                raise HTTPException(400, "모든 받는 사람을 제외하면 보낼 메일이 없습니다.")
            con.execute("DELETE FROM thanks_exclusions WHERE event_id = ?", [event_id])
            con.executemany("INSERT INTO thanks_exclusions (event_id, email, updated_at) VALUES (?, ?, ?)",
                            [[event_id, e, now] for e in sorted(emails)])
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        out = _detail(con, event_id, now)
        out.pop("recipients")
        return out
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"제외 표를 쓰지 못했습니다 ({e}). API 서버를 다시 시작해 주세요.")
    finally:
        con.close()


@router.post("/thanks/{event_id}/cancel")
def thanks_cancel(event_id: str):
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        now = ma.now_str()
        s = _status_of(con, ev, now)
        if s["status"] == "sent":
            raise HTTPException(409, "발송된 메일은 취소할 수 없습니다.")
        if s["status"] != "scheduled":
            raise HTTPException(409, "취소할 발송 예약이 없습니다.")
        ma.cancel(con, MAIL_TYPE, event_id, now)
        out = _detail(con, event_id, now)
        out.pop("recipients")
        return out
    finally:
        con.close()


# ---- 문안 · 자료·설문 설정 ----

def _mail_settings(con, event_id):
    """(event_mail_settings 줄 또는 config.json 기본값, 저장된 줄이 있는지)."""
    saved = bt.saved_mail_settings(con, event_id)
    return (saved or bt.default_mail_settings(event_id)), saved is not None


def _settings_out(con, event_id):
    m, saved = _mail_settings(con, event_id)
    out = {"eventId": event_id, "surveyUrl": m["survey_url"], "slidesUrl": m["slides_url"] or "",
           "slidesShared": m["slides_shared"] == "Y", "unsharedReason": m["unshared_reason"]}
    if saved:
        out["updatedAt"] = m["updated_at"]
    return out


def approver_name():
    """승인자 표시 (회사·직함 포함) = 현재 사용자 발신자 표시 (backend/app/users.py current_user_display)."""
    return current_user_display()


def _template_out(con, event_id):
    saved = bt.saved_text(con, event_id)
    text = saved or bt.default_text()
    m, _ = _mail_settings(con, event_id)
    fixed = bt.fixed_parts()
    out = {"eventId": event_id, "customized": saved is not None, "approver": approver_name()}
    out.update({camel: text[col] for col, camel in TEXT_KEYS.items()})
    out.update({"slidesUrl": m["slides_url"] or "", "surveyUrl": m["survey_url"],
                "slidesShared": m["slides_shared"] == "Y", "unsharedReason": m["unshared_reason"]})
    if saved:
        out["updatedAt"] = saved["updated_at"]
    out["placeholders"] = {TEXT_KEYS[f]: v for f, v in bt.PLACEHOLDERS.items()}
    out["fixed"] = {"surveyThanksBlock": fixed["thanks"], "signature": fixed["signature"],
                    "slidesSharedBlock": fixed["shared"], "slidesUnsharedBlocks": fixed["unshared"]}
    return out


def _rebuild(con, event, rows):
    """그 행사 감사 메일 초안 전부를 DB 설정으로 다시 만들어 UPDATE. 돌려주는 값: lint 경고 목록."""
    settings = bt.merged_settings(con, event["event_id"])
    warnings = []
    for r in rows:
        extra = json.loads(r["extra"]) if r["extra"] else {}
        subject, body = bt.render_with_settings(
            settings, name=r["name"], title=r["title"], event_name=event["event_name"],
            event_date=event["event_date"], include_survey=extra.get("survey_included") == "Y")
        con.execute("UPDATE mail_drafts SET subject = ?, body = ?, body_hash = ? WHERE draft_id = ?",
                    [subject, body, body_hash(subject, body), r["draft_id"]])
        warnings += bt.lint(subject + "\n" + body)
    return sorted(set(warnings))


def _write_mail_settings(con, event_id, m, now):
    con.execute(
        "INSERT INTO event_mail_settings (event_id, survey_url, slides_url, slides_shared, unshared_reason, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(event_id) DO UPDATE SET survey_url = excluded.survey_url,"
        " slides_url = excluded.slides_url, slides_shared = excluded.slides_shared,"
        " unshared_reason = excluded.unshared_reason, updated_at = excluded.updated_at",
        [event_id, m["survey_url"], m["slides_url"] or None, m["slides_shared"], m["unshared_reason"], now])
    # thanks_settings 의 링크 열은 읽지 않지만 같은 값을 적어 둠
    con.execute("UPDATE thanks_settings SET slides_url = ?, survey_url = ? WHERE event_id = ?",
                [m["slides_url"] or "", m["survey_url"], event_id])


def _save_and_rebuild(event_id, write, output):
    """write(con, now) 로 설정을 저장하고 그 행사 초안 전부를 다시 만듦 (하나의 트랜잭션).
    output(con) 결과에 status, invalidatedCount, warnings 를 붙여 돌려줌."""
    con = ma.open_db()
    try:
        event = _event(con, event_id)
        now = ma.now_str()
        con.execute("BEGIN IMMEDIATE")
        try:
            before = _status_of(con, event, now)
            if before["status"] == "sent":
                raise HTTPException(409, "발송 완료된 행사는 문안·설정을 고칠 수 없습니다.")
            valid_before = {r["draft_id"] for r in before["rows"]
                            if r.get("a_status") and r["a_body_hash"] == r["body_hash"]}
            try:
                write(con, now)
            except sqlite3.OperationalError as e:
                raise HTTPException(503, f"설정 표를 쓰지 못했습니다 ({e}). 빈 DB는 python -m backend.db.init --db <경로>, 기준본은 python -m backend.db.build_base --db <경로> 로 만들고, 시연 DB는 python backend/db/reset_demo.py 로 되돌려 주세요.")
            # 명단이 업로드되지 않아 화면에서 무시하는 초안도 같이 다시 만들어 둠
            warnings = _rebuild(con, event, ma.load_rows(con, MAIL_TYPE, event_id))
            after = _status_of(con, event, now)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        invalidated = sum(r["draft_id"] in valid_before and r["a_body_hash"] != r["body_hash"] for r in after["rows"])
        out = output(con)
        out.update({"status": after["status"], "invalidatedCount": invalidated, "warnings": warnings})
        return out
    finally:
        con.close()


def _clean_mail(m):
    m = dict(m)
    m["survey_url"] = (m["survey_url"] or "").strip()
    m["slides_url"] = (m["slides_url"] or "").strip()
    return m


@router.get("/thanks/{event_id}/template")
def thanks_template(event_id: str):
    con = ma.open_db()
    try:
        _event(con, event_id)
        return _template_out(con, event_id)
    finally:
        con.close()


@router.post("/thanks/{event_id}/template")
def thanks_template_save(event_id: str, body: TemplateBody):
    text = {col: getattr(body, camel).replace("\r\n", "\n") for col, camel in TEXT_KEYS.items()}
    errors = bt.validate_text(text)
    con = ma.open_db()
    try:
        mail, _ = _mail_settings(con, event_id)
    finally:
        con.close()
    mail = _clean_mail(mail)
    links_given = body.slidesUrl is not None or body.surveyUrl is not None
    if body.slidesUrl is not None:
        mail["slides_url"] = body.slidesUrl.strip()
    if body.surveyUrl is not None:
        mail["survey_url"] = body.surveyUrl.strip()
    if links_given:
        errors += bt.validate_mail_settings(mail)
    if errors:
        raise HTTPException(400, " / ".join(errors))

    def write(con, now):
        con.execute(
            "INSERT INTO thanks_settings (event_id, subject_template, body_template, survey_ask_block,"
            " slides_url, survey_url, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(event_id) DO UPDATE SET subject_template = excluded.subject_template,"
            " body_template = excluded.body_template, survey_ask_block = excluded.survey_ask_block,"
            " slides_url = excluded.slides_url, survey_url = excluded.survey_url,"
            " updated_at = excluded.updated_at",
            [event_id, *[text[c] for c in TEXT_KEYS], mail["slides_url"], mail["survey_url"], now])
        if links_given:
            _write_mail_settings(con, event_id, mail, now)

    return _save_and_rebuild(event_id, write, lambda con: _template_out(con, event_id))


@router.post("/thanks/{event_id}/template/reset")
def thanks_template_reset(event_id: str):
    """문안만 template.txt 기본값으로 (자료·설문 설정은 그대로)."""
    return _save_and_rebuild(event_id, lambda con, now: con.execute(
        "DELETE FROM thanks_settings WHERE event_id = ?", [event_id]), lambda con: _template_out(con, event_id))


@router.get("/thanks/{event_id}/settings")
def thanks_settings_get(event_id: str):
    con = ma.open_db()
    try:
        _event(con, event_id)
        return _settings_out(con, event_id)
    finally:
        con.close()


@router.post("/thanks/{event_id}/settings")
def thanks_settings_save(event_id: str, body: MailSettingsBody):
    mail = _clean_mail({"survey_url": body.surveyUrl, "slides_url": body.slidesUrl,
                        "slides_shared": "Y" if body.slidesShared else "N", "unshared_reason": body.unsharedReason})
    errors = bt.validate_mail_settings(mail)
    if errors:
        raise HTTPException(400, " / ".join(errors))
    return _save_and_rebuild(event_id, lambda con, now: _write_mail_settings(con, event_id, mail, now),
                             lambda con: _settings_out(con, event_id))
