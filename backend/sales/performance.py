"""Actual sales-request and sales-performance aggregation.

The performance source of truth is deliberately separate from the automatic
``sales_candidates`` selection used by custom mail generation:

* new work: each department request actually assigned to the sales department;
* historical work: explicit handoffs and explicit quote/confirmed-meeting
  outcomes stored in ``interactions``.

The source rows stay untouched.  This module only reads them and builds a
work-item view for the event performance APIs.  Demand-analysis cache rows
are prepared separately and only when the user starts analysis.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable

from backend.config import org
from backend.db.conn import now, today


SALES_DEPARTMENT = "영업"
ROUTE_LABELS = {
    "맞춤 메일": "custom_mail",
    "문의 답변": "inquiry_reply",
}


def _email(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    return value or None


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _on_or_before(value: str | None, cutoff: date) -> bool:
    parsed = _day(value)
    return parsed is not None and parsed <= cutoff


def _status_at_cutoff(row: sqlite3.Row, cutoff: date) -> str:
    """Return the latest work status that is provable on the service date."""
    if row["status"] == "replied":
        return "replied" if _on_or_before(row["replied_at"], cutoff) else "checking"
    if row["status"] == "transferred":
        return "transferred" if _on_or_before(row["updated_at"], cutoff) else "checking"
    return "checking"


def _case_parts(case_id: str | None) -> tuple[str | None, str | None]:
    match = re.match(r"^PM-([^-]+)-(.+)$", case_id or "")
    return (match.group(1), _email(match.group(2))) if match else (None, None)


def _logical_key(row: sqlite3.Row) -> tuple[str, str]:
    if row["inquiry_id"]:
        return "inquiry", row["inquiry_id"]
    return "case", row["case_id"]


def historical_flags(memo: str | None, result: str | None) -> dict[str, bool]:
    """Conservative policy for the supplied historical follow-up records."""
    memo_text = " ".join((memo or "").split())
    result_text = " ".join((result or "").split())
    handoff = result_text == "영업팀에 전달"
    quote = "견적" in memo_text and "요청" in memo_text
    meeting_confirmed = (
        "미팅" in f"{memo_text} {result_text}"
        and "조율" not in f"{memo_text} {result_text}"
        and any(word in f"{memo_text} {result_text}" for word in ("확정", "예약 완료", "일정 잡"))
    )
    return {"handoff": handoff, "quote": quote, "meetingConfirmed": meeting_confirmed,
            "salesInquiry": quote or meeting_confirmed}


@dataclass
class SalesRecord:
    record_id: str
    event_id: str | None
    customer_email: str | None
    customer_name: str | None
    company_name: str | None
    company_key: str | None
    title: str | None
    route: str
    occurred_at: str | None
    work_status: str
    verified_handoff: bool
    sales_performance: bool
    inquiry_kind: str | None
    source_type: str
    source_record_key: str
    customer_text: str | None
    staff_context: str | None
    reply_mode: str | None = None
    contact_result: str | None = None
    contact_memo: str | None = None
    request_ids: list[str] = field(default_factory=list)

    @property
    def customer_key(self) -> str:
        return self.customer_email or f"unlinked:{self.source_record_key}"

    @property
    def sales_inquiry(self) -> bool:
        """Compatibility alias for older API consumers."""
        return self.sales_performance


def _customer_lookup(con: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {_email(row["email"]): row for row in con.execute(
        "SELECT email,name,company,company_key,title FROM customers"
    ) if _email(row["email"])}


def _new_records(con: sqlite3.Connection, cutoff: date) -> list[SalesRecord]:
    rows = con.execute("SELECT * FROM department_requests ORDER BY requested_at, request_id").fetchall()
    inquiry_rows = {row["inquiry_id"]: row for row in con.execute(
        "SELECT inquiry_id,event_id,email,name,company,title,body,received_at FROM inquiries"
    )}
    customers = _customer_lookup(con)
    records: list[SalesRecord] = []
    for row in rows:
        if not _on_or_before(row["requested_at"], cutoff):
            continue
        if org.current_department(row["department"]) != SALES_DEPARTMENT:
            continue
        inquiry = inquiry_rows.get(row["inquiry_id"]) if row["inquiry_id"] else None
        if inquiry:
            event_id, email = inquiry["event_id"], _email(inquiry["email"])
        else:
            event_id, email = _case_parts(row["case_id"])
        customer = customers.get(email) if email else None
        customer_text = inquiry["body"] if inquiry else None
        ask_text = (row["ask"] or "").strip()
        work_status = _status_at_cutoff(row, cutoff)
        direct_reply = (
            work_status == "replied"
            and row["reply_mode"] == "direct"
            and _on_or_before(row["contacted_at"], cutoff)
        )
        sales_performance = direct_reply and row["contact_result"] == "추가 진행 예정"
        route = ROUTE_LABELS.get(row["origin"], "unknown")
        records.append(SalesRecord(
            record_id=f"request:{row['request_id']}", event_id=event_id, customer_email=email,
            customer_name=(customer["name"] if customer else inquiry["name"] if inquiry else None),
            company_name=(customer["company"] if customer else inquiry["company"] if inquiry else None),
            company_key=(customer["company_key"] if customer else None),
            title=(customer["title"] if customer else inquiry["title"] if inquiry else None),
            route=route, occurred_at=row["requested_at"], work_status=work_status,
            verified_handoff=True, sales_performance=sales_performance,
            inquiry_kind="direct_additional_progress" if sales_performance else None,
            # Keep the existing analysis-evidence enum compatible; performance
            # aggregation itself does not invoke that legacy analysis path.
            source_type="inquiry", source_record_key=f"performance:request:{row['request_id']}",
            customer_text=customer_text or ask_text or None, staff_context=ask_text or None,
            reply_mode=row["reply_mode"] if work_status == "replied" else None,
            contact_result=row["contact_result"] if direct_reply else None,
            contact_memo=row["contact_memo"] if direct_reply else None,
            request_ids=[row["request_id"]],
        ))
    return records


def _historical_records(con: sqlite3.Connection, cutoff: date) -> list[SalesRecord]:
    customers = _customer_lookup(con)
    records: list[SalesRecord] = []
    for row in con.execute("SELECT * FROM interactions ORDER BY contact_date, interaction_id"):
        if not _on_or_before(row["contact_date"], cutoff):
            continue
        flags = historical_flags(row["memo"], row["result"])
        if not flags["handoff"] and not flags["salesInquiry"]:
            continue
        email = _email(row["email"])
        customer = customers.get(email) if email else None
        kind = "quote_request" if flags["quote"] else "meeting_confirmed" if flags["meetingConfirmed"] else None
        records.append(SalesRecord(
            record_id=f"history:{row['interaction_id']}", event_id=row["event_id"], customer_email=email,
            customer_name=customer["name"] if customer else row["name"],
            company_name=customer["company"] if customer else row["company"],
            company_key=customer["company_key"] if customer else None,
            title=customer["title"] if customer else None,
            route="historical_followup", occurred_at=row["contact_date"], work_status="historical_unknown",
            verified_handoff=flags["handoff"], sales_performance=flags["salesInquiry"], inquiry_kind=kind,
            source_type="interaction", source_record_key=f"performance:interaction:{row['interaction_id']}",
            customer_text=row["memo"], staff_context=row["result"], request_ids=[],
        ))
    return records


def records(con: sqlite3.Connection, event_id: str | None = None, cutoff: date | None = None) -> list[SalesRecord]:
    cutoff = cutoff or today()
    values = [*_new_records(con, cutoff), *_historical_records(con, cutoff)]
    return [record for record in values if event_id is None or record.event_id == event_id]


def customer_groups(values: Iterable[SalesRecord]) -> list[dict[str, Any]]:
    grouped: dict[str, list[SalesRecord]] = defaultdict(list)
    for record in values:
        grouped[record.customer_key].append(record)
    result = []
    for key, items in grouped.items():
        representative = max(items, key=lambda item: (item.occurred_at or "", item.record_id))
        result.append({
            "customerKey": key,
            "customerEmail": representative.customer_email,
            "customerName": representative.customer_name,
            "companyName": representative.company_name,
            "companyKey": representative.company_key,
            "title": representative.title,
            "eventId": representative.event_id,
            "verifiedHandoff": any(item.verified_handoff for item in items),
            "salesInquiry": any(item.sales_inquiry for item in items),
            "records": sorted(items, key=lambda item: (item.occurred_at or "", item.record_id)),
        })
    return sorted(result, key=lambda item: ((item["customerName"] or ""), item["customerKey"]))


def summary(values: Iterable[SalesRecord]) -> dict[str, Any]:
    values = list(values)
    handoffs = [record for record in values if record.verified_handoff]
    performances = [record for record in values if record.sales_performance]
    conversion_performances = [record for record in handoffs if record.sales_performance]
    completed = [record for record in handoffs if record.work_status == "replied"]
    direct_completed = [record for record in completed if record.reply_mode == "direct" and record.contact_result]
    handoff_customers = {record.customer_key for record in handoffs}
    performance_customers = {record.customer_key for record in performances}
    companies = {record.company_key or (record.company_name or "").strip().casefold()
                 for record in handoffs if record.company_key or (record.company_name or "").strip()}
    statuses = {status: sum(record.work_status == status for record in handoffs)
                for status in ("checking", "replied", "transferred", "historical_unknown")}
    routes = {route: sum(record.route == route for record in handoffs)
              for route in ("custom_mail", "inquiry_reply", "historical_followup")}
    contact_results = {result: sum(record.contact_result == result for record in direct_completed)
                       for result in ("안내 완료", "추가 진행 예정", "연락 안 닿음")}
    return {
        "totalRequestCount": len(handoffs),
        "completedRequestCount": len(completed),
        "salesPerformanceCount": len(performances),
        "conversionPerformanceCount": len(conversion_performances),
        "salesPerformanceConversionRate": (
            len(conversion_performances) / len(handoffs) * 100 if handoffs else None
        ),
        "directCompletedCount": len(direct_completed),
        "contactResults": contact_results,
        "handoffCustomerCount": len(handoff_customers),
        "handoffCompanyCount": len(companies),
        "handoffRecordCount": len(handoffs),
        "salesInquiryCount": len(performances),
        "salesInquiryCustomerCount": len(performance_customers),
        "conversionCustomerCount": len({record.customer_key for record in conversion_performances}),
        "salesInquiryConversionRate": (
            len(conversion_performances) / len(handoffs) * 100 if handoffs else None
        ),
        "processingStatus": statuses,
        "routes": routes,
    }


def _candidate_id(event_id: str, email: str) -> str:
    return f"SC:{event_id}:{hashlib.sha256(email.encode('utf-8')).hexdigest()[:24]}"


def existing_analysis_candidate_ids(con: sqlite3.Connection, event_id: str) -> list[str]:
    pairs = {(record.event_id, record.customer_email) for record in records(con, event_id)
             if record.verified_handoff and record.event_id and record.customer_email}
    result = []
    for linked_event, email in sorted(pairs):
        candidate_id = _candidate_id(linked_event, email)
        if con.execute("SELECT 1 FROM sales_candidates WHERE candidate_id=?", (candidate_id,)).fetchone():
            result.append(candidate_id)
    return result


def prepare_analysis_candidates(con: sqlite3.Connection, event_id: str) -> list[str]:
    """Persist only the analysis cache needed for actual handed-off customers."""
    timestamp = now().isoformat(timespec="seconds")
    target_records = [record for record in records(con, event_id)
                      if record.verified_handoff and record.event_id and record.customer_email]
    candidate_ids: set[str] = set()
    for record in target_records:
        candidate_id = _candidate_id(record.event_id, record.customer_email)
        candidate_ids.add(candidate_id)
        customer = con.execute("SELECT company_key FROM customers WHERE lower(email)=lower(?)", (record.customer_email,)).fetchone()
        con.execute(
            """INSERT INTO sales_candidates (
                 candidate_id,event_id,customer_email,company_key,source_type,sales_status_raw,contact_mode_raw,
                 sales_triggers_raw,prerequisite_status,handoff_status,contact_status,current_assignee,created_at,updated_at
               ) VALUES (?,?,?,?,?,?,?,?, 'reviewable','transferred','not_applicable',?,?,?)
               ON CONFLICT(candidate_id) DO UPDATE SET
                 current_assignee=COALESCE(sales_candidates.current_assignee,excluded.current_assignee),
                 updated_at=excluded.updated_at""",
            (candidate_id, record.event_id, record.customer_email, customer["company_key"] if customer else None,
             "actual_handoff", "실제 영업 전달", record.route, record.customer_text or record.staff_context or "실제 영업 전달",
             SALES_DEPARTMENT, timestamp, timestamp),
        )
        payload = {
            "source_type": record.source_type,
            "event_id": record.event_id,
            "customer_text": record.customer_text,
            "staff_action_or_result": record.staff_context,
            "route": record.route,
        }
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        response_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        evidence_id = "SPE:" + hashlib.sha256(record.source_record_key.encode("utf-8")).hexdigest()[:24]
        previous = con.execute("SELECT response_hash FROM sales_candidate_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        if previous and previous["response_hash"] != response_hash:
            con.execute("DELETE FROM sales_evidence_types WHERE evidence_id=?", (evidence_id,))
            con.execute("DELETE FROM sales_demand_analysis_items WHERE evidence_id=?", (evidence_id,))
        con.execute(
            """INSERT INTO sales_candidate_evidence
                 (evidence_id,candidate_id,source_type,source_record_key,reason_text,response_hash,
                  source_payload_json,source_response_hash,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(evidence_id) DO UPDATE SET
                 candidate_id=excluded.candidate_id, source_type=excluded.source_type,
                 source_record_key=excluded.source_record_key, reason_text=excluded.reason_text,
                 response_hash=excluded.response_hash, source_payload_json=excluded.source_payload_json,
                 source_response_hash=excluded.source_response_hash, updated_at=excluded.updated_at""",
            (evidence_id, candidate_id, record.source_type, record.source_record_key,
             record.customer_text or record.staff_context or "실제 영업 전달", response_hash,
             payload_json, response_hash, timestamp, timestamp),
        )
    return sorted(candidate_ids)
