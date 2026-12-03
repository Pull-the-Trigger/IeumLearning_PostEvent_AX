"""데이터 관리 업로드 API: 03 발행글목록, 04 후속연락기록. 미리보기(저장 안 함) → 저장(같은 파일 다시 보냄).

01 참가자명단·02 설문 응답은 감사 메일 업로드 API(backend/app/uploads.py)를 그대로 씁니다.
같은 기록은 갱신, 없으면 추가합니다 (저장 규칙은 backend/db/event_data.py).
  발행 글     같은 번호(content_id)면 갱신
  연락 기록   파일에 ID 가 없어 (행사 ID, 이름, 회사, 연락일, 방법)이 같으면 메모·결과 갱신
오류가 한 행이라도 있으면 아무것도 저장하지 않습니다.
날짜가 기준일(today()) 뒤인 행(발행일·연락일)은 넣지 않고 미리보기·저장 결과의 futureRows 와 안내 줄로 알려 줍니다
(설문 응답 업로드와 같은 규칙). 연락일이 빈 연락 기록은 그대로 받습니다.
"""
import io
import re
from datetime import date

from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend.app import auto_analysis
from backend.app import mail_approvals as ma
from backend.app import upload_history as uh
from backend.app import upload_rows as ur
from backend.app import uploads as up
from backend.db import event_data as ed
from backend.db.conn import today

bp = ed.bp
router = APIRouter()

CONTENT_REQUIRED = {"content_id": "번호", "published_date": "발행일", "title": "제목"}
INTERACTION_REQUIRED = {"event_id": "행사 ID"}


def _read(reader, fname, data, required):
    """파일 → (행 목록, 열 변환, 없는 필수 열 이름)."""
    start = len(bp.errors)
    try:
        rows, columns = reader(io.BytesIO(data), fname)
    except Exception as e:  # 엑셀이 아니거나 깨진 파일
        raise HTTPException(400, f"엑셀 파일을 읽지 못했어요: {e}")
    finally:
        bp.take_errors(start)  # 쓰지 않는 열은 columns 에 나옴
    mapped = {f for f in columns.values() if f}
    return rows, columns, [label for col, label in required.items() if col not in mapped]


def _is_date(value):
    try:
        return len(value) == 10 and bool(date.fromisoformat(value))
    except ValueError:
        return False


def _future_warning(count, label, t):
    return f"{label}이 기준일({t.isoformat()}) 뒤인 {count}행은 넣지 않아요."


def _preview(fname, rows, columns, missing, errors, warnings, kinds, file_rows=None, future=0, block=None):
    unused = [c for c, f in columns.items() if not f]
    if unused:
        warnings = [f"쓰지 않는 열: {', '.join(unused)}", *warnings]
    errors = [*(f"{label} 열을 찾지 못했어요." for label in missing), *errors]
    if not errors and not rows:
        errors.append("저장할 수 있는 행이 없어요.")
    out = {"fileName": fname, "rowCount": len(rows) if file_rows is None else file_rows, "newRows": kinds.count("new"),
           "updatedRows": kinds.count("update"), "unchangedRows": kinds.count("same"), "futureRows": future,
           "columns": columns, "missingColumns": missing, "errors": errors, "warnings": warnings, "canSave": not errors}
    if block is not None:
        out["rowsPreview"] = ur.build(out["rowCount"], *block, savable=not errors)
    return out


CONTENT_LABELS = {"published_date": "발행일", "channel": "채널", "title": "제목", "topic": "주제", "audience": "대상 독자", "url": "링크"}
INTERACTION_LABELS = {"memo": "메모", "result": "결과"}


