"""Incremental LLM enrichment for the newsletter keyword pool.

The existing deterministic builder remains the source of truth for the current
pool.  This module adds an opt-in, reviewable enrichment layer: source rows are
fingerprinted, PII is redacted before transport, structured responses are
validated, and results are cached before any candidate is materialized.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from backend.db.conn import connect, now, read_env
from backend.newsletter_keywords import _hash, _valid, _normalized

ANALYSIS_VERSION = "newsletter-keyword-llm-v1"
DEFAULT_MODEL = "gpt-5.4-mini"
MAX_BATCH = 20
SOURCE_TYPES = ("event", "pre_question", "survey_q4", "survey_q5", "content")
REFINEMENT_ACTIONS = {"keep", "add", "rename", "merge", "deactivate"}


@dataclass(frozen=True)
class SourceRecord:
    source_type: str
    source_key: str
    text: str
    source_hash: str
    metadata: dict[str, Any]


class KeywordProvider(Protocol):
    model: str

    def extract(self, records: list[SourceRecord], existing: list[str]) -> dict[str, Any]: ...


def _stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _redact(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", text)
    text = re.sub(r"(?<!\d)(?:\+?82[- ]?)?0?1[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)", "[phone]", text)
    return re.sub(r"\s+", " ", text).strip()


def _safe_error(exc: Exception) -> str:
    message = type(exc).__name__
    if getattr(exc, "status_code", None):
        message += f" status={exc.status_code}"
    return message


def _record(source_type: str, source_key: str, text: Any, **metadata: Any) -> SourceRecord:
    redacted = _redact(text)
    return SourceRecord(source_type, source_key, redacted, _stable_hash(redacted), metadata)


def load_source_records(con) -> list[SourceRecord]:
    records: list[SourceRecord] = []
    for row in con.execute("SELECT event_id, event_name, event_type FROM events WHERE event_id <> 'E07'"):
        records.append(_record("event", row["event_id"], row["event_name"], event_type=row["event_type"]))
    for row in con.execute("SELECT rowid AS source_rowid, event_id, pre_question FROM participation WHERE event_id <> 'E07' AND COALESCE(is_test, 0)=0 AND attended='Y' AND TRIM(COALESCE(pre_question,''))<>''"):
        text = _redact(row["pre_question"])
        records.append(_record("pre_question", f"{row['event_id']}:{row['source_rowid']}:{_stable_hash(text)[:20]}", text, event_id=row["event_id"]))
    for code, field, source_type in (("Q4", "q4_helpful_content", "survey_q4"), ("Q5", "q5_wanted_topic", "survey_q5")):
        for row in con.execute(f"SELECT rowid AS source_rowid, survey_id, event_id, {field} AS text FROM surveys WHERE TRIM(COALESCE({field},''))<>''"):
            key = f"{row['survey_id'] or row['event_id']}:{row['source_rowid']}:{_stable_hash(_redact(row['text']))[:20]}"
            records.append(_record(source_type, key, row["text"], event_id=row["event_id"], question_code=code))
    for row in con.execute("SELECT content_id, title, topic, audience FROM contents"):
        text = " · ".join(filter(None, (_redact(row["title"]), _redact(row["topic"]), _redact(row["audience"]))))
        records.append(_record("content", row["content_id"], text, title=row["title"], topic=row["topic"], audience=row["audience"]))
    return records


def ensure_schema(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS newsletter_keyword_source_analysis (
            source_type TEXT NOT NULL,
            source_record_key TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            analysis_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','completed','no_match','failed','stale')),
            method TEXT NOT NULL CHECK(method IN ('rule','llm','fixture')),
            keywords_json TEXT NOT NULL DEFAULT '[]',
            evidence_json TEXT NOT NULL DEFAULT '[]',
            error TEXT,
            run_id TEXT NOT NULL,
            analyzed_at TEXT,
            PRIMARY KEY(source_type, source_record_key, analysis_version)
        );
        CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_source_status
          ON newsletter_keyword_source_analysis(status, analysis_version);
        CREATE TABLE IF NOT EXISTS newsletter_keyword_refinement_runs (
            run_id TEXT PRIMARY KEY,
            analysis_version TEXT NOT NULL,
            model TEXT NOT NULL,
            mode TEXT NOT NULL CHECK(mode IN ('estimate','fixture','llm')),
            status TEXT NOT NULL CHECK(status IN ('estimated','completed','partial','failed')),
            requested_count INTEGER NOT NULL DEFAULT 0,
            pending_count INTEGER NOT NULL DEFAULT 0,
            llm_calls INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER,
            output_tokens INTEGER,
            estimated_cost_usd REAL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS newsletter_keyword_refinement_items (
            run_id TEXT NOT NULL REFERENCES newsletter_keyword_refinement_runs(run_id),
            item_type TEXT NOT NULL CHECK(item_type IN ('extraction','merge_proposal')),
            source_type TEXT,
            source_record_key TEXT,
            payload_json TEXT NOT NULL,
            validated INTEGER NOT NULL CHECK(validated IN (0,1)),
            applied INTEGER NOT NULL DEFAULT 0 CHECK(applied IN (0,1)),
            PRIMARY KEY(run_id, item_type, source_type, source_record_key)
        );
        """
    )


