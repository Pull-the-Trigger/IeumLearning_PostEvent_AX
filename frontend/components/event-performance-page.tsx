"use client";

/* eslint-disable @typescript-eslint/no-unused-vars */

import Link from "next/link";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { BarChart3, ChevronDown, CircleHelp, X } from "lucide-react";
import { createPortal } from "react-dom";
import { initialThankYouEvents, type CustomerProfile, type ThankYouEvent } from "@/lib/thank-you-mail-data";
import { EmptyState } from "@/components/empty-state";
import { md } from "@/components/mail-common";
import { PageHeader } from "@/components/page-header";
import { apiGet } from "@/lib/api";
import { getSalesPerformance, type SalesPerformance } from "@/lib/sales-api";
import { readSurveyResponses } from "@/lib/survey-data";
import { useModalClose } from "@/lib/use-modal-close";

type Metric = { label: string; value?: string; detail?: string; empty?: string };
type PerformanceMode = "actual" | "sample";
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
  /** department_requests.sales_lead = 1, 문의/맞춤 메일 건 하나당 1건 */
  salesInquiryCount?: number | null;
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

let activeQ4Analysis: PerformanceEvent["q4TopicAnalysis"];
let activeQ5Analysis: PerformanceEvent["q5TopicAnalysis"];
const SalesPerformanceContext = createContext<{ event: PerformanceEvent; mode: PerformanceMode; salesPerformance: SalesPerformance | null } | null>(null);

function toPerformanceEvent(data: PerformanceResponse): PerformanceEvent {
  activeQ4Analysis = data.q4TopicAnalysis;
  activeQ5Analysis = data.q5TopicAnalysis;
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
    followupStats: data.followupStats,
  };
}


