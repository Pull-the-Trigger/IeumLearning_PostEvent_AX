"""감사 메일 화면의 데이터 넣기 API: 참석 명단 업로드 · 설문 응답 파일 업로드 · 설문 응답 시트 가져오기(시뮬레이션).

모두 행사 하나 단위이고, 미리보기(저장 안 함)와 저장 두 단계입니다. 저장 때는 같은 파일을 다시 보냅니다(서버에 임시 저장 안 함).
파일은 multipart/form-data 의 file 칸 (python-multipart 필요, backend/requirements.txt).

정제·정규화는 backend/data/build_profile.py, DB 반영은 backend/db/event_data.py 를 씁니다.
저장하면 그 행사 감사 메일 초안을 DB 기준으로 다시 맞추고(event_data.sync_thanks_drafts) 바뀐 사람만 승인 무효.
발송 완료 행사(원본 기록 포함)의 초안은 바꾸지 않습니다.

설문 응답 시트 연결은 시뮬레이션입니다. 실제 구글에 연결하지 않고, 가져오기는 원본
data/raw/02_만족도설문_문항과응답.xlsx 에서 그 행사·기준일까지의 응답 중 아직 DB 에 없는 것만 넣습니다.
"""
import glob
import io
import os
import unicodedata
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend.app import auto_analysis
from backend.app import mail_approvals as ma
from backend.app import thanks as th
from backend.app import upload_history as uh
from backend.app import upload_rows as ur
from backend.db import event_data as ed
from backend.db.conn import ROOT, today
from backend.thanks_mail import build_thanks as bt

bp = ed.bp
router = APIRouter()
MAX_BYTES = 5 * 1024 * 1024
SURVEY_SOURCE_GLOB = str(ROOT / "data" / "raw" / "02_*.xlsx")   # 시뮬레이션 원본 (구글 응답 시트 대신)
REQUIRED_LABELS = {"email": "이메일", "name": "이름", "attended": "출석"}
ATTENDANCE_LABELS = {"name": "이름", "company": "회사", "title": "직함", "attended": "참석", "consent": "수신 동의",
                     "pre_question": "사전 질문", "note": "비고"}


class SyncSettingsBody(BaseModel):
    connected: bool
    sheetUrl: Optional[str] = None


# ---- 공통 ----

def _read_upload(file):
    fname = unicodedata.normalize("NFC", os.path.basename(file.filename or ""))
    if not fname.lower().endswith(".xlsx"):
        raise HTTPException(400, f"엑셀(.xlsx) 파일만 업로드할 수 있어요: {fname or '(이름 없음)'}")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "파일이 5MB 보다 커요.")
    if not data:
        raise HTTPException(400, "빈 파일이에요.")
    return fname, data


def _event(con, event_id):
    ev = con.execute(f"SELECT {th.EVENT_COLS} FROM events WHERE event_id = ?", [event_id]).fetchone()
    if ev is None:
        raise HTTPException(404, f"행사 {event_id} 가 없어요.")
    return dict(ev)


def _guard_after_event(ev, t):
    if ev["event_date"] and ev["event_date"] > t.isoformat():
        raise HTTPException(409, f"아직 행사 전이에요 (행사일 {ev['event_date']}, 기준일 {t.isoformat()}).")


def _status(con, ev, now):
    s = th._status_of(con, ev, now)
    return {"status": s["status"], "draftCount": s["draftCount"], "phase": s["phase"]}


def _attendees(con, event_id):
    return {r[0] for r in con.execute(
        "SELECT email FROM participation WHERE event_id = ? AND attended = 'Y' AND is_test = 0", [event_id])}


def _transaction(con, fn):
    con.execute("BEGIN IMMEDIATE")
    try:
        out = fn()
        con.execute("COMMIT")
        return out
    except BaseException:
        con.execute("ROLLBACK")
        raise


def _drafts_out(d):
    return {"created": d["created"], "updated": d["updated"], "removed": d["removed"],
            "surveyAskRemoved": d["askRemoved"], "invalidated": d["invalidated"], "frozen": d["frozen"]}


