"""맞춤 메일 API (/personal-mail). 자세한 규칙은 docs/personal-mail.md.

초안 문장은 backend/custom_mail/build_mails.py 규칙으로 만든 custom_mail_rows 표를 그대로 씁니다 (이 파일에서 만들지 않음).

받는 사람: DB 참석 명단(participation attended='Y', 감사 메일에서 업로드) ⋈ 초안 (행사 + 이메일, 갈래 THANKS_ONLY 제외)
  행사 전(행사일 > 기준일)              phase 'before', 받는 사람 0명
  참석 명단 업로드 기록 없음            status 'draft'(작성 대기), 저장된 초안이 있어도 0명
  명단엔 있는데 초안이 없는 사람         목록에서 빼고 unmatchedCount 로 개수만
받는 사람별 상태는 personal_mail_drafts 표 (backend/db/schema.sql). 행이 없으면 '검토 대기 · 승인 안 함'.
  승인: approved + approved_hash(승인 당시 제목·본문 hash). 지금 내용과 다르면 approvalInvalid(재승인)
  발송: [지금 발송] sent_at / [예약 발송] scheduled_at (예약 시각이 지나면 발송으로 봄). 승인이 유효한 메일만 보냄
  실제 메일은 보내지 않고 상태만 기록합니다 (발송 시뮬레이션).
행사 상태: draft / review(안 보낸 사람이 있음) / scheduled(남은 사람이 모두 예약) / sent(포함한 사람 모두 발송)
발송 기한 두 단계 (REQ-A16, 12/2): 목표 = mail_approvals.personal_mail_target (행사 다음 날부터 영업일 3일째, 지나면 '목표 지남' 주의),
  기한 = mail_approvals.personal_mail_deadline (영업일 5일째 = 일주일, 그날 23:59까지, 지나면 '기한 지남'). 주말·org.json holidays 제외.
  홈(/dashboard)도 같은 함수.
중요 = 초안 approval '한 통씩 승인' (approvalType individual. 대표·임원 직함, 설문 연락 희망 — backend/pre_question/plan_followups.py 가 정함).
  화면 승인은 중요 여부와 상관없이 [승인 후 다음](한 명) / [선택 승인](고른 사람) / [승인 취소 n건](승인 완료 전체 해제).
부서 요청 (요청함 연결): 담당자 연결 갈래(SALES·STAFF)이고 [요청함에 보내기]가 켜진 사람의 메일이 발송되면
  department_requests 에 요청 1건 (origin '맞춤 메일', case_id 'PM-<행사>-<이메일>' 고정, 이미 있으면 안 만듦).
  지금 발송 = 발송 트랜잭션 안에서, 예약 발송 = 예약 시각이 지난 뒤 처음 읽을 때 sync_personal_requests (requested_at = 예약 시각).
  회신 기한 = request_due 가 발송일 이후면 그 값, 아니면 발송일 + 3영업일 (주말·org.json holidays 제외).
  발송 전·예약 취소·발송 제외·기존 발송 기록 행사는 만들지 않음. 요청함·모아보기의 고객 요약은 request_subjects.
  예외 — 영업 고객 (12/2 팀 결정): 영업 갈래(SALES)이고 부서가 '영업'·요청함에 보내기 켜짐·발송 제외 아님이면
  메일 발송을 기다리지 않고 영업 고객으로 정해진 때 바로 요청 1건 (sync_sales_requests, 읽을 때 맞춤).
  기존 발송 기록 행사도 포함 (requested_at = 기록 발송일). 그 뒤 영업에서 빠지면(끄기·부서 변경·발송 제외)
  아직 아무도 손대지 않은 요청만 거둬들임. 영업 성과는 요청함 기준으로 세므로 맞춤 메일 영업 고객이 빠지지 않게 하려는 것.
기존 발송 기록: 행사별 설정 event_mail_settings.personal_mail_record_sent = 'Y' 인 행사는 발송 기한 날짜가 기준일 이하이면 받는 사람 모두 발송 완료로 봄
  (감사 메일 events.thanks_mail_sent 처럼 읽을 때 판정, DB 에 쓰지 않음. 원본에 맞춤 메일 발송 칸이 없어 시연용 가정)
"""
import json
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app import mail_approvals as ma
from backend.app.inquiries import _context as inquiry_context, _next_id
from backend.app.thanks import load_uploads
from backend.app.users import current_user_name
from backend.config import org
from backend.custom_mail import store
from backend.db.conn import ROOT, body_hash, today
from backend.inquiry import rules as inquiry_rules
from backend.pre_question.plan_followups import EXEC_TITLES

router = APIRouter()

INDIVIDUAL = "한 통씩 승인"   # CSV approval 값 (화면 표시는 '중요')
BRANCH_LABEL = {   # 화면 이름. SALES·STAFF 는 같은 '담당자 연결' (부서 기본값으로 구분: _request_default)
    "SALES": "담당자 연결", "ARTICLE": "글 안내", "STAFF": "담당자 연결",
    "CUSTOM_TOPIC": "관심 글 추천", "THANKS_ONLY": "감사 메일만",
}
ADOPTION_LABEL = {"Y": "예", "REVIEW": "검토 중", "N": "아니오"}
YES_NO_LABEL = {"Y": "예", "N": "아니오"}
VALID_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

# 사전 질문 → 화면 질문 유형 Q01~Q08. question_map.json 각 규칙의 'topic' 칸이 원본이고 (규칙 하나가 갈래·글·유형을 함께 가짐),
# 질문에 규칙의 'match' 가 들어 있으면 그 규칙의 topic. 규칙이 없거나 topic 이 없으면 Q08(기타).
# 토요일 안건 8 '질문 분류 통일'의 짝짓기 초안 — 팀 확인 전.
QUESTION_MAP_PATH = ROOT / "backend" / "pre_question" / "question_map.json"
OTHER_TOPIC = "Q08"


_topic_cache = {}


def _topic_rules():
    """[(match, topic)] question_map.json 순서대로. 파일이 바뀌면(수정 시각·크기) 다시 읽음."""
    info = QUESTION_MAP_PATH.stat()
    stamp = (str(QUESTION_MAP_PATH), info.st_mtime_ns, info.st_size)
    if _topic_cache.get("stamp") != stamp:
        rules = json.loads(QUESTION_MAP_PATH.read_text(encoding="utf-8"))["rules"]
        _topic_cache.update(stamp=stamp, rules=[(r["match"], r.get("topic") or OTHER_TOPIC) for r in rules])
    return _topic_cache["rules"]


