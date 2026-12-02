"""개인 맞춤 콘텐츠 화면용 조회 API (GET /personal-content).

발행 글(contents 표)마다 '이 글을 누구에게 보내면 좋을지'를 실제 기록으로 고른다.
화면의 추천 유형 R01~R06(팀원 설계)과 표시할 근거 칸은 그대로 쓰고, 판단은 여기서 한다 (요구사항 U04).

유형별 기준 (11/28 팀 논의)
  R01 질문 연계형  사전 질문이 이 글과 같은 주제 (질문 → question_map.json의 연결 글 → 그 글의 주제)   → 마케팅 발송
  R04 교류 이력형  후속 연락 기록이 있고, 그 사람의 질문·관심 주제가 이 글 주제                       → 마케팅 발송
  R02 관심 주제형  설문 Q5 '듣고 싶은 주제'가 이 글 주제                                              → 마케팅 발송
  R03 도입 검토형  설문 Q6 도입 검토 '예'·'검토 중' + 글 주제가 도입 우선순위·전환 로드맵
                   → 12/2 팀 결정: 수신 동의자면 다른 유형처럼 보낸다 (인터뷰에 영업 고객 정기 발송 중단 요구 없음)
  R05 직무 연계형  직함으로 본 직무 = 글의 대상 독자. 이것만으로는 보내지 않고(B05 '짐작 금지'),
                   한 사람이 여러 글에 걸릴 때 어느 글을 줄지 고르는 데만 쓴다
  R06 행사 연계형  행사에 신청했지만 오지 않은 사람에게, 행사 '이후' 발행된 그 행사 후기 글
공통: 수신 동의자만 (B01) / 맞춤 메일에서 이미 보낸 글은 빼기 / 2주에 1편(B04)은 화면에서 보낼 때 막음
     / 영업 고객이라는 이유로는 빼지 않음 (12/2 팀 결정 — 11/30의 '맞춤 메일 영업 고객 제외'·R03 영업 전달을 없앰.
       인터뷰에 영업 고객의 정기 콘텐츠를 멈추라는 요구가 없고, 맞춤 콘텐츠는 수신 동의자 대상 기능)
     → 여러 글에 걸린 사람은 이번 회차 1편을 추천 표시 (11/30 순서 변경):
       유형(R02 설문 관심사 > R04 교류 > R01 사전 질문 > R06) → 자사 글 먼저 → 대상 독자가 직무와 맞는 글 → 최근 발행 글
       설문에서 직접 고른 관심사가 선정 이유로 가장 분명하고, 사전 질문은 맞춤 메일에서 이미 답했으므로 그다음.

글별 문장 (11/30): backend/personal_content/content_notes.json
  메일 제목·장면 한 줄·핵심을 글마다 둔다. 있으면 화면이 그 문장으로 메일을 쓰고(B), 없으면 담백한 기본 문안(A).
  외부 글(external)은 믿을 곳 목록(sources.json)에 있는 곳의 실제 공개 글이며, 출처를 함께 내려 준다.
"""
import json
import re
import sqlite3

from fastapi import APIRouter

from backend.app.audience import role_of  # 직함 사전 (뉴스레터와 같은 기준)
from backend.custom_mail import store
from backend.db import live_inputs
from backend.db.conn import ROOT, connect

router = APIRouter()

HANDOFF_REASON = "영업 담당 전달 — 도입 검토 고객은 영업 담당이 연락하므로 상담 때 함께 보낼 글로 넘김"
SALES_REASON = "영업 담당 전달 — 맞춤 메일에서 영업으로 넘어간 고객이라 정기 발송을 멈춤 (영업 상담 때 함께 보낼 글)"
NOTES_PATH = ROOT / "backend" / "personal_content" / "content_notes.json"
SIGNATURE_PATH = ROOT / "backend" / "thanks_mail" / "signature.txt"  # 감사·맞춤 메일과 같은 서명 블록 (12/2 세 메일 말투 통일)
ADOPTION_TOPICS = {"AI 도입 우선순위", "AI 전환 로드맵"}
ADOPTION_LABEL = {"Y": "예", "REVIEW": "검토 중", "N": "아니오"}
YES_NO_LABEL = {"Y": "예", "N": "아니오"}
AUDIENCE_ROLE = {"경영진": "경영진", "HR 담당자": "HR", "교육 담당자": "교육", "DX 담당자": "DX·AX",
                 "IT 담당자": "IT", "개발팀장": "개발", "현업 팀장": "현업"}


def _words(text):
    return {w.lower() for w in re.findall(r"[0-9A-Za-z가-힣]+", text or "") if len(w) >= 2}