export function EventPerformancePage() {
  const [eventId, setEventId] = useState("");
  const [detailModal, setDetailModal] = useState<DetailModal>(null);
  const [actualEvents, setActualEvents] = useState<EventOption[]>([]);
  const [actualEvent, setActualEvent] = useState<PerformanceEvent | null>(null);
  const [salesPerformance, setSalesPerformance] = useState<SalesPerformance | null>(null);
  const responses = [] as ReturnType<typeof readSurveyResponses>;
  // API를 불러오지 못하면(error) 예시 데이터(initialThankYouEvents·sample*)로 보여 주고 "예시 데이터" 배지를 붙인다
  const [apiState, setApiState] = useState<"loading" | "ready" | "empty" | "error">("loading");
  const fallback = apiState === "error";
  const mode: PerformanceMode = fallback ? "sample" : "actual";
  // 처음 행사: /events 목록의 첫 행사 (E07 테스트 행사 제외)
  useEffect(() => {
    let cancelled = false;
    apiGet<EventOption[]>("/events").then((events) => {
      if (cancelled) return;
      const visible = events.filter((item) => !item.eventId.toUpperCase().includes("E07"));
      setActualEvents(visible);
      if (visible.length) setEventId(visible[0].eventId); else setApiState("empty");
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
      if (!cancelled) setSalesPerformance(data);
    }).catch(() => {
      if (!cancelled) setSalesPerformance(null);
    });
    return () => { cancelled = true; setSalesPerformance(null); };
  }, [eventId, fallback]);
  const sampleEvent = initialThankYouEvents.find((item) => item.id === eventId) ?? initialThankYouEvents[0];
  const event: PerformanceEvent | null = fallback ? sampleEvent : actualEvent;
  const options: EventChoice[] = fallback ? initialThankYouEvents.map((item) => ({ eventId: item.id, eventName: item.name, eventDate: item.eventDate })) : actualEvents;
  useEffect(() => { if (!detailModal) return; const previous = document.body.style.overflow; document.body.style.overflow = "hidden"; return () => { document.body.style.overflow = previous; }; }, [detailModal]);
  const header = <PageHeader href="/sales/event-performance" description="행사별 참여 현황, 참가자 반응 및 후속 연락 성과를 확인합니다." badge={fallback ? "예시 데이터" : undefined} />;
  if (!event) return <div className="mail-page event-performance-page">{header}<section className="mail-card"><EmptyState message={apiState === "empty" ? "행사가 없어요. 데이터 관리 › 행사에서 먼저 등록해 주세요." : "불러오는 중…"} /></section></div>;
  const metrics = buildMetrics(event);
  return <SalesPerformanceContext.Provider value={{ event, mode, salesPerformance: mode === "actual" ? salesPerformance : null }}><div className="mail-page event-performance-page">
    {header}
    <section className="mail-card event-performance-head">
      <EventPicker options={options} selected={event} onSelect={setEventId} />
      <p className="event-performance-head-meta">개최 {md(event.eventDate)} · 신청 {event.appliedCount}명 · 참석 {event.attendedCount}명</p>
      <div className="event-performance-metric-grid">{metrics.map((metric) => <MetricCard key={metric.label} metric={metric} />)}</div>
    </section>
    <section className="mail-section event-performance-analysis-section"><div className="mail-section-heading"><div><h2>행사 성과 분석</h2><p>현재 연결된 행사 데이터만 사용하여 지표를 계산합니다.</p></div></div><div className="event-performance-analysis-grid">
      <PerformancePanel number="01" title="행사 참여 성과"><ParticipationPanel event={event} /></PerformancePanel>
      <PerformancePanel number="02" title="참석 고객 분석"><CustomerPanel event={event} mode={mode} /></PerformancePanel>
      <PerformancePanel number="03" title="고객 경험 및 만족도"><SurveySummary event={event} responses={responses} mode={mode} onDetail={() => setDetailModal("survey")} /></PerformancePanel>
      <PerformancePanel number="04" title="고객 관심사 및 수요 분석"><InterestSummary event={event} mode={mode} onDetail={() => setDetailModal("interest")} /></PerformancePanel>
      <PerformancePanel number="05" title="행사 후속 관리 성과"><FollowupPanel event={event} mode={mode} /></PerformancePanel>
      <PerformancePanel number="06" title="영업 성과"><UnavailableSalesPanel /></PerformancePanel>
    </div></section>
    {detailModal === "survey" && <SurveyDetailModal event={event} responses={responses} mode={mode} onClose={() => setDetailModal(null)} />}
    {detailModal === "interest" && <InterestDetailModal event={event} mode={mode} onClose={() => setDetailModal(null)} />}
  </div></SalesPerformanceContext.Provider>;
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
  const salesInquiry = event.salesInquiryCount;
  return [
    { label: "참석률", value: event.appliedCount ? percent(event.attendedCount, event.appliedCount) : undefined, detail: `참석 ${event.attendedCount}명 / 신청 ${event.appliedCount}명`, empty: "신청자가 없어요" },
    { label: "설문 응답률", value: event.attendedCount ? percent(event.surveyCount, event.attendedCount) : undefined, detail: `응답 ${event.surveyCount}건 / 참석 ${event.attendedCount}명`, empty: "참석자가 없어요" },
    { label: "마케팅 수신 동의", value: `${consentCount}명`, detail: event.attendedCount ? `참석자의 ${percent(consentCount, event.attendedCount)}` : undefined },
    { label: "후속 연락 완료", value: followup ? percent(followup.done, followup.total) : undefined, detail: followup ? `완료 ${followup.done}건 / 대상 ${followup.total}건` : undefined, empty: NOT_READY },
    { label: "영업 문의 집계", value: salesInquiry == null ? undefined : `${salesInquiry}건`, detail: "부서 회신에서 영업 문의로 집계한 건", empty: NOT_READY },
  ];
}
function MetricCard({ metric }: { metric: Metric }) { return <article className="event-performance-metric-card"><span>{metric.label}</span>{metric.value == null ? <EmptyState message={metric.empty ?? NOT_READY} /> : <><strong>{metric.value}</strong>{metric.detail && <small>{metric.detail}</small>}</>}</article>; }
function PerformancePanel({ number, title, children }: { number: string; title: string; children: ReactNode }) { const sales = useContext(SalesPerformanceContext); const content = number === "06" && sales ? <SalesPerformancePanel event={sales.event} mode={sales.mode} salesPerformance={sales.salesPerformance} /> : children; return <article className="event-performance-panel"><div className="event-performance-panel-heading"><span>{number}</span><h3>{title}</h3></div>{content}</article>; }
function ParticipationPanel({ event }: { event: ThankYouEvent }) { const absent = Math.max(event.appliedCount - event.attendedCount, 0); const attendance = event.appliedCount ? (event.attendedCount / event.appliedCount) * 100 : 0; return <div className="event-performance-participation"><div className="event-performance-inline-stats"><Stat label="신청 인원" value={`${event.appliedCount}명`} /><Stat label="참석 인원" value={`${event.attendedCount}명`} /><Stat label="불참 인원" value={`${absent}명`} /></div><Progress label="참석률" value={attendance} /><Progress label="불참률" value={100 - attendance} muted /></div>; }