def _request_default(branch, question):
    """담당자 연결 기본값 (부서, 요청함에 보낼지). 부서는 backend/config/org.json 5개.
    SALES → 영업 / STAFF → 질문을 문의 처리 추천 부서 규칙(org.json handles)으로 맞춤, 못 찾으면 기본 부서 /
    그 밖 갈래 → 기본 부서, 요청함에 안 보냄."""
    if branch == "SALES":
        return "영업", True
    if branch == "STAFF":
        return inquiry_rules.recommend_department("담당자 확인", question or ""), True
    return org.default_department(), False


def _request(st, branch, question):
    """저장된 요청함 값 + 기본값 → {send, dept, due}. 예전 부서 이름(마케팅팀 등)은 새 이름으로 바꿔 보여 줌 (DB 는 그대로)."""
    dept_default, send_default = _request_default(branch, question)
    st = st or {}
    return {"send": bool(st["request_send"]) if st.get("request_send") is not None else send_default,
            "dept": org.current_department(st.get("request_dept")) or dept_default,
            "due": st.get("request_due") or None}


def question_topic(question):
    if not question:
        return None
    return next((topic for match, topic in _topic_rules() if match in question), OTHER_TOPIC)


# ---- 재료 읽기 ----

def record_sent_events(con):
    """기존 발송 기록으로 볼 행사 ID (행사별 설정 event_mail_settings.personal_mail_record_sent, 새 행사는 아님)."""
    return {r[0] for r in con.execute(
        "SELECT event_id FROM event_mail_settings WHERE personal_mail_record_sent = 'Y'")}


def _record_day(con, ev, t):
    """기존 발송 기록 행사이고 발송 기한 날짜가 기준일 이하이면 그 날짜('YYYY-MM-DD'), 아니면 None."""
    if ev["event_id"] not in record_sent_events(con):
        return None
    day = ma.personal_mail_deadline(ev["event_date"])
    return day.isoformat() if day and day <= t else None


def load_mails(con):
    """{(event_id, email): 초안 행}. THANKS_ONLY 는 뺌. 초안이 없으면 빈 dict, 표가 없으면 503."""
    try:
        rows = store.load_rows(con)
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"맞춤 메일 초안 표를 읽지 못했어요 ({e}). API 서버를 다시 시작해 주세요.")
    return {(r["event_id"], ma.norm_email(r["email"])): r for r in rows if r.get("branch") != "THANKS_ONLY"}


def _profiles():
    """DB 표를 못 읽을 때만 쓰는 대체 재료 (data/processed/profiles.json)."""
    p = ROOT / "data" / "processed" / "profiles.json"
    if not p.exists():
        return {}
    return {ma.norm_email(x["email"]): x for x in json.loads(p.read_text(encoding="utf-8"))}


def _events(con, event_id=None):
    sql, args = "SELECT event_id, event_name, event_date FROM events WHERE event_date IS NOT NULL", []
    if event_id:
        sql, args = sql + " AND event_id = ?", [event_id]
    return [dict(r) for r in con.execute(sql + " ORDER BY event_date, event_id", args)]


def _attended(con, event_id=None):
    """{event_id: {email: participation 행}} 참석한 사람만."""
    sql, args = "SELECT event_id, email, name, company, title, pre_question, consent FROM participation WHERE attended = 'Y'", []
    if event_id:
        sql, args = sql + " AND event_id = ?", [event_id]
    out = {}
    for r in con.execute(sql, args):
        out.setdefault(r["event_id"], {})[ma.norm_email(r["email"])] = dict(r)
    return out


def _states(con, event_id=None):
    """{(event_id, email): personal_mail_drafts 행}."""
    sql, args = "SELECT * FROM personal_mail_drafts", []
    if event_id:
        sql, args = sql + " WHERE event_id = ?", [event_id]
    try:
        return {(r["event_id"], r["email"]): dict(r) for r in con.execute(sql, args)}
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"맞춤 메일 상태 표를 읽지 못했어요 ({e}). API 서버를 다시 시작해 주세요.")


def _target_by(event):
    day = ma.personal_mail_target(event["event_date"])
    return f"{day.isoformat()} 23:59" if day else None


def _send_by(event):
    day = ma.personal_mail_deadline(event["event_date"])
    return f"{day.isoformat()} 23:59" if day else None


# ---- 받는 사람 상태 ----

def person_state(m, st, now):
    """CSV 행 + 상태 행 → 제목·본문·발송 상태·승인 유효 여부. 집계(이 파일·dashboard.py) 공통."""
    st = st or {}
    subject = st.get("subject_edited") if st.get("subject_edited") is not None else m["subject"]
    body = st.get("body_edited") if st.get("body_edited") is not None else m["body"]
    h = body_hash(subject, body)
    if st.get("sent_at") or (st.get("scheduled_at") and st["scheduled_at"] <= now):
        status = "sent"
    elif st.get("scheduled_at"):
        status = "scheduled"
    else:
        status = "review"
    approved = bool(st.get("approved"))
    invalid = approved and status == "review" and st.get("approved_hash") != h
    return {"subject": subject, "body": body, "hash": h, "status": status, "excluded": bool(st.get("excluded")),
            "approved": approved and not invalid, "approvalInvalid": invalid,
            "edited": st.get("subject_edited") is not None or st.get("body_edited") is not None,
            "individual": m.get("approval") == INDIVIDUAL}


def _matched(csv_mails, attended, event_id):
    """그 행사의 받는 사람 [(email, CSV 행, 명단 행)] 와 명단엔 있는데 CSV에 없는 사람 수."""
    people = attended.get(event_id, {})
    pairs = [(email, csv_mails[(event_id, email)], p) for email, p in people.items() if (event_id, email) in csv_mails]
    pairs.sort(key=lambda x: ((x[2].get("name") or x[1]["name"] or ""), x[0]))
    return pairs, len(people) - len(pairs)


