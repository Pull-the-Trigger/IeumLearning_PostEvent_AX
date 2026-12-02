"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, X } from "lucide-react";
import { createPortal } from "react-dom";
import { initialThankYouEvents, type CustomerProfile, type ThankYouEvent } from "@/lib/thank-you-mail-data";
import { EmptyState } from "@/components/empty-state";
import { md } from "@/components/mail-common";
import { PageHeader } from "@/components/page-header";
import { SurveyAnalysisAction, useSurveyAnalysis, type SurveyAnalysis } from "@/components/survey-analysis-action";
import { StatusText } from "@/components/status-text";
import type { StatusTone } from "@/lib/dashboard-data";
import { apiGet } from "@/lib/api";
import { getSalesPerformance, type SalesPerformance } from "@/lib/sales-api";
import { useModalClose } from "@/lib/use-modal-close";

type Metric = { label: string; value?: string; detail?: string; empty?: string };
type DetailModal = "survey" | "interest" | null;
type CountItem = readonly [string, number] & { code?: string; label?: string; count?: number; rate?: number };
type RoleDistributionItem = { label: string; count: number; rate: number };
type QuestionTypeItem = CountItem & { code: string; label: string; count: number; rate: number };
type ThankYouStats = {
  status: "not_loaded" | "no_targets" | "partial" | "review" | "scheduled" | "in_progress" | "sent" | "excluded" | string;
  dataLoaded: boolean;
  expectedTargetCount: number;
  draftCount: number;
  excludedCount: number;
  targetCount: number | null;
  completedCount: number;
  pendingCount: number;
  completionRate: number | null;
  sendBy: string | null;
  sendByPassed: boolean | null;
  sentAt: string | null;
  durationDays: number | null;
  durationStatus: "not_loaded" | "not_applicable" | "unknown" | "in_progress" | "complete" | string;
  deadlineStatus: "not_loaded" | "not_applicable" | "unknown" | "in_progress" | "compliant" | "overdue" | string;
};
/** 아직 API에 없는 후속 연락 집계 (백엔드가 채우기 전까지 undefined → "집계 준비 중이에요") */
type FollowupStats = {
  personalMail: { targetCount: number; sentCount: number; overdueCount: number } | null;
  /** totalCount는 답변 불필요 제외 */
  inquiries: { totalCount: number; answeredCount: number; lateCount: number; overdueCount: number } | null;
  /** 이관됨 제외 */
  departmentRequests: { totalCount: number; repliedCount: number; checkingCount: number; overdueCount: number } | null;
};
type PerformanceEvent = ThankYouEvent & {
  salesPerformance?: SalesPerformance;
  customerStats?: {
    companyCount: number;
    firstParticipationCount: number;
    returningParticipationCount: number;
    consentCount: number;
  };
  surveyStats?: {
    q1Average: number | null;
    q2Average: number | null;
    q3Average: number | null;
    q3Promoter: number;
    q3Neutral: number;
    q3Detractor: number;
    adoptionValid: number;
    adoptionYes: number;
    adoptionReview: number;
    adoptionNo: number;
    contactValid: number;
    contactYes: number;
    contactNo: number;
    contactNeedsVerification: number;
  };
  positiveFactors?: CountItem[];
  futureTopics?: CountItem[];
  q4TopicAnalysis?: { status: string; validResponses: number; topics: { label: string; count: number; rate: number }[] };
  q5TopicAnalysis?: { status: string; validResponses: number; topics: { label: string; count: number; rate: number }[] };
  roleDistribution?: RoleDistributionItem[];
  questionTypeAnalysis?: { status: string; validRespondents: number; questionInputCount: number; classifiedCount: number; unclassifiedCount: number; unanalyzedCount: number; topTypes: QuestionTypeItem[]; allTypes: QuestionTypeItem[] };
  thankYouStats?: ThankYouStats;
  salesInquiryCount?: number | null;
  salesPerformanceCount?: number | null;
  followupStats?: FollowupStats;
};
type EventOption = { eventId: string; eventName: string; eventDate: string; appliedCount: number; attendedCount: number; surveyCount: number };
type PerformanceResponse = EventOption & {
  surveyResponseCount: number;
  surveyIdentifiedCount: number;
  surveyAnonymousCount: number;
  surveyStats: PerformanceEvent["surveyStats"];
  positiveFactors: { label: string; count: number }[];
  futureTopics: { label: string; count: number; rate: number }[];
  q4TopicAnalysis: NonNullable<PerformanceEvent["q4TopicAnalysis"]>;
  q5TopicAnalysis: NonNullable<PerformanceEvent["q5TopicAnalysis"]>;
  customerStats: NonNullable<PerformanceEvent["customerStats"]>;
  roleDistribution: RoleDistributionItem[];
  questionTypeAnalysis: NonNullable<PerformanceEvent["questionTypeAnalysis"]>;
  thankYouStats: ThankYouStats;
  /** 과거 명시적 견적·확정 미팅 + department_requests.sales_lead 집계 */
  salesInquiryCount?: number | null;
  salesPerformanceCount?: number | null;
  followupStats?: FollowupStats;
  recipients: CustomerProfile[];
  surveyResponses: Array<{ responseId: string; eventId: string; responseDate: string; q1: number | null; q2: number | null; q3: number | null; q4: string | null; q5: string | null; q6: string | null; q7: string | null; email: string | null; identified: boolean }>;
};

