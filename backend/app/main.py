"""데이터 관리 화면용 API (조회는 GET, 감사 메일 승인·취소는 POST).

실행 (저장소 루트에서, load.py 로 DB를 만든 뒤):
    uvicorn backend.app.main:app --reload

응답 필드 이름은 화면 타입(frontend/lib/data-management-data.ts)과 같은 camelCase 입니다.
현재 로그인·접근 제한이 없습니다. 로컬 개발·시연용이며 서버 배포 전 인증이 필요합니다.
"""
import sqlite3
import hashlib
import re
from collections import Counter
from datetime import date

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend.app import mail_approvals
from backend.app import thanks
from backend.app import auto_analysis
from backend.app.audience import role_of, router as audience_router  # 직함 사전은 audience.py 한 곳에서
from backend.app.dashboard import router as dashboard_router
from backend.app.data_uploads import router as data_uploads_router
from backend.app.department_replies import router as department_replies_router
from backend.app.department_requests import router as department_requests_router
from backend.app.event_registry import router as event_registry_router
from backend.app.inquiries import router as inquiries_router
from backend.app.newsletter_audience import router as newsletter_audience_router
from backend.app.newsletter_content import router as newsletter_content_router
from backend.app.newsletter_copy import router as newsletter_copy_router
from backend.app.newsletter_keywords import router as newsletter_keywords_router
from backend.app.newsletter_title import router as newsletter_title_router
from backend.app.newsletters import router as newsletters_router
from backend.app.personal_content import router as personal_content_router
from backend.app.personal_content_drafts import router as personal_content_drafts_router
from backend.app.personal_mail import _split_case_id, event_summaries, router as personal_mail_router, sync_personal_requests
from backend.app.sales import router as sales_router
from backend.app.thanks import router as thanks_router
from backend.app.upload_history import router as upload_history_router
from backend.app.uploads import router as uploads_router
from backend.db.conn import connect, demo_today, read_env, seed_if_missing, today
from backend.inquiry import department_requests as dept_rules
from backend.inquiry import rules as inquiry_rules
from backend.sales import performance as sales_performance_data
from backend.survey_analysis import topic_analysis

DEFAULT_CORS_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
ADOPTION_LABEL = {"Y": "예", "REVIEW": "검토 중", "N": "아니오"}  # 설문 Q6 (화면 설문 선택지)
YES_NO_LABEL = {"Y": "예", "N": "아니오"}                         # 설문 Q7

today()  # DEMO_TODAY 형식이 틀리면 서버 시작 때 바로 오류


def _ensure_schema():
    """기존 DB 에 새 표·칸 추가 (backend/db/event_data.py ensure_schema). DB 가 아직 없으면 건너뜀."""
    from backend.db.event_data import ensure_schema
    seed_if_missing()  # 배포 첫 실행: SEED_DB_PATH 가 있고 DB_PATH 파일이 없으면 시드 DB 복사 (backend/db/conn.py)
    con = connect()
    try:
        ensure_schema(con)
    finally:
        con.close()


_ensure_schema()
auto_analysis.fail_stale_jobs()


def cors_origins():
    value = read_env("CORS_ORIGINS")
    origins = [o.strip() for o in value.split(",") if o.strip()] if value else []
    return origins or DEFAULT_CORS_ORIGINS


app = FastAPI(title="이음러닝 데이터 관리 API", description="데이터 관리 화면용 API (조회 GET, 감사 메일 승인 POST · 인증 없음 · 로컬 개발·시연용)")
app.add_middleware(CORSMiddleware, allow_origins=cors_origins(), allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["*"], allow_private_network=True)
app.include_router(personal_mail_router)  # 개인 맞춤 메일 화면 (backend/app/personal_mail.py)
app.include_router(personal_content_router)  # 개인 맞춤 콘텐츠 화면 (backend/app/personal_content.py)
app.include_router(personal_content_drafts_router)  # 맞춤 콘텐츠 메일 초안 저장 (backend/app/personal_content_drafts.py)
app.include_router(audience_router)  # 뉴스레터 수신 대상 + 직함 사전 (backend/app/audience.py)
app.include_router(thanks_router)  # 감사 메일 승인 (backend/app/thanks.py)
app.include_router(auto_analysis.router)  # 설문 희망 주제 [분석하기] (backend/app/auto_analysis.py)
app.include_router(uploads_router)  # 참석 명단·설문 응답 업로드, 설문 응답 가져오기 (backend/app/uploads.py)
app.include_router(event_registry_router)  # 행사 등록·00 행사목록 업로드 (backend/app/event_registry.py)
app.include_router(data_uploads_router)  # 03 발행 글·04 후속 연락 기록 업로드 (backend/app/data_uploads.py)
app.include_router(upload_history_router)  # 데이터 관리 등록 이력 (backend/app/upload_history.py)
app.include_router(dashboard_router)  # 홈 화면 집계 (backend/app/dashboard.py)
app.include_router(sales_router)  # 영업 후보 조회 및 행사별 성과 집계 (backend/app/sales.py)
app.include_router(inquiries_router)  # 문의 답변 화면 (backend/app/inquiries.py)
app.include_router(department_requests_router)  # 부서별 요청함 (backend/app/department_requests.py)
app.include_router(department_replies_router)  # 부서 회신 모아보기 (backend/app/department_replies.py)