# ---- 참석 명단 ----

def _analyze_attendance(con, ev, fname, data):
    """파일 → (미리보기, 저장할 행). 저장 안 함."""
    eid = ev["event_id"]
    errors, warnings = [], []
    cfg = bt.read_config()
    if eid in cfg.get("exclude_events", []) or eid in bp.MAP["test_events"]:
        errors.append(f"{eid} 는 감사 메일을 만들지 않는 행사(테스트·제외)예요.")
    fid = bp.file_event_id(fname)
    if fid is None:
        warnings.append(f"파일 이름에 행사 ID가 없어서 {eid} 명단으로 봐요.")
    elif fid != eid:
        errors.append(f"다른 행사({fid})의 명단 파일이에요. {eid} 명단 파일을 업로드해 주세요.")

    start = len(bp.errors)
    try:
        recs, steps, _ = bp.parse_participation_file(io.BytesIO(data), fname, eid)
    except Exception as e:  # 엑셀이 아니거나 깨진 파일
        bp.take_errors(start)
        raise HTTPException(400, f"엑셀 파일을 읽지 못했어요: {e}")
    file_errors = bp.take_errors(start)

    columns = {col: field for col, (field, _) in steps.items()}
    mapped = {f for f in columns.values() if f and f != "(무시)"}
    missing_cols = [label for f, label in REQUIRED_LABELS.items() if f not in mapped]
    for label in missing_cols:
        errors.append(f"{label} 열을 찾지 못했어요.")
    # 열별 문제(row 없음)는 warnings 에 넣지 않음: 열 변환 결과(columns)에 그대로 나와서 중복
    for e in file_errors:
        if e["row"] is not None and e["reason"].startswith("값 사전에 없는 값"):
            warnings.append(f"{e['row']}행 [{e['column']}]: {e['reason']}")

    valid, seen, missing, dup, skipped = [], set(), 0, 0, []
    for r in recs:
        if not r["email"] or not r["name"] or not r["attended"]:
            missing += 1
            blanks = [label for key, label in REQUIRED_LABELS.items() if not r[key]]
            skipped.append({"line": r["source_row"], "label": r["name"] or r["email"] or "(빈 행)",
                            "reason": f"{' · '.join(blanks)} 빈 칸"})
            continue
        if r["email"] in seen:
            dup += 1
            skipped.append({"line": r["source_row"], "label": r["name"], "reason": "같은 이메일이 앞에 이미 나옴 (첫 행만 저장)"})
            continue
        seen.add(r["email"])
        valid.append(r)
    if missing:
        warnings.append(f"이메일·이름·출석 중 빈 칸이 있는 {missing}행은 빼고 저장해요.")
    if dup:
        warnings.append(f"같은 이메일이 두 번 이상 나온 {dup}행은 첫 행만 저장해요.")
    if mapped >= set(REQUIRED_LABELS) and not valid:
        errors.append("저장할 수 있는 행이 없어요.")

    known = {r[0] for r in con.execute("SELECT email FROM customers")}
    # 지금 이 행사 명단과 이메일로 비교: 새로 들어옴 / 바뀜 / 그대로. 새 파일에 없는 사람은 명단을 바꿔 저장하므로 빠짐
    have = {r["email"]: dict(r) for r in con.execute(
        "SELECT email, name, company, title, attended, consent, pre_question, note FROM participation WHERE event_id = ?", [eid])}
    new_items, changed_items, same = [], [], 0
    for r in valid:
        old = have.get(r["email"])
        item = {"line": r["source_row"], "label": r["name"]}
        diff = ur.changes(old, r, ATTENDANCE_LABELS) if old else []
        if old is None:
            new_items.append(item)
        elif diff:
            changed_items.append({**item, "changes": diff})
        else:
            same += 1
    dropped = len(have.keys() - {r["email"] for r in valid})
    if dropped:
        warnings.append(f"파일에 없는 기존 참가자 {dropped}명은 명단에서 빠져요.")
    preview = {
        "eventId": eid, "fileName": fname, "fileEventId": fid, "rowCount": len(recs), "validRows": len(valid),
        "attendedCount": sum(r["attended"] == "Y" for r in valid),
        "consentCount": sum(r["consent"] == "Y" for r in valid),
        "newPeople": sum(r["email"] not in known for r in valid),
        "columns": columns, "missingColumns": missing_cols, "errors": errors, "warnings": warnings, "canSave": not errors,
    }
    preview["rowsPreview"] = ur.build(len(recs), new_items, changed_items, same, skipped, savable=not errors)
    return preview, valid


