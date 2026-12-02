"""맞춤 메일 작성 — 틀(사실·약속) + AI 연결 문장 2~3개 + 답변 재료집.

틀이 넣는 것 (바뀌지 않음): 호칭, 행사명, 담당자 연결 문장(이름·날짜 없이), 글 제목·링크, 맺음말·서명(감사 메일과 같음)
AI가 쓰는 것: ① 질문을 자연스럽게 받는 문장 ② 이유 또는 글이 도움 되는 이유 ③ (영업만) 한 줄로 답할 수 있는 선택 질문
AI 재료: 갈래, 직함, 질문 원문, 글 제목·주제 — 이것 말고 사실(숫자·사례·회사명·날짜)은 쓰지 않는다.
사실 검사: AI 문장에 숫자·%·따옴표 인용·금지 표현이 있으면 버리고 틀 문장으로 대신한다.
키가 없으면 전부 틀 문장으로 만든다.
기준 메일: 소민이 쓴 고진혁 전무 메일(11/25)을 다듬은 것
담당자 이름·연락 날짜는 본문에 쓰지 않는다 (1차 인터뷰 6번: "답변은 담당자가 따로 드리겠다고 알리는 데까지").
  배정 담당자·기한은 영업 전달 패키지(sales_handoff.csv)와 custom_mails.csv 의 내부용 칸에만 남는다.
.env: 환경 변수 → 루트 .env 순서 (backend/db/conn.py read_env)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.db.conn import read_env  # noqa: E402

DEFAULT_MODEL = "gpt-5.4-mini"
# 맺음말·서명: 감사 메일과 같게 ("감사합니다." → "이음러닝 한서윤 드림" → 서명 블록, 서명은 감사 메일 파일을 그대로 읽음)
SIGNATURE_PATH = ROOT / "backend" / "thanks_mail" / "signature.txt"
CLOSING = "감사합니다."
SIGN_OFF = "이음러닝 한서윤 드림"


def signature():
    return SIGNATURE_PATH.read_text(encoding="utf-8").strip("\n")


def model_name():
    return read_env("OPENAI_MODEL") or DEFAULT_MODEL


def client():
    from openai import OpenAI
    return OpenAI(api_key=read_env("OPENAI_API_KEY"))

SYSTEM = """너는 B2B 기업교육 회사 이음러닝 마케팅본부장의 메일 문장을 돕는다.
행사 참가자가 신청서에 남긴 사전 질문에 대한 맞춤 메일의 '연결 문장'만 쓴다. 인사, 날짜, 링크, 서명은 쓰지 않는다.

반드시 지킬 것
- 합니다체. 짧고 담백하게. 느낌표·이모지·과장('혁신적', '획기적')·재촉('지금 바로') 금지.
- 질문 원문을 따옴표로 그대로 옮기지 말고 자연스럽게 받는다. 예: "현업이 자동화를 어디까지 직접 만들 수 있을지 궁금해하셨습니다."
- 주어진 재료(질문, 직함, 글 제목·주제) 밖의 사실을 쓰지 않는다. 숫자, 비율, 기간, 다른 회사 사례, 회사 이름, 효과 주장, 이음러닝 서비스 소개를 쓰지 않는다.
- 질문에 대한 답을 지어내지 않는다.
- 담당자 이름, 연락 날짜·기한을 쓰지 않는다 (담당자가 확인해서 따로 연락한다는 말은 틀이 넣는다).

쓸 문장
- ack: 질문을 자연스럽게 받는 한 문장. 행사 이름은 쓰지 않는다 (앞 문장에 이미 있음). 예: "1년 계획을 세울 때 참고할 단계를 물어보셨습니다."
- reason:
  · SALES: 왜 회사 상황을 여쭤야 정확히 답할 수 있는지 짧은 한 문장. 이 질문에 맞는 구체적인 이유로 쓴다 ('목표와 상황에 따라 다르다' 같은 어디에나 붙는 말 금지).
  · ARTICLE: 주어진 글이 이 질문에 어떻게 도움이 되는지 한 문장. 글 제목·주제에서 알 수 있는 것만.
  · STAFF: 정확한 답을 위해 담당자가 확인한다는 한 문장 (이름·날짜 없이).
- ask: SALES일 때만. 담당자가 준비해서 연락할 수 있도록, 한 줄로 답할 수 있는 질문 하나를 '혹시 ~가 있으시면 회신으로 한 줄만 남겨 주십시오.' 형태로. 다른 갈래는 빈 문자열.
- subject_topic: 질문의 핵심을 10자 안팎 명사구로 (예: 현업 자동화 수준).