app.include_router(newsletter_audience_router)
app.include_router(newsletter_keywords_router)
app.include_router(newsletter_title_router)
app.include_router(newsletter_content_router)
app.include_router(newsletter_copy_router)
app.include_router(newsletters_router)  # 뉴스레터 저장 (backend/app/newsletters.py)


def query(sql, params=()):
    """요청마다 새로 연결해서 실행하고 닫음 (SQLite 연결은 스레드끼리 같이 쓰지 않음)."""
    con = connect()
    try:
        return [dict(r) for r in con.execute(sql, params)]
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"DB를 읽지 못했습니다 ({e}). 빈 DB는 python -m backend.db.init --db <경로>, 기준본은 python -m backend.db.build_base --db <경로> 로 만들고, 시연 DB는 python backend/db/reset_demo.py 로 되돌려 주세요.")
    finally:
        con.close()


def to_bool(rows, *fields):
    for r in rows:
        for f in fields:
            r[f] = bool(r[f])
    return rows


def drop_none(d):
    return {k: v for k, v in d.items() if v is not None}


VALID_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def thank_you_stats(event_id):
    """감사 메일 초안·승인 상태를 행사성과용으로 집계한다.

    mail_drafts가 참석자 전체를 덮지 못한 경우 완료율을 임의로 계산하지 않고
    partial로 반환한다. 예약 시각 도래에 따른 sent 판정은 mail_approvals.row_state를
    그대로 사용하되, 소요 기간과 기한 준수에는 실제 sent_at만 사용한다.

    이 시스템에서 발송하지 않았고 원본에 발송 기록이 있으면(감사 메일 화면의 sentSource 'record',
    thanks.event_status 와 같은 판정) 제외를 뺀 대상 전원을 발송 완료로 보고, 발송일·소요 일수·
    기한 준수는 원본 발송일(날짜만 있으므로 날짜끼리 비교)로 계산한다. partial 은 그대로 둔다.
    """
    con = connect()
    try:
        tables = {
            row[0] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                ("mail_drafts", "mail_approvals"),
            )
        }
        base = {
            "status": "not_loaded",
            "dataLoaded": False,
            "expectedTargetCount": 0,
            "draftCount": 0,
            "excludedCount": 0,
            "targetCount": 0,
            "completedCount": 0,
            "pendingCount": 0,
            "completionRate": None,
            "sendBy": None,
            "sendByPassed": None,
            "sentAt": None,
            "durationDays": None,
            "durationStatus": "not_loaded",
            "deadlineStatus": "not_loaded",
        }
        if len(tables) != 2:
            return base

        expected_rows = con.execute(
            """
            SELECT DISTINCT LOWER(TRIM(email)) AS email
            FROM participation
            WHERE event_id = ? AND attended = 'Y'
              AND email IS NOT NULL AND TRIM(email) <> ''
              AND event_id <> 'E07'
            """,
            (event_id,),
        ).fetchall()
        expected = sum(bool(VALID_EMAIL.fullmatch(row["email"])) for row in expected_rows)
        rows = mail_approvals.load_rows(con, "thanks", event_id)
        now = mail_approvals.now_str()
        base.update({
            "dataLoaded": True,
            "expectedTargetCount": expected,
            "draftCount": len(rows),
        })
        if not rows:
            if expected == 0:
                return {**base, "status": "no_targets", "durationStatus": "not_applicable", "deadlineStatus": "not_applicable"}
            return base

        states = [mail_approvals.row_state(row, now) for row in rows]
        excluded = sum(state == "excluded" for state, _ in states)
        sendable = [item for item, (state, _) in zip(rows, states) if state != "excluded"]
        completed = [item for item, (state, _) in zip(rows, states) if state == "sent"]
        pending = [item for item, (state, _) in zip(rows, states) if state != "excluded" and state != "sent"]
        invalid = any(invalid for _, invalid in states)
        send_by = min((row["send_by"] for row in rows if row["send_by"]), default=None)
        coverage_complete = len(rows) == expected and expected > 0
        record_day = None  # 원본 발송 기록으로 완료 처리할 때의 발송일
        if coverage_complete and sendable:
            ev = con.execute(f"SELECT {thanks.EVENT_COLS} FROM events WHERE event_id = ?", (event_id,)).fetchone()
            if ev is not None:
                state = thanks.event_status(dict(ev), rows, thanks.load_uploads(con).get(event_id), today(), now)
                if state.get("sentSource") == "record":
                    record_day = state["sentAt"]
                    completed, pending, invalid = sendable, [], False
        status = "partial" if not coverage_complete else "review"
        if coverage_complete:
            if not sendable:
                status = "excluded"
            elif len(completed) == len(sendable):
                status = "sent"
            elif completed:
                status = "in_progress"
            elif invalid or any(state == "none" for state, _ in states):
                status = "review"
            else:
                status = "scheduled"

        target = len(sendable) if coverage_complete else None
        completion_rate = round(len(completed) / target * 100, 1) if target else None
        sent_times = [row["sent_at"] for row in completed if row["sent_at"]]
        final_sent_at = record_day or (
            max(sent_times) if status == "sent" and len(sent_times) == len(completed) and completed else None)
        duration_status = "not_loaded"
        duration_days = None
        if not coverage_complete:
            duration_status = "unknown"
        elif not sendable:
            duration_status = "not_applicable"
        elif status != "sent":
            duration_status = "in_progress"
        elif not final_sent_at:
            duration_status = "unknown"
        else:
            event_row = con.execute("SELECT event_date FROM events WHERE event_id = ?", (event_id,)).fetchone()
            try:
                duration_days = (date.fromisoformat(final_sent_at[:10]) - date.fromisoformat(event_row["event_date"])).days
                duration_status = "complete"
            except (TypeError, ValueError):
                duration_status = "unknown"

        deadline_status = "unknown"
        if coverage_complete and not sendable:
            deadline_status = "not_applicable"
        elif record_day and send_by:
            deadline_status = "overdue" if record_day[:10] > send_by[:10] else "compliant"
        elif coverage_complete and send_by:
            if any(row["sent_at"] and row["sent_at"] > row["send_by"] for row in sendable):
                deadline_status = "overdue"
            elif any(not row["sent_at"] for row in sendable):
                deadline_status = "overdue" if now > send_by else "in_progress"
            else:
                deadline_status = "compliant"

        return {
            **base,
            "status": status,
            "excludedCount": excluded,
            "targetCount": target,
            "completedCount": len(completed),
            "pendingCount": len(pending),
            "completionRate": completion_rate,
            "sendBy": send_by,
            "sendByPassed": bool(send_by and now[:16] > send_by),
            "sentAt": final_sent_at,
            "durationDays": duration_days,
            "durationStatus": duration_status,
            "deadlineStatus": deadline_status,
        }
    finally:
        con.close()