def review_event(title, published_date, events):
    """행사 후기 글 제목 → 그 후기가 다룬 행사 ID (없으면 None). 행사 표(행사명·유형·개최일)의 단어와 제목을 비교.
      · 행사명·유형 단어 중 제목에 들어 있는 단어가 2개 이상이거나, 행사 유형 전체가 제목에 있으면 후보 ('특강' 하나만 겹치면 아님)
      · 제목에 'N월'이 있으면 개최 월이 다른 행사는 뺌
      · 겹치는 단어가 가장 많은 행사. 동률이면 발행일 이전에 열린 가장 가까운 행사, 없으면 연결하지 않음
    events: {event_id: 행 (event_name, event_type, event_date)}"""
    low = (title or "").lower()
    month = re.search(r"(\d{1,2})월", title or "")
    scored = []
    for eid, e in events.items():
        day = e.get("event_date") or ""
        if not day or (month and int(day[5:7]) != int(month.group(1))):
            continue
        hits = sum(w in low for w in _words(f"{e.get('event_name')} {e.get('event_type')}"))
        kind = (e.get("event_type") or "").strip().lower()
        if hits >= 2 or (kind and kind in low):
            scored.append((hits, day, eid))
    if not scored:
        return None
    top = max(hit for hit, _, _ in scored)
    tied = sorted((day, eid) for hit, day, eid in scored if hit == top)
    if len(tied) == 1:
        return tied[0][1]
    before = [t for t in tied if t[0] <= (published_date or "")]
    return before[-1][1] if before else None


def _inputs():
    """DB 에서 (발행 글, 행사, 통합 프로필, 맞춤 메일 초안). 초안 표가 아직 없으면 빈 목록."""
    con = connect()
    try:
        try:
            mails = store.load_rows(con)
        except sqlite3.OperationalError:
            mails = []
        return live_inputs.rows(con, "contents"), live_inputs.rows(con, "events"), live_inputs.profiles(con), mails
    finally:
        con.close()


def load_notes():
    """글별 메일 문장(content_id → note). 외부 글은 글 정보도 같이 들어 있다."""
    if not NOTES_PATH.exists():
        return {}
    return {n["content_id"]: n for n in json.loads(NOTES_PATH.read_text(encoding="utf-8")).get("notes", [])}


def note_for_screen(n):
    keys = ("subject", "scene", "key_point", "closing", "status", "source", "source_type", "written_by", "basis", "flags")
    return {k: n.get(k) for k in keys if n.get(k)}


def _until(profile, as_of):
    """as_of(YYYY-MM-DD) 이후 날짜의 참가·설문·후속 연락 기록을 뺀 프로필 사본."""
    p = dict(profile)
    p["events"] = [e for e in p.get("events", []) if (e.get("event_date") or "9999") <= as_of]
    p["surveys"] = [s for s in p.get("surveys", []) if (s.get("response_date") or "9999") <= as_of]
    p["interactions"] = [i for i in p.get("interactions", []) if (i.get("contact_date") or "9999") <= as_of]
    return p