def _event_summary(con, ev, upload, pairs, unmatched, states, t, now):
    phase = "before" if ev["event_date"][:10] > t.isoformat() else "after"
    ready = phase == "after" and upload is not None
    people = [person_state(m, states.get((ev["event_id"], email)), now) for email, m, _ in pairs] if ready else []
    record = _record_day(con, ev, t) if ready else None
    if record:
        for p in people:
            if not p["excluded"]:
                p.update(status="sent", approved=False, approvalInvalid=False)
    included = [p for p in people if not p["excluded"]]
    unsent = [p for p in included if p["status"] != "sent"]
    if not ready:
        status = "draft"
    elif included and not unsent:
        status = "sent"
    elif unsent and all(p["status"] == "scheduled" for p in unsent):
        status = "scheduled"
    else:
        status = "review"
    send_by, target_by = _send_by(ev), _target_by(ev)
    rows = [states.get((ev["event_id"], email)) or {} for email, _, _ in pairs] if ready else []
    sent_times = [record if record else (r.get("sent_at") or r.get("scheduled_at")) for r, p in zip(rows, people) if p["status"] == "sent"]
    sched_times = [r.get("scheduled_at") for r, p in zip(rows, people) if p["status"] == "scheduled"]
    out = {
        "eventId": ev["event_id"], "eventName": ev["event_name"], "eventDate": ev["event_date"], "phase": phase,
        "status": status, "attendanceUploaded": upload is not None,
        "attendedCount": len(pairs) + unmatched if ready else 0,
        "recipientCount": len(people), "unmatchedCount": unmatched if ready else 0,
        "excludedCount": len(people) - len(included), "finalCount": len(included),
        "individualCount": sum(p["individual"] for p in included),
        "approvedCount": sum(p["approved"] for p in unsent if p["status"] == "review"),
        "invalidCount": sum(p["approvalInvalid"] for p in included),
        "individualLeft": sum(p["individual"] and not p["approved"] for p in unsent if p["status"] == "review"),
        "bulkLeft": sum(not p["individual"] and not p["approved"] for p in unsent if p["status"] == "review"),
        "individualApproved": sum(p["individual"] and p["approved"] for p in unsent if p["status"] == "review"),
        "bulkApproved": sum(not p["individual"] and p["approved"] for p in unsent if p["status"] == "review"),
        "scheduledCount": len(sched_times), "sentCount": len(sent_times), "pendingCount": len(unsent),
        "sendBy": send_by, "sendByPassed": (now[:16] > send_by) if send_by else None,
        "targetBy": target_by, "targetPassed": (now[:16] > target_by) if target_by else None,
    }
    if sched_times:
        out["scheduledAt"] = min(sched_times)
    if sent_times:
        out["sentAt"] = min(sent_times)
    out["sentSource"] = "record" if record else ("approval" if sent_times else None)
    return out


def event_summaries(con, t=None, now=None, csv_mails=None):
    """행사별 요약 목록 (/personal-mail 과 홈 /dashboard 공통)."""
    t, now = t or today(), now or ma.now_str()
    csv_mails = load_mails(con) if csv_mails is None else csv_mails
    uploads, attended, states = load_uploads(con), _attended(con), _states(con)
    out = []
    for ev in _events(con):
        pairs, unmatched = _matched(csv_mails, attended, ev["event_id"])
        out.append(_event_summary(con, ev, uploads.get(ev["event_id"]), pairs, unmatched, states, t, now))
    return out


def mail_stages(con, t=None, now=None):
    """영업 후보가 볼 맞춤 메일 진행 단계 {(event_id, email): 'reviewable' | 'hold' | 'waiting'} (읽기 전용, 저장 안 함).
    _event_summary 와 같은 판정: 참석 명단 업로드가 있는 행사 후(phase after)의 받는 사람만 보고,
      발송 제외 → hold / 발송(지금 발송·예약 시각 지남) 또는 기존 발송 기록 행사 → reviewable / 그 밖 → waiting.
    표에 없는 사람(받는 사람이 아님)은 키가 없음 = waiting. 초안 표가 없으면 빈 dict."""
    t, now = t or today(), now or ma.now_str()
    try:
        csv_mails = load_mails(con)
    except HTTPException:
        return {}
    uploads, attended, states = load_uploads(con), _attended(con), _states(con)
    stages = {}
    for ev in _events(con):
        event_id = ev["event_id"]
        if uploads.get(event_id) is None or ev["event_date"][:10] > t.isoformat():
            continue
        pairs, _ = _matched(csv_mails, attended, event_id)
        record = _record_day(con, ev, t)
        for email, m, _ in pairs:
            p = person_state(m, states.get((event_id, email)), now)
            stages[(event_id, email)] = ("hold" if p["excluded"]
                                         else "reviewable" if record or p["status"] == "sent" else "waiting")
    return stages


# ---- 근거 ----

def _article(con, value):
    """CSV article 'C001 제목' → {id, title, publishedDate}."""
    if not value:
        return None
    cid, _, title = value.partition(" ")
    row = con.execute("SELECT title, published_date FROM contents WHERE content_id = ?", [cid]).fetchone()
    return {"id": cid, "title": row["title"] if row else title, "publishedDate": row["published_date"] if row else None}


def _evidence_db(con, event_id, email, t):
    """현장·연락 기록, 설문 응답, 참석 이력. DB 표를 못 읽으면 None (profiles.json 으로 대체)."""
    day = t.isoformat()
    try:
        contacts = [dict(r) for r in con.execute(
            "SELECT contact_date, method, memo, result FROM interactions WHERE event_id = ? AND lower(email) = ?"
            " AND contact_date <= ? ORDER BY contact_date, interaction_id", [event_id, email, day])]
        survey = con.execute(
            "SELECT q5_wanted_topic, q6_adoption, q7_contact_wish FROM surveys WHERE event_id = ? AND lower(email) = ?"
            " AND (response_date IS NULL OR response_date <= ?) ORDER BY response_date DESC LIMIT 1", [event_id, email, day]).fetchone()
        history = [dict(r) for r in con.execute(
            "SELECT p.event_id, e.event_name, e.event_date, p.pre_question,"
            " EXISTS (SELECT 1 FROM surveys s WHERE s.event_id = p.event_id AND lower(s.email) = lower(p.email)"
            "         AND (s.response_date IS NULL OR s.response_date <= ?)) AS survey_responded"
            " FROM participation p JOIN events e ON e.event_id = p.event_id"
            " WHERE lower(p.email) = ? AND p.attended = 'Y' AND e.event_date <= ? ORDER BY e.event_date DESC",
            [day, email, day])]
    except sqlite3.OperationalError:
        return None
    return contacts, dict(survey) if survey else None, history


def _evidence_profiles(profile, event_id, t):
    day = t.isoformat()
    contacts = [{"contact_date": i.get("contact_date"), "method": i.get("method"), "memo": i.get("memo"), "result": i.get("result")}
                for i in profile.get("interactions", []) if i.get("event_id") == event_id and (i.get("contact_date") or "9999") <= day]
    s = next((s for s in profile.get("surveys", []) if s.get("event_id") == event_id), None)
    survey = {"q5_wanted_topic": s.get("q5_wanted_topic"), "q6_adoption": s.get("q6_adoption"), "q7_contact_wish": s.get("q7_contact_wish")} if s else None
    return contacts, survey, []


def _clean(d):
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


