"""홈 화면용 집계 API (GET /dashboard). 시작할 때 personal_mail.sync_personal_requests 로 예약 발송된(예약 시각이 지난)
맞춤 메일의 부서 요청을 만들고(요청함·모아보기와 같은 숫자가 되게), 그 밖에는 읽기만 합니다.

기준일 T = backend.db.conn.today() (DEMO_TODAY). T 이후 날짜의 기록(감사 메일 발송일·설문 응답·후속 연락·발행 글)은 없는 것으로 봅니다.
기존 계산을 그대로 가져다 씁니다:
  감사 메일   backend/app/thanks.py event_status·send_by_info (/thanks 와 같은 함수)
  맞춤 메일   backend/app/personal_mail.py event_summaries (/personal-mail 과 같은 함수)
  맞춤 콘텐츠 backend/app/personal_content.py build_personal_content(as_of=T)

"끝났다" 기준 (원본 기록과 이 시스템의 승인 기록을 둘 다 인정)
  감사 메일 (행사)   events.thanks_mail_sent='Y' 이고 thanks_mail_date <= T, 또는 승인 상태 sent
                     (참석 명단이 업로드되지 않은 행사는 초안이 있어도 작성 대기)
  맞춤 메일 (사람)   personal_mail_drafts 에서 발송(시뮬레이션)된 사람. 제외한 사람은 세지 않음
                     (참석 명단이 업로드되지 않은 행사는 작성 대기)
  맞춤 콘텐츠        이번 회차 1편(primary, 제외 사유 없음) 중 이번 회차 기간에 어느 글이든 발송 완료·발송 예정·발송 제외(content_mail_drafts)인 사람은 뺌

기한 (인터뷰 7 · REQ-A02 · REQ-B04)
  감사 메일 = 발송 기한 send_by(행사일 + 1일 12:00, /thanks 의 sendBy·sendByPassed 와 같음)
  맞춤 메일 = 행사 다음 날부터 영업일 5일째(= 일주일) 23:59 (REQ-A16, 12/2 7 → 5영업일. 목표 3영업일은 /personal-mail 화면에서만. 영업일 = 주말·org.json holidays 제외.
             mail_approvals.personal_mail_deadline · /personal-mail 의 sendBy 와 같음)
  맞춤 콘텐츠 회차 = 첫 행사일 + 7일부터 14일마다, T 이후(T 포함) 가장 가까운 회차 하나 (보낼 추천이 있을 때만)
  안 끝난 일은 기한이 지나도 남기고 '기한 지남'(danger). 기한 시각(감사 12:00 · 맞춤 23:59)이 지나면 지남

처리 대기 감사 메일 두 줄 (같은 행사를 두 줄에 같이 세지 않음)
  thanks       검토 대기 + 발송 예정
  thanksDraft  작성 대기 (참석 명단 미업로드). 0개면 줄을 내보내지 않음
  링크는 /follow-up/thank-you?event=행사ID (여러 행사면 발송 기한이 가장 이른 행사)

뉴스레터           검토 대기 + 발송 예정 수 (newsletters 표, 지난 호 제외). 0이면 complete

문의 처리 (문의 답변·모아보기·요청함 화면과 같은 규칙 함수, 읽기만)
  inquiryReplies     미확인 + 검토 대기 문의 수. 그중 접수 + 5영업일 기한 지남(backend/inquiry/rules.py deadline_of)이
                     하나라도 있으면 danger, 있으면 pending, 0이면 complete
  departmentReplies  모아보기 '반영 필요' 카드 수 (backend/app/department_replies.py _cases 의 status == reflect).
                     기한과 상관없이 pending / complete
  departmentRequests 부서(backend/config/org.json 5개)마다 한 줄: 확인중 요청 수. 그 부서에 회신 기한 지난 요청
                     (backend/inquiry/department_requests.py overdue)이 있으면 danger. 링크 /requests/collaboration?dept=부서
  일정 departmentReplyDue  확인중 요청의 회신 기한. 같은 날·같은 부서는 한 줄(count 건). 기한 지남이면 danger.
                     문의 답변 기한(3·5영업일)은 일정에 넣지 않음

tone 은 frontend/DESIGN_RULES.md 3-2장 (danger / warning / pending / complete / muted).
"""
import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from backend.app import mail_approvals as ma
from backend.app.department_replies import _cases as department_cases
from backend.app.thanks import event_status, load_context, send_by_info
from backend.app.personal_content import build_personal_content
from backend.app.personal_mail import event_summaries, sync_personal_requests
from backend.config import org
from backend.db.conn import today
from backend.inquiry import department_requests as dept_rules
from backend.inquiry import rules as inquiry_rules