def _analyze_contents(con, fname, data):
    rows, columns, missing = _read(ed.content_rows, fname, data, CONTENT_REQUIRED)
    numbered = list(enumerate([r for r in rows if any(r.values())], start=2))   # (엑셀 줄, 행)
    errors, seen, skipped = [], set(), {}   # skipped: 줄 → 넣지 않는 이유들
    if not missing:
        for line, r in numbered:
            def bad(message, reason):
                errors.append(f"{line}행: {message}")
                skipped.setdefault(line, []).append(reason)
            if not r["content_id"]:
                bad("번호가 비었거나 숫자가 아니에요.", "번호가 비었거나 숫자가 아님")
            elif int(r["content_id"][1:]) > FILE_MAX_CONTENT_NUMBER:
                bad(f"번호는 {FILE_MAX_CONTENT_NUMBER} 이하로 적어 주세요 ({int(r['content_id'][1:])}). 101 부터는 화면에서 직접 등록한 글의 번호예요.",
                    f"번호가 {FILE_MAX_CONTENT_NUMBER} 보다 큼")
            elif r["content_id"] in seen:
                bad(f"번호가 두 번 나와요 ({r['content_id']}).", "번호가 앞에 이미 나옴")
            seen.add(r["content_id"])
            if not r["title"]:
                bad("제목이 비어 있어요.", "제목 빈 칸")
            if not r["published_date"] or not _is_date(r["published_date"]):
                bad("발행일은 2026-07-09 처럼 적어 주세요.", "발행일 형식이 맞지 않음")
    t, warnings, file_rows = today(), [], len(numbered)
    future = 0
    ok = not errors and not missing
    label = lambda r: f"{r['content_id']} {r['title']}".strip()
    new_items, changed_items, same, skip_items = [], [], 0, [
        {"line": line, "label": label(dict(r)) or "(빈 행)", "reason": " · ".join(skipped[line])} for line, r in numbered if line in skipped]
    if ok:   # 기준일 뒤 발행일(형식 검사를 통과한 값)은 넣지 않음
        later = [(line, r) for line, r in numbered if r["published_date"] > t.isoformat()]
        numbered = [(line, r) for line, r in numbered if r["published_date"] <= t.isoformat()]
        future = len(later)
        skip_items += [{"line": line, "label": label(r), "reason": f"발행일이 기준일({t.isoformat()}) 뒤"} for line, r in later]
        if future:
            warnings.append(_future_warning(future, "발행일", t))
    rows = [r for _, r in numbered]
    kinds = [kind for _, kind in ed.plan_contents(con, rows)] if ok else []
    if ok:
        have = {r["content_id"]: dict(r) for r in con.execute(f"SELECT {', '.join(ed.CONTENT_COLS)} FROM contents")}
        for (line, r), kind in zip(numbered, kinds):
            if kind == "new":
                new_items.append({"line": line, "label": label(r)})
            elif kind == "update":
                changed_items.append({"line": line, "label": label(r), "changes": ur.changes(have[r["content_id"]], r, CONTENT_LABELS)})
            else:
                same += 1
    return _preview(fname, rows, columns, missing, errors, warnings, kinds, file_rows, future,
                    block=(new_items, changed_items, same, skip_items) if not missing else None), rows


