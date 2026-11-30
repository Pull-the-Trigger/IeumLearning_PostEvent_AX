"use client";

/** 부서 회신 모아보기 (마케팅이 보는 화면). 문의 하나 = 카드 하나. 예시 데이터 — components/inquiry-flow-provider.tsx */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes, InquiryFilterBar, StarName, matchesQuery } from "@/components/inquiry-common";
import { useInquiryFlow } from "@/components/inquiry-flow-provider";
import { PageHeader } from "@/components/page-header";
import {
  CASE_STATUS_LABEL, EMPTY_PERIOD, REPLY_MODE_LABEL, activeRequests, inPeriod, caseStatus, directSummary, md, needsMailAnswer, requestOverdue,
  type CaseStatus, type CaseSubject, type DepartmentRequest, type Period,
} from "@/lib/inquiry-data";

const STATUS_CHIPS: CaseStatus[] = ["waiting", "reflect", "done"];
type CaseCard = { id: string; subject?: CaseSubject; requests: DepartmentRequest[]; active: DepartmentRequest[]; status: CaseStatus; overdue: boolean; isInquiry: boolean; lastSent: string; firstSent: string };

function firstLine(text: string) { return text.split("\n").find((line) => line.trim()) ?? ""; }
function replyText(request: DepartmentRequest) {
  const reply = request.reply;
  if (!reply) return "";
  return reply.mode === "marketing" ? reply.text : directSummary(reply);
}

export function DepartmentRepliesPage() {
  const flow = useInquiryFlow();
  const focusId = useSearchParams().get("case");
  const [status, setStatus] = useState<CaseStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [period, setPeriod] = useState<Period>(EMPTY_PERIOD);
  const focusRef = useRef<HTMLElement>(null);

  const caseIds = [...new Set(flow.requests.map((item) => item.caseId))];
  const cards: CaseCard[] = caseIds.map((id) => {
    const requests = flow.requestsOf(id);
    const active = activeRequests(requests);
    const cardStatus = caseStatus(requests, Boolean(flow.closures[id]));
    return { id, subject: flow.subjectOf(id), requests, active, status: cardStatus, overdue: cardStatus !== "done" && active.some((item) => requestOverdue(item)), isInquiry: Boolean(flow.inquiryOf(id)), lastSent: requests.reduce((max, item) => item.sentAt > max ? item.sentAt : max, ""), firstSent: requests.reduce((min, item) => !min || item.sentAt < min ? item.sentAt : min, "") };
  }).sort((a, b) => b.lastSent.localeCompare(a.lastSent));
  const count = (key: CaseStatus) => cards.filter((card) => card.status === key).length;
  const overdueCount = cards.filter((card) => card.overdue).length;
  const filtered = cards.filter((card) => (status === "all" || card.status === status) && (!overdueOnly || card.overdue) && inPeriod(card.firstSent, period)
    && matchesQuery(query, card.subject?.name, card.subject?.title, card.subject?.email, card.subject?.company, card.subject?.body, ...card.active.map((item) => `${item.ask} ${replyText(item)}`)));

  useEffect(() => { focusRef.current?.scrollIntoView({ block: "center" }); }, []);

  return <div className="mail-page inquiry-page department-replies-page">
    <PageHeader href="/requests/department-replies" badge="예시 데이터" />
    <CountBoxes items={[
      { label: "회신 대기", count: count("waiting"), tone: "pending" },
      { label: "반영 필요", count: count("reflect") },
      { label: "완료", count: count("done"), tone: "complete" },
      { label: "기한 지남", count: overdueCount, tone: "danger" },
    ]} />
    <InquiryFilterBar
      chips={[{ key: "all" as const, label: "전체", count: cards.length }, ...STATUS_CHIPS.map((key) => ({ key, label: CASE_STATUS_LABEL[key], count: count(key) }))]}
      active={status} onChip={setStatus} query={query} onQuery={setQuery} period={period} onPeriod={setPeriod} periodBasis="요청일 기준 (처음 요청을 보낸 날)" overdueOnly={overdueOnly} onOverdueOnly={setOverdueOnly} overdueCount={overdueCount} />

    {filtered.length === 0 ? <section className="mail-card"><EmptyState message={cards.length ? "조건에 맞는 문의가 없어요. 필터를 바꿔 보세요." : "부서 확인 요청을 보낸 문의가 없어요. 문의 답변에서 [부서 확인 요청]을 보내면 여기에 모여요."} /></section>
      : <div className="inquiry-case-list">{filtered.map((card) => <CaseCardView key={card.id} card={card} focused={card.id === focusId} focusRef={card.id === focusId ? focusRef : undefined} />)}</div>}
  </div>;
}

function CaseCardView({ card, focused, focusRef }: { card: CaseCard; focused: boolean; focusRef?: React.RefObject<HTMLElement | null> }) {
  const flow = useInquiryFlow();
  const { subject } = card;
  const replied = card.active.filter((item) => item.status === "replied").length;
  const mailAnswer = needsMailAnswer(card.active);
  return <article ref={focusRef} className={`mail-card inquiry-case-card ${focused ? "is-focus" : ""}`} aria-label={subject ? `${subject.name} 문의` : "문의"}>
    <header className="inquiry-case-head">
      <div>
        <p className="inquiry-case-who"><strong>{subject ? <StarName name={subject.name} title={subject.title} /> : "—"}</strong><span>{[subject?.company, subject?.channel].filter(Boolean).join(" · ")}</span></p>
        <p className="inquiry-case-text">{subject ? firstLine(subject.body) : ""}</p>
      </div>
      {card.status === "done" ? <span className="inquiry-req-state is-complete">{flow.closures[card.id]?.kind === "direct" ? "부서 직접 연락" : "답변에 반영함"} {md(flow.closures[card.id]?.at)}</span> : <span className="inquiry-req-state is-muted">회신 {replied}/{card.active.length}</span>}
    </header>
    <ul className="inquiry-case-rows">{card.active.map((item) => <li key={item.id}>
      <strong>{item.department}</strong>
      <span>{item.reply ? <><em>{REPLY_MODE_LABEL[item.reply.mode]} ·</em> {replyText(item)}</> : <em>{item.ask}</em>}</span>
      {item.status === "replied" ? <b className="inquiry-req-state is-complete">회신 완료 {md(item.repliedAt)}</b>
        : requestOverdue(item) ? <b className="inquiry-req-state is-danger">기한 지남 ({md(item.dueDate)})</b>
          : <b className="inquiry-req-state is-muted">기한 {md(item.dueDate)}</b>}
    </li>)}</ul>
    {card.status === "reflect" && <div className="inquiry-case-actions">
      {mailAnswer
        ? <button type="button" className="secondary-button" onClick={() => flow.reflectCase(card.id)}>답변에 반영</button>
        : <button type="button" className="secondary-button" onClick={() => flow.closeCase(card.id)}>답변 완료</button>}
    </div>}
    {card.status === "done" && card.isInquiry && <div className="inquiry-case-actions"><Link className="text-button" href={`/requests/replies?inquiry=${encodeURIComponent(card.id)}`}>문의 답변에서 보기 ›</Link></div>}
  </article>;
}
