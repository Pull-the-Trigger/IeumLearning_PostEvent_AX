"""믿을 곳 목록(sources.json)의 RSS에서 새 글을 받아, AI가 메일 문장 초안을 써서 content_notes.json 에 추가합니다.

실행 (저장소 루트에서):
    python backend/personal_content/fetch_external.py              # 새 글 받아서 AI 초안 저장 (출처별 최대 5편)
    python backend/personal_content/fetch_external.py --dry-run    # 저장하지 않고 결과만 보기
    python backend/personal_content/fetch_external.py --limit 10

하는 일
  1. sources.json 의 enabled 출처만 RSS를 읽는다 (본문 전체가 들어 있는 content:encoded 사용)
  2. 이미 content_notes.json 에 있는 글(같은 주소)은 건너뛴다
  3. AI(OPENAI_API_KEY 필요)가 본문만 보고 아래를 쓴다. 맞는 주제가 없으면 '해당 없음'으로 건너뛴다
       주제(이음러닝 글 주제 9개 중 하나), 대상 독자, 메일 제목, 장면 한 줄, 핵심, 마무리, 근거
  4. 자동 검사: 06 글쓰기 기준(금지 표현·느낌표·이모지·합니다체), 제목 길이, 본문에 없는 숫자
     → 걸리면 flags 에 적는다 (화면에서 보고 고친다)
  5. status=draft(검수 전)로 저장한다. 마케팅팀이 확인한 뒤 confirmed 로 바꾼다.

지금은 sources.json 에 켜진 출처가 없다 (자사 블로그 주소 연결 전). 주소를 넣고 enabled 를 true 로 바꾸면 동작한다.

비용: 글 한 편당 한 번만 AI를 부른다 (gpt-5.4-mini 기준 약 10원대). 사람마다 메일을 만드는 건 AI를 쓰지 않는다.
키가 없으면 RSS에서 찾은 새 글 목록만 보여 주고 아무것도 저장하지 않는다.
"""
import argparse
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from backend.db.conn import read_env  # noqa: E402

SOURCES_PATH = HERE / "sources.json"
NOTES_PATH = HERE / "content_notes.json"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}encoded"
MAX_BODY_CHARS = 12000  # 비용을 묶어 두려고 본문 앞부분만 보냄

TOPICS = ["AI 도입 우선순위", "AI 전환 로드맵", "개발자 채용 평가", "교육 효과 측정", "생성형 AI 보안·규정",
          "임직원 AI 역량 진단", "직무별 AI 교육 과정", "현업 부서 자동화"]
AUDIENCES = ["경영진", "HR 담당자", "교육 담당자", "DX 담당자", "IT 담당자", "개발팀장", "현업 팀장"]

# 06 글쓰기 기준 검사 (custom_mail/build_mails.py 와 같은 기준)
BANNED = ["혁신적", "획기적", "압도적", "지금 바로", "놓치지 마세요", "마지막 기회", "이음진단", "진단 툴", "부트캠프", "이러닝"]
HAEYO = re.compile(r"(해요|에요|예요|죠|드려요|어요|아요)[.!?\s]")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
SUBJECT_MAX = 30

