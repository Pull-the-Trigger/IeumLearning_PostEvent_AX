"use client";

/** 부서 회신 모아보기 (마케팅이 보는 화면). 문의 하나 = 카드 하나. 예시 데이터 — components/inquiry-flow-provider.tsx */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes, InquiryFilterBar, StarName, matchesQuery } from "@/components/inquiry-common";
import { useInquiryFlow } from "@/components/inquiry-flow-provider";
import { PageHeader } from "@/components/page-header";
import { StatusText } from "@/components/status-text";
import {
  CASE_STATUS_LABEL, EMPTY_PERIOD, REPLY_MODE_LABEL, activeRequests, inPeriod, isPeriodSet, caseStatus, directSummary, md, needsMailAnswer, requestOverdue,
  type CaseStatus, type CaseSubject, type DepartmentRequest, type Period,
} from "@/lib/inquiry-data";

const STATUS_CHIPS: CaseStatus[] = ["waiting", "reflect", "done"];
type CaseCard = { id: string; subject?: CaseSubject; requests: DepartmentRequest[]; active: DepartmentRequest[]; status: CaseStatus; overdue: boolean; isInquiry: boolean; lastSent: string; firstSent: string };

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

  const hasFilter = status !== "all" || Boolean(query) || overdueOnly || isPeriodSet(period);
  const resetFilters = () => { setStatus("all"); setQuery(""); setOverdueOnly(false); setPeriod(EMPTY_PERIOD); };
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
      active={status} onChip={setStatus} query={query} onQuery={setQuery} period={period} onPeriod={setPeriod} periodBasis="요청일 기준 (처음 요청을 보낸 날)" overdueOnly={overdueOnly} onOverdueOnly={setOverdueOnly} overdueCount={overdueCount} onReset={resetFilters} canReset={hasFilter} />

    {filtered.length === 0 ? <section className="mail-card"><EmptyState message={cards.length ? "조건에 맞는 문의가 없어요. 필터를 바꿔 보세요." : "부서 확인 요청을 보낸 문의가 없어요. 문의 답변에서 [부서 확인 요청]을 보내면 여기에 모여요."} /></section>
      : <div className="inquiry-case-list">{filtered.map((card) => <CaseCardView key={card.id} card={card} focused={card.id === focusId} focusRef={card.id === focusId ? focusRef : undefined} />)}</div>}
  </div>;
}

type ReqTone = "is-complete" | "is-danger" | "is-muted";
/** 부서 요청 상태: 회신 완료=초록, 기한 지남=빨강, 확인중·이관됨=회색 */
function reqState(item: DepartmentRequest): { tone: ReqTone; short: string; full: string } {
  if (item.status === "transferred") return { tone: "is-muted", short: "이관됨", full: `이관됨 → ${item.transferredTo}` };
  if (item.status === "replied") return { tone: "is-complete", short: `회신 완료 ${md(item.repliedAt)}`, full: `회신 완료 ${md(item.repliedAt)}` };
  if (requestOverdue(item)) return { tone: "is-danger", short: `기한 지남 ${md(item.dueDate)}`, full: "기한 지남" };
  return { tone: "is-muted", short: `확인중 · 기한 ${md(item.dueDate)}`, full: "확인중" };
}

function CaseCardView({ card, focused, focusRef }: { card: CaseCard; focused: boolean; focusRef?: React.RefObject<HTMLElement | null> }) {
  const flow = useInquiryFlow();
  const { subject } = card;
  // 처음: 반영 필요 카드와 ?case= 로 들어온 카드는 펼침, 나머지는 접힘
  const [open, setOpen] = useState(() => card.status === "reflect" || focused);
  const replied = card.active.filter((item) => item.status === "replied").length;
  const mailAnswer = needsMailAnswer(card.active);
  const closure = flow.closures[card.id];
  const receivedAt = flow.inquiryOf(card.id)?.receivedAt;
  const bodyId = `case-body-${card.id}`;
  // 카드 머리를 누르면 펼침/접힘 (링크·버튼은 제외)
  const onHeadClick = (event: React.MouseEvent) => { if (!(event.target as HTMLElement).closest("a, button")) setOpen((value) => !value); };
  return <article ref={focusRef} className={`mail-card inquiry-case-card ${card.status === "reflect" ? "is-reflect" : ""} ${focused ? "is-focus" : ""}`} aria-label={subject ? `${subject.name} 문의` : "문의"}>
    <header className="inquiry-case-head" onClick={onHeadClick}>
      <button type="button" className="inquiry-case-toggle" aria-expanded={open} aria-controls={bodyId} aria-label={open ? "접기" : "펼치기"} onClick={() => setOpen((value) => !value)}>{open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</button>
      <div className="inquiry-case-main">
        <p className="inquiry-case-who"><strong>{subject ? <StarName name={subject.name} title={subject.title} /> : "—"}{subject?.title ? ` ${subject.title}` : ""}</strong><span>{[subject?.company, subject?.channel].filter(Boolean).join(" · ")}</span></p>
        <p className="inquiry-case-summary">{card.requests.map((item, index) => {
          const state = reqState(item);
          return <span key={item.id}>{index > 0 && " · "}<strong>{item.department}</strong> <em className={`inquiry-req-state ${state.tone}`}>{state.short}</em></span>;
        })}</p>
      </div>
      <div className="inquiry-case-side">
        {card.status === "done"
          ? <StatusText tone="complete">{closure?.kind === "direct" ? "부서 직접 연락" : "답변에 반영함"} {md(closure?.at)}</StatusText>
          : <span className="inquiry-case-progress">부서 회신 <strong>{replied}</strong>/<strong>{card.active.length}</strong></span>}
        {card.isInquiry && <Link className="text-button" href={`/requests/replies?id=${encodeURIComponent(card.id)}`}>문의 보기 ›</Link>}
        {card.status === "reflect" && (mailAnswer
          ? <button type="button" className="secondary-button" onClick={() => flow.reflectCase(card.id)}>답변에 반영</button>
          : <button type="button" className="secondary-button" onClick={() => flow.closeCase(card.id)}>답변 완료</button>)}
      </div>
    </header>
    {open && <div className="inquiry-case-body" id={bodyId}>
      <p className="inquiry-case-label">고객 문의{receivedAt ? ` · ${md(receivedAt)} 접수` : ""}</p>
      <blockquote className="inquiry-case-quote">{subject?.body ?? "—"}</blockquote>
      <p className="inquiry-case-label">부서 회신</p>
      <table className="inquiry-case-table">
        <thead><tr><th>부서</th><th>요청·회신</th><th>기한</th><th>상태</th></tr></thead>
        <tbody>{card.requests.map((item) => {
          const state = reqState(item);
          return <tr key={item.id}>
            <td><strong>{item.department}</strong></td>
            <td><p>요청: {item.ask}</p>{item.reply && <p>회신: {REPLY_MODE_LABEL[item.reply.mode]} · {replyText(item)}</p>}</td>
            <td className={requestOverdue(item) ? "is-danger" : ""}>{md(item.dueDate)}</td>
            <td><span className={`inquiry-req-state ${state.tone}`}>{state.full}</span></td>
          </tr>;
        })}</tbody>
      </table>
    </div>}
  </article>;
}