const sampleQuestionTypes: CountItem[] = [["AI 활용 및 도입 사례", 8], ["교육 과정 및 대상", 6], ["AI 도입 전략 및 로드맵", 5], ["보안 및 AI 활용 정책", 4], ["성과 측정 및 평가", 3], ["조직 운영", 2], ["서비스 세부 사항", 2], ["기타", 1]];
const sampleTopics: CountItem[] = [["업무 중심 생성형 AI 활용", 6], ["AI 도입 전략 및 로드맵", 4], ["직무별 맞춤 AI 교육", 3], ["AI 보안 및 활용 정책", 1]];
const samplePositiveFactors: CountItem[] = [["기업의 실제 AI 도입 사례", 5], ["AI 활용 전략 및 방향", 4], ["교육 프로그램 소개", 3], ["기타", 2]];
const sampleNps: CountItem[] = [["추천", 9], ["중립", 3], ["비추천", 2]];
const sampleAdoption: CountItem[] = [["예", 4], ["검토 중", 5], ["아니오", 5]];
const sampleContact: CountItem[] = [["연락 희망", 6], ["연락 희망 없음", 8]];

const sampleRoleDistribution: readonly RoleDistributionItem[] = [
  { label: "경영진", count: 28, rate: 35 },
  { label: "현업", count: 18, rate: 22.5 },
  { label: "HR", count: 12, rate: 15 },
  { label: "교육", count: 10, rate: 12.5 },
  { label: "개발", count: 8, rate: 10 },
  { label: "기타(미확인)", count: 4, rate: 5 },
];

function toPerformanceEvent(data: PerformanceResponse): PerformanceEvent {
  return {
    id: data.eventId,
    name: data.eventName,
    eventDate: data.eventDate,
    appliedCount: data.appliedCount,
    attendedCount: data.attendedCount,
    surveyCount: data.surveyResponseCount,
    surveyIdentifiedCount: data.surveyIdentifiedCount,
    surveyAnonymousCount: data.surveyAnonymousCount,
    materialsUrl: "",
    surveyUrl: "",
    status: "draft",
    recipients: data.recipients,
    addedRecipientIds: [],
    excludedRecipientIds: [],
    includeMaterials: false,
    includeSurvey: false,
    subject: "",
    greeting: "",
    materialsParagraph: "",
    surveyParagraph: "",
    scheduledDate: "",
    scheduledTime: "",
    approved: false,
    history: [],
    surveyStats: data.surveyStats ?? undefined,
    positiveFactors: data.positiveFactors.map((item) => [item.label, item.count]),
    futureTopics: data.futureTopics.map((item) => [item.label, item.count]),
    q4TopicAnalysis: data.q4TopicAnalysis,
    q5TopicAnalysis: data.q5TopicAnalysis,
    customerStats: data.customerStats,
    roleDistribution: data.roleDistribution,
    questionTypeAnalysis: data.questionTypeAnalysis,
    thankYouStats: data.thankYouStats,
    salesInquiryCount: data.salesInquiryCount,
    salesPerformanceCount: data.salesPerformanceCount,
    followupStats: data.followupStats,
  };
}


