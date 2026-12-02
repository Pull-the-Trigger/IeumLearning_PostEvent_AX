"""업로드 뒤 자동 분석(AI 없음)과 화면의 [분석하기](설문 희망 주제 AI 분석).

업로드 저장이 커밋된 뒤에 부릅니다. 분석이 실패해도 업로드는 저장된 채로 두고 결과에 "자동 분석 실패: …" 한 줄만 남깁니다.
- 사전 질문 분류(규칙, question_analysis): 빠르므로 요청 안에서 바로 실행
- 뉴스레터 키워드 후보 다시 만들기(AI 없음, newsletter_keyword_simple): 백그라운드. 돌고 있는 동안 온 요청은 끝난 뒤 한 번으로 합침
- 맞춤 메일 초안 만들기(backend/custom_mail/generate.py): 백그라운드, 같은 방식. 새로 생기거나 입력이 바뀐 사람만 AI 문장을 만들고
  승인·예약·발송·제외·직접 편집한 메일은 그대로 둠. 같은 작업이 영업 후보(sales_candidates)도 맞춤 (AI 없음, 실패해도 메일 결과는 그대로)
- 설문 희망 주제 분석(AI, survey_analysis): 화면에서 눌렀을 때만, 그 행사만 백그라운드
- 영업 수요 분석(S01~S06, sales.analyze): 화면에서 눌렀을 때만, 그 행사의 영업 목록에 보이는 후보만 백그라운드 (kind sales_ai)
백그라운드 작업 상태는 analysis_jobs 표에 남깁니다. 서버가 다시 시작되면 남은 running 은 failed 가 됩니다.
"""
import json
import logging
import threading
import uuid

from fastapi import APIRouter, HTTPException

from backend.app import sales
from backend.custom_mail import generate
from backend.db.conn import connect, db_path, now, read_env
from backend.newsletter_keyword_simple import build as build_keywords
from backend.question_analysis import run as questions
from backend.sales import analyze as sales_analyze
from backend.survey_analysis import topic_analysis

router = APIRouter()
log = logging.getLogger(__name__)
NO_KEY_MESSAGE = "AI 분석을 쓰려면 OpenAI 키가 필요해요"

_lock = threading.Lock()
_keyword_workers = {}   # (DB 경로, 작업 종류) → 도는 중에 새 요청이 왔는지
_threads = set()


def _stamp():
    return now().strftime("%Y-%m-%d %H:%M:%S")


def _write(path, sql, params=()):
    con = connect(path)
    try:
        with con:
            return con.execute(sql, params).rowcount
    finally:
        con.close()


def _start_job(path, kind, event_id=None, requested=0):
    job_id = uuid.uuid4().hex
    _write(path, "INSERT INTO analysis_jobs (job_id, kind, event_id, status, requested_count, started_at)"
                 " VALUES (?, ?, ?, 'running', ?, ?)", (job_id, kind, event_id, requested, _stamp()))
    return job_id


def _finish_job(path, job_id, status, result=None, error=None):
    _write(path, "UPDATE analysis_jobs SET status = ?, result_json = ?, error = ?, completed_at = ? WHERE job_id = ?",
           (status, json.dumps(result, ensure_ascii=False) if result is not None else None, error, _stamp(), job_id))


def _spawn(target, *args):
    def run():
        try:
            target(*args)
        except Exception:   # 상태 기록까지 실패한 경우 (DB 가 사라짐 등)
            log.exception("백그라운드 분석 작업 실패")
        finally:
            _threads.discard(threading.current_thread())

    thread = threading.Thread(target=run, daemon=True)
    _threads.add(thread)
    thread.start()


def wait_idle(timeout=60):
    """돌고 있는 백그라운드 작업이 끝날 때까지 기다림 (테스트·점검용)."""
    for thread in list(_threads):
        thread.join(timeout)


def fail_stale_jobs():
    """서버 시작 때: 지난 실행에서 끝나지 못한 작업은 실패로."""
    con = connect()
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'analysis_jobs'").fetchone():
            with con:
                con.execute("UPDATE analysis_jobs SET status = 'failed', error = ?, completed_at = ? WHERE status = 'running'",
                            ("서버가 다시 시작돼 중단됨", _stamp()))
    finally:
        con.close()


