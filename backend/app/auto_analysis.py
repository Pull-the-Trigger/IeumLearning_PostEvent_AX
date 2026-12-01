"""업로드 뒤 자동 분석(AI 없음)과 화면의 [분석하기](설문 희망 주제 AI 분석).

업로드 저장이 커밋된 뒤에 부릅니다. 분석이 실패해도 업로드는 저장된 채로 두고 결과에 "자동 분석 실패: …" 한 줄만 남깁니다.
- 사전 질문 분류(규칙, question_analysis): 빠르므로 요청 안에서 바로 실행
- 뉴스레터 키워드 후보 다시 만들기(AI 없음, newsletter_keyword_simple): 백그라운드. 돌고 있는 동안 온 요청은 끝난 뒤 한 번으로 합침
- 설문 희망 주제 분석(AI, survey_analysis): 화면에서 눌렀을 때만, 그 행사만 백그라운드
백그라운드 작업 상태는 analysis_jobs 표에 남깁니다. 서버가 다시 시작되면 남은 running 은 failed 가 됩니다.
"""
import json
import logging
import threading
import uuid

from fastapi import APIRouter, HTTPException

from backend.db.conn import connect, db_path, now, read_env
from backend.newsletter_keyword_simple import build as build_keywords
from backend.question_analysis import run as questions
from backend.survey_analysis import topic_analysis

router = APIRouter()
log = logging.getLogger(__name__)
NO_KEY_MESSAGE = "AI 분석을 쓰려면 OpenAI 키가 필요해요"

_lock = threading.Lock()
_keyword_workers = {}   # DB 경로 → 도는 중에 새 요청이 왔는지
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


# ---- 뉴스레터 키워드 후보 ----

def _keyword_worker(path, job_id):
    while True:
        try:
            try:
                result = build_keywords(path)
                _finish_job(path, job_id, "completed", {"activeCount": result["active_count"]})
            except Exception as e:
                log.exception("뉴스레터 키워드 후보 만들기 실패")
                _finish_job(path, job_id, "failed", error=str(e)[:500])
            with _lock:
                if not _keyword_workers[path]:
                    del _keyword_workers[path]
                    return
                _keyword_workers[path] = False
                job_id = _start_job(path, "keywords")
        except Exception:
            with _lock:
                _keyword_workers.pop(path, None)
            raise


def schedule_keywords():
    path = str(db_path())
    with _lock:
        if path in _keyword_workers:
            _keyword_workers[path] = True
            return
        job_id = _start_job(path, "keywords")
        _keyword_workers[path] = False
        _spawn(_keyword_worker, path, job_id)


# ---- 업로드 뒤 ----

def _question_line(event_id):
    result = questions.analyze(event_id=event_id)
    total, unclassified = result["responses"], result["unclassified"]
    if not total:
        return "분류할 사전 질문이 없어요."
    tail = f" (분류 못 함 {unclassified}건)" if unclassified else ""
    return f"사전 질문 {total - unclassified}건 분류함{tail}."


def after_save(questions_event_id=None):
    """업로드 저장 뒤 자동 분석. 예외를 밖으로 내지 않음. {"lines": [...], "failed": bool}."""
    steps = [lambda: _question_line(questions_event_id)] if questions_event_id else []

    def keywords():
        schedule_keywords()
        return "뉴스레터 키워드 후보를 다시 만드는 중이에요."

    lines, failed = [], False
    for step in [*steps, keywords]:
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


def _latest_job(con, event_id):
    r = con.execute("SELECT status, requested_count, started_at, completed_at FROM analysis_jobs"
                    " WHERE kind = 'survey_ai' AND event_id = ? ORDER BY rowid DESC LIMIT 1", [event_id]).fetchone()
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