def _existing_keywords(con) -> list[str]:
    return [row[0] for row in con.execute("SELECT keyword_name FROM newsletter_keyword_candidates WHERE active=1 ORDER BY keyword_name")]


def pending_records(con, records: list[SourceRecord]) -> list[SourceRecord]:
    pending: list[SourceRecord] = []
    for record in records:
        row = con.execute(
            "SELECT source_hash, status FROM newsletter_keyword_source_analysis WHERE source_type=? AND source_record_key=? AND analysis_version=?",
            (record.source_type, record.source_key, ANALYSIS_VERSION),
        ).fetchone()
        if not row or row[0] != record.source_hash or row[1] in ("failed", "pending", "stale"):
            pending.append(record)
    return pending


def mark_deleted_sources(con, records: list[SourceRecord]) -> int:
    current = {(r.source_type, r.source_key) for r in records}
    stale = 0
    rows = con.execute("SELECT source_type, source_record_key FROM newsletter_keyword_source_analysis WHERE analysis_version=? AND status NOT IN ('stale','failed')", (ANALYSIS_VERSION,)).fetchall()
    for row in rows:
        if (row[0], row[1]) not in current:
            con.execute("UPDATE newsletter_keyword_source_analysis SET status='stale', analyzed_at=? WHERE source_type=? AND source_record_key=? AND analysis_version=?", (now().isoformat(timespec="seconds"), row[0], row[1], ANALYSIS_VERSION))
            stale += 1
    return stale


def _validate_keywords(payload: Any, source_keys: set[str]) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("LLM output must contain a results array")
    validated: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for item in payload["results"]:
        if not isinstance(item, dict) or item.get("source_record_key") not in source_keys:
            raise ValueError("LLM output contains an unknown source_record_key")
        source_key = item["source_record_key"]
        if source_key in seen_keys:
            raise ValueError("LLM output contains duplicate source_record_key values")
        seen_keys.add(source_key)
        keywords = []
        for keyword in item.get("keywords", []):
            if not isinstance(keyword, dict):
                continue
            name = str(keyword.get("name") or "").strip()
            evidence = str(keyword.get("evidence") or "").strip()
            if _valid(name) and evidence and "@" not in name and "[email]" not in evidence and "[phone]" not in evidence:
                keywords.append({"name": name, "type": str(keyword.get("type") or "topic"), "evidence": evidence})
        validated.append({"source_record_key": source_key, "keywords": keywords[:8]})
    if seen_keys != source_keys:
        raise ValueError(f"LLM output is missing {len(source_keys - seen_keys)} source records")
    return {"results": validated}


def _validate_refinement(payload: Any, existing: set[str], proposed: set[str]) -> dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("refinement output must contain an items array")
    result = []
    for item in payload["items"]:
        if not isinstance(item, dict) or item.get("action") not in REFINEMENT_ACTIONS:
            raise ValueError("refinement output contains an invalid action")
        current = str(item.get("current") or "").strip()
        target = str(item.get("target") or "").strip()
        if item["action"] in {"rename", "merge", "deactivate"} and current not in existing:
            raise ValueError("refinement references an unknown existing keyword")
        if item["action"] in {"rename", "merge"} and (not _valid(target) or "@" in target):
            raise ValueError("refinement contains an invalid target keyword")
        reason = str(item.get("reason") or "").strip()
        if not reason:
            raise ValueError("refinement item is missing a reason")
        result.append({"action": item["action"], "current": current, "target": target, "reason": reason})
    return {"items": result}


class FixtureKeywordProvider:
    model = "fixture"

    def __init__(self, mapping: dict[str, list[str]]):
        self.mapping = mapping

    def extract(self, records: list[SourceRecord], existing: list[str]) -> dict[str, Any]:
        return {"results": [{"source_record_key": r.source_key, "keywords": [{"name": name, "type": "topic", "evidence": r.text} for name in self.mapping.get(r.source_key, [])]} for r in records]}