# ---- 백그라운드 작업 (키워드 후보 · 맞춤 메일 초안) ----

def _worker(path, kind, job_id, build, summarize):
    while True:
        try:
            try:
                result = build(path)
                _finish_job(path, job_id, "completed", summarize(result))
            except Exception as e:
                log.exception("백그라운드 작업 실패: %s", kind)
                _finish_job(path, job_id, "failed", error=str(e)[:500])
            with _lock:
                if not _keyword_workers[(path, kind)]:
                    del _keyword_workers[(path, kind)]
                    return
                _keyword_workers[(path, kind)] = False
                job_id = _start_job(path, kind)
        except Exception:
            with _lock:
                _keyword_workers.pop((path, kind), None)
            raise


def _schedule(kind, build, summarize):
    path = str(db_path())
    with _lock:
        if (path, kind) in _keyword_workers:
            _keyword_workers[(path, kind)] = True
            return
        job_id = _start_job(path, kind)
        _keyword_workers[(path, kind)] = False
        _spawn(_worker, path, kind, job_id, build, summarize)


def schedule_keywords():
    _schedule("keywords", lambda path: build_keywords(path), lambda result: {"activeCount": result["active_count"]})


def schedule_custom_mails():
    """업로드·등록 뒤 맞춤 메일 초안을 DB 기준으로 맞춤 (돌고 있으면 끝난 뒤 한 번 더)."""
    _schedule("custom_mails", lambda path: generate.run(path), lambda result: result)


# ---- 업로드 뒤 ----

def _question_line(event_id):
    result = questions.analyze(event_id=event_id)
    total, unclassified = result["responses"], result["unclassified"]
    if not total:
        return "분류할 사전 질문이 없어요."
    tail = f" (분류 못 함 {unclassified}건)" if unclassified else ""
    return f"사전 질문 {total - unclassified}건 분류함{tail}."


def after_save(questions_event_id=None, keywords=True):
    """업로드 저장 뒤 자동 분석. 예외를 밖으로 내지 않음. {"lines": [...], "failed": bool}."""
    steps = [lambda: _question_line(questions_event_id)] if questions_event_id else []

    def keyword_candidates():
        schedule_keywords()
        return "뉴스레터 키워드 후보를 다시 만드는 중이에요."

    def custom_mails():
        schedule_custom_mails()
        return "맞춤 메일 초안을 만드는 중이에요."

    lines, failed = [], False
    for step in [*steps, *([keyword_candidates] if keywords else []), custom_mails]:
        try:
            lines.append(step())
        except Exception as e:
            log.exception("업로드 뒤 자동 분석 실패")
            lines.append(f"자동 분석 실패: {e}")
            failed = True
    return {"lines": lines, "failed": failed}


# ---- 설문 희망 주제 AI 분석 ----

def _pending_count(con, event_id):
    responses = [r for r in topic_analysis.load_responses(con, [event_id]) if r.text]
    return len(topic_analysis.pending_responses(con, responses))


def _latest_job(con, event_id, kind="survey_ai"):
    r = con.execute("SELECT status, requested_count, started_at, completed_at FROM analysis_jobs"
                    " WHERE kind = ? AND event_id = ? ORDER BY rowid DESC LIMIT 1", [kind, event_id]).fetchone()
    if r is None:
        return None
    return {"status": r["status"], "requestedCount": r["requested_count"],
            "startedAt": r["started_at"], "completedAt": r["completed_at"]}


def _require_event(con, event_id):
    if con.execute("SELECT 1 FROM events WHERE event_id = ?", [event_id]).fetchone() is None:
        raise HTTPException(404, f"행사 {event_id} 가 없어요.")


def _status(con, event_id):
    return {"eventId": event_id, "aiAvailable": bool(read_env("OPENAI_API_KEY")),
            "pendingCount": _pending_count(con, event_id), "job": _latest_job(con, event_id)}