def _analyze_interactions(con, fname, data):
    rows, columns, missing = _read(ed.interaction_rows, fname, data, INTERACTION_REQUIRED)
    numbered = list(enumerate([r for r in rows if any(r.values())], start=2))
    errors, warnings, skipped = [], [], {}
    if not missing:
        for line, r in numbered:
            if not r["source_event_id"]:
                errors.append(f"{line}행: 행사 ID 가 비어 있어요.")
                skipped.setdefault(line, []).append("행사 ID 빈 칸")
            if r["contact_date"] and not _is_date(r["contact_date"]):
                errors.append(f"{line}행: 연락일은 2026-07-09 처럼 적어 주세요: {r['contact_date']}")
                skipped.setdefault(line, []).append("연락일 형식이 맞지 않음")
    ok = not errors and not missing
    t, file_rows, future = today(), len(numbered), 0
    label = lambda r: " · ".join(x for x in (r["source_event_id"], r["name"], r["company"], r["contact_date"]) if x) or "(빈 행)"
    skip_items = [{"line": line, "label": label(r), "reason": " · ".join(skipped[line])} for line, r in numbered if line in skipped]
    if ok:   # 기준일 뒤 연락일은 넣지 않음 (연락일이 빈 기록은 그대로)
        later = [(line, r) for line, r in numbered if r["contact_date"] and r["contact_date"] > t.isoformat()]
        numbered = [(line, r) for line, r in numbered if not r["contact_date"] or r["contact_date"] <= t.isoformat()]
        future = len(later)
        skip_items += [{"line": line, "label": label(r), "reason": f"연락일이 기준일({t.isoformat()}) 뒤"} for line, r in later]
        if future:
            warnings.append(_future_warning(future, "연락일", t))
    rows = [r for _, r in numbered]
    plans = ed.plan_interactions(con, rows) if ok else []
    kinds = [kind for _, kind, _ in plans]
    new_items, changed_items, same = [], [], 0
    if ok:
        have = {r["interaction_id"]: dict(r) for r in con.execute("SELECT interaction_id, memo, result FROM interactions")}
        for (line, r), (_, kind, old_id) in zip(numbered, plans):
            if kind == "new":
                new_items.append({"line": line, "label": label(r)})
            elif kind == "update":
                changed_items.append({"line": line, "label": label(r), "changes": ur.changes(have[old_id], r, INTERACTION_LABELS)})
            else:
                same += 1
    linked = 0
    if ok:
        index = ed.participants(con)
        linked = sum(bool(bp.match_participant(index, r["source_event_id"], r["name"], r["company"])[0]) for r in rows)
        known = {r[0] for r in con.execute("SELECT event_id FROM events")}
        unknown = sorted({r["source_event_id"] for r in rows} - known)
        if unknown:
            warnings.append(f"아직 등록되지 않은 행사({', '.join(unknown)})의 기록은 저장해 두고, 행사를 등록하면 연결해요.")
        if len(rows) > linked:
            warnings.append(f"참석 명단에서 한 사람으로 찾지 못한 {len(rows) - linked}건은 고객 연결 없이 저장해요"
                            " (명단을 업로드하면 다시 찾아요).")
    preview = _preview(fname, rows, columns, missing, errors, warnings, kinds, file_rows, future,
                       block=(new_items, changed_items, same, skip_items) if not missing else None)
    return {**preview, "linkedRows": linked, "unlinkedRows": len(rows) - linked if ok else 0}, rows


def _run_preview(analyze, file):
    fname, data = up._read_upload(file)
    con = ma.open_db()
    try:
        return analyze(con, fname, data)[0]
    finally:
        con.close()


def _run_save(analyze, save, file, kind):
    fname, data = up._read_upload(file)
    con = ma.open_db()
    try:
        def work():
            preview, rows = analyze(con, fname, data)
            if preview["errors"]:
                raise HTTPException(400, " / ".join(preview["errors"]))
            save(con, rows)
            uh.record(con, kind, fname, preview["rowCount"], new=preview["newRows"], changed=preview["updatedRows"],
                      same=preview["unchangedRows"], skipped=preview["futureRows"], now=ma.now_str())
            return preview

        return up._transaction(con, work)
    finally:
        con.close()


@router.post("/contents/upload/preview")
def contents_preview(file: UploadFile = File(...)):
    return _run_preview(_analyze_contents, file)


@router.post("/contents/upload")
def contents_save(file: UploadFile = File(...)):
    saved = _run_save(_analyze_contents, ed.upsert_contents, file, "contents")
    return {**saved, "autoAnalysis": auto_analysis.after_save()}


@router.post("/interactions/upload/preview")
def interactions_preview(file: UploadFile = File(...)):
    return _run_preview(_analyze_interactions, file)


@router.post("/interactions/upload")
def interactions_save(file: UploadFile = File(...)):
    saved = _run_save(_analyze_interactions, ed.upsert_interactions, file, "interactions")
    return {**saved, "autoAnalysis": auto_analysis.after_save(keywords=False)}


# ---- 발행 글 한 건 (화면에서 직접 등록) ----

class ContentBody(BaseModel):
    publishedDate: str
    channel: Optional[str] = None
    title: str
    topic: Optional[str] = None
    audience: Optional[str] = None
    url: Optional[str] = None


FILE_MAX_CONTENT_NUMBER = 100   # 03 파일의 번호는 1~100 (C001~C100). 화면에서 직접 등록한 글은 101부터 (C101~)


def next_content_id(con):
    """직접 등록한 글의 다음 번호: 직접 등록한 글(C101~) 중 최대값 + 1, 없으면 C101. 03 파일 번호와 겹치지 않음."""
    numbers = [int(m.group(1)) for (i,) in con.execute("SELECT content_id FROM contents") if (m := re.fullmatch(r"C(\d+)", i))]
    return f"C{max([n for n in numbers if n > FILE_MAX_CONTENT_NUMBER], default=FILE_MAX_CONTENT_NUMBER) + 1:03d}"


