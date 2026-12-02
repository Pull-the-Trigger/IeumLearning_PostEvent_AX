"""행사 데이터 반영 공통 함수 (참석 명단 업로드 · 설문 응답 가져오기 · load.py 가 같이 씀).

- replace_event_participation  그 행사 참석 명단 교체 + 사람(customers)·회사(companies) 갱신
- update_event_counts          events 신청·참석 인원을 participation 에서 다시 계산
- refresh_survey_matched       surveys.matched (이메일이 참가자 명단에 있는지) 다시 계산
- insert_new_surveys           아직 없는 설문 응답만 추가 (중복 판정 = survey_key)
- upsert_event                 행사 한 건 등록·갱신 + 행사별 기본 설정·인원·연락 기록·초안 맞춤
- seed_mail_settings           행사별 자료·설문 기본 설정 (load.py 와 같이 씀)
- content_rows · interaction_rows  03·04 파일 → 저장할 행 (업로드 API 가 씀)
- upsert_contents · upsert_interactions  같은 기록은 갱신, 없으면 추가
- link_interactions            나중에 등록된 행사·명단에 연락 기록 연결 (load.py 와 같은 규칙)
- sync_thanks_drafts           그 행사 감사 메일 초안을 DB 기준으로 다시 맞춤 (바뀐 사람만 승인 무효)
- ensure_schema                기존 DB 에 새 표·칸 추가 (서버 시작·load.py 때, 분석·영업·뉴스레터 표 + 지난 호 포함)

정제·정규화는 backend/data/build_profile.py 함수를 그대로 씁니다. 트랜잭션은 부르는 쪽이 관리합니다.
"""
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "backend" / "data"):  # build_profile 이 classify_industry 를 바로 import 함
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import build_profile as bp  # noqa: E402
from backend.db.conn import now  # noqa: E402
from backend.thanks_mail import build_thanks as bt  # noqa: E402

RECORD_SENT_PATH = ROOT / "backend" / "app" / "personal_mail_config.json"

PART_COLS = bp.PARTICIPATION_COLS
CUSTOMER_COLS = ["email", "name", "company", "company_key", "title", "consent", "first_event_id", "last_event_id"]
SURVEY_COLS = ["survey_id", "event_id", "response_date", "q1_satisfaction", "q2_helpfulness", "q3_recommend",
               "q4_helpful_content", "q5_wanted_topic", "q6_adoption", "q7_contact_wish", "email", "matched"]
KEY_COLS = SURVEY_COLS[1:11]  # survey_id·matched 를 뺀 응답 내용


def _events_df(con):
    return pd.DataFrame([dict(r) for r in con.execute("SELECT event_id, event_date FROM events")],
                        columns=["event_id", "event_date"])


def _nan_to_none(v):
    return None if bp.is_blank(v) else v


# ---- 참석 명단 ----