@router.post("/thanks/{event_id}/attendance/preview")
def attendance_preview(event_id: str, file: UploadFile = File(...)):
    fname, data = _read_upload(file)
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        preview, _ = _analyze_attendance(con, ev, fname, data)
        if ev["event_date"] and ev["event_date"] > today().isoformat():
            preview["errors"].append(f"아직 행사 전이에요 (행사일 {ev['event_date']}). 행사가 끝난 뒤 업로드해 주세요.")
            preview["canSave"] = False
        return preview
    finally:
        con.close()


@router.post("/thanks/{event_id}/attendance")
def attendance_save(event_id: str, file: UploadFile = File(...)):
    fname, data = _read_upload(file)
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        t, now = today(), ma.now_str()
        _guard_after_event(ev, t)
        preview, rows = _analyze_attendance(con, ev, fname, data)
        if preview["errors"]:
            raise HTTPException(400, " / ".join(preview["errors"]))

        def work():
            ed.replace_event_participation(con, event_id, rows)
            ed.update_event_counts(con, event_id)
            ed.refresh_survey_matched(con)
            ed.link_interactions(con, event_id)   # 명단보다 먼저 들어온 후속 연락 기록 연결
            cur = con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                              " VALUES (?, 'attendance', ?, ?, ?, 'upload')", [event_id, fname, preview["rowCount"], now])
            rp = preview["rowsPreview"]
            uh.record(con, "attendance", fname, preview["rowCount"], event_id=event_id, new=rp["newRows"],
                      changed=rp["changedRows"], same=rp["sameRows"], skipped=rp["skippedRows"], now=now)
            return cur.lastrowid, ed.sync_thanks_drafts(con, event_id, t, now)

        upload_id, drafts = _transaction(con, work)
        if drafts["frozen"]:
            preview["warnings"].append("감사 메일이 이미 발송된 행사라 명단만 저장하고 초안은 바꾸지 않았어요.")
        return {**preview, "uploadId": upload_id, "uploadedAt": now, "drafts": _drafts_out(drafts),
                **_status(con, ev, now), "autoAnalysis": auto_analysis.after_save(questions_event_id=event_id)}
    finally:
        con.close()


# ---- 설문 응답 (파일 업로드 · 시트 가져오기 공통) ----

def _survey_candidates(con, eid, rows, t):
    """원본 응답 행 → 이 행사·기준일까지 중 아직 없는 응답. (새 응답, 집계)."""
    mine = [r for r in rows if r.get("event_id") == eid]
    future = [r for r in mine if not r.get("response_date") or r["response_date"] > t.isoformat()]
    usable = [r for r in mine if r not in future]
    prepared, unknown = ed.prepare_surveys(con, usable)
    have = ed.existing_survey_keys(con)
    new, dup = [], 0
    for r in prepared:
        k = ed.survey_key(r)
        if k in have:
            dup += 1
            continue
        have.add(k)
        new.append(r)
    attendees = _attendees(con, eid)
    stats = {"eventRows": len(mine), "otherEventRows": len(rows) - len(mine), "futureRows": len(future),
             "duplicateRows": dup, "newRows": len(new), "unknownEmailRows": unknown,
             "linkedAttendees": sum(1 for r in new if r["email"] in attendees)}
    return new, stats


def _apply_surveys(con, eid, new, t, now):
    added = ed.insert_new_surveys(con, new)
    ed.refresh_survey_matched(con)
    return added, ed.sync_thanks_drafts(con, eid, t, now)


def _response_count(con, eid, t):
    return con.execute("SELECT COUNT(*) FROM surveys WHERE event_id = ? AND response_date <= ?",
                       [eid, t.isoformat()]).fetchone()[0]