@router.post("/contents")
def content_create(body: ContentBody):
    """03 업로드와 같은 표·같은 규칙. 콘텐츠 ID 는 서버가 정함 (C101 부터, 03 파일 번호 1~100 과 겹치지 않음). 기준일 뒤 발행일은 받지 않음.
    저장 뒤 업로드와 같은 자동 실행(뉴스레터 키워드 후보 다시 만들기 등)을 함."""
    clean = lambda v: (v or "").strip() or None
    title, day, url, t = clean(body.title), body.publishedDate.strip(), clean(body.url), today()
    if not title:
        raise HTTPException(400, "제목을 적어 주세요.")
    if not _is_date(day):
        raise HTTPException(400, "발행일은 2026-07-09 처럼 적어 주세요.")
    if day > t.isoformat():
        raise HTTPException(400, f"발행일이 기준일({t.isoformat()}) 뒤예요.")
    if url and not re.match(r"https?://\S+$", url):
        raise HTTPException(400, "링크는 http:// 또는 https:// 로 시작하는 주소로 적어 주세요.")
    con = ma.open_db()
    try:
        def work():
            row = {"content_id": next_content_id(con), "published_date": day, "channel": clean(body.channel), "title": title,
                   "topic": clean(body.topic), "audience": clean(body.audience), "url": url}
            ed.upsert_contents(con, [row])
            return row["content_id"]

        content_id = up._transaction(con, work)
    finally:
        con.close()
    return {"contentId": content_id, "autoAnalysis": auto_analysis.after_save()}


# ---- 후속 연락 기록 한 건 (화면에서 직접 등록) ----

class InteractionBody(BaseModel):
    eventId: str
    email: str                       # 그 행사 참가자 (이름·회사는 명단에서 가져옴)
    contactDate: str
    method: Optional[str] = None
    memo: str
    result: Optional[str] = None


@router.post("/interactions")
def interaction_create(body: InteractionBody):
    """04 업로드와 같은 표·같은 규칙(INTERACTION_KEY 가 같으면 메모·결과 갱신). 기준일 뒤 연락일은 받지 않음.
    고른 참가자의 이메일을 그 기록에 연결해 둠 (동명이인이어도 이름·회사 매칭에 기대지 않음)."""
    eid, email = body.eventId.strip(), ma.norm_email(body.email)
    clean = lambda v: (v or "").strip() or None
    memo, method, result, day = clean(body.memo), clean(body.method), clean(body.result), body.contactDate.strip()
    t = today()
    con = ma.open_db()
    try:
        def work():
            if not con.execute("SELECT 1 FROM events WHERE event_id = ?", [eid]).fetchone():
                raise HTTPException(400, f"등록되지 않은 행사예요 ({eid}).")
            person = con.execute("SELECT name, company FROM participation WHERE event_id = ? AND email = ? AND is_test = 0",
                                 [eid, email]).fetchone()
            if person is None:
                raise HTTPException(400, f"{eid} 참가자가 아니에요. 참가자 명단에 있는 사람을 골라 주세요.")
            if not memo:
                raise HTTPException(400, "연락 내용·메모를 적어 주세요.")
            if not _is_date(day):
                raise HTTPException(400, "연락일은 2026-07-09 처럼 적어 주세요.")
            if day > t.isoformat():
                raise HTTPException(400, f"연락일이 기준일({t.isoformat()}) 뒤예요.")
            row = {"source_event_id": eid, "name": person["name"], "company": person["company"], "contact_date": day,
                   "method": method, "memo": memo, "result": result}
            saved = ed.upsert_interactions(con, [row])
            interaction_id = saved["ids"][0]
            con.execute("UPDATE interactions SET email = ? WHERE interaction_id = ? AND email IS NULL", [email, interaction_id])
            return interaction_id, saved["new"] == 1

        interaction_id, created = up._transaction(con, work)
    finally:
        con.close()
    return {"id": interaction_id, "created": created, "autoAnalysis": auto_analysis.after_save(keywords=False)}