def replace_event_participation(con, event_id, rows):
    """그 행사 participation 을 rows 로 교체. rows 사람과 원래 있던 사람의 customers 를 최근 행사 기준으로 다시 계산,
    없는 회사는 companies 에 추가 (산업군은 확정 사전·지난 LLM 결과만, 새로 LLM 호출 안 함)."""
    old = {r[0] for r in con.execute("SELECT email FROM participation WHERE event_id = ?", [event_id])}
    new = [{c: r.get(c) for c in PART_COLS} for r in rows]
    emails = old | {r["email"] for r in new}
    marks = ",".join("?" * len(emails)) or "''"
    others = [dict(r) for r in con.execute(
        f"SELECT {', '.join(PART_COLS)} FROM participation WHERE event_id != ? AND is_test = 0 AND email IN ({marks})",
        [event_id, *emails])]
    combined = pd.DataFrame(others + [r for r in new if not r["is_test"]], columns=PART_COLS)
    if len(combined):
        cust = bp.build_customers(combined, _events_df(con))
        have = {r[0] for r in con.execute("SELECT company_key FROM companies")}
        need = cust[cust["company_key"].notna() & ~cust["company_key"].isin(have)]
        if len(need):
            start = len(bp.errors)
            comp = bp.build_companies(combined, need, bp.ci.load_ksic(), classify=False)
            bp.take_errors(start)
            for r in bp.records(comp):
                con.execute("INSERT OR IGNORE INTO companies (company_key, company_name, domain, industry_major,"
                            " industry_mid, industry_source) VALUES (?, ?, ?, ?, ?, ?)",
                            [r["company_key"], r["company_name"], r["domain"], r["industry_major"],
                             r["industry_mid"], r["industry_source"]])
        for r in bp.records(cust):
            con.execute(
                f"INSERT INTO customers ({', '.join(CUSTOMER_COLS)}) VALUES ({', '.join('?' * len(CUSTOMER_COLS))})"
                " ON CONFLICT(email) DO UPDATE SET name = excluded.name, company = excluded.company,"
                " company_key = excluded.company_key, title = excluded.title, consent = excluded.consent,"
                " first_event_id = excluded.first_event_id, last_event_id = excluded.last_event_id",
                [_nan_to_none(r[c]) for c in CUSTOMER_COLS])
    con.execute("DELETE FROM participation WHERE event_id = ?", [event_id])
    con.executemany(f"INSERT INTO participation ({', '.join(PART_COLS)}) VALUES ({', '.join('?' * len(PART_COLS))})",
                    [[int(r[c]) if c == "is_test" else r[c] for c in PART_COLS] for r in new])


def update_event_counts(con, event_id):
    con.execute("UPDATE events SET applied_count = (SELECT COUNT(*) FROM participation WHERE event_id = ?),"
                " attended_count = (SELECT COUNT(*) FROM participation WHERE event_id = ? AND attended = 'Y')"
                " WHERE event_id = ?", [event_id, event_id, event_id])


# ---- 행사 ----

def record_sent_seed():
    """맞춤 메일을 '기존 발송 기록'으로 발송 완료 처리하는 행사의 처음 값 (backend/app/personal_mail_config.json record_sent).
    event_mail_settings 에 처음 넣을 때만 씀. 그 뒤로는 DB 값(personal_mail_record_sent)이 기준."""
    try:
        return set(json.loads(RECORD_SENT_PATH.read_text(encoding="utf-8")).get("record_sent", []))
    except FileNotFoundError:
        return set()


def seed_mail_settings(con, event_ids, now):
    """event_mail_settings 에 행이 없는 행사만 기본값으로 넣음 (thanks_settings 에 링크가 있으면 그 값). 넣은 행사 목록.
    config.json links 에 없는 행사(새 행사)도 빈 링크 행을 만듦. 링크를 넣기 전에는 감사 메일을 승인할 수 없음."""
    record_sent = record_sent_seed()
    exclude = set(bt.read_config().get("exclude_events", []))
    added = []
    for eid in event_ids:
        if eid in exclude or bt.saved_mail_settings(con, eid):
            continue
        m = bt.default_mail_settings(eid)
        old = bt.saved_text(con, eid)
        if old:
            m["survey_url"], m["slides_url"] = old["survey_url"] or m["survey_url"], old["slides_url"] or m["slides_url"]
        con.execute("INSERT INTO event_mail_settings (event_id, survey_url, slides_url, slides_shared, unshared_reason,"
                    " updated_at, personal_mail_record_sent) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [eid, m["survey_url"], m["slides_url"], m["slides_shared"], m["unshared_reason"], now,
                     "Y" if eid in record_sent else "N"])
        added.append(eid)
    return added


def event_change(con, event):
    """'new' | 'update' | 'same'. event = events 열 이름 dict (event_id + 바꿀 열만)."""
    cols = list(event)
    old = con.execute(f"SELECT {', '.join(cols)} FROM events WHERE event_id = ?", [event["event_id"]]).fetchone()
    if old is None:
        return "new"
    return "same" if all(old[c] == event[c] for c in cols) else "update"