function CustomerPanel({ event, mode }: { event: PerformanceEvent; mode: PerformanceMode }) {
  const stats = event.customerStats;
  const distribution = mode === "sample" ? sampleRoleDistribution : event.roleDistribution ?? [];
  const total = mode === "sample" ? sampleRoleDistribution.reduce((sum, item) => sum + item.count, 0) : event.attendedCount;
  return <div className="event-performance-customer-panel">
    <div className="event-performance-inline-stats"><Stat label="참여 기업" value={`${stats?.companyCount ?? 0}개`} /><Stat label="첫 참여 고객" value={`${stats?.firstParticipationCount ?? 0}명`} /><Stat label="재참여 고객" value={`${stats?.returningParticipationCount ?? 0}명`} /><Stat label="수신 동의 고객" value={`${stats?.consentCount ?? 0}명`} /></div>
    <div className="event-performance-role-distribution"><div className="event-performance-subsection-heading"><h4>참석 고객 직무 분포</h4><span>{total}명 기준</span></div>{distribution.length ? distribution.map((item) => <Progress key={item.label} label={item.label} value={item.rate} count={`${item.count}명 · ${item.rate.toFixed(1)}%`} />) : <UnavailableState label="직무 정보가 없어 분포를 표시할 수 없습니다." />}</div>
    <p className="event-performance-note">실제 참석자만 대상으로 직무 분포를 집계합니다.</p>
  </div>;
}
function SurveySummary({ event, responses, mode, onDetail }: { event: PerformanceEvent; responses: ReturnType<typeof readSurveyResponses>; mode: PerformanceMode; onDetail: () => void }) { const sample = mode === "sample"; const total = sample ? 14 : event.surveyCount; const identified = sample ? 12 : event.surveyIdentifiedCount; const missing = sample ? 2 : event.surveyAnonymousCount; const rate = sample ? 17.5 : event.attendedCount ? (total / event.attendedCount) * 100 : 0; const stats = event.surveyStats; const scores = sample ? ["4.5 / 5", "4.3 / 5", "8.6 / 10"] : stats && stats.q1Average !== null ? [`${stats.q1Average.toFixed(1)} / 5`, `${stats.q2Average?.toFixed(1) ?? "미확인"} / 5`, `${stats.q3Average?.toFixed(1) ?? "미확인"} / 10`] : ["미확인", "미확인", "미확인"]; return <div className="event-performance-survey-panel"><div className="event-performance-survey-stats">{[["유효 응답", `${total}건`], ["응답률", `${rate.toFixed(1)}%`], ["이메일 입력", `${identified}건`], ["이메일 미입력", `${missing}건`]].map(([label, value]) => <StatCard key={label} label={label} value={value} />)}</div><div className="event-performance-score-grid">{["행사 만족도", "업무 도움 정도", "추천 의향"].map((label, index) => <div className="event-performance-score-item" key={label}><span>{label}</span><strong>{scores[index]}</strong></div>)}</div><div className="event-performance-panel-action"><button className="text-button" type="button" onClick={onDetail}>만족도 상세 분석 <span aria-hidden="true">›</span></button></div></div>; }
function InterestSummary({ event, mode, onDetail }: { event: PerformanceEvent; mode: PerformanceMode; onDetail: () => void }) { const sample = mode === "sample"; const stats = event.surveyStats; const adoptionValid = sample ? 14 : stats?.adoptionValid ?? 0; const adoptionCount = sample ? 9 : (stats?.adoptionYes ?? 0) + (stats?.adoptionReview ?? 0); const contactValid = sample ? 14 : stats?.contactValid ?? 0; const contactCount = sample ? 6 : stats?.contactYes ?? 0; const adoption = adoptionValid ? `${((adoptionCount / adoptionValid) * 100).toFixed(1)}%` : "미확인"; const contact = contactValid ? `${((contactCount / contactValid) * 100).toFixed(1)}%` : "미확인"; const top = sample ? sampleQuestionTypes.slice(0, 3) : event.questionTypeAnalysis?.topTypes ?? []; return <div className="event-performance-interest-panel"><div className="event-performance-interest-metrics"><StatCard label="AI 교육·진단 도입 검토" value={adoption} detail={sample ? "9건 / 14건" : `${adoptionCount}건 / ${adoptionValid}건`} /><StatCard label="연락 희망" value={contact} detail={sample ? "6건 / 14건" : `${contactCount}건 / ${contactValid}건`} /></div><div className="event-performance-subsection event-performance-top-types"><div className="event-performance-subsection-heading"><h4>주요 질문 유형 TOP 3</h4><span>{sample ? "전체 31건 기준" : `${event.questionTypeAnalysis?.validRespondents ?? 0}건 기준`}</span></div>{sample ? top.map(([label, count]) => <Progress key={label} label={label} value={(count / 31) * 100} count={`${count}건 · ${((count / 31) * 100).toFixed(1)}%`} />) : top.length ? top.map((item) => <Progress key={item.code} label={`${item.code} ${item.label}`} value={item.rate ?? 0} count={`${item.count}건 · ${(item.rate ?? 0).toFixed(1)}%`} />) : <UnavailableState label={event.questionTypeAnalysis?.status === "no_responses" ? "유효한 사전 질문 응답 없음" : "Q01~Q08 질문 분류 미완료"} />}</div><div className="event-performance-panel-action"><button className="text-button" type="button" onClick={onDetail}>고객 수요 상세 분석 <span aria-hidden="true">›</span></button></div></div>; }

