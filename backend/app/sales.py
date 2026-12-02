"""Read-only actual sales handoff and sales-inquiry performance APIs.

Automatic sales_candidates remain available to custom-mail generation, but
they are no longer the population used by these performance endpoints.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from backend.db.conn import connect, today
from backend.sales import performance

router = APIRouter(prefix="/sales", tags=["sales"])
TYPE_CODES = ("S01", "S02", "S03", "S04", "S05", "S06")


def _analysis_status(statuses: list[str]) -> str:
    if not statuses:
        return "not_available"
    for status in ("failed", "needs_review", "pending"):
        if status in statuses:
            return status
    if all(status == "no_match" for status in statuses):
        return "no_match"
    return "completed"


def visible_candidate_ids(event_id: str) -> list[str]:
    """Existing analysis-cache candidates for actual handed-off customers."""
    con = connect()
    try:
        return performance.existing_analysis_candidate_ids(con, event_id)
    finally:
        con.close()


def prepare_analysis_candidate_ids(event_id: str) -> list[str]:
    """Prepare cache evidence after the user explicitly starts analysis."""
    con = connect()
    try:
        with con:
            return performance.prepare_analysis_candidates(con, event_id)
    finally:
        con.close()


def _load_demand(con, candidate_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not candidate_ids:
        return {}
    marks = ",".join("?" for _ in candidate_ids)
    rows = con.execute(
        f"""
        SELECT ev.candidate_id,ev.evidence_id,ev.source_type,ev.source_record_key,
               ev.reason_text,ev.response_hash,ev.source_payload_json,
               et.type_code,et.classification_method,et.classification_reason,et.classified_at,
               ai.status AS analysis_status,ai.analysis_version,
               ai.classification_method AS analysis_method,
               ai.classification_reason AS analysis_reason,ai.updated_at AS analysis_updated_at
          FROM sales_candidate_evidence ev
          LEFT JOIN sales_evidence_types et ON et.evidence_id=ev.evidence_id
          LEFT JOIN sales_demand_analysis_items ai
            ON ai.evidence_id=ev.evidence_id
           AND ai.response_hash=COALESCE(ev.source_response_hash,ev.response_hash)
           AND ai.analysis_item_id=(
               SELECT ai2.analysis_item_id FROM sales_demand_analysis_items ai2
               JOIN sales_demand_analysis_runs ar2 ON ar2.run_id=ai2.run_id
               WHERE ai2.evidence_id=ev.evidence_id
                 AND ai2.response_hash=COALESCE(ev.source_response_hash,ev.response_hash)
               ORDER BY COALESCE(ar2.completed_at,ar2.started_at) DESC,ai2.updated_at DESC LIMIT 1)
         WHERE ev.candidate_id IN ({marks})
         ORDER BY ev.candidate_id,ev.evidence_id,et.type_code
        """,
        candidate_ids,
    ).fetchall()
    grouped: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"types": set(), "statuses": [], "evidence": [], "seen": set()}
    )
    for row in rows:
        item = grouped[row["candidate_id"]]
        if row["type_code"]:
            item["types"].add(row["type_code"])
        if row["analysis_status"]:
            item["statuses"].append(row["analysis_status"])
        if row["evidence_id"] in item["seen"]:
            continue
        item["seen"].add(row["evidence_id"])
        item["evidence"].append({
            "evidenceId": row["evidence_id"], "sourceType": row["source_type"],
            "sourceRecordKey": row["source_record_key"], "reasonText": row["reason_text"],
            "responseHash": row["response_hash"], "types": [],
            "analysisStatus": row["analysis_status"] or "not_analyzed",
            "analysisVersion": row["analysis_version"],
            "classificationMethod": row["analysis_method"] or row["classification_method"],
            "classificationReason": row["analysis_reason"] or row["classification_reason"],
            "classifiedAt": row["classified_at"] or row["analysis_updated_at"],
        })
    for candidate_id, item in grouped.items():
        evidence = {value["evidenceId"]: value for value in item["evidence"]}
        for row in rows:
            if row["candidate_id"] == candidate_id and row["type_code"] and row["evidence_id"] in evidence:
                evidence[row["evidence_id"]]["types"].append(row["type_code"])
        item["types"] = sorted(item["types"])
        item["analysisStatus"] = _analysis_status(item["statuses"])
        del item["statuses"]
        del item["seen"]
    return grouped


def _candidate_id(group: dict[str, Any]) -> str:
    event_id, email = group["eventId"], group["customerEmail"]
    if event_id and email:
        return performance._candidate_id(event_id, email)
    return "SPR:" + group["customerKey"]


def _record_out(record: performance.SalesRecord) -> dict[str, Any]:
    return {
        "recordId": record.record_id, "eventId": record.event_id, "route": record.route,
        "occurredAt": record.occurred_at, "workStatus": record.work_status,
        "verifiedHandoff": record.verified_handoff, "salesInquiry": record.sales_inquiry,
        "salesPerformance": record.sales_performance,
        "inquiryKind": record.inquiry_kind, "sourceType": record.source_type,
        "sourceRecordKey": record.source_record_key, "customerText": record.customer_text,
        "staffContext": record.staff_context, "replyMode": record.reply_mode,
        "contactResult": record.contact_result, "contactMemo": record.contact_memo,
        "requestIds": record.request_ids,
    }


def _request_item(record: performance.SalesRecord, event=None) -> dict[str, Any]:
    return {
        "requestId": record.record_id,
        "eventId": record.event_id,
        "eventName": event["event_name"] if event else None,
        "eventDate": event["event_date"] if event else None,
        "customerEmail": record.customer_email,
        "customerName": record.customer_name,
        "companyName": record.company_name,
        "companyKey": record.company_key,
        "title": record.title,
        **_record_out(record),
    }


def _request_detail(con, record: performance.SalesRecord, event) -> dict[str, Any]:
    item = _request_item(record, event)
    email = record.customer_email or ""
    item["participationHistory"] = [dict(row) for row in con.execute(
        """SELECT p.event_id AS eventId,e.event_name AS eventName,e.event_date AS eventDate,
                  p.attended='Y' AS attended,p.company,p.title,p.pre_question AS preQuestion
             FROM participation p LEFT JOIN events e ON e.event_id=p.event_id
            WHERE lower(p.email)=lower(?) ORDER BY e.event_date,p.event_id""", (email,))]
    item["currentParticipation"] = next(
        (row for row in item["participationHistory"] if row["eventId"] == record.event_id), None
    )
    item["surveys"] = [dict(row) for row in con.execute(
        """SELECT survey_id AS surveyId,event_id AS eventId,response_date AS responseDate,
                  q1_satisfaction AS q1,q2_helpfulness AS q2,q3_recommend AS q3,
                  q4_helpful_content AS q4,q5_wanted_topic AS q5,q6_adoption AS q6,q7_contact_wish AS q7
             FROM surveys WHERE event_id=? AND lower(email)=lower(?) ORDER BY response_date,survey_id""",
        (record.event_id, email))]
    item["interactions"] = [dict(row) for row in con.execute(
        """SELECT interaction_id AS interactionId,event_id AS eventId,contact_date AS contactDate,
                  method,memo,result FROM interactions WHERE lower(email)=lower(?)
             ORDER BY contact_date,interaction_id""", (email,))]
    item["departmentRequests"] = [_record_out(record)] if record.request_ids else []
    return item


def _candidate_item(group: dict[str, Any], demand: dict[str, Any]) -> dict[str, Any]:
    records = group["records"]
    handoffs = [record for record in records if record.verified_handoff]
    latest = max(records, key=lambda record: (record.occurred_at or "", record.record_id))
    routes = sorted({record.route for record in handoffs})
    statuses = sorted({record.work_status for record in handoffs})
    return {
        "candidateId": _candidate_id(group), "eventId": group["eventId"],
        "eventName": None, "eventDate": None, "customerEmail": group["customerEmail"],
        "customerName": group["customerName"], "companyName": group["companyName"],
        "companyKey": group["companyKey"], "title": group["title"],
        "demandTypes": demand.get("types", []), "evidenceSources": routes,
        "evidenceCount": len(demand.get("evidence", [])),
        "demandTypeCount": len(demand.get("types", [])),
        "analysisStatus": demand.get("analysisStatus", "not_available"),
        "handoffRoutes": routes, "workStatuses": statuses,
        "workStatus": latest.work_status, "verifiedHandoff": group["verifiedHandoff"],
        "salesInquiry": group["salesInquiry"], "handoffRecordCount": len(handoffs),
        "records": [_record_out(record) for record in records],
    }


def _groups_with_demand(con, event_id: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    groups = performance.customer_groups(performance.records(con, event_id))
    candidate_ids = [_candidate_id(group) for group in groups if group["eventId"] and group["customerEmail"]]
    demand = _load_demand(con, candidate_ids)
    return [(group, demand.get(_candidate_id(group), {})) for group in groups]


@router.get("/candidates")
def list_candidates(
    event_id: str | None = Query(None), search: str | None = Query(None),
    type_code: str | None = Query(None, pattern=r"^S0[1-6]$"), source_type: str | None = Query(None),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    sort_by: str = Query("updated_at"), sort_order: str = Query("desc", pattern=r"^(asc|desc)$"),
):
    del sort_by
    con = connect()
    try:
        pairs = _groups_with_demand(con, event_id) if event_id else []
        event = con.execute("SELECT event_name,event_date FROM events WHERE event_id=?", (event_id,)).fetchone() if event_id else None
        items = []
        for group, demand in pairs:
            item = _candidate_item(group, demand)
            item["eventName"] = event["event_name"] if event else None
            item["eventDate"] = event["event_date"] if event else None
            if search and search.casefold() not in " ".join(
                str(item.get(key) or "") for key in ("customerName", "companyName", "customerEmail")
            ).casefold():
                continue
            if type_code and type_code not in item["demandTypes"]:
                continue
            if source_type and source_type not in item["handoffRoutes"]:
                continue
            items.append(item)
        items.sort(key=lambda item: (item["records"][-1]["occurredAt"] or "", item["candidateId"]), reverse=sort_order == "desc")
        total = len(items)
        offset = (page - 1) * page_size
        return {"items": items[offset:offset + page_size], "total": total, "page": page,
                "pageSize": page_size, "totalPages": math.ceil(total / page_size) if total else 0}
    finally:
        con.close()


@router.get("/requests")
def list_sales_requests(
    event_id: str = Query(...), search: str | None = Query(None),
    source_type: str | None = Query(None), page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), sort_order: str = Query("desc", pattern=r"^(asc|desc)$"),
):
    """Work-item list used by the sales performance detail screen (no AI analysis)."""
    con = connect()
    try:
        event = con.execute("SELECT event_name,event_date FROM events WHERE event_id=?", (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        items = []
        for record in performance.records(con, event_id):
            item = _request_item(record, event)
            if search and search.casefold() not in " ".join(
                str(item.get(key) or "") for key in ("customerName", "companyName", "customerEmail")
            ).casefold():
                continue
            if source_type and record.route != source_type:
                continue
            items.append(item)
        items.sort(
            key=lambda item: (item["occurredAt"] or "", item["requestId"]),
            reverse=sort_order == "desc",
        )
        total = len(items)
        offset = (page - 1) * page_size
        return {"items": items[offset:offset + page_size], "total": total, "page": page,
                "pageSize": page_size, "totalPages": math.ceil(total / page_size) if total else 0}
    finally:
        con.close()


@router.get("/requests/{request_id}")
def get_sales_request(request_id: str):
    con = connect()
    try:
        for event in con.execute("SELECT event_id,event_name,event_date FROM events"):
            record = next(
                (value for value in performance.records(con, event["event_id"]) if value.record_id == request_id),
                None,
            )
            if record:
                return _request_detail(con, record, event)
        raise HTTPException(404, "영업 요청을 찾을 수 없습니다.")
    finally:
        con.close()


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str):
    con = connect()
    try:
        found: tuple[dict[str, Any], dict[str, Any]] | None = None
        event_row = None
        for event in con.execute("SELECT event_id,event_name,event_date FROM events"):
            for group, demand in _groups_with_demand(con, event["event_id"]):
                if _candidate_id(group) == candidate_id:
                    found, event_row = (group, demand), event
                    break
            if found:
                break
        if not found:
            raise HTTPException(404, "영업 성과 대상을 찾을 수 없습니다.")
        group, demand = found
        item = _candidate_item(group, demand)
        item["eventName"], item["eventDate"] = event_row["event_name"], event_row["event_date"]
        email, event_id = group["customerEmail"], group["eventId"]
        item["evidence"] = demand.get("evidence", [])
        item["participationHistory"] = [dict(row) for row in con.execute(
            """SELECT p.event_id AS eventId,e.event_name AS eventName,e.event_date AS eventDate,
                      p.attended='Y' AS attended,p.company,p.title,p.pre_question AS preQuestion
                 FROM participation p LEFT JOIN events e ON e.event_id=p.event_id
                WHERE lower(p.email)=lower(?) ORDER BY e.event_date,p.event_id""", (email or "",))]
        item["currentParticipation"] = next((row for row in item["participationHistory"] if row["eventId"] == event_id), None)
        item["surveys"] = [dict(row) for row in con.execute(
            """SELECT survey_id AS surveyId,event_id AS eventId,response_date AS responseDate,
                      q1_satisfaction AS q1,q2_helpfulness AS q2,q3_recommend AS q3,
                      q4_helpful_content AS q4,q5_wanted_topic AS q5,q6_adoption AS q6,q7_contact_wish AS q7
                 FROM surveys WHERE event_id=? AND lower(email)=lower(?) ORDER BY response_date,survey_id""",
            (event_id, email or ""))]
        item["interactions"] = [dict(row) for row in con.execute(
            """SELECT interaction_id AS interactionId,event_id AS eventId,contact_date AS contactDate,
                      method,memo,result FROM interactions WHERE lower(email)=lower(?)
                 ORDER BY contact_date,interaction_id""", (email or "",))]
        item["departmentRequests"] = item["records"]
        return item
    finally:
        con.close()


@router.get("/performance/{event_id}")
def sales_performance(event_id: str):
    con = connect()
    try:
        event = con.execute("SELECT event_id,event_name,event_date FROM events WHERE event_id=?", (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "행사를 찾을 수 없습니다.")
        values = performance.records(con, event_id)
        stats = performance.summary(values)
        attended = con.execute(
            "SELECT COUNT(DISTINCT lower(email)) FROM participation WHERE event_id=? AND attended='Y' AND is_test=0",
            (event_id,)).fetchone()[0]
        return {
            "eventId": event["event_id"], "eventName": event["event_name"], "eventDate": event["event_date"],
            "baseDate": today().isoformat(), "attendedCount": attended,
            "candidateCount": stats["handoffCustomerCount"],
            "uniqueCustomerCount": stats["handoffCustomerCount"],
            "uniqueCompanyCount": stats["handoffCompanyCount"],
            **stats,
            # Compatibility fields for older clients. The performance screen no longer
            # reads or triggers the legacy LLM demand-type analysis.
            "demandTypeCandidates": {code: 0 for code in TYPE_CODES},
            "demandTypeCandidateCount": 0,
            "noDemandTypeCandidateCount": 0,
            "multiDemandTypeCandidateCount": 0,
            "handoffStatus": stats["processingStatus"], "contactStatus": {},
            "contactManagement": {"transferredCandidateCount": stats["handoffRecordCount"],
                                  "managementTargetCount": stats["handoffRecordCount"],
                                  "contactPendingCount": stats["processingStatus"]["checking"],
                                  "replyPendingCount": 0,
                                  "contactCompletedCount": stats["processingStatus"]["replied"],
                                  "notApplicableCount": stats["processingStatus"]["historical_unknown"],
                                  "unknownCount": stats["processingStatus"]["historical_unknown"],
                                  "completionRate": None},
            "analysisStatus": {},
            "evidenceSources": [
                {"source_type": route, "candidateCount": count, "evidenceCount": count}
                for route, count in stats["routes"].items() if count
            ],
            "aggregationNote": "과거 후속 연락 기록과 실제 영업 부서 요청을 통합 집계합니다.",
        }
    finally:
        con.close()