def _approval_reason(title, survey):
    reasons = []
    if any(word in (title or "") for word in EXEC_TITLES):
        reasons.append(f"대표·임원 직함({title})")
    if survey and survey.get("q7_contact_wish") == "Y":
        reasons.append("설문에서 연락을 원함")
    return " · ".join(reasons) or "중요 대상"


def _approval_tags(title, survey):
    """중요 배지 옆 짧은 이유: 대표·임원 / 설문 연락 요청 (_approval_reason 과 같은 기준)."""
    tags = []
    if any(word in (title or "") for word in EXEC_TITLES):
        tags.append("대표·임원")
    if survey and survey.get("q7_contact_wish") == "Y":
        tags.append("설문 연락 요청")
    return tags


def _warnings(m):
    out = []
    if "검수 전 답변" in (m.get("note") or ""):
        out.append("검수 전 답변 포함 · 본부장 확인 필요")
    if m.get("lint"):
        out.append(f"자동 검사 경고 · {m['lint']}")
    return out


def _recipient(con, ev, email, m, p, st, now, t, cache):
    s = person_state(m, st, now)
    if _record_day(con, ev, t) and not s["excluded"]:
        s.update(status="sent", approved=False, approvalInvalid=False)
    branch = m["branch"]
    found = _evidence_db(con, ev["event_id"], email, t)
    if found is None:
        if "profiles" not in cache:
            cache["profiles"] = _profiles()
        found = _evidence_profiles(cache["profiles"].get(email, {}), ev["event_id"], t)
    contacts, survey, history = found
    question = (p.get("pre_question") or m.get("pre_question") or "").strip()
    title = p.get("title") or m.get("title") or ""
    article = _article(con, m.get("article"))
    reason = None if article else (m.get("article_reason") or (m.get("note") if "담당자로 전환" in (m.get("note") or "") else None))
    # 담당자 이름·기한·연락 방식은 화면에 보이지 않음 (CSV·영업 전달 패키지 내부용). 기한은 request.due → DB request_due 에만
    staff = branch in ("SALES", "STAFF")
    st = st or {}
    evidence = _clean({
        "question": question,
        "contacts": [_clean({"date": c["contact_date"], "method": c["method"], "memo": c["memo"], "result": c["result"]}) for c in contacts],
        "survey": _clean({"topic": (survey or {}).get("q5_wanted_topic"), "adoption": ADOPTION_LABEL.get((survey or {}).get("q6_adoption")),
                          "contactWish": YES_NO_LABEL.get((survey or {}).get("q7_contact_wish"))}),
        "attendCount": len(history) or None,
        "attendHistory": [_clean({"eventId": h["event_id"], "eventName": h["event_name"], "eventDate": h["event_date"],
                                  "preQuestion": h["pre_question"], "surveyResponded": bool(h["survey_responded"]),
                                  "current": h["event_id"] == ev["event_id"]}) for h in history],
        "article": article, "articleReason": reason, "staff": staff or None,
        "consent": m.get("consent") if m.get("consent") in ("Y", "N") else None,
    })
    return {
        "email": email, "name": p.get("name") or m["name"], "company": p.get("company") or m.get("company"), "title": title,
        "approvalType": "individual" if s["individual"] else "bulk",
        "approvalReason": _approval_reason(title, survey) if s["individual"] else None,
        "approvalTags": _approval_tags(title, survey) if s["individual"] else [],
        "version": m.get("_version"),
        "branch": branch, "branchLabel": BRANCH_LABEL.get(branch, branch), "questionTopic": question_topic(question),
        "status": s["status"], "approved": s["approved"], "approvalInvalid": s["approvalInvalid"], "excluded": s["excluded"],
        "edited": s["edited"], "approvedBy": st.get("approved_by") if s["approved"] else None,
        "subject": s["subject"], "body": s["body"],
        "sentenceSource": "ai" if (m.get("sentence_source") or "template") != "template" else "template",
        "evidence": evidence, "warnings": _warnings(m),
        "request": _request(st, branch, question),
        "validEmail": bool(VALID_EMAIL.match(email)),
    }


def _history(pairs, states, event_id, now, record=None):
    """발송 이력: 같은 시각에 보낸(예약한) 사람을 한 줄로. 기존 발송 기록 행사는 '기존 발송 기록' 한 줄."""
    if record:
        n = sum(1 for email, _, _ in pairs if not (states.get((event_id, email)) or {}).get("excluded"))
        return [{"at": record, "mode": "record", "count": n, "status": "sent"}]
    groups = {}
    for email, _, _ in pairs:
        st = states.get((event_id, email)) or {}
        at = st.get("sent_at") or st.get("scheduled_at")
        if not at:
            continue
        mode = "now" if st.get("sent_at") else "scheduled"
        g = groups.setdefault((at, mode), {"at": at, "mode": mode, "count": 0, "approvedBy": set()})
        g["count"] += 1
        if st.get("approved_by"):
            g["approvedBy"].add(st["approved_by"])
    out = []
    for g in sorted(groups.values(), key=lambda g: g["at"], reverse=True):
        out.append(_clean({"at": g["at"], "mode": g["mode"], "count": g["count"],
                           "status": "sent" if g["mode"] == "now" or g["at"] <= now else "scheduled",
                           "approvedBy": ", ".join(sorted(g["approvedBy"]))}))
    return out


def _context(con, event_id):
    evs = _events(con, event_id)
    if not evs:
        raise HTTPException(404, f"행사 {event_id} 가 없어요.")
    ev = evs[0]
    csv_mails = load_mails(con)
    pairs, unmatched = _matched(csv_mails, _attended(con, event_id), event_id)
    return ev, pairs, unmatched, load_uploads(con).get(event_id), _states(con, event_id)


def _detail(con, event_id):
    now, t = ma.now_str(), today()
    ev, pairs, unmatched, upload, states = _context(con, event_id)
    out = _event_summary(con, ev, upload, pairs, unmatched, states, t, now)
    ready = out["phase"] == "after" and out["attendanceUploaded"]
    cache = {}
    recipients = [_recipient(con, ev, email, m, p, states.get((event_id, email)), now, t, cache)
                  for email, m, p in pairs] if ready else []
    out["recipients"] = recipients
    out["history"] = _history(pairs, states, event_id, now, _record_day(con, ev, t)) if ready else []
    out["departments"] = org.department_names()
    return out


# ---- 부서 요청 (요청함 연결) ----