class OpenAIKeywordProvider:
    model: str

    def __init__(self, model: str | None = None, prefer_project_env: bool = True):
        api_key = read_env("OPENAI_API_KEY", prefer_file=prefer_project_env)
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")
        from openai import OpenAI
        base_url = read_env("OPENAI_BASE_URL", prefer_file=prefer_project_env)
        self.client = OpenAI(api_key=api_key, **({"base_url": base_url} if base_url else {}))
        self.model = model or read_env("OPENAI_MODEL", prefer_file=prefer_project_env) or DEFAULT_MODEL

    def extract(self, records: list[SourceRecord], existing: list[str]) -> dict[str, Any]:
        payload = [{"source_record_key": r.source_key, "source_type": r.source_type, "text": r.text, "metadata": r.metadata} for r in records]
        instructions = {
            "task": "Extract only concrete newsletter topics actually supported by the supplied source text.",
            "existing_keywords": existing,
            "sources": payload,
            "rules": [
                "Return JSON only.",
                "Return exactly one results item for every supplied source_record_key, including an empty keywords array when no interest is present.",
                "Use concise Korean noun phrases; return [] when no meaningful interest exists.",
                "Use existing keywords when semantically equivalent, otherwise propose a new phrase.",
                "Do not infer facts not present in the source; do not invent content body details.",
                "Do not return names, emails, phone numbers, or other personal identifiers.",
                "Every evidence string must be copied or tightly quoted from the supplied source text.",
            ],
            "output_schema": {"results": [{"source_record_key": "string", "keywords": [{"name": "string", "type": "topic|audience|event_or_content", "evidence": "string"}]}]},
        }
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You extract evidence-grounded Korean newsletter keyword candidates. Follow the JSON schema exactly."},
                {"role": "user", "content": json.dumps(instructions, ensure_ascii=False)},
            ],
        )
        content = response.choices[0].message.content or "{}"
        result = json.loads(content)
        usage = getattr(response, "usage", None)
        if usage is not None:
            result["_usage"] = {"input_tokens": getattr(usage, "prompt_tokens", 0), "output_tokens": getattr(usage, "completion_tokens", 0)}
        return result

    def refine(self, existing: list[str], proposed: list[str]) -> dict[str, Any]:
        instructions = {
            "task": "Review newsletter keyword wording and semantic duplicates without inventing unsupported topics.",
            "existing_keywords": existing,
            "new_proposals": proposed,
            "rules": [
                "Return JSON only.",
                "Keep related but independently useful topics separate.",
                "Only propose rename or merge when the meaning is genuinely equivalent.",
                "Do not deactivate a keyword solely because it lacks direct content evidence.",
                "Every item must include a concise reason grounded in the supplied names.",
            ],
            "output_schema": {"items": [{"action": "keep|add|rename|merge|deactivate", "current": "string", "target": "string", "reason": "string"}]},
        }
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You review Korean newsletter keyword candidates conservatively. Follow the JSON schema exactly."},
                {"role": "user", "content": json.dumps(instructions, ensure_ascii=False)},
            ],
        )
        result = json.loads(response.choices[0].message.content or "{}")
        usage = getattr(response, "usage", None)
        if usage is not None:
            result["_usage"] = {"input_tokens": getattr(usage, "prompt_tokens", 0), "output_tokens": getattr(usage, "completion_tokens", 0)}
        return result


