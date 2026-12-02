"""Idempotent Q4/Q5 topic analysis.

The module deliberately runs independently from the core data reload.  It creates
only its own tables and keeps the last successful topic mapping when a later LLM
attempt fails.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from openai import OpenAI

from backend.db.conn import connect, now, read_env

ANALYSIS_VERSION = "q4-q5-topic-v1"
DEFAULT_MODEL = "gpt-5.4-mini"
QUESTION_FIELDS = {"Q4": "q4_helpful_content", "Q5": "q5_wanted_topic"}


@dataclass(frozen=True)
class Response:
    event_id: str
    question_code: str
    survey_id: str
    response_key: str
    response_hash: str
    text: str
    stable_identity: bool


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def ensure_schema(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS survey_analysis_runs (
            run_id TEXT PRIMARY KEY, analysis_version TEXT NOT NULL, model TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
            requested_count INTEGER NOT NULL DEFAULT 0, analyzed_count INTEGER NOT NULL DEFAULT 0,
            failed_count INTEGER NOT NULL DEFAULT 0, started_at TEXT NOT NULL, completed_at TEXT, error TEXT
        );
        CREATE TABLE IF NOT EXISTS survey_topics (
            topic_id TEXT PRIMARY KEY, question_code TEXT NOT NULL CHECK (question_code IN ('Q4','Q5')),
            topic_key TEXT NOT NULL, topic_name TEXT NOT NULL, normalized_name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)), created_at TEXT NOT NULL,
            last_seen_run_id TEXT REFERENCES survey_analysis_runs(run_id),
            UNIQUE(question_code, normalized_name)
        );
        CREATE TABLE IF NOT EXISTS survey_analysis_items (
            response_key TEXT NOT NULL, event_id TEXT NOT NULL REFERENCES events(event_id),
            question_code TEXT NOT NULL CHECK (question_code IN ('Q4','Q5')), survey_id TEXT,
            response_hash TEXT NOT NULL, successful_hash TEXT,
            status TEXT NOT NULL CHECK (status IN ('pending','completed','failed','empty')),
            stable_identity INTEGER NOT NULL DEFAULT 1 CHECK (stable_identity IN (0,1)),
            run_id TEXT NOT NULL REFERENCES survey_analysis_runs(run_id), error TEXT, analyzed_at TEXT,
            PRIMARY KEY(response_key, question_code)
        );
        CREATE TABLE IF NOT EXISTS survey_response_topics (
            response_key TEXT NOT NULL, question_code TEXT NOT NULL CHECK (question_code IN ('Q4','Q5')),
            response_hash TEXT NOT NULL, topic_id TEXT NOT NULL REFERENCES survey_topics(topic_id),
            confidence REAL, is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
            run_id TEXT NOT NULL REFERENCES survey_analysis_runs(run_id),
            PRIMARY KEY(response_key, question_code, response_hash, topic_id),
            FOREIGN KEY(response_key, question_code) REFERENCES survey_analysis_items(response_key, question_code)
        );
        CREATE INDEX IF NOT EXISTS idx_survey_analysis_items_event_question
            ON survey_analysis_items(event_id, question_code, status);
        """
    )


def _response_key(row: dict[str, Any], question_code: str, text: str) -> tuple[str, bool]:
    email = _norm(row.get("email")).lower()
    event_id = _norm(row.get("event_id"))
    date = _norm(row.get("response_date"))
    if email:
        return _hash(f"{event_id}|{question_code}|{email}|{date}"), True
    # Anonymous rows are never merged, even when their text is identical.  The
    # source row is a fallback identity and is marked unstable for re-import review.
    return _hash(f"{event_id}|{question_code}|anonymous|{date}|{row.get('survey_id')}"), False


def load_responses(con, event_ids: list[str] | None = None) -> list[Response]:
    rows = [dict(r) for r in con.execute("SELECT * FROM surveys WHERE COALESCE(event_id, '') <> 'E07'")]
    if event_ids:
        rows = [r for r in rows if r.get("event_id") in event_ids]
    result: list[Response] = []
    for row in rows:
        for question_code, field in QUESTION_FIELDS.items():
            text = _norm(row.get(field))
            key, stable = _response_key(row, question_code, text)
            result.append(Response(row["event_id"], question_code, row["survey_id"], key, _hash(text), text, stable))
    return result


