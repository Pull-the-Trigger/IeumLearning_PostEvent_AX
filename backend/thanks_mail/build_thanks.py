"""행사별 참석자 감사 메일 초안.

  python backend/thanks_mail/build_thanks.py

입력: data/processed/ 의 profiles.json, events.csv, surveys.csv (backend/data/build_profile.py 결과)
설정: backend/thanks_mail/config.json (발송 기한, 제외 행사, 행사별 링크)
문안: backend/thanks_mail/template.txt (제목·본문·설문 문단 두 가지), signature.txt (서명)
출력: out/thanks_mails.csv (본부장 검토용 초안, status=draft)

- 대상: 각 행사의 참석자(attended=Y) 전원, 수신 동의와 상관없이. 제외 행사(E07 등)는 뺀다.
- 한 사람이 여러 행사에 참석했으면 행사마다 한 통.
- 같은 행사 설문에 이메일을 적고 행사 당일 응답한 사람(현장 QR)은 설문 요청 대신 응답 감사 문단을 넣는다.
  (이 CLI 의 CSV 는 검토용. DB 초안은 db_draft_rows() 가 DB 에 들어온 응답(기준일까지, 현장·메일 링크 상관없음)으로 정함)

- 본문의 {자료 문단} 자리에는 발표 자료 공유 여부에 따라 세 문단 중 하나가 들어간다
  (자료 공유 / 자료 미공유 강사 요청 / 자료 미공유 기타). 이 CLI 는 모든 행사를 '공유'로 만든다.

DB 초안은 행사별 문안(thanks_settings) + 자료·설문 설정(event_mail_settings)으로 같은 함수가 만든다
(backend/app/thanks.py, backend/db/load.py):
  default_text() / default_mail_settings() 기본값, validate_text() / validate_mail_settings() 검사,
  render_with_settings() 한 통 만들기. 자료 문단 세 가지·현장 응답자 감사 문단·서명은 고정 (fixed_parts()).
"""
import argparse
import csv
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "out" / "thanks_mails.csv"
CONFIG_PATH = HERE / "config.json"
TEMPLATE_PATH = HERE / "template.txt"
SIGNATURE_PATH = HERE / "signature.txt"

COLUMNS = ["event_id", "event_name", "email", "name", "company", "title", "consent",
           "mail_type", "survey_included", "sender", "send_by", "status", "subject", "body"]

SURVEY_SLOT = "{설문 문단}"
SLIDES_SLOT = "{자료 문단}"
SIGNATURE_SLOT = "{서명}"
GREETING = "{이름} {직함}님"
BLOCK_ASK, BLOCK_THANKS = "설문 요청", "설문 응답 감사"   # template.txt 아래쪽의 두 설문 문단
BLOCK_SHARED = "자료 공유"                                  # 자료 문단 세 가지
BLOCK_UNSHARED = {"instructor": "자료 미공유 강사 요청", "other": "자료 미공유 기타"}
UNSHARED_REASONS = list(BLOCK_UNSHARED)                     # event_mail_settings.unshared_reason 값
BLOCK_NAMES = [BLOCK_ASK, BLOCK_THANKS, BLOCK_SHARED, *BLOCK_UNSHARED.values()]
BLOCK = re.compile(r"\{(" + "|".join(BLOCK_NAMES) + r")\}\n(.*?)\n\{\1 끝\}", re.S)

# 06 글쓰기 기준 검사
BANNED = ["혁신적", "획기적", "압도적", "지금 바로", "놓치지 마세요", "마지막 기회"]
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
MULTI_BANG = re.compile(r"[!！][^!！]*[!！]")   # 한 통에 느낌표 2개 이상
LEFTOVER = re.compile(r"\{[^{}]*\}")

