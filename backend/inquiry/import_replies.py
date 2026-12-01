"""고객 회신 → 문의 표 들여오기 (inquiries + inquiry_messages).

사용법 (레포 루트에서, reset_demo 뒤 한 번):
  python -m backend.inquiry.import_replies [--results out/reply_results.json] [--replies data/test/test_replies.json] [--dry-run]

- 분류 결과는 out/reply_results.json 만 읽는다 (backend/reply_classifier/classify_replies.py 결과). AI 를 다시 부르지 않는다.
- 회신 원본(event_id·in_reply_to·제목·본문)은 data/test/test_replies.json. 원본 파일은 바꾸지 않는다.
- 같은 회신은 두 번 안 들어간다 (inquiries.source_reply_id). 몇 번 돌려도 된다.
- 받은 날짜: 회신 원본에 received_at("YYYY-MM-DD HH:MM")이 있으면 그 값을 쓴다 (기준일 뒤이거나 답하는 메일이
  나가기 전이면 건너뜀). 없으면 기준일(today()) 이전, 그 회신이 답하는 메일이 나간 뒤로 정한다: 미확인 건은
  기한 지남·답변 늦음·기한 전이 골고루 나오게 돌려 가며 배정한다 (회신 ID 로 정해서 다시 돌려도 같은 값).
- 답하는 메일이 기준일까지 안 나갔으면(예: 기준일 뒤 행사) 건너뛴다. 기준일을 바꿔 다시 돌리면 그때 들어간다.
- 쓰는 DB: backend.db.conn.connect() (DB_PATH). 설정: backend/inquiry/import_config.json
"""
import argparse
import json
import re
import sys
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.app import mail_approvals as ma
from backend.app import personal_mail as pm
from backend.db.conn import ROOT, connect, today as base_today
from backend.db.event_data import ensure_schema
from backend.inquiry import rules

CONFIG_PATH = Path(__file__).with_name("import_config.json")
DEFAULT_RESULTS = ROOT / "out" / "reply_results.json"
DEFAULT_REPLIES = ROOT / "data" / "test" / "test_replies.json"

MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
RE_KO_DATE = re.compile(r"(\d{1,2})월 (\d{1,2})일")
RE_EN_DATE = re.compile(r"\b(" + "|".join(MONTHS_EN) + r")[a-z]* (\d{1,2})\b")


def _seed(text):
    return zlib.crc32(text.encode("utf-8"))


def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def load_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["replies"] if isinstance(data, dict) and "replies" in data else data


# ---------------------------------------------------------------------------
# 회신이 답하는 메일이 나간 날
# ---------------------------------------------------------------------------

def thanks_sent_day(ev, t):
    """감사 메일 발송일: 원본 기록(events.thanks_mail_date, 기준일 이하) 또는 시스템 승인 기록."""
    if ev["thanks_mail_sent"] == "Y" and ev["thanks_mail_date"]:
        day = date.fromisoformat(ev["thanks_mail_date"][:10])
        if day <= t:
            return day
    return None


def custom_sent_day(con, ev, email, t):
    """맞춤 메일 발송일: 화면에서 보낸 기록(personal_mail_drafts) → 기존 발송 기록 행사(event_mail_settings.personal_mail_record_sent)."""
    row = con.execute("SELECT status, sent_at, scheduled_at FROM personal_mail_drafts WHERE event_id = ? AND email = ?",
                      [ev["event_id"], email]).fetchone()
    if row and row["status"] in ("sent", "scheduled"):
        when = row["sent_at"] or row["scheduled_at"]
        if when and date.fromisoformat(when[:10]) <= t:
            return date.fromisoformat(when[:10])
    if ev["event_id"] in pm.record_sent_events(con):
        day = ma.personal_mail_deadline(ev["event_date"])
        if day and day <= t:
            return day
    return None


def newsletter_sent_day(cfg, ev, t):
    """뉴스레터 가정 발송일 중 행사 뒤·기준일 이하 가장 최근 날."""
    event_day = date.fromisoformat(ev["event_date"][:10])
    days = [date.fromisoformat(d) for d in cfg["newsletter_sent_dates"]]
    days = [d for d in days if event_day < d <= t]
    return max(days) if days else None