def upsert_event(con, event, t, now):
    """행사 한 건. 같은 ID 는 준 열만 갱신, 없으면 추가 (REPLACE 는 자식 행 외래 키 때문에 안 씀).
    저장 뒤: 명단이 있으면 신청·참석 인원을 명단 기준으로, 행사별 자료·설문 기본 설정, 연락 기록 연결, 감사 메일 초안 맞춤."""
    kind = event_change(con, event)
    eid = event["event_id"]
    cols = list(event)
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "event_id")
    if kind == "new" or updates:
        con.execute(f"INSERT INTO events ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
                    f" ON CONFLICT(event_id) DO UPDATE SET {updates}", [event[c] for c in cols])
    if con.execute("SELECT 1 FROM participation WHERE event_id = ?", [eid]).fetchone():
        update_event_counts(con, eid)
    seed_mail_settings(con, [eid], now)
    link_interactions(con, eid)
    sync_thanks_drafts(con, eid, t, now)
    return kind


# ---- 설문 응답 ----

def refresh_survey_matched(con):
    """build_profile 과 같은 규칙: 이메일이 (테스트 아닌) 참가자 명단에 있으면 Y."""
    con.execute("UPDATE surveys SET matched = CASE WHEN email IN"
                " (SELECT email FROM participation WHERE is_test = 0) THEN 'Y' ELSE 'N' END")


