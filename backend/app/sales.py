"""Read-only sales candidate and performance APIs.

The router deliberately does not expose state-changing operations.  Candidate
and evidence data are read from the persisted sales tables so the list, detail,
and event performance views use the same source of truth.

영업 후보는 그 사람의 맞춤 메일이 발송된 뒤에만 보입니다 (REQ-S04). 발송 여부는 저장하지 않고 읽을 때
personal_mail.mail_stages 로 계산해 임시 표 sales_visible 에 넣고, 모든 조회가 이 표와 JOIN 합니다
(목록·상세·행사 성과가 같은 기준). sales_candidates.prerequisite_status 열은 읽지 않습니다.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from backend.app.personal_mail import mail_stages
from backend.db.conn import connect

router = APIRouter(prefix="/sales", tags=["sales"])


def _evidence_hash_expr(con, alias="ev"):
    columns = {row[1] for row in con.execute("PRAGMA table_info(sales_candidate_evidence)")}
    if "source_response_hash" in columns:
        return f"COALESCE({alias}.source_response_hash, {alias}.response_hash)"
    return f"{alias}.response_hash"

TYPE_CODES = ("S01", "S02", "S03", "S04", "S05", "S06")
SORT_COLUMNS = {
    "updated_at": "sc.updated_at",
    "event_date": "e.event_date",
    "customer_name": "COALESCE(c.name, sc.customer_email)",
    "company_name": "COALESCE(co.company_name, sc.company_key)",
    "handoff_status": "sc.handoff_status",
}


def _json_codes(value: str | None) -> list[str]:
    try:
        raw = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [code for code in raw if code in TYPE_CODES]


def _analysis_status(statuses: list[str]) -> str:
    if not statuses:
        return "not_available"
    for status in ("failed", "needs_review", "pending"):
        if status in statuses:
            return status
    if all(status == "no_match" for status in statuses):
        return "no_match"
    return "completed"


VISIBLE_STAGES = ("reviewable",)   # 맞춤 메일 발송 전(waiting)·제외(hold)는 목록에 없음


def _open_db():
    """연결 + 임시 표 sales_visible(candidate_id, prerequisite_status): 지금 영업 목록에 보이는 후보."""
    con = connect()
    con.execute("CREATE TEMP TABLE IF NOT EXISTS sales_visible (candidate_id TEXT PRIMARY KEY, prerequisite_status TEXT NOT NULL)")
    con.execute("DELETE FROM sales_visible")
    candidates = con.execute("SELECT candidate_id, event_id, customer_email FROM sales_candidates").fetchall()
    if candidates:
        stages = mail_stages(con)
        con.executemany(
            "INSERT INTO sales_visible (candidate_id, prerequisite_status) VALUES (?, ?)",
            [(c["candidate_id"], stages[key]) for c in candidates
             if stages.get(key := (c["event_id"], (c["customer_email"] or "").strip().lower())) in VISIBLE_STAGES])
    con.commit()
    return con


def visible_candidate_ids(event_id):
    """그 행사에서 지금 영업 목록에 보이는 후보 ID (영업 수요 분석 대상)."""
    con = _open_db()
    try:
        return [r[0] for r in con.execute(
            "SELECT sc.candidate_id FROM sales_candidates sc JOIN sales_visible v ON v.candidate_id = sc.candidate_id"
            " WHERE sc.event_id = ? ORDER BY sc.candidate_id", [event_id])]
    finally:
        con.close()


def _candidate_base_sql(where: str = "") -> str:
    return f"""
        SELECT sc.candidate_id, sc.event_id, e.event_name, e.event_date,
               sc.customer_email, c.name AS customer_name,
               COALESCE(c.company, co.company_name, sc.company_key) AS company_name,
               sc.company_key, c.title, co.industry_major, co.industry_mid,
               sc.source_type, sc.sales_status_raw, sc.contact_mode_raw,
               sc.contact_due_raw, sc.assigned_staff_raw, sc.staff_email_raw,
               sc.previous_event, sc.previous_candidate_id,
               sc.past_contacts_raw, sc.sent_article_raw, sc.sales_triggers_raw,
               v.prerequisite_status AS prerequisite_status, sc.handoff_status, sc.contact_status,
               sc.current_assignee, sc.current_contact_due, sc.transferred_at,
               sc.contacted_at, sc.exclusion_reason, sc.created_at, sc.updated_at,
               (SELECT COUNT(*) FROM sales_candidate_evidence ev
                WHERE ev.candidate_id = sc.candidate_id) AS evidence_count,
               (SELECT COUNT(DISTINCT et.type_code)
                FROM sales_candidate_evidence ev
                JOIN sales_evidence_types et ON et.evidence_id = ev.evidence_id
                WHERE ev.candidate_id = sc.candidate_id) AS demand_type_count
        FROM sales_candidates sc
        JOIN sales_visible v ON v.candidate_id = sc.candidate_id
        LEFT JOIN events e ON e.event_id = sc.event_id
        LEFT JOIN customers c ON c.email = sc.customer_email
        LEFT JOIN companies co ON co.company_key = sc.company_key
        {where}
    """


def _load_demand_rows(con, candidate_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not candidate_ids:
        return {}
    marks = ",".join("?" for _ in candidate_ids)
    hash_expr = _evidence_hash_expr(con)
    evidence_columns = {row[1] for row in con.execute("PRAGMA table_info(sales_candidate_evidence)")}
    payload_expr = "ev.source_payload_json" if "source_payload_json" in evidence_columns else "NULL"
    rows = con.execute(
        f"""
        SELECT ev.candidate_id, ev.evidence_id, ev.source_type,
               ev.source_record_key, ev.reason_text, ev.response_hash,
               {payload_expr} AS source_payload_json,
               {hash_expr} AS effective_response_hash,
               ev.created_at, ev.updated_at,
               et.type_code, et.classification_status,
               et.classification_method, et.classification_reason,
               et.classified_at,
               ai.status AS analysis_status, ai.analysis_version,
               ai.classification_method AS analysis_method,
               ai.classification_reason AS analysis_reason,
               ai.updated_at AS analysis_updated_at
        FROM sales_candidate_evidence ev
        LEFT JOIN sales_evidence_types et ON et.evidence_id = ev.evidence_id
        LEFT JOIN sales_demand_analysis_items ai
          ON ai.evidence_id = ev.evidence_id
         AND ai.response_hash = {hash_expr}
         AND ai.analysis_item_id = (
             SELECT ai2.analysis_item_id
             FROM sales_demand_analysis_items ai2
             JOIN sales_demand_analysis_runs ar2 ON ar2.run_id = ai2.run_id
             WHERE ai2.evidence_id = ev.evidence_id
               AND ai2.response_hash = {hash_expr}
             ORDER BY COALESCE(ar2.completed_at, ar2.started_at) DESC,
                      ai2.updated_at DESC, ai2.analysis_item_id DESC
             LIMIT 1
         )
        WHERE ev.candidate_id IN ({marks})
        ORDER BY ev.candidate_id, ev.evidence_id, et.type_code
        """,
        candidate_ids,
    ).fetchall()
    grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {"evidence": [], "types": set(), "sources": set(), "statuses": []})
    evidence_seen: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        item = grouped[row["candidate_id"]]
        evidence_id = row["evidence_id"]
        item["sources"].add(row["source_type"])
        if row["analysis_status"]:
            item["statuses"].append(row["analysis_status"])
        if row["type_code"]:
            item["types"].add(row["type_code"])
        if evidence_id in evidence_seen[row["candidate_id"]]:
            continue
        evidence_seen[row["candidate_id"]].add(evidence_id)
        try:
            payload = json.loads(row["source_payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            payload = {}
        source_type = row["source_type"]
        source_text = payload.get("customer_text") if source_type in {"pre_question", "interaction"} else None
        survey = None
        interaction = None
        if source_type in {"survey_adoption", "survey_contact_wish"} and payload:
            survey = {"questionCode": payload.get("question_code"), "responseValue": payload.get("response_value")}
        if source_type == "interaction" and payload:
            interaction = {"memo": payload.get("customer_text"), "result": payload.get("staff_action_or_result")}
        item["evidence"].append({
            "evidenceId": evidence_id,
            "sourceType": row["source_type"],
            "sourceRecordKey": row["source_record_key"],
            "reasonText": row["reason_text"],
            "responseHash": row["response_hash"],
            "sourceResponseHash": row["effective_response_hash"],
            "sourceLinkStatus": "linked" if payload else "unresolved",
            "sourceText": source_text,
            "survey": survey,
            "interaction": interaction,
            "selectionReasonText": row["reason_text"],
            "types": [],
            "analysisStatus": row["analysis_status"] or "not_analyzed",
            "analysisVersion": row["analysis_version"],
            "classificationMethod": row["analysis_method"] or row["classification_method"],
            "classificationReason": row["analysis_reason"] or row["classification_reason"],
            "classifiedAt": row["classified_at"] or row["analysis_updated_at"],
        })
    by_id = {candidate_id: value for candidate_id, value in grouped.items()}
    for value in by_id.values():
        evidence_by_id = {item["evidenceId"]: item for item in value["evidence"]}
        for row in rows:
            if row["candidate_id"] in by_id and row["evidence_id"] in evidence_by_id and row["type_code"]:
                if row["type_code"] not in evidence_by_id[row["evidence_id"]]["types"]:
                    evidence_by_id[row["evidence_id"]]["types"].append(row["type_code"])
        value["types"] = sorted(value["types"])
        value["sources"] = sorted(value["sources"])
        value["analysisStatus"] = _analysis_status(value["statuses"])
        del value["statuses"]
    return by_id


def _candidate_item(row: Any, demand: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidateId": row["candidate_id"],
        "eventId": row["event_id"],
        "eventName": row["event_name"],
        "eventDate": row["event_date"],
        "customerEmail": row["customer_email"],
        "customerName": row["customer_name"],
        "companyName": row["company_name"],
        "companyKey": row["company_key"],
        "title": row["title"],
        "industryMajor": row["industry_major"],
        "industryMid": row["industry_mid"],
        "demandTypes": demand.get("types", []),
        "evidenceSources": demand.get("sources", []),
        "evidenceCount": row["evidence_count"],
        "demandTypeCount": row["demand_type_count"],
        "analysisStatus": demand.get("analysisStatus", "not_available"),
        "salesStatusRaw": row["sales_status_raw"],
        "contactModeRaw": row["contact_mode_raw"],
        "contactDueRaw": row["contact_due_raw"],
        "prerequisiteStatus": row["prerequisite_status"],
        "handoffStatus": row["handoff_status"],
        "contactStatus": row["contact_status"],
        "assignedStaffRaw": row["assigned_staff_raw"],
        "staffEmailRaw": row["staff_email_raw"],
        "currentAssignee": row["current_assignee"],
        "currentContactDue": row["current_contact_due"],
        "previousEvent": row["previous_event"],
        "previousCandidateId": row["previous_candidate_id"],
        "pastContacts": row["past_contacts_raw"],
        "sentArticle": row["sent_article_raw"],
        "salesTriggers": row["sales_triggers_raw"],
        "transferredAt": row["transferred_at"],
        "contactedAt": row["contacted_at"],
        "exclusionReason": row["exclusion_reason"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


@router.get("/candidates")
def list_candidates(
    event_id: str | None = Query(None),
    search: str | None = Query(None),
    type_code: str | None = Query(None, pattern=r"^S0[1-6]$"),
    source_type: str | None = Query(None),
    handoff_status: str | None = Query(None),
    contact_status: str | None = Query(None),
    contact_mode: str | None = Query(None),
    analysis_status: str | None = Query(None),
    assignee: str | None = Query(None),
    reviewable: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    sort_by: str = Query("updated_at"),
    sort_order: str = Query("desc", pattern=r"^(asc|desc)$"),
):
    if sort_by not in SORT_COLUMNS:
        raise HTTPException(400, f"지원하지 않는 정렬 기준입니다: {sort_by}")
    clauses = ["1=1"]
    params: list[Any] = []
    if event_id:
        clauses.append("sc.event_id = ?")
        params.append(event_id)
    if search:
        clauses.append("(COALESCE(c.name, '') LIKE ? OR COALESCE(co.company_name, '') LIKE ? OR sc.customer_email LIKE ?)")
        term = f"%{search}%"
        params.extend([term, term, term])
    if type_code:
        clauses.append("EXISTS (SELECT 1 FROM sales_candidate_evidence ev JOIN sales_evidence_types et ON et.evidence_id = ev.evidence_id WHERE ev.candidate_id = sc.candidate_id AND et.type_code = ?)")
        params.append(type_code)
    if source_type:
        clauses.append("EXISTS (SELECT 1 FROM sales_candidate_evidence ev WHERE ev.candidate_id = sc.candidate_id AND ev.source_type = ?)")
        params.append(source_type)
    for column, value in (("sc.handoff_status", handoff_status), ("sc.contact_status", contact_status), ("sc.contact_mode_raw", contact_mode), ("sc.current_assignee", assignee)):
        if value:
            clauses.append(f"{column} = ?")
            params.append(value)
    if analysis_status:
        clauses.append("EXISTS (SELECT 1 FROM sales_demand_analysis_items ai JOIN sales_candidate_evidence ev ON ev.evidence_id = ai.evidence_id WHERE ev.candidate_id = sc.candidate_id AND ai.status = ?)")
        params.append(analysis_status)
    if reviewable is True:
        clauses.append("v.prerequisite_status = 'reviewable' AND sc.handoff_status = 'review_pending'")
    elif reviewable is False:
        clauses.append("NOT (v.prerequisite_status = 'reviewable' AND sc.handoff_status = 'review_pending')")
    where = "WHERE " + " AND ".join(clauses)
    con = _open_db()
    try:
        total = con.execute(f"SELECT COUNT(*) FROM ({_candidate_base_sql(where)})", params).fetchone()[0]
        offset = (page - 1) * page_size
        rows = con.execute(f"{_candidate_base_sql(where)} ORDER BY {SORT_COLUMNS[sort_by]} {sort_order.upper()}, sc.candidate_id LIMIT ? OFFSET ?", [*params, page_size, offset]).fetchall()
        demand = _load_demand_rows(con, [row["candidate_id"] for row in rows])
        items = [_candidate_item(row, demand.get(row["candidate_id"], {})) for row in rows]
        return {"items": items, "total": total, "page": page, "pageSize": page_size, "totalPages": math.ceil(total / page_size) if total else 0}
    finally:
        con.close()


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str):
    con = _open_db()
    try:
        row = con.execute(_candidate_base_sql("WHERE sc.candidate_id = ?"), (candidate_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "영업 후보를 찾을 수 없습니다.")
        demand = _load_demand_rows(con, [candidate_id]).get(candidate_id, {"evidence": [], "types": [], "sources": [], "analysisStatus": "not_available"})
        item = _candidate_item(row, demand)
        email = row["customer_email"]
        event_id = row["event_id"]
        participation = [dict(r) for r in con.execute("""
            SELECT p.event_id AS eventId, e.event_name AS eventName, e.event_date AS eventDate,
                   p.attended = 'Y' AS attended, p.company, p.title, p.pre_question AS preQuestion
            FROM participation p LEFT JOIN events e ON e.event_id = p.event_id
            WHERE p.email = ? ORDER BY e.event_date, p.event_id
        """, (email,)).fetchall()]
        surveys = [dict(r) for r in con.execute("""
            SELECT survey_id AS surveyId, event_id AS eventId, response_date AS responseDate,
                   q1_satisfaction AS q1, q2_helpfulness AS q2, q3_recommend AS q3,
                   q4_helpful_content AS q4, q5_wanted_topic AS q5, q6_adoption AS q6,
                   q7_contact_wish AS q7, matched = 'Y' AS matched
            FROM surveys WHERE event_id = ? AND email = ? ORDER BY response_date, survey_id
        """, (event_id, email)).fetchall()]
        interactions = [dict(r) for r in con.execute("""
            SELECT interaction_id AS interactionId, event_id AS eventId, contact_date AS contactDate,
                   method, memo, result
            FROM interactions WHERE email = ? ORDER BY contact_date, interaction_id
        """, (email,)).fetchall()]
        activities = [dict(r) for r in con.execute("""
            SELECT activity_id AS activityId, activity_type AS activityType, occurred_at AS occurredAt,
                   actor, contact_method AS contactMethod, body, result, previous_status AS previousStatus,
                   new_status AS newStatus, execution_mode AS executionMode
            FROM sales_activities WHERE candidate_id = ? ORDER BY occurred_at, activity_id
        """, (candidate_id,)).fetchall()]
        mail_rows = [dict(r) for r in con.execute("""
            SELECT d.draft_id AS draftId, d.mail_type AS mailType, d.subject,
                   d.send_by AS sendBy, a.status AS approvalStatus,
                   a.approved_at AS approvedAt, a.scheduled_at AS scheduledAt,
                   a.sent_at AS sentAt
            FROM mail_drafts d LEFT JOIN mail_approvals a ON a.draft_id = d.draft_id
            WHERE d.event_id = ? AND lower(d.email) = lower(?)
            ORDER BY d.mail_type, d.draft_id
        """, (event_id, email)).fetchall()]
        item["evidence"] = demand.get("evidence", [])
        item["participationHistory"] = participation
        item["currentParticipation"] = next((p for p in participation if p["eventId"] == event_id), None)
        item["surveys"] = surveys
        item["interactions"] = interactions
        item["activities"] = activities
        item["mail"] = {"status": "loaded" if mail_rows else "not_loaded", "items": mail_rows}
        return item
    finally:
        con.close()


@router.get("/performance/{event_id}")
def sales_performance(event_id: str):
    con = _open_db()
    try:
        event = con.execute("SELECT event_id, event_name, event_date FROM events WHERE event_id = ?", (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        attended_count = con.execute(
            "SELECT COUNT(DISTINCT email) FROM participation WHERE event_id = ? AND attended = 'Y' AND is_test = 0",
            (event_id,),
        ).fetchone()[0]
        rows = con.execute("""
            SELECT sc.candidate_id, sc.customer_email, sc.company_key,
                   sc.handoff_status, sc.contact_status, v.prerequisite_status AS prerequisite_status,
                   COALESCE(SUM(et.type_code = 'S01'), 0) AS s01,
                   COALESCE(SUM(et.type_code = 'S02'), 0) AS s02,
                   COALESCE(SUM(et.type_code = 'S03'), 0) AS s03,
                   COALESCE(SUM(et.type_code = 'S04'), 0) AS s04,
                   COALESCE(SUM(et.type_code = 'S05'), 0) AS s05,
                   COALESCE(SUM(et.type_code = 'S06'), 0) AS s06,
                   COUNT(DISTINCT et.type_code) AS type_count
            FROM sales_candidates sc
            JOIN sales_visible v ON v.candidate_id = sc.candidate_id
            LEFT JOIN sales_candidate_evidence ev ON ev.candidate_id = sc.candidate_id
            LEFT JOIN sales_evidence_types et ON et.evidence_id = ev.evidence_id
            WHERE sc.event_id = ?
            GROUP BY sc.candidate_id, sc.customer_email, sc.company_key, sc.handoff_status, sc.contact_status, v.prerequisite_status
        """, (event_id,)).fetchall()
        candidate_ids = [row["candidate_id"] for row in rows]
        analysis_by_candidate: dict[str, list[str]] = defaultdict(list)
        hash_expr = _evidence_hash_expr(con)  # 아래 분석 상태 집계에서도 씀 (후보가 0명이어도 필요)
        if candidate_ids:
            marks = ",".join("?" for _ in candidate_ids)
            analysis_rows = con.execute(
                f"""
                SELECT ev.candidate_id, ai.status
                FROM sales_candidate_evidence ev
                LEFT JOIN sales_demand_analysis_items ai
                  ON ai.evidence_id = ev.evidence_id
                 AND ai.response_hash = {hash_expr}
                 AND ai.analysis_item_id = (
                     SELECT ai2.analysis_item_id
                     FROM sales_demand_analysis_items ai2
                     JOIN sales_demand_analysis_runs ar2 ON ar2.run_id = ai2.run_id
                     WHERE ai2.evidence_id = ev.evidence_id
                       AND ai2.response_hash = {hash_expr}
                     ORDER BY COALESCE(ar2.completed_at, ar2.started_at) DESC,
                              ai2.updated_at DESC, ai2.analysis_item_id DESC
                     LIMIT 1
                 )
                WHERE ev.candidate_id IN ({marks})
                """,
                candidate_ids,
            ).fetchall()
            for analysis_row in analysis_rows:
                analysis_by_candidate[analysis_row["candidate_id"]].append(analysis_row["status"] or "pending")
        type_candidates = {code: sum(1 for row in rows if row[code.lower()] > 0) for code in TYPE_CODES}
        analysis_statuses = con.execute(f"""
            SELECT ai.status, COUNT(DISTINCT ai.evidence_id) AS count
            FROM sales_demand_analysis_items ai
            JOIN sales_candidate_evidence ev ON ev.evidence_id = ai.evidence_id
            JOIN sales_candidates sc ON sc.candidate_id = ev.candidate_id
            JOIN sales_visible v ON v.candidate_id = sc.candidate_id
            WHERE sc.event_id = ?
              AND ai.analysis_item_id = (
                  SELECT ai2.analysis_item_id
                  FROM sales_demand_analysis_items ai2
                  JOIN sales_demand_analysis_runs ar2 ON ar2.run_id = ai2.run_id
                  WHERE ai2.evidence_id = ev.evidence_id
                    AND ai2.response_hash = {hash_expr}
                  ORDER BY COALESCE(ar2.completed_at, ar2.started_at) DESC,
                           ai2.updated_at DESC, ai2.analysis_item_id DESC
                  LIMIT 1
              )
            GROUP BY ai.status
        """, (event_id,)).fetchall()
        source_counts = con.execute("""
            SELECT ev.source_type, COUNT(DISTINCT sc.candidate_id) AS candidateCount,
                   COUNT(*) AS evidenceCount
            FROM sales_candidate_evidence ev JOIN sales_candidates sc ON sc.candidate_id = ev.candidate_id
            JOIN sales_visible v ON v.candidate_id = sc.candidate_id
            WHERE sc.event_id = ? GROUP BY ev.source_type ORDER BY ev.source_type
        """, (event_id,)).fetchall()
        transferred_rows = [row for row in rows if row["handoff_status"] == "transferred"]
        contact_pending_count = sum(row["contact_status"] == "contact_pending" for row in transferred_rows)
        reply_pending_count = sum(row["contact_status"] == "reply_pending" for row in transferred_rows)
        contact_completed_count = sum(row["contact_status"] == "contact_completed" for row in transferred_rows)
        not_applicable_count = sum(row["contact_status"] == "not_applicable" for row in transferred_rows)
        known_management_count = contact_pending_count + reply_pending_count + contact_completed_count
        return {
            "eventId": event["event_id"], "eventName": event["event_name"], "eventDate": event["event_date"],
            "candidateCount": len(rows),
            "uniqueCustomerCount": len({row["customer_email"] for row in rows if row["customer_email"]}),
            "uniqueCompanyCount": len({row["company_key"] for row in rows if row["company_key"]}),
            "demandTypeCandidates": type_candidates,
            "demandTypeCandidateCount": sum(row["type_count"] > 0 for row in rows),
            "noDemandTypeCandidateCount": sum(
                row["type_count"] == 0
                and _analysis_status(analysis_by_candidate.get(row["candidate_id"], [])) in ("completed", "no_match")
                for row in rows
            ),
            "multiDemandTypeCandidateCount": sum(row["type_count"] > 1 for row in rows),
            "attendedCount": attended_count,
            "handoffStatus": {status: sum(row["handoff_status"] == status for row in rows) for status in ("review_pending", "transferred", "excluded")},
            "processingStatus": {
                "waiting": sum(row["handoff_status"] == "review_pending" and row["prerequisite_status"] == "waiting" for row in rows),
                "reviewable": sum(row["handoff_status"] == "review_pending" and row["prerequisite_status"] == "reviewable" for row in rows),
                "transferred": sum(row["handoff_status"] == "transferred" for row in rows),
                "excluded": sum(row["handoff_status"] == "excluded" for row in rows),
                "hold": sum(row["handoff_status"] == "review_pending" and row["prerequisite_status"] == "hold" for row in rows),
                "unknown": sum(row["handoff_status"] not in ("review_pending", "transferred", "excluded") or row["prerequisite_status"] not in ("waiting", "reviewable", "hold") for row in rows),
            },
            "contactStatus": {status: sum(row["contact_status"] == status for row in rows) for status in ("not_applicable", "reply_pending", "contact_pending", "contact_completed")},
            "contactManagement": {
                "transferredCandidateCount": len(transferred_rows),
                "managementTargetCount": known_management_count,
                "contactPendingCount": contact_pending_count,
                "replyPendingCount": reply_pending_count,
                "contactCompletedCount": contact_completed_count,
                "notApplicableCount": not_applicable_count,
                "unknownCount": sum(row["contact_status"] not in ("not_applicable", "reply_pending", "contact_pending", "contact_completed") for row in transferred_rows),
                "completionRate": (contact_completed_count / known_management_count * 100) if known_management_count else None,
            },
            "analysisStatus": {row["status"]: row["count"] for row in analysis_statuses},
            "evidenceSources": [dict(row) for row in source_counts],
        }
    finally:
        con.close()
