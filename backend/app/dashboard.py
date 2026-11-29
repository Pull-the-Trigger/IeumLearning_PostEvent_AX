"""홈 화면용 집계 API (GET /dashboard). 읽기만 하고 DB에 쓰지 않습니다.

기준일 T = backend.db.conn.today() (DEMO_TODAY). T 이후 날짜의 기록(감사 메일 발송일·설문 응답·후속 연락·발행 글)은 없는 것으로 봅니다.
기존 계산을 그대로 가져다 씁니다:
  감사 메일   backend/app/thanks.py event_status·send_by_info (/thanks 와 같은 함수)
  맞춤 메일   backend/app/personal_mail.py build_personal_mail (/personal-mail 과 같음)
  맞춤 콘텐츠 backend/app/personal_content.py build_personal_content(as_of=T)

"끝났다" 기준 (원본 기록과 이 시스템의 승인 기록을 둘 다 인정)
  감사 메일 (행사)   events.thanks_mail_sent='Y' 이고 thanks_mail_date <= T, 또는 승인 상태 sent
                     (참석 명단이 업로드되지 않은 행사는 초안이 있어도 작성 대기)
  맞춤 메일 (사람)   그 행사의 후속 연락 기록(interactions)이 행사일~T 사이에 있음, 또는 mail_approvals 'custom:행사:이메일' 이 sent
  맞춤 콘텐츠        이번 회차 1편(primary, 제외 사유 없음) 중 이번 회차 시작일 이후 'content:' 승인이 sent 인 사람은 뺌

기한 (인터뷰 7 · REQ-A02 · REQ-B04)
  감사 메일 = 발송 기한 send_by(행사일 + 1일 12:00, /thanks 의 sendBy·sendByPassed 와 같음), 맞춤 메일 = 행사일 + 7일
  ※ REQ-A16 은 맞춤 메일 기한을 '다음 날부터 영업일 3일'로 적고 있음 (시작점 확인 필요 항목). 홈은 +7일 기준
  맞춤 콘텐츠 회차 = 첫 행사일 + 7일부터 14일마다, T 이후(T 포함) 가장 가까운 회차 하나 (보낼 추천이 있을 때만)
  안 끝난 일은 기한이 지나도 남기고 '기한 지남'(danger). 맞춤 메일은 기한 당일은 지남이 아님, 감사 메일은 기한 시각(12:00)이 지나면 지남

처리 대기 감사 메일 두 줄 (같은 행사를 두 줄에 같이 세지 않음)
  thanks       검토 대기 + 발송 예정
  thanksDraft  작성 대기 (참석 명단 미업로드). 0개면 줄을 내보내지 않음
  링크는 /follow-up/thank-you?event=행사ID (여러 행사면 발송 기한이 가장 이른 행사)

tone 은 frontend/DESIGN_RULES.md 3-2장 (danger / warning / pending / complete / muted).
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from backend.app import mail_approvals as ma
from backend.app.thanks import PERSONAL_MAIL_DAYS, event_status, load_context, send_by_info
from backend.app.personal_content import build_personal_content
from backend.app.personal_mail import build_personal_mail
from backend.db.conn import body_hash, today

router = APIRouter()

THANKS_HREF = "/follow-up/thank-you"
# 감사 메일 기한 = thanks.send_by_info (행사일 + 1일 12:00), 맞춤 메일 기한 = 행사일 + PERSONAL_MAIL_DAYS(7일) — backend/app/thanks.py 에 두고 /thanks 와 같이 씀
CONTENT_START_DAYS = 7   # 맞춤 콘텐츠 첫 회차 = 첫 행사일 + 7일
CONTENT_INTERVAL = 14    # 그 뒤 14일마다
EVENT_LIMIT = 3          # 행사별 후속 진행 표에 보여 줄 행사 수
DEPARTMENTS = ["영업팀", "콘텐츠팀", "개발팀"]
STAGE = {  # mail_approvals 행사 상태 → (문구, tone)
    "draft": ("작성 대기", "warning"), "review": ("검토 대기", "pending"),
    "scheduled": ("발송 예정", "pending"), "sent": ("발송 완료", "complete"),
}
KIND_ORDER = {"thanksDeadline": 0, "personalMailDeadline": 1, "personalContentRound": 2, "eventDay": 3}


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


def _personal_mail_by_event(con, t, now, events):
    """끝난 행사의 맞춤 메일 받는 사람별 완료 여부 → 행사별 {total, done, scheduled, pending}."""
    data = build_personal_mail()
    contacted = {}
    for r in con.execute("SELECT event_id, email, contact_date FROM interactions WHERE email IS NOT NULL"):
        contacted.setdefault((r["event_id"], r["email"]), []).append(r["contact_date"])
    approvals = {r["draft_id"]: dict(r) for r in con.execute(
        "SELECT draft_id, status AS a_status, body_hash AS a_body_hash, scheduled_at, sent_at FROM mail_approvals WHERE draft_id LIKE 'custom:%'")}
    out = {}
    for d in data["drafts"].values():
        ev = events.get(d["eventId"])
        if not ev or _d(ev["event_date"]) > t:
            continue
        c = out.setdefault(d["eventId"], {"total": 0, "done": 0, "scheduled": 0})
        c["total"] += 1
        email = d["customerId"]
        if any(ev["event_date"] <= (day or "") <= t.isoformat() for day in contacted.get((d["eventId"], email), [])):
            c["done"] += 1
            continue
        a = approvals.get(f"custom:{d['eventId']}:{email}")
        if a:
            st, _ = ma.row_state({**a, "body_hash": body_hash(d["subject"], d["body"])}, now)
            if st == "sent":
                c["done"] += 1
                continue
            if st == "scheduled":
                c["scheduled"] += 1
    for c in out.values():
        c["pending"] = c["total"] - c["done"]
    return out


def _personal_mail_status(ev, counts, t):
    deadline = _d(ev["event_date"]) + timedelta(days=PERSONAL_MAIL_DAYS)
    pending = counts["pending"]
    overdue = pending > 0 and deadline < t
    if pending == 0:
        status, label, tone = "sent", "발송 완료", "complete"
    elif overdue:
        status, label, tone = "overdue", f"기한 지남 · {pending}건", "danger"
    elif counts["scheduled"] == pending:
        status, label, tone = "scheduled", f"{pending}건 발송 예정", "pending"
    else:
        status, label, tone = "review", f"{pending}건 검토 대기", "pending"
    return {"status": status, "label": label, "tone": tone, "deadline": _iso(deadline), "overdue": overdue,
            "total": counts["total"], "done": counts["done"], "pending": pending}


def _content_round(first_event_date, t):
    """첫 행사일 + 7일부터 14일마다인 회차 중 t 이후(t 포함) 가장 가까운 날, 그 회차 시작일(직전 회차 다음 날)."""
    start = first_event_date + timedelta(days=CONTENT_START_DAYS)
    if t <= start:
        return start, None
    k = -(-(t - start).days // CONTENT_INTERVAL)  # 올림
    day = start + timedelta(days=CONTENT_INTERVAL * k)
    return day, day - timedelta(days=CONTENT_INTERVAL - 1)


def _content_recommendations(con, t, round_from, now):
    """이번 회차에 보낼 추천 (사람당 1편). 이번 회차에 이미 보낸 사람은 뺌."""
    data = build_personal_content(as_of=t.isoformat())
    rows = [r for items in data["recommendations"].values() for r in items if r.get("primary") and "excludedReason" not in r]
    sent_people = set()
    if round_from:
        for r in con.execute("SELECT draft_id, status AS a_status, body_hash AS a_body_hash, scheduled_at, sent_at"
                             " FROM mail_approvals WHERE draft_id LIKE 'content:%'"):
            row = dict(r)
            st, _ = ma.row_state({**row, "body_hash": row["a_body_hash"]}, now)  # 승인 상태만 봄 (예약 시각이 지났으면 sent)
            when = (r["sent_at"] or r["scheduled_at"] or "")[:10]
            if st == "sent" and when >= round_from.isoformat():
                sent_people.add(r["draft_id"].rsplit(":", 1)[-1])
    return [r for r in rows if r["customer"]["id"] not in sent_people]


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
            pm_counts = _personal_mail_by_event(con, t, now, events)
            pm_error = None
        except HTTPException as e:
            pm_counts, pm_error = None, e.detail
        personal = {e["event_id"]: _personal_mail_status(e, pm_counts[e["event_id"]], t)
                    for e in ended if pm_counts and e["event_id"] in pm_counts}

        first_day = _d(next(iter(events.values()))["event_date"]) if events else None
        round_day, round_from = _content_round(first_day, t) if first_day else (None, None)
        content = _content_recommendations(con, t, round_from, now) if first_day else []
    finally:
        con.close()

    # ---- 처리 대기 카드 ----
    tasks = [_thanks_task("thanks", [(eid, s) for eid, s in thanks.items() if s["status"] in ("review", "scheduled")])]
    drafts = [(eid, s) for eid, s in thanks.items() if s["status"] == "draft"]
    if drafts:
        tasks.append(_thanks_task("thanksDraft", drafts))
    if pm_error:
        tasks.append(_not_ready("personalMail", "/follow-up/personal-mail", pm_error))
    else:
        pending = sum(s["pending"] for s in personal.values())
        tasks.append({"key": "personalMail", "href": "/follow-up/personal-mail", "count": pending, "unit": "건",
                      "tone": "danger" if any(s["overdue"] for s in personal.values()) else "pending" if pending else "complete", "ready": True,
                      "done": sum(s["done"] for s in personal.values()), "total": sum(s["total"] for s in personal.values())})
    tasks.append({"key": "personalContent", "href": "/broadcast/personal-content", "count": len(content), "unit": "건",
                  "tone": "pending" if content else "complete", "ready": True})
    tasks.append(_not_ready("newsletter", "/broadcast/newsletter", "뉴스레터 발송 기록이 DB에 없습니다."))
    tasks.append(_not_ready("inquiryReplies", "/requests/replies", "문의 데이터가 DB에 없습니다."))
    tasks.append(_not_ready("departmentReplies", "/requests/department-replies", "부서 회신 데이터가 DB에 없습니다."))
    tasks += [_not_ready("departmentRequests", "/requests/collaboration", "부서 요청 데이터가 DB에 없습니다.", team=team) for team in DEPARTMENTS]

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
                              "eventName": e["event_name"], "label": p["label"], "tone": p["tone"], "overdue": p["overdue"], "href": "/follow-up/personal-mail"})
    if content and round_day:
        schedules.append({"date": _iso(round_day), "kind": "personalContentRound", "title": "맞춤 콘텐츠 발송 회차",
                          "label": f"추천 {len(content)}건", "tone": "pending", "overdue": False, "href": "/broadcast/personal-content"})
    for e in upcoming:
        schedules.append({"date": e["event_date"], "kind": "eventDay", "title": "행사 개최", "eventId": e["event_id"],
                          "eventName": e["event_name"], "label": "개최 예정", "tone": "muted", "overdue": False, "href": "/data/events"})
    schedules.sort(key=lambda x: (x["date"], KIND_ORDER[x["kind"]], x.get("eventId") or ""))

    return {"today": t.isoformat(), "tasks": tasks,
            "events": {"total": len(items), "items": items[:EVENT_LIMIT]}, "schedules": schedules}
