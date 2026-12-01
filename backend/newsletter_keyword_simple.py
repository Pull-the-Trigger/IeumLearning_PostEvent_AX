"""Deterministic, non-LLM keyword candidate builder for newsletter topics."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.db.conn import connect, now
from backend.newsletter_keywords import ensure_schema

BUILD_VERSION = "newsletter-keywords-simple-v2"
PII_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\d)(?:\+?82[- ]?)?0?1[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+._-]*|[\uAC00-\uD7A3]+")
STOPWORDS = {
    "\uc548\ub155\ud558\uc138\uc694", "\uc548\ub155", "\uac10\uc0ac\ud569\ub2c8\ub2e4", "\uac10\uc0ac", "\uad81\uae08\ud569\ub2c8\ub2e4", "\uc54c\ub824\uc8fc\uc138\uc694", "\ubb34\uc5c7", "\uc5b4\ub5bb\uac8c",
    "\uacbd\uc6b0", "\uc5ec\ubd80", "\uc218", "\uac83", "\ub4f1", "\uad00\ub828", "\ud1b5\ud574", "\uc704\ud574", "\ubb38\uc758", "\uc9c8\ubb38", "\uc751\ub2f5",
    "\ub0b4\uc6a9", "\uc774\ud6c4", "\ud604\uc7ac", "\ud544\uc694", "\uc815\ub3c4", "\uadf8\ub9ac\uace0", "\ub610\ub294", "\ud558\ub098\uc694", "\uc88b\uc558\uc2b5\ub2c8\ub2e4",
}
ALLOWED_POS = {"NNG", "NNP", "SL", "SN"}
SUFFIX_POS = {"XSN"}
_KIWI: Any | None = None


@dataclass(frozen=True)
class SourceText:
    source_type: str
    source_key: str
    text: str


@dataclass(frozen=True)
class KiwiToken:
    form: str
    tag: str
    start: int
    end: int


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).strip().lower()
    return re.sub(r"[^0-9a-z\uAC00-\uD7A3]+", "", value)


def _clean(value: Any) -> str:
    value = PII_RE.sub(" ", unicodedata.normalize("NFKC", str(value or "")))
    return re.sub(r"\s+", " ", value).strip(" ,.;:!?·/\\|()[]{}")


def _valid(value: str) -> bool:
    normalized = _normalize(value)
    if not normalized or len(normalized) < 2 or len(value) > 40:
        return False
    if value in STOPWORDS or normalized in {_normalize(item) for item in STOPWORDS}:
        return False
    if "@" in value or re.search(r"\d{4,}|\d{2,}[-.]\d{2,}", value):
        return False
    return True


def _kiwi_tokens(text: str) -> list[KiwiToken]:
    global _KIWI
    try:
        from kiwipiepy import Kiwi

        if _KIWI is None:
            _KIWI = Kiwi()
        return [KiwiToken(t.form, t.tag, t.start, t.start + t.len) for t in _KIWI.tokenize(text)]
    except ImportError:
        return [KiwiToken(token, "NNG", match.start(), match.end()) for match in TOKEN_RE.finditer(text)]


def _atoms(text: str, tokens: list[KiwiToken]) -> list[tuple[str, str]]:
    """Merge adjacent noun-like morphemes using their exact source span."""
    atoms: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.tag not in ALLOWED_POS:
            atoms.append(("", "break"))
            index += 1
            continue
        end = index + 1
        while end < len(tokens):
            previous = tokens[end - 1]
            current = tokens[end]
            if current.start != previous.end or current.tag not in ALLOWED_POS | SUFFIX_POS:
                break
            end += 1
        atoms.append((text[token.start:tokens[end - 1].end], "compound" if end - index > 1 else "single"))
        index = end
    return atoms


def extract_keywords(text: str) -> list[str]:
    """Return source-grounded single tokens and short noun phrases."""
    cleaned = _clean(text)
    if not cleaned:
        return []
    atoms = _atoms(cleaned, _kiwi_tokens(cleaned))
    candidates = [value for value, _ in atoms if _valid(value)]
    run: list[str] = []
    for value, kind in atoms + [("", "end")]:
        if kind in {"single", "compound"} and value:
            run.append(value)
        else:
            if 2 <= len(run) <= 5:
                phrase = " ".join(run)
                if _valid(phrase):
                    candidates.append(phrase)
            run = []
    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        candidate = re.sub(r"\s+", " ", candidate).strip()
        key = _normalize(candidate)
        if key and key not in seen and _valid(candidate):
            seen.add(key)
            result.append(candidate)
    return result


def load_sources(con) -> list[SourceText]:
    sources: list[SourceText] = []
    for row in con.execute("SELECT event_id, event_name FROM events WHERE event_id <> 'E07'"):
        sources.append(SourceText("event", row["event_id"], _clean(row["event_name"])))
    for row in con.execute("SELECT rowid, event_id, pre_question FROM participation WHERE event_id <> 'E07' AND COALESCE(is_test, 0)=0 AND attended='Y' AND TRIM(COALESCE(pre_question,''))<>''"):
        sources.append(SourceText("pre_question", f"{row['event_id']}:{row['rowid']}", _clean(row["pre_question"])))
    for field, source_type in (("q4_helpful_content", "survey_q4"), ("q5_wanted_topic", "survey_q5")):
        for row in con.execute(f"SELECT rowid, survey_id, event_id, {field} AS text FROM surveys WHERE TRIM(COALESCE({field},''))<>''"):
            key = row["survey_id"] or f"{row['event_id']}:{row['rowid']}"
            sources.append(SourceText(source_type, f"{key}:{row['rowid']}", _clean(row["text"])))
    for row in con.execute("SELECT content_id, title, topic, audience FROM contents"):
        text = " · ".join(filter(None, (_clean(row["title"]), _clean(row["topic"]), _clean(row["audience"]))))
        sources.append(SourceText("content", row["content_id"], text))
    return [source for source in sources if source.text]


def build(db_path: str | Path) -> dict[str, Any]:
    con = connect(db_path)
    ensure_schema(con)
    run_id = uuid.uuid4().hex
    timestamp = now().isoformat(timespec="seconds")
    bucket: dict[str, dict[str, Any]] = {}
    source_count = Counter[str]()
    for source in load_sources(con):
        source_count[source.source_type] += 1
        for keyword in extract_keywords(source.text):
            key = _normalize(keyword)
            item = bucket.setdefault(key, {"name": keyword, "evidence": {}})
            evidence_key = (source.source_type, source.source_key)
            evidence = item["evidence"].setdefault(evidence_key, {"text": source.text, "count": 0})
            evidence["count"] += 1
    evidence_count = Counter[str]()
    try:
        con.execute("BEGIN")
        con.execute("UPDATE newsletter_keyword_candidates SET active=0, updated_at=?", (timestamp,))
        con.execute("DELETE FROM newsletter_keyword_evidence")
        for normalized, item in bucket.items():
            keyword_id = f"kw-{hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:20]}"
            total = sum(e["count"] for e in item["evidence"].values())
            con.execute("""INSERT INTO newsletter_keyword_candidates
                (keyword_id, keyword_name, normalized_name, active, occurrence_count, build_version, last_run_id, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(normalized_name) DO UPDATE SET keyword_name=excluded.keyword_name,
                active=1, occurrence_count=excluded.occurrence_count, build_version=excluded.build_version,
                last_run_id=excluded.last_run_id, updated_at=excluded.updated_at""",
                (keyword_id, item["name"], normalized, 1, total, BUILD_VERSION, run_id, timestamp, timestamp))
            actual_id = con.execute("SELECT keyword_id FROM newsletter_keyword_candidates WHERE normalized_name=?", (normalized,)).fetchone()[0]
            for (source_type, source_key), evidence in item["evidence"].items():
                con.execute("INSERT INTO newsletter_keyword_evidence(keyword_id,source_type,source_record_key,evidence_text,occurrence_count,last_run_id) VALUES(?,?,?,?,?,?)",
                            (actual_id, source_type, source_key, evidence["text"], evidence["count"], run_id))
                evidence_count[source_type] += 1
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"build_version": BUILD_VERSION, "run_id": run_id, "source_count": dict(sorted(source_count.items())), "active_count": len(bucket), "evidence_count": dict(sorted(evidence_count.items())), "llm_calls": 0}


def write_report(db_path: str | Path, output_path: str | Path) -> None:
    con = connect(db_path)
    rows = [dict(row) for row in con.execute("""SELECT c.keyword_id AS id, c.keyword_name AS name,
        c.normalized_name AS normalizedName, c.occurrence_count AS occurrenceCount, c.active,
        e.source_type AS sourceType, e.source_record_key AS sourceRecordKey,
        e.evidence_text AS evidenceText, e.occurrence_count AS evidenceCount
        FROM newsletter_keyword_candidates c LEFT JOIN newsletter_keyword_evidence e ON e.keyword_id=c.keyword_id
        ORDER BY c.active DESC, c.keyword_name, e.source_type, e.source_record_key""")]
    con.close()
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = candidates.setdefault(row["id"], {"id": row["id"], "name": row["name"], "normalizedName": row["normalizedName"], "occurrenceCount": row["occurrenceCount"], "active": bool(row["active"]), "evidence": []})
        if row["sourceType"]:
            item["evidence"].append({"sourceType": row["sourceType"], "sourceRecordKey": row["sourceRecordKey"], "evidenceText": row["evidenceText"], "evidenceCount": row["evidenceCount"]})
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps({"buildVersion": BUILD_VERSION, "candidateCount": len(candidates), "candidates": list(candidates.values())}, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--report")
    args = parser.parse_args()
    result = build(args.db)
    if args.report:
        write_report(args.db, args.report)
        result["report"] = args.report
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
