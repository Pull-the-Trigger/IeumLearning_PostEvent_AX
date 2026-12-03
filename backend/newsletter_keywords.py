"""Build and persist the newsletter keyword candidate pool.

The builder is intentionally deterministic and does not call an LLM.  It reads
the existing event, participation, survey-analysis, and publication tables and
keeps evidence separate from the display keyword.  A later run marks removed
keywords inactive instead of deleting them, so previous candidate history is
preserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import re
import unicodedata
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from backend.db.conn import connect, now

BUILD_VERSION = "newsletter-keywords-v1"
SOURCE_TYPES = {"event", "pre_question", "survey_q4", "survey_q5", "content"}
GENERIC_TERMS = {
    "교육", "사례", "보안", "효과", "기타", "미확인", "궁금합니다", "궁금", "좋았습니다",
    "알고 싶습니다", "알고싶습니다", "질문", "내용", "주제", "과정", "방법", "가능성",
}
QUESTION_RULES = (
    (re.compile(r"비개발|비 개발"), "비개발자 AI 교육"),
    (re.compile(r"사내\s*자료|자료를\s*(넣|사용)|내부\s*자료"), "사내 데이터 보안"),
    (re.compile(r"어느\s*부서|부서부터|부서별\s*시작"), "부서별 AI 도입"),
    (re.compile(r"교육\s*전후|숫자로\s*보여|차이를\s*숫자"), "교육 효과 측정"),
    (re.compile(r"사용\s*규정|활용\s*규정|보안.*규정|규정.*사례"), "AI 활용 정책"),
    (re.compile(r"코딩\s*테스트|채용.*평가|평가\s*문항"), "AI 채용 평가"),
    (re.compile(r"1년\s*계획|참고할\s*단계|로드맵"), "AI 도입 로드맵"),
    (re.compile(r"부서별\s*수준|수준\s*차이|역량.*비교"), "부서별 역량 진단"),
    (re.compile(r"영업\s*조직|영업.*실습"), "영업 조직 AI 실습"),
    (re.compile(r"경영진.*지표|보고용\s*지표"), "경영진 성과 지표"),
    (re.compile(r"반복.*보고서|보고서.*줄"), "업무 보고서 자동화"),
    (re.compile(r"경력직.*평가|평가.*경력직"), "경력직 AI 평가"),
    (re.compile(r"교육\s*시간|업무\s*시간.*교육"), "업무시간 내 AI 교육"),
    (re.compile(r"작은\s*회사|중소기업"), "중소기업 AI 도입"),
    (re.compile(r"전\s*직원.*진단|진단.*전\s*직원"), "전사 AI 역량 진단"),
    (re.compile(r"인사\s*평가.*연결|진단.*인사"), "AI 진단과 인사 평가"),
    (re.compile(r"예산.*순서|예산.*배분|투자.*우선"), "AI 도입 예산"),
    (re.compile(r"전담\s*조직|전담\s*팀"), "AI 전담 조직"),
)
PHRASE_TERMS = {
    "AI", "CEO", "HR", "DX", "AX", "개발", "교육", "자동화", "진단", "성과", "평가", "도입",
    "보안", "정책", "데이터", "보고서", "리더십", "실무", "조직", "역량", "채용", "사례",
    "효과", "우선순위", "전환", "로드맵", "부서", "직무", "현업", "생성형",
}
PHRASE_STOP = {
    "특강", "설명회", "데모데이", "커뮤니티", "밋업", "서울", "부산", "과정에서", "방법",
    "하는", "할", "수", "있는", "어떻게", "무엇", "왜", "때", "것", "에서", "경우",
    "과정", "확인", "정리", "나온", "만들어지는가", "고르는", "시작할", "정해야", "지켜지지",
}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).strip().lower()
    return re.sub(r"[^0-9a-z가-힣]+", "", value)


def _clean(value: Any) -> str:
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = re.sub(r"\s+", " ", value).strip(" ,.;:!?·/\\|-–—")
    return value


def _valid(keyword: str) -> bool:
    normalized = _normalized(keyword)
    if len(normalized) < 3 or len(keyword) > 40 or "@" in keyword:
        return False
    if keyword in GENERIC_TERMS or normalized in {_normalized(item) for item in GENERIC_TERMS}:
        return False
    if re.search(r"\d{4,}|\d{2,}[-.]\d{2,}", keyword) or "?" in keyword:
        return False
    return True


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z0-9+.-]*|[가-힣]{2,}", text)


def _metadata_candidate(value: Any) -> str:
    """Keep a supplied metadata phrase only when it is topic-like.

    We intentionally do not generate arbitrary n-grams from titles or answers:
    those fragments are not independently meaningful newsletter topics.
    """
    phrase = _clean(value)
    if not phrase or len(phrase) > 32 or any(mark in phrase for mark in "?!\n"):
        return ""
    tokens = _tokens(phrase)
    if not 1 <= len(tokens) <= 6 or any(token in PHRASE_STOP for token in tokens):
        return ""
    return phrase if _valid(phrase) else ""


def _add(bucket: dict[str, dict[str, Any]], keyword: str, source_type: str, source_key: str, evidence: str, count: int = 1) -> None:
    keyword = _clean(keyword)
    if source_type not in SOURCE_TYPES or not _valid(keyword):
        return
    normalized = _normalized(keyword)
    item = bucket.setdefault(normalized, {"keyword": keyword, "sources": {}})
    if len(keyword) < len(item["keyword"]):
        item["keyword"] = keyword
    source = item["sources"].setdefault((source_type, source_key), {"evidence": _clean(evidence), "count": 0})
    source["count"] += count


def _load_candidates(con) -> dict[str, dict[str, Any]]:
    bucket: dict[str, dict[str, Any]] = {}
    for row in con.execute("SELECT event_id, event_name, event_type FROM events WHERE event_id <> 'E07'"):
        event_name = re.sub(r"\s*\([^)]*\)", "", _clean(row["event_name"]))
        event_name = re.sub(r"\s*(특강|설명회|데모데이|커뮤니티|밋업)$", "", event_name).strip()
        phrase = _metadata_candidate(event_name)
        if phrase:
            _add(bucket, phrase, "event", row["event_id"], row["event_name"])
    for row in con.execute("SELECT event_id, pre_question FROM participation WHERE event_id <> 'E07' AND COALESCE(is_test, 0) = 0 AND attended = 'Y' AND TRIM(COALESCE(pre_question, '')) <> ''"):
        raw = _clean(row["pre_question"])
        source_key = f"{row['event_id']}:{_hash(raw)[:20]}"
        for pattern, keyword in QUESTION_RULES:
            if pattern.search(raw):
                _add(bucket, keyword, "pre_question", source_key, raw)
    for code, source_type, field in (("Q4", "survey_q4", "q4_helpful_content"), ("Q5", "survey_q5", "q5_wanted_topic")):
        for row in con.execute(f"SELECT survey_id, event_id, {field} AS text FROM surveys WHERE TRIM(COALESCE({field}, '')) <> ''"):
            raw = _clean(row["text"])
            source_key = row["survey_id"] or f"{row['event_id']}:{_hash(raw)[:20]}"
            for topic in con.execute("SELECT topic_name FROM survey_topics WHERE question_code = ? AND active = 1", (code,)):
                topic_name = _metadata_candidate(topic[0])
                if topic_name and (_normalized(topic_name) in _normalized(raw) or _normalized(raw) in _normalized(topic_name)):
                    _add(bucket, topic_name, source_type, source_key, raw)
            concise = _metadata_candidate(raw) if len(raw) <= 14 else ""
            if concise:
                _add(bucket, concise, source_type, source_key, raw)
    for row in con.execute("SELECT content_id, title, topic, audience FROM contents"):
        for value in (row["topic"], row["audience"]):
            _add(bucket, value, "content", row["content_id"], f"{row['title']} · {value}")
    return bucket


def ensure_schema(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS newsletter_keyword_candidates (
            keyword_id TEXT PRIMARY KEY,
            keyword_name TEXT NOT NULL,
            normalized_name TEXT NOT NULL UNIQUE,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            occurrence_count INTEGER NOT NULL DEFAULT 0,
            build_version TEXT NOT NULL,
            last_run_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS newsletter_keyword_evidence (
            keyword_id TEXT NOT NULL REFERENCES newsletter_keyword_candidates(keyword_id),
            source_type TEXT NOT NULL CHECK (source_type IN ('event','pre_question','survey_q4','survey_q5','content')),
            source_record_key TEXT NOT NULL,
            evidence_text TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL DEFAULT 1,
            last_run_id TEXT NOT NULL,
            PRIMARY KEY (keyword_id, source_type, source_record_key)
        );
        CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_active ON newsletter_keyword_candidates(active, keyword_name);
        CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_evidence_source ON newsletter_keyword_evidence(source_type, source_record_key);
        """
    )


