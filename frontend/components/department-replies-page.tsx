"use client";

/** 부서 회신 모아보기 (마케팅이 보는 화면). 문의 하나 = 카드 하나. 데이터·동작은 components/department-replies-flow.tsx (API, 안 되면 예시 데이터) */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes, InquiryFilterBar, StarName, matchesQuery } from "@/components/inquiry-common";
import { RepliesFlowProvider, useRepliesFlow } from "@/components/department-replies-flow";
import { PageHeader } from "@/components/page-header";
import { StatusText } from "@/components/status-text";
import type { ReplyCase, ReplyCaseRequest } from "@/lib/department-replies-api";
import {
  CASE_STATUS_LABEL, EMPTY_PERIOD, REPLY_MODE_LABEL, activeRequests, inPeriod, isPeriodSet, directSummary, md, requestOverdue,
  type CaseClosure, type CaseStatus, type DepartmentRequest, type Period,
} from "@/lib/inquiry-data";

const STATUS_CHIPS: CaseStatus[] = ["waiting", "reflect", "done"];
/** 끝난 뱃지 (초록): 답변에 반영 / 부서 직접 연락 / 확인 완료(맞춤 메일 건) */
const CLOSURE_LABEL: Record<CaseClosure["kind"], string> = { reflected: "답변에 반영함", direct: "부서 직접 연락", confirmed: "확인 완료" };

function replyText(request: DepartmentRequest) {
  const reply = request.reply;
  if (!reply) return "";
  return reply.mode === "marketing" ? reply.text : directSummary(reply);
}

/** 요청 기한 지남: API 값(백엔드 기준일), 예시 모드는 화면에서 계산 */
function reqOverdue(item: ReplyCaseRequest, today: string) { return item.overdue ?? requestOverdue(item, today); }

export function DepartmentRepliesPage() {
  return <RepliesFlowProvider><RepliesScreen /></RepliesFlowProvider>;
}

function RepliesScreen() {
  const flow = useRepliesFlow();
  const focusId = useSearchParams().get("case");
  const [status, setStatus] = useState<CaseStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [period, setPeriod] = useState<Period>(EMPTY_PERIOD);
  const focusRef = useRef<HTMLElement>(null);
  const loading = flow.mode === "loading";

  const hasFilter = status !== "all" || Boolean(query) || overdueOnly || isPeriodSet(period);
  const resetFilters = () => { setStatus("all"); setQuery(""); setOverdueOnly(false); setPeriod(EMPTY_PERIOD); };
  const cards = flow.cases;
  const count = (key: CaseStatus) => cards.filter((card) => card.status === key).length;
  const overdueCount = cards.filter((card) => card.overdue).length;
  const filtered = cards.filter((card) => (status === "all" || card.status === status) && (!overdueOnly || card.overdue) && inPeriod(card.firstSentAt, period)
    && matchesQuery(query, card.subject?.name, card.subject?.title, card.subject?.email, card.subject?.company, card.subject?.body, ...activeRequests(card.requests).map((item) => `${item.ask} ${replyText(item)}`)));

  // ?case= 로 들어오면 그 카드로 스크롤 (카드는 불러온 뒤에 그려짐)
  useEffect(() => { if (!loading) focusRef.current?.scrollIntoView({ block: "center" }); }, [loading]);

  const header = <PageHeader href="/requests/department-replies" badge={flow.mode === "sample" ? "예시 데이터" : undefined} actions={flow.loadError
    ? <span className="inquiry-load-error" title={`백엔드 연결 실패: ${flow.loadError}`}><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button type="button" className="text-button" onClick={flow.reload}>다시 시도하기</button></span>
    : undefined} />;
  if (loading) return <div className="mail-page inquiry-page department-replies-page">{header}<section className="mail-card"><p className="inquiry-note">불러오는 중…</p></section></div>;

  return <div className="mail-page inquiry-page department-replies-page">
    {header}
    {flow.actionError && <div className="info-banner inquiry-action-error" role="alert"><StatusText tone="danger">저장하지 못했습니다</StatusText><span>{flow.actionError}</span><button type="button" className="text-button" onClick={flow.clearActionError}>닫기</button></div>}
    <CountBoxes items={[
      { label: "회신 대기", count: count("waiting"), tone: "pending" },
      { label: "반영 필요", count: count("reflect") },
      { label: "완료", count: count("done"), tone: "complete" },
      { label: "기한 지남", count: overdueCount, tone: "danger" },
    ]} />
    <InquiryFilterBar
      chips={[{ key: "all" as const, label: "전체", count: cards.length }, ...STATUS_CHIPS.map((key) => ({ key, label: CASE_STATUS_LABEL[key], count: count(key) }))]}
      active={status} onChip={setStatus} query={query} onQuery={setQuery} period={period} onPeriod={setPeriod} periodBasis="요청일 기준 (처음 요청을 보낸 날)" today={flow.today} overdueOnly={overdueOnly} onOverdueOnly={setOverdueOnly} overdueCount={overdueCount} onReset={resetFilters} canReset={hasFilter} />

    {filtered.length === 0 ? <section className="mail-card"><EmptyState message={cards.length ? "조건에 맞는 문의가 없어요. 필터를 바꿔 보세요." : "부서 확인 요청을 보낸 문의가 없어요. 문의 답변에서 [부서 확인 요청]을 보내면 여기에 모여요."} /></section>
      : <div className="inquiry-case-list">{filtered.map((card) => <CaseCardView key={card.id} card={card} focused={card.id === focusId} focusRef={card.id === focusId ? focusRef : undefined} />)}</div>}
  </div>;
}