export function EventPerformancePage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  // 처음 행사는 주소의 ?event= (영업 성과 상세에서 돌아올 때 보던 행사), 행사를 바꾸면 주소도 바꿈 (감사 메일·맞춤 메일과 같은 방식)
  const requestedEventId = useRef(searchParams.get("event") ?? "");  // 처음 한 번만 읽음 (그 뒤엔 화면이 주소를 바꿈)
  const [eventId, setEventId] = useState("");
  const [detailModal, setDetailModal] = useState<DetailModal>(null);
  const [actualEvents, setActualEvents] = useState<EventOption[]>([]);
  const [actualEvent, setActualEvent] = useState<PerformanceEvent | null>(null);
  const [salesPerformance, setSalesPerformance] = useState<SalesPerformance | null>(null);
  const [salesFailed, setSalesFailed] = useState(false);
  // API를 불러오지 못하면(error) 예시 데이터(initialThankYouEvents·sample*)로 보여 주고 "예시 데이터" 배지를 붙인다
  const [apiState, setApiState] = useState<"loading" | "ready" | "empty" | "error">("loading");
  const fallback = apiState === "error";
  // 처음 행사: 주소의 ?event= 가 목록(E07 테스트 행사 제외)에 있으면 그 행사, 아니면 첫 행사
  useEffect(() => {
    let cancelled = false;
    apiGet<EventOption[]>("/events").then((events) => {
      if (cancelled) return;
      const visible = events.filter((item) => !item.eventId.toUpperCase().includes("E07"));
      setActualEvents(visible);
      if (visible.length) setEventId((visible.find((item) => item.eventId === requestedEventId.current) ?? visible[0]).eventId); else setApiState("empty");
    }).catch(() => { if (!cancelled) { setApiState("error"); setEventId(FALLBACK_EVENT_ID); } });
    return () => { cancelled = true; };
  }, []);
  useEffect(() => {
    if (fallback || !eventId) return;
    let cancelled = false;
    apiGet<PerformanceResponse>(`/event-performance/${encodeURIComponent(eventId)}`).then((data) => {
      if (cancelled) return;
      setActualEvent(toPerformanceEvent(data));
      setApiState("ready");
    }).catch(() => { if (!cancelled) { setActualEvent(null); setApiState("error"); setEventId(FALLBACK_EVENT_ID); } });
    getSalesPerformance(eventId).then((data) => {
      if (!cancelled) { setSalesPerformance(data); setSalesFailed(false); }
    }).catch(() => {
      if (!cancelled) { setSalesPerformance(null); setSalesFailed(true); }
    });
    return () => { cancelled = true; setSalesPerformance(null); };
  }, [eventId, fallback]);
  /** AI 분석이 끝나면 그 행사 결과만 다시 불러옴 */
  function reloadEvent() {
    apiGet<PerformanceResponse>(`/event-performance/${encodeURIComponent(eventId)}`).then((data) => setActualEvent((current) => (current && current.id !== data.eventId ? current : toPerformanceEvent(data)))).catch(() => {});
  }
  function selectEvent(id: string) {
    setEventId(id);
    router.replace(`${pathname}?event=${encodeURIComponent(id)}`, { scroll: false });
  }
  const sampleEvent = initialThankYouEvents.find((item) => item.id === eventId) ?? initialThankYouEvents[0];
  const event: PerformanceEvent | null = fallback ? sampleEvent : actualEvent;
  const options: EventChoice[] = fallback ? initialThankYouEvents.map((item) => ({ eventId: item.id, eventName: item.name, eventDate: item.eventDate })) : actualEvents;
  useEffect(() => { if (!detailModal) return; const previous = document.body.style.overflow; document.body.style.overflow = "hidden"; return () => { document.body.style.overflow = previous; }; }, [detailModal]);
  const header = <PageHeader href="/sales/event-performance" description="행사별 참여 현황, 참가자 반응 및 후속 연락 성과를 확인합니다." badge={fallback ? "예시 데이터" : undefined} />;
  if (!event) return <div className="mail-page event-performance-page">{header}<section className="mail-card"><EmptyState message={apiState === "empty" ? "행사가 없어요. 데이터 관리 › 행사에서 먼저 등록해 주세요." : "불러오는 중…"} /></section></div>;
  const metrics = buildMetrics(event);
  const detailLink = (onClick: () => void) => <button className="text-button" type="button" onClick={onClick}>상세 분석 <span aria-hidden="true">›</span></button>;
  return <div className="mail-page event-performance-page">
    {header}
    <section className="mail-card event-performance-head">
      <div className="event-performance-head-row">
        <EventPicker options={options} selected={event} onSelect={selectEvent} />
        <p className="event-performance-head-meta">개최 <b>{md(event.eventDate)}</b> · 신청 <b>{event.appliedCount}명</b> · 참석 <b>{event.attendedCount}명</b></p>
      </div>
      <div className="event-performance-metric-grid">{metrics.map((metric) => <MetricCard key={metric.label} metric={metric} />)}</div>
    </section>
    <section className="mail-section event-performance-analysis-section"><div className="mail-section-heading"><div><h2>행사 성과 분석</h2><p>현재 연결된 행사 데이터만 사용하여 지표를 계산합니다.</p></div></div><div className="event-performance-analysis-grid">
      <PerformancePanel number="01" title="행사 참여"><ParticipationPanel event={event} /></PerformancePanel>
      <PerformancePanel number="02" title="참석자 분석"><CustomerPanel event={event} sample={fallback} /></PerformancePanel>
      <PerformancePanel number="03" title="만족도 설문" action={detailLink(() => setDetailModal("survey"))}><SurveySummary event={event} sample={fallback} /></PerformancePanel>
      <PerformancePanel number="04" title="관심사·수요" action={detailLink(() => setDetailModal("interest"))}><InterestSummary event={event} sample={fallback} /></PerformancePanel>
      <PerformancePanel number="05" title="후속 연락 성과"><FollowupPanel event={event} sample={fallback} /></PerformancePanel>
      <PerformancePanel number="06" title="영업 성과" action={fallback ? undefined : <Link className="text-button" href={`/sales/event-performance/${encodeURIComponent(event.id)}`}>영업 성과 상세 <span aria-hidden="true">›</span></Link>}><SalesPerformancePanel salesPerformance={fallback ? null : salesPerformance} failed={fallback || salesFailed} /></PerformancePanel>
    </div></section>
    {detailModal === "survey" && <SurveyDetailModal event={event} sample={fallback} onClose={() => setDetailModal(null)} onAnalyzed={reloadEvent} />}
    {detailModal === "interest" && <InterestDetailModal event={event} sample={fallback} onClose={() => setDetailModal(null)} onAnalyzed={reloadEvent} />}
  </div>;
}

type EventChoice = Pick<EventOption, "eventId" | "eventName" | "eventDate">;

/** 행사 머리: 행사 이름(선택 상자 모양 버튼 → 행사 목록이 아래로 겹쳐 뜸). 맞춤 메일 EventHead와 같은 모양·닫기 방식(바깥 클릭, Esc) */
function EventPicker({ options, selected, onSelect }: { options: EventChoice[]; selected: ThankYouEvent; onSelect: (eventId: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.isComposing && !e.defaultPrevented) { e.preventDefault(); setOpen(false); } };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return <div className="personal-event-head" ref={ref}>
    <button type="button" className="personal-event-trigger" aria-haspopup="true" aria-expanded={open} aria-label={`행사 바꾸기: ${selected.name}`} onClick={() => setOpen(!open)}><span>{selected.name}</span><ChevronDown size={16} aria-hidden="true" /></button>
    {open && <div className="mail-card thank-you-events mail-event-dropdown" role="region" aria-label="행사 목록">
      {options.length === 0 ? <EmptyState message="행사가 없어요." /> : <ul className="thank-you-event-list">{options.map((item) => {
        const current = item.eventId === selected.id;
        return <li key={item.eventId}><button type="button" className={current ? "selected" : ""} aria-current={current ? "true" : undefined} onClick={() => { onSelect(item.eventId); setOpen(false); }}>
          <span className="thank-you-event-text"><strong>{item.eventName}</strong><small>개최 {md(item.eventDate)}</small></span>
        </button></li>;
      })}</ul>}
    </div>}
  </div>;
}

