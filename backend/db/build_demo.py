"""시연 기준본 만들기 (채운 상태): build_base 로 만든 업로드만 한 DB 위에, 화면이 쓰는 API(라우트 함수 직접 호출)를 시간 순서대로 불러 7~9월에 사람이 한 처리를 재현합니다.

    python -m backend.db.build_demo --db data/processed/new_demo.db [--in data/raw] [--base <build_base 로 만든 DB>]
                                    [--results out/reply_results.json] [--replies data/test/test_replies.json]

DB 를 직접 고치지 않습니다. 모든 처리는 화면과 같은 함수(승인·발송·회신·뉴스레터 저장 등)를 부르므로 표끼리 어긋나지 않습니다.
같은 명령으로 언제든 다시 만들 수 있습니다 (대상은 이메일·ID 순으로 정해서 다시 만들어도 같은 사람이 골라집니다. AI 문장만 달라집니다).

날짜: 처리마다 그 무렵 날짜로 남도록 DEMO_TODAY 를 바꿔 가며 시간 순서대로 부릅니다 (마지막 상태는 9/24).
시각: backend.db.conn 은 날짜만 기준일을 따르고 시·분·초는 실제 시계를 씁니다. 감사 메일 기한(행사 다음 날 12:00) 같은 판단이
스크립트를 돌린 시각에 흔들리지 않게, 이 스크립트 안에서만 conn.datetime 을 "정한 시각부터 흐르는 시계"로 바꿔 끼웁니다 (앱 코드는 그대로).
같은 이유로 뉴스레터 콘텐츠 후보(backend.newsletter_content.source_catalog)의 기본 기준일(실제 오늘)을 그때그때의 기준일로 바꿔 끼웁니다.

처리 목록 (자세한 날짜는 아래 schedule 함수들):
  감사 메일   E03 승인·발송 (E05 미발송, E06 작성 대기 그대로)
  맞춤 메일   E03 전부 승인·발송(영업·부서 요청 생성), E05 일부만 승인(나머지 검토 대기, 미발송)
  문의        답변 완료 6 · 검토 대기 2 · 부서 요청 3(그중 2건 부서 회신) · 나머지 미확인
  부서 요청함  맞춤 메일 요청 일부 회신 (영업 직접 연락 결과 · 마케팅 팀에 회신)
  맞춤 콘텐츠  검토 완료 2 · 예약 1
  뉴스레터    7월호·8월호 발송 완료, 9월호 발송 대기(9/25 예약), 10월호 검토 대기 (5·6월호는 그대로)
  행사 성과   설문 [분석하기] E01~E05 (E06 은 방금 끝난 행사라 손대지 않음)
AI 키(OPENAI_API_KEY)를 씁니다: 맞춤 메일 초안(build_base) · 뉴스레터 제목·콘텐츠 추천·원고 · 설문 분석. 호출 수·시간은 끝에 보여 줍니다.

--base 를 주면 그 DB 를 복사해서 시작합니다 (build_base 를 다시 안 돌려도 됨). 안 주면 build_base 를 먼저 돌립니다 (수 분).
--db 는 기본값이 없고 이미 있는 파일이면 거부합니다. 임시 파일(<db>.build-tmp)에 만든 뒤 끝나면 옮기므로 실패하면 아무것도 안 남습니다.
쓰는 DB 는 --db 뿐입니다 (data/processed/ieum.db 는 건드리지 않음). 기준본으로 쓰려면 끝난 뒤 reset_demo.py 설명을 보세요.
"""
import argparse
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db import build_base  # noqa: E402  (앱 모듈은 DB_PATH 를 정한 뒤에 가져옴)

DEMO_DAY = "2026-09-24"
BuildError = build_base.BuildError


# ---------------------------------------------------------------------------
# 시계: 날짜(DEMO_TODAY) + 정한 시각부터 흐르는 시각
# ---------------------------------------------------------------------------

class Clock:
    """at("2026-08-14 10:00") 로 지금을 정함. 그 뒤 실제 경과 시간만큼 흘러감 (같은 날 안에서 기록 순서가 맞게)."""

    def __init__(self):
        self.base = None
        self.real_start = None

    def set(self, when):
        self.base = when
        self.real_start = time.time()

    def current(self):
        return self.base + timedelta(seconds=time.time() - self.real_start)


CLOCK = Clock()


def install_clock():
    """conn.datetime 을 시각만 고정 시계로 바꾼 서브클래스로 교체 (conn.now() 를 쓰는 모든 모듈에 적용됨)."""
    from backend.db import conn
    real = conn.datetime

    class FixedDatetime(real):
        @classmethod
        def now(cls, tz=None):
            if CLOCK.base is None:
                return super().now(tz)
            cur = CLOCK.current().replace(microsecond=0)
            return cur.replace(tzinfo=tz) if tz else cur

    conn.datetime = FixedDatetime
    return real


def install_catalog_date():
    """뉴스레터 제목·콘텐츠 후보·원고가 기준일(DEMO_TODAY)로 글·예정 행사를 고르게 함 (기본은 실제 오늘이라 과거 시점의 호를 만들 수 없음)."""
    from backend import newsletter_content, newsletter_copy
    from backend.db import conn
    original = newsletter_content.source_catalog

    def catalog(db_path=None, as_of=None):
        return original(db_path, as_of or conn.today())

    newsletter_content.source_catalog = catalog
    newsletter_copy.source_catalog = catalog

    # 제목 생성도 같은 범위(기준일까지 발행된 글 · 기준일 이후 행사)만 근거로 쓰게 함.
    # 안 그러면 제목 근거에 기준일 뒤 글이 섞여, 콘텐츠 추천 검증이 "metadata evidence reference is invalid" 로 거부함
    from backend import newsletter_title
    original_context = newsletter_title._context

    def context(db_path=None):
        found, day = original_context(db_path), conn.today().isoformat()
        con = conn.connect(db_path)
        try:
            allowed = {r[0] for r in con.execute("SELECT content_id FROM contents WHERE published_date IS NOT NULL AND published_date <= ?", (day,))}
        finally:
            con.close()
        return {"contents": [c for c in found["contents"] if c["id"] in allowed], "events": [e for e in found["events"] if e["date"] > day]}

    newsletter_title._context = context