# ---------------------------------------------------------------------------
# 받은 날짜 배치
# ---------------------------------------------------------------------------

BUCKETS = ["overdue", "late", None]  # 기한 지남 → 답변 늦음 → 기한 전 순서로 돌려 배정


def candidate_days(start, t, window_days, dl):
    """start(메일 다음 날)~기준일 영업일 중 최근 window 영업일 안. {bucket: [date]}"""
    earliest = t
    for _ in range(window_days):
        earliest -= timedelta(days=1)
        while not rules.is_business_day(earliest, dl["holidays"]):
            earliest -= timedelta(days=1)
    day, out = max(start, earliest), {b: [] for b in BUCKETS}
    while day <= t:
        if rules.is_business_day(day, dl["holidays"]):
            out[rules.deadline_of(day, t, rules=dl)].append(day)
        day += timedelta(days=1)
    return out


def fixed_received(reply, mail_day, t, dl):
    """회신 원본의 received_at → (받은 시각 문자열, 기한 칸, 건너뛰는 이유). 값이 없으면 (None, None, None).
    기준일 뒤이거나 답하는 메일이 나간 날 이전이면 이유를 돌려준다."""
    value = (reply.get("received_at") or "").strip()
    if not value:
        return None, None, None
    try:
        day = date.fromisoformat(value[:10])
        datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return None, None, f"received_at 형식이 틀림: {value} (YYYY-MM-DD HH:MM)"
    if day > t:
        return None, None, f"받은 날짜({day})가 기준일({t}) 뒤"
    if day <= mail_day:
        return None, None, f"받은 날짜({day})가 답하는 메일 발송일({mail_day}) 이전"
    return value, rules.deadline_of(day, t, rules=dl), None