const FALLBACK_EVENT_ID = initialThankYouEvents[0]?.id ?? "";
const NOT_READY = "집계 준비 중이에요";
function percent(value: number, total: number) { return `${((value / total) * 100).toFixed(1)}%`; }
/** 후속 연락 완료 = (감사 메일 발송 완료 + 맞춤 메일 발송 완료 + 문의 답변 완료) ÷ (각 대상 합계). 셋 중 하나라도 값이 없으면 null (부분 합으로 숫자를 만들지 않음) */
function followupCompletion(event: PerformanceEvent) {
  const thankYou = event.thankYouStats;
  const personal = event.followupStats?.personalMail;
  const inquiries = event.followupStats?.inquiries;
  if (!thankYou || thankYou.targetCount == null || !personal || !inquiries) return null;
  const done = thankYou.completedCount + personal.sentCount + inquiries.answeredCount;
  const total = thankYou.targetCount + personal.targetCount + inquiries.totalCount;
  return total ? { done, total } : null;
}
function buildMetrics(event: PerformanceEvent): Metric[] {
  const consentCount = event.customerStats?.consentCount ?? event.recipients.filter((item) => item.consent === "Y").length;
  const followup = followupCompletion(event);
  const salesPerformance = event.salesPerformanceCount ?? event.salesInquiryCount;
  return [
    { label: "참석률", value: event.appliedCount ? percent(event.attendedCount, event.appliedCount) : undefined, detail: `참석 ${event.attendedCount}명 / 신청 ${event.appliedCount}명`, empty: "신청자가 없어요" },
    { label: "설문 응답률", value: event.attendedCount ? percent(event.surveyCount, event.attendedCount) : undefined, detail: `응답 ${event.surveyCount}건 / 참석 ${event.attendedCount}명`, empty: "참석자가 없어요" },
    { label: "마케팅 수신 동의", value: `${consentCount}명`, detail: event.attendedCount ? `참석자의 ${percent(consentCount, event.attendedCount)}` : undefined },
    { label: "후속 연락 완료", value: followup ? percent(followup.done, followup.total) : undefined, detail: followup ? `완료 ${followup.done}건 / 대상 ${followup.total}건` : undefined, empty: NOT_READY },
    { label: "영업성과", value: salesPerformance == null ? undefined : `${salesPerformance}건`, detail: "추가 진행 예정·과거 명시 성과", empty: NOT_READY },
  ];
}
function MetricCard({ metric }: { metric: Metric }) { return <article className="event-performance-metric-card"><span>{metric.label}</span>{metric.value == null ? <EmptyState message={metric.empty ?? NOT_READY} /> : <><strong>{metric.value}</strong>{metric.detail && <small>{metric.detail}</small>}</>}</article>; }
function PerformancePanel({ number, title, action, children }: { number: string; title: string; action?: ReactNode; children: ReactNode }) { return <article className="event-performance-panel"><div className="event-performance-panel-heading"><span>{number}</span><h3>{title}</h3>{action && <div className="event-performance-panel-link">{action}</div>}</div>{children}</article>; }
function ParticipationPanel({ event }: { event: ThankYouEvent }) { const absent = Math.max(event.appliedCount - event.attendedCount, 0); const attendance = event.appliedCount ? (event.attendedCount / event.appliedCount) * 100 : 0; return <div className="event-performance-participation"><div className="event-performance-inline-stats"><Stat label="신청 인원" value={`${event.appliedCount}명`} /><Stat label="참석 인원" value={`${event.attendedCount}명`} /><Stat label="불참 인원" value={`${absent}명`} /></div><Progress label="참석률" value={attendance} /><Progress label="불참률" value={100 - attendance} muted /></div>; }

const ROLE_PREVIEW = 4;
function CustomerPanel({ event, sample }: { event: PerformanceEvent; sample: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const stats = event.customerStats;
  const distribution = sample ? sampleRoleDistribution : event.roleDistribution ?? [];
  const total = sample ? sampleRoleDistribution.reduce((sum, item) => sum + item.count, 0) : event.attendedCount;
  const visible = expanded ? distribution : distribution.slice(0, ROLE_PREVIEW);
  return <div className="event-performance-customer-panel">
    <div className="event-performance-inline-stats"><Stat label="참여 기업" value={`${stats?.companyCount ?? 0}개`} /><Stat label="첫 참여" value={`${stats?.firstParticipationCount ?? 0}명`} /><Stat label="재참여" value={`${stats?.returningParticipationCount ?? 0}명`} /><Stat label="수신 동의" value={`${stats?.consentCount ?? 0}명`} /></div>
    <div className="event-performance-role-distribution"><div className="event-performance-subsection-heading"><h4>참석자 직무 분포</h4><span>{total}명 기준{distribution.length > ROLE_PREVIEW && <> · <button className="text-button event-performance-more" type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? "접기" : <>전체 보기 <span aria-hidden="true">›</span></>}</button></>}</span></div>{visible.length ? visible.map((item) => <Progress key={item.label} label={item.label} value={item.rate} count={`${item.count}명 · ${item.rate.toFixed(1)}%`} />) : <EmptyState message="직무 정보가 없어요. 데이터 관리 › 참가자에서 직무를 확인해 주세요." />}</div>
  </div>;
}