def _analyze_survey_file(con, ev, fname, data, t):
    errors, warnings = [], []
    start = len(bp.errors)
    try:
        rows = bp.parse_surveys_file(io.BytesIO(data), fname)
    except ValueError as e:  # '응답' 시트 없음 등
        bp.take_errors(start)
        raise HTTPException(400, f"설문 파일을 읽지 못했어요 ('응답' 시트가 있어야 해요): {e}")
    except Exception as e:
        bp.take_errors(start)
        raise HTTPException(400, f"엑셀 파일을 읽지 못했어요: {e}")
    for e in bp.take_errors(start):
        warnings.append(f"{e['row']}행 [{e['column']}]: {e['reason']}" if e["row"] else
                        f"'{e['column']}' 열은 쓰지 않아요 ({e['reason']}).")
    if not any(r.get("event_id") for r in rows):
        errors.append("행사 ID 열을 찾지 못했어요.")
    if not any(r.get("response_date") for r in rows):
        errors.append("응답일 열을 찾지 못했어요.")
    new, stats = _survey_candidates(con, ev["event_id"], rows, t)
    if not errors and not stats["eventRows"]:
        errors.append(f"이 파일에 {ev['event_id']} 응답이 없어요.")
    if stats["otherEventRows"]:
        warnings.append(f"다른 행사 응답 {stats['otherEventRows']}행은 넣지 않아요.")
    if stats["futureRows"]:
        warnings.append(f"응답일이 기준일({t.isoformat()}) 뒤이거나 비어 있는 {stats['futureRows']}행은 넣지 않아요.")
    if stats["unknownEmailRows"]:
        warnings.append(f"명단에 없는 이메일 {stats['unknownEmailRows']}건은 이메일 없이(익명) 넣어요.")
    preview = {"eventId": ev["event_id"], "fileName": fname, "rowCount": len(rows), **stats,
               "errors": errors, "warnings": warnings, "canSave": not errors}
    return preview, new


@router.post("/thanks/{event_id}/surveys/preview")
def survey_file_preview(event_id: str, file: UploadFile = File(...)):
    fname, data = _read_upload(file)
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        preview, _ = _analyze_survey_file(con, ev, fname, data, today())
        if ev["event_date"] and ev["event_date"] > today().isoformat():
            preview["errors"].append(f"아직 행사 전이에요 (행사일 {ev['event_date']}). 행사가 끝난 뒤 업로드해 주세요.")
            preview["canSave"] = False
        return preview
    finally:
        con.close()


@router.post("/thanks/{event_id}/surveys")
def survey_file_save(event_id: str, file: UploadFile = File(...)):
    fname, data = _read_upload(file)
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        t, now = today(), ma.now_str()
        _guard_after_event(ev, t)

        def work():
            preview, new = _analyze_survey_file(con, ev, fname, data, t)
            if preview["errors"]:
                raise HTTPException(400, " / ".join(preview["errors"]))
            added, drafts = _apply_surveys(con, event_id, new, t, now)
            con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                        " VALUES (?, 'survey', ?, ?, ?, 'upload')", [event_id, fname, preview["eventRows"], now])
            uh.record(con, "survey", fname, preview["eventRows"], event_id=event_id, new=preview["newRows"],
                      same=preview["duplicateRows"], skipped=preview["futureRows"] + preview["otherEventRows"], now=now)
            return preview, added, drafts

        preview, added, drafts = _transaction(con, work)
        return {**preview, "newResponses": len(added), "surveyAskRemoved": drafts["askRemoved"],
                "invalidatedCount": drafts["invalidated"], "drafts": _drafts_out(drafts),
                "responseCount": _response_count(con, event_id, t), **_status(con, ev, now),
                "autoAnalysis": auto_analysis.after_save()}
    finally:
        con.close()


# ---- 설문 응답 시트 연결 (시뮬레이션) ----