# 화면에서 문안을 고칠 때 칸별로 쓸 수 있는 자리 표시 (template.txt 와 같은 모양)
# {발표 자료 링크}는 고정 '자료 공유' 문단에만 (자료 미공유 행사 메일에 링크가 들어가지 않게)
# {설문 링크}는 설문 요청 문단에서만 (현장 응답자 메일에는 설문 링크가 들어가지 않게)
PLACEHOLDERS = {
    "subject_template": ["{이름}", "{직함}", "{행사명}", "{M월 D일}"],
    "body_template": ["{이름}", "{직함}", "{행사명}", "{M월 D일}", SLIDES_SLOT, SURVEY_SLOT],
    "survey_ask_block": ["{이름}", "{직함}", "{행사명}", "{M월 D일}", "{설문 링크}"],
}
FIELD_LABELS = {"subject_template": "제목", "body_template": "본문", "survey_ask_block": "설문 요청 문단",
                "slides_url": "발표 자료 링크", "survey_url": "설문 링크"}
TEXT_FIELDS = ["subject_template", "body_template", "survey_ask_block"]   # thanks_settings (문안)
URL_RE = re.compile(r"https?://[^\s@]+")


def norm_email(s):
    return (s or "").strip().lower()


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_template(path=TEMPLATE_PATH, signature_path=SIGNATURE_PATH):
    """template.txt → {subject, body, ask, thanks, shared, unshared: {instructor, other}, signature}.

    body 는 {서명} 자리 앞까지 (서명은 render 가 끝에 붙임). 형식이 틀리면 ValueError.
    """
    text = Path(path).read_text(encoding="utf-8").strip("\n")
    first, _, rest = text.partition("\n")
    if not first.startswith("제목:"):
        raise ValueError(f"[오류] {path} 첫 줄은 '제목: ...' 이어야 합니다.")
    blocks = {m.group(1): m.group(2).strip("\n") for m in BLOCK.finditer(rest)}
    for name in BLOCK_NAMES:
        if name not in blocks:
            raise ValueError(f"[오류] {path}에 {{{name}}} ... {{{name} 끝}} 문단이 없습니다.")
    body, slot, after = BLOCK.sub("", rest).partition(SIGNATURE_SLOT)
    if not slot or after.strip():
        raise ValueError(f"[오류] {path} 본문은 {SIGNATURE_SLOT} 로 끝나야 합니다 (서명 뒤에는 자료·설문 문단만).")
    signature = Path(signature_path).read_text(encoding="utf-8").strip("\n")
    return {"subject": first[len("제목:"):].strip(), "body": body.strip("\n"),
            "ask": blocks[BLOCK_ASK], "thanks": blocks[BLOCK_THANKS], "shared": blocks[BLOCK_SHARED],
            "unshared": {k: blocks[v] for k, v in BLOCK_UNSHARED.items()}, "signature": signature}


def slides_block(t, slides_shared, unshared_reason):
    """{자료 문단} 자리에 들어갈 문단 (t = load_template() 결과)."""
    if slides_shared:
        return t["shared"]
    if unshared_reason not in t["unshared"]:
        raise ValueError(f"자료 미공유 사유는 {UNSHARED_REASONS} 중 하나여야 합니다: {unshared_reason!r}")
    return t["unshared"][unshared_reason]


def render(subject_t, body_t, blocks, *, name, title, event_name, event_date, slides, survey, include_survey,
           signature, slides_text):
    """한 통 만들기. body_t 는 서명 앞까지, blocks 는 {설문 요청, 설문 응답 감사} 문단,
    slides_text 는 {자료 문단} 자리에 넣을 문단 (slides_block())."""
    d = date.fromisoformat(event_date)
    has_title = bool((title or "").strip())
    greeting = f"{name} {title}님" if has_title else "담당자님"
    body = body_t.strip("\n") + "\n\n" + signature
    body = body.replace(GREETING, greeting)
    body = body.replace(SLIDES_SLOT, slides_text)
    body = body.replace(SURVEY_SLOT, blocks[BLOCK_ASK if include_survey else BLOCK_THANKS])

    values = {"{행사명}": event_name, "{M월 D일}": f"{d.month}월 {d.day}일",
              "{발표 자료 링크}": slides, "{설문 링크}": survey,
              "{이름}": name or "", "{직함}": title.strip() if has_title else ""}
    subject = subject_t
    for k, v in values.items():
        body = body.replace(k, v)
        subject = subject.replace(k, v)
    body = re.sub(r"\n{3,}", "\n\n", body).strip() + "\n"
    return subject, body