/** 만족도 설문 숫자: 03 패널과 상세 창이 같이 씀 (추천 의향 분포 계산도 한 곳) */
function surveyFigures(event: PerformanceEvent, sample: boolean) {
  const stats = event.surveyStats;
  const total = sample ? 14 : event.surveyCount;
  const identified = sample ? 12 : event.surveyIdentifiedCount;
  const missing = sample ? 2 : event.surveyAnonymousCount;
  const rate = sample ? 17.5 : event.attendedCount ? (total / event.attendedCount) * 100 : 0;
  const score = (value: number | null | undefined, max: number) => value == null ? "—" : `${value.toFixed(1)} / ${max}`;
  const scores = sample ? ["4.5 / 5", "4.3 / 5", "8.6 / 10"] : [score(stats?.q1Average, 5), score(stats?.q2Average, 5), score(stats?.q3Average, 10)];
  const npsItems: CountItem[] = sample ? sampleNps : stats ? [["추천", stats.q3Promoter], ["중립", stats.q3Neutral], ["비추천", stats.q3Detractor]] : [];
  const npsTotal = npsItems.reduce((sum, [, count]) => sum + count, 0);
  return { total, identified, missing, rate, scores, nps: npsTotal > 0 ? npsItems : null, npsTotal };
}
const SCORE_LABELS = ["행사 만족도", "업무 도움 정도", "추천 의향"];
function SurveySummary({ event, sample }: { event: PerformanceEvent; sample: boolean }) {
  const figures = surveyFigures(event, sample);
  return <div className="event-performance-survey-panel">
    <p className="event-performance-summary-line">응답 {figures.total}건 · 응답률 {figures.rate.toFixed(1)}% · 이메일 입력 {figures.identified}건 / 미입력 {figures.missing}건</p>
    <div className="event-performance-score-grid">{SCORE_LABELS.map((label, index) => <div className="event-performance-score-item" key={label}><span>{label}</span><strong>{figures.scores[index]}</strong></div>)}</div>
    <div className="event-performance-subsection"><div className="event-performance-subsection-heading"><h4>추천 의향 분포</h4></div>{figures.nps ? <StackedBar items={figures.nps} total={figures.npsTotal} variant="nps" /> : <EmptyState message="추천 의향 응답이 없어요" />}</div>
  </div>;
}

/** 관심사·수요 숫자: 04 패널과 상세 창이 같이 씀 */
function interestFigures(event: PerformanceEvent, sample: boolean) {
  const stats = event.surveyStats;
  const adoptionValid = sample ? 14 : stats?.adoptionValid ?? 0;
  const adoptionCount = sample ? 9 : (stats?.adoptionYes ?? 0) + (stats?.adoptionReview ?? 0);
  const contactValid = sample ? 14 : stats?.contactValid ?? 0;
  const contactCount = sample ? 6 : stats?.contactYes ?? 0;
  const needsVerification = sample ? 2 : stats?.contactNeedsVerification ?? 0;
  return { adoptionValid, adoptionCount, contactValid, contactCount, needsVerification };
}
function DemandCards({ event, sample }: { event: PerformanceEvent; sample: boolean }) {
  const f = interestFigures(event, sample);
  return <div className="event-performance-interest-metrics">
    <StatCard label="AI 교육·진단 도입 검토" value={f.adoptionValid ? percent(f.adoptionCount, f.adoptionValid) : "—"} detail={f.adoptionValid ? `${f.adoptionCount}건 / ${f.adoptionValid}건` : "도입 검토 응답이 없어요"} />
    <StatCard label="연락 희망" value={f.contactValid ? percent(f.contactCount, f.contactValid) : "—"} detail={f.contactValid ? `${f.contactCount}건 / ${f.contactValid}건` : "연락 희망 응답이 없어요"} note={f.needsVerification > 0 ? <StatusText tone="warning">연락처 확인 필요 {f.needsVerification}건</StatusText> : undefined} />
  </div>;
}
function questionTypesEmpty(event: PerformanceEvent) { return event.questionTypeAnalysis?.status === "no_responses" ? "사전 질문 응답이 없어요" : "사전 질문 분류 전이에요. 분류가 끝나면 여기에 보여요."; }
function InterestSummary({ event, sample }: { event: PerformanceEvent; sample: boolean }) {
  const top = event.questionTypeAnalysis?.topTypes ?? [];
  return <div className="event-performance-interest-panel">
    <DemandCards event={event} sample={sample} />
    <div className="event-performance-subsection event-performance-top-types"><div className="event-performance-subsection-heading"><h4>사전 질문 유형 TOP 3</h4><span>{sample ? "전체 31건 기준" : `${event.questionTypeAnalysis?.validRespondents ?? 0}건 기준`}</span></div>{sample ? sampleQuestionTypes.slice(0, 3).map(([label, count]) => <Progress key={label} label={label} value={(count / 31) * 100} count={`${count}건 · ${((count / 31) * 100).toFixed(1)}%`} />) : top.length ? top.map((item) => <Progress key={item.code} label={item.label} value={item.rate ?? 0} count={`${item.count}건 · ${(item.rate ?? 0).toFixed(1)}%`} />) : <EmptyState message={questionTypesEmpty(event)} />}</div>
  </div>;
}