def _topic_catalog(con, question_code: str) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT topic_name FROM survey_topics WHERE question_code = ? AND active = 1 ORDER BY topic_name",
        (question_code,),
    )]


def _client() -> tuple[OpenAI, str]:
    api_key = read_env("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=api_key), read_env("OPENAI_MODEL") or DEFAULT_MODEL


def _analyze_batch(client: OpenAI, model: str, question_code: str, responses: list[Response], catalog: list[str]) -> dict[str, Any]:
    purpose = "주요 긍정 평가 요인" if question_code == "Q4" else "향후 희망 교육 주제"
    payload = [{"response_key": r.response_key, "text": r.text} for r in responses]
    instructions = {
        "purpose": purpose,
        "existing_topics": catalog,
        "responses": payload,
        "rules": [
            "Return JSON only.", "Use existing topics when semantically equivalent.",
            "Create a concise Korean topic only when no existing topic fits.",
            "Allow multiple topics per response, never duplicate a topic per response.",
            "Mark empty or meaningless responses meaningful=false and assign no topics.",
            "Use only evidence in the supplied text; response_key is opaque and contains no PII.",
        ],
        "output_schema": {"responses": [{"response_key": "string", "meaningful": True, "topics": [{"name": "string", "confidence": 0.0, "is_primary": True}]}]},
    }
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "You classify survey free-text answers. Follow the requested JSON schema exactly."},
            {"role": "user", "content": json.dumps(instructions, ensure_ascii=False)},
        ],
    )
    return json.loads(response.choices[0].message.content or "{}")


def _topic_id(question_code: str, name: str) -> str:
    return f"{question_code.lower()}-{_hash(_norm(name).lower())[:16]}"


def pending_responses(con, responses: list[Response]) -> list[Response]:
    """아직 분석 안 된 응답: 기록이 없거나, 성공한 뒤 내용이 바뀌었거나, 실패·진행 중으로 남은 것."""
    pending = []
    for r in responses:
        item = con.execute(
            "SELECT response_hash, successful_hash, status FROM survey_analysis_items WHERE response_key = ? AND question_code = ?",
            (r.response_key, r.question_code),
        ).fetchone()
        if not item or item[1] != r.response_hash or item[2] in ("failed", "pending"):
            pending.append(r)
    return pending


