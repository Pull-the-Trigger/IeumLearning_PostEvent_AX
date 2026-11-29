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
            mode = (row.get("contact_mode") or "").strip()
            values = (
                candidate_id, event_id, email, company_key, "sales_handoff_csv",
                (row.get("sales_status") or "").strip(), mode, (row.get("contact_due") or "").strip() or None,
                (row.get("assigned_staff") or "").strip() or None, (row.get("staff_email") or "").strip() or None,
                (row.get("previous_event") or "").strip() or None, None,
                (row.get("past_contacts") or "").strip() or None, (row.get("sent_article") or "").strip() or None,
                (row.get("sales_triggers") or "").strip(), prerequisite_status(con, event_id, email),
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
                """,
                values,
            )
            if before:
                updated += 1
            else:
                inserted += 1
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
                    """,
                    (evidence_id, candidate_id, kind, None, trigger, response_hash, now, now),
                )
                evidence_count += 1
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