function SurveyDetailModal({ event, sample, onClose, onAnalyzed }: { event: PerformanceEvent; sample: boolean; onClose: () => void; onAnalyzed: () => void }) {
  const analysis = useSurveyAnalysis(event.id, !sample, onAnalyzed);
  const figures = surveyFigures(event, sample);
  return <AnalysisModal title="만족도 설문 상세 분석" event={event} sample={sample} onClose={onClose}>
    <section className="event-performance-detail-full"><div className="event-performance-detail-heading"><h3>설문 응답 현황</h3><span>전체 참석자 {event.attendedCount}명</span></div><div className="event-performance-survey-stats">{[["유효 응답", `${figures.total}건`], ["응답률", `${figures.rate.toFixed(1)}%`], ["이메일 입력", `${figures.identified}건`], ["이메일 미입력", `${figures.missing}건`]].map(([label, value]) => <StatCard key={label} label={label} value={value} />)}</div></section>
    <section className="event-performance-detail-full"><h3>평균 평가 점수</h3><div className="event-performance-score-grid">{SCORE_LABELS.map((label, index) => <div className="event-performance-score-item event-performance-score-card" key={label}><span>{label}</span><strong>{figures.scores[index]}</strong></div>)}</div></section>
    <div className="event-performance-detail-two-col">
      <section className="event-performance-detail-block"><h3>추천 의향 응답 분포</h3>{figures.nps ? <StackedBar items={figures.nps} total={figures.npsTotal} variant="nps" /> : <EmptyState message="추천 의향 응답이 없어요" />}</section>
      <section className="event-performance-detail-block"><h3>주요 긍정 평가 요인</h3><p className="event-performance-detail-caption">만족도 설문 자유 응답 분석</p>{sample ? <TopicList items={samplePositiveFactors} /> : event.positiveFactors?.length ? <><TopicList items={event.positiveFactors} rates={event.q4TopicAnalysis} /><SurveyAnalysisAction analysis={analysis} hasResult /></> : needsAnalysis(event.q4TopicAnalysis) ? <EmptyState message="긍정 평가 응답 분석 전이에요"><SurveyAnalysisAction analysis={analysis} /></EmptyState> : <EmptyState message="긍정 평가 응답이 없어요" />}</section>
    </div>
  </AnalysisModal>;
}

function InterestDetailModal({ event, sample, onClose, onAnalyzed }: { event: PerformanceEvent; sample: boolean; onClose: () => void; onAnalyzed: () => void }) {
  const surveyAnalysis = useSurveyAnalysis(event.id, !sample, onAnalyzed);
  const stats = event.surveyStats;
  const analysis = event.questionTypeAnalysis;
  const f = interestFigures(event, sample);
  const adoptionItems: CountItem[] = sample ? sampleAdoption : [["예", stats?.adoptionYes ?? 0], ["검토 중", stats?.adoptionReview ?? 0], ["아니오", stats?.adoptionNo ?? 0]];
  const contactItems: CountItem[] = sample ? sampleContact : [["연락 희망", stats?.contactYes ?? 0], ["연락 희망 없음", stats?.contactNo ?? 0]];
  return <AnalysisModal title="관심사·수요 상세 분석" event={event} sample={sample} onClose={onClose}>
    <section className="event-performance-detail-full"><h3>핵심 수요 지표</h3><DemandCards event={event} sample={sample} /></section>
    <div className="event-performance-detail-two-col">
      <section className="event-performance-detail-block"><div className="event-performance-detail-heading"><h3>사전 질문 유형</h3><span>{sample ? "전체 31건 기준" : `${analysis?.validRespondents ?? 0}건 기준`}</span></div>{sample ? sampleQuestionTypes.map(([label, count]) => <Progress key={label} label={label} value={(count / 31) * 100} count={`${count}건 · ${((count / 31) * 100).toFixed(1)}%`} />) : analysis?.allTypes.length ? analysis.allTypes.map((item) => <Progress key={item.code} label={item.label} value={item.rate} count={`${item.count}건 · ${item.rate.toFixed(1)}%`} />) : <EmptyState message={questionTypesEmpty(event)} />}{!sample && analysis && <p className="event-performance-note">유효 질문 응답자 {analysis.validRespondents}건 · 미분류 {analysis.unclassifiedCount}건 · 미분석 {analysis.unanalyzedCount}건. 복수 분류 시 비율 합계가 100%를 초과할 수 있습니다.</p>}</section>
      <section className="event-performance-detail-block"><h3>향후 희망 교육 주제</h3>{sample ? <TopicList items={sampleTopics} /> : <StoredTopicList analysis={event.q5TopicAnalysis} action={surveyAnalysis} />}</section>
      <section className="event-performance-detail-block"><h3>AI 교육·진단 도입 검토 응답</h3>{f.adoptionValid > 0 ? <StackedBar items={adoptionItems} total={f.adoptionValid} variant="adoption" /> : <EmptyState message="도입 검토 응답이 없어요" />}</section>
      <section className="event-performance-detail-block"><h3>연락 희망 응답</h3>{f.contactValid > 0 ? <><StackedBar items={contactItems} total={f.contactValid} variant="contact" /><div className="event-performance-contact-warning"><StatusText tone="warning">연락처 확인 필요 {f.needsVerification}건</StatusText><span>연락 희망 응답 중 참가자 식별 또는 연락 가능한 정보 확인이 필요한 응답</span></div></> : <EmptyState message="연락 희망 응답이 없어요" />}</section>
    </div>
  </AnalysisModal>;
}

