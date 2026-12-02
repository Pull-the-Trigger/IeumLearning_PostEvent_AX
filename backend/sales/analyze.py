"""Persist S01~S06 demand classifications for existing sales evidence.

Candidate selection is intentionally outside this module.  This module only
classifies evidence already stored by :mod:`backend.sales.load` and keeps an
analysis item separate from the many-to-many type mapping so that ``no_match``
and failures are observable without deleting prior successful mappings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable

from openai import OpenAI

from backend.db.conn import DEFAULT_DB_PATH, connect, now, read_env

ANALYSIS_VERSION = "sales-demand-v2-source-linked"
DEFAULT_MODEL = "gpt-5.4-mini"
BATCH_SIZE = 20
TYPE_CODES = {"S01", "S02", "S03", "S04", "S05", "S06"}
UNSTRUCTURED_SOURCES = {"pre_question", "interaction", "inquiry", "manual"}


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


def _redact(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", text)
    return re.sub(r"(?<!\d)(?:\+?\d[\d .-]{7,}\d)(?!\d)", "[phone]", text)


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


def _analysis_item_id(evidence_id: str, response_hash: str, analysis_version: str = ANALYSIS_VERSION) -> str:
    return "SDA:" + _hash(f"{evidence_id}|{analysis_version}|{response_hash}")[:32]


def _model(prefer_project_env: bool = False) -> str:
    return read_env("OPENAI_MODEL", prefer_file=prefer_project_env) or DEFAULT_MODEL


def _client(prefer_project_env: bool = False) -> tuple[OpenAI, str]:
    api_key = read_env("OPENAI_API_KEY", prefer_file=prefer_project_env)
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=api_key), _model(prefer_project_env)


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


def _evidence(con: sqlite3.Connection, event_id: str | None = None, candidate_ids: Iterable[str] | None = None) -> list[sqlite3.Row]:
    """분석 대상 근거. event_id·candidate_ids 를 주면 그 행사·그 후보의 근거만 (둘 다 없으면 전체)."""
    columns = {row[1] for row in con.execute("PRAGMA table_info(sales_candidate_evidence)")}
    source_hash = "COALESCE(ev.source_response_hash, ev.response_hash)" if "source_response_hash" in columns else "ev.response_hash"
    payload = "ev.source_payload_json" if "source_payload_json" in columns else "NULL"
    where, params = [], []
    if event_id is not None:
        where.append("sc.event_id = ?")
        params.append(event_id)
    if candidate_ids is not None:
        ids = list(candidate_ids)
        if not ids:
            return []
        where.append(f"sc.candidate_id IN ({','.join('?' for _ in ids)})")
        params.extend(ids)
    return list(con.execute(
        f"""SELECT ev.evidence_id, ev.source_type, ev.reason_text,
                  {source_hash} AS response_hash,
                  {payload} AS source_payload_json, ev.source_record_key
           FROM sales_candidate_evidence ev JOIN sales_candidates sc ON sc.candidate_id = ev.candidate_id
           {"WHERE " + " AND ".join(where) if where else ""} ORDER BY ev.evidence_id""",
        params,
    ))


def _existing(con: sqlite3.Connection, row: sqlite3.Row, analysis_version: str = ANALYSIS_VERSION) -> sqlite3.Row | None:
    try:
        return con.execute(
            """SELECT * FROM sales_demand_analysis_items
               WHERE evidence_id=? AND analysis_version=? AND response_hash=?""",
            (row["evidence_id"], analysis_version, row["response_hash"]),
        ).fetchone()
    except sqlite3.OperationalError:
        return None


def _needs_analysis(con: sqlite3.Connection, row: sqlite3.Row, retry_failed: bool, analysis_version: str = ANALYSIS_VERSION) -> bool:
    item = _existing(con, row, analysis_version)
    if item is None:
        return True
    if item["status"] == "failed" and retry_failed:
        return True
    return item["status"] not in {"completed", "no_match", "needs_review"}


def _rule(row: sqlite3.Row) -> tuple[str, list[str], str] | None:
    if row["source_type"] == "survey_contact_wish":
        return "completed", ["S01"], "설문 Q7 연락 희망 응답"
    if row["source_type"] == "survey_adoption":
        return "completed", ["S02"], "설문 Q6 도입 검토 응답(Y/REVIEW)"
    return None


def _legacy_prompt(rows: list[sqlite3.Row]) -> str:
    payload = [
        {"evidence_id": row["evidence_id"], "source": json.loads(row["source_payload_json"])}
        for row in rows
    ]
    return json.dumps({
        "definitions": {
            "S01": "고객의 명시적 연락·후속 연락 희망",
            "S02": "조직 차원의 AI 교육·진단·서비스 도입 검토 또는 의향",
            "S03": "교육·서비스의 대상, 규모, 기간, 운영, 조건 등 구체적 도입 문의",
            "S04": "서비스 소개서·교육과정 안내서·제안서 등 도입 검토 자료 요청",
            "S05": "상담·미팅·방문 상담 또는 별도 설명 요청",
            "S06": "서비스·교육의 가격·견적·비용 산정 요청",
        },
        "rules": [
            "고객이 표현한 의사만 분류하고 담당자의 예정·제안·처리 기록은 영업 수요로 분류하지 않는다.",
            "근거가 없으면 빈 type_codes를 반환한다.",
            "한 근거에 여러 유형이 있으면 복수 코드로 반환한다.",
            "일반적인 AI 지식 질문, 행사 발표자료 요청, 단순 연락처는 영업 수요가 아니다.",
        ],
        "rules": [
            "Candidate selection and demand-type classification are independent: being selected as a sales candidate does not require any S01-S06 code.",
            "Classify the customer's own request, not staff suggestions, processing results, or the prior sales-selection judgment.",
            "For interaction sources, customer_text is the customer statement; staff_action_or_result is context only and is not proof of customer intent.",
            "Return multiple codes only when the source text supports each one; return no_match when none is supported and needs_review when the source is ambiguous.",
            "Do not infer adoption intent, meeting requests, or quotations from generic AI interest, general advice, or staff-initiated actions.",
        ],
        "responses": payload,
        "output_schema": {"results": [{"evidence_id": "string", "type_codes": ["S01"], "reason": "string", "status": "completed|no_match|needs_review"}]},
    }, ensure_ascii=False)


def _prompt(rows: list[sqlite3.Row]) -> str:
    payload = [{"evidence_id": row["evidence_id"], "source": json.loads(row["source_payload_json"])} for row in rows]
    return json.dumps({
        "definitions": {
            "S01": "Explicit customer request to be contacted or followed up.",
            "S02": "Explicit organizational intent to review or adopt AI education, diagnosis, or a related service.",
            "S03": "Concrete question about implementation conditions such as target learners, scale, duration, operation, features, or application method.",
            "S04": "Explicit request for a service introduction, course guide, proposal, or service decision material.",
            "S05": "Explicit request for consultation, a meeting, a visit, or a separate explanation.",
            "S06": "Explicit request for a price, cost, quotation, or condition-specific estimate.",
        },
        "rules": [
            "Classify the customer's own request, not staff suggestions, processing results, or the prior sales-selection judgment.",
            "For interaction sources, customer_text is the customer statement; staff_action_or_result is context only and is not proof of customer intent.",
            "A staff action such as sending an introduction, scheduling a meeting, or connecting an executive does not by itself support S01, S04, or S05.",
            "A result may support a type only when it records an explicit customer request; distinguish a request from a staff proposal, planned action, or processing outcome.",
            "For S03, first confirm that the target is this education, diagnosis, or service offering itself. Then confirm that the customer asks about its delivery, application, target learners, scale, duration, operation, feature, or service-specific feasibility.",
            "Judge the target of the question and the requested action before judging how specific the wording is. A specific question about generic AI, organizational operations, security/policy, adoption order, roadmap, or budget allocation is still not S03.",
            "If a concrete feature or application condition is described but the target service cannot be established from the source and context, use needs_review rather than inferring a service demand.",
            "Do not classify generic AI capability, organizational strategy, rollout order, roadmap, internal policy, security, budget allocation, or implementation advice as S03 unless the source explicitly connects it to the offering's delivery or application.",
            "S02 requires explicit organizational intent to review or adopt the offering; a concrete service question alone does not imply S02.",
            "S04, S05, and S06 require explicit requests for service materials, consultation/meeting, or price/quotation respectively.",
            "Return multiple codes only when the source text independently supports each code. Return no_match when none is supported and needs_review only when the available context is genuinely insufficient to decide.",
            "Do not infer adoption intent, consultation, meetings, or quotations from generic AI interest, general advice, budget concerns, event context, event dates, or job titles.",
            "The event name and topic are context only. Do not hardcode mappings for specific questions.",
            "Write a concise Korean reason grounded in words from the source. State why the selected type is supported or why no type is supported; do not repeat a generic phrase such as 'a concrete implementation question'.",
        ],
        "responses": payload,
        "output_schema": {"results": [{"evidence_id": "string", "type_codes": ["S01"], "reason": "string", "status": "completed|no_match|needs_review"}]},
    }, ensure_ascii=False)


def _llm_batch(client: OpenAI, model: str, rows: list[sqlite3.Row]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "Classify opaque sales evidence into S01-S06. Return JSON only."},
            {"role": "user", "content": _prompt(rows)},
        ],
    )
    raw = json.loads(response.choices[0].message.content or "{}")
    results = raw.get("results")
    if not isinstance(results, list):
        raise ValueError("LLM response does not contain a results array")
    expected = {row["evidence_id"] for row in rows}
    actual = [item.get("evidence_id") for item in results if isinstance(item, dict)]
    if set(actual) != expected or len(actual) != len(set(actual)):
        raise ValueError("LLM response has missing, unknown, or duplicate evidence IDs")
    normalized: list[dict[str, Any]] = []
    for item in results:
        codes = list(dict.fromkeys(code for code in item.get("type_codes", []) if code in TYPE_CODES))
        status = item.get("status")
        if status not in {"completed", "no_match", "needs_review"}:
            status = "needs_review" if not codes else "completed"
        if status == "completed" and not codes:
            status = "no_match"
        if status != "completed":
            codes = []
        normalized.append({"evidence_id": item["evidence_id"], "type_codes": codes, "reason": str(item.get("reason") or "")[:1000], "status": status})
    usage = getattr(response, "usage", None)
    usage_summary = {
        "input_tokens": int(getattr(usage, "prompt_tokens", getattr(usage, "input_tokens", 0)) or 0),
        "output_tokens": int(getattr(usage, "completion_tokens", getattr(usage, "output_tokens", 0)) or 0),
    }
    return normalized, usage_summary


def _upsert_item(con, row, run_id: str, status: str, method: str, error: str | None = None, codes: list[str] | None = None, reason: str | None = None, analysis_version: str = ANALYSIS_VERSION) -> str:
    item_id = _analysis_item_id(row["evidence_id"], row["response_hash"], analysis_version)
    timestamp = now().isoformat(timespec="seconds")
    con.execute(
        """INSERT INTO sales_demand_analysis_items
           (analysis_item_id,evidence_id,response_hash,analysis_version,status,classification_method,run_id,type_codes_json,classification_reason,error,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(evidence_id,analysis_version,response_hash) DO UPDATE SET
             status=excluded.status, classification_method=excluded.classification_method,
             run_id=excluded.run_id, type_codes_json=excluded.type_codes_json,
             classification_reason=excluded.classification_reason, error=excluded.error, updated_at=excluded.updated_at""",
        (item_id, row["evidence_id"], row["response_hash"], analysis_version, status, method, run_id, json.dumps(codes or []), reason, error, timestamp, timestamp),
    )
    return item_id


def _save_result(con, row, result: dict[str, Any], run_id: str, method: str, analysis_version: str = ANALYSIS_VERSION) -> None:
    _upsert_item(con, row, run_id, result["status"], method, codes=result["type_codes"], reason=result["reason"], analysis_version=analysis_version)
    con.execute("DELETE FROM sales_evidence_types WHERE evidence_id=?", (row["evidence_id"],))
    if result["status"] == "completed":
        for code in result["type_codes"]:
            con.execute(
                """INSERT INTO sales_evidence_types
                   (evidence_id,type_code,classification_status,classification_method,classification_reason,classified_at)
                   VALUES (?,?,?,?,?,?)""",
                (row["evidence_id"], code, "classified", method, result["reason"], now().isoformat(timespec="seconds")),
            )


def pending_counts(con: sqlite3.Connection, event_id: str | None = None, candidate_ids: Iterable[str] | None = None,
                   analysis_version: str = ANALYSIS_VERSION) -> dict[str, int]:
    """아직 분석 안 된 근거 수 (읽기만 함). pending = 전체, ai = AI 호출이 필요한 근거 수 (규칙·원문 없음은 AI 없이 처리)."""
    pending = [row for row in _evidence(con, event_id, candidate_ids) if _needs_analysis(con, row, False, analysis_version)]
    ai = [row for row in pending if row["source_type"] in UNSTRUCTURED_SOURCES and not _rule(row) and row["source_payload_json"]]
    return {"pending": len(pending), "ai": len(ai)}


def analyze(db_path: str | Path | None = None, dry_run: bool = False, retry_failed: bool = False, allow_production: bool = False, client_factory: Callable[[], tuple[OpenAI, str]] | None = None, prefer_project_env: bool = False, analysis_version: str = ANALYSIS_VERSION, source_types: set[str] | None = None, event_id: str | None = None, candidate_ids: Iterable[str] | None = None) -> dict[str, Any]:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    if target.resolve() == DEFAULT_DB_PATH.resolve() and not dry_run and not allow_production:
        raise RuntimeError("Production DB requires --allow-production")
    con = connect(target)
    if not dry_run:
        ensure_schema(con)
        link_source_records(con)
        con.commit()
    rows = _evidence(con, event_id, candidate_ids)
    scoped_rows = [row for row in rows if source_types is None or row["source_type"] in source_types]
    pending = [row for row in scoped_rows if _needs_analysis(con, row, retry_failed, analysis_version)]
    rules = [row for row in pending if _rule(row)]
    llm = [row for row in pending if row["source_type"] in UNSTRUCTURED_SOURCES and not _rule(row) and row["source_payload_json"]]
    unresolved = [row for row in pending if row["source_type"] in UNSTRUCTURED_SOURCES and not row["source_payload_json"]]
    batches = (len(llm) + BATCH_SIZE - 1) // BATCH_SIZE
    estimate = {"model": _model(prefer_project_env), "analysis_version": analysis_version, "scope_count": len(scoped_rows), "total_evidence": len(rows), "pending": len(pending), "rule_pending": len(rules), "llm_pending": len(llm), "unresolved_source_pending": len(unresolved), "estimated_llm_calls": batches, "batch_size": BATCH_SIZE, "reused": len(scoped_rows) - len(pending)}
    if dry_run:
        con.close()
        return estimate
    ensure_schema(con)
    model = _model(prefer_project_env)
    run_id = uuid.uuid4().hex
    started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO sales_demand_analysis_runs(run_id,analysis_version,model,status,requested_count,rule_count,llm_count,llm_calls,started_at) VALUES(?,?,?,?,?,?,?,?,?)", (run_id, analysis_version, model, "running", len(pending), len(rules), len(llm), 0, started))
    con.commit()
    completed = no_match = needs_review = failed = 0
    for row in unresolved:
        _save_result(con, row, {"status": "needs_review", "type_codes": [], "reason": "Stable source record could not be resolved; no analysis input was invented."}, run_id, "manual", analysis_version)
        needs_review += 1
    for row in rules:
        status, codes, reason = _rule(row)  # type: ignore[misc]
        _save_result(con, row, {"status": status, "type_codes": codes, "reason": reason}, run_id, "rule", analysis_version)
        if status == "completed":
            completed += 1
        elif status == "no_match":
            no_match += 1
        else:
            needs_review += 1
    con.commit()
    calls = 0
    input_tokens = output_tokens = 0
    if llm:
        client, model = client_factory() if client_factory else _client(prefer_project_env)
        for start in range(0, len(llm), BATCH_SIZE):
            batch = llm[start:start + BATCH_SIZE]
            calls += 1
            try:
                batch_results, usage = _llm_batch(client, model, batch)
                input_tokens += usage["input_tokens"]
                output_tokens += usage["output_tokens"]
                result_by_id = {item["evidence_id"]: item for item in batch_results}
                for row in batch:
                    result = result_by_id[row["evidence_id"]]
                    _save_result(con, row, result, run_id, "llm", analysis_version)
                    if result["status"] == "completed": completed += 1
                    elif result["status"] == "no_match": no_match += 1
                    else: needs_review += 1
                con.commit()
            except Exception as exc:
                con.rollback()
                for row in batch:
                    _upsert_item(con, row, run_id, "failed", "llm", str(exc)[:500], analysis_version=analysis_version)
                con.commit()
                failed += len(batch)
                if getattr(exc, "status_code", None) == 401:
                    con.execute("UPDATE sales_demand_analysis_runs SET status='failed',failed_count=?,llm_calls=?,completed_at=?,error=? WHERE run_id=?", (failed, calls, now().isoformat(timespec="seconds"), "OpenAI authentication failed; stopped after first 401", run_id)); con.commit(); con.close()
                    raise RuntimeError("OpenAI authentication failed; analysis stopped after the first 401 response") from exc
    status = "completed" if not failed else "partial"
    con.execute("UPDATE sales_demand_analysis_runs SET status=?,completed_count=?,no_match_count=?,needs_review_count=?,failed_count=?,llm_calls=?,completed_at=? WHERE run_id=?", (status, completed, no_match, needs_review, failed, calls, now().isoformat(timespec="seconds"), run_id))
    con.commit(); con.close()
    return {**estimate, "run_id": run_id, "model": model, "llm_calls": calls, "input_tokens": input_tokens, "output_tokens": output_tokens, "completed": completed, "no_match": no_match, "needs_review": needs_review, "failed": failed}


def prepare_sources(db_path: str | Path | None = None, allow_production: bool = False) -> dict[str, int]:
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    if target.resolve() == DEFAULT_DB_PATH.resolve() and not allow_production:
        raise RuntimeError("Production DB requires --allow-production")
    con = connect(target)
    try:
        ensure_schema(con)
        result = link_source_records(con)
        con.commit()
        return result
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze existing sales evidence into S01~S06")
    parser.add_argument("--db", help="SQLite database path")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--allow-production", action="store_true")
    parser.add_argument("--prepare-sources", action="store_true")
    parser.add_argument("--prefer-project-env", action="store_true", help="Read OpenAI settings from the project .env first")
    parser.add_argument("--analysis-version", default=ANALYSIS_VERSION)
    parser.add_argument("--source-type", action="append", choices=sorted(UNSTRUCTURED_SOURCES), dest="source_types")
    args = parser.parse_args()
    result = prepare_sources(args.db, args.allow_production) if args.prepare_sources else analyze(args.db, args.dry_run, args.retry_failed, args.allow_production, prefer_project_env=args.prefer_project_env, analysis_version=args.analysis_version, source_types=set(args.source_types) if args.source_types else None)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