STAFF_BRANCHES = ("SALES", "STAFF")
REQUEST_ASK = "맞춤 메일에서 담당자 연결을 안내했어요. 연락 부탁드려요."
SALES_ASK = "맞춤 메일 영업 고객이에요 (영업 신호·도입 관련 질문). 연락 부탁드려요."
SALES_DEPT = "영업"
REQUEST_REPLY_BUSINESS_DAYS = 3   # 회신 기한 기본값 = 발송일 + 3영업일
CASE_PREFIX = "PM-"


def case_id(event_id, email):
    """맞춤 메일 부서 요청의 고정 case_id (그 사람·행사로 정해짐, 다시 발송해도 같음)."""
    return f"{CASE_PREFIX}{event_id}-{email}"


def _split_case_id(cid):
    """case_id → (event_id, email). 맞춤 메일 case_id 가 아니면 None."""
    if not cid or not cid.startswith(CASE_PREFIX) or "-" not in cid[len(CASE_PREFIX):]:
        return None
    event_id, email = cid[len(CASE_PREFIX):].split("-", 1)
    return event_id, email


def _question(p, m):
    """사전 질문 (참석 명단) → 없으면 메일에 쓴 질문 문장 (CSV pre_question)."""
    return ((p or {}).get("pre_question") or m.get("pre_question") or "").strip()


def request_due(saved, sent_day):
    """회신 기한: 저장한 날짜가 발송일 이후(같은 날 포함)면 그 값, 아니면 발송일 + 3영업일."""
    try:
        if saved and date.fromisoformat(saved) >= sent_day:
            return saved
    except ValueError:
        pass
    return inquiry_rules.add_business_days(sent_day, REQUEST_REPLY_BUSINESS_DAYS).isoformat()


def _create_request(con, event_id, email, m, p, st, sent_at):
    """발송된 메일 → 부서 요청 1건 (담당자 연결 갈래 + 요청함에 보내기 켜짐 + 아직 없음일 때만). 트랜잭션은 부르는 쪽."""
    if m.get("branch") not in STAFF_BRANCHES:
        return False
    question = _question(p, m)
    req = _request(st, m["branch"], question)
    cid = case_id(event_id, email)
    if not req["send"] or con.execute("SELECT 1 FROM department_requests WHERE case_id = ? LIMIT 1", [cid]).fetchone():
        return False
    ask = REQUEST_ASK + (f"\n남긴 질문: {question}" if question else "")
    at = ma.now_str()
    con.execute(
        "INSERT INTO department_requests (request_id, case_id, origin, requester, department, ask, due_date, requested_at,"
        " status, unread, created_at, updated_at) VALUES (?, ?, '맞춤 메일', ?, ?, ?, ?, ?, 'checking', 1, ?, ?)",
        [_next_id(con, "department_requests", "request_id", "Q"), cid, f"마케팅 · {current_user_name()}".rstrip(" ·"),
         req["dept"], ask, request_due(req["due"], date.fromisoformat(sent_at[:10])), sent_at, at, at])
    return True


def sync_personal_requests(con):
    """읽을 때 부서 요청을 맞춤: ① 예약 발송이 끝난 메일 (_sync_scheduled) ② 영업 고객 (sync_sales_requests).
    부르는 곳·연결 조건은 _sync_scheduled 와 같음. 만든 개수를 돌려줌."""
    made = _sync_scheduled(con)
    try:
        made += sync_sales_requests(con)
    except HTTPException:
        pass
    return made


def _untouched_sql():
    """아직 아무도 손대지 않은 요청 조건 (거둬들여도 되는 것)."""
    return ("status = 'checking' AND contacted_at IS NULL AND replied_at IS NULL"
            " AND transferred_to IS NULL AND closed_at IS NULL")


def sync_sales_requests(con):
    """영업 고객은 메일 발송을 기다리지 않고 영업 요청함에 1건 (12/2 팀 결정, 모듈 설명 참고).
    대상: 행사일 ≤ 기준일 · 참석 명단에 있음 · 갈래 SALES · 요청함 값 = 영업 + 보내기 켜짐 · 발송 제외 아님.
    대상에서 빠졌고 SALES_ASK 로 만든 요청이 아직 손대지 않은 상태면 지움. 표가 없으면 조용히 건너뜀."""
    t = today()
    try:
        existing = {r["case_id"]: dict(r) for r in con.execute(
            "SELECT case_id, ask, department, " + _untouched_sql() + " AS untouched FROM department_requests WHERE case_id LIKE ?",
            [CASE_PREFIX + "%"])}
        states = _states(con)
    except sqlite3.OperationalError:
        return 0
    csv_mails = load_mails(con)
    attended = _attended(con)
    events = {ev["event_id"]: ev for ev in _events(con)}
    wanted = {}
    for (event_id, email), m in csv_mails.items():
        ev = events.get(event_id)
        if m.get("branch") != "SALES" or not ev or ev["event_date"][:10] > t.isoformat():
            continue
        p = attended.get(event_id, {}).get(email)
        st = states.get((event_id, email)) or {}
        if p is None or st.get("excluded"):
            continue
        req = _request(st, m["branch"], _question(p, m))
        if req["send"] and req["dept"] == SALES_DEPT:
            wanted[case_id(event_id, email)] = (ev, email, m, p, req)
    now = ma.now_str()
    add = [cid for cid in wanted if cid not in existing]
    drop = [cid for cid, r in existing.items()
            if cid not in wanted and r["untouched"] and (r["ask"] or "").startswith(SALES_ASK)]
    if not add and not drop:
        return 0
    made = 0
    con.execute("BEGIN IMMEDIATE")
    try:
        for cid in add:
            ev, email, m, p, req = wanted[cid]
            record = _record_day(con, ev, t)
            at = f"{record} 09:00:00" if record else now
            question = _question(p, m)
            con.execute(
                "INSERT INTO department_requests (request_id, case_id, origin, requester, department, ask, due_date, requested_at,"
                " status, unread, created_at, updated_at) VALUES (?, ?, '맞춤 메일', ?, ?, ?, ?, ?, 'checking', 1, ?, ?)",
                [_next_id(con, "department_requests", "request_id", "Q"), cid, f"마케팅 · {current_user_name()}".rstrip(" ·"),
                 SALES_DEPT, SALES_ASK + (f"\n남긴 질문: {question}" if question else ""),
                 request_due(req["due"], date.fromisoformat(at[:10])), at, now, now])
            made += 1
        for cid in drop:
            con.execute("DELETE FROM department_requests WHERE case_id = ? AND " + _untouched_sql(), [cid])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return made