def stored_survey_topics(event_id, question_code):
    """Read persisted Q4/Q5 topics without invoking the LLM on page reads."""
    field = {"Q4": "q4_helpful_content", "Q5": "q5_wanted_topic"}[question_code]
    con = connect()
    try:
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='survey_analysis_items'"
        ).fetchone()
        if not exists:
            return {"status": "not_started", "topics": [], "validResponses": 0}
        valid = con.execute(
            f"SELECT COUNT(*) FROM surveys WHERE event_id = ? AND TRIM(COALESCE({field}, '')) <> ''",
            (event_id,),
        ).fetchone()[0]
        rows = con.execute(
            """
            SELECT t.topic_name AS label, COUNT(DISTINCT i.response_key) AS count
            FROM survey_analysis_items i
            JOIN survey_response_topics rt
              ON rt.response_key = i.response_key
             AND rt.question_code = i.question_code
             AND rt.response_hash = i.successful_hash
            JOIN survey_topics t ON t.topic_id = rt.topic_id
            WHERE i.event_id = ? AND i.question_code = ? AND i.status = 'completed'
            GROUP BY t.topic_id, t.topic_name
            ORDER BY count DESC, label
            """,
            (event_id, question_code),
        ).fetchall()
        pending = con.execute(
            "SELECT COUNT(*) FROM survey_analysis_items WHERE event_id=? AND question_code=? AND status IN ('pending','failed')",
            (event_id, question_code),
        ).fetchone()[0]
        # 끝난 응답 = 지금 내용 그대로 분석에 성공한 것. 주제가 없는 응답(status 'empty')도 끝난 것으로 셈
        responses = [r for r in topic_analysis.load_responses(con, [event_id]) if r.question_code == question_code and r.text]
        waiting = len(topic_analysis.pending_responses(con, responses))
        total_items = con.execute(
            "SELECT COUNT(*) FROM survey_analysis_items WHERE event_id=? AND question_code=?",
            (event_id, question_code),
        ).fetchone()[0]
        status = "no_responses" if not valid else (
            "completed" if responses and not waiting else
            "not_started" if total_items == 0 else
            "failed" if pending and waiting == len(responses) else "partial"
        )
        return {
            "status": status,
            "validResponses": valid,
            "topics": [{"label": r["label"], "count": r["count"], "rate": round(r["count"] / valid * 100, 1)} for r in rows] if valid else [],
        }
    finally:
        con.close()


