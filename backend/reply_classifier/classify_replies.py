"""회신 메일 분류 + 처리 할 일 + 답장 초안.

사용법 (레포 루트에서):
  python backend/reply_classifier/classify_replies.py <회신.json 또는 .csv> [--out out/reply_results]

입력: 회신 메일 목록. 필요한 열은 sender_email, subject, body 세 개뿐이다
     (in_reply_to, reply_id가 있으면 같이 쓴다). 다른 열은 무시한다.
보조 데이터: data/processed/profiles.json, events.csv (build_profile.py가 만든 것)
     → 명단이 바뀌어도 build_profile.py만 다시 돌리면 이 코드는 그대로 동작한다.

출력: <out>.json, <out>.csv — 분류, 근거, 처리 할 일, 승인 방식, 답변 초안.
모든 답변은 '초안'이다. 승인 전에는 발송하지 않는다 (글쓰기 기준 06).

기준일: --today 가 없으면 backend.db.conn.today() (DEMO_TODAY). 영업일은 주말과 org.json holidays 를 뺀다.
--no-llm: 규칙만 쓴다 (AI 키가 있어도 부르지 않음).
"""
import argparse
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))  # backend.* (기준일·조직 기준·사용자 이름)
from rules import classify_by_rules  # noqa: E402
from llm import classify_by_llm  # noqa: E402

MIN_CONF = 0.6  # AI 확신도가 이보다 낮으면 담당자(STAFF)로 — 사전 질문 분류(pre_question/classify.py)와 같은 기준 (REQ-C03)
from backend.app.users import current_user_name  # noqa: E402
from backend.config import org  # noqa: E402
from backend.db.conn import today as base_today  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
SALES_REPLY_BUSINESS_DAYS = 3  # 인터뷰 7번: 영업일 3일 목표
APPROVAL_SINGLE = "개별 승인 (대표·임원)"  # 경영진 직함은 org.json(is_important) 기준
APPROVAL_BATCH = "일괄 승인"


def load_replies(path):
    p = Path(path)
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        return data["replies"] if isinstance(data, dict) else data
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_profiles():
    profiles = json.loads((PROCESSED / "profiles.json").read_text(encoding="utf-8"))
    return {p["email"].strip().lower(): p for p in profiles}


def load_events():
    with open(PROCESSED / "events.csv", encoding="utf-8-sig", newline="") as f:
        return {r["event_id"]: r for r in csv.DictReader(f)}


def add_business_days(d, n):
    """d 다음 날부터 n 영업일 뒤 (주말·org.json holidays 제외)."""
    holidays = set(org.load().get("deadline", {}).get("holidays", []))
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in holidays:
            n -= 1
    return d


def signature():
    """맞춤 메일과 같은 서명 (예: '이음러닝 한서윤 드림'). 이름은 backend/app/users.py."""
    name = current_user_name()
    return f"이음러닝 {name} 드림" if name else "이음러닝 드림"


def profile_summary(p):
    if not p:
        return "명단에 없는 주소"
    evs = ", ".join(f"{e['event_name']}({'참석' if e['attended'] == 'Y' else '불참'})" for e in p["events"])
    qs = "; ".join(e["pre_question"] for e in p["events"] if e.get("pre_question"))
    return (f"{p['name']} / {p['company']} / {p['title']} / 수신 동의 {p['consent']}\n"
            f"참가 행사: {evs}\n사전 질문: {qs or '없음'}")


def decide_actions(cat, p, reasons):
    """분류 → 처리 할 일. 인터뷰 기준(7~10번)과 회의 결정만 반영한다.
    문구는 화면 용어(frontend/DESIGN_RULES.md 용어표)에 맞춘다. 기한 날짜는 화면 뱃지가 접수일 기준으로 보여 준다."""
    consent = (p or {}).get("consent") == "Y"
    actions, flags = [], []
    if cat == "SALES":
        actions += ["영업에 부서 확인 요청 (근거: 참석 행사·사전 질문·설문·보낸 연락)",
                    "이 참가자 정기 발송 중단",
                    f"영업 연락은 접수 후 {SALES_REPLY_BUSINESS_DAYS}영업일 안에"]
        if any("자료·소개서" in r for r in reasons):
            actions.append("요청한 자료·소개서는 답변에 첨부해 바로 발송")
    elif cat == "MATERIAL":
        actions += ["요청 자료를 답변에 첨부해 발송"]
        flags.append("소개서 요청 시 영업 판단 참고 표시")
    elif cat == "FACT":
        actions += ["확보된 정보로 답변 초안 작성 → 검토 요청",
                    "확보된 정보에 답이 없으면 부서 확인 요청 (AI가 지어내지 않음)"]
    elif cat == "STAFF":
        actions += ["부서 확인 요청 후 답변",
                    "확인이 길어지면 중간 답변 보내기"]
    elif cat == "UNSUBSCRIBE":
        actions += ["수신 동의를 N으로 바꾸고 정기 발송에서 제외"]
    elif cat == "AUTO_REPLY":
        actions += ["답변 불필요 (다시 보내거나 연락하지 않음)"]
    elif cat == "THANKS_ONLY":
        actions += ["답변 불필요"]
    else:
        actions += ["부서 확인 요청 (분류 불가)"]

    if p is None:
        flags.append("명단에 없는 주소 — 사람 확인 필요")
    if not consent and cat in ("FACT", "MATERIAL", "STAFF", "SALES"):
        flags.append("수신 미동의: 답변에 서비스 소개·다음 행사·뉴스레터 권유 넣지 말 것")
    approval = APPROVAL_SINGLE if org.is_important((p or {}).get("title")) else APPROVAL_BATCH
    return actions, flags, approval