SYSTEM = """너는 B2B 기업교육 회사 이음러닝의 마케팅 담당자다. 고객에게 보내는 1:1 콘텐츠 메일에 넣을 문장을 쓴다.
아래 [본문]에 있는 내용만 쓴다. 본문에 없는 사실·숫자·결과는 절대 쓰지 않는다. 결과 숫자가 없으면 숫자 없이 쓴다.

쓰는 법
- 쉬운 말로 쓴다. 어려운 말은 풀어 쓴다 (예: 백오피스 → 회사 안의 지원 업무).
- 한 문장에 한 가지 얘기만 쓴다. 메일 전체에서 하고 싶은 말도 하나다.
- 합니다체. 느낌표·이모지·과장 표현(혁신적, 획기적, 지금 바로, 놓치지 마세요 등) 금지.
- 장면 한 줄(scene)은 독자가 겪는 고민을 한 문장으로. 제목(subject)과 장면은 같은 질문을 가리키고, 핵심(key_point)이 그 질문에 답한다.
- 핵심은 1~3문장. 다른 회사 글이면 첫 문장에 출처를 자연스럽게 밝힌다 (예: "○○ 블로그에 실린 △△ 사례를 보면").
- 제목은 30자 이내, 질문형이나 궁금증 하나. "[이음러닝]"은 붙이지 않는다.
- 마무리(closing)는 "그 과정을 정리한 글입니다."처럼 짧게.
- 이음러닝 고객(경영진·HR·교육·DX·현업 담당자)에게 쓸모없는 글(채용 공고, 행사 홍보만 있는 글 등)이면 topic을 "해당 없음"으로 한다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string", "enum": TOPICS + ["해당 없음"]},
        "audience": {"type": "string", "enum": AUDIENCES},
        "subject": {"type": "string"},
        "scene": {"type": "string"},
        "key_point": {"type": "string"},
        "closing": {"type": "string"},
        "basis": {"type": "string", "description": "각 문장이 본문의 어느 내용에서 나왔는지 짧게"},
    },
    "required": ["topic", "audience", "subject", "scene", "key_point", "closing", "basis"],
    "additionalProperties": False,
}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            self.parts.append("\n")


def html_to_text(raw):
    p = _Text()
    p.feed(raw or "")
    text = html.unescape("".join(p.parts))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def fetch_rss(url):
    req = urllib.request.Request(url, headers={"User-Agent": "IeumLearning-PostEvent/1.0 (+demo)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def parse_rss(xml_bytes):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        body_html = it.findtext(CONTENT_NS) or it.findtext("description") or ""
        pub = it.findtext("pubDate") or ""
        try:
            date = parsedate_to_datetime(pub).date().isoformat()
        except (TypeError, ValueError):
            date = ""
        if title and link:
            items.append({"title": title, "url": link, "published_date": date, "body": html_to_text(body_html)})
    return items


def lint(note, body):
    flags = []
    text = " ".join(note.get(k, "") for k in ("subject", "scene", "key_point", "closing"))
    flags += [f"금지 표현 '{w}'" for w in BANNED if w in text]
    if "!" in text or "！" in text:
        flags.append("느낌표")
    if EMOJI.search(text):
        flags.append("이모지")
    if HAEYO.search(text + " "):
        flags.append("합니다체 아님")
    if len(note.get("subject", "")) > SUBJECT_MAX:
        flags.append(f"제목 {SUBJECT_MAX}자 넘음")
    body_digits = set(re.findall(r"\d[\d,.]*", body))
    for num in set(re.findall(r"\d[\d,.]*", text)):
        if num.rstrip(".,") not in {d.rstrip(".,") for d in body_digits}:
            flags.append(f"본문에 없는 숫자 '{num}'")
    return flags


def draft_with_ai(client, model, source, item):
    body = item["body"][:MAX_BODY_CHARS]
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": f"[출처] {source['name']} ({source['type']})\n[제목] {item['title']}\n\n[본문]\n{body}"}],
        response_format={"type": "json_schema", "json_schema": {"name": "content_note", "strict": True, "schema": SCHEMA}},
    )
    return json.loads(resp.choices[0].message.content)


def next_id(notes):
    nums = [int(n["content_id"][1:]) for n in notes if re.fullmatch(r"X\d+", n.get("content_id", ""))]
    return f"X{(max(nums) if nums else 0) + 1:02d}"


def run(limit, dry_run):
    sources = [s for s in json.loads(SOURCES_PATH.read_text(encoding="utf-8"))["sources"] if s.get("enabled") and s.get("rss")]
    if not sources:
        print("sources.json 에 켜진 RSS 출처가 없습니다. 자사 블로그 RSS 주소를 넣고 enabled 를 true 로 바꾸세요.")
        return []
    data = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    known = {n.get("url") for n in data["notes"]}
    key = read_env("OPENAI_API_KEY")
    client = None
    if key:
        from openai import OpenAI
        client = OpenAI(api_key=key)
    model = read_env("OPENAI_MODEL") or "gpt-5.4-mini"

    added, skipped = [], []
    for src in sources:
        try:
            items = parse_rss(fetch_rss(src["rss"]))
        except Exception as e:  # 네트워크·형식 오류는 그 출처만 건너뜀
            print(f"[{src['name']}] RSS를 읽지 못했습니다: {e}")
            continue
        new = [i for i in items if i["url"] not in known][:limit]
        print(f"[{src['name']}] RSS 글 {len(items)}편 중 새 글 {len(new)}편")
        for item in new:
            if not client:
                print(f"  - {item['published_date']} {item['title']}  (AI 키 없음 → 초안 안 씀)")
                continue
            ai = draft_with_ai(client, model, src, item)
            if ai["topic"] == "해당 없음":
                skipped.append(item["title"])
                print(f"  - 건너뜀 (이음러닝 주제와 맞지 않음): {item['title']}")
                continue
            note = {
                "content_id": next_id(data["notes"] + added), "external": True, "title": item["title"], "url": item["url"],
                "published_date": item["published_date"], "channel": "외부 블로그" if "블로그" in src["type"] else "외부 글",
                "source": src["name"], "source_type": src["type"], "topic": ai["topic"], "audience": ai["audience"],
                "subject": ai["subject"], "scene": ai["scene"], "key_point": ai["key_point"], "closing": ai["closing"],
                "basis": ai["basis"], "status": "draft", "written_by": f"AI 초안 ({model})",
                "checked_at": datetime.now().date().isoformat(),
            }
            note["flags"] = lint(note, item["body"])
            added.append(note)
            known.add(item["url"])
            print(f"  + {note['content_id']} [{note['topic']}] {note['subject']}" + (f"  ⚠ {', '.join(note['flags'])}" if note["flags"] else ""))

    if not client:
        print("\nOPENAI_API_KEY 가 없어 저장하지 않았습니다. .env 에 키를 넣고 다시 실행하세요.")
        return []
    if dry_run:
        print(f"\n--dry-run: {len(added)}편을 저장하지 않았습니다.")
        print(json.dumps(added, ensure_ascii=False, indent=1))
        return added
    if added:
        data["notes"].extend(added)
        NOTES_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n{len(added)}편 추가 (검수 전), {len(skipped)}편 건너뜀 → {NOTES_PATH.relative_to(ROOT)}")
    return added


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="믿을 곳 목록의 RSS에서 새 글을 받아 메일 문장 AI 초안을 만듭니다")
    ap.add_argument("--limit", type=int, default=5, help="출처별 최대 몇 편 (기본 5)")
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 출력")
    a = ap.parse_args()
    run(a.limit, a.dry_run)