def build(db_path: str | Path | None = None) -> dict[str, Any]:
    con = connect(db_path)
    ensure_schema(con)
    bucket = _load_candidates(con)
    run_id = uuid.uuid4().hex
    timestamp = now().isoformat(timespec="seconds")
    con.execute("UPDATE newsletter_keyword_candidates SET active = 0, updated_at = ?", (timestamp,))
    con.execute("DELETE FROM newsletter_keyword_evidence")
    source_counts: Counter[str] = Counter()
    for normalized, item in bucket.items():
        keyword_id = f"kw-{_hash(normalized)[:20]}"
        total = sum(source["count"] for source in item["sources"].values())
        con.execute(
            """INSERT INTO newsletter_keyword_candidates(keyword_id, keyword_name, normalized_name, active, occurrence_count, build_version, last_run_id, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(normalized_name) DO UPDATE SET keyword_name=excluded.keyword_name, active=1, occurrence_count=excluded.occurrence_count, build_version=excluded.build_version, last_run_id=excluded.last_run_id, updated_at=excluded.updated_at""",
            (keyword_id, item["keyword"], normalized, 1, total, BUILD_VERSION, run_id, timestamp, timestamp),
        )
        actual_id = con.execute("SELECT keyword_id FROM newsletter_keyword_candidates WHERE normalized_name = ?", (normalized,)).fetchone()[0]
        for (source_type, source_key), source in item["sources"].items():
            con.execute("INSERT INTO newsletter_keyword_evidence(keyword_id,source_type,source_record_key,evidence_text,occurrence_count,last_run_id) VALUES(?,?,?,?,?,?)", (actual_id, source_type, source_key, source["evidence"], source["count"], run_id))
            source_counts[source_type] += 1
    con.commit()
    active_count = con.execute("SELECT COUNT(*) FROM newsletter_keyword_candidates WHERE active = 1").fetchone()[0]
    inactive_count = con.execute("SELECT COUNT(*) FROM newsletter_keyword_candidates WHERE active = 0").fetchone()[0]
    con.close()
    return {"build_version": BUILD_VERSION, "run_id": run_id, "active_count": active_count, "inactive_count": inactive_count, "source_evidence_count": dict(sorted(source_counts.items())), "llm_calls": 0}