function AnalysisModal({ title, event, sample, onClose, children }: { title: string; event: ThankYouEvent; sample: boolean; onClose: () => void; children: ReactNode }) { useModalClose({ onClose }); return createPortal(<div className="modal-backdrop event-performance-analysis-backdrop" role="presentation"><div className="event-performance-analysis-modal" role="dialog" aria-modal="true" aria-label={title}><div className="modal-header"><div><h2>{title}</h2><p>{event.name}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="상세 분석 닫기"><X size={20} /></button></div><div className="event-performance-analysis-modal-body">{children}</div><div className="modal-footer"><span>{sample && <StatusText tone="muted">예시 데이터</StatusText>}</span><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div></div></div>, document.body); }
function StackedBar({ items, total, variant }: { items: readonly CountItem[]; total: number; variant: string }) { return <div className={`event-performance-stacked-chart ${variant}`}><div className="event-performance-stacked-bar">{items.map(([label, count]) => <i key={label} style={{ width: `${(count / total) * 100}%` }} title={`${label} ${count}건`} />)}</div><div className="event-performance-chart-legend">{items.map(([label, count]) => <span key={label}><i />{label} · {count}건 · {((count / total) * 100).toFixed(1)}%</span>)}</div></div>; }
type FollowupRow = { label: string; href: string; done?: { value: number; total: number; prefix?: string }; doneText?: string; badge?: { label: string; tone: StatusTone } };
/** 감사 메일 칸: thankYouStats 그대로. 완료 = 발송 완료 / 최종 발송 대상, 기한 = 준수 · n일 / 기한 지남 / 진행 중 */
function thankYouRow(stats: ThankYouStats | undefined, href: string): FollowupRow {
  const row: FollowupRow = { label: "감사 메일", href };
  if (!stats || stats.status === "not_loaded") return row;
  if (stats.status === "no_targets" || stats.status === "excluded") return { ...row, doneText: "발송 대상이 없어요" };
  if (stats.status === "partial") row.done = { value: stats.draftCount, total: stats.expectedTargetCount, prefix: "초안 " };
  else if (stats.targetCount != null) row.done = { value: stats.completedCount, total: stats.targetCount };
  if (stats.deadlineStatus === "compliant") row.badge = { label: stats.durationDays != null ? `준수 · ${stats.durationDays}일` : "준수", tone: "complete" };
  else if (stats.deadlineStatus === "overdue") row.badge = { label: "기한 지남", tone: "danger" };
  else if (stats.deadlineStatus === "in_progress") row.badge = { label: "진행 중", tone: "pending" };
  return row;
}
function FollowupPanel({ event, sample }: { event: PerformanceEvent; sample: boolean }) {
  const eventQuery = sample ? "" : `?event=${encodeURIComponent(event.id)}`;
  const personal = event.followupStats?.personalMail;
  const inquiries = event.followupStats?.inquiries;
  const requests = event.followupStats?.departmentRequests;
  const rows: FollowupRow[] = [
    thankYouRow(event.thankYouStats, `/follow-up/thank-you${eventQuery}`),
    { label: "맞춤 메일", href: `/follow-up/personal-mail${eventQuery}`, ...(personal ? { done: { value: personal.sentCount, total: personal.targetCount }, badge: personal.overdueCount > 0 ? { label: `기한 지남 ${personal.overdueCount}건`, tone: "danger" } : { label: "기한 준수", tone: "complete" } } : {}) },
    { label: "문의 답변", href: "/requests/replies", ...(inquiries ? { done: { value: inquiries.answeredCount, total: inquiries.totalCount }, badge: inquiries.overdueCount > 0 ? { label: `기한 지남 ${inquiries.overdueCount}건`, tone: "danger" } : inquiries.lateCount > 0 ? { label: `답변 늦음 ${inquiries.lateCount}건`, tone: "warning" } : { label: "기한 준수", tone: "complete" } } : {}) },
    { label: "부서 확인 요청", href: "/requests/department-replies", ...(requests ? { done: { value: requests.repliedCount, total: requests.totalCount }, badge: requests.overdueCount > 0 ? { label: `기한 지남 ${requests.overdueCount}건`, tone: "danger" } : requests.checkingCount > 0 ? { label: `확인중 ${requests.checkingCount}건`, tone: "pending" } : { label: "회신 완료", tone: "complete" } } : {}) },
  ];
  return <div className="event-performance-followup-table" role="table" aria-label="후속 연락 성과">
    <div className="event-performance-followup-row event-performance-followup-head" role="row"><span role="columnheader">업무</span><span role="columnheader">완료</span><span role="columnheader">기한</span><span aria-hidden="true" /></div>
    {rows.map((row) => <Link key={row.label} href={row.href} className="event-performance-followup-row" role="row">
      <strong role="cell">{row.label}</strong>
      {row.done || row.doneText ? <>
        <span role="cell">{row.done ? <><b>{row.done.prefix}{row.done.value}/{row.done.total}</b>{row.done.total > 0 && <small>{percent(row.done.value, row.done.total)}</small>}</> : row.doneText}</span>
        <span role="cell">{row.badge ? <StatusText tone={row.badge.tone}>{row.badge.label}</StatusText> : "—"}</span>
      </> : <span role="cell" className="event-performance-followup-empty">{NOT_READY}</span>}
      <span className="event-performance-followup-arrow" aria-hidden="true">›</span>
    </Link>)}
  </div>;
}
/** 목록 옆 비율은 Q4 주제 분석 결과에서 같은 이름을 찾아 붙인다 (없으면 건수만) */
function TopicList({ items, rates }: { items: readonly CountItem[]; rates?: { topics: { label: string; rate: number }[] } }) { return <ul className="event-performance-topic-list">{items.map(([label, count]) => { const rate = rates?.topics.find((item) => item.label === label)?.rate; return <li key={label}><span>{label}</span><strong>{count}건{rate == null ? "" : ` · ${rate.toFixed(1)}%`}</strong></li>; })}</ul>; }
/** 분석을 아직 안 했거나(일부만 했는데 결과가 없는 경우 포함) 실패한 상태 */
function needsAnalysis(analysis?: { status: string; topics: unknown[] }) { return !analysis || analysis.status === "not_started" || analysis.status === "failed" || (analysis.status === "partial" && !analysis.topics.length); }
function StoredTopicList({ analysis, action }: { analysis?: { status: string; topics: { label: string; count: number; rate: number }[] }; action: SurveyAnalysis }) {
  if (!analysis || needsAnalysis(analysis)) return <EmptyState message={analysis?.status === "failed" ? "희망 주제 분석에 실패했어요. 다시 분석해 주세요." : "희망 주제 분석 전이에요. 분석이 끝나면 여기에 보여요."}><SurveyAnalysisAction analysis={action} /></EmptyState>;
  if (!analysis.topics.length) return <EmptyState message="희망 주제 응답이 없어요" />;
  return <><ul className="event-performance-topic-list">{analysis.topics.map((item) => <li key={item.label}><span>{item.label}</span><strong>{item.count}건 · {item.rate.toFixed(1)}%</strong></li>)}</ul><SurveyAnalysisAction analysis={action} hasResult /></>;
}
function StatCard({ label, value, detail, note }: { label: string; value: string; detail?: string; note?: ReactNode }) { return <div className="event-performance-survey-stat-card"><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}{note && <div className="event-performance-stat-note">{note}</div>}</div>; }
function Stat({ label, value }: { label: string; value: string }) { return <div><span>{label}</span><strong>{value}</strong></div>; }
function Progress({ label, value, count, muted = false }: { label: string; value: number; count?: string; muted?: boolean }) { const safeValue = Math.max(0, Math.min(100, value)); return <div className={`event-performance-progress ${muted ? "muted" : ""}`}><div><span>{label}</span><strong>{count ?? `${safeValue.toFixed(1)}%`}</strong></div><div className="event-performance-progress-track"><i style={{ width: `${safeValue}%` }} /></div></div>; }