def at(day, hhmm="10:00"):
    """지금을 day(YYYY-MM-DD) hhmm 으로."""
    os.environ["DEMO_TODAY"] = day
    CLOCK.set(datetime.strptime(f"{day} {hhmm}", "%Y-%m-%d %H:%M"))


# ---------------------------------------------------------------------------
# 처리 목록 (시간 순으로 정렬해서 실행)
# ---------------------------------------------------------------------------

class Plan:
    def __init__(self):
        self.items = []

    def add(self, day, hhmm, label, fn):
        self.items.append((f"{day} {hhmm}", len(self.items), day, hhmm, label, fn))

    def ordered(self):
        return [(d, h, label, fn) for _, _, d, h, label, fn in sorted(self.items)]


# ---------------------------------------------------------------------------
# 문장 (화면에서 담당자가 쓸 법한 업무 문장. 고객 이름·직함·행사는 문의에서 가져와 채움)
# ---------------------------------------------------------------------------

def honorific(name, title):
    return f"{name}{f' {title}' if title else ''}님"


def mail_text(name, title, paragraphs, signature):
    return f"{honorific(name, title)}, 안녕하세요. 이음러닝 한서윤입니다.\n\n" + "\n\n".join(paragraphs) + f"\n\n감사합니다.\n\n{signature}"


BROCHURE = {"id": "att-company-intro", "name": "이음러닝_회사소개서.pdf", "size": 2411724}

# 문의 처리 일정: (문의, 검토 요청일, 발송일). 받은 날 다음 영업일 안팎
INQUIRY_ANSWERS = [("R11", "2026-09-03", "2026-09-03"), ("R15", "2026-09-04", "2026-09-04"),
                   ("R04", "2026-09-11", "2026-09-14"), ("R13", "2026-09-16", "2026-09-16"),
                   ("R10", "2026-09-17", "2026-09-17"), ("R19", "2026-09-18", "2026-09-18")]
# 검토 대기로 둘 문의: (문의, 검토 요청일)
INQUIRY_REVIEW = [("R07", "2026-09-22"), ("R12", "2026-09-23")]
# 부서 요청 문의: (문의, 요청일, 부서, 기한, 요청 사항)
INQUIRY_REQUESTS = [
    ("R03", "2026-09-16", "영업", "2026-09-21",
     "20명 규모 회사의 비개발 직군이 들을 수 있는 과정 구성과 비용 안내를 요청합니다. 고객에게 직접 연락해 주시고 결과를 회신해 주세요."),
    ("R17", "2026-09-16", "교육", "2026-09-21",
     "코딩 테스트에서 지원자의 AI 사용을 허용할지 묻는 문의입니다. 다른 회사들이 어떻게 운영하는지 공개할 수 있는 범위에서 알려 주세요."),
    ("R06", "2026-09-22", "영업", "2026-09-29",
     "진단부터 교육까지 묶은 맞춤형 제안이 가능한지, 제안서를 받아볼 수 있는지 묻는 문의입니다. 가능 여부를 확인해 고객에게 연락해 주세요."),
]


# ---------------------------------------------------------------------------
# 처리 함수 (화면이 부르는 API 의 라우트 함수를 그대로 부름)
# ---------------------------------------------------------------------------