def _connection(con, event_id):
    try:
        r = con.execute("SELECT * FROM survey_connections WHERE event_id = ?", [event_id]).fetchone()
    except Exception:
        raise HTTPException(503, "survey_connections 표가 없어요. 빈 DB는 python -m backend.db.init --db <경로>, 기준본은 python -m backend.db.build_base --db <경로> 로 만들고, 시연 DB는 python backend/db/reset_demo.py 로 되돌려 주세요.")
    return dict(r) if r else None


def _sync_out(con, event_id, t):
    c = _connection(con, event_id) or {}
    return {"eventId": event_id, "connected": c.get("connected") == "Y", "sheetUrl": c.get("sheet_url"),
            "connectedAt": c.get("connected_at"), "lastSyncedAt": c.get("last_synced_at"),
            "lastNewCount": c.get("last_new_count"), "responseCount": _response_count(con, event_id, t),
            "source": "simulation"}


@router.get("/thanks/{event_id}/survey-sync")
def survey_sync_get(event_id: str):
    con = ma.open_db()
    try:
        _event(con, event_id)
        return _sync_out(con, event_id, today())
    finally:
        con.close()


@router.post("/thanks/{event_id}/survey-sync")
def survey_sync_save(event_id: str, body: SyncSettingsBody):
    url = (body.sheetUrl or "").strip()
    if body.connected and not url:
        raise HTTPException(400, "연결하려면 응답 시트 주소가 있어야 해요.")
    if url and not bt.URL_RE.fullmatch(url):
        raise HTTPException(400, f"응답 시트 주소는 http:// 또는 https:// 로 시작하고 공백·'@'가 없어야 해요: {url}")
    con = ma.open_db()
    try:
        _event(con, event_id)
        now = ma.now_str()
        old = _connection(con, event_id) or {}
        connected_at = (old.get("connected_at") if old.get("connected") == "Y" else now) if body.connected else None
        con.execute(
            "INSERT INTO survey_connections (event_id, connected, sheet_url, connected_at, last_synced_at, last_new_count,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(event_id) DO UPDATE SET connected = excluded.connected,"
            " sheet_url = excluded.sheet_url, connected_at = excluded.connected_at, updated_at = excluded.updated_at",
            [event_id, "Y" if body.connected else "N", url or None, connected_at,
             old.get("last_synced_at"), old.get("last_new_count"), now])
        return _sync_out(con, event_id, today())
    finally:
        con.close()


@router.post("/thanks/{event_id}/survey-sync/pull")
def survey_sync_pull(event_id: str):
    con = ma.open_db()
    try:
        ev = _event(con, event_id)
        t, now = today(), ma.now_str()
        c = _connection(con, event_id)
        if not c or c["connected"] != "Y":
            raise HTTPException(409, "설문 응답 시트가 연결되지 않았어요. 먼저 연결해 주세요.")
        _guard_after_event(ev, t)
        paths = sorted(glob.glob(SURVEY_SOURCE_GLOB))
        if not paths:
            raise HTTPException(503, "시뮬레이션 원본(data/raw/02_*.xlsx)이 없어요.")
        start = len(bp.errors)
        rows = bp.parse_surveys_file(paths[0], os.path.basename(paths[0]))
        bp.take_errors(start)

        def work():
            new, stats = _survey_candidates(con, event_id, rows, t)
            added, drafts = _apply_surveys(con, event_id, new, t, now)
            con.execute("UPDATE survey_connections SET last_synced_at = ?, last_new_count = ?, updated_at = ?"
                        " WHERE event_id = ?", [now, len(added), now, event_id])
            return stats, added, drafts

        stats, added, drafts = _transaction(con, work)
        auto = auto_analysis.after_save() if added else {"lines": [], "failed": False}
        return {"eventId": event_id, "newResponses": len(added), "linkedAttendees": stats["linkedAttendees"],
                "surveyAskRemoved": drafts["askRemoved"], "invalidatedCount": drafts["invalidated"],
                "draftsFrozen": drafts["frozen"], "lastSyncedAt": now,
                "responseCount": _response_count(con, event_id, t), **_status(con, ev, now), "autoAnalysis": auto}
    finally:
        con.close()