def read_config(path=CONFIG_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fixed_parts():
    """화면에서 고칠 수 없는 부분: 자료 문단 세 가지, 현장 응답자 감사 문단, 서명."""
    t = load_template()
    return {"shared": t["shared"], "unshared": t["unshared"], "thanks": t["thanks"], "signature": t["signature"]}


def default_text():
    """template.txt 기본 문안 (thanks_settings 한 줄의 문안 칸과 같은 모양)."""
    t = load_template()
    return {"subject_template": t["subject"], "body_template": t["body"], "survey_ask_block": t["ask"]}


def default_mail_settings(event_id):
    """config.json 기본 자료·설문 설정 (event_mail_settings 한 줄과 같은 모양). 기본은 자료 공유."""
    links = read_config().get("links", {}).get(event_id, {})
    return {"survey_url": links.get("survey", ""), "slides_url": links.get("slides", ""),
            "slides_shared": "Y", "unshared_reason": None}


def validate_text(s):
    """화면에서 보낸 문안(제목·본문·설문 요청 문단) 검사. 문제 문구 목록 (비면 통과)."""
    errors = []
    for field in TEXT_FIELDS:
        if not (s.get(field) or "").strip():
            errors.append(f"{FIELD_LABELS[field]} 칸이 비어 있습니다.")
    for field, allowed in PLACEHOLDERS.items():
        unknown = sorted({m for m in LEFTOVER.findall(s.get(field) or "") if m not in allowed})
        if unknown:
            errors.append(f"{FIELD_LABELS[field]}에 쓸 수 없는 자리 표시: {', '.join(unknown)} "
                          f"(쓸 수 있는 것: {' '.join(allowed)})")
    for slot in (SLIDES_SLOT, SURVEY_SLOT):
        n = (s.get("body_template") or "").count(slot)
        if n != 1:
            errors.append(f"본문에 {slot} 자리가 한 번 있어야 합니다 (지금 {n}번).")
    return errors


def _url_error(field, url):
    if url and not URL_RE.fullmatch(url):
        return f"{FIELD_LABELS[field]}는 http:// 또는 https:// 로 시작하고 공백·'@'가 없어야 합니다: {url}"
    return None


def validate_mail_settings(m):
    """자료·설문 설정 검사 (event_mail_settings 모양). 문제 문구 목록 (비면 통과)."""
    errors = []
    if not (m.get("survey_url") or "").strip():
        errors.append("설문 링크 칸이 비어 있습니다.")
    if m.get("slides_shared") not in ("Y", "N"):
        errors.append("발표 자료 공유 여부는 Y 또는 N 입니다.")
    elif m["slides_shared"] == "Y":
        if not (m.get("slides_url") or "").strip():
            errors.append("발표 자료를 공유하면 발표 자료 링크가 있어야 합니다.")
        if m.get("unshared_reason"):
            errors.append("발표 자료를 공유하면 미공유 사유를 비워 주세요.")
    elif m.get("unshared_reason") not in UNSHARED_REASONS:
        errors.append(f"발표 자료를 공유하지 않으면 미공유 사유({' / '.join(UNSHARED_REASONS)})가 있어야 합니다.")
    for field in ("slides_url", "survey_url"):
        e = _url_error(field, (m.get(field) or "").strip())
        if e:
            errors.append(e)
    return errors


def render_with_settings(s, *, name, title, event_name, event_date, include_survey):
    """문안(thanks_settings 또는 default_text) + 자료·설문 설정(event_mail_settings 또는 default_mail_settings)을
    합친 dict 로 한 통 만들기. 자료 문단·현장 응답 감사 문단·서명은 고정."""
    t = load_template()
    shared = s["slides_shared"] == "Y"
    blocks = {BLOCK_ASK: s["survey_ask_block"].strip("\n"), BLOCK_THANKS: t["thanks"]}
    return render(s["subject_template"].strip(), s["body_template"], blocks, name=name, title=title,
                  event_name=event_name, event_date=event_date, slides=(s["slides_url"] or "").strip() if shared else "",
                  survey=s["survey_url"].strip(), include_survey=include_survey, signature=t["signature"],
                  slides_text=slides_block(t, shared, s.get("unshared_reason")))


def _db_row(con, sql, args):
    """표가 아직 없으면(load.py 전) 없는 것으로 봄."""
    import sqlite3
    try:
        row = con.execute(sql, args).fetchone()
    except sqlite3.OperationalError:
        return None
    return dict(row) if row else None


def saved_text(con, event_id):
    """thanks_settings 의 그 행사 줄 (없으면 None)."""
    return _db_row(con, "SELECT * FROM thanks_settings WHERE event_id = ?", [event_id])


def saved_mail_settings(con, event_id):
    """event_mail_settings 의 그 행사 줄 (없으면 None)."""
    return _db_row(con, "SELECT * FROM event_mail_settings WHERE event_id = ?", [event_id])


def merged_settings(con, event_id):
    """render_with_settings 에 넘길 dict: 문안(thanks_settings 또는 template.txt) + 자료·설문(event_mail_settings 또는 config.json)."""
    text = saved_text(con, event_id) or default_text()
    mail = saved_mail_settings(con, event_id) or default_mail_settings(event_id)
    out = {f: text[f] for f in TEXT_FIELDS}
    out.update({k: mail[k] for k in ("survey_url", "slides_url", "slides_shared", "unshared_reason")})
    return out


def db_draft_rows(con, event_id, t, created_at):
    """DB 기준 그 행사 감사 메일 초안 행 목록 (mail_drafts 열 모양).

    받는 사람 = participation 참석(Y, 테스트 아님) 전원, 이름·회사·직함·동의는 customers (CSV 초안과 같은 값).
    설문 응답 = surveys 에 그 행사·이메일 응답이 있고 응답일 <= t 이면 설문 요청 대신 응답 감사 문단.
    제목·본문 = merged_settings + render_with_settings, 보내는 사람·발송 기한 = config.json.
    """
    from datetime import timedelta as _td
    cfg = read_config()
    if event_id in set(cfg.get("exclude_events", [])):
        return []
    ev = con.execute("SELECT event_name, event_date FROM events WHERE event_id = ?", [event_id]).fetchone()
    if ev is None or not ev["event_date"]:
        return []
    responded = {r[0] for r in con.execute(
        "SELECT DISTINCT email FROM surveys WHERE event_id = ? AND email IS NOT NULL AND response_date <= ?",
        [event_id, t.isoformat()])}
    people = con.execute(
        "SELECT p.email, c.name, c.company, c.title, c.consent FROM participation p"
        " JOIN customers c ON c.email = p.email"
        " WHERE p.event_id = ? AND p.attended = 'Y' AND p.is_test = 0 ORDER BY p.email", [event_id]).fetchall()
    settings = merged_settings(con, event_id)
    days_after, by_time = int(cfg.get("send_by_days_after", 1)), cfg.get("send_by_time", "12:00")
    send_by = f"{(date.fromisoformat(ev['event_date']) + _td(days=days_after)).isoformat()} {by_time}"
    sender = (cfg.get("sender") or "").strip()
    from backend.db.conn import body_hash
    rows = []
    for p in people:
        include = p["email"] not in responded
        subject, body = render_with_settings(settings, name=p["name"], title=p["title"], event_name=ev["event_name"],
                                             event_date=ev["event_date"], include_survey=include)
        extra = {"survey_included": "Y" if include else "N", "consent": p["consent"]}
        rows.append({"draft_id": f"thanks:{event_id}:{p['email']}", "mail_type": "thanks", "event_id": event_id,
                     "email": p["email"], "name": p["name"], "company": p["company"], "title": p["title"],
                     "sender": sender, "subject": subject, "body": body, "send_by": send_by,
                     "body_hash": body_hash(subject, body), "extra": json.dumps(extra, ensure_ascii=False),
                     "created_at": created_at})
    return rows


def lint(text):
    warns = [f"금지 표현 '{w}'" for w in BANNED if w in text]
    if MULTI_BANG.search(text):
        warns.append("느낌표 2개 이상")
    if EMOJI.search(text):
        warns.append("이모지")
    for m in LEFTOVER.findall(text):
        warns.append(f"치환 안 된 자리 {m}")
    return warns


def main():
    ap = argparse.ArgumentParser(description="감사 메일 초안 만들기")
    ap.add_argument("--config", default=CONFIG_PATH)
    ap.add_argument("--template", default=TEMPLATE_PATH)
    ap.add_argument("--signature", default=SIGNATURE_PATH)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    # send_by = 발송 기한 (예약 발송은 하지 않음). 기한 안 = 보낸 시각 < send_by
    days_after = int(cfg.get("send_by_days_after", 1))
    by_time = cfg.get("send_by_time", "12:00")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", by_time):
        sys.exit(f"[오류] config.json send_by_time 형식은 HH:MM 입니다: {by_time!r}")
    sender = (cfg.get("sender") or "").strip()
    if not sender:
        sys.exit("[오류] config.json 에 sender(보내는 사람)가 없습니다.")
    exclude = set(cfg.get("exclude_events", []))
    links = cfg.get("links", {})
    for eid, l in links.items():
        for k, url in l.items():
            if "@" in url:
                sys.exit(f"[오류] {eid} {k} 링크에 '@'가 있습니다. 링크에 이메일 등 개인정보를 넣지 마세요: {url}")

    try:
        t = load_template(args.template, args.signature)
    except ValueError as e:
        sys.exit(str(e))
    subject_t, body_t, blocks = t["subject"], t["body"], {BLOCK_ASK: t["ask"], BLOCK_THANKS: t["thanks"]}

    events = {r["event_id"]: r for r in read_csv(PROCESSED / "events.csv")}
    profiles = json.loads((PROCESSED / "profiles.json").read_text(encoding="utf-8"))

    # 현장 QR 응답: 같은 행사 설문에 이메일을 적고 행사 당일 응답
    onsite = set()
    for s in read_csv(PROCESSED / "surveys.csv"):
        ev, em = events.get(s["event_id"]), norm_email(s.get("email"))
        if ev and em and s.get("response_date") == ev["event_date"]:
            onsite.add((s["event_id"], em))

    targets = []
    for p in profiles:
        for e in p.get("events", []):
            if e.get("attended") == "Y" and e["event_id"] not in exclude:
                targets.append((p, e["event_id"]))

    missing = sorted({eid for _, eid in targets if eid not in events or eid not in links
                      or not links[eid].get("slides") or not links[eid].get("survey")})
    if missing:
        sys.exit(f"[오류] events.csv 또는 config.json links에 없는 행사: {', '.join(missing)}")

    rows, warnings = [], []
    for p, eid in targets:
        ev, email = events[eid], norm_email(p["email"])
        include = (eid, email) not in onsite
        subject, body = render(subject_t, body_t, blocks, name=p["name"], title=p.get("title"),
                               event_name=ev["event_name"], event_date=ev["event_date"],
                               slides=links[eid]["slides"], survey=links[eid]["survey"],
                               include_survey=include, signature=t["signature"],
                               slides_text=t["shared"])
        send_by = f"{(date.fromisoformat(ev['event_date']) + timedelta(days=days_after)).isoformat()} {by_time}"
        rows.append({"event_id": eid, "event_name": ev["event_name"], "email": email,
                     "name": p["name"], "company": p.get("company") or "", "title": p.get("title") or "",
                     "consent": p.get("consent") or "", "mail_type": "thanks",
                     "survey_included": "Y" if include else "N", "sender": sender, "send_by": send_by,
                     "status": "draft", "subject": subject, "body": body})
        for w in lint(subject + "\n" + body):
            warnings.append(f"{eid}/{email}: {w}")
    rows.sort(key=lambda r: (r["event_id"], r["email"]))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)

    print(f"저장: {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    print("행사    통수  설문 뺌")   # 한글은 두 칸 폭이라 머리글은 직접 맞춤
    total = skipped = 0
    for eid in sorted({r["event_id"] for r in rows}):
        n = sum(r["event_id"] == eid for r in rows)
        k = sum(r["event_id"] == eid and r["survey_included"] == "N" for r in rows)
        total, skipped = total + n, skipped + k
        print(f"{eid:<4}{n:>8}{k:>8}")
    print(f"합계{total:>8}{skipped:>8}")
    print(f"글쓰기 기준 경고: {len(warnings)}건")
    for w in warnings:
        print(f"  [경고] {w}")


if __name__ == "__main__":
    main()