class Demo:
    def __init__(self, log):
        from fastapi import HTTPException
        from backend.app import (auto_analysis, dashboard, department_replies, department_requests, inquiries,
                                 newsletter_content, newsletter_copy, newsletter_keywords, newsletter_title,
                                 newsletters, personal_content, personal_content_drafts, personal_mail, thanks)
        from backend.db import conn
        self.HTTPException = HTTPException
        self.m = type("Modules", (), dict(
            auto_analysis=auto_analysis, dashboard=dashboard, replies=department_replies, requests=department_requests,
            inquiries=inquiries, content=newsletter_content, copy=newsletter_copy, keywords=newsletter_keywords,
            title=newsletter_title, newsletters=newsletters, pcontent=personal_content, drafts=personal_content_drafts,
            pmail=personal_mail, thanks=thanks, conn=conn))
        self.log = log
        self.nl = {}             # 호 이름 → 뉴스레터 record (id 포함)
        self.used_requests = set()
        self.done_cases = {}     # 행사 → 직접 연락(안내 완료)으로 끝난 맞춤 메일 case_id

    # -- 공통 ---------------------------------------------------------------
    def call(self, label, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except self.HTTPException as e:
            raise BuildError(f"{label}: {e.detail}") from e

    def ai_call(self, label, fn, *args, tries=3, **kwargs):
        """AI 를 쓰는 API: 응답 검증 실패(422)·일시 오류(503)면 화면에서 [다시 생성]을 누르듯 다시 부름 (최대 tries 번)."""
        for attempt in range(1, tries + 1):
            try:
                return fn(*args, **kwargs)
            except self.HTTPException as e:
                cause = f" [{e.__cause__}]" if e.__cause__ else ""
                if e.status_code not in (422, 503) or attempt == tries:
                    raise BuildError(f"{label}: {e.detail}{cause} ({attempt}번 시도)") from e
                self.log(f"      · {label}: {e.detail}{cause} → 다시 시도 ({attempt}/{tries})")

    def rows(self, sql, *args):
        con = self.m.conn.connect()
        try:
            return [dict(r) for r in con.execute(sql, args)]
        finally:
            con.close()

    def one(self, sql, *args):
        found = self.rows(sql, *args)
        if not found:
            raise BuildError(f"DB 에서 찾지 못했어요: {sql} {args}")
        return found[0]

    def inquiry(self, inquiry_id):
        return self.one("SELECT * FROM inquiries WHERE inquiry_id = ?", inquiry_id)

    def signature(self):
        return self.m.inquiries._signature()

    # -- 감사 메일 ----------------------------------------------------------
    def thanks_send(self, event_id):
        from backend.app.thanks import ApproveBody
        self.call(f"감사 메일 {event_id} 승인·발송", self.m.thanks.thanks_approve, event_id, ApproveBody(mode="now"))

    # -- 맞춤 메일 ----------------------------------------------------------
    def pm_recipients(self, event_id):
        return self.call(f"맞춤 메일 {event_id} 조회", self.m.pmail.personal_mail_detail, event_id)["recipients"]

    def pm_approve(self, event_id, limit=None):
        """검토 대기 받는 사람을 승인 (limit 이 있으면 일반 승인 대상 중 이메일 순으로 그 수만큼)."""
        from backend.app.personal_mail import SelectedBody
        todo = [r for r in self.pm_recipients(event_id) if r["status"] == "review" and not r["excluded"] and not r["approved"]]
        if limit is not None:
            todo = sorted([r for r in todo if r["approvalType"] == "bulk"], key=lambda r: r["email"])[:limit]
        if not todo:
            raise BuildError(f"맞춤 메일 {event_id}: 승인할 받는 사람이 없어요.")
        result = self.call(f"맞춤 메일 {event_id} 선택 승인", self.m.pmail.personal_mail_approve_selected, event_id,
                           SelectedBody(emails=[r["email"] for r in todo], versions={r["email"]: r["version"] for r in todo}))
        self.log(f"      · {event_id} 승인 {len(todo)}명 {result.get('result', '')}")

    def pm_send(self, event_id):
        from backend.app.personal_mail import SendBody
        recipients = [r for r in self.pm_recipients(event_id) if r["status"] == "review" and r["approved"] and not r["approvalInvalid"]]
        if not recipients:
            raise BuildError(f"맞춤 메일 {event_id}: 발송할 승인된 메일이 없어요.")
        result = self.call(f"맞춤 메일 {event_id} 발송", self.m.pmail.personal_mail_send, event_id,
                           SendBody(mode="now", versions={r["email"]: r["version"] for r in recipients}))
        self.log(f"      · {event_id} 발송 {len(recipients)}건 {result.get('result', '')}")

    # -- 기록상 발송된 행사의 부서 요청 (조회할 때 생김) ---------------------
    def sync_requests(self):
        return self.call("부서 요청 동기화", self.m.requests.list_requests)["requests"]

    # -- 뉴스레터 (프론트 newsletter-wizard.tsx 흐름과 같은 순서: 키워드 → 제목 → 콘텐츠 → 원고 → 메일 → 승인) ----
    def nl_start(self, key, issue, keywords):
        pool = {k["name"] for k in self.call("키워드 후보", self.m.keywords.newsletter_keywords)["keywords"]}
        missing = [k for k in keywords if k not in pool]
        if missing:
            raise BuildError(f"{issue}: 키워드 후보에 없는 키워드 {missing}")
        from backend.app.newsletters import CreateNewsletter
        rec = self.call(f"{issue} 만들기", self.m.newsletters.create_newsletter, CreateNewsletter(record={"issue": issue, "wizardStep": 1}))
        rec.update(keywords=list(keywords), confirmedKeywords=list(keywords), keywordsConfirmed=True)
        self.nl[key] = self.nl_save(key, rec)

    def nl_save(self, key, rec):
        saved = self.call(f"{rec.get('issue') or key} 저장", self.m.newsletters.save_newsletter, rec["id"], rec)
        self.nl[key] = saved
        return saved

    def nl_title(self, key):
        from backend.app.newsletter_title import TitleRequest
        rec = self.nl[key]
        res = self.ai_call(f"{key} 제목", self.m.title.newsletter_title, TitleRequest(keywords=rec["keywords"]))
        if res.get("status") == "insufficient_content" or not res.get("title"):
            raise BuildError(f"{key} 제목을 만들지 못했어요: {res.get('reason')}")
        rec.update(title=res["title"], confirmedTitle=res["title"], titleConfirmed=True, titleReviewRequired=False, wizardStep=2,
                   titleGeneration={"generatedTitle": res["title"], "selectedKeywords": list(rec["keywords"]),
                                    "usedKeywords": res["usedKeywords"], "editorialAngle": res["editorialAngle"],
                                    "interestTypes": res["interestTypes"], "evidence": res["evidence"],
                                    "validForTitle": True, "planningHistory": []})
        self.nl_save(key, rec)

    def nl_contents(self, key):
        """콘텐츠 추천 (실패하면 화면에서 제목을 다시 만들듯 제목부터 다시, 최대 3라운드)."""
        from backend.app.newsletter_content import InitialRequest, TitlePlan
        for round_no in range(1, 4):
            rec = self.nl[key]
            gen = rec["titleGeneration"]
            try:
                res = self.ai_call(f"{key} 콘텐츠 추천", self.m.content.content_recommend, InitialRequest(
                    title=rec["title"], keywords=rec["keywords"],
                    titlePlan=TitlePlan(validForTitle=True, usedKeywords=gen["usedKeywords"], editorialAngle=gen["editorialAngle"], evidence=gen["evidence"])),
                    tries=2)
                if not [o for o in res["recommendations"] if 2 <= len(o["ids"]) <= 3]:
                    raise BuildError(f"{key}: 추천된 콘텐츠 조합이 없어요 (status {res.get('status')}).")
                break
            except BuildError as e:
                if round_no == 3:
                    raise
                self.log(f"      · {e} → 제목을 다시 만들어 이어서 ({round_no}/3)")
                self.nl_title(key)
        rec.update(
            contentConfirmed=True, wizardStep=3,
            contentRecommendation={k: res[k] for k in ("status", "title", "keywords", "asOfDate", "sourceFingerprint", "titleAnalysis", "candidates",
                                                       "recommendations", "upcomingEventStatus", "model", "structuralCombinationCount", "diversityStatus") if k in res})
        self.nl_pick(key, [o for o in res["recommendations"] if 2 <= len(o["ids"]) <= 3][0]["ids"])

    def nl_pick(self, key, ids):
        """콘텐츠 조합을 고름 (글 / 예정 행사로 나눠 저장)."""
        rec = self.nl[key]
        kinds = {c["id"]: c["type"] for c in rec["contentRecommendation"]["candidates"]}
        rec.update(publicationIds=[i for i in ids if kinds.get(i) != "event"], upcomingEventIds=[i for i in ids if kinds.get(i) == "event"])
        self.nl_save(key, rec)

    def nl_copy(self, key):
        """원고 생성 (실패하면 추천된 다른 조합으로 바꿔 다시)."""
        from backend.app.newsletter_copy import CopyRequest, SelectedContent
        options = [o["ids"] for o in self.nl[key]["contentRecommendation"]["recommendations"] if 2 <= len(o["ids"]) <= 3]
        res = None
        for n, ids in enumerate(options, 1):
            if n > 1:
                self.nl_pick(key, ids)
            rec = self.nl[key]
            gen = rec["titleGeneration"]
            candidates = {c["id"]: c for c in rec["contentRecommendation"]["candidates"]}
            try:
                res = self.ai_call(f"{key} 원고", self.m.copy.newsletter_copy, CopyRequest(
                    title=rec["title"], issue=rec["issue"], keywords=rec["keywords"], usedKeywords=gen["usedKeywords"], editorialAngle=gen["editorialAngle"],
                    selectedContents=[SelectedContent(id=i, type=candidates[i]["type"], relevanceReason=candidates[i].get("reason", ""),
                                                      usageAngle=candidates[i].get("usageAngle", "")) for i in ids]), tries=2)
                break
            except BuildError as e:
                if n == len(options):
                    raise
                self.log(f"      · {e} → 다른 콘텐츠 조합으로 ({n}/{len(options)})")
        blocks = [{"publicationId": c["id"], "title": c["title"],
                   "intro": f"{c['copy']}\n\n행사 일정: {c['date']}" if c["type"] == "event" and c.get("date") else c["copy"]} for c in res["contents"]]
        body = "\n\n".join(p for p in [res["intro"], *[f"## {b['title']}\n{b['intro']}\n{c['url']}".rstrip() for b, c in zip(blocks, res["contents"])], res["closing"]] if p)
        rec.update(intro=res["intro"], copyBlocks=blocks, closing=res["closing"], body=body, wizardStep=5,
                   subject=f"[이음러닝 {rec['issue'].removesuffix('호')}] {rec['title']}",
                   copyGeneration={k: res[k] for k in ("title", "issue", "sourceFingerprint", "editorialMessage", "readerQuestion", "storyFlow", "contentRoles", "model")}
                   | {"contentIds": res["contentIds"]},
                   copyReviewRequired=False, copyConfirmed=True, mailReviewConfirmed=True)
        self.nl_save(key, rec)

    def nl_status(self, key, status, history, mode, scheduled=None):
        rec = self.nl[key]
        rec.update(status=status, approvalMode=mode, wizardStep=6, history=[*rec["history"], history])
        if scheduled:
            rec.update(scheduledDate=scheduled[0], scheduledTime=scheduled[1])
        self.nl_save(key, rec)

    # -- 문의 -----------------------------------------------------------------
    def inquiry_text(self, inquiry_id):
        """문의별 답변 본문 (고객·행사·동의 여부는 DB 값으로 채움)."""
        r = self.inquiry(inquiry_id)
        sig = self.signature()
        name, title = r["name"] or "", r["title"] or ""
        event = self.one("SELECT event_name FROM events WHERE event_id = ?", r["event_id"])["event_name"] if r["event_id"] else ""
        survey = self.rows("SELECT survey_url, slides_url FROM event_mail_settings WHERE event_id = ?", r["event_id"])
        survey_url = survey[0]["survey_url"] if survey else ""
        slides_url = survey[0]["slides_url"] if survey else ""
        consent = (self.rows("SELECT consent FROM customers WHERE email = ?", r["email"]) or [{}])[0].get("consent")
        texts = {
            "R11": ["문의해 주신 다음 세미나는 아직 일정이 확정되지 않았습니다.",
                    "일정이 정해지면 신청 안내 메일과 뉴스레터로 가장 먼저 알려 드리겠습니다."],
            "R15": [f"{event} 참석 확인서는 참석 명단을 확인한 뒤 PDF 파일로 발급해 드리고 있습니다.",
                    "사내 교육 이수 등록에 필요한 성명, 소속, 제출 문서명을 이 메일에 회신해 주시면 확인되는 대로 보내 드리겠습니다."],
            "R04": ["요청하신 회사 소개서를 첨부해 드립니다.",
                    "1년 과정 운영 비용은 인원, 과정 구성, 진행 방식에 따라 달라져 범위만 먼저 말씀드리기 어렵습니다. "
                    "영업 담당자가 필요한 조건을 여쭙고 보고용 견적을 따로 보내 드리도록 전달해 두었습니다."],
            "R07": [f"{event} 발표 자료는 아래 링크에서 다시 받아 보실 수 있습니다.", slides_url,
                    "링크가 계속 열리지 않으면 회신 주세요. PDF 파일로 보내 드리겠습니다."],
            "R12": ["다음 행사 일정은 아직 확정되지 않았습니다.",
                    "일정이 정해지면 신청 안내 메일로 가장 먼저 알려 드리겠습니다."],
            "R13": [f"{event} 만족도 설문은 아래 링크에서 응답하실 수 있습니다.", survey_url,
                    "행사 후 보내 드린 감사 메일 하단에도 같은 링크가 있습니다."],
            "R10": self.newsletter_reply("글에 나온 사례 보고서"),
            "R19": ["메일 주소는 행사 신청 때 직접 입력해 주신 정보입니다.",
                    ("신청서의 마케팅 수신 동의 항목에 동의로 기록되어 있어 행사 안내와 후속 안내 메일을 보내 드렸습니다. "
                     "더 이상 받고 싶지 않으시면 회신 한 통이면 바로 수신을 중단하겠습니다." if consent == "Y" else
                     "확인해 보니 마케팅 수신 동의 기록이 확인되지 않습니다. 불편을 드려 죄송하며, 앞으로 마케팅 메일 수신 대상에서 제외하겠습니다.")],
        }
        return mail_text(name, title, texts[inquiry_id], sig)

    def newsletter_reply(self, what):
        """뉴스레터에 답한 문의의 답변: 그 문의가 답한 호(8월호) 이름과 발송일을 그대로 씀."""
        rec = self.nl.get("8월호")
        if not rec:
            raise BuildError("8월호가 아직 만들어지지 않았어요. 문의 처리보다 먼저 만들어야 해요.")
        first = rec["copyBlocks"][0]
        lines = rec["body"].split("\n")
        link = next((line for line in lines[lines.index(f"## {first['title']}") + 1:] if line.startswith("http")), "")
        sent = rec["sentAt"][:10]
        return [f"{int(sent[5:7])}월 {int(sent[8:10])}일에 보내 드린 {rec['issue']} 뉴스레터를 보고 문의해 주셨습니다.",
                f"{what}의 원문 파일은 따로 공개된 자료가 아니라, 공개해도 되는지 확인한 뒤 가능한 범위에서 별도로 안내드리겠습니다. 우선 뉴스레터에 소개한 글 「{first['title']}」의 링크를 다시 보내 드립니다.",
                link]

    def inquiry_review(self, inquiry_id, text=None, attachments=None):
        from backend.app.inquiries import DraftBody
        text = text or self.inquiry_text(inquiry_id)
        self.call(f"{inquiry_id} 검토 요청", self.m.inquiries.request_review, inquiry_id, DraftBody(draft=text, attachments=attachments or []))
        return text

    def inquiry_send(self, inquiry_id, text, attachments=None):
        from backend.app.inquiries import DraftBody
        self.call(f"{inquiry_id} 승인 후 발송", self.m.inquiries.send_answer, inquiry_id, DraftBody(draft=text, attachments=attachments or []))

    def inquiry_request(self, inquiry_id, dept, due, ask):
        from backend.app.inquiries import DepartmentRequestBody, RequestItem
        self.call(f"{inquiry_id} 부서 확인 요청", self.m.inquiries.send_department_request, inquiry_id,
                  DepartmentRequestBody(items=[RequestItem(department=dept, ask=ask)], dueDate=due))

    def request_of(self, inquiry_id):
        return self.one("SELECT request_id FROM department_requests WHERE inquiry_id = ? ORDER BY request_id", inquiry_id)["request_id"]

    # -- 부서 요청함 -----------------------------------------------------------
    def reply(self, request_id, **kw):
        from backend.app.department_requests import ReplyBody
        self.call(f"{request_id} 회신", self.m.requests.reply_request, request_id, ReplyBody(**kw))

    def reply_wave(self, event_id, dept, count, spec):
        """맞춤 메일 요청(행사·부서) 중 확인중인 것을 요청 번호 순으로 count 건 회신. spec 은 ReplyBody 인자 (contactedAt 은 오늘)."""
        today = self.m.conn.today().isoformat()
        found = [q for q in self.sync_requests() if q["status"] == "checking" and q["origin"] == "맞춤 메일"
                 and q["caseId"].split("-")[1] == event_id and q["department"] == dept and q["id"] not in self.used_requests]
        if len(found) < count:
            raise BuildError(f"{event_id} {dept} 요청이 {len(found)}건뿐이라 {count}건을 회신할 수 없어요.")
        for q in sorted(found, key=lambda q: q["id"])[:count]:
            self.used_requests.add(q["id"])
            kw = dict(spec)
            if kw.get("mode") == "direct":
                kw["contactedAt"] = today
            self.reply(q["id"], **kw)
            if kw.get("result") == "안내 완료":
                self.done_cases.setdefault(event_id, []).append(q["caseId"])

    def confirm_done(self, event_id):
        for case_id in self.done_cases.get(event_id, []):
            self.call(f"{case_id} 확인 완료", self.m.replies.confirm_case, case_id)

    # -- 맞춤 콘텐츠 -----------------------------------------------------------
    def content_drafts(self):
        """9/24 추천(이번 회차 1편, 제외 사유 없음) 중 앞 3명: 2건 검토 완료 · 1건 예약 (프론트 createContentDraft 와 같은 문안)."""
        from backend.app.personal_content_drafts import ContentMailDraft, SaveDrafts
        data = self.call("맞춤 콘텐츠 추천", self.m.pcontent.personal_content)
        pubs = {p["id"]: p for p in data["publications"]}
        found = sorted([x for rows in data["recommendations"].values() for x in rows if x.get("primary") and not x.get("excludedReason")],
                       key=lambda x: (x["publicationId"], x["customer"]["id"]))
        newest = max(found, key=lambda x: pubs[x["publicationId"]]["publishedAt"])["publicationId"]
        picked = [x for x in found if x["publicationId"] == newest][:3]
        if len(picked) < 3:
            picked = found[:3]
        drafts = []
        for i, x in enumerate(picked):
            drafts.append(self.content_draft(x, pubs[x["publicationId"]], data.get("signature", ""), i))
        self.call("맞춤 콘텐츠 저장", self.m.drafts.save_drafts, SaveDrafts(drafts=[ContentMailDraft(**d) for d in drafts]))
        return picked

    def content_draft(self, rec, pub, signature, index):
        c = rec["customer"]
        who = f"{c.get('name') or '고객'} {c['title'] + '님' if c.get('title') else '님'}".replace(" 님", "님")
        note = pub.get("note") or {}
        why = "관심 가지실 만한 글이 있어 보내 드립니다."
        if rec["type"] == "R01":
            why = "남겨 주신 질문과 이어지는 글이 있어 보내 드립니다."
        elif rec["type"] == "R02":
            why = "지난 설문에서 듣고 싶은 주제로 골라 주셔서 보내 드립니다."
        elif rec["type"] == "R03":
            why = "지난 설문에서 AI 교육 도입을 검토하고 있다고 답해 주셔서, 도움이 될 만한 글을 보내 드립니다."
        elif rec["type"] == "R04":
            why = "지난번 나눠 주신 이야기와 이어지는 내용이라 보내 드립니다."
        middle = f"{note['scene']}\n\n{note['key_point']} {note.get('closing', '')}".strip() + f"\n\n{why}" if note.get("scene") and note.get("key_point") else why
        body = (f"{who}, 안녕하세요. 이음러닝 마케팅본부장 한서윤입니다.\n\n{middle}\n\n{pub['title']}\n{pub['link']}\n\n감사합니다.\n\n이음러닝 한서윤 드림"
                + (f"\n\n{signature.strip()}" if signature.strip() else ""))
        draft = dict(recommendationId=rec["id"], sender="이음러닝 마케팅본부장 한서윤", subject=f"[이음러닝] {note.get('subject') or pub['title']}",
                     body=body, status="review", reviewed=True, excluded=False)
        if index == 2:
            draft.update(status="scheduled", scheduledAt="2026-09-25 10:00")
        return draft

    # -- 행사 성과 ---------------------------------------------------------------
    def analyze_surveys(self, event_ids):
        for event_id in event_ids:
            self.call(f"{event_id} 설문 분석", self.m.auto_analysis.survey_analysis_start, event_id)
            self.m.auto_analysis.wait_idle(3600)
            status = self.call(f"{event_id} 설문 분석 상태", self.m.auto_analysis.survey_analysis_status, event_id)
            if (status.get("job") or {}).get("status") != "completed":
                raise BuildError(f"{event_id} 설문 분석이 끝나지 않았어요: {status}")


# ---------------------------------------------------------------------------
# 일정: 시간 순서대로 (Plan 이 정렬해서 실행)
# ---------------------------------------------------------------------------

NEWSLETTERS = [  # (키, 호, 키워드, 만든 날, 제목, 콘텐츠, 원고, 검토 요청, 발송·예약)
    ("7월호", "2026년 7월호", ["AI 전환 로드맵", "AI 도입 우선순위", "경영진"], "2026-07-27", "2026-07-28", "2026-07-29"),
    ("8월호", "2026년 8월호", ["교육 효과 측정", "경영진 보고용 지표", "교육 전후 차이"], "2026-08-24", "2026-08-25", "2026-08-27"),
    ("9월호", "2026년 9월호", ["생성형 AI 보안", "사용 규정", "사내 자료"], "2026-09-17", "2026-09-18", "2026-09-22"),
    ("10월호", "2026년 10월호", ["개발자 채용 평가", "코딩 테스트", "경력직"], "2026-09-24", "2026-09-24", "2026-09-24"),
]


def schedule(d):
    p = Plan()
    # 감사 메일 E03 (행사 8/13 → 기한 8/14 12:00 전에 발송). E05 는 기한이 지났지만 발송하지 않음, E06 은 작성 대기 그대로
    p.add("2026-08-14", "10:00", "감사 메일 E03 승인·발송", lambda: d.thanks_send("E03"))

    # 맞춤 메일 E03 (행사 8/13 → 목표 8/18, 기한 8/20): 8/18 전부 승인, 8/19 발송 → 영업·부서 요청 생성(기한 8/24)
    p.add("2026-08-18", "15:00", "맞춤 메일 E03 승인", lambda: d.pm_approve("E03"))
    p.add("2026-08-19", "10:00", "맞춤 메일 E03 발송", lambda: d.pm_send("E03"))
    # E05 (행사 9/10 → 목표 9/15): 10명만 승인, 나머지는 검토 대기, 발송 안 함
    p.add("2026-09-15", "15:00", "맞춤 메일 E05 일부 승인", lambda: d.pm_approve("E05", limit=10))

    # 기록상 발송된 행사(E01·E02·E04)의 부서 요청은 기록일에 조회하면 생김
    for day, event in (("2026-07-16", "E01"), ("2026-07-30", "E02"), ("2026-09-03", "E04")):
        p.add(day, "09:30", f"{event} 맞춤 메일 부서 요청 생성", d.sync_requests)

    # 부서 요청함 회신 (맞춤 메일 요청). 영업 직접 연락: 안내 완료 4 · 추가 진행 예정 2 · 연락 안 닿음 1, 마케팅 3
    sales_done = lambda memo: dict(mode="direct", result="안내 완료", memo=memo)
    waves = [
        ("2026-07-17", "11:00", "E01", "영업", 1, sales_done("전화로 문의 내용을 안내했고 추가 요청은 없음.")),
        ("2026-07-17", "14:00", "E01", "마케팅", 1, sales_done("메일로 관련 발행 글 링크를 안내함.")),
        ("2026-07-20", "10:30", "E01", "영업", 1, dict(mode="direct", result="추가 진행 예정", memo="견적 요청을 받았고 견적서를 메일로 보내기로 함.")),
        ("2026-07-20", "15:00", "E01", "영업", 1, sales_done("과정 소개 자료를 메일로 전달함.")),
        ("2026-08-03", "10:30", "E02", "영업", 1, sales_done("과정 구성과 일정을 전화로 안내함.")),
        ("2026-08-03", "14:00", "E02", "마케팅", 1, sales_done("메일로 관련 발행 글을 안내함.")),
        ("2026-08-20", "11:00", "E03", "영업", 1, dict(mode="direct", result="추가 진행 예정", memo="도입 상담 일정을 다음 주로 잡기로 함.")),
        ("2026-08-21", "11:00", "E03", "영업", 1, dict(mode="direct", result="연락 안 닿음", memo="전화 2회 시도, 부재중 메시지를 남김. 메일로 안내가 필요함.")),
        ("2026-09-04", "10:30", "E04", "영업", 1, sales_done("문의 내용을 전화로 안내함.")),
        ("2026-09-07", "11:00", "E04", "마케팅", 1, dict(mode="marketing", text="문의하신 내용은 교육 과정 소개 자료의 해당 장에 정리되어 있습니다. 해당 자료 링크를 고객 답변에 함께 넣어 주세요.")),
    ]
    for day, hhmm, event, dept, count, spec in waves:
        p.add(day, hhmm, f"{event} {dept} 요청 {count}건 회신 ({spec.get('result') or '마케팅 팀에 회신'})",
              lambda event=event, dept=dept, count=count, spec=spec: d.reply_wave(event, dept, count, spec))
    # 직접 연락으로 끝난 맞춤 메일 건 중 E01·E02 안내 완료 건은 확인 완료
    p.add("2026-07-21", "10:00", "E01 안내 완료 건 확인 완료", lambda: d.confirm_done("E01"))
    p.add("2026-08-04", "10:00", "E02 안내 완료 건 확인 완료", lambda: d.confirm_done("E02"))

    # 뉴스레터 (키워드 → 제목 → 콘텐츠 → 원고 → 검토 요청 → 발송·예약)
    for key, issue, keywords, start, mid, review in NEWSLETTERS:
        p.add(start, "10:00", f"{issue} 만들기", lambda key=key, issue=issue, kw=keywords: d.nl_start(key, issue, kw))
        p.add(start, "10:20", f"{issue} 제목", lambda key=key: d.nl_title(key))
        p.add(mid, "13:00", f"{issue} 콘텐츠 추천", lambda key=key: d.nl_contents(key))
        p.add(mid, "14:00", f"{issue} 원고", lambda key=key: d.nl_copy(key))
        p.add(review, "15:00" if key != "10월호" else "16:00", f"{issue} 검토 요청",
              lambda key=key: d.nl_status(key, "review", "상급자 검토 요청", "review"))
    p.add("2026-07-30", "08:00", "7월호 발송 완료", lambda: d.nl_status("7월호", "sent", "모의 발송 완료", "send"))
    p.add("2026-08-28", "08:00", "8월호 발송 완료", lambda: d.nl_status("8월호", "sent", "모의 발송 완료", "send"))
    p.add("2026-09-24", "11:00", "9월호 발송 예약(9/25 09:00)",
          lambda: d.nl_status("9월호", "scheduled", "예약 발송 승인 완료", "schedule", ("2026-09-25", "09:00")))

    # 문의: 답변 완료 6 · 검토 대기 2 · 부서 요청 3 (R03·R17 회신) · 나머지 미확인
    texts = {}
    for inquiry_id, review_day, send_day in INQUIRY_ANSWERS:
        attachments = [BROCHURE] if inquiry_id == "R04" else None
        p.add(review_day, "10:00", f"문의 {inquiry_id} 검토 요청",
              lambda i=inquiry_id, a=attachments: texts.__setitem__(i, d.inquiry_review(i, attachments=a)))
        p.add(send_day, "14:00", f"문의 {inquiry_id} 승인 후 발송",
              lambda i=inquiry_id, a=attachments: d.inquiry_send(i, texts[i], a))
    for inquiry_id, day in INQUIRY_REVIEW:
        p.add(day, "11:00", f"문의 {inquiry_id} 검토 요청", lambda i=inquiry_id: d.inquiry_review(i))
    for inquiry_id, day, dept, due, ask in INQUIRY_REQUESTS:
        p.add(day, "10:00", f"문의 {inquiry_id} → {dept} 부서 확인 요청",
              lambda i=inquiry_id, dept=dept, due=due, ask=ask: d.inquiry_request(i, dept, due, ask))
    p.add("2026-09-18", "10:00", "R03 영업 직접 연락 회신(추가 진행 예정)", lambda: d.reply(
        d.request_of("R03"), mode="direct", contactedAt="2026-09-18", result="추가 진행 예정",
        memo="비개발 직군 20명 기준 과정 구성안과 견적서를 메일로 보냈고, 다음 주 화요일 통화로 일정을 확정하기로 함."))
    p.add("2026-09-21", "10:00", "R17 교육 회신(마케팅 팀에 회신)", lambda: d.reply(
        d.request_of("R17"), mode="marketing",
        text="코딩 테스트에서 AI 사용을 허용하는 회사는 아직 소수입니다. 허용하는 경우에도 쓸 수 있는 범위를 사전에 공지하고, "
             "결과물보다 풀이 과정을 설명하게 하는 면접 단계를 함께 두는 방식이 많습니다. 개별 회사 사례는 공개하기 어렵습니다."))

    # 9/24: 맞춤 콘텐츠, 설문 분석, 마지막 동기화
    p.add("2026-09-24", "11:30", "맞춤 콘텐츠 검토 완료 2 · 예약 1", d.content_drafts)
    p.add("2026-09-24", "12:00", "설문 [분석하기] E01~E05", lambda: d.analyze_surveys(["E01", "E02", "E03", "E04", "E05"]))
    p.add("2026-09-24", "17:00", "마지막 동기화(홈·부서 요청)", lambda: (d.m.dashboard.dashboard(), d.sync_requests()))
    return p


# ---------------------------------------------------------------------------
# 날짜 순서 검사 (어긋나면 만들다 만 DB 를 남기지 않고 멈춤)
# ---------------------------------------------------------------------------

ORDER_CHECKS = [
    ("문의: 받은 날 ≤ 답변·갱신일 ≤ 기준일",
     "SELECT inquiry_id FROM inquiries WHERE substr(updated_at,1,10) < substr(received_at,1,10) OR substr(updated_at,1,10) > :today"),
    ("문의: 답변 발송일 ≥ 받은 날",
     "SELECT inquiry_id FROM inquiries WHERE answered_at IS NOT NULL AND (substr(answered_at,1,10) < substr(received_at,1,10) OR substr(answered_at,1,10) > :today)"),
    ("문의 주고받은 내용: 보낸 답변이 받은 날 뒤",
     "SELECT o.inquiry_id FROM inquiry_messages o JOIN inquiries i ON i.inquiry_id = o.inquiry_id "
     "WHERE o.direction = 'out' AND o.kind IN ('answer', 'interim') AND substr(o.sent_at,1,10) < substr(i.received_at,1,10)"),
    ("뉴스레터에 답한 문의: 뉴스레터 발송이 회신보다 앞",
     "SELECT i.inquiry_id FROM inquiries i JOIN inquiry_messages m ON m.inquiry_id = i.inquiry_id "
     "WHERE i.channel = '뉴스레터' AND m.direction = 'out' AND m.kind = 'newsletter' AND m.sent_at >= i.received_at"),
    ("부서 요청: 요청일 ≤ 회신일 ≤ 기준일",
     "SELECT request_id FROM department_requests WHERE replied_at IS NOT NULL AND (substr(replied_at,1,10) < substr(requested_at,1,10) OR substr(replied_at,1,10) > :today)"),
    ("부서 요청: 직접 연락한 날이 요청일 이후·기준일 이전",
     "SELECT request_id FROM department_requests WHERE contacted_at IS NOT NULL AND (contacted_at < substr(requested_at,1,10) OR contacted_at > :today)"),
    ("부서 요청: 끝낸 날 ≥ 회신일",
     "SELECT request_id FROM department_requests WHERE closed_at IS NOT NULL AND (substr(closed_at,1,10) < substr(replied_at,1,10) OR substr(closed_at,1,10) > :today)"),
    ("뉴스레터: 발송 완료는 기준일 이전, 예약은 기준일 이후",
     "SELECT id FROM newsletters WHERE historical = 0 AND ((status = 'sent' AND substr(sent_at,1,10) > :today) OR (status = 'scheduled' AND substr(scheduled_at,1,10) <= :today))"),
    ("승인·발송 기록: 행사일 이후·기준일 이전",
     "SELECT a.draft_id FROM mail_approvals a WHERE substr(a.approved_at,1,10) > :today"),
    ("맞춤 메일: 발송일은 행사일 뒤·기준일 이전",
     "SELECT d.event_id || d.email FROM personal_mail_drafts d JOIN events e ON e.event_id = d.event_id "
     "WHERE d.sent_at IS NOT NULL AND (substr(d.sent_at,1,10) <= e.event_date OR substr(d.sent_at,1,10) > :today)"),
]


def check_order(db, today=DEMO_DAY):
    con = sqlite3.connect(db)
    try:
        for label, sql in ORDER_CHECKS:
            bad = [r[0] for r in con.execute(sql, {"today": today})]
            if bad:
                raise BuildError(f"날짜 순서가 맞지 않아요 — {label}: {bad[:5]}{' …' if len(bad) > 5 else ''}")
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BuildError("PRAGMA integrity_check 가 ok 가 아니에요.")
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise BuildError("PRAGMA foreign_key_check 에 걸리는 행이 있어요.")
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 만들기
# ---------------------------------------------------------------------------

def copy_db(src, dst):
    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
        s.backup(d)


def build(db, folder, base=None, results=None, replies=None, log=print):
    """db 에 채운 기준본을 만듦. 돌려주는 값: {"ai_calls", "ai_seconds", "steps"}."""
    db, folder = Path(db).expanduser().resolve(), Path(folder).expanduser().resolve()
    if db.exists():
        raise BuildError(f"이미 있는 파일이에요: {db}\n덮어쓰지 않았어요. 지우거나 다른 경로를 지정해 주세요.")
    if base is not None:
        base = Path(base).expanduser().resolve()
        if not base.exists():
            raise BuildError(f"--base 파일이 없어요: {base}")
    tmp = db.with_name(db.name + ".build-tmp")
    tmp.unlink(missing_ok=True)
    started = time.time()
    steps, stats = [], {"calls": 0, "seconds": 0.0}
    try:
        if base is None:
            log("1/2 업로드만 한 기준본 만들기 (build_base)")
            kwargs = {k: v for k, v in (("results", results), ("replies", replies)) if v}
            base_stats = build_base.build(tmp, folder, build_base.DEFAULT_TODAY, (), log=log, **kwargs)
            stats_base = (base_stats["ai_calls"], base_stats["ai_seconds"])
        else:
            tmp.parent.mkdir(parents=True, exist_ok=True)
            copy_db(base, tmp)
            stats_base = (0, 0.0)
            log(f"1/2 업로드만 한 기준본을 복사했어요: {base.name}")
        os.environ["DB_PATH"] = str(tmp)
        os.environ["DEMO_TODAY"] = DEMO_DAY
        install_clock()
        install_catalog_date()
        build_base._count_ai_calls(stats)
        demo = Demo(log)
        log("2/2 처리 재현 (시간 순서대로)")
        for day, hhmm, label, fn in schedule(demo).ordered():
            at(day, hhmm)
            before = (stats["calls"], stats["seconds"], time.time())
            fn()
            demo.m.auto_analysis.wait_idle(3600)
            calls, secs = stats["calls"] - before[0], stats["seconds"] - before[1]
            ai = f" · AI {calls}회 {secs:.0f}초" if calls else ""
            steps.append(label)
            log(f"  ✓ {day} {hhmm} {label} ({time.time() - before[2]:.0f}초{ai})")
        at(DEMO_DAY, "23:00")
        check_order(tmp)
        log("  ✓ 날짜 순서·integrity_check")
        os.replace(tmp, db)
    except BaseException:
        try:
            from backend.app import auto_analysis
            auto_analysis.wait_idle(60)
        except Exception:
            pass
        tmp.unlink(missing_ok=True)
        raise
    finally:
        tmp.unlink(missing_ok=True)
        tmp.with_name(tmp.name + ".build-tmp").unlink(missing_ok=True)
    log(f"끝: {db} ({time.time() - started:.0f}초)")
    log(f"AI 호출 (처리 재현) {stats['calls']}회 · {stats['seconds']:.0f}초"
        + (f" / (업로드만 한 기준본) {stats_base[0]}회 · {stats_base[1]:.0f}초" if stats_base[0] else ""))
    return {"ai_calls": stats["calls"], "ai_seconds": stats["seconds"], "steps": steps}


def main(argv=None):
    ap = argparse.ArgumentParser(description="시연 기준본 만들기 (업로드 + 일부 처리한 상태)")
    ap.add_argument("--db", required=True, help="만들 DB 파일 경로 (이미 있으면 거부)")
    ap.add_argument("--in", dest="folder", default=str(ROOT / "data" / "raw"), help="엑셀 폴더 (기본 data/raw. --base 가 있으면 안 씀)")
    ap.add_argument("--base", help="build_base 로 만든 DB (복사해서 시작. 없으면 build_base 를 먼저 돌림)")
    ap.add_argument("--results", help="회신 분류 결과 JSON (기본 out/reply_results.json)")
    ap.add_argument("--replies", help="회신 원본 JSON (기본 data/test/test_replies.json)")
    a = ap.parse_args(argv)
    try:
        build(a.db, a.folder, a.base, a.results, a.replies)
    except BuildError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