기준 메일 (SALES, 이런 느낌으로)
현업이 자동화를 어디까지 직접 만들 수 있을지 궁금해하셨습니다. 이 부분은 회사가 원하는 목표, 현업이 맡은 업무, 지금의 활용 수준에 따라 답이 크게 달라져서 회사 상황을 여쭙고 말씀드리는 것이 정확합니다. 혹시 먼저 생각하고 계신 업무가 있으시면 회신으로 한 줄만 남겨 주십시오."""

SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["ack", "reason", "ask", "subject_topic"],
          "properties": {k: {"type": "string"} for k in ["ack", "reason", "ask", "subject_topic"]}}

BAD = re.compile(r"(%|퍼센트|‘|’|\"|“|”|!|혁신|획기|압도|지금 바로|놓치지|이음 진단|이음 캠프|이음 패스|사례에서|저희 고객)")
_cache = {}


def _strip(q):
    return q.strip().rstrip(".?!。 ")


def fallback(branch, q, art, label):
    ack = f"신청하시며 ‘{_strip(q)}’라고 남겨 주셨습니다." if q else ""
    reason = {"SALES": "구체적인 내용은 회사마다 출발점이 달라 상황을 여쭙고 말씀드리는 것이 정확할 것 같습니다.",
              "ARTICLE": "이 질문과 관련된 내용을 정리한 글을 전해 드립니다.",
              "STAFF": "정확한 답변을 드리기 위해 담당자가 확인한 뒤 따로 답변드리겠습니다.",  # (STAFF 본문은 STAFF_WHY + 고정 문장을 씀)
              "FACT": "", "CUSTOM_TOPIC": ""}.get(branch, "")
    ask = "혹시 먼저 이야기 나누고 싶은 부분이 있으시면 회신으로 한 줄만 남겨 주십시오." if branch == "SALES" else ""
    return {"ack": ack, "reason": reason, "ask": ask, "subject_topic": label or "남겨 주신 질문", "source": "template"}


def lines_for(branch, title, q, art, label):
    """AI 연결 문장. 실패·키 없음·검사 탈락이면 틀 문장."""
    fb = fallback(branch, q, art, label)
    if not q or branch not in ("SALES", "ARTICLE", "STAFF") or not read_env("OPENAI_API_KEY"):
        return fb
    key = (branch, title_group(title), q, art["content_id"] if art else "")
    if key in _cache:
        return _cache[key]
    user = (f"갈래: {branch}\n직함: {title}\n질문: {q}\n"
            f"글: {(art['title'] + ' (주제: ' + art['topic'] + ')') if art else '없음'}")
    try:
        resp = client().chat.completions.create(
            model=model_name(),
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": "mail_lines", "strict": True, "schema": SCHEMA}})
        out = json.loads(resp.choices[0].message.content)
    except Exception as e:  # 네트워크·키 문제면 틀 문장으로
        res = {**fb, "source": f"template (AI 실패: {type(e).__name__})"}
        _cache[key] = res
        return res
    if branch != "SALES":
        out["ask"] = ""
    qnums = set(re.findall(r"\d+", q))
    def invented(t):  # 질문에 원래 있던 숫자는 허용, 새 숫자는 지어낸 것으로 본다
        return bool(BAD.search(t)) or any(n not in qnums for n in re.findall(r"\d+", t))
    bad = [k for k in ("ack", "reason", "ask") if out[k] and invented(out[k])]
    for k in bad:  # 검사에 걸린 문장만 틀 문장으로 바꾼다
        out[k] = fb[k]
    if not out["subject_topic"] or invented(out["subject_topic"]) or len(out["subject_topic"]) > 20:
        out["subject_topic"] = fb["subject_topic"]
    res = {**out, "source": "ai" + (f" (틀로 교체: {', '.join(bad)})" if bad else "")}
    _cache[key] = res
    return res


def _iga(word):
    ch = word.strip()[-1]
    return "이" if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "가"


def title_group(title):
    """같은 질문이라도 직함군이 다르면 문장을 따로 만든다 (경영진에게는 더 짧게 등)."""
    if any(k in title for k in ("대표", "CEO", "전무", "부사장", "상무", "본부장", "실장", "이사", "공장장", "CTO")):
        return "경영진"
    return "실무"


STAFF_WHY = {
    # 왜 바로 답하지 않는지 — 틀로 고정 (AI가 이유를 지어내지 않게)
    "sensitive": "채용 공정성과 관련된 문제라, 일반적인 답을 그대로 드리기보다 저희가 검토해서 말씀드리는 것이 맞다고 판단했습니다.",
    "no_basis": "이 부분은 실제 운영 사례를 확인해서 말씀드리는 것이 정확할 것 같습니다.",
}


def make_subject(branch, q, topic, survey_topic, event_name, art, trigger_line):
    """제목은 문장으로 끝낸다. 질문 요약(topic)은 질문 사전 label → AI subject_topic 순서 그대로.
    그 사람이 남긴 게 없으면 '남겨 주신'을 쓰지 않는다 (질문 없는 담당자 연결은 실제로 한 일로)."""
    if branch == "CUSTOM_TOPIC":
        return f"[이음러닝] 관심 주제 ‘{survey_topic or '관심 주제'}’ 관련 글을 보내드립니다"
    if q:
        # 질문 요약을 못 만든 경우(AI 키 없음 + 처음 보는 질문)는 요약 없이 쓴다 — '남겨 주신 ‘남겨 주신 질문’' 중복 방지
        about = f"남겨 주신 ‘{topic}’ 질문" if topic and topic != "남겨 주신 질문" else "남겨 주신 질문"
        if branch == "ARTICLE" and art:
            return f"[이음러닝] {about}에 참고하실 글을 보내드립니다"
        return f"[이음러닝] {about} 관련 안내드립니다"
    if "담당자 연결을 요청" in trigger_line:
        return "[이음러닝] 설문에서 요청해 주신 상담 관련 안내드립니다"
    if "도입을 검토" in trigger_line:
        return "[이음러닝] AI 교육 도입 검토 관련 안내드립니다"
    if "행사장에서" in trigger_line:
        return f"[이음러닝] {event_name}에서 나눈 이야기 이어서 안내드립니다"
    return f"[이음러닝] {event_name} 관련 안내드립니다"


def render_mail(row, art, prev_event, due, label, same_company_n, rep=None, survey_line="", answer="", trigger_line="", staff_why="no_basis", contact_mode="first", continued_from="", known_topic=""):
    """3덩어리: ① 인사 ② 감사·질문 받기·답변 재료·이유 ③ 약속·선택 질문·글 / 서명.

    known_topic: 설문 Q5 '듣고 싶은 주제'. 이미 알려준 내용은 다시 묻지 않는다 (11/28 팀 결정)
    → 영업 메일의 '회신으로 한 줄만 남겨 주십시오' 대신 그 주제를 중심으로 준비한다고 쓴다.
    같은 질문에는 같은 핵심 답변을 쓰고, 추가 맥락은 이 한 곳에만 반영한다 (문장마다 억지로 바꾸지 않음)."""
    title = row.get("title") or ""
    name = f"{row['name']} {title}님" if title else f"{row['name']} 담당자님"
    q, ev, br = row["pre_question"], row["event_name"], row["branch"]
    L = lines_for(br, title, q, art, label)
    # rep·due 는 내부용(영업 전달 패키지). 본문에는 이름·날짜 없이 '담당자가 확인해서 따로' 까지만 쓴다
    hello = f"{name}, 안녕하세요. 이음러닝 마케팅본부장 한서윤입니다."
    came = f"지난 {prev_event}에 이어 {ev}에도 와 주시고" if prev_event else f"{ev}에 참석해 주시고"
    if survey_line:  # 감사 한 번으로 합친다: "~에 참석해 주시고 설문에서 ‘…’가 도움이 되었다고 남겨 주셔서 감사합니다."
        thanks = came + " " + survey_line
    else:
        thanks = (f"지난 {prev_event}에 이어 {ev}에도 와 주셔서 감사합니다." if prev_event
                  else f"{ev}에 참석해 주셔서 감사합니다.")
    if survey_line and trigger_line.startswith("설문에서"):
        trigger_line = "같은 설문에서" + trigger_line[len("설문에서"):]
    mid = [thanks]
    end = []
    link = f"\n「{art['title']}」\n{art['url']}" if art else ""
    if br == "SALES":
        if q:
            mid += [L["ack"], answer]
            if contact_mode == "on_reply":
                mid.append("다만 구체적인 방법은 회사 상황에 따라 달라질 수 있습니다." if answer else L["reason"])
            else:
                mid.append("다만 구체적인 내용은 회사마다 출발점이 달라 상황을 여쭙고 말씀드리겠습니다." if answer else L["reason"])
            ask = L["ask"]
        else:
            # 질문 없는 영업 메일: 이유 절(trigger_line)은 아래 담당자 문장과 한 문장으로 붙인다 ('연락드립니다' 반복 없음).
            # 회신 대기(수신 미동의)는 먼저 연락하지 않으므로 '… 메일 드립니다.'로 따로 끝맺는다
            if contact_mode == "on_reply" and trigger_line:
                mid.append(f"{trigger_line} 메일 드립니다.")
            ask = "혹시 먼저 이야기 나누고 싶은 부분이 있으시면 회신으로 한 줄만 남겨 주십시오."
        if contact_mode == "on_reply":
            # 수신 미동의자: 질문에는 답하고, 영업 연락은 고객이 회신으로 원할 때만 (인터뷰 수신 동의 기준)
            end.append("회사 상황에 맞춰 더 자세히 안내받기를 원하시면 이 메일로 회신해 주십시오. 회신 주시면 담당자가 확인해서 연락드리겠습니다.")
        else:
            # 연락 이유: 질문도 남기고 설문에서 연결도 요청한 사람은 그 요청을, 질문 없는 사람은 이유 절을 앞에 붙인다
            # (미동의자도 본인이 요청해서 연락하는 것)
            if q:
                why = "설문에서 담당자 연결도 요청해 주셔서, " if "담당자 연결을 요청" in trigger_line else ""
            else:
                why = f"{trigger_line}, " if trigger_line else ""
            if continued_from:
                # 앞 행사에서 이미 담당자를 안내한 사람: 새로 약속하지 않고 이어서 (실제 통화 여부는 모르므로 '안내드린'까지만)
                end.append(f"{why}앞서 안내드린 담당자가 " + ("이번 질문도 " if q else "") + "이어서 확인해서 연락드리겠습니다.")
            else:
                end.append(f"{why}담당자가 확인해서 따로 연락드리겠습니다.")
            if known_topic:
                said = "설문에 함께 적어 주신" if (survey_line or "설문" in trigger_line) else "설문에 적어 주신"
                end.append(f"{said} ‘{known_topic}’ 내용을 중심으로 준비하겠습니다.")
                ask = ""  # 이미 알려준 관심사를 다시 묻지 않는다
            if ask:
                end.append(ask.replace("회신으로 한 줄만 남겨 주십시오.", "회신으로 한 줄만 남겨 주십시오. 그 내용을 기준으로 준비하겠습니다."))
        if art:
            end.append("관련 글도 함께 보내 드립니다." + link)
    elif br == "ARTICLE":
        mid += [L["ack"], answer]
        if art:
            end.append(("더 자세한 내용은 이 글에 정리되어 있습니다." if answer else (L["reason"] or "이 질문을 다룬 글을 전해 드립니다.")) + link)
        end.append("더 궁금하신 점은 이 메일로 회신해 주십시오." if not art else "궁금하신 점은 이 메일로 회신해 주십시오.")
    elif br == "STAFF":
        # 이유 → 누가 무엇을 확인해서 → 이 메일로 답변 (모두 틀로 고정). '영업 아님'은 말 대신 행동(메일로 답변)으로 보여 준다
        what = "관련 사례를 확인해서" if staff_why == "sensitive" else "확인해서"
        mid += [L["ack"], STAFF_WHY.get(staff_why, STAFF_WHY["no_basis"]),
                f"담당자가 {what} 이 메일로 따로 답변드리겠습니다."]
        if art:
            end.append("직접적인 답은 아니지만 참고가 될 만한 글을 먼저 전해 드립니다." + link)
        end.append("궁금하신 점은 이 메일로 회신해 주십시오.")
    elif br == "FACT":
        mid += [L["ack"], "[행사 기록으로 답변 작성 — 기록에 없으면 담당자 확인]"]
    elif br == "CUSTOM_TOPIC":
        mid.append(f"설문에서 ‘{row['survey_topic']}’에 관한 이야기를 듣고 싶다고 남겨 주셔서, 이 주제를 다룬 글을 전해 드립니다." + link)
    # 약속과 선택 질문은 한 문단으로, 글(제목+링크)과 맺음말은 각각 따로
    prose = [e for e in end if "「" not in e and not e.startswith("궁금하신")]
    rest = [e for e in end if e not in prose]
    blocks = [hello, " ".join(x for x in mid if x), " ".join(prose)] + rest + [CLOSING, SIGN_OFF, signature()]
    body = "\n\n".join(b for b in blocks if b)
    subject = make_subject(br, q, label or L["subject_topic"], row.get("survey_topic"), ev, art, trigger_line)
    note = f"같은 회사 수신자 {same_company_n}명 — 문장이 겹치지 않는지 확인" if same_company_n > 1 else ""
    return subject, body, L["source"], note
