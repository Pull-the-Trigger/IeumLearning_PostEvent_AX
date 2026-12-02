"""sales_handoff.csv를 영업 후보 테스트 테이블에 적재한다.

운영 DB의 기존 후보·활동·상태는 삭제하지 않는다. 기본값은 운영 DB가 아닌
명시적으로 지정한 테스트 DB에서 실행하도록 하며, --dry-run은 트랜잭션을
검증 후 롤백한다. S01~S06 분류는 이 단계에서 적재하지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "backend" / "db" / "schema.sql"
DEFAULT_CSV = ROOT / "out" / "sales_handoff.csv"
SALES_SCHEMA_MARKER = "-- SALES_MANAGEMENT_SCHEMA_START"


def normalize_email(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    return value or None


def stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def sales_schema_text() -> str:
    schema = SCHEMA.read_text(encoding="utf-8")
    if SALES_SCHEMA_MARKER not in schema:
        raise RuntimeError("sales schema marker is missing")
    return schema[schema.index(SALES_SCHEMA_MARKER):]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {
            "event", "email", "sales_triggers", "sales_status", "contact_mode",
            "contact_due", "assigned_staff", "staff_email", "previous_event",
            "past_contacts", "sent_article",
        }
        missing = sorted(required - set(reader.fieldnames or []))
        if missing:
            raise ValueError(f"CSV 필수 열 누락: {', '.join(missing)}")
        return list(reader)


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def source_type(trigger: str) -> str:
    if trigger.startswith("사전 질문:"):
        return "pre_question"
    if trigger.startswith("설문 연락 희망"):
        return "survey_contact_wish"
    if trigger.startswith("설문 도입 검토"):
        return "survey_adoption"
    if trigger.startswith("현장·후속 기록:"):
        return "interaction"
    raise ValueError("인식할 수 없는 sales_triggers 출처")


def prerequisite_status(con: sqlite3.Connection, event_id: str | None, email: str | None) -> str:
    """메일 발송 완료를 추정하지 않고, 실제 승인 데이터가 있을 때만 판정한다."""
    if not event_id or not email:
        return "waiting"
    draft_id = f"custom:{event_id}:{email}"
    row = con.execute(
        "SELECT a.status FROM mail_drafts d LEFT JOIN mail_approvals a ON a.draft_id = d.draft_id "
        "WHERE d.draft_id = ? AND d.mail_type = 'custom'",
        (draft_id,),
    ).fetchone()
    if row is None:
        return "waiting"
    if row[0] == "sent":
        return "reviewable"
    if row[0] == "excluded":
        return "hold"
    return "waiting"


def _upsert_candidate(con: sqlite3.Connection, candidate_id: str, event_id: str, email: str, company_key: str | None,
                      row: dict[str, str], prerequisite: str, now: str) -> bool:
    """후보 1건 upsert. 이미 있었으면 True. 처리 상태·담당자·활동은 덮어쓰지 않는다."""
    mode = (row.get("contact_mode") or "").strip()
    values = (
        candidate_id, event_id, email, company_key, "sales_handoff_csv",
        (row.get("sales_status") or "").strip(), mode, (row.get("contact_due") or "").strip() or None,
        (row.get("assigned_staff") or "").strip() or None, (row.get("staff_email") or "").strip() or None,
        (row.get("previous_event") or "").strip() or None, None,
        (row.get("past_contacts") or "").strip() or None, (row.get("sent_article") or "").strip() or None,
        (row.get("sales_triggers") or "").strip(), prerequisite,
        "review_pending", "not_applicable", (row.get("assigned_staff") or "").strip() or None,
        (row.get("contact_due") or "").strip() or None, None, None, None, now, now,
    )
    before = con.execute("SELECT 1 FROM sales_candidates WHERE candidate_id = ?", (candidate_id,)).fetchone()
    con.execute(
        """INSERT INTO sales_candidates (
            candidate_id,event_id,customer_email,company_key,source_type,sales_status_raw,
            contact_mode_raw,contact_due_raw,assigned_staff_raw,staff_email_raw,previous_event,
            previous_candidate_id,past_contacts_raw,sent_article_raw,sales_triggers_raw,
            prerequisite_status,handoff_status,contact_status,current_assignee,current_contact_due,
            transferred_at,contacted_at,exclusion_reason,created_at,updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(candidate_id) DO UPDATE SET
            event_id=excluded.event_id, customer_email=excluded.customer_email,
            company_key=excluded.company_key, source_type=excluded.source_type,
            sales_status_raw=excluded.sales_status_raw, contact_mode_raw=excluded.contact_mode_raw,
            contact_due_raw=excluded.contact_due_raw, assigned_staff_raw=excluded.assigned_staff_raw,
            staff_email_raw=excluded.staff_email_raw, previous_event=excluded.previous_event,
            past_contacts_raw=excluded.past_contacts_raw, sent_article_raw=excluded.sent_article_raw,
            sales_triggers_raw=excluded.sales_triggers_raw, updated_at=excluded.updated_at,
            current_assignee=COALESCE(sales_candidates.current_assignee, excluded.current_assignee),
            current_contact_due=COALESCE(sales_candidates.current_contact_due, excluded.current_contact_due)
        WHERE sales_candidates.event_id IS NOT excluded.event_id
           OR sales_candidates.customer_email IS NOT excluded.customer_email
           OR sales_candidates.company_key IS NOT excluded.company_key
           OR sales_candidates.sales_status_raw IS NOT excluded.sales_status_raw
           OR sales_candidates.contact_mode_raw IS NOT excluded.contact_mode_raw
           OR sales_candidates.contact_due_raw IS NOT excluded.contact_due_raw
           OR sales_candidates.assigned_staff_raw IS NOT excluded.assigned_staff_raw
           OR sales_candidates.staff_email_raw IS NOT excluded.staff_email_raw
           OR sales_candidates.previous_event IS NOT excluded.previous_event
           OR sales_candidates.past_contacts_raw IS NOT excluded.past_contacts_raw
           OR sales_candidates.sent_article_raw IS NOT excluded.sent_article_raw
           OR sales_candidates.sales_triggers_raw IS NOT excluded.sales_triggers_raw
        """,
        values,
    )
    return before is not None


def _upsert_evidence(con: sqlite3.Connection, candidate_id: str, row: dict[str, str], now: str) -> list[str]:
    """근거(sales_triggers를 ' | '로 나눈 것) upsert. 근거 ID 목록을 돌려준다."""
    ids: list[str] = []
    for trigger in [part.strip() for part in (row.get("sales_triggers") or "").split(" | ") if part.strip()]:
        kind = source_type(trigger)
        evidence_key = candidate_id + "\x1f" + kind + "\x1f" + trigger
        evidence_id = f"SE:{stable_hash(evidence_key)[:24]}"
        response_hash = stable_hash(trigger)
        con.execute(
            """INSERT INTO sales_candidate_evidence
            (evidence_id,candidate_id,source_type,source_record_key,reason_text,response_hash,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(candidate_id,source_type,response_hash) DO UPDATE SET
              reason_text=excluded.reason_text, updated_at=excluded.updated_at
            WHERE sales_candidate_evidence.reason_text IS NOT excluded.reason_text
            """,
            (evidence_id, candidate_id, kind, None, trigger, response_hash, now, now),
        )
        ids.append(evidence_id)
    return ids



def load(con: sqlite3.Connection, rows: list[dict[str, str]], dry_run: bool = False) -> dict[str, int]:
    if not dry_run:
        con.executescript(sales_schema_text())
    else:
        tables = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'sales_%'"
            )
        }
        required = {
            "sales_candidates",
            "sales_candidate_evidence",
            "sales_evidence_types",
            "sales_activities",
        }
        if not required.issubset(tables):
            raise RuntimeError("dry-run requires the sales schema to exist on the supplied connection")
    events = {row[1]: row[0] for row in con.execute("SELECT event_id, event_name FROM events")}
    customers = {normalize_email(row[0]): row[1:] for row in con.execute("SELECT email, company_key FROM customers")}
    seen: dict[tuple[str, str], str] = {}
    candidate_ids: dict[tuple[str, str], str] = {}
    evidence_count = 0
    inserted = 0
    updated = 0
    now = now_text()
    con.execute("BEGIN")
    try:
        for index, row in enumerate(rows, start=2):
            event_id = events.get((row.get("event") or "").strip())
            email = normalize_email(row.get("email"))
            if not event_id:
                raise ValueError(f"행 {index}: 행사명 매핑 실패")
            if not email or email not in customers:
                raise ValueError(f"행 {index}: 고객 연결 실패")
            key = (event_id, email)
            candidate_id = f"SC:{event_id}:{stable_hash(email)[:24]}"
            if key in seen:
                raise ValueError(f"행 {index}: 동일 행사·고객 중복")
            seen[key] = candidate_id
            candidate_ids[key] = candidate_id
            company_key = customers[email][0]
            was_there = _upsert_candidate(con, candidate_id, event_id, email, company_key, row,
                                          prerequisite_status(con, event_id, email), now)
            if was_there:
                updated += 1
            else:
                inserted += 1
            evidence_count += len(_upsert_evidence(con, candidate_id, row, now))
        for (event_id, email), candidate_id in candidate_ids.items():
            row = con.execute("SELECT previous_event FROM sales_candidates WHERE candidate_id = ?", (candidate_id,)).fetchone()
            previous_id = None
            if row and row[0]:
                previous_event_id = events.get(row[0])
                previous_id = seen.get((previous_event_id, email)) if previous_event_id else None
            con.execute("UPDATE sales_candidates SET previous_candidate_id = ? WHERE candidate_id = ?", (previous_id, candidate_id))
        result = {"rows": len(rows), "inserted": inserted, "updated": updated, "evidence": evidence_count}
        if dry_run:
            con.rollback()
        else:
            con.commit()
        return result
    except Exception:
        con.rollback()
        raise


def _untouched_ids(con: sqlite3.Connection) -> set[str]:
    """아무도 손대지 않은 후보: 상태가 처음 그대로이고 담당자·기한을 바꾼 적 없고 활동·전달·연락·제외 기록이 없음."""
    rows = con.execute(
        """SELECT sc.candidate_id FROM sales_candidates sc
            WHERE sc.handoff_status = 'review_pending' AND sc.contact_status = 'not_applicable'
              AND sc.transferred_at IS NULL AND sc.contacted_at IS NULL AND sc.exclusion_reason IS NULL
              AND COALESCE(sc.current_assignee, '') = COALESCE(sc.assigned_staff_raw, '')
              AND COALESCE(sc.current_contact_due, '') = COALESCE(sc.contact_due_raw, '')
              AND NOT EXISTS (SELECT 1 FROM sales_activities a WHERE a.candidate_id = sc.candidate_id)"""
    ).fetchall()
    return {row[0] for row in rows}


def _delete_candidates(con: sqlite3.Connection, candidate_ids: list[str]) -> None:
    for candidate_id in candidate_ids:
        _delete_evidence(con, candidate_id, None)
        con.execute("UPDATE sales_candidates SET previous_candidate_id = NULL WHERE previous_candidate_id = ?", (candidate_id,))
        con.execute("DELETE FROM sales_candidates WHERE candidate_id = ?", (candidate_id,))


def _delete_evidence(con: sqlite3.Connection, candidate_id: str, keep: set[str] | None) -> None:
    """후보의 근거를 지움 (keep 에 든 evidence_id 는 남김). 유형·분석 항목도 같이."""
    ids = [r[0] for r in con.execute("SELECT evidence_id FROM sales_candidate_evidence WHERE candidate_id = ?", (candidate_id,))
           if keep is None or r[0] not in keep]
    for evidence_id in ids:
        con.execute("DELETE FROM sales_evidence_types WHERE evidence_id = ?", (evidence_id,))
        con.execute("DELETE FROM sales_demand_analysis_items WHERE evidence_id = ?", (evidence_id,))
        con.execute("DELETE FROM sales_candidate_evidence WHERE evidence_id = ?", (evidence_id,))


def sync_rows(con: sqlite3.Connection, rows: list[dict[str, str]]) -> dict[str, int]:
    """맞춤 메일 만들기(backend/custom_mail/generate.py)에서 나온 영업 전달 행을 event_id 기준으로 맞춤.
    rows: sales_handoff.csv 한 행 + 'event_id'. 행사 이름으로 찾지 않음. 스키마는 만들지 않음(ensure_schema 몫).
      - 고객이 customers 에 없거나 행사가 없는 행은 건너뜀 (skipped)
      - 더는 영업이 아닌 후보 중 손대지 않은 후보만 지움 (removed). 손댄 후보는 그대로 (kept)
      - 근거도 손대지 않은 후보만 현재 근거에 맞춰 정리
      - 처리 상태·담당자·활동은 덮어쓰지 않음 (_upsert_candidate)
    트랜잭션은 부르는 쪽(with con)."""
    events = {row[0]: row[1:] for row in con.execute("SELECT event_id, event_name, event_date FROM events")}
    customers = {normalize_email(row[0]): row[1] for row in con.execute("SELECT email, company_key FROM customers")}
    untouched = _untouched_ids(con)
    now = now_text()
    current: dict[str, set[str]] = {}   # candidate_id → 이번 근거 ID
    pairs: dict[str, tuple[str, str, str]] = {}
    result = {"rows": len(rows), "inserted": 0, "updated": 0, "evidence": 0, "skipped": 0, "removed": 0, "kept": 0}
    for row in rows:
        event_id = (row.get("event_id") or "").strip()
        email = normalize_email(row.get("email"))
        if event_id not in events or not email or email not in customers:
            result["skipped"] += 1
            continue
        candidate_id = f"SC:{event_id}:{stable_hash(email)[:24]}"
        if candidate_id in current:
            result["skipped"] += 1
            continue
        was_there = _upsert_candidate(con, candidate_id, event_id, email, customers[email], row, "waiting", now)
        result["updated" if was_there else "inserted"] += 1
        evidence_ids = _upsert_evidence(con, candidate_id, row, now)
        result["evidence"] += len(evidence_ids)
        current[candidate_id] = set(evidence_ids)
        pairs[candidate_id] = (event_id, email, (row.get("previous_event") or "").strip())
        if candidate_id in untouched:
            _delete_evidence(con, candidate_id, current[candidate_id])
    for candidate_id, (event_id, email, previous_name) in pairs.items():
        previous_id = None
        if previous_name:
            found = con.execute(
                """SELECT sc.candidate_id FROM sales_candidates sc JOIN events e ON e.event_id = sc.event_id
                    WHERE sc.customer_email = ? AND e.event_name = ? AND sc.event_id <> ? AND e.event_date < ?
                    ORDER BY e.event_date DESC LIMIT 1""",
                (email, previous_name, event_id, events[event_id][1] or "9999")).fetchone()
            previous_id = found[0] if found else None
        con.execute("UPDATE sales_candidates SET previous_candidate_id = ? WHERE candidate_id = ?", (previous_id, candidate_id))
    gone = [r[0] for r in con.execute("SELECT candidate_id FROM sales_candidates") if r[0] not in pairs]
    removable = [c for c in gone if c in untouched]
    _delete_candidates(con, removable)
    result["removed"] = len(removable)
    result["kept"] = len(gone) - len(removable)
    return result



def main() -> int:
    parser = argparse.ArgumentParser(description="sales_handoff.csv → sales_* tables")
    parser.add_argument("--db", required=True, help="테스트 DB 경로를 명시하세요")
    parser.add_argument("--csv", default=str(DEFAULT_CSV), help="sales_handoff.csv 경로")
    parser.add_argument("--dry-run", action="store_true", help="검증 후 롤백")
    parser.add_argument("--allow-production", action="store_true", help="운영 DB 적재를 명시적으로 허용")
    args = parser.parse_args()
    db = Path(args.db).resolve()
    if db == (ROOT / "data" / "processed" / "ieum.db").resolve() and not args.dry_run and not args.allow_production:
        raise SystemExit("운영 DB 직접 적재를 막았습니다. 테스트 DB 경로를 지정하세요.")
    rows = read_rows(Path(args.csv).resolve())
    con = connect(db)
    if args.dry_run:
        shadow = connect(Path(":memory:"))
        con.backup(shadow)
        con.close()
        con = shadow
    try:
        result = load(con, rows, dry_run=False)
        print("sales 적재 결과", result, "dry_run=" + str(args.dry_run))
        print("sales_evidence_types", con.execute("SELECT COUNT(*) FROM sales_evidence_types").fetchone()[0], "(S01~S06 미적재)")
        print("sales_activities", con.execute("SELECT COUNT(*) FROM sales_activities").fetchone()[0], "(실제 처리 이력 미생성)")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