function SurveyDetailModal({ event, responses, mode, onClose }: { event: PerformanceEvent; responses: ReturnType<typeof readSurveyResponses>; mode: PerformanceMode; onClose: () => void }) { const sample = mode === "sample"; const stats = event.surveyStats; const total = sample ? 14 : event.surveyCount; const identified = sample ? 12 : event.surveyIdentifiedCount; const missing = sample ? 2 : event.surveyAnonymousCount; const rate = sample ? 17.5 : event.attendedCount ? (total / event.attendedCount) * 100 : 0; const scores = sample ? ["4.5 / 5", "4.3 / 5", "8.6 / 10"] : [stats?.q1Average == null ? "미확인" : `${stats.q1Average.toFixed(1)} / 5`, stats?.q2Average == null ? "미확인" : `${stats.q2Average.toFixed(1)} / 5`, stats?.q3Average == null ? "미확인" : `${stats.q3Average.toFixed(1)} / 10`]; const npsItems: CountItem[] = stats ? [["추천", stats.q3Promoter], ["중립", stats.q3Neutral], ["비추천", stats.q3Detractor]] : []; return <AnalysisModal title="고객 경험 및 만족도 상세 분석" event={event} mode={mode} onClose={onClose}><section className="event-performance-detail-full"><div className="event-performance-detail-heading"><h3>설문 응답 현황</h3><span>전체 참석자 {event.attendedCount}명</span></div><div className="event-performance-survey-stats">{[["유효 응답", `${total}건`], ["응답률", `${rate.toFixed(1)}%`], ["이메일 입력", `${identified}건`], ["이메일 미입력", `${missing}건`]].map(([label, value]) => <StatCard key={label} label={label} value={value} />)}</div></section><section className="event-performance-detail-full"><h3>평균 평가 점수</h3><div className="event-performance-score-grid">{["행사 만족도", "업무 도움 정도", "추천 의향"].map((label, index) => <div className="event-performance-score-item event-performance-score-card" key={label}><span>{label}</span><strong>{scores[index]}</strong>{!sample && <small>{stats ? "DB 집계" : "상세 응답 없음"}</small>}</div>)}</div></section><div className="event-performance-detail-two-col"><section className="event-performance-detail-block"><h3>추천 의향 응답 분포</h3>{sample ? <StackedBar items={sampleNps} total={14} variant="nps" /> : stats && npsItems.some(([, count]) => count > 0) ? <StackedBar items={npsItems} total={npsItems.reduce((sum, [, count]) => sum + count, 0)} variant="nps" /> : <UnavailableState label="추천 의향 응답 없음" />}</section><section className="event-performance-detail-block"><h3>주요 긍정 평가 요인</h3><p className="event-performance-detail-caption">만족도 설문 자유 응답 분석</p>{sample ? <TopicList items={samplePositiveFactors} /> : event.positiveFactors?.length ? <TopicList items={event.positiveFactors} /> : <UnavailableState label="긍정 평가 요인 응답 없음" />}</section></div></AnalysisModal>; }