def _survey_worker(path, job_id, event_id):
    try:
        result = topic_analysis.analyze(db_path=path, event_ids=[event_id])
    except Exception as e:
        log.exception("설문 주제 분석 실패")
        _finish_job(path, job_id, "failed", error=str(e)[:500])
        return
    failed = result.get("failed", 0)
    _finish_job(path, job_id, "failed" if failed else "completed",
                {"analyzed": result.get("analyzed", 0), "failed": failed},
                f"{failed}건 분석 실패" if failed else None)


@router.get("/event-performance/{event_id}/survey-analysis")
def survey_analysis_status(event_id: str):
    con = connect()
    try:
        _require_event(con, event_id)
        return _status(con, event_id)
    finally:
        con.close()


@router.post("/event-performance/{event_id}/survey-analysis")
def survey_analysis_start(event_id: str):
    path = str(db_path())
    con = connect(path)
    try:
        _require_event(con, event_id)
        if not read_env("OPENAI_API_KEY"):
            raise HTTPException(409, NO_KEY_MESSAGE)
        with _lock:
            job = _latest_job(con, event_id)
            if job and job["status"] == "running":
                raise HTTPException(409, "이미 분석하고 있어요.")
            pending = _pending_count(con, event_id)
            if not pending:
                raise HTTPException(409, "새로 분석할 응답이 없어요.")
            job_id = _start_job(path, "survey_ai", event_id, pending)
            _spawn(_survey_worker, path, job_id, event_id)
        return _status(con, event_id)
    finally:
        con.close()


# ---- 영업 수요 분석 (S01~S06) ----
# 설문 분석과 같은 모양: GET 상태, POST 시작(백그라운드). 대상은 그 행사의 영업 목록에 보이는 후보의 근거.
# 설문 근거는 규칙(AI 없음), 사전 질문·현장 기록은 AI 20건씩. AI 가 필요한 근거가 없으면 키 없이도 돌 수 있음.

def _sales_status(con, event_id):
    counts = sales_analyze.pending_counts(con, event_id, sales.visible_candidate_ids(event_id))
    return {"eventId": event_id, "aiAvailable": bool(read_env("OPENAI_API_KEY")),
            "pendingCount": counts["pending"], "aiCount": counts["ai"], "job": _latest_job(con, event_id, "sales_ai")}


def _sales_worker(path, job_id, event_id, candidate_ids):
    try:
        result = sales_analyze.analyze(db_path=path, event_id=event_id, candidate_ids=candidate_ids, allow_production=True)
    except Exception as e:
        log.exception("영업 수요 분석 실패")
        _finish_job(path, job_id, "failed", error=str(e)[:500])
        return
    failed = result.get("failed", 0)
    _finish_job(path, job_id, "failed" if failed else "completed",
                {"analyzed": result.get("completed", 0) + result.get("no_match", 0) + result.get("needs_review", 0),
                 "failed": failed, "llmCalls": result.get("llm_calls", 0)},
                f"{failed}건 분석 실패" if failed else None)


@router.get("/event-performance/{event_id}/sales-analysis")
def sales_analysis_status(event_id: str):
    con = connect()
    try:
        _require_event(con, event_id)
        return _sales_status(con, event_id)
    finally:
        con.close()


@router.post("/event-performance/{event_id}/sales-analysis")
def sales_analysis_start(event_id: str):
    path = str(db_path())
    con = connect(path)
    try:
        _require_event(con, event_id)
        with _lock:
            job = _latest_job(con, event_id, "sales_ai")
            if job and job["status"] == "running":
                raise HTTPException(409, "이미 분석하고 있어요.")
            # 사용자가 분석을 요청한 시점에만 실제 영업 전달 원천을 기존 분석 캐시에 연결한다.
            candidate_ids = sales.prepare_analysis_candidate_ids(event_id)
            counts = sales_analyze.pending_counts(con, event_id, candidate_ids)
            if not counts["pending"]:
                raise HTTPException(409, "새로 분석할 근거가 없어요.")
            if counts["ai"] and not read_env("OPENAI_API_KEY"):
                raise HTTPException(409, NO_KEY_MESSAGE)
            job_id = _start_job(path, "sales_ai", event_id, counts["pending"])
            _spawn(_sales_worker, path, job_id, event_id, candidate_ids)
        return _sales_status(con, event_id)
    finally:
        con.close()