def estimate(db_path: str | Path | None = None) -> dict[str, Any]:
    con = connect(db_path)
    ensure_schema(con)
    records = load_source_records(con)
    stale_count = mark_deleted_sources(con, records)
    pending = pending_records(con, records)
    extraction_calls = (len(pending) + MAX_BATCH - 1) // MAX_BATCH
    refinement_calls = 1 if pending else 0
    calls = extraction_calls + refinement_calls
    # Cost is intentionally an upper-bound estimate.  Actual usage is recorded
    # from the provider response and never inferred from customer data.
    input_tokens = 0 if not pending else sum(max(1, len(r.text) // 3) for r in pending) + extraction_calls * 500 + (len(_existing_keywords(con)) + len(pending)) * 3
    output_tokens = 0 if not pending else len(pending) * 45
    model = read_env("OPENAI_MODEL", prefer_file=True) or DEFAULT_MODEL
    con.commit()
    con.close()
    return {"model": model, "source_count": len(records), "pending_count": len(pending), "stale_count": stale_count, "extraction_calls": extraction_calls, "refinement_calls": refinement_calls, "calls": calls, "estimated_input_tokens": input_tokens, "estimated_output_tokens": output_tokens, "estimated_cost_usd": None, "cost_note": "모델 단가표를 확인하지 못해 금액은 산정하지 않았습니다."}


def run_fixture(db_path: str | Path, mapping: dict[str, list[str]]) -> dict[str, Any]:
    con = connect(db_path)
    ensure_schema(con)
    records = load_source_records(con)
    stale_count = mark_deleted_sources(con, records)
    pending = pending_records(con, records)
    run_id = uuid.uuid4().hex
    started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO newsletter_keyword_refinement_runs(run_id,analysis_version,model,mode,status,requested_count,pending_count,started_at) VALUES(?,?,?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, "fixture", "fixture", "estimated", len(records), len(pending), started))
    provider = FixtureKeywordProvider(mapping)
    results = provider.extract(pending, _existing_keywords(con))
    validated = _validate_keywords(results, {r.source_key for r in pending})
    for record, item in zip(pending, validated["results"]):
        names = [x["name"] for x in item["keywords"]]
        con.execute("INSERT OR REPLACE INTO newsletter_keyword_source_analysis(source_type,source_record_key,source_hash,analysis_version,status,method,keywords_json,evidence_json,run_id,analyzed_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (record.source_type, record.source_key, record.source_hash, ANALYSIS_VERSION, "completed" if names else "no_match", "fixture", json.dumps(names, ensure_ascii=False), json.dumps(item["keywords"], ensure_ascii=False), run_id, now().isoformat(timespec="seconds")))
        con.execute("INSERT INTO newsletter_keyword_refinement_items(run_id,item_type,source_type,source_record_key,payload_json,validated) VALUES(?,?,?,?,?,1)", (run_id, "extraction", record.source_type, record.source_key, json.dumps(item, ensure_ascii=False)))
    con.execute("UPDATE newsletter_keyword_refinement_runs SET status='completed',llm_calls=0,completed_at=? WHERE run_id=?", (now().isoformat(timespec="seconds"), run_id))
    con.commit()
    con.close()
    return {"run_id": run_id, "mode": "fixture", "pending_count": len(pending), "processed": len(validated["results"]), "llm_calls": 0}


def run_llm(db_path: str | Path, apply: bool = False, model: str | None = None, prefer_project_env: bool = True) -> dict[str, Any]:
    """Analyze only changed sources and cache validated results.

    ``apply`` is deliberately explicit. Without it, no candidate/evidence row
    is changed; this makes a cloned DB the safe place to review proposals.
    """
    con = connect(db_path)
    ensure_schema(con)
    records = load_source_records(con)
    stale_count = mark_deleted_sources(con, records)
    pending = pending_records(con, records)
    provider = OpenAIKeywordProvider(model, prefer_project_env=prefer_project_env)
    run_id = uuid.uuid4().hex
    started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO newsletter_keyword_refinement_runs(run_id,analysis_version,model,mode,status,requested_count,pending_count,started_at) VALUES(?,?,?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, provider.model, "llm", "estimated", len(records), len(pending), started))
    calls = 0
    input_tokens = output_tokens = 0
    try:
        existing = _existing_keywords(con)
        for offset in range(0, len(pending), MAX_BATCH):
            batch = pending[offset:offset + MAX_BATCH]
            raw = provider.extract(batch, existing)
            validated = _validate_keywords(raw, {r.source_key for r in batch})
            usage = raw.get("_usage", {}) if isinstance(raw, dict) else {}
            input_tokens += int(usage.get("input_tokens", 0) or 0)
            output_tokens += int(usage.get("output_tokens", 0) or 0)
            by_key = {item["source_record_key"]: item for item in validated["results"]}
            for record in batch:
                item = by_key[record.source_key]
                names = [x["name"] for x in item["keywords"]]
                con.execute("INSERT OR REPLACE INTO newsletter_keyword_source_analysis(source_type,source_record_key,source_hash,analysis_version,status,method,keywords_json,evidence_json,run_id,analyzed_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (record.source_type, record.source_key, record.source_hash, ANALYSIS_VERSION, "completed" if names else "no_match", "llm", json.dumps(names, ensure_ascii=False), json.dumps(item["keywords"], ensure_ascii=False), run_id, now().isoformat(timespec="seconds")))
                con.execute("INSERT INTO newsletter_keyword_refinement_items(run_id,item_type,source_type,source_record_key,payload_json,validated) VALUES(?,?,?,?,?,1)", (run_id, "extraction", record.source_type, record.source_key, json.dumps(item, ensure_ascii=False)))
                if apply:
                    for keyword in item["keywords"]:
                        name = keyword["name"]
                        normalized = _normalized(name)
                        keyword_id = f"kw-{_hash(normalized)[:20]}"
                        timestamp = now().isoformat(timespec="seconds")
                        con.execute("INSERT INTO newsletter_keyword_candidates(keyword_id,keyword_name,normalized_name,active,occurrence_count,build_version,last_run_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(normalized_name) DO UPDATE SET keyword_name=excluded.keyword_name,active=1,updated_at=excluded.updated_at,last_run_id=excluded.last_run_id", (keyword_id, name, normalized, 1, 0, ANALYSIS_VERSION, run_id, timestamp, timestamp))
                        con.execute("INSERT OR REPLACE INTO newsletter_keyword_evidence(keyword_id,source_type,source_record_key,evidence_text,occurrence_count,last_run_id) VALUES(?,?,?,?,1,?)", (keyword_id, record.source_type, record.source_key, keyword["evidence"], run_id))
            calls += 1
        status = "completed"
        con.execute("UPDATE newsletter_keyword_refinement_runs SET status=?,llm_calls=?,input_tokens=?,output_tokens=?,completed_at=? WHERE run_id=?", (status, calls, input_tokens, output_tokens, now().isoformat(timespec="seconds"), run_id))
        con.commit()
    except Exception as exc:
        con.rollback()
        finished = now().isoformat(timespec="seconds")
        con.execute("INSERT OR REPLACE INTO newsletter_keyword_refinement_runs(run_id,analysis_version,model,mode,status,requested_count,pending_count,llm_calls,input_tokens,output_tokens,started_at,completed_at,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, provider.model, "llm", "failed", len(records), len(pending), calls, input_tokens, output_tokens, started, finished, _safe_error(exc)))
        for record in pending:
            con.execute("INSERT OR REPLACE INTO newsletter_keyword_source_analysis(source_type,source_record_key,source_hash,analysis_version,status,method,keywords_json,evidence_json,error,run_id,analyzed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (record.source_type, record.source_key, record.source_hash, ANALYSIS_VERSION, "failed", "llm", "[]", "[]", _safe_error(exc), run_id, finished))
        con.commit()
        con.close()
        raise
    con.close()
    return {"run_id": run_id, "mode": "llm", "model": provider.model, "pending_count": len(pending), "stale_count": stale_count, "llm_calls": calls, "input_tokens": input_tokens, "output_tokens": output_tokens, "applied": apply}


def run_refinement(db_path: str | Path, model: str | None = None, prefer_project_env: bool = True) -> dict[str, Any]:
    """Create a reviewable semantic refinement proposal from cached extractions."""
    con = connect(db_path)
    ensure_schema(con)
    existing = _existing_keywords(con)
    rows = con.execute("SELECT keywords_json FROM newsletter_keyword_source_analysis WHERE analysis_version=? AND status IN ('completed','no_match')", (ANALYSIS_VERSION,)).fetchall()
    proposed = sorted({name for row in rows for name in json.loads(row[0] or "[]") if name and name not in existing})
    provider = OpenAIKeywordProvider(model, prefer_project_env=prefer_project_env)
    run_id = uuid.uuid4().hex
    started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO newsletter_keyword_refinement_runs(run_id,analysis_version,model,mode,status,requested_count,pending_count,started_at) VALUES(?,?,?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, provider.model, "llm", "estimated", len(existing), len(proposed), started))
    try:
        raw = provider.refine(existing, proposed)
        validated = _validate_refinement(raw, set(existing), set(proposed) | set(existing))
        con.execute("INSERT INTO newsletter_keyword_refinement_items(run_id,item_type,source_type,source_record_key,payload_json,validated) VALUES(?,?,?,?,?,1)", (run_id, "merge_proposal", None, None, json.dumps(validated, ensure_ascii=False)))
        usage = raw.get("_usage", {})
        con.execute("UPDATE newsletter_keyword_refinement_runs SET status='completed',llm_calls=1,input_tokens=?,output_tokens=?,completed_at=? WHERE run_id=?", (usage.get("input_tokens", 0), usage.get("output_tokens", 0), now().isoformat(timespec="seconds"), run_id))
        con.commit()
    except Exception as exc:
        con.rollback()
        finished = now().isoformat(timespec="seconds")
        con.execute("INSERT OR REPLACE INTO newsletter_keyword_refinement_runs(run_id,analysis_version,model,mode,status,requested_count,pending_count,llm_calls,started_at,completed_at,error) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, provider.model, "llm", "failed", len(existing), len(proposed), 0, started, finished, _safe_error(exc)))
        con.commit()
        con.close()
        raise
    con.close()
    return {"run_id": run_id, "mode": "llm-refinement", "model": provider.model, "existing_count": len(existing), "proposed_count": len(proposed), "llm_calls": 1, "applied": False}