function InterestDetailModal({ event, mode, onClose }: { event: PerformanceEvent; mode: PerformanceMode; onClose: () => void }) { const sample = mode === "sample"; const stats = event.surveyStats; const analysis = event.questionTypeAnalysis; const adoptionValid = sample ? 14 : stats?.adoptionValid ?? 0; const contactValid = sample ? 14 : stats?.contactValid ?? 0; const adoptionItems: CountItem[] = sample ? sampleAdoption : [["예", stats?.adoptionYes ?? 0], ["검토 중", stats?.adoptionReview ?? 0], ["아니오", stats?.adoptionNo ?? 0]]; const contactItems: CountItem[] = sample ? sampleContact : [["연락 희망", stats?.contactYes ?? 0], ["연락 희망 없음", stats?.contactNo ?? 0]]; const adoptionCount = sample ? 9 : (stats?.adoptionYes ?? 0) + (stats?.adoptionReview ?? 0); const contactCount = sample ? 6 : stats?.contactYes ?? 0; const adoptionRate = adoptionValid ? `${((adoptionCount / adoptionValid) * 100).toFixed(1)}%` : "미확인"; const contactRate = contactValid ? `${((contactCount / contactValid) * 100).toFixed(1)}%` : "미확인"; return <AnalysisModal title="고객 관심사 및 수요 상세 분석" event={event} mode={mode} onClose={onClose}><section className="event-performance-detail-full"><h3>핵심 수요 지표</h3><div className="event-performance-interest-metrics"><StatCard label="AI 교육·진단 도입 검토" value={adoptionRate} detail={sample ? "9건 / 14건" : `${adoptionCount}건 / ${adoptionValid}건`} /><StatCard label="연락 희망" value={contactRate} detail={sample ? "6건 / 14건" : `${contactCount}건 / ${contactValid}건`} /></div></section><div className="event-performance-detail-two-col"><section className="event-performance-detail-block"><div className="event-performance-detail-heading"><h3>주요 질문 유형</h3><span>{sample ? "전체 31건 기준" : `${analysis?.validRespondents ?? 0}건 기준`}</span></div>{sample ? sampleQuestionTypes.map(([label, count]) => <Progress key={label} label={label} value={(count / 31) * 100} count={`${count}건 · ${((count / 31) * 100).toFixed(1)}%`} />) : analysis?.allTypes.length ? analysis.allTypes.map((item) => <Progress key={item.code} label={`${item.code} ${item.label}`} value={item.rate} count={`${item.count}건 · ${item.rate.toFixed(1)}%`} />) : <UnavailableState label="Q01~Q08 질문 분류 미완료" />}{!sample && analysis && <p className="event-performance-note">유효 질문 응답자 {analysis.validRespondents}건 · 미분류 {analysis.unclassifiedCount}건 · 미분석 {analysis.unanalyzedCount}건. 복수 분류 시 비율 합계가 100%를 초과할 수 있습니다.</p>}</section><section className="event-performance-detail-block"><h3>향후 희망 교육 주제</h3>{sample ? <TopicList items={sampleTopics} /> : <UnavailableState label="Q5 희망 주제 분석 미완료" />}</section><section className="event-performance-detail-block"><h3>AI 교육·진단 도입 검토 응답</h3>{sample || adoptionValid > 0 ? <StackedBar items={adoptionItems} total={adoptionValid} variant="adoption" /> : <UnavailableState label="Q6 유효 응답 없음" />}</section><section className="event-performance-detail-block"><h3>연락 희망 응답</h3>{sample || contactValid > 0 ? <><StackedBar items={contactItems} total={contactValid} variant="contact" /><div className="event-performance-contact-warning"><strong>연락처 확인 필요: {sample ? 2 : stats?.contactNeedsVerification ?? 0}건</strong><span>연락 희망 응답 중 고객 식별 또는 연락 가능한 정보 확인이 필요한 응답</span></div></> : <UnavailableState label="Q7 유효 응답 없음" />}</section></div></AnalysisModal>; }