QUESTION_TYPE_LABELS = {
    "Q01": "AI 활용 및 도입 사례", "Q02": "교육 과정 및 대상",
    "Q03": "보안 및 AI 활용 정책", "Q04": "성과 측정 및 평가",
    "Q05": "AI 도입 전략 및 로드맵", "Q06": "조직 운영",
    "Q07": "서비스 세부 사항", "Q08": "기타",
}


def stored_question_types(event_id):
    """Read persisted Q01~Q08 classifications; never classify on a GET."""
    con = connect()
    try:
        exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='question_analysis_items'").fetchone()
        if not exists:
            return {"status": "not_started", "validRespondents": 0, "questionInputCount": 0,
                    "classifiedCount": 0, "unclassifiedCount": 0, "unanalyzedCount": 0,
                    "topTypes": [], "allTypes": []}
        rows = con.execute("""SELECT email, pre_question FROM participation
            WHERE event_id=? AND event_id <> 'E07' AND COALESCE(is_test,0)=0 AND attended='Y'
              AND TRIM(COALESCE(pre_question,'')) <> ''""", (event_id,)).fetchall()
        meaningful = [r for r in rows if re.sub(r"[.]$", "", (r[1] or "").strip()).lower() not in {"없음", "없습니다", "없어요", "없다", "none", "na", "-"}]
        counts = Counter(); classified = unclassified = unanalyzed = 0
        for row in meaningful:
            key = hashlib.sha256(f"{event_id}|{row[0].strip().lower()}".encode()).hexdigest()
            item = con.execute("SELECT status FROM question_analysis_items WHERE response_key=?", (key,)).fetchone()
            if not item:
                unanalyzed += 1; continue
            if item[0] == "unclassified":
                unclassified += 1; continue
            if item[0] != "completed":
                unanalyzed += 1; continue
            codes = con.execute("SELECT DISTINCT question_code FROM question_response_types WHERE response_key=?", (key,)).fetchall()
            if not codes:
                unclassified += 1; continue
            classified += 1
            for code, in codes: counts[code] += 1
        all_types = [{"code": code, "label": QUESTION_TYPE_LABELS[code], "count": counts[code],
                      "rate": round(counts[code] / len(meaningful) * 100, 1) if meaningful else 0}
                     for code in QUESTION_TYPE_LABELS]
        all_types.sort(key=lambda item: (-item["count"], item["code"]))
        status = "completed" if meaningful and unanalyzed == 0 else ("no_responses" if not meaningful else "partial")
        return {"status": status, "validRespondents": len(meaningful), "questionInputCount": len(rows),
                "classifiedCount": classified, "unclassifiedCount": unclassified, "unanalyzedCount": unanalyzed,
                "topTypes": [item for item in all_types if item["count"] > 0][:3], "allTypes": all_types}
    finally:
        con.close()


@app.get("/health")
def health():
    query("SELECT COUNT(*) FROM events")
    return {"status": "ok", "db": "ok", "today": today().isoformat(), "demo": demo_today() is not None}


def _thanks_mail_summary(e, s, now):
    send_by, passed = thanks.send_by_info(e, s, now)
    return drop_none({"status": s["status"], "phase": s["phase"], "sendBy": send_by, "sendByPassed": passed,
                      "sentAt": s.get("sentAt"), "sentSource": s.get("sentSource")})


def _personal_mail_summary(s):
    return drop_none({"status": s["status"], "phase": s["phase"], "attendanceUploaded": s["attendanceUploaded"],
                      "finalCount": s["finalCount"], "sentCount": s["sentCount"],
                      "targetBy": s["targetBy"], "targetPassed": s["targetPassed"],
                      "sendBy": s["sendBy"], "sendByPassed": s["sendByPassed"], "sentAt": s.get("sentAt")})


def event_mail_summaries(t, now):
    """행사별 감사 메일·맞춤 메일 현황 ({event_id: ...} 둘). /thanks·/personal-mail·홈(/dashboard)과 같은 함수로 계산하고
    저장은 하지 않음 (맞춤 메일 부서 요청 동기화는 부르지 않음). 메일 표를 못 읽으면 빈 dict."""
    thanks_out, personal_out = {}, {}
    try:
        con = mail_approvals.open_db()
    except HTTPException:
        return thanks_out, personal_out
    try:
        try:
            rows, by_event, uploads = thanks.load_context(con)
            for e in rows:
                eid = e["event_id"]
                s = thanks.event_status(e, by_event.get(eid, []), uploads.get(eid), t, now)
                thanks_out[eid] = _thanks_mail_summary(e, s, now)
        except sqlite3.OperationalError:
            pass
        try:
            personal_out = {s["eventId"]: _personal_mail_summary(s) for s in event_summaries(con, t, now)}
        except (HTTPException, sqlite3.OperationalError):
            pass
    finally:
        con.close()
    return thanks_out, personal_out