router = APIRouter()

THANKS_HREF = "/follow-up/thank-you"
PM_HREF = "/follow-up/personal-mail"
# 감사 메일 기한 = thanks.send_by_info (행사일 + 1일 12:00), 맞춤 메일 기한 = mail_approvals.personal_mail_deadline (영업일 5일) — /thanks·/personal-mail 과 같은 함수
CONTENT_START_DAYS = 7   # 맞춤 콘텐츠 첫 회차 = 첫 행사일 + 7일
CONTENT_INTERVAL = 14    # 그 뒤 14일마다
EVENT_LIMIT = 3          # 행사별 후속 진행 표에 보여 줄 행사 수
INQUIRY_HREF = "/requests/replies"
DEPT_REPLIES_HREF = "/requests/department-replies"
REQUESTS_HREF = "/requests/collaboration"
STAGE = {  # mail_approvals 행사 상태 → (문구, tone)
    "draft": ("작성 대기", "warning"), "review": ("검토 대기", "pending"),
    "scheduled": ("발송 예정", "pending"), "sent": ("발송 완료", "complete"),
}
KIND_ORDER = {"thanksDeadline": 0, "personalMailDeadline": 1, "personalContentRound": 2, "departmentReplyDue": 3, "eventDay": 4}


def _d(value):
    return date.fromisoformat(value[:10]) if value else None


def _iso(d):
    return d.isoformat() if d else None


def _not_ready(key, href, reason, **extra):
    return {"key": key, "href": href, **extra, "count": None, "unit": None, "tone": "muted", "ready": False, "reason": reason}


SOURCE_LABEL = {"record": "원본 기록", "approval": "시스템 승인"}


def _thanks_status(ev, rows, upload, t, now):
    """감사 메일 행사 상태 (thanks.event_status) + 홈 표시용 문구·기한 (thanks.send_by_info)."""
    s = event_status(ev, rows, upload, t, now)
    send_by, passed = send_by_info(ev, s, now)
    status = s["status"]
    label, tone = STAGE[status]
    overdue = status != "sent" and bool(passed)
    if overdue:
        label, tone = "기한 지남", "danger"
    return {"status": status, "label": label, "tone": tone, "deadline": send_by[:10] if send_by else None, "overdue": overdue,
            "sendBy": send_by, "source": SOURCE_LABEL.get(s.get("sentSource"))}


def thanks_href(event_id=None):
    return f"{THANKS_HREF}?event={event_id}" if event_id else THANKS_HREF


def _thanks_task(key, targets):
    """감사 메일 처리 대기 줄. targets: (event_id, _thanks_status) 목록. 링크는 발송 기한이 가장 이른 행사."""
    first = min(targets, key=lambda x: (x[1]["sendBy"] or "9999", x[0]), default=None)
    overdue = any(s["overdue"] for _, s in targets)
    calm = "warning" if key == "thanksDraft" else "pending"
    return {"key": key, "href": thanks_href(first[0] if first else None), "count": len(targets), "unit": "개 행사",
            "tone": "danger" if overdue else calm if targets else "complete", "ready": True}


def _personal_mail_by_event(con, t, now):
    """끝난 행사별 맞춤 메일 요약 (backend/app/personal_mail.py event_summaries, /personal-mail 과 같은 값)."""
    return {s["eventId"]: s for s in event_summaries(con, t, now) if s["phase"] == "after"}


def pm_href(event_id=None):
    return f"{PM_HREF}?event={event_id}" if event_id else PM_HREF


def _personal_mail_status(s):
    """맞춤 메일 행사 요약 → 홈 표시. 대상 = 제외하지 않은 받는 사람, 완료 = 발송(시뮬레이션)한 사람."""
    pending = s["pendingCount"]
    deadline = (s.get("sendBy") or "")[:10] or None
    overdue = bool(s["sendByPassed"]) and s["status"] != "sent"
    if s["status"] == "draft":
        status, label, tone = "draft", "작성 대기", "warning"
    elif pending == 0:
        status, label, tone = "sent", "발송 완료" if s["finalCount"] else "대상 없음", "complete" if s["finalCount"] else "muted"
        overdue = False
    elif overdue:
        status, label, tone = "overdue", f"기한 지남 · {pending}건", "danger"
    elif s["scheduledCount"] == pending:
        status, label, tone = "scheduled", f"{pending}건 발송 예정", "pending"
    else:
        status, label, tone = "review", f"{pending}건 검토 대기", "pending"
    return {"status": status, "label": label, "tone": tone, "deadline": deadline, "overdue": overdue,
            "total": s["finalCount"], "done": s["sentCount"], "pending": pending}