def pick_received(reply_id, mail_day, t, cfg, dl, target):
    """target 칸(없으면 다음 칸)에서 회신 ID 로 정한 날짜 + 시각. (datetime 문자열, 실제 칸)"""
    cands = candidate_days(mail_day + timedelta(days=1), t, cfg["window_business_days"], dl)
    order = BUCKETS[BUCKETS.index(target):] + BUCKETS[:BUCKETS.index(target)] if target in BUCKETS else BUCKETS
    seed = _seed(reply_id)
    for bucket in order:
        days = cands[bucket]
        if days:
            day = days[seed % len(days)]
            minutes = 9 * 60 + (seed // 7) % (9 * 60)  # 09:00~17:59
            return f"{day.isoformat()} {minutes // 60:02d}:{minutes % 60:02d}", bucket
    return None, None


# ---------------------------------------------------------------------------
# 본문 날짜 맞추기 (자동 회신 복귀 날짜)
# ---------------------------------------------------------------------------

def shift_body_dates(body, received_day, cfg, dl):
    """'11월 28일까지 휴가', 'until Dec 3' 같은 날짜를 받은 날 + N 영업일로 (같은 표기 유지)."""
    back = rules.add_business_days(received_day, cfg["auto_reply_return_business_days"], dl["holidays"])
    body = RE_KO_DATE.sub(f"{back.month}월 {back.day}일", body)
    return RE_EN_DATE.sub(f"{MONTHS_EN[back.month - 1]} {back.day}", body)


# ---------------------------------------------------------------------------
# 들여오기
# ---------------------------------------------------------------------------

def plain_subject(subject):
    return re.sub(r"^(\[자동회신\]\s*)?(Automatic reply:\s*)?(RE:\s*)?", "", subject or "", flags=re.I).strip()


def reply_subject(subject):
    s = plain_subject(subject)
    return f"RE: {s}" if s else ""


def build_messages(con, cfg, reply, ev, email, channel, received, mail_days, custom_rows):
    """이전에 나간 메일(받은 시각 전) + 받은 문의. 시간순."""
    hours, msgs = cfg["mail_hour"], []
    thanks_day = mail_days.get("감사 메일")
    if thanks_day:
        row = con.execute("SELECT subject, body FROM mail_drafts WHERE draft_id = ?",
                          [f"thanks:{ev['event_id']}:{email}"]).fetchone()
        if row or channel == "감사 메일":
            msgs.append(("thanks_mail", row["subject"] if row else plain_subject(reply["subject"]),
                         row["body"] if row else "이음러닝이 보낸 감사 메일이에요.",
                         f"{thanks_day.isoformat()} {hours['thanks_mail']}"))
    custom_day = mail_days.get("맞춤 메일")
    if custom_day:
        row = custom_rows.get((ev["event_id"], email))
        if row or channel == "맞춤 메일":
            msgs.append(("custom_mail", row["subject"] if row else plain_subject(reply["subject"]),
                         row["body"] if row else "이음러닝이 보낸 맞춤 메일이에요.",
                         f"{custom_day.isoformat()} {hours['custom_mail']}"))
    news_day = mail_days.get("뉴스레터")
    if news_day and channel == "뉴스레터":
        msgs.append(("newsletter", cfg["newsletter_subject"], cfg["newsletter_body"],
                     f"{news_day.isoformat()} {hours['newsletter']}"))
    msgs = [m for m in msgs if m[3] < received]
    msgs.sort(key=lambda m: m[3])
    return [{"direction": "out", "kind": k, "subject": s, "body": b, "sent_at": at} for k, s, b, at in msgs]


def checks_of(result, category):
    out = []
    if category not in rules.NO_REPLY_CATEGORIES and result.get("approval"):
        out.append(result["approval"])
    if result.get("needs_human"):
        out.append("담당자 확인 필요")
    return out + list(result.get("flags") or [])


def run(results_path=DEFAULT_RESULTS, replies_path=DEFAULT_REPLIES, dry_run=False, log=print):
    cfg, dl, t = load_config(), rules.deadline_rules(), base_today()
    results = {r["reply_id"]: r for r in load_json(results_path)}
    replies = sorted(load_json(replies_path), key=lambda r: r["reply_id"])
    con = connect()
    ensure_schema(con)
    try:
        custom_rows = pm.load_mails(con)
    except Exception:  # 맞춤 메일 초안을 못 읽으면 본문 대신 한 줄 안내
        custom_rows = {}
    con.isolation_level = None
    con.execute("BEGIN IMMEDIATE")
    added, skipped, rotation = [], [], 0
    try:
        done = {r[0] for r in con.execute("SELECT source_reply_id FROM inquiries WHERE source_reply_id IS NOT NULL")}
        now = ma.now_str()
        for reply in replies:
            rid = reply["reply_id"]
            if rid in done:
                skipped.append((rid, "이미 들여옴"))
                continue
            result = results.get(rid)
            if not result:
                skipped.append((rid, "분류 결과 없음 (classify_replies.py 를 먼저 실행)"))
                continue
            email = (reply.get("sender_email") or "").strip().lower()
            cust = con.execute("SELECT name, company, title FROM customers WHERE email = ?", [email]).fetchone()
            if not cust:
                skipped.append((rid, f"customers 에 없는 주소 {email}"))
                continue
            ev = con.execute("SELECT * FROM events WHERE event_id = ?", [reply.get("event_id")]).fetchone()
            if not ev:
                skipped.append((rid, f"없는 행사 {reply.get('event_id')}"))
                continue
            channel = rules.CHANNEL_OF.get(reply.get("in_reply_to"), "기타")
            mail_days = {"감사 메일": thanks_sent_day(ev, t), "맞춤 메일": custom_sent_day(con, ev, email, t),
                         "뉴스레터": newsletter_sent_day(cfg, ev, t)}
            mail_day = mail_days.get(channel)
            if channel != "기타" and not mail_day:
                skipped.append((rid, f"{ev['event_id']} {channel}이 기준일({t})까지 안 나감 (기준일 이후 행사)"))
                continue
            mail_day = mail_day or date.fromisoformat(ev["event_date"][:10])

            category = rules.CATEGORY_NAME.get(result["category"], "담당자 확인")
            status = "no_reply" if category in rules.NO_REPLY_CATEGORIES else "answer_pending"
            target = BUCKETS[rotation % len(BUCKETS)] if status == "answer_pending" else BUCKETS[_seed(rid) % len(BUCKETS)]
            received, bucket, why = fixed_received(reply, mail_day, t, dl)
            if why:
                skipped.append((rid, why))
                continue
            if not received:   # 날짜가 정해져 있지 않으면 돌려 가며 배정
                received, bucket = pick_received(rid, mail_day, t, cfg, dl, target)
                if not received:
                    skipped.append((rid, f"메일 발송({mail_day}) 뒤·기준일 전 날짜가 없음"))
                    continue
                if status == "answer_pending":
                    rotation += 1
            received_day = date.fromisoformat(received[:10])
            body = reply.get("body") or ""
            if category == "자동 회신":
                body = shift_body_dates(body, received_day, cfg, dl)

            con.execute(
                """INSERT INTO inquiries (inquiry_id, source_reply_id, email, name, company, title, event_id, channel,
                       subject, body, received_at, category, classified_by, confidence, ai_reasons, ai_todo, ai_checks,
                       recommended_department, draft_subject, draft_body, draft_attachments, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?)""",
                [rid, rid, email, cust["name"], cust["company"], cust["title"], ev["event_id"], channel,
                 reply.get("subject") or "", body, received, category, result.get("source") or "rule",
                 result.get("confidence"), json.dumps(result.get("reasons") or [], ensure_ascii=False),
                 json.dumps(result.get("actions") or [], ensure_ascii=False),
                 json.dumps(checks_of(result, category), ensure_ascii=False),
                 rules.recommend_department(category, body), reply_subject(reply.get("subject")),
                 result.get("draft_reply") or "", status, now, now])
            msgs = build_messages(con, cfg, reply, ev, email, channel, received, mail_days, custom_rows)
            msgs.append({"direction": "in", "kind": "inquiry", "subject": reply.get("subject") or "", "body": body,
                         "sent_at": received})
            for m in msgs:
                con.execute("INSERT INTO inquiry_messages (inquiry_id, direction, kind, subject, body, sent_at, attachments, created_at)"
                            " VALUES (?, ?, ?, ?, ?, ?, '[]', ?)",
                            [rid, m["direction"], m["kind"], m["subject"], m["body"], m["sent_at"], now])
            added.append((rid, ev["event_id"], channel, mail_day, received, category, status, bucket, result.get("source")))
        con.execute("ROLLBACK" if dry_run else "COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()

    label = {"overdue": "기한 지남", "late": "답변 늦음", None: "기한 전"}
    log(f"기준일 {t} · 기한 {dl['late']}/{dl['overdue']}영업일{' · 시험 실행(저장 안 함)' if dry_run else ''}")
    for rid, evid, channel, mail_day, received, category, status, bucket, source in added:
        badge = label[bucket] if status == "answer_pending" else "-"
        log(f"  + {rid} {evid} {channel:5} 메일 {mail_day.isoformat()[5:]} → 받음 {received[5:]}  "
            f"{category:6} {'미확인' if status == 'answer_pending' else '답변 불필요'}  {badge}  ({source})")
    for rid, why in skipped:
        log(f"  - {rid} 건너뜀: {why}")
    pending = [a for a in added if a[6] == "answer_pending"]
    log(f"추가 {len(added)}건 (미확인 {len(pending)} · 답변 불필요 {len(added) - len(pending)}), 건너뜀 {len(skipped)}건")
    if pending:
        log("미확인 기한: " + ", ".join(f"{label[b]} {sum(a[7] == b for a in pending)}" for b in BUCKETS))
    return added, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description="고객 회신 분류 결과를 문의 표로 들여옵니다.")
    ap.add_argument("--results", default=str(DEFAULT_RESULTS), help="분류 결과 JSON (기본 out/reply_results.json)")
    ap.add_argument("--replies", default=str(DEFAULT_REPLIES), help="회신 원본 JSON (기본 data/test/test_replies.json)")
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 보기")
    a = ap.parse_args(argv)
    for p in (a.results, a.replies):
        if not Path(p).exists():
            sys.exit(f"파일이 없습니다: {p}")
    run(a.results, a.replies, a.dry_run)


if __name__ == "__main__":
    main()
