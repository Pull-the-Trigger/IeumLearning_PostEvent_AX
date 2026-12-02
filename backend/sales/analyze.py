"""영업 근거 표(sales_candidate_evidence)와 분석 표 스키마, 실제 영업 전달 근거의 원문 연결.

예전에는 이 파일이 S01~S06 수요 분류(AI)도 실행했지만, 화면의 [분석하기]가 없어지면서 분류 실행부는 지웠습니다.
남은 일: 분석 표 만들기(ensure_schema), 근거를 원본 기록에 연결하기(link_source_records, 맞춤 메일 생성이 부름).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from typing import Any

from backend.db.conn import now

ANALYSIS_SCHEMA = """
CREATE TABLE IF NOT EXISTS sales_demand_analysis_runs (
    run_id TEXT PRIMARY KEY,
    analysis_version TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    rule_count INTEGER NOT NULL DEFAULT 0,
    llm_count INTEGER NOT NULL DEFAULT 0,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    completed_count INTEGER NOT NULL DEFAULT 0,
    no_match_count INTEGER NOT NULL DEFAULT 0,
    needs_review_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS sales_demand_analysis_items (
    analysis_item_id TEXT PRIMARY KEY,
    evidence_id TEXT NOT NULL REFERENCES sales_candidate_evidence (evidence_id),
    response_hash TEXT NOT NULL,
    analysis_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','completed','no_match','needs_review','failed')),
    classification_method TEXT NOT NULL CHECK (classification_method IN ('rule','llm','manual')),
    run_id TEXT NOT NULL REFERENCES sales_demand_analysis_runs (run_id),
    type_codes_json TEXT NOT NULL DEFAULT '[]',
    classification_reason TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (evidence_id, analysis_version, response_hash)
);
CREATE INDEX IF NOT EXISTS idx_sales_demand_items_status
    ON sales_demand_analysis_items (status, analysis_version);
CREATE INDEX IF NOT EXISTS idx_sales_demand_items_evidence
    ON sales_demand_analysis_items (evidence_id, response_hash);
"""


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript(ANALYSIS_SCHEMA)
    evidence_columns = {row[1] for row in con.execute("PRAGMA table_info(sales_candidate_evidence)")}
    if "source_payload_json" not in evidence_columns:
        con.execute("ALTER TABLE sales_candidate_evidence ADD COLUMN source_payload_json TEXT")
    if "source_response_hash" not in evidence_columns:
        con.execute("ALTER TABLE sales_candidate_evidence ADD COLUMN source_response_hash TEXT")
    columns = {row[1] for row in con.execute("PRAGMA table_info(sales_demand_analysis_items)")}
    if "type_codes_json" not in columns:
        con.execute("ALTER TABLE sales_demand_analysis_items ADD COLUMN type_codes_json TEXT NOT NULL DEFAULT '[]'")
    if "classification_reason" not in columns:
        con.execute("ALTER TABLE sales_demand_analysis_items ADD COLUMN classification_reason TEXT")


def _canonical_payload(payload: dict[str, Any]) -> tuple[str, str]:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return encoded, _hash(encoded)


def link_source_records(con: sqlite3.Connection) -> dict[str, int]:
    """Link existing evidence to source rows without changing candidate selection."""
    counts = Counter()
    rows = con.execute(
        """SELECT ev.evidence_id, ev.source_type,
                  sc.event_id, sc.customer_email,
                  ev.source_record_key, ev.source_payload_json, ev.source_response_hash
             FROM sales_candidate_evidence ev
             JOIN sales_candidates sc ON sc.candidate_id = ev.candidate_id
            ORDER BY ev.evidence_id"""
    ).fetchall()
    for row in rows:
        payload: dict[str, Any] | None = None
        source_key: str | None = None
        if (row["source_record_key"] or "").startswith("performance:") and row["source_payload_json"]:
            try:
                payload = json.loads(row["source_payload_json"])
                source_key = row["source_record_key"]
            except (TypeError, json.JSONDecodeError):
                payload = None
                source_key = None
        if payload is not None:
            pass
        elif row["source_type"] == "pre_question":
            matches = con.execute(
                """SELECT p.event_id, p.email, p.pre_question,
                          e.event_name, e.event_date
                     FROM participation p LEFT JOIN events e ON e.event_id = p.event_id
                    WHERE p.event_id = ? AND lower(p.email) = lower(?)
                      AND COALESCE(trim(p.pre_question), '') <> ''""",
                (row["event_id"], row["customer_email"]),
            ).fetchall()
            if len(matches) == 1:
                match = matches[0]
                payload = {"source_type": "pre_question", "event_id": match["event_id"],
                           "event_name": match["event_name"], "event_date": match["event_date"],
                           "customer_text": match["pre_question"]}
                source_key = f"participation:{match['event_id']}:{match['email'].lower()}"
            else:
                counts["ambiguous" if len(matches) > 1 else "unresolved"] += 1
        elif row["source_type"] in {"survey_adoption", "survey_contact_wish"}:
            column = "q6_adoption" if row["source_type"] == "survey_adoption" else "q7_contact_wish"
            expected = ("Y", "REVIEW") if column == "q6_adoption" else ("Y",)
            marks = ",".join("?" for _ in expected)
            matches = con.execute(
                f"""SELECT survey_id, event_id, response_date, {column} AS response_value
                      FROM surveys
                     WHERE event_id = ? AND lower(email) = lower(?)
                       AND {column} IN ({marks})""",
                (row["event_id"], row["customer_email"], *expected),
            ).fetchall()
            if len(matches) == 1:
                match = matches[0]
                question_code = "Q6" if column == "q6_adoption" else "Q7"
                payload = {"source_type": row["source_type"], "event_id": match["event_id"],
                           "survey_id": match["survey_id"], "response_date": match["response_date"],
                           "question_code": question_code, "response_value": match["response_value"]}
                source_key = f"survey:{match['survey_id']}:{question_code}"
            else:
                counts["ambiguous" if len(matches) > 1 else "unresolved"] += 1
        elif row["source_type"] == "interaction":
            matches = con.execute(
                """SELECT interaction_id, event_id, contact_date, method, memo, result
                     FROM interactions
                    WHERE event_id = ? AND lower(email) = lower(?)
                    ORDER BY contact_date, interaction_id""",
                (row["event_id"], row["customer_email"]),
            ).fetchall()
            if len(matches) == 1:
                match = matches[0]
                payload = {"source_type": "interaction", "event_id": match["event_id"],
                           "interaction_id": match["interaction_id"], "contact_date": match["contact_date"],
                           "method": match["method"], "customer_text": match["memo"],
                           "staff_action_or_result": match["result"]}
                source_key = f"interaction:{match['interaction_id']}"
            else:
                counts["ambiguous" if len(matches) > 1 else "unresolved"] += 1
        if payload is None:
            con.execute(
                """UPDATE sales_candidate_evidence
                      SET source_record_key=NULL, source_payload_json=NULL,
                          source_response_hash=NULL, updated_at=?
                    WHERE evidence_id=?
                      AND (source_record_key IS NOT NULL OR source_payload_json IS NOT NULL
                           OR source_response_hash IS NOT NULL)""",
                (now().isoformat(timespec="seconds"), row["evidence_id"]),
            )
            continue
        payload_json, source_hash = _canonical_payload(payload)
        con.execute(
            """UPDATE sales_candidate_evidence
                  SET source_record_key=?, source_payload_json=?,
                      source_response_hash=?, updated_at=?
                WHERE evidence_id=?
                  AND (source_record_key IS NOT ? OR source_payload_json IS NOT ?
                       OR source_response_hash IS NOT ?)""",
            (source_key, payload_json, source_hash, now().isoformat(timespec="seconds"), row["evidence_id"],
             source_key, payload_json, source_hash),
        )
        counts["linked"] += 1
    return dict(counts)