@app.get("/events")
def events():
    t, now = today(), mail_approvals.now_str()
    rows = query("""
        SELECT e.event_id AS eventId, e.event_name AS eventName, e.event_date AS eventDate, e.event_type AS eventType,
               e.applied_count AS appliedCount, e.attended_count AS attendedCount,
               e.thanks_mail_date AS thanksMailDate, e.note,
               (SELECT COUNT(*) FROM surveys s WHERE s.event_id = e.event_id AND s.response_date <= ?) AS surveyCount
        FROM events e ORDER BY e.event_id
    """, (t.isoformat(),))   # 설문 응답 수 = 감사 메일 화면과 같은 셈 (기준일까지 DB 에 들어온 응답)
    thanks_mail, personal_mail = event_mail_summaries(t, now)
    for r in rows:
        r["thanksMail"] = thanks_mail.get(r["eventId"])
        r["personalMail"] = personal_mail.get(r["eventId"])
    return rows


@app.get("/event-performance/{event_id}")
def event_performance(event_id: str):
    """행사성과 확인 화면의 01~03 영역에 필요한 DB 집계와 원자료를 반환합니다.

    후속 연락 숫자 (followup_numbers, 각 화면과 같은 규칙 함수):
      salesPerformanceCount  실제 영업성과 건 수 (신규 업무는 직접 연락 + 추가 진행 예정 + 회신 완료)
      followupStats.personalMail        {targetCount, sentCount, overdueCount} 또는 null(참석 명단 업로드 전·행사 전)
      followupStats.inquiries           {totalCount(답변 불필요 제외), answeredCount, lateCount, overdueCount}
      followupStats.departmentRequests  {totalCount(이관됨 제외), repliedCount, checkingCount, overdueCount}
    표를 읽지 못하면 그 값만 null.
    """
    event_rows = query("""
        SELECT event_id AS eventId, event_name AS eventName, event_date AS eventDate,
               event_type AS eventType, applied_count AS appliedCount,
               attended_count AS attendedCount, survey_count AS surveyCount
        FROM events WHERE event_id = ?
    """, (event_id,))
    if not event_rows:
        raise HTTPException(404, "행사를 찾을 수 없습니다.")

    event = event_rows[0]
    event["surveyResponseCount"] = query("""
        SELECT COUNT(*) AS count FROM surveys WHERE event_id = ?
    """, (event_id,))[0]["count"]
    event["surveyIdentifiedCount"] = query("""
        SELECT COUNT(*) AS count FROM surveys
        WHERE event_id = ?
          AND matched = 'Y'
    """, (event_id,))[0]["count"]
    event["surveyAnonymousCount"] = query("""
        SELECT COUNT(*) AS count FROM surveys
        WHERE event_id = ?
          AND (email IS NULL OR TRIM(email) = '')
    """, (event_id,))[0]["count"]
    event["surveyStats"] = query("""
        SELECT
          AVG(q1_satisfaction) AS q1Average,
          AVG(q2_helpfulness) AS q2Average,
          AVG(q3_recommend) AS q3Average,
          SUM(CASE WHEN q3_recommend >= 9 THEN 1 ELSE 0 END) AS q3Promoter,
          SUM(CASE WHEN q3_recommend BETWEEN 7 AND 8 THEN 1 ELSE 0 END) AS q3Neutral,
          SUM(CASE WHEN q3_recommend <= 6 THEN 1 ELSE 0 END) AS q3Detractor,
          COALESCE(SUM(CASE WHEN q6_adoption IN ('Y', 'REVIEW', 'N') THEN 1 ELSE 0 END), 0) AS adoptionValid,
          COALESCE(SUM(CASE WHEN q6_adoption = 'Y' THEN 1 ELSE 0 END), 0) AS adoptionYes,
          COALESCE(SUM(CASE WHEN q6_adoption = 'REVIEW' THEN 1 ELSE 0 END), 0) AS adoptionReview,
          COALESCE(SUM(CASE WHEN q6_adoption = 'N' THEN 1 ELSE 0 END), 0) AS adoptionNo,
          COALESCE(SUM(CASE WHEN q7_contact_wish IN ('Y', 'N') THEN 1 ELSE 0 END), 0) AS contactValid,
          COALESCE(SUM(CASE WHEN q7_contact_wish = 'Y' THEN 1 ELSE 0 END), 0) AS contactYes,
          COALESCE(SUM(CASE WHEN q7_contact_wish = 'N' THEN 1 ELSE 0 END), 0) AS contactNo,
          COALESCE(SUM(CASE WHEN q7_contact_wish = 'Y'
                AND (email IS NULL OR TRIM(email) = '' OR matched <> 'Y')
              THEN 1 ELSE 0 END), 0) AS contactNeedsVerification
        FROM surveys WHERE event_id = ?
    """, (event_id,))[0]
    event["q4TopicAnalysis"] = stored_survey_topics(event_id, "Q4")
    event["q5TopicAnalysis"] = stored_survey_topics(event_id, "Q5")
    event["questionTypeAnalysis"] = stored_question_types(event_id)
    event["thankYouStats"] = thank_you_stats(event_id)
    # Keep the existing frontend field as a compatibility alias. It now contains
    # persisted semantic topics when analysis has completed, never raw phrases.
    event["positiveFactors"] = event["q4TopicAnalysis"]["topics"]
    event["futureTopics"] = event["q5TopicAnalysis"]["topics"]
    event["customerStats"] = query("""
        SELECT
          COUNT(DISTINCT CASE WHEN c.company_key IS NOT NULL AND co.company_key IS NOT NULL THEN c.company_key END) AS companyCount,
          COUNT(DISTINCT CASE WHEN NOT EXISTS (
            SELECT 1
            FROM participation prior
            JOIN events prior_event ON prior_event.event_id = prior.event_id
            WHERE prior.email = p.email
              AND prior.attended = 'Y'
              AND prior_event.event_date < current_event.event_date
              AND prior_event.event_id <> 'E07'
          ) THEN p.email END) AS firstParticipationCount,
          COUNT(DISTINCT CASE WHEN EXISTS (
            SELECT 1
            FROM participation prior
            JOIN events prior_event ON prior_event.event_id = prior.event_id
            WHERE prior.email = p.email
              AND prior.attended = 'Y'
              AND prior_event.event_date < current_event.event_date
              AND prior_event.event_id <> 'E07'
          ) THEN p.email END) AS returningParticipationCount,
          COUNT(DISTINCT CASE WHEN p.consent = 'Y' THEN p.email END) AS consentCount
        FROM participation p
        JOIN events current_event ON current_event.event_id = p.event_id
        LEFT JOIN customers c ON c.email = p.email
        LEFT JOIN companies co ON co.company_key = c.company_key
        WHERE p.event_id = ?
          AND p.event_id <> 'E07'
          AND p.attended = 'Y'
    """, (event_id,))[0]
    attendee_titles = query("""
        SELECT email, title
        FROM participation
        WHERE event_id = ?
          AND event_id <> 'E07'
          AND attended = 'Y'
          AND COALESCE(is_test, 0) = 0
        ORDER BY source_row
    """, (event_id,))
    role_by_email = {}
    for attendee in attendee_titles:
        role_by_email.setdefault(attendee["email"], role_of(attendee.get("title")))
    role_counts = Counter(role_by_email.values())
    attendee_total = len(role_by_email)
    event["roleDistribution"] = [
        {"label": label, "count": count, "rate": round(count / attendee_total * 100, 1)}
        for label, count in sorted(role_counts.items(), key=lambda item: (-item[1], item[0]))
        if count > 0
    ] if attendee_total else []
    event["surveyResponses"] = query("""
        SELECT survey_id AS responseId, event_id AS eventId, response_date AS responseDate,
               q1_satisfaction AS q1, q2_helpfulness AS q2, q3_recommend AS q3,
               q4_helpful_content AS q4, q5_wanted_topic AS q5,
               q6_adoption AS q6, q7_contact_wish AS q7, email,
               matched = 'Y' AS identified
        FROM surveys WHERE event_id = ? ORDER BY response_date, survey_id
    """, (event_id,))
    event["recipients"] = query("""
        WITH attendance AS (
          SELECT email, SUM(attended = 'Y') AS attendanceCount
          FROM participation GROUP BY email
        )
        SELECT p.email AS id, p.name, p.company, p.title, p.email,
               p.attended = 'Y' AS attended, COALESCE(p.consent, 'UNKNOWN') AS consent,
               a.attendanceCount, s.survey_id IS NOT NULL AS surveyResponded,
               p.pre_question AS preQuestion, p.event_id AS eventId
        FROM participation p
        JOIN attendance a ON a.email = p.email
        LEFT JOIN surveys s ON s.event_id = p.event_id AND s.email = p.email
        WHERE p.event_id = ?
          AND p.attended = 'Y'
        ORDER BY p.source_row
    """, (event_id,))
    event.update(followup_numbers(event_id))
    return event