def build_personal_content(as_of=None):
    """as_of(YYYY-MM-DD, 선택): 그 날 이후의 글(contents 표)·참가·설문·후속 연락·맞춤 메일 기록을 빼고 계산 (홈 /dashboard 용).
    None 이면 전체 기록 (/personal-content 응답, 기존과 같음). 외부 글(content_notes.json)은 as_of 와 상관없이 붙인다."""
    notes = load_notes()
    contents, event_rows, profiles, mails = _inputs()
    if as_of:
        contents = [a for a in contents if (a.get("published_date") or "9999") <= as_of]
    # 외부 글: content_notes.json 의 external 항목을 과제 글과 같은 모양으로 붙인다 (주제·대상 독자로 똑같이 추천)
    for n in notes.values():
        if n.get("external") and n.get("title") and n.get("topic"):
            contents.append({"content_id": n["content_id"], "published_date": n.get("published_date", ""), "channel": n.get("channel", "외부 글"),
                             "title": n["title"], "topic": n["topic"], "audience": n.get("audience", ""), "url": n.get("url", "")})
    arts = {a["content_id"]: a for a in contents}
    events = {e["event_id"]: e for e in event_rows}
    rules = json.loads((ROOT / "backend" / "pre_question" / "question_map.json").read_text(encoding="utf-8"))["rules"]
    if as_of:
        profiles = [_until(p, as_of) for p in profiles]
    sent = {}  # 맞춤 메일에서 이미 보낸 글: email → {content_id}
    for m in mails:
        if as_of and (m.get("send_by") or "9999")[:10] > as_of:
            continue
        if m.get("article"):
            sent.setdefault(m["email"].strip().lower(), set()).add(m["article"].split(" ")[0])

    def question_rule(q):
        return next((r for r in rules if r["match"] in q and r.get("article") in arts), None)

    def ev(eid, *keys):
        e = events.get(eid, {})
        names = {"name": ("관련 행사", e.get("event_name")), "date": ("개최일", e.get("event_date")), "type": ("행사 유형", e.get("event_type"))}
        return [{"label": names[k][0], "value": names[k][1] or "확인 필요"} for k in keys]

    people = []
    for p in profiles:
        if not p.get("email") or not p.get("events"):
            continue
        attended = [e for e in p["events"] if e["attended"] == "Y"]
        last = sorted(p["events"], key=lambda e: e["event_date"])[-1]
        questions = []
        for e in attended:
            if e.get("pre_question"):
                rule = question_rule(e["pre_question"])
                questions.append((e["event_id"], e["pre_question"], arts[rule["article"]]["topic"] if rule else None, rule.get("label", "") if rule else ""))
        surveys = p.get("surveys", [])
        customer = {
            "id": p["email"], "name": p["name"], "company": p["company"], "title": p.get("title") or "", "email": p["email"],
            "attended": bool(attended), "consent": p["consent"] if p["consent"] in ("Y", "N") else "UNKNOWN",
            "attendanceCount": len(attended), "surveyResponded": bool(surveys),
        }
        if questions:
            customer["preQuestion"] = questions[-1][1]
        if p.get("interactions"):
            customer["interactionMemo"] = p["interactions"][-1].get("memo")
        if surveys:
            s0 = surveys[-1]
            ans = {"q4": s0.get("q4_helpful_content"), "q5": s0.get("q5_wanted_topic"),
                   "q6": ADOPTION_LABEL.get(s0.get("q6_adoption")), "q7": YES_NO_LABEL.get(s0.get("q7_contact_wish"))}
            customer["surveyAnswers"] = {k: v for k, v in ans.items() if v}
        people.append({"p": p, "customer": customer, "questions": questions, "last": last, "role": role_of(p.get("title"))})

    publications, candidates = [], []
    for a in contents:
        pub = {"id": a["content_id"], "publishedAt": a["published_date"], "channel": a["channel"], "title": a["title"],
               "topic": a["topic"], "audience": a["audience"], "link": a["url"]}
        n = notes.get(a["content_id"])
        if n:
            pub["note"] = note_for_screen(n)
            pub["external"] = bool(n.get("external"))
        publications.append(pub)
        topic = a["topic"]
        review_eid = review_event(a["title"], a["published_date"], events) if topic == "행사 후기" else None
        review_after_event = bool(review_eid) and a["published_date"] > events.get(review_eid, {}).get("event_date", "9999")
        for x in people:
            p = x["p"]
            q_hit = next((q for q in x["questions"] if q[2] == topic), None)
            q5 = next((s for s in p.get("surveys", []) if s.get("q5_wanted_topic") == topic), None)
            q6 = next((s for s in p.get("surveys", []) if s.get("q6_adoption") in ("Y", "REVIEW")), None)
            inter = p.get("interactions", [])
            no_show = review_after_event and any(e["event_id"] == review_eid and e["attended"] != "Y" for e in p["events"])
            if q_hit:
                typ, eid = "R01", q_hit[0]
                sections = ev(eid, "name", "date") + [{"label": "질문 유형", "value": q_hit[3] or "질문 사전에 없음"}, {"label": "질문 원문", "value": q_hit[1]}]
                values, sources = [q_hit[1]], ["참가자 명단 · 사전 질문"]
                reason = f"{events[eid]['event_name']} 사전 질문이 이 글과 같은 주제({topic})입니다."
            elif inter and (topic in [q[2] for q in x["questions"]] or any(s.get("q5_wanted_topic") == topic for s in p.get("surveys", []))):
                typ, i = "R04", inter[-1]
                eid = i["event_id"]
                sections = ev(eid, "name") + [{"label": "연락일", "value": i.get("contact_date") or "확인 필요"},
                                              {"label": "연락 방법", "value": i.get("method") or "확인 필요"},
                                              {"label": "문의 및 요청 내용", "value": i.get("memo") or "기록 없음"},
                                              {"label": "처리 결과", "value": i.get("result") or "기록 없음"}]
                values, sources = [i.get("memo") or ""], ["후속 연락 기록"]
                reason = f"후속 연락 기록이 있고, 남긴 질문·관심 주제가 이 글 주제({topic})입니다."
            elif q5:
                typ, eid = "R02", q5["event_id"]
                sections = ev(eid, "name", "date") + [{"label": "설문 응답일", "value": q5.get("response_date") or "확인 필요"}, {"label": "관심 주제 원문", "value": topic}]
                values, sources = [topic], ["만족도 설문 · Q5"]
                reason = f"설문에서 듣고 싶은 주제로 '{topic}'을(를) 적었습니다."
            elif q6 and topic in ADOPTION_TOPICS:
                typ, eid = "R03", q6["event_id"]
                label = ADOPTION_LABEL[q6["q6_adoption"]]
                sections = ev(eid, "name") + [{"label": "설문 응답일", "value": q6.get("response_date") or "확인 필요"}, {"label": "도입 검토 응답 내용", "value": label}]
                values, sources = [label], ["만족도 설문 · Q6"]
                reason = f"설문에서 AI 교육·진단 도입 검토를 '{label}'(으)로 답했고, 이 글이 도입 검토 주제({topic})입니다."
            elif no_show:
                typ, eid = "R06", review_eid
                sections = ev(eid, "name", "date", "type") + [{"label": "참석 여부", "value": "신청 후 불참"}]
                values, sources = [events[eid]["event_name"]], ["참가자 명단 · 신청·참석"]
                reason = f"{events[eid]['event_name']}에 신청했고(불참), 행사 후 발행된 후기 글입니다. 메일에는 불참 얘기 없이 신청 사실만 씁니다."
            elif x["role"] == AUDIENCE_ROLE.get(a["audience"]) and x["customer"]["attended"]:
                typ, eid = "R05", x["last"]["event_id"]
                sections = [{"label": "실제 직함", "value": x["customer"]["title"] or "미확인"},
                            {"label": "분류된 직무", "value": x["role"]}, {"label": "콘텐츠 대상 독자", "value": a["audience"]}]
                values, sources = [x["customer"]["title"]], ["참가자 명단 · 직함"]
                reason = f"직함으로 본 직무({x['role']})가 글의 대상 독자({a['audience']})와 같습니다."
            else:
                continue
            e = events.get(eid, {})
            c = x["customer"]
            row = {"id": f"{a['content_id']}:{c['id']}", "publicationId": a["content_id"], "customer": c, "type": typ,
                   "supportingEvidence": values, "evidenceSource": sources, "evidenceSections": sections, "reason": reason,
                   "roleClassification": x["role"], "relatedEvent": {"name": e.get("event_name", ""), "eventDate": e.get("event_date", "")}}
            # 제외 이유 (먼저 걸리는 것)
            if c["consent"] != "Y":
                row["excludedReason"] = "마케팅 수신 미동의" if c["consent"] == "N" else "마케팅 수신 동의 여부 미확인"
            elif a["content_id"] in sent.get(c["id"], set()):
                row["excludedReason"] = "맞춤 메일에서 이미 보낸 글"
            elif typ == "R05":
                row["excludedReason"] = "직무만으로는 보내지 않음 (질문·설문·교류·불참 기록 없음)"
            candidates.append((row, a, x["role"]))

    # 2주에 1편(B04)은 '보낼 때' 막는다 (화면의 중복 발송 검사). 추천 단계에서는 관련 있는 사람을 모두 보여 주고,
    # 한 사람이 여러 글에 걸리면 이번 회차에 보낼 1편을 추천(primary)으로 표시한다:
    # 유형(R02 > R04 > R01 > R03 > R06) → 자사 글 먼저 → 글 대상 독자가 직무와 맞는 글 → 최근 발행 글
    rank = {"R02": 0, "R04": 1, "R01": 2, "R03": 3, "R06": 4}
    eligible = {}
    for row, a, role in candidates:
        if "excludedReason" not in row:
            external = bool(notes.get(a["content_id"], {}).get("external"))
            key = (rank[row["type"]], external, AUDIENCE_ROLE.get(a["audience"]) != role, "".join(chr(0x10FFFF - ord(ch)) for ch in a["published_date"]), a["content_id"])
            eligible.setdefault(row["customer"]["id"], []).append((key, row, a))
    for items in eligible.values():
        items.sort(key=lambda t: t[0])
        best_row, best_art = items[0][1], items[0][2]
        for _, row, a in items:
            row["primary"] = row is best_row
            row["otherPublicationTitles"] = [b["title"] for _, r, b in items if r is not row]
            if row["type"] != "R06" and AUDIENCE_ROLE.get(a["audience"]) == row["roleClassification"]:
                row["reason"] += f" 글 대상 독자({a['audience']})가 직무와도 맞습니다."
            if len(items) > 1:
                row["reason"] += (" 다른 글 %d편에도 추천됨 — 2주에 1편만 보내므로 이 글을 이번 회차로 추천합니다." % (len(items) - 1)) if row is best_row \
                    else f" 다른 글 {len(items) - 1}편에도 추천됨 — 이번 회차 추천은 「{best_art['title']}」입니다."
    recommendations = {a["content_id"]: [] for a in contents}
    for row, a, role in candidates:
        recommendations[a["content_id"]].append(row)
    signature = SIGNATURE_PATH.read_text(encoding="utf-8").strip("\n") if SIGNATURE_PATH.exists() else ""
    return {"publications": publications, "recommendations": recommendations, "signature": signature}


@router.get("/personal-content")
def personal_content():
    return build_personal_content()