type ReqTone = "is-complete" | "is-danger" | "is-muted";
/** 부서 요청 상태: 회신 완료=초록, 기한 지남=빨강, 확인중·이관됨=회색 */
function reqState(item: ReplyCaseRequest, today: string): { tone: ReqTone; short: string; full: string } {
  if (item.status === "transferred") return { tone: "is-muted", short: "이관됨", full: `이관됨 → ${item.transferredTo}` };
  if (item.status === "replied") return { tone: "is-complete", short: `회신 완료 ${md(item.repliedAt)}`, full: `회신 완료 ${md(item.repliedAt)}` };
  if (reqOverdue(item, today)) return { tone: "is-danger", short: `기한 지남 ${md(item.dueDate)}`, full: "기한 지남" };
  return { tone: "is-muted", short: `확인중 · 기한 ${md(item.dueDate)}`, full: "확인중" };
}

function CaseCardView({ card, focused, focusRef }: { card: ReplyCase; focused: boolean; focusRef?: React.RefObject<HTMLElement | null> }) {
  const flow = useRepliesFlow();
  const { subject, closure } = card;
  // 처음: 반영 필요 카드와 ?case= 로 들어온 카드는 펼침, 나머지는 접힘
  const [open, setOpen] = useState(() => card.status === "reflect" || focused);
  const active = activeRequests(card.requests);
  const replied = active.filter((item) => item.status === "replied").length;
  // [답변에 반영]·[답변 완료]는 문의 건(예시 데이터는 전부). API 모드의 맞춤 메일 건은 [확인 완료]
  const canAct = card.isInquiry || flow.mode === "sample";
  const personalHref = !card.isInquiry && subject?.eventId ? `/follow-up/personal-mail?event=${encodeURIComponent(subject.eventId)}&person=${encodeURIComponent(subject.email)}` : null;
  const bodyId = `case-body-${card.id}`;
  // 카드 머리를 누르면 펼침/접힘 (링크·버튼은 제외)
  const onHeadClick = (event: React.MouseEvent) => { if (!(event.target as HTMLElement).closest("a, button")) setOpen((value) => !value); };
  return <article ref={focusRef} className={`mail-card inquiry-case-card ${card.status === "reflect" ? "is-reflect" : ""} ${focused ? "is-focus" : ""}`} aria-label={subject ? `${subject.name} 문의` : "문의"}>
    <header className="inquiry-case-head" onClick={onHeadClick}>
      <button type="button" className="inquiry-case-toggle" aria-expanded={open} aria-controls={bodyId} aria-label={open ? "접기" : "펼치기"} onClick={() => setOpen((value) => !value)}>{open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</button>
      <div className="inquiry-case-main">
        <p className="inquiry-case-who"><strong>{subject ? <StarName name={subject.name} title={subject.title} /> : "—"}{subject?.title ? ` ${subject.title}` : ""}</strong><span>{[subject?.company, subject?.channel].filter(Boolean).join(" · ")}</span></p>
        <p className="inquiry-case-summary">{card.requests.map((item, index) => {
          const state = reqState(item, flow.today);
          return <span key={item.id}>{index > 0 && " · "}<strong>{item.department}</strong> <em className={`inquiry-req-state ${state.tone}`}>{state.short}</em></span>;
        })}</p>
      </div>
      <div className="inquiry-case-side">
        {card.status === "done"
          ? <StatusText tone="complete">{CLOSURE_LABEL[closure?.kind ?? "reflected"]} {md(closure?.at)}</StatusText>
          : <span className="inquiry-case-progress">부서 회신 <strong>{replied}</strong>/<strong>{active.length}</strong></span>}
        {card.isInquiry && <Link className="text-button" href={`/requests/replies?id=${encodeURIComponent(card.id)}`}>문의 보기 ›</Link>}
        {personalHref && <Link className="text-button" href={personalHref}>맞춤 메일 보기 ›</Link>}
        {card.status === "reflect" && card.action === "confirm" && flow.mode === "api" && <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.confirmCase(card.id)}>확인 완료</button>}
        {card.status === "reflect" && canAct && card.action !== "confirm" && (card.action === "reflect"
          ? <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.reflectCase(card.id)}>답변에 반영</button>
          : <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.closeCase(card.id)}>답변 완료</button>)}
      </div>
    </header>
    {open && <div className="inquiry-case-body" id={bodyId}>
      <p className="inquiry-case-label">{subject?.bodyLabel
        ? `${subject.bodyLabel}${subject.sentAt ? ` · ${md(subject.sentAt)} 발송` : ""}`
        : `고객 문의${subject?.receivedAt ? ` · ${md(subject.receivedAt)} 접수` : ""}`}</p>
      <blockquote className="inquiry-case-quote">{subject?.body ?? "—"}</blockquote>
      <p className="inquiry-case-label">부서 회신</p>
      <table className="inquiry-case-table">
        <thead><tr><th>부서</th><th>요청·회신</th><th>기한</th><th>상태</th></tr></thead>
        <tbody>{card.requests.map((item) => {
          const state = reqState(item, flow.today);
          return <tr key={item.id}>
            <td><strong>{item.department}</strong></td>
            <td><p>요청: {item.ask}</p>{item.reply && <p>회신: {REPLY_MODE_LABEL[item.reply.mode]} · {replyText(item)}</p>}</td>
            <td className={reqOverdue(item, flow.today) ? "is-danger" : ""}>{md(item.dueDate)}</td>
            <td><span className={`inquiry-req-state ${state.tone}`}>{state.full}</span></td>
          </tr>;
        })}</tbody>
      </table>
    </div>}
  </article>;
}