def _request_event(row, inquiry_event):
    """부서 요청의 행사: 문의 건은 inquiries.event_id, 맞춤 메일 건은 case_id 'PM-<행사>-<이메일>'의 행사."""
    if row["inquiry_id"]:
        return inquiry_event.get(row["inquiry_id"])
    split = _split_case_id(row["case_id"])
    return split[0] if split else None


def _personal_mail_numbers(con, event_id, t, now):
    """맞춤 메일 (/personal-mail·홈과 같은 event_summaries). 작성 대기(명단 업로드 전·행사 전)면 None.
    overdueCount = 발송 기한(mail_approvals.personal_mail_deadline)이 지났는데 아직 안 보낸 건 (늦게 보낸 건은 안 셈)."""
    try:
        s = next((x for x in event_summaries(con, t, now) if x["eventId"] == event_id), None)
    except HTTPException:
        return None
    if not s or s["status"] == "draft":
        return None
    return {"targetCount": s["finalCount"], "sentCount": s["sentCount"],
            "overdueCount": s["pendingCount"] if s["sendByPassed"] else 0}


def followup_numbers(event_id):
    """행사 성과 화면의 후속 연락 숫자 (후속 연락 완료 지표·05 표·영업성과)."""
    t, now = today(), mail_approvals.now_str()
    try:
        con = mail_approvals.open_db()
    except HTTPException:
        return {"salesPerformanceCount": None, "salesInquiryCount": None,
                "followupStats": {"personalMail": None, "inquiries": None, "departmentRequests": None}}
    try:
        sync_personal_requests(con)  # 예약 시각이 지난 맞춤 메일의 부서 요청 (/dashboard·요청함과 같은 숫자)
        personal = _personal_mail_numbers(con, event_id, t, now)
        try:
            all_inquiries = con.execute("SELECT inquiry_id, event_id, received_at, status FROM inquiries").fetchall()
            requests = con.execute("SELECT * FROM department_requests").fetchall()
            sales_summary = sales_performance_data.summary(sales_performance_data.records(con, event_id))
        except sqlite3.OperationalError:
            return {"salesPerformanceCount": None, "salesInquiryCount": None,
                    "followupStats": {"personalMail": personal, "inquiries": None, "departmentRequests": None}}
    finally:
        con.close()

    rules = inquiry_rules.deadline_rules()
    mine = [r for r in all_inquiries if r["event_id"] == event_id]
    deadlines = Counter(inquiry_rules.deadline_of(date.fromisoformat(r["received_at"][:10]), t, r["status"], rules) for r in mine)
    inquiry_event = {r["inquiry_id"]: r["event_id"] for r in all_inquiries}
    event_requests = [r for r in requests if _request_event(r, inquiry_event) == event_id]
    live = dept_rules.active(event_requests)
    return {
        "salesPerformanceCount": sales_summary["salesPerformanceCount"],
        # Compatibility alias for older clients.
        "salesInquiryCount": sales_summary["salesInquiryCount"],
        "followupStats": {
            "personalMail": personal,
            "inquiries": {"totalCount": sum(r["status"] != "no_reply" for r in mine),
                          "answeredCount": sum(r["status"] == "answered" for r in mine),
                          "lateCount": deadlines["late"], "overdueCount": deadlines["overdue"]},
            "departmentRequests": {"totalCount": len(live),
                                   "repliedCount": sum(r["status"] == "replied" for r in live),
                                   "checkingCount": sum(r["status"] == "checking" for r in live),
                                   "overdueCount": sum(dept_rules.overdue(r, t) for r in live)},
        },
    }