def survey_key(r):
    """같은 응답 판정 키 (행사·응답일·Q1~Q7·이메일). 시뮬레이션 원본과 파일 업로드에 같이 씀."""
    raw = json.dumps([r.get(c) for c in KEY_COLS], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def existing_survey_keys(con, event_id=None):
    sql = f"SELECT {', '.join(KEY_COLS)} FROM surveys"
    args = []
    if event_id:
        sql += " WHERE event_id = ?"
        args.append(event_id)
    return {survey_key(dict(r)) for r in con.execute(sql, args)}


def prepare_surveys(con, rows):
    """파싱한 응답 → 저장할 모양. customers 에 없는 이메일은 연결할 수 없어 비움(외래 키). (행 목록, 비운 수)."""
    known = {r[0] for r in con.execute("SELECT email FROM customers")}
    out, unknown = [], 0
    for r in rows:
        r = {c: r.get(c) for c in KEY_COLS}
        if r["email"] and r["email"] not in known:
            r["email"], unknown = None, unknown + 1
        out.append(r)
    return out, unknown


def insert_new_surveys(con, rows):
    """prepare_surveys 결과 중 아직 없는 응답만 추가. 돌려주는 값: 새로 넣은 행 목록."""
    have = existing_survey_keys(con)
    added = []
    for r in rows:
        k = survey_key(r)
        if k in have:
            continue
        have.add(k)
        con.execute(f"INSERT INTO surveys ({', '.join(SURVEY_COLS)}) VALUES ({', '.join('?' * len(SURVEY_COLS))})",
                    [f"R{k[:10]}", *[r[c] for c in KEY_COLS], "N"])
        added.append(r)
    return added


# ---- 발행 글 · 후속 연락 기록 ----

CONTENT_COLS = bp.CONTENT_FIELDS
INTERACTION_KEY = ["source_event_id", "name", "company", "contact_date", "method"]   # 같은 연락 기록으로 보는 칸


def date_text(v):
    """엑셀 날짜 칸('2026-07-09 00:00:00')은 날짜만 남김. 그 밖의 값은 그대로."""
    if v and re.fullmatch(r"\d{4}-\d{2}-\d{2} 00:00:00", v):
        return v[:10]
    return v


def content_rows(src, fname):
    """03 파일 → (행 목록, 열 변환)."""
    df, columns = bp.parse_contents_file(src, fname)
    rows = bp.records(df)
    for r in rows:
        r["published_date"] = date_text(r["published_date"])
    return rows, columns


def interaction_rows(src, fname):
    """04 파일 → (행 목록, 열 변환). 원본 행사 ID 는 source_event_id."""
    df, columns = bp.parse_interactions_file(src, fname)
    rows = bp.records(df)
    for r in rows:
        r["source_event_id"] = r.pop("event_id")
        r["contact_date"] = date_text(r["contact_date"])
    return rows, columns


def plan_contents(con, rows):
    """[(행, 'new' | 'update' | 'same')]. 같은 글 = content_id."""
    have = {r["content_id"]: dict(r) for r in con.execute(f"SELECT {', '.join(CONTENT_COLS)} FROM contents")}
    out = []
    for r in rows:
        old = have.get(r["content_id"])
        out.append((r, "new" if old is None else "same" if all(old[c] == r[c] for c in CONTENT_COLS) else "update"))
        have[r["content_id"]] = r
    return out


def upsert_contents(con, rows):
    """같은 ID 는 갱신, 없으면 추가. 돌려주는 값: {'new', 'update', 'same'} 건수."""
    count = {"new": 0, "update": 0, "same": 0}
    updates = ", ".join(f"{c} = excluded.{c}" for c in CONTENT_COLS[1:])
    for r, kind in plan_contents(con, rows):
        count[kind] += 1
        con.execute(f"INSERT INTO contents ({', '.join(CONTENT_COLS)}) VALUES ({', '.join('?' * len(CONTENT_COLS))})"
                    f" ON CONFLICT(content_id) DO UPDATE SET {updates}", [r[c] for c in CONTENT_COLS])
    return count


def plan_interactions(con, rows):
    """[(행, 'new' | 'update' | 'same', 기존 interaction_id)]. 파일에 ID 가 없어 INTERACTION_KEY 가 같으면 같은 기록.
    같은 키가 여러 건이면 순서대로 하나씩 짝지음 (같은 파일을 다시 올려도 늘지 않음)."""
    have = {}
    for r in con.execute(f"SELECT interaction_id, {', '.join(INTERACTION_KEY)}, memo, result"
                         " FROM interactions ORDER BY interaction_id"):
        have.setdefault(tuple(r[c] for c in INTERACTION_KEY), []).append(r)
    out = []
    for r in rows:
        queue = have.get(tuple(r[c] for c in INTERACTION_KEY))
        if not queue:
            out.append((r, "new", None))
            continue
        old = queue.pop(0)
        kind = "same" if (old["memo"], old["result"]) == (r["memo"], r["result"]) else "update"
        out.append((r, kind, old["interaction_id"]))
    return out


def upsert_interactions(con, rows):
    """같은 기록은 메모·결과 갱신, 없으면 다음 번호로 추가 → 행사·명단에 연결. 돌려주는 값: 건수 + ids (rows 순서대로 그 기록의 번호)."""
    count = {"new": 0, "update": 0, "same": 0}
    ids = []
    numbers = [int(m.group(1)) for (i,) in con.execute("SELECT interaction_id FROM interactions")
               if (m := re.fullmatch(r"I(\d+)", i))]
    number = max(numbers, default=0)
    cols = ["interaction_id", *INTERACTION_KEY, "memo", "result"]
    for r, kind, old_id in plan_interactions(con, rows):
        count[kind] += 1
        if kind == "update":
            con.execute("UPDATE interactions SET memo = ?, result = ? WHERE interaction_id = ?",
                        [r["memo"], r["result"], old_id])
        elif kind == "new":
            number += 1
            old_id = f"I{number:03d}"
            con.execute(f"INSERT INTO interactions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [old_id, *[r[c] for c in cols[1:]]])
        ids.append(old_id)
    link_interactions(con)
    return {**count, "ids": ids}


def participants(con):
    """연락 기록 연결에 쓰는 참가자 색인 (테스트 아닌 명단)."""
    return bp.participant_index(dict(r) for r in con.execute(
        "SELECT event_id, name, company, email FROM participation WHERE is_test = 0"))


def link_interactions(con, event_id=None):
    """행사·명단이 나중에 들어온 연락 기록 연결. 행사가 등록됐으면 event_id 를 채우고, 이메일이 빈 기록은
    (행사, 이름, 회사)가 같은 참가자가 1명일 때 채움. 이미 연결된 값은 바꾸지 않음. 돌려주는 값: 새로 연결한 이메일 수."""
    where, args = (" AND source_event_id = ?", [event_id]) if event_id else ("", [])
    con.execute("UPDATE interactions SET event_id = source_event_id WHERE event_id IS NULL"
                f" AND source_event_id IN (SELECT event_id FROM events){where}", args)
    index = participants(con)
    linked = 0
    rows = con.execute(f"SELECT interaction_id, event_id, name, company FROM interactions WHERE email IS NULL{where}",
                       args).fetchall()
    for interaction_id, eid, name, company in rows:
        email, _ = bp.match_participant(index, eid, name, company)
        if email:
            con.execute("UPDATE interactions SET email = ? WHERE interaction_id = ?", [email, interaction_id])
            linked += 1
    return linked


# ---- 감사 메일 초안 ----

def sync_thanks_drafts(con, event_id, t, now):
    """그 행사 감사 메일 초안을 DB 기준(build_thanks.db_draft_rows)으로 맞춤.

    - 발송 완료(원본 기록 포함) 행사에 초안이 이미 있으면 손대지 않음 (frozen)
    - 참석 명단 업로드 기록이 없는 행사는 초안을 두지 않음
    - 같은 draft_id 는 바뀐 경우만 UPDATE, 새 사람 INSERT, 빠진 사람 DELETE. 승인 기록은 그대로 두므로
      body_hash 가 바뀐 사람만 승인 무효 (기존 규칙)
    """
    from backend.app import mail_approvals as ma
    from backend.app import thanks as th

    out = {"created": 0, "updated": 0, "removed": 0, "askRemoved": 0, "invalidated": 0, "frozen": False}
    ev = con.execute(f"SELECT {th.EVENT_COLS} FROM events WHERE event_id = ?", [event_id]).fetchone()
    if ev is None:
        return out
    rows = ma.load_rows(con, "thanks", event_id)
    upload = th.load_uploads(con).get(event_id)
    st = th.event_status(dict(ev), rows, upload, t, now)
    if st["status"] == "sent" and rows:
        out["frozen"] = True
        return out
    desired = bt.db_draft_rows(con, event_id, t, now) if upload is not None else []
    existing = {r["draft_id"]: r for r in rows}
    want = {d["draft_id"] for d in desired}
    for draft_id in set(existing) - want:
        con.execute("DELETE FROM mail_drafts WHERE draft_id = ?", [draft_id])
        out["removed"] += 1
    cols = ["name", "company", "title", "sender", "subject", "body", "send_by", "body_hash", "extra"]
    for d in desired:
        old = existing.get(d["draft_id"])
        if old is None:
            con.execute(f"INSERT INTO mail_drafts ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
            out["created"] += 1
            continue
        if all(old[c] == d[c] for c in cols):
            continue
        con.execute(f"UPDATE mail_drafts SET {', '.join(c + ' = ?' for c in cols)} WHERE draft_id = ?",
                    [d[c] for c in cols] + [d["draft_id"]])
        out["updated"] += 1
        before = json.loads(old["extra"] or "{}").get("survey_included")
        if before == "Y" and json.loads(d["extra"])["survey_included"] == "N":
            out["askRemoved"] += 1
        if old.get("a_status") and old["a_body_hash"] == old["body_hash"] and d["body_hash"] != old["body_hash"]:
            out["invalidated"] += 1
    return out


# ---- 기존 DB 호환 ----

def _add_record_sent(con, tables):
    """event_mail_settings.personal_mail_record_sent 칸이 없으면 추가하고 처음 값으로 채움 (결과가 전과 같게)."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(event_mail_settings)")}
    if "personal_mail_record_sent" in cols:
        return
    con.execute("ALTER TABLE event_mail_settings ADD COLUMN personal_mail_record_sent TEXT NOT NULL DEFAULT 'N'"
                " CHECK (personal_mail_record_sent IN ('Y', 'N'))")
    seed = sorted(record_sent_seed())
    con.executemany("UPDATE event_mail_settings SET personal_mail_record_sent = 'Y' WHERE event_id = ?",
                    [[eid] for eid in seed])
    if {"events", "thanks_settings"} <= tables:   # 설정 행이 아직 없던 행사
        have = [eid for eid in seed if con.execute("SELECT 1 FROM events WHERE event_id = ?", [eid]).fetchone()]
        seed_mail_settings(con, have, now().strftime("%Y-%m-%d %H:%M:%S"))

SCHEMA_PATH = ROOT / "backend" / "db" / "schema.sql"
# schema.sql 에서 이 표부터 끝까지가 서버 시작 때 만드는 표 (설문 주제 분석, 사전 질문 분류, 영업 후보·성과, 맞춤 메일 상태)
ANALYSIS_SCHEMA_START = "CREATE TABLE IF NOT EXISTS survey_analysis_runs"


def analysis_schema_statements():
    """schema.sql 의 분석·영업 표 문장들 (모두 CREATE ... IF NOT EXISTS). 같은 문장을 여기 다시 적지 않으려고 잘라 씀."""
    text = SCHEMA_PATH.read_text(encoding="utf-8")
    if ANALYSIS_SCHEMA_START not in text:
        raise RuntimeError(f"schema.sql 에 '{ANALYSIS_SCHEMA_START}' 가 없습니다.")
    statements, buf = [], ""
    for line in text[text.index(ANALYSIS_SCHEMA_START):].splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            statements.append(buf.strip())
            buf = ""
    return statements


def _widen_closure_kind(con):
    """department_requests.closure_kind CHECK 에 'confirmed'(맞춤 메일 [확인 완료])가 없으면 표를 한 번 다시 만듦.
    SQLite 는 CHECK 를 바꿀 수 없어서 새 표(schema.sql 정의) → 행 복사 → 옛 표 삭제 → 이름 바꾸기 → 인덱스. 한 트랜잭션."""
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'department_requests'").fetchone()[0]
    if "'confirmed'" in sql:
        return
    statements = analysis_schema_statements()
    create = next(s for s in statements if "CREATE TABLE IF NOT EXISTS department_requests (" in s)
    indexes = [s for s in statements if "CREATE INDEX" in s and " ON department_requests " in s]
    cols = [r[1] for r in con.execute("PRAGMA table_info(department_requests)")]
    col_list = ", ".join(cols)
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(create.replace("IF NOT EXISTS department_requests", "department_requests_new", 1))
        con.execute(f"INSERT INTO department_requests_new ({col_list}) SELECT {col_list} FROM department_requests")
        con.execute("DROP TABLE department_requests")
        con.execute("ALTER TABLE department_requests_new RENAME TO department_requests")
        for s in indexes:
            con.execute(s)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


ANALYSIS_JOB_KINDS = ("keywords", "survey_ai", "custom_mails", "sales_ai")   # 키워드 후보 / 설문 AI 분석 / 맞춤 메일 초안 / 영업 수요 분석


def _widen_analysis_jobs(con):
    """analysis_jobs.kind CHECK 에 지금 쓰는 종류(ANALYSIS_JOB_KINDS)가 하나라도 없으면 표를 한 번 다시 만듦 (행은 그대로).
    종류를 더할 때는 schema.sql 의 CHECK 와 아래 목록만 고치면 됨."""
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'analysis_jobs'").fetchone()
    if sql is None or all(f"'{kind}'" in sql[0] for kind in ANALYSIS_JOB_KINDS):
        return
    create = next(s for s in analysis_schema_statements() if "CREATE TABLE IF NOT EXISTS analysis_jobs (" in s)
    cols = ", ".join(r[1] for r in con.execute("PRAGMA table_info(analysis_jobs)"))
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(create.replace("IF NOT EXISTS analysis_jobs", "analysis_jobs_new", 1))
        con.execute(f"INSERT INTO analysis_jobs_new ({cols}) SELECT {cols} FROM analysis_jobs")
        con.execute("DROP TABLE analysis_jobs")
        con.execute("ALTER TABLE analysis_jobs_new RENAME TO analysis_jobs")
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def _review_all_direct(con):
    """규칙 변경(모든 부서 회신이면 처리 방식 상관없이 검토 대기) 전 데이터 맞추기: 활성 요청이 전부 회신 완료 +
    모두 직접 연락(메일 답변 필요 없음) + 아직 안 끝냄인데 부서 확인중에 남은 문의 → 검토 대기. department 만 보므로 여러 번 불러도 됨."""
    from backend.db.conn import now
    from backend.inquiry import department_requests as dept_rules
    at = now().strftime("%Y-%m-%d %H:%M:%S")
    for (inquiry_id,) in con.execute("SELECT inquiry_id FROM inquiries WHERE status = 'department'").fetchall():
        cur = con.execute("SELECT * FROM department_requests WHERE inquiry_id = ?", [inquiry_id])
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
        if dept_rules.ready_for_review(rows) and not dept_rules.needs_mail_answer(rows):
            con.execute("UPDATE inquiries SET status = 'review', updated_at = ? WHERE inquiry_id = ? AND status = 'department'",
                        [at, inquiry_id])


def ensure_schema(con):
    """기존 DB(ieum_demo_base.db 복사본 포함)에 없는 표·칸을 추가. 여러 번 불러도 됨.
    모두 직접 연락인데 부서 확인중에 남은 문의는 검토 대기로 맞춤 (_review_all_direct).
    department_requests.closure_kind 에 'confirmed' 가 없으면 표를 한 번 다시 만듦 (_widen_closure_kind, 행은 그대로).
    thanks_exclusions 를 이번에 처음 만들면 기존 승인 기록의 excluded 로 채움.
    분석·영업 표(survey_analysis_*, question_analysis_*, sales_*)와 맞춤 메일 상태 표(personal_mail_drafts)는
    빈 표로 만듦 (행사 표가 있는 DB 만). 뉴스레터 표(newsletters)도 만들고 지난 호가 없으면 넣음."""
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "events" in tables:
        for statement in analysis_schema_statements():
            con.execute(statement)
        _widen_analysis_jobs(con)
        from backend.app.newsletters import seed_history
        seed_history(con)
    if "interactions" in tables:
        cols = {r[1] for r in con.execute("PRAGMA table_info(interactions)")}
        if "source_event_id" not in cols:
            con.execute("ALTER TABLE interactions ADD COLUMN source_event_id TEXT")
        con.execute("UPDATE interactions SET source_event_id = event_id"
                    " WHERE source_event_id IS NULL AND event_id IS NOT NULL")
    if "event_mail_settings" in tables:
        _add_record_sent(con, tables)
    if "mail_approvals" in tables:
        cols = {r[1] for r in con.execute("PRAGMA table_info(mail_approvals)")}
        if "approved_by" not in cols:
            con.execute("ALTER TABLE mail_approvals ADD COLUMN approved_by TEXT")
    if "department_requests" in tables:
        cols = {r[1] for r in con.execute("PRAGMA table_info(department_requests)")}
        if "replied_by" not in cols:
            con.execute("ALTER TABLE department_requests ADD COLUMN replied_by TEXT")
        _widen_closure_kind(con)
        if "inquiries" in tables:
            _review_all_direct(con)
    if "thanks_exclusions" not in tables:
        con.execute("CREATE TABLE IF NOT EXISTS thanks_exclusions (event_id TEXT NOT NULL, email TEXT NOT NULL,"
                    " updated_at TEXT NOT NULL, PRIMARY KEY (event_id, email))")
        if "mail_approvals" in tables:
            for (draft_id, at) in con.execute(
                    "SELECT draft_id, approved_at FROM mail_approvals WHERE status = 'excluded'"
                    " AND draft_id LIKE 'thanks:%'").fetchall():
                _, eid, email = draft_id.split(":", 2)
                con.execute("INSERT OR IGNORE INTO thanks_exclusions (event_id, email, updated_at) VALUES (?, ?, ?)",
                            [eid, email, at or ""])
    con.commit()