def list_keywords(db_path: str | Path | None = None) -> list[dict[str, Any]]:
    con = connect(db_path)
    ensure_schema(con)
    rows = [dict(row) for row in con.execute("SELECT keyword_id AS id, keyword_name AS name, occurrence_count AS occurrenceCount, updated_at AS updatedAt FROM newsletter_keyword_candidates WHERE active = 1 ORDER BY keyword_name")]
    con.close()
    return rows


def write_report(db_path: str | Path | None, output_path: str | Path) -> None:
    con = connect(db_path)
    ensure_schema(con)
    rows = [dict(row) for row in con.execute(
        """SELECT c.keyword_id AS id, c.keyword_name AS name, c.normalized_name AS normalizedName,
                  c.occurrence_count AS occurrenceCount, c.active,
                  e.source_type AS sourceType, e.source_record_key AS sourceRecordKey,
                  e.evidence_text AS evidenceText, e.occurrence_count AS evidenceCount
           FROM newsletter_keyword_candidates c
           LEFT JOIN newsletter_keyword_evidence e ON e.keyword_id = c.keyword_id
           ORDER BY c.active DESC, c.keyword_name, e.source_type, e.source_record_key"""
    )]
    con.close()
    report: dict[str, Any] = {"buildVersion": BUILD_VERSION, "candidateCount": len({row["id"] for row in rows}), "candidates": []}
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        candidate = by_id.setdefault(row["id"], {"id": row["id"], "name": row["name"], "normalizedName": row["normalizedName"], "occurrenceCount": row["occurrenceCount"], "active": bool(row["active"]), "evidence": []})
        if row["sourceType"]:
            candidate["evidence"].append({"sourceType": row["sourceType"], "sourceRecordKey": row["sourceRecordKey"], "evidenceText": row["evidenceText"], "occurrenceCount": row["evidenceCount"]})
    report["candidates"] = list(by_id.values())
    Path(output_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the persisted newsletter keyword candidate pool")
    parser.add_argument("--db", help="SQLite path for the database")
    parser.add_argument("--list", action="store_true", help="List active keywords without rebuilding")
    parser.add_argument("--report", help="Write keyword and evidence report JSON")
    parser.add_argument("--estimate-llm", action="store_true", help="Estimate incremental LLM enrichment without calling the provider")
    parser.add_argument("--enrich-llm", action="store_true", help="Run incremental LLM extraction and cache validated results")
    parser.add_argument("--apply-llm", action="store_true", help="Materialize validated LLM keywords; use only on a reviewed clone")
    parser.add_argument("--refine-llm", action="store_true", help="Review cached LLM proposals and store semantic refinement suggestions")
    parser.add_argument("--build-simple", action="store_true", help="Build the non-LLM noun and short-phrase candidate pool")
    parser.add_argument("--simple-report", help="Write the non-LLM candidate report after --build-simple")
    parser.add_argument("--prefer-process-env", action="store_true", help="Use process OpenAI settings instead of the project .env")
    args = parser.parse_args()
    if args.build_simple:
        from backend.newsletter_keyword_simple import build, write_report
        result = build(args.db)
        if args.simple_report:
            write_report(args.db, args.simple_report)
            result["report"] = args.simple_report
    elif args.estimate_llm or args.enrich_llm or args.refine_llm:
        from backend.newsletter_keyword_enrichment import estimate, run_llm, run_refinement
        if args.estimate_llm:
            result = estimate(args.db)
        elif args.refine_llm:
            try:
                result = run_refinement(args.db, prefer_project_env=not args.prefer_process_env)
            except Exception as exc:
                print(json.dumps({"status": "failed", "error": type(exc).__name__, "detail": getattr(exc, "status_code", None)}, ensure_ascii=False))
                sys.exit(2)
        else:
            try:
                result = run_llm(args.db, apply=args.apply_llm, prefer_project_env=not args.prefer_process_env)
            except Exception as exc:
                print(json.dumps({"status": "failed", "error": type(exc).__name__, "detail": getattr(exc, "status_code", None)}, ensure_ascii=False))
                sys.exit(2)
    elif args.report:
        write_report(args.db, args.report)
        result = {"report": str(args.report)}
    else:
        result = list_keywords(args.db) if args.list else build(args.db)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