@app.get("/customers")
def customers():
    rows = query("""
        WITH counts AS (
            SELECT p.email, COUNT(*) AS applied, SUM(p.attended = 'Y') AS attended
            FROM participation p
            JOIN events e ON e.event_id = p.event_id   -- DB에 등록된 행사 기준
            GROUP BY p.email
        )
        SELECT c.email AS id, c.name, c.company, c.title, c.email,
               COALESCE(n.attended, 0) > 0 AS attended,
               COALESCE(c.consent, 'UNKNOWN') AS consent,
               COALESCE(n.attended, 0) AS attendanceCount,
               EXISTS (SELECT 1 FROM surveys s WHERE s.email = c.email) AS surveyResponded,
               co.industry_mid AS industry,
               CASE WHEN COALESCE(n.attended, 0) >= 2 THEN 'Y' ELSE 'N' END AS existingCustomer,
               c.first_event_id AS firstEventId, c.last_event_id AS lastEventId,
               COALESCE(n.applied, 0) AS appliedCount,
               COALESCE(n.attended, 0) AS attendedCount
        FROM customers c
        LEFT JOIN companies co ON co.company_key = c.company_key
        LEFT JOIN counts n ON n.email = c.email
        ORDER BY c.email
    """)
    # 설문 Q5(듣고 싶은 주제): 고객별로 최근 응답 순, 중복 제거
    topics = {}
    for t in query("""
        SELECT email, TRIM(q5_wanted_topic) AS topic FROM surveys
        WHERE email IS NOT NULL AND TRIM(COALESCE(q5_wanted_topic, '')) <> ''
        ORDER BY response_date DESC, survey_id DESC
    """):
        seen = topics.setdefault(t["email"], [])
        if t["topic"] not in seen:
            seen.append(t["topic"])
    for r in rows:
        r["interests"] = ", ".join(topics.get(r["email"], []))
    return to_bool(rows, "attended", "surveyResponded")