const SALES_STATUSES = [["확인 중", "checking"], ["회신 완료", "replied"], ["이관됨", "transferred"], ["과거 기록", "historical_unknown"]] as const;
function SalesPerformancePanel({ salesPerformance, failed }: { salesPerformance: SalesPerformance | null; failed: boolean }) {
  if (!salesPerformance) return <EmptyState message={failed ? "영업 성과를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요." : "불러오는 중…"} />;
  const total = salesPerformance.totalRequestCount;
  const statuses = SALES_STATUSES.map(([label, key]) => [label, salesPerformance.processingStatus[key] ?? 0, key] as const);
  return <div className="event-performance-sales-panel">
    <div className="event-performance-sales-metrics sales-performance-overview-metrics"><StatCard label="전체 영업 요청" value={`${salesPerformance.totalRequestCount}건`} detail="영업팀 전달 건수" /><StatCard label="영업 처리 완료" value={`${salesPerformance.completedRequestCount}건`} detail="회신 완료 기준" /><StatCard label="영업성과" value={`${salesPerformance.salesPerformanceCount}건`} detail="추가 진행 예정" /><StatCard label="영업성과 전환율" value={salesPerformance.salesPerformanceConversionRate == null ? "—" : `${salesPerformance.salesPerformanceConversionRate.toFixed(1)}%`} detail="전체 영업 요청 대비" /></div>
    <div className="event-performance-sales-status"><div className="event-performance-subsection-heading"><h4>영업 처리 현황</h4><span>전체 {total}건</span></div><div className="event-performance-status-bar" aria-label={`영업 처리 현황 전체 ${total}건`}>{statuses.map(([label, count, tone]) => <i key={tone} className={`status-${tone}`} style={{ width: total ? `${(count / total) * 100}%` : "0%" }} title={`${label} ${count}건`} />)}</div><div className="event-performance-chart-legend sales-performance-status-legend">{statuses.map(([label, count, tone]) => <span key={tone}><i className={`status-${tone}`} />{label}<strong>{count}건{total ? ` · ${((count / total) * 100).toFixed(1)}%` : ""}</strong></span>)}</div>{!total && <p className="event-performance-empty-copy">영업 전달 기록이 없어요.</p>}<p className="event-performance-note">과거 후속 연락 기록과 부서별 요청함을 통합 집계합니다.</p></div>
  </div>;
}