def _sync_scheduled(con):
    """예약 시각이 지나 발송 완료가 된 메일의 부서 요청을 만듦 (읽을 때 판정하는 예약 발송과 같은 방식).
    부르는 곳: GET /personal-mail(·/{id}), /department-requests, /department-replies(·/{id}), /dashboard.
    con 은 자동 커밋 연결 (ma.open_db · inquiries._open). 초안 표가 없으면 조용히 건너뜀. 만든 개수를 돌려줌."""
    now = ma.now_str()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM personal_mail_drafts WHERE sent_at IS NULL AND scheduled_at IS NOT NULL AND scheduled_at <= ?"
            " AND excluded = 0", [now])]
        existing = {r[0] for r in con.execute("SELECT case_id FROM department_requests WHERE case_id LIKE ?", [CASE_PREFIX + "%"])}
    except sqlite3.OperationalError:
        return 0
    rows = [r for r in rows if case_id(r["event_id"], r["email"]) not in existing]
    if not rows:
        return 0
    try:
        csv_mails = load_mails(con)
    except HTTPException:
        return 0
    t, attended = today(), _attended(con)
    events = {ev["event_id"]: ev for ev in _events(con)}
    made = 0
    con.execute("BEGIN IMMEDIATE")
    try:
        for r in rows:
            ev, m = events.get(r["event_id"]), csv_mails.get((r["event_id"], r["email"]))
            p = attended.get(r["event_id"], {}).get(r["email"])
            if not ev or not m or p is None or _record_day(con, ev, t):
                continue
            made += _create_request(con, r["event_id"], r["email"], m, p, r, r["scheduled_at"])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return made


def _contact_line(c):
    """현장·연락 기록 한 줄: '09.10 현장 · 메모 → 결과'."""
    day = f"{c['contact_date'][5:7]}.{c['contact_date'][8:10]}" if c["contact_date"] else ""
    text = " ".join(x for x in [day, " · ".join(v for v in [c["method"], c["memo"]] if v)] if x)
    return text + (f" → {c['result']}" if c["result"] else "")


def request_subjects(con, case_ids):
    """맞춤 메일 부서 요청의 고객 요약 {case_id: subject} (요청함·모아보기, frontend CaseSubject 모양).
    문의 원문 자리에는 보낸 맞춤 메일 (bodyLabel '보낸 맞춤 메일', body = 제목 + 본문)."""
    keys = {cid: k for cid in set(case_ids) if (k := _split_case_id(cid))}
    if not keys:
        return {}
    try:
        csv_mails = load_mails(con)
    except HTTPException:
        csv_mails = {}
    t, now = today(), ma.now_str()
    ctx, attended, states = inquiry_context(con), _attended(con), _states(con)
    out = {}
    for cid, (event_id, email) in keys.items():
        p, m, st = attended.get(event_id, {}).get(email) or {}, csv_mails.get((event_id, email)), states.get((event_id, email)) or {}
        s = person_state(m, st, now) if m else None
        found = _evidence_db(con, event_id, email, t)
        contacts = found[0] if found else []
        consent = ctx["consent"].get(email) or p.get("consent")
        subject = {
            "id": cid, "name": p.get("name") or (m or {}).get("name") or email, "title": p.get("title") or (m or {}).get("title") or "",
            "company": p.get("company") or (m or {}).get("company") or "", "email": email,
            "consent": None if consent not in ("Y", "N") else consent == "Y",
            "eventId": event_id, "eventName": ctx["events"].get(event_id),
            "preQuestion": _question(p, m or {}) or None, "surveyAnswer": ctx["survey"].get((event_id, email)) or None,
            "contactLog": [_contact_line(c) for c in contacts] or None, "channel": "맞춤 메일", "sentContacts": ["맞춤 메일"],
            "bodyLabel": "보낸 맞춤 메일", "body": f"{s['subject']}\n\n{s['body']}" if s else "—",
            "sentAt": (st.get("sent_at") or st.get("scheduled_at") or "")[:10] or None,
        }
        out[cid] = {k: v for k, v in subject.items() if v is not None}
    return out


# ---- 쓰기 ----

def _open():
    con = ma.open_db()
    _states(con)   # 표가 없으면 503
    return con


def _writable(con, event_id, now):
    """쓰기 전 확인. (행사, 받는 사람 {email: CSV 행}, 상태 행) 을 돌려줌."""
    ev, pairs, unmatched, upload, states = _context(con, event_id)
    if ev["event_date"][:10] > today().isoformat():
        raise HTTPException(409, "아직 열리지 않은 행사예요.")
    if upload is None:
        raise HTTPException(409, "참석 명단이 아직 업로드되지 않았어요. 감사 메일에서 참석 명단을 먼저 업로드해 주세요.")
    if _record_day(con, ev, today()):
        raise HTTPException(409, "기존 발송 기록으로 발송 완료된 행사라 고칠 수 없어요.")
    return ev, {email: m for email, m, _ in pairs}, states


def _person(mails, email):
    email = ma.norm_email(email)
    if email not in mails:
        raise HTTPException(404, f"이 행사의 맞춤 메일 받는 사람이 아니에요: {email}")
    return email, mails[email]


def _upsert(con, event_id, email, now, **cols):
    con.execute("INSERT OR IGNORE INTO personal_mail_drafts (event_id, email, updated_at) VALUES (?, ?, ?)", [event_id, email, now])
    if cols:
        sets = ", ".join(f"{k} = ?" for k in cols)
        con.execute(f"UPDATE personal_mail_drafts SET {sets}, updated_at = ? WHERE event_id = ? AND email = ?",
                    [*cols.values(), now, event_id, email])


def _write(event_id, fn):
    """BEGIN IMMEDIATE 안에서 fn(con, ev, mails, states, now) 실행 → 결과와 최신 상세."""
    con = _open()
    try:
        now = ma.now_str()
        con.execute("BEGIN IMMEDIATE")
        try:
            ev, mails, states = _writable(con, event_id, now)
            result = fn(con, ev, mails, states, now)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        out = _detail(con, event_id)
        if result:
            out["result"] = result
        return out
    finally:
        con.close()


def _editable(states, event_id, email, m, now, what):
    s = person_state(m, states.get((event_id, email)), now)
    if s["status"] == "sent":
        raise HTTPException(409, f"이미 발송한 메일은 {what} 수 없어요.")
    if s["status"] == "scheduled":
        raise HTTPException(409, f"발송 예정인 메일은 {what} 수 없어요. 먼저 [예약 취소]를 눌러 주세요.")
    return s


class ExcludedBody(BaseModel):
    excluded: bool


class VersionBody(BaseModel):
    version: Optional[str] = None   # 화면이 본 초안 버전 (recipient.version). 없으면 비교하지 않음