@app.get("/participation")
def participation():
    rows = query("""
        WITH attended AS (
            SELECT email, SUM(attended = 'Y') AS n FROM participation GROUP BY email
        )
        SELECT p.email AS id, p.name, p.company, p.title, p.email,
               p.attended = 'Y' AS attended,
               COALESCE(p.consent, 'UNKNOWN') AS consent,
               a.n AS attendanceCount,
               s.survey_id IS NOT NULL AS surveyResponded,
               p.pre_question AS preQuestion,
               i.memo AS interactionMemo,
               s.q4_helpful_content AS q4, s.q5_wanted_topic AS q5, s.q6_adoption AS q6, s.q7_contact_wish AS q7,
               p.event_id AS eventId, e.event_name AS eventName, p.note
        FROM participation p
        JOIN events e ON e.event_id = p.event_id
        JOIN attended a ON a.email = p.email
        LEFT JOIN surveys s ON s.event_id = p.event_id AND s.email = p.email        -- (행사, 이메일)당 최대 1건
        LEFT JOIN interactions i ON i.event_id = p.event_id AND i.email = p.email   -- (행사, 이메일)당 최대 1건
        ORDER BY p.event_id, p.source_row
    """)
    out = []
    for r in to_bool(rows, "attended", "surveyResponded"):
        answers = {"q4": r.pop("q4"), "q5": r.pop("q5"),
                   "q6": ADOPTION_LABEL.get(r.pop("q6")), "q7": YES_NO_LABEL.get(r.pop("q7"))}
        if r["surveyResponded"]:
            r["surveyAnswers"] = drop_none(answers)
        if r["interactionMemo"] is None:
            del r["interactionMemo"]
        out.append(r)
    return out


@app.get("/surveys")
def surveys():
    rows = query("""
        SELECT s.survey_id, s.event_id, e.event_name, s.response_date,
               s.q1_satisfaction, s.q2_helpfulness, s.q3_recommend, s.q4_helpful_content, s.q5_wanted_topic,
               s.q6_adoption, s.q7_contact_wish, s.email, s.matched
        FROM surveys s
        LEFT JOIN events e ON e.event_id = s.event_id
        ORDER BY s.survey_id
    """)
    out = []
    for r in rows:
        email = r["email"]
        identified = r["matched"] == "Y"
        answers = drop_none({
            "Q1": r["q1_satisfaction"], "Q2": r["q2_helpfulness"], "Q3": r["q3_recommend"],
            "Q4": r["q4_helpful_content"], "Q5": r["q5_wanted_topic"],
            "Q6": ADOPTION_LABEL.get(r["q6_adoption"]), "Q7": YES_NO_LABEL.get(r["q7_contact_wish"]),
            "Q8": email,
        })
        out.append(drop_none({
            "responseId": r["survey_id"],
            "eventId": r["event_id"],
            "answers": {k: str(v) for k, v in answers.items()},
            "email": email,
            "customerLinkKey": f"{r['event_id']}:{email}" if email else None,
            "identified": identified,
            "contactFollowUp": r["q7_contact_wish"] == "Y",
            "eventName": r["event_name"],
            "responseDate": r["response_date"],
            "linkedState": "연결 완료" if identified else "연결 확인 필요" if email else "익명 응답",
        }))
    return out


@app.get("/interactions")
def interactions():
    return query("""
        SELECT i.interaction_id AS id, COALESCE(i.event_id, i.source_event_id) AS eventId, e.event_name AS eventName,
               i.name, i.company, i.email,
               i.contact_date AS contactDate, i.method, i.memo, i.result
        FROM interactions i
        LEFT JOIN events e ON e.event_id = i.event_id
        ORDER BY i.interaction_id
    """)


@app.get("/contents")
def contents():
    return query("""
        SELECT content_id AS contentId, published_date AS publishedDate, channel, title, topic, audience, url
        FROM contents ORDER BY content_id
    """)