function AnalysisModal({ title, event, mode, onClose, children }: { title: string; event: ThankYouEvent; mode: PerformanceMode; onClose: () => void; children: ReactNode }) { useModalClose({ onClose }); return createPortal(<div className="modal-backdrop event-performance-analysis-backdrop" role="presentation"><div className="event-performance-analysis-modal" role="dialog" aria-modal="true" aria-label={title}><div className="modal-header"><div><p className="eyebrow">EVENT PERFORMANCE ANALYSIS</p><h2>{title}</h2><p>{event.name} · {event.id}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="상세 분석 닫기"><X size={20} /></button></div><div className="event-performance-analysis-modal-body">{children}</div><div className="modal-footer"><span>{mode === "sample" ? "예시 데이터 · 화면 검토용" : ""}</span><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div></div></div>, document.body); }
function StackedBar({ items, total, variant }: { items: readonly CountItem[]; total: number; variant: string }) { return <div className={`event-performance-stacked-chart ${variant}`}><div className="event-performance-stacked-bar">{items.map(([label, count]) => <i key={label} style={{ width: `${(count / total) * 100}%` }} title={`${label} ${count}건`} />)}</div><div className="event-performance-chart-legend">{items.map(([label, count]) => <span key={label}><i />{label} · {count}건 · {((count / total) * 100).toFixed(1)}%</span>)}</div></div>; }
function FollowupPanel({ event, mode }: { event: PerformanceEvent; mode: PerformanceMode }) {
  const sample = mode === "sample";
  const stats = event.thankYouStats;
  const statusLabel = stats?.status === "not_loaded" ? "미적재" : stats?.status === "no_targets" || stats?.status === "excluded" ? "해당 없음" : stats?.status === "partial" ? "미확인" : stats?.completionRate == null ? "미확인" : `${stats.completionRate.toFixed(1)}%`;
  const countLabel = stats?.status === "partial" ? `초안 ${stats.draftCount}/${stats.expectedTargetCount}` : stats?.status === "not_loaded" ? "미확인" : stats?.targetCount == null ? "미확인" : `${stats.completedCount}/${stats.targetCount}`;
  const durationLabel = stats?.durationStatus === "complete" && stats.durationDays != null ? `${stats.durationDays}일` : stats?.durationStatus === "in_progress" ? "발송 진행 중" : stats?.durationStatus === "not_loaded" ? "미적재" : stats?.durationStatus === "not_applicable" ? "해당 없음" : "미확인";
  const deadlineLabel = stats?.deadlineStatus === "compliant" ? "준수" : stats?.deadlineStatus === "overdue" ? "미준수" : stats?.deadlineStatus === "in_progress" ? "진행 중" : stats?.deadlineStatus === "not_loaded" ? "미적재" : stats?.deadlineStatus === "not_applicable" ? "해당 없음" : "미확인";
  const cards = sample
    ? [["감사 메일", "100.0%", "80/80", "발송 완료 / 발송 대상"], ["개인 맞춤 메일", "85.0%", "51/60", "발송 완료 / 발송 대상"], ["전체 문의 답변", "80.0%", "16/20", "답변 완료 / 전체 문의"]]
    : [["감사 메일", statusLabel, countLabel, "발송 완료 / 최종 발송 대상"], ["개인 맞춤 메일", "미연동", "미확인", "발송 완료 / 발송 대상"], ["전체 문의 답변", "미연동", "미확인", "답변 완료 / 전체 문의"]];
  return <div className="event-performance-followup-panel"><div className="event-performance-followup-cards">{cards.map(([label, ratio, count, detail]) => <div className="event-performance-followup-card" key={label}><span>{label}</span><strong>{ratio}</strong><b>{count}</b><small>{detail}</small></div>)}</div><div className="event-performance-supporting-metrics"><Stat label="감사 메일 발송 소요 기간" value={sample ? "1일" : durationLabel} /><Stat label="감사 메일 발송 기한" value={sample ? "준수" : deadlineLabel} /><Stat label="개인 맞춤 메일 기한 준수율" value={sample ? "92.2%" : "미연동"} /></div></div>;
}
function TopicList({ items }: { items: readonly CountItem[] }) { return <ul className="event-performance-topic-list">{items.map(([label, count]) => { const rate = activeQ4Analysis?.topics.find((item) => item.label === label)?.rate; return <li key={label}><span>{label}</span><strong>{count}건{rate == null ? "" : ` · ${rate.toFixed(1)}%`}</strong></li>; })}</ul>; }
function StoredTopicList({ analysis }: { analysis?: { status: string; topics: { label: string; count: number; rate: number }[] } }) {
  if (!analysis || analysis.status === "not_started" || analysis.status === "failed") return <UnavailableState label={analysis?.status === "failed" ? "주제 분석 실패" : "주제 분석 미완료"} />;
  if (!analysis.topics.length) return <UnavailableState label="분석 가능한 자유 응답 없음" />;
  return <ul className="event-performance-topic-list">{analysis.topics.map((item) => <li key={item.label}><span>{item.label}</span><strong>{item.count}건 · {item.rate.toFixed(1)}%</strong></li>)}</ul>;
}
function StatCard({ label, value, detail }: { label: string; value: string; detail?: string }) { return <div className="event-performance-survey-stat-card"><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</div>; }
function UnavailableSalesPanel() { return <div className="event-performance-unavailable"><BarChart3 size={22} /><strong>영업 성과는 아직 연동되지 않았습니다.</strong><p>실제 영업 전달·처리 데이터가 연결되면 이 영역에서 확인할 수 있습니다.</p></div>; }
function UnavailableState({ label }: { label: string }) { if (label.startsWith("Q5 ")) return <StoredTopicList analysis={activeQ5Analysis} />; return <div className="event-performance-unavailable"><CircleHelp size={18} /><span>{label}</span></div>; }
function Stat({ label, value }: { label: string; value: string }) { return <div><span>{label}</span><strong>{value}</strong></div>; }
function Progress({ label, value, count, muted = false }: { label: string; value: number; count?: string; muted?: boolean }) { const safeValue = Math.max(0, Math.min(100, value)); return <div className={`event-performance-progress ${muted ? "muted" : ""}`}><div><span>{label}</span><strong>{count ?? `${safeValue.toFixed(1)}%`}</strong></div><div className="event-performance-progress-track"><i style={{ width: `${safeValue}%` }} /></div></div>; }
function SalesPerformancePanel({ event, mode, salesPerformance }: { event: PerformanceEvent; mode: PerformanceMode; salesPerformance: SalesPerformance | null }) {
  if (mode === "sample") return <div className="event-performance-unavailable"><BarChart3 size={22} /><strong>예시 영업 성과 데이터가 없습니다.</strong><p>실제 데이터 보기에서 운영 DB 기반 영업 성과를 확인할 수 있습니다.</p><Link className="event-performance-followup-link" href={`/sales/event-performance/${event.id}`}>영업 성과 상세 분석 <span aria-hidden="true">→</span></Link></div>;
  if (!salesPerformance) return <div className="event-performance-unavailable"><BarChart3 size={22} /><strong>영업 성과를 불러오는 중입니다.</strong><p>영업 성과 API를 조회하고 있습니다.</p></div>;
  const candidateRate = salesPerformance.attendedCount ? (salesPerformance.uniqueCustomerCount / salesPerformance.attendedCount) * 100 : null;
  const transferredRate = salesPerformance.candidateCount ? ((salesPerformance.handoffStatus.transferred ?? 0) / salesPerformance.candidateCount) * 100 : null;
  const statuses = [["발송 대기", salesPerformance.processingStatus.waiting ?? 0, "waiting"], ["검토 대기", salesPerformance.processingStatus.reviewable ?? 0, "reviewable"], ["전달 완료", salesPerformance.processingStatus.transferred ?? 0, "transferred"], ["전달 제외", salesPerformance.processingStatus.excluded ?? 0, "excluded"], ["처리 보류", salesPerformance.processingStatus.hold ?? 0, "hold"], ["상태 미확인", salesPerformance.processingStatus.unknown ?? 0, "unknown"]] as const;
  return <div className="event-performance-sales-panel"><div className="event-performance-sales-metrics"><StatCard label="영업 후보 고객" value={`${salesPerformance.uniqueCustomerCount}명`} detail={candidateRate == null ? "참석자 없음" : `참석자 대비 ${candidateRate.toFixed(1)}%`} /><StatCard label="영업 후보 기업" value={`${salesPerformance.uniqueCompanyCount}개`} detail="기업 키 기준 중복 제거" /><StatCard label="영업 전달 완료" value={`${salesPerformance.handoffStatus.transferred ?? 0}명`} detail={transferredRate == null ? "후보 없음" : `전체 후보 대비 ${transferredRate.toFixed(1)}%`} /></div><div className="event-performance-sales-status"><div className="event-performance-subsection-heading"><h4>영업 후보 처리 현황</h4><span>전체 {salesPerformance.candidateCount}명</span></div><div className="event-performance-status-bar">{statuses.filter(([, count]) => count > 0).map(([label, count, tone]) => <i key={tone} className={`status-${tone}`} style={{ width: `${salesPerformance.candidateCount ? (count / salesPerformance.candidateCount) * 100 : 0}%` }} title={`${label} ${count}명`} />)}</div><div className="event-performance-chart-legend">{statuses.filter(([, count]) => count > 0).map(([label, count, tone]) => <span key={tone}><i className={`status-${tone}`} />{label} · {count}명 · {salesPerformance.candidateCount ? ((count / salesPerformance.candidateCount) * 100).toFixed(1) : "0.0"}%</span>)}</div></div><div className="event-performance-followup-links"><Link href={`/sales/event-performance/${event.id}`}>영업 성과 상세 분석 <span aria-hidden="true">→</span></Link></div></div>;
}