def analyze(db_path=None, event_ids: list[str] | None = None, dry_run: bool = False) -> dict[str, Any]:
    con = connect(db_path)
    ensure_schema(con)
    responses = load_responses(con, event_ids)
    meaningful_responses = [r for r in responses if r.text]
    pending = pending_responses(con, meaningful_responses)
    model = read_env("OPENAI_MODEL") or DEFAULT_MODEL
    if dry_run:
        con.close()
        return {"model": model, "responses": len(responses), "valid_responses": len(meaningful_responses), "pending": len(pending), "calls": len({(r.event_id, r.question_code) for r in pending})}
    run_id = uuid.uuid4().hex
    started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO survey_analysis_runs(run_id,analysis_version,model,status,requested_count,started_at) VALUES(?,?,?,?,?,?)", (run_id, ANALYSIS_VERSION, model, "running", len(pending), started))
    for r in responses:
        if not r.text:
            con.execute("INSERT INTO survey_analysis_items(response_key,event_id,question_code,survey_id,response_hash,successful_hash,status,stable_identity,run_id,analyzed_at) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(response_key,question_code) DO UPDATE SET response_hash=excluded.response_hash,status='empty',run_id=excluded.run_id,error=NULL,analyzed_at=excluded.analyzed_at", (r.response_key,r.event_id,r.question_code,r.survey_id,r.response_hash,r.response_hash,"empty",int(r.stable_identity),run_id,started))
    con.commit()
    if not pending:
        con.execute("UPDATE survey_analysis_runs SET status='completed', completed_at=? WHERE run_id=?", (now().isoformat(timespec="seconds"), run_id)); con.commit(); con.close()
        return {"run_id": run_id, "model": model, "calls": 0, "reused": len(responses)}
    client, model = _client()
    completed = failed = 0
    for (event_id, question_code), group in _groups(pending):
        for r in group:
            con.execute("INSERT INTO survey_analysis_items(response_key,event_id,question_code,survey_id,response_hash,successful_hash,status,stable_identity,run_id) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(response_key,question_code) DO UPDATE SET response_hash=excluded.response_hash,status='pending',run_id=excluded.run_id,error=NULL", (r.response_key,r.event_id,r.question_code,r.survey_id,r.response_hash,None,"pending",int(r.stable_identity),run_id))
        con.commit()
        try:
            result = _analyze_batch(client, model, question_code, group, _topic_catalog(con, question_code))
            by_key = {x.get("response_key"): x for x in result.get("responses", [])}
            for r in group:
                item = by_key.get(r.response_key, {})
                names = [] if not item.get("meaningful", True) else list(dict.fromkeys(_norm(t.get("name")) for t in item.get("topics", []) if _norm(t.get("name"))))
                if not r.text or not names:
                    con.execute("UPDATE survey_analysis_items SET status='empty',successful_hash=?,analyzed_at=?,error=NULL WHERE response_key=? AND question_code=?", (r.response_hash,now().isoformat(timespec="seconds"),r.response_key,r.question_code))
                else:
                    for name in names:
                        tid = _topic_id(question_code, name)
                        con.execute("INSERT INTO survey_topics(topic_id,question_code,topic_key,topic_name,normalized_name,created_at,last_seen_run_id) VALUES(?,?,?,?,?,?,?) ON CONFLICT(question_code,normalized_name) DO UPDATE SET last_seen_run_id=excluded.last_seen_run_id,active=1", (tid,question_code,tid,name,_norm(name).lower(),now().isoformat(timespec="seconds"),run_id))
                        topic = con.execute("SELECT topic_id FROM survey_topics WHERE question_code=? AND normalized_name=?", (question_code,_norm(name).lower())).fetchone()
                        con.execute("INSERT OR REPLACE INTO survey_response_topics(response_key,question_code,response_hash,topic_id,confidence,is_primary,run_id) VALUES(?,?,?,?,?,?,?)", (r.response_key,question_code,r.response_hash,topic[0],None,int(name == names[0]),run_id))
                    con.execute("UPDATE survey_analysis_items SET status='completed',successful_hash=?,analyzed_at=?,error=NULL WHERE response_key=? AND question_code=?", (r.response_hash,now().isoformat(timespec="seconds"),r.response_key,r.question_code)); completed += 1
            con.commit()
        except Exception as exc:  # keep previous successful mappings; only mark this input failed
            con.rollback()
            for r in group:
                con.execute("INSERT INTO survey_analysis_items(response_key,event_id,question_code,survey_id,response_hash,successful_hash,status,stable_identity,run_id,error) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(response_key,question_code) DO UPDATE SET response_hash=excluded.response_hash,status='failed',run_id=excluded.run_id,error=excluded.error", (r.response_key,r.event_id,r.question_code,r.survey_id,r.response_hash,None,"failed",int(r.stable_identity),run_id,str(exc)[:500]))
            con.commit(); failed += len(group)
            if getattr(exc, "status_code", None) == 401:
                con.execute("UPDATE survey_analysis_runs SET status='failed',failed_count=?,completed_at=?,error=? WHERE run_id=?", (failed,now().isoformat(timespec="seconds"),"OpenAI authentication failed; stopped after first 401",run_id)); con.commit(); con.close()
                raise RuntimeError("OpenAI authentication failed; analysis stopped after the first 401 response") from exc
    status = "completed" if not failed else "partial"
    con.execute("UPDATE survey_analysis_runs SET status=?,analyzed_count=?,failed_count=?,completed_at=? WHERE run_id=?", (status,completed,failed,now().isoformat(timespec="seconds"),run_id)); con.commit(); con.close()
    return {"run_id": run_id, "model": model, "calls": len({(r.event_id, r.question_code) for r in pending}), "analyzed": completed, "failed": failed}


def _groups(items: list[Response]):
    groups: dict[tuple[str, str], list[Response]] = {}
    for item in items:
        groups.setdefault((item.event_id, item.question_code), []).append(item)
    return groups.items()