def draft_reply(cat, p, today):
    """사람이 고칠 출발점만 만든다. 사실·정책 내용은 쓰지 않는다."""
    name = f"{p['name']} {p['title']}님" if p else "고객님"
    sign = "\n\n" + signature()
    if cat == "SALES":
        # 고객에게 날짜를 약속하지 않는다 (내부 목표 기한은 별도로 계산·표시).
        return (f"{name}, 회신 주셔서 감사합니다.\n"
                "말씀하신 내용은 담당자가 확인해 직접 연락드리겠습니다." + sign)
    if cat == "MATERIAL":
        return f"{name}, 요청하신 자료를 첨부해 드립니다.\n[자료 첨부/링크]" + sign
    if cat == "STAFF":
        return (f"{name}, 회신 주셔서 감사합니다.\n문의하신 내용은 담당자가 확인한 뒤 "
                "따로 답변드리겠습니다." + sign)
    if cat == "FACT":
        return f"{name}, 문의 주셔서 감사합니다.\n[확보된 정보로 답변 — 정보가 없으면 담당자 확인]" + sign
    return ""


def run(in_path, out_stem, today=None, use_llm=True):
    today = today or base_today()
    profiles, _events = load_profiles(), load_events()
    results = []
    for i, r in enumerate(load_replies(in_path), 1):
        email = (r.get("sender_email") or "").strip().lower()
        p = profiles.get(email)
        subject, body = r.get("subject", ""), r.get("body", "")
        res = classify_by_rules(subject, body)
        if res["category"] == "AMBIGUOUS":
            llm = classify_by_llm(subject, body, profile_summary(p)) if use_llm else None
            if llm:
                res = llm
                if res["confidence"] < MIN_CONF and res["category"] != "STAFF":
                    res = {**res, "category": "STAFF", "needs_human": True,
                           "reasons": res["reasons"] + [f"AI 확신 낮음({res['confidence']:.2f}, {llm['category']}) → 담당자"]}
            else:
                why = "AI 안 씀 (--no-llm)" if not use_llm else "AI 키 없음"
                res = {**res, "category": "STAFF", "reasons": res["reasons"] + [f"{why} → 담당자"]}
        actions, flags, approval = decide_actions(res["category"], p, res["reasons"])
        results.append({
            "reply_id": r.get("reply_id") or f"R{i:03d}",
            "sender_email": email,
            "sender": f"{p['name']} / {p['company']} / {p['title']}" if p else "",
            "consent": (p or {}).get("consent", ""),
            "category": res["category"],
            "source": res["source"],
            "confidence": res["confidence"],
            "needs_human": res["needs_human"] or res["category"] == "STAFF",
            "reasons": res["reasons"],
            "actions": actions,
            "flags": flags,
            "approval": approval,
            "draft_reply": draft_reply(res["category"], p, today),
        })
    out = Path(out_stem)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out.with_suffix(".csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        cols = list(results[0].keys()) if results else []
        w.writerow(cols)
        for x in results:
            w.writerow([" | ".join(v) if isinstance(v, list) else v for v in x.values()])
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default=str(ROOT / "out" / "reply_results"))
    ap.add_argument("--today", default=None, help="기준일 YYYY-MM-DD (기본: backend.db.conn.today(), DEMO_TODAY)")
    ap.add_argument("--no-llm", action="store_true", help="규칙만 사용 (AI 호출 안 함)")
    a = ap.parse_args()
    today = date.fromisoformat(a.today) if a.today else base_today()
    res = run(a.input, a.out, today, use_llm=not a.no_llm)
    n_llm = sum(r["source"] == "llm" for r in res)
    print(f"{len(res)}건 분류 완료 (기준일 {today}, AI 분류 {n_llm}건) → {a.out}.json / .csv")
