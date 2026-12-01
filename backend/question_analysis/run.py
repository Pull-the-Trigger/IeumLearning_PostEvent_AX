"""Persist deterministic Q01~Q08 pre-question classifications."""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
import uuid
from collections import Counter
from pathlib import Path

from backend.app.personal_mail import question_topic
from backend.db.conn import connect, now

ANALYSIS_VERSION = "pre-question-q01-q08-v1"
MEANINGLESS = {"없음", "없습니다", "없어요", "없다", "none", "na", "-"}

def _norm(value: str | None) -> str:
    return " ".join((value or "").strip().split())

def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS question_analysis_runs (
        run_id TEXT PRIMARY KEY, analysis_version TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
        requested_count INTEGER NOT NULL DEFAULT 0, classified_count INTEGER NOT NULL DEFAULT 0,
        unclassified_count INTEGER NOT NULL DEFAULT 0, failed_count INTEGER NOT NULL DEFAULT 0,
        started_at TEXT NOT NULL, completed_at TEXT, error TEXT
    );
    CREATE TABLE IF NOT EXISTS question_analysis_items (
        response_key TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(event_id),
        email_hash TEXT NOT NULL, question_hash TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending','completed','unclassified','failed','empty')),
        stable_identity INTEGER NOT NULL DEFAULT 1 CHECK (stable_identity IN (0,1)),
        run_id TEXT NOT NULL REFERENCES question_analysis_runs(run_id), error TEXT, analyzed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS question_response_types (
        response_key TEXT NOT NULL REFERENCES question_analysis_items(response_key),
        question_code TEXT NOT NULL CHECK (question_code IN ('Q01','Q02','Q03','Q04','Q05','Q06','Q07','Q08')),
        question_hash TEXT NOT NULL, source TEXT NOT NULL CHECK (source IN ('rule','llm')),
        run_id TEXT NOT NULL REFERENCES question_analysis_runs(run_id),
        PRIMARY KEY (response_key, question_code, question_hash)
    );
    CREATE INDEX IF NOT EXISTS idx_question_items_event_status ON question_analysis_items(event_id, status);
    CREATE INDEX IF NOT EXISTS idx_question_types_code ON question_response_types(question_code);
    """)

def _source_rows(con: sqlite3.Connection, event_id: str | None = None):
    sql = """SELECT event_id, email, pre_question FROM participation
             WHERE event_id <> 'E07' AND COALESCE(is_test, 0) = 0 AND attended = 'Y'
               AND TRIM(COALESCE(pre_question, '')) <> ''"""
    params: tuple[str, ...] = ()
    if event_id:
        sql += " AND event_id = ?"; params = (event_id,)
    return con.execute(sql + " ORDER BY event_id, email", params).fetchall()

def analyze(db_path: str | Path | None = None, event_id: str | None = None, dry_run: bool = False):
    con = connect(db_path); ensure_schema(con)
    work = []
    for event, email, raw in _source_rows(con, event_id):
        question = _norm(raw); email_norm = email.strip().lower()
        key = _hash(f"{event}|{email_norm}"); qhash = _hash(question)
        code = None if question.rstrip('.').strip().lower() in MEANINGLESS else question_topic(question)
        work.append((key, event, _hash(email_norm), qhash, code))
    pending = []
    for item in work:
        existing = con.execute("SELECT question_hash, status FROM question_analysis_items WHERE response_key=?", (item[0],)).fetchone()
        if not existing or existing[0] != item[3] or existing[1] in ("pending", "failed"):
            pending.append(item)
    result = {"analysis_version": ANALYSIS_VERSION, "responses": len(work), "pending": len(pending), "llm_calls": 0,
              "rules": dict(sorted(Counter(item[4] for item in work if item[4]).items())),
              "unclassified": sum(item[4] is None for item in work)}
    if dry_run:
        con.close(); return result
    run_id = uuid.uuid4().hex; started = now().isoformat(timespec="seconds")
    con.execute("INSERT INTO question_analysis_runs(run_id,analysis_version,status,requested_count,started_at) VALUES(?,?,?,?,?)", (run_id, ANALYSIS_VERSION, "running", len(pending), started))
    con.commit()  # 실패해서 rollback 해도 run 행은 남아 failed 로 기록
    try:
        pending_keys = {item[0] for item in pending}
        for key, event, email_hash, qhash, code in work:
            if key not in pending_keys: continue
            status = "completed" if code else "unclassified"
            con.execute("""INSERT INTO question_analysis_items(response_key,event_id,email_hash,question_hash,status,stable_identity,run_id,analyzed_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(response_key) DO UPDATE SET event_id=excluded.event_id,email_hash=excluded.email_hash,question_hash=excluded.question_hash,status=excluded.status,stable_identity=excluded.stable_identity,run_id=excluded.run_id,error=NULL,analyzed_at=excluded.analyzed_at""", (key,event,email_hash,qhash,status,1,run_id,started))
            con.execute("DELETE FROM question_response_types WHERE response_key=?", (key,))
            if code:
                con.execute("INSERT INTO question_response_types(response_key,question_code,question_hash,source,run_id) VALUES(?,?,?,?,?)", (key,code,qhash,"rule",run_id))
        classified = sum(item[4] is not None for item in pending)
        con.execute("UPDATE question_analysis_runs SET status='completed',classified_count=?,unclassified_count=?,completed_at=? WHERE run_id=?", (classified,len(pending)-classified,now().isoformat(timespec="seconds"),run_id)); con.commit()
    except Exception:
        con.rollback(); con.execute("UPDATE question_analysis_runs SET status='failed',completed_at=?,error=? WHERE run_id=?", (now().isoformat(timespec="seconds"),"classification failed",run_id)); con.commit(); raise
    finally: con.close()
    result.update({"run_id": run_id, "classified": sum(item[4] is not None for item in pending), "reused": len(work)-len(pending)})
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser(); parser.add_argument("--db"); parser.add_argument("--event"); parser.add_argument("--dry-run", action="store_true"); args = parser.parse_args()
    print(analyze(args.db, args.event, args.dry_run))