class SelectedBody(BaseModel):
    emails: list[str]
    versions: Optional[dict[str, str]] = None   # {이메일: 화면이 본 초안 버전}. 없는 사람은 비교하지 않음


class ExclusionsBody(BaseModel):
    excludedEmails: list[str]


class DraftBody(BaseModel):
    subject: str
    body: str


class RequestBody(BaseModel):
    send: bool
    dept: str
    due: Optional[str] = None   # 'YYYY-MM-DD'


class SendBody(BaseModel):
    mode: Literal["now", "scheduled"]
    scheduledAt: Optional[str] = None   # 'YYYY-MM-DD HH:MM' (scheduled 일 때 필수)
    versions: Optional[dict[str, str]] = None   # {이메일: 화면이 본 초안 버전}. 없는 사람은 비교하지 않음


@router.get("/personal-mail")
def personal_mail_list():
    con = _open()
    try:
        sync_personal_requests(con)
        return event_summaries(con)
    finally:
        con.close()


@router.get("/personal-mail/{event_id}")
def personal_mail_detail(event_id: str):
    con = _open()
    try:
        sync_personal_requests(con)
        return _detail(con, event_id)
    finally:
        con.close()


STALE_MESSAGE = "업로드로 초안이 새로 만들어졌어요. 다시 확인해 주세요."


def _is_stale(m, seen):
    """화면이 본 버전(seen)이 있고 지금 초안 버전과 다르면 True. seen 이 없으면(옛 화면·테스트) 비교하지 않음."""
    return seen is not None and seen != m.get("_version")


def _stale_error(emails):
    return HTTPException(409, detail={"code": "stale_draft", "message": STALE_MESSAGE, "emails": sorted(emails)})


def _versions(values):
    return {ma.norm_email(e): v for e, v in (values or {}).items()}


def _approve(con, event_id, email, s, now):
    """승인 기록: 승인 당시 제목·본문 hash 를 남김 (한 명 승인·선택 승인 공통)."""
    _upsert(con, event_id, email, now, approved=1, approved_hash=s["hash"], approved_by=current_user_name(), approved_at=now)


@router.post("/personal-mail/{event_id}/recipients/{email}/approve")
def personal_mail_approve(event_id: str, email: str, body: Optional[VersionBody] = None):
    def fn(con, ev, mails, states, now):
        e, m = _person(mails, email)
        if _is_stale(m, body.version if body else None):
            raise _stale_error([e])
        s = _editable(states, event_id, e, m, now, "다시 승인할")
        if s["excluded"]:
            raise HTTPException(409, "발송 제외한 사람은 승인할 수 없어요. 먼저 [다시 포함]을 눌러 주세요.")
        _approve(con, event_id, e, s, now)
        return {"approved": 1}
    return _write(event_id, fn)


@router.post("/personal-mail/{event_id}/recipients/{email}/unapprove")
def personal_mail_unapprove(event_id: str, email: str):
    """승인 취소: 한 사람 승인만 해제 (검토 대기인 사람만. 예약은 [예약 취소])."""
    def fn(con, ev, mails, states, now):
        e, m = _person(mails, email)
        s = _editable(states, event_id, e, m, now, "승인 취소할")
        if not s["approved"] and not s["approvalInvalid"]:
            raise HTTPException(409, "승인하지 않은 메일이에요.")
        _upsert(con, event_id, e, now, approved=0, approved_hash=None, approved_by=None, approved_at=None)
        return {"unapproved": 1}
    return _write(event_id, fn)


@router.post("/personal-mail/{event_id}/approve-selected")
def personal_mail_approve_selected(event_id: str, body: SelectedBody):
    """선택 승인: 고른 사람 중 검토 대기(재승인 필요 포함, 제외 아님)만 승인. 나머지는 건너뛰고 skipped 에 개수.
    화면이 본 초안과 버전이 달라진 사람은 승인하지 않고 result.stale 에 이메일 (승인할 사람이 없고 그런 사람만 있으면 409)."""
    wanted = list(dict.fromkeys(ma.norm_email(e) for e in body.emails))
    if not wanted:
        raise HTTPException(400, "승인할 메일을 골라 주세요.")

    seen = _versions(body.versions)

    def fn(con, ev, mails, states, now):
        n, stale = 0, []
        for e in wanted:
            if e not in mails:
                continue
            s = person_state(mails[e], states.get((event_id, e)), now)
            if s["excluded"] or s["status"] != "review" or s["approved"]:
                continue
            if _is_stale(mails[e], seen.get(e)):
                stale.append(e)
                continue
            _approve(con, event_id, e, s, now)
            n += 1
        if not n:
            if stale:
                raise _stale_error(stale)
            raise HTTPException(409, "승인할 메일이 없어요.")
        out = {"approved": n, "skipped": len(wanted) - n - len(stale)}
        return {**out, "stale": sorted(stale)} if stale else out
    return _write(event_id, fn)


@router.post("/personal-mail/{event_id}/unapprove-all")
def personal_mail_unapprove_all(event_id: str):
    """승인 취소 n건: 검토 대기 중 승인 완료(유효)인 사람 전체(중요 포함) 승인 해제. 발송 예정은 [예약 취소]."""
    def fn(con, ev, mails, states, now):
        n = 0
        for e, m in mails.items():
            s = person_state(m, states.get((event_id, e)), now)
            if s["excluded"] or s["status"] != "review" or not s["approved"]:
                continue
            _upsert(con, event_id, e, now, approved=0, approved_hash=None, approved_by=None, approved_at=None)
            n += 1
        if not n:
            raise HTTPException(409, "취소할 승인이 없어요.")
        return {"unapproved": n}
    return _write(event_id, fn)


@router.put("/personal-mail/{event_id}/recipients/{email}/excluded")
def personal_mail_exclude(event_id: str, email: str, body: ExcludedBody):
    """제외하면 승인도 풂. 포함으로 돌리면 다시 승인해야 함."""
    def fn(con, ev, mails, states, now):
        e, m = _person(mails, email)
        _editable(states, event_id, e, m, now, "제외를 바꿀")
        _upsert(con, event_id, e, now, excluded=int(body.excluded), approved=0, approved_hash=None, approved_by=None, approved_at=None)
        return None
    return _write(event_id, fn)