def _content_round(first_event_date, t):
    """첫 행사일 + 7일부터 14일마다인 회차 중 t 이후(t 포함) 가장 가까운 날, 그 회차 시작일(직전 회차 다음 날, 첫 회차는 None)."""
    start = first_event_date + timedelta(days=CONTENT_START_DAYS)
    if t <= start:
        return start, None
    k = -(-(t - start).days // CONTENT_INTERVAL)  # 올림
    day = start + timedelta(days=CONTENT_INTERVAL * k)
    return day, day - timedelta(days=CONTENT_INTERVAL - 1)


def _content_handled(con, t, round_from, round_day):
    """이번 회차 기간(round_from~round_day)에 어느 글이든 발송 완료·발송 예정이거나 발송 제외한 사람의 이메일.
    기간은 발송 완료 = 발송일, 발송 예정 = 예약일, 발송 제외 = 마지막 저장일로 봄. 첫 회차는 시작일 제한 없음."""
    try:
        rows = con.execute("SELECT customer_email, status, excluded, scheduled_at, sent_at, updated_at FROM content_mail_drafts"
                           " WHERE status IN ('sent', 'scheduled') OR excluded = 1").fetchall()
    except sqlite3.OperationalError:  # 서버 시작 때 만드는 표라 보통은 있음
        return set()
    start, today_, end = round_from.isoformat() if round_from else "", t.isoformat(), round_day.isoformat()

    def within(value, last):
        return start <= (value or "")[:10] <= last

    return {r["customer_email"] for r in rows
            if (r["status"] == "sent" and within(r["sent_at"], today_))
            or (r["status"] == "scheduled" and within(r["scheduled_at"], end))
            or (r["excluded"] and within(r["updated_at"], today_))}


def _content_recommendations(con, t, round_from, round_day):
    """이번 회차에 보낼 추천 (사람당 1편). 이번 회차에 이미 보냈거나 예약·발송 제외한 사람은 뺌."""
    data = build_personal_content(as_of=t.isoformat())
    rows = [r for items in data["recommendations"].values() for r in items if r.get("primary") and "excludedReason" not in r]
    handled = _content_handled(con, t, round_from, round_day)
    return [r for r in rows if r["customer"]["id"] not in handled]


def requests_href(department=None):
    return f"{REQUESTS_HREF}?dept={department}" if department else REQUESTS_HREF


def _calm(count, overdue, calm="pending"):
    return "danger" if overdue else calm if count else "complete"


def _inquiry_work(con, t):
    """문의 처리 숫자 (문의 답변·모아보기·요청함과 같은 규칙). 표가 없으면 None."""
    try:
        dl = inquiry_rules.deadline_rules()
        open_rows = con.execute("SELECT received_at, status FROM inquiries WHERE status IN ('answer_pending', 'review')").fetchall()
        requests = con.execute("SELECT * FROM department_requests ORDER BY requested_at, request_id").fetchall()
        _, cases = department_cases(con)
    except sqlite3.OperationalError:
        return None
    replies_overdue = any(inquiry_rules.deadline_of(date.fromisoformat(r["received_at"][:10]), t, r["status"], dl) == "overdue"
                          for r in open_rows)
    checking = [r for r in requests if r["status"] == "checking"]
    return {"inquiries": len(open_rows), "inquiriesOverdue": replies_overdue,
            "reflect": sum(1 for c in cases if c["status"] == "reflect"), "checking": checking}


def _newsletter_task(con):
    """검토 대기 + 발송 예정 뉴스레터 수 (지난 호 제외, backend/app/newsletters.py)."""
    href = "/broadcast/newsletter"
    try:
        count = con.execute("SELECT COUNT(*) FROM newsletters WHERE historical = 0"
                            " AND status IN ('review', 'scheduled')").fetchone()[0]
    except sqlite3.OperationalError:
        return _not_ready("newsletter", href, "뉴스레터 표를 읽지 못했습니다.")
    return {"key": "newsletter", "href": href, "count": count, "unit": "건",
            "tone": "pending" if count else "complete", "ready": True}


def _inquiry_tasks(work):
    """문의 처리 줄 3종 (문의 답변 1 · 부서 회신 반영 필요 1 · 부서별 요청함 부서마다)."""
    names = org.department_names()
    if work is None:
        reason = "문의 표를 읽지 못했습니다."
        return [_not_ready("inquiryReplies", INQUIRY_HREF, reason), _not_ready("departmentReplies", DEPT_REPLIES_HREF, reason),
                *[_not_ready("departmentRequests", requests_href(n), reason, team=n) for n in names]]
    tasks = [
        {"key": "inquiryReplies", "href": INQUIRY_HREF, "count": work["inquiries"], "unit": "건",
         "tone": _calm(work["inquiries"], work["inquiriesOverdue"]), "ready": True},
        {"key": "departmentReplies", "href": DEPT_REPLIES_HREF, "count": work["reflect"], "unit": "건",
         "tone": _calm(work["reflect"], False), "ready": True},
    ]
    for name in names:
        rows = [r for r in work["checking"] if r["department"] == name]
        tasks.append({"key": "departmentRequests", "team": name, "href": requests_href(name), "count": len(rows), "unit": "건",
                      "tone": _calm(len(rows), any(r["overdue"] for r in rows)), "ready": True})
    return tasks


def _reply_due_schedules(work):
    """확인중 요청의 회신 기한. 같은 날·같은 부서는 한 줄 + 건수."""
    groups = {}
    for r in (work or {}).get("checking", []):
        groups.setdefault((r["due_date"], r["department"]), []).append(r)
    return [{"date": due, "kind": "departmentReplyDue", "title": "부서 회신 기한", "department": dept, "label": dept,
             "count": len(rows), "tone": "danger" if rows[0]["overdue"] else "pending", "overdue": rows[0]["overdue"],
             "href": requests_href(dept)} for (due, dept), rows in groups.items()]


def _sort_key(item, t):
    """① 기한 지난 행사(최근 행사 먼저) → ② 남은 기한이 가까운 순 → ③ 최근 행사 먼저."""
    deadlines = [_d(x["deadline"]) for x in (item["thanks"], item["personalMail"]) if x["status"] != "sent" and x.get("deadline")]
    neg_date = -_d(item["eventDate"]).toordinal()
    if any(x["overdue"] for x in (item["thanks"], item["personalMail"])):
        return (0, neg_date, 0)
    return (1, min(deadlines).toordinal() if deadlines else 10**9, neg_date)


@router.get("/dashboard")
def dashboard():
    t = today()
    now = ma.now_str()
    con = ma.open_db()
    try:
        sync_personal_requests(con)   # 예약 발송된 맞춤 메일의 부서 요청 (요청함·모아보기와 같은 숫자)
        events = {r["event_id"]: dict(r) for r in con.execute(
            "SELECT event_id, event_name, event_date, attended_count, thanks_mail_date, thanks_mail_sent FROM events"
            " WHERE event_date IS NOT NULL ORDER BY event_date, event_id")}
        ended = [e for e in events.values() if _d(e["event_date"]) <= t]
        upcoming = [e for e in events.values() if _d(e["event_date"]) > t]
        _, thanks_rows, uploads = load_context(con)
        survey_counts = {r["event_id"]: r["n"] for r in con.execute(
            "SELECT event_id, COUNT(*) AS n FROM surveys WHERE response_date <= ? GROUP BY event_id", [t.isoformat()])}

        thanks = {e["event_id"]: _thanks_status(e, thanks_rows.get(e["event_id"], []), uploads.get(e["event_id"]), t, now)
                  for e in ended}
        try:
            pm_summaries = _personal_mail_by_event(con, t, now)
            pm_error = None
        except HTTPException as e:
            pm_summaries, pm_error = None, e.detail
        personal = {e["event_id"]: _personal_mail_status(pm_summaries[e["event_id"]])
                    for e in ended if pm_summaries and e["event_id"] in pm_summaries}

        first_day = _d(next(iter(events.values()))["event_date"]) if events else None
        round_day, round_from = _content_round(first_day, t) if first_day else (None, None)
        content = _content_recommendations(con, t, round_from, round_day) if first_day else []
        newsletter = _newsletter_task(con)
        work = _inquiry_work(con, t)
        if work:  # 기한 지남은 확인중 요청마다 같은 함수로 (요청함 overdue 와 같음)
            work["checking"] = [{"department": r["department"], "due_date": r["due_date"], "overdue": dept_rules.overdue(r, t)}
                                for r in work["checking"]]
    finally:
        con.close()

    # ---- 처리 대기 카드 ----
    tasks = [_thanks_task("thanks", [(eid, s) for eid, s in thanks.items() if s["status"] in ("review", "scheduled")])]
    drafts = [(eid, s) for eid, s in thanks.items() if s["status"] == "draft"]
    if drafts:
        tasks.append(_thanks_task("thanksDraft", drafts))
    if pm_error:
        tasks.append(_not_ready("personalMail", PM_HREF, pm_error))
    else:
        pending = sum(s["pending"] for s in personal.values())
        targets = [(eid, p) for eid, p in personal.items() if p["pending"] > 0]
        first = min(targets, key=lambda x: (x[1]["deadline"] or "9999", x[0]))[0] if targets else None
        tasks.append({"key": "personalMail", "href": pm_href(first), "count": pending, "unit": "건",
                      "tone": "danger" if any(s["overdue"] for s in personal.values()) else "pending" if pending else "complete", "ready": True,
                      "done": sum(s["done"] for s in personal.values()), "total": sum(s["total"] for s in personal.values())})
    tasks.append({"key": "personalContent", "href": "/broadcast/personal-content", "count": len(content), "unit": "건",
                  "tone": "pending" if content else "complete", "ready": True})
    tasks.append(newsletter)
    tasks += _inquiry_tasks(work)

    # ---- 행사별 후속 진행 ----
    empty_pm = {"status": "sent", "label": "대상 없음", "tone": "muted", "deadline": None, "overdue": False, "total": 0, "done": 0, "pending": 0}
    items = []
    for e in ended:
        eid = e["event_id"]
        pm = personal.get(eid, empty_pm) if not pm_error else {**empty_pm, "status": "unknown", "label": "확인 불가"}
        if thanks[eid]["status"] == "sent" and pm["status"] in ("sent", "unknown"):
            continue
        responses = survey_counts.get(eid, 0)
        attended = e["attended_count"] or 0
        items.append({"eventId": eid, "eventName": e["event_name"], "eventDate": e["event_date"], "attendedCount": attended,
                      "thanks": {k: v for k, v in thanks[eid].items() if v is not None},
                      "survey": {"responses": responses, "attended": attended, "label": f"{responses} / {attended}명"},
                      "personalMail": pm})
    items.sort(key=lambda x: _sort_key(x, t))

    # ---- 다가오는 일정 ----
    schedules = []
    for e in ended:
        eid, s = e["event_id"], thanks[e["event_id"]]
        if s["status"] != "sent":
            schedules.append({"date": s["deadline"], "kind": "thanksDeadline", "title": "감사 메일 발송 기한", "eventId": eid,
                              "eventName": e["event_name"], "label": s["label"], "tone": s["tone"], "overdue": s["overdue"], "href": thanks_href(eid)})
        p = personal.get(eid)
        if p and p["pending"] > 0:
            schedules.append({"date": p["deadline"], "kind": "personalMailDeadline", "title": "맞춤 메일 발송 기한", "eventId": eid,
                              "eventName": e["event_name"], "label": p["label"], "tone": p["tone"], "overdue": p["overdue"], "href": pm_href(eid)})
    if content and round_day:
        schedules.append({"date": _iso(round_day), "kind": "personalContentRound", "title": "맞춤 콘텐츠 발송 회차",
                          "label": f"추천 {len(content)}건", "tone": "pending", "overdue": False, "href": "/broadcast/personal-content"})
    schedules += _reply_due_schedules(work)
    for e in upcoming:
        schedules.append({"date": e["event_date"], "kind": "eventDay", "title": "행사 개최", "eventId": e["event_id"],
                          "eventName": e["event_name"], "label": "개최 예정", "tone": "muted", "overdue": False, "href": "/data/events"})
    schedules.sort(key=lambda x: (x["date"], KIND_ORDER[x["kind"]], x.get("eventId") or "", x.get("department") or ""))

    return {"today": t.isoformat(), "tasks": tasks,
            "events": {"total": len(items), "items": items[:EVENT_LIMIT]}, "schedules": schedules}