@router.put("/personal-mail/{event_id}/exclusions")
def personal_mail_exclusions(event_id: str, body: ExclusionsBody):
    """대상 편집 창 [적용]: 그 행사 제외 목록을 통째로 바꿈. 제외가 바뀐 사람만 승인이 풀림."""
    def fn(con, ev, mails, states, now):
        wanted = {ma.norm_email(e) for e in body.excludedEmails}
        unknown = sorted(wanted - set(mails))
        if unknown:
            raise HTTPException(400, f"이 행사 받는 사람에 없는 이메일이에요: {', '.join(unknown)}")
        for e, m in mails.items():
            s = person_state(m, states.get((event_id, e)), now)
            if (e in wanted) == s["excluded"]:
                continue
            if s["status"] != "review":
                raise HTTPException(409, f"발송 예정·발송 완료인 사람은 제외를 바꿀 수 없어요: {e}")
            _upsert(con, event_id, e, now, excluded=int(e in wanted), approved=0, approved_hash=None, approved_by=None, approved_at=None)
        return None
    return _write(event_id, fn)


@router.put("/personal-mail/{event_id}/recipients/{email}/draft")
def personal_mail_edit(event_id: str, email: str, body: DraftBody):
    """제목·본문 직접 편집. 승인했던 사람은 내용이 바뀌어 '재승인'이 됨 (approved_hash 불일치)."""
    def fn(con, ev, mails, states, now):
        e, m = _person(mails, email)
        _editable(states, event_id, e, m, now, "고칠")
        subject, text = body.subject.strip(), body.body.strip()
        if not subject or not text:
            raise HTTPException(400, "제목과 본문을 비워 둘 수 없어요.")
        _upsert(con, event_id, e, now, subject_edited=None if subject == m["subject"] else subject,
                body_edited=None if text == m["body"].strip() else text)
        return None
    return _write(event_id, fn)


@router.post("/personal-mail/{event_id}/recipients/{email}/restore")
def personal_mail_restore(event_id: str, email: str):
    """초안 복원: 직접 고친 값을 지우고 저장된 원본으로."""
    def fn(con, ev, mails, states, now):
        e, m = _person(mails, email)
        _editable(states, event_id, e, m, now, "복원할")
        _upsert(con, event_id, e, now, subject_edited=None, body_edited=None)
        return None
    return _write(event_id, fn)


@router.put("/personal-mail/{event_id}/recipients/{email}/request")
def personal_mail_request(event_id: str, email: str, body: RequestBody):
    """요청함 연결 값 저장. 실제 부서 요청은 그 메일이 발송될 때 만듦 (_create_request). 영업 고객(영업 + 보내기 켜짐)은
    다음에 읽을 때 바로 만들어지고, 끄거나 부서를 바꾸면 손대지 않은 요청은 거둬들임 (sync_sales_requests). due 는 회신 기한 (비우면 발송일 + 3영업일)."""
    def fn(con, ev, mails, states, now):
        e, _ = _person(mails, email)
        names = org.department_names()
        if body.dept not in names:
            raise HTTPException(400, f"부서는 {', '.join(names)} 중 하나예요.")
        if body.due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", body.due):
            raise HTTPException(400, "기한은 'YYYY-MM-DD' 형식으로 보내 주세요.")
        if body.due and body.due < today().isoformat():
            raise HTTPException(400, "회신 기한은 기준일 이후로 골라 주세요.")
        _upsert(con, event_id, e, now, request_send=int(body.send), request_dept=body.dept, request_due=body.due or None)
        return None
    return _write(event_id, fn)


def _schedule_value(value, now):
    if not value or not ma.SCHEDULE_FORMAT.fullmatch(value.strip()):
        raise HTTPException(400, "scheduledAt 은 'YYYY-MM-DD HH:MM' 형식으로 보내 주세요.")
    try:
        datetime.strptime(value.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        raise HTTPException(400, f"없는 날짜·시각이에요: {value}")
    sched = value.strip() + ":00"
    if sched <= now:
        raise HTTPException(400, f"예약 시각({value})이 지금({now[:16]})보다 과거예요.")
    return sched


@router.post("/personal-mail/{event_id}/send")
def personal_mail_send(event_id: str, body: SendBody):
    """지금 발송 / 예약 발송 (시뮬레이션). 승인이 유효하고 제외하지 않은 검토 대기 메일만. 나머지는 그대로 남음.
    화면이 본 초안과 버전이 달라진 메일은 보내지 않고 result.stale 에 이메일 (보낼 수 있는 메일이 없고 그런 메일만 있으면 409)."""
    seen = _versions(body.versions)

    def fn(con, ev, mails, states, now):
        sched = _schedule_value(body.scheduledAt, now) if body.mode == "scheduled" else None
        ready, left, invalid_email, stale = [], 0, 0, []
        for e, m in mails.items():
            s = person_state(m, states.get((event_id, e)), now)
            if s["excluded"] or s["status"] != "review":
                continue
            if not s["approved"]:
                left += 1
            elif _is_stale(mails[e], seen.get(e)):
                stale.append(e)
            elif not VALID_EMAIL.match(e):
                invalid_email += 1
            else:
                ready.append(e)
        if not ready:
            if stale:
                raise _stale_error(stale)
            raise HTTPException(400, "승인된 메일이 없어요. 메일을 승인한 뒤 다시 눌러 주세요.")
        people = {} if sched else _attended(con, event_id).get(event_id, {})
        for e in ready:
            if sched:
                _upsert(con, event_id, e, now, status="scheduled", scheduled_at=sched, sent_at=None)
            else:
                _upsert(con, event_id, e, now, status="sent", sent_at=now, scheduled_at=None)
                # 지금 발송 → 담당자 연결이면 부서 요청 (발송 전 저장값 기준)
                _create_request(con, event_id, e, mails[e], people.get(e), states.get((event_id, e)), now)
        warnings = []
        send_by = _send_by(ev)
        if sched and send_by and sched[:16] > send_by:
            warnings.append(f"예약 시각({sched[:16]})이 발송 기한({send_by[:10]})보다 늦어요.")
        if invalid_email:
            warnings.append(f"이메일 형식이 맞지 않아 {invalid_email}건은 보내지 않았어요.")
        out = {"mode": body.mode, "count": len(ready), "remaining": left + invalid_email,
               "at": sched or now, "warnings": warnings}
        return {**out, "stale": sorted(stale)} if stale else out
    return _write(event_id, fn)


@router.post("/personal-mail/{event_id}/cancel")
def personal_mail_cancel(event_id: str):
    """예약 취소: 예약 시각 전인 메일을 검토 대기(승인 유지)로 돌림."""
    def fn(con, ev, mails, states, now):
        n = 0
        for e, m in mails.items():
            if person_state(m, states.get((event_id, e)), now)["status"] == "scheduled":
                _upsert(con, event_id, e, now, status="review", scheduled_at=None)
                n += 1
        if not n:
            raise HTTPException(409, "취소할 예약 발송이 없어요.")
        return {"canceled": n}
    return _write(event_id, fn)
