"use client";

import { createPortal } from "react-dom";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CalendarCheck, Check, ChevronLeft, ChevronRight, Pencil, RefreshCw, RotateCcw, Search, Send, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes } from "@/components/inquiry-common";
import { DateField as ScheduleDateField, TimeFields } from "@/components/newsletter-page";
import { nowOn } from "@/components/newsletter-wizard";
import { LoadError } from "@/components/mail-common";
import { StatusText } from "@/components/status-text";
import { PageHeader } from "@/components/page-header";
import { createContentDraft, setContentSignature, getRecommendationType, recommendationTypes, type ContentMailDraft, type ContentMailStatus, type ContentPublication, type Recommendation, type RecommendationType, hasStory } from "@/lib/personal-content-data";
import type { Publication } from "@/lib/newsletter-data";
import { ApiError } from "@/lib/api";
import { CONTENT_SAVE_FAILED, getPersonalContent, listContentDrafts, migrateLegacyContentDrafts, saveContentDraft, saveContentDrafts } from "@/lib/personal-content-api";
import type { StatusTone } from "@/lib/dashboard-data";
import { getHealth } from "@/lib/thanks-api";
import { useModalClose } from "@/lib/use-modal-close";

const statusLabels: Record<ContentMailStatus, string> = { draft: "검토 대기", review: "검토 완료", scheduled: "발송 예정", sent: "발송 완료" };
const statusTones: Record<ContentMailStatus, StatusTone> = { draft: "pending", review: "pending", scheduled: "pending", sent: "complete" };
/** 글 상태는 메일 상태 4개 + 이번 회차에 보낼 사람이 없는 글 */
type PublicationStatus = ContentMailStatus | "none";
const publicationLabels: Record<PublicationStatus, string> = { ...statusLabels, none: "추천 없음" };
const publicationTones: Record<PublicationStatus, StatusTone> = { ...statusTones, none: "muted" };
const statusKeys = Object.keys(statusLabels) as ContentMailStatus[];
const publicationStatusKeys = Object.keys(publicationLabels) as PublicationStatus[];
/** 화면에 보이는 메일 상태. 저장값 review 라도 검토 전(reviewed=false: 직접 수정·일괄 생성)이면 "검토 대기" */
const viewStatus = (draft?: ContentMailDraft): ContentMailStatus => !draft || (draft.status === "review" && !draft.reviewed) ? "draft" : draft.status;
const SCHEDULE_FORMAT = /^(\d{4}-(\d{2})-(\d{2})) (\d{2}:\d{2})$/;
/** 화면 표시용 이름: "질문 연계형" → "질문 연계" (코드 R01~R06 은 화면에 쓰지 않음) */
const reasonName = (code: RecommendationType) => getRecommendationType(code).label.replace(/형$/, "");
/** "2026-07-05" → "07.05" */
const shortDate = (date: string) => date.slice(5).replace("-", ".");

export function PersonalContentPage() {
  const [statusFilter, setStatusFilter] = useState<"all" | PublicationStatus>("all");
  const [query, setQuery] = useState("");
  const [topic, setTopic] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [selectedPublication, setSelectedPublication] = useState<Publication | null>(null);
  const [overviewType, setOverviewType] = useState<RecommendationType | "all">("all");
  const [selectedRecommendation, setSelectedRecommendation] = useState<Recommendation | null>(null);
  const [drafts, setDrafts] = useState<Record<string, ContentMailDraft>>({});
  // 백엔드(/personal-content)가 3분기 실제 기록으로 고른 추천과 저장된 초안
  const [publications, setPublications] = useState<Publication[]>([]);
  const [apiRecommendations, setApiRecommendations] = useState<Record<string, Recommendation[]>>({});
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">("loading");
  const [attempt, setAttempt] = useState(0);
  const [migrateFailed, setMigrateFailed] = useState(false);
  // 기준일(백엔드 today()). null 불러오는 중, "" 실패
  const [today, setToday] = useState<string | null>(null);
  useEffect(() => { getHealth().then((health) => setToday(health.today)).catch(() => setToday("")); }, [attempt]);
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 15000);
    let cancelled = false;
    const load = async () => {
      // 브라우저에 남은 초안을 먼저 옮겨야 목록에 같이 보임
      let migrated = true;
      try { await migrateLegacyContentDrafts(); } catch { migrated = false; }
      try {
        const [data, saved] = await Promise.all([getPersonalContent(controller.signal), listContentDrafts(controller.signal)]);
        if (cancelled) return;
        setContentSignature(data.signature ?? "");
        setPublications(data.publications);
        setApiRecommendations(data.recommendations);
        setDrafts(Object.fromEntries(saved.items.map((item) => [item.recommendationId, item])));
        setMigrateFailed(!migrated);
        setLoadState("ready");
      } catch {
        if (!cancelled) setLoadState("error");
      } finally {
        window.clearTimeout(timer);
      }
    };
    void load();
    return () => { cancelled = true; window.clearTimeout(timer); controller.abort(); };
  }, [attempt]);
  const retry = () => { setLoadState("loading"); setToday(null); setAttempt((current) => current + 1); };
  const recommendationsFor = (publication: Publication) => apiRecommendations[publication.id] ?? [];
  const publicationRows = useMemo(() => publications.map((publication) => ({ publication, recommendations: apiRecommendations[publication.id] ?? [] })), [publications, apiRecommendations]);
  const topics = [...new Set(publications.map((item) => item.topic))];
  const filtered = publicationRows.filter(({ publication, recommendations }) => { const haystack = `${publication.title} ${publication.topic}`.toLowerCase(); const status = getPublicationStatus(recommendations, drafts); return (!query || haystack.includes(query.toLowerCase())) && (topic === "all" || publication.topic === topic) && (!from || publication.publishedAt >= from) && (!to || publication.publishedAt <= to) && (statusFilter === "all" || status === statusFilter) && (overviewType === "all" || recommendations.some((item) => item.type === overviewType && (overviewType === "R03" ? item.excludedReason?.startsWith("영업 담당 전달") : overviewType === "R05" ? item.excludedReason?.startsWith("직무만") : isThisRound(item)))); });
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  /** 서버에 저장하고, 저장된 값(발송 시각 등)을 화면에 반영. 여러 건은 요청 한 번. 실패하면 오류를 던지고 화면은 그대로 */
  async function updateDrafts(recommendations: Recommendation[], change: Partial<ContentMailDraft>) {
    const next = recommendations.map((recommendation) => {
      const publication = publications.find((item) => item.id === recommendation.publicationId)!;
      return { ...(drafts[recommendation.id] ?? createContentDraft(recommendation, publication)), ...change };
    });
    const saved = next.length === 1 ? [await saveContentDraft(next[0])] : (await saveContentDrafts(next)).items;
    setDrafts((current) => ({ ...current, ...Object.fromEntries(saved.map((item) => [item.recommendationId, item])) }));
    return saved;
  }
  const updateDraft = async (recommendation: Recommendation, change: Partial<ContentMailDraft>) => (await updateDrafts([recommendation], change))[0];
  function resetFilters() { setQuery(""); setTopic("all"); setStatusFilter("all"); setFrom(""); setTo(""); setPage(1); }
  function openPublication(publication: Publication) { setSelectedPublication(publication); setSelectedRecommendation(null); }
  // 같은 고객에게 다른 글 콘텐츠 메일이 기준일 앞뒤 14일 안에 발송·예약됐는지 (2주에 1편, REQ-B04)
  // 발송·예약 날짜를 모르거나 기준일을 못 불러왔으면 안전하게 막는다
  const withinTwoWeeks = (item: ContentMailDraft) => { const day = (item.sentAt || item.scheduledAt || "").slice(0, 10); if (!day || !today) return true; const gap = Math.abs(Date.parse(`${day}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000; return Number.isNaN(gap) || gap < 14; };
  const otherSentTitle = (recommendation: Recommendation) => { const found = Object.entries(drafts).find(([key, item]) => key !== recommendation.id && key.endsWith(`:${recommendation.customer.id}`) && (item.status === "sent" || item.status === "scheduled") && withinTwoWeeks(item)); return found ? publications.find((item) => item.id === found[0].split(":")[0])?.title ?? "다른 글" : undefined; };
  /** 일괄 흐름: 고른 사람을 상태별로 나눔 (발송 완료·예정 / 발송 제외 / 검토 대기 / 검토 완료 / 검토 완료지만 2주 안에 다른 글) */
  function classifyBulk(items: Recommendation[]): BulkGroups {
    const groups: BulkGroups = { done: [], excluded: [], waiting: [], reviewed: [], twoWeeks: [] };
    for (const item of items) {
      const draft = drafts[item.id];
      const status = viewStatus(draft);
      if (status === "sent" || status === "scheduled") groups.done.push(item);
      else if (draft?.excluded) groups.excluded.push(item);
      else if (status === "review") (otherSentTitle(item) ? groups.twoWeeks : groups.reviewed).push(item);
      else groups.waiting.push(item);
    }
    return groups;
  }
  /** 검토 대기(초안 없음 포함)인 사람만 검토 완료로 저장. 이미 저장된 초안은 문안 그대로 */
  const reviewMany = async (items: Recommendation[]) => { await updateDrafts(items, { status: "review", reviewed: true }); };
  /** 검토 완료인 사람만 지금 발송, scheduledAt 이 있으면 예약 */
  const sendMany = async (items: Recommendation[], scheduledAt?: string) => { await updateDrafts(items, scheduledAt ? { status: "scheduled", scheduledAt } : { status: "sent" }); };
  const selectedRecommendations = selectedPublication ? recommendationsFor(selectedPublication).filter(isThisRound) : [];

  const allRecommendations = publicationRows.flatMap((row) => row.recommendations);
  const chipCount = (status: "all" | PublicationStatus) => status === "all" ? publicationRows.length : publicationRows.filter(({ recommendations }) => getPublicationStatus(recommendations, drafts) === status).length;
  const filterByStatus = (status: "all" | PublicationStatus) => { setStatusFilter(status); setPage(1); };

  const header = <PageHeader href="/broadcast/personal-content" description="새로 발행한 글을 관심 있을 참가자에게 골라 보내요." badge="발송 시뮬레이션" />;
  if (loadState !== "ready") return <div className="mail-page personal-content-page">{header}<section className="mail-card">{loadState === "loading" ? <p className="inquiry-note">불러오는 중…</p> : <LoadError onRetry={retry} />}</section></div>;

  return <div className="mail-page personal-content-page">
    {header}
    {migrateFailed && <p className="personal-content-notice" role="alert">{CONTENT_SAVE_FAILED}</p>}
    <CountBoxes items={statusKeys.map((status) => ({ label: statusLabels[status], count: chipCount(status), unit: "편", tone: statusTones[status], active: statusFilter === status, onClick: () => filterByStatus(statusFilter === status ? "all" : status) }))} />
    <section className="mail-card personal-content-reasons">
      <div className="personal-content-reasons-head"><h2>추천 이유별 참가자</h2><p>누르면 그 이유가 있는 글만 남아요 · 한 사람이 여러 글에 추천될 수 있어요</p></div>
      <div className="personal-content-reason-cards">{recommendationTypes.map((item) => {
        const handoff = false; // 12/2: 도입 검토형(R03)도 다른 유형처럼 이번 회차 추천으로 셈 (영업 전달 제외 없앰)
        const roleOnly = item.code === "R05";
        const matched = allRecommendations.filter((recommendation) => recommendation.type === item.code && (handoff ? recommendation.excludedReason?.startsWith("영업 담당 전달") : roleOnly ? recommendation.excludedReason?.startsWith("직무만") : isThisRound(recommendation)));
        const people = new Set(matched.map((recommendation) => recommendation.customer.id)).size;
        return <button type="button" key={item.code} className={`${overviewType === item.code ? "active" : ""} ${people ? "" : "is-zero"}`} aria-pressed={overviewType === item.code} onClick={() => { setOverviewType(overviewType === item.code ? "all" : item.code); setPage(1); }}><span>{reasonName(item.code)}</span><strong>{people}명</strong><small>{handoff ? "영업 전달 · 보내지 않음" : roleOnly ? "글 고를 때만 참고" : `추천 ${matched.length}건`}</small></button>;
      })}</div>
    </section>
    <section className="mail-card personal-content-list-card">
      <div className="newsletter-chip-row"><div className="thank-you-chips" role="group" aria-label="상태로 보기">{(["all", ...publicationStatusKeys] as const).map((status) => { const count = chipCount(status); return <button key={status} type="button" className={`${statusFilter === status ? "active" : ""} ${count ? "" : "is-empty"}`} aria-pressed={statusFilter === status} onClick={() => filterByStatus(status)}>{status === "all" ? "전체" : publicationLabels[status]} <span>{count}</span></button>; })}</div><button type="button" className="inquiry-reset" onClick={resetFilters} disabled={!query && topic === "all" && statusFilter === "all" && !from && !to} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button></div>
      <div className="personal-content-filters"><label className="search-input"><Search size={16} /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="콘텐츠 제목 및 주제 검색" /></label><select value={topic} aria-label="주제" onChange={(event) => { setTopic(event.target.value); setPage(1); }}><option value="all">전체 주제</option>{topics.map((item) => <option key={item}>{item}</option>)}</select><div className="personal-content-date-range"><span>발행일</span><DateField value={from} base={today || undefined} onChange={(value) => { setFrom(value); setPage(1); }} /><span>~</span><DateField value={to} base={today || undefined} onChange={(value) => { setTo(value); setPage(1); }} /></div></div>
      <div className="personal-content-table-wrap"><table className="recipient-table personal-content-table">
        <thead><tr><th>콘텐츠 제목</th><th>주제</th><th>발행일</th><th>추천 참가자</th><th>보낸 사람</th><th>상태</th><th aria-hidden="true" /></tr></thead>
        <tbody>{visible.map(({ publication, recommendations }) => {
          const status = getPublicationStatus(recommendations, drafts);
          const content = publication as ContentPublication;
          return <tr key={publication.id} className="personal-content-row" tabIndex={0} onClick={() => openPublication(publication)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openPublication(publication); } }}>
            <td><strong>{publication.title}</strong><small>{publication.channel}{content.external && content.note?.source ? ` · ${content.note.source}` : ""}</small></td>
            <td>{publication.topic}</td>
            <td>{shortDate(publication.publishedAt)}</td>
            <td>{recommendations.filter(isThisRound).length}명</td>
            <td>{recommendations.filter((item) => drafts[item.id]?.status === "sent").length}명</td>
            <td><StatusText tone={publicationTones[status]}>{publicationLabels[status]}</StatusText></td>
            <td className="personal-content-chevron" aria-hidden="true">›</td>
          </tr>;
        })}</tbody>
      </table>{!visible.length && <EmptyState message="조건에 맞는 발행 콘텐츠가 없습니다." />}</div>
      <div className="pagination"><span>전체 {filtered.length}편</span><div><select value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} aria-label="페이지당 콘텐츠 수"><option value="10">10편</option><option value="20">20편</option><option value="50">50편</option></select><button className="page-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="이전 페이지"><ChevronLeft size={15} /></button><span>{page} / {Math.max(1, Math.ceil(filtered.length / pageSize))}</span><button className="page-button" type="button" disabled={page >= Math.ceil(filtered.length / pageSize)} onClick={() => setPage(page + 1)} aria-label="다음 페이지"><ChevronRight size={15} /></button></div></div>
    </section>
    {selectedPublication && <RecommendationModal publication={selectedPublication} recommendations={recommendationsFor(selectedPublication)} drafts={drafts} onClose={() => { setSelectedPublication(null); setSelectedRecommendation(null); }} onOpenCustomer={setSelectedRecommendation} today={today} classify={classifyBulk} onReview={reviewMany} onSend={sendMany} />}
    {selectedPublication && selectedRecommendation && <ContentDraftModal key={selectedRecommendation.id} today={today} blockedBy={otherSentTitle(selectedRecommendation)} publication={selectedPublication} recommendation={selectedRecommendation} recommendations={selectedRecommendations} draft={drafts[selectedRecommendation.id] ?? createContentDraft(selectedRecommendation, selectedPublication)} onClose={() => setSelectedRecommendation(null)} onNavigate={setSelectedRecommendation} onChange={(change) => updateDraft(selectedRecommendation, change)} />}
  </div>;
}

/** 일괄 흐름에서 고른 사람의 상태별 묶음 */
type BulkGroups = { done: Recommendation[]; excluded: Recommendation[]; waiting: Recommendation[]; reviewed: Recommendation[]; twoWeeks: Recommendation[] };

/** 이번 회차에 보낼 사람: 제외 사유가 없고, 2주에 1편 규칙으로 고른 글(primary)인 경우. 같은 사람의 다른 글은 다음 회차 후보 */
const isThisRound = (item: Recommendation) => !item.excludedReason && item.primary !== false;
const isNextRound = (item: Recommendation) => !item.excludedReason && item.primary === false;
/** 글 상태. 검토 완료는 아직 안 보낸 사람(발송 제외 빼고) 전원이 검토해야 함 */
function getPublicationStatus(recommendations: Recommendation[], drafts: Record<string, ContentMailDraft>): PublicationStatus {
  const eligible = recommendations.filter(isThisRound);
  if (!eligible.length) return "none";
  if (eligible.every((item) => drafts[item.id]?.status === "sent")) return "sent";
  if (eligible.some((item) => drafts[item.id]?.status === "scheduled")) return "scheduled";
  const rest = eligible.filter((item) => drafts[item.id]?.status !== "sent" && !drafts[item.id]?.excluded);
  return rest.length && rest.every((item) => viewStatus(drafts[item.id]) === "review") ? "review" : "draft";
}

function DateField({ value, onChange, base: baseDate }: { value: string; onChange: (value: string) => void; base?: string }) { const [open, setOpen] = useState(false); const containerRef = useRef<HTMLDivElement>(null); const base = value ? new Date(`${value}T00:00:00`) : new Date(); const [month, setMonth] = useState(new Date(base.getFullYear(), base.getMonth(), 1)); const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate(); const offset = new Date(month.getFullYear(), month.getMonth(), 1).getDay(); useEffect(() => { if (!open) return; const outside = (event: MouseEvent) => { if (containerRef.current && !containerRef.current.contains(event.target as Node)) setOpen(false); }; const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } }; document.addEventListener("mousedown", outside); document.addEventListener("keydown", escape); return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", escape); }; }, [open]); return <div ref={containerRef} className="personal-content-date-field"><button type="button" onClick={() => { const shown = value || baseDate; setMonth(shown ? new Date(`${shown}T00:00:00`) : month); setOpen((current) => !current); }}>{value || "날짜 선택"}</button>{open && <div className="newsletter-calendar personal-content-calendar"><div className="newsletter-calendar-head"><strong>{month.getFullYear()}년 {month.getMonth() + 1}월</strong><div className="newsletter-calendar-nav"><button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))} aria-label="이전 달"><ChevronLeft size={14} /></button><button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))} aria-label="다음 달"><ChevronRight size={14} /></button></div></div><div className="newsletter-calendar-grid"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span>{Array.from({ length: offset }, (_, index) => <span key={`empty-${index}`} />)}{Array.from({ length: days }, (_, index) => { const day = index + 1; const date = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; return <button type="button" key={date} className={date === value ? "selected" : ""} onClick={() => { onChange(date); setOpen(false); }}>{day}</button>; })}</div></div>}</div>; }

function RecommendationModal({ publication, recommendations, drafts, today, classify, onClose, onOpenCustomer, onReview, onSend }: { publication: Publication; recommendations: Recommendation[]; drafts: Record<string, ContentMailDraft>; today: string | null; classify: (items: Recommendation[]) => BulkGroups; onClose: () => void; onOpenCustomer: (recommendation: Recommendation) => void; onReview: (items: Recommendation[]) => Promise<void>; onSend: (items: Recommendation[], scheduledAt?: string) => Promise<void> }) {
  useModalClose({ onClose });
  const [query, setQuery] = useState("");
  const [type, setType] = useState<RecommendationType | "all">("all");
  const [status, setStatus] = useState<ContentMailStatus | "all">("all");
  const [selected, setSelected] = useState<string[]>([]);
  const [showExcluded, setShowExcluded] = useState(false);
  const [showNext, setShowNext] = useState(false);
  const [createNotice, setCreateNotice] = useState<{ text: string; skipped: boolean } | null>(null);
  const eligible = recommendations.filter(isThisRound);
  const nextRound = recommendations.filter(isNextRound);
  const isHandoff = (item: Recommendation) => item.type === "R03" && Boolean(item.excludedReason?.startsWith("영업 담당 전달"));
  const filtered = recommendations.filter((item) => { const haystack = `${item.customer.name} ${item.customer.company} ${item.customer.title} ${item.customer.email}`.toLowerCase(); const itemStatus = viewStatus(drafts[item.id]); return (isThisRound(item) || (type === "R03" && isHandoff(item))) && (!query || haystack.includes(query.toLowerCase())) && (type === "all" || item.type === type) && (status === "all" || itemStatus === status); });
  const excluded = recommendations.filter((item) => item.excludedReason);
  // 발송 완료·발송 예정인 사람은 고를 수 없음 (발송 제외는 고를 수 있고 일괄 처리 때 건너뜀)
  const sentLabel = (item: Recommendation) => { const status = drafts[item.id]?.status; return status === "sent" ? "이미 발송했어요" : status === "scheduled" ? "발송 예정이에요" : ""; };
  const selectedItems = eligible.filter((item) => selected.includes(item.id) && !sentLabel(item));
  // 전체 선택·선택 해제는 지금 보이는 목록 기준
  const visibleIds = filtered.filter((item) => !item.excludedReason && !sentLabel(item)).map((item) => item.id);
  const changeSelected = (next: (current: string[]) => string[]) => { setCreateNotice(null); setSelected(next); };
  const [busy, setBusy] = useState(false);
  const [sendStep, setSendStep] = useState<"choose" | "schedule" | null>(null);
  const groups = classify(selectedItems);
  const reviewCount = groups.waiting.length;
  const sendCount = groups.reviewed.length;
  /** "n명 중 m명 ○○, k명은 …라 건너뛰었어요". label 은 "검토 완료"·"발송"·"예약 …" */
  const report = (count: number, label: string, skipped: [number, string][]) => {
    const list = skipped.filter(([n]) => n);
    const text = list.length ? `${selectedItems.length}명 중 ${count}명 ${label}, ${list.map(([n, reason]) => `${n}명은 ${reason}`).join(", ")} 건너뛰었어요` : `${selectedItems.length}명 ${label}했어요`;
    setCreateNotice({ text, skipped: list.length > 0 });
  };
  /** 저장 실패는 서버가 막은 사유(409)가 있으면 그 문구로 */
  const run = async (work: () => Promise<void>, done: () => void) => {
    setBusy(true);
    setCreateNotice(null);
    try { await work(); done(); return true; }
    catch (error) { setCreateNotice({ text: error instanceof ApiError && error.status === 409 && error.message ? error.message : CONTENT_SAVE_FAILED, skipped: true }); return false; }
    finally { setBusy(false); }
  };
  const reviewSelected = () => { const g = groups; void run(() => onReview(g.waiting), () => report(g.waiting.length, "검토 완료", [[g.done.length, "이미 발송·예약돼서"], [g.excluded.length, "발송 제외라"], [g.reviewed.length + g.twoWeeks.length, "이미 검토 완료라"]])); };
  const sendSelected = async (scheduledAt?: string) => {
    const g = groups;
    const ok = await run(() => onSend(g.reviewed, scheduledAt), () => report(g.reviewed.length, scheduledAt ? `예약(${scheduledAt.slice(5, 10).replace("-", ".")} ${scheduledAt.slice(11)})` : "발송", [[g.done.length, "이미 발송·예약돼서"], [g.excluded.length, "발송 제외라"], [g.twoWeeks.length, "2주 안에 다른 글을 받아서"], [g.waiting.length, "아직 검토 대기라"]]));
    if (ok) { setSelected((current) => current.filter((id) => !g.reviewed.some((item) => item.id === id))); setSendStep(null); }  // 발송·예약 처리된 사람만 선택 해제
    return ok;
  };
  const selectVisible = () => changeSelected((current) => [...current, ...visibleIds.filter((id) => !current.includes(id))]);
  const clearVisible = () => changeSelected((current) => current.filter((id) => !visibleIds.includes(id)));
  const reasonCount = (code: RecommendationType) => eligible.filter((item) => item.type === code).length;

  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal personal-content-recommendation-modal" role="dialog" aria-modal="true">
    <div className="modal-header"><div><h2>{publication.title}</h2><p>{publication.channel} · {publication.topic} · {publication.audience} · {shortDate(publication.publishedAt)} 발행 · <a href={publication.link} target="_blank" rel="noreferrer">원문 보기 ↗</a></p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div>
    <div className="thank-you-chips" role="group" aria-label="추천 이유로 보기">
      <button type="button" className={type === "all" ? "active" : ""} aria-pressed={type === "all"} onClick={() => setType("all")}>전체 <span>{eligible.length}명</span></button>
      {recommendationTypes.map((item) => { const count = reasonCount(item.code); return <button type="button" key={item.code} className={`${type === item.code ? "active" : ""} ${count ? "" : "is-empty"}`} aria-pressed={type === item.code} onClick={() => setType(type === item.code ? "all" : item.code)}>{reasonName(item.code)} <span>{count}명</span></button>; })}
    </div>
    <div className="modal-toolbar"><label className="search-input"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="이름, 회사, 직함, 이메일 검색" /></label><select className="select-sm" value={status} aria-label="발송 상태" onChange={(event) => setStatus(event.target.value as ContentMailStatus | "all")}><option value="all">전체 발송 상태</option>{statusKeys.map((key) => <option value={key} key={key}>{statusLabels[key]}</option>)}</select><button type="button" className="inquiry-reset" onClick={() => { setQuery(""); setType("all"); setStatus("all"); }} disabled={!query && type === "all" && status === "all"} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button></div>
    <div className="personal-content-recommendation-body"><table className="recipient-table personal-content-people-table">
      <thead><tr><th>선택</th><th>참가자</th><th>추천 이유</th><th>근거</th><th>상태</th><th aria-hidden="true" /></tr></thead>
      <tbody>{filtered.map((item) => {
        const itemStatus = viewStatus(drafts[item.id]);
        const evidence = [item.evidenceSource[0], item.supportingEvidence[0], item.reason].filter(Boolean).join(" · ");
        return <tr key={item.id} onClick={() => { if (!item.excludedReason) onOpenCustomer(item); }} className={`personal-content-customer-row ${item.excludedReason ? "is-excluded" : ""}`}>
          <td onClick={(event) => event.stopPropagation()}><input type="checkbox" disabled={Boolean(item.excludedReason) || Boolean(sentLabel(item))} title={sentLabel(item) || undefined} checked={selected.includes(item.id) && !sentLabel(item)} onChange={() => changeSelected((current) => current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id])} aria-label={`${item.customer.name} 선택`} /></td>
          <td><strong>{item.customer.name}</strong><small>{item.customer.company || "미등록"} · {item.customer.title || "미등록"}</small></td>
          <td><StatusText tone="pending">{reasonName(item.type)}</StatusText>{item.excludedReason?.startsWith("영업 담당 전달") ? <small>영업 담당 전달</small> : item.primary && item.otherPublicationTitles?.length ? <small>이번 회차 추천</small> : null}</td>
          <td className="personal-content-evidence" title={evidence}>{evidence}</td>
          <td>{drafts[item.id]?.excluded && itemStatus !== "sent" && itemStatus !== "scheduled" ? <StatusText tone="muted">발송 제외</StatusText> : <StatusText tone={statusTones[itemStatus]}>{statusLabels[itemStatus]}</StatusText>}</td>
          <td className="personal-content-chevron" aria-hidden="true">{item.excludedReason ? "" : "›"}</td>
        </tr>;
      })}</tbody>
    </table>{!filtered.length && <EmptyState message="조건에 맞는 추천 참가자가 없습니다." />}</div>
    <div className="personal-content-excluded">{nextRound.length > 0 && <><button type="button" className="text-button" onClick={() => setShowNext((current) => !current)}>다음 회차 후보 {nextRound.length}명 {showNext ? "닫기" : "보기"}</button>{showNext && <span>2주에 1편만 보내므로 이번 회차에는 다른 글을 받는 분들입니다. 이 글을 보낼 차례가 되면 그때 초안을 만듭니다 — {nextRound.map((item) => `${item.customer.name}${item.customer.title ? ` ${item.customer.title}` : ""}`).join(" · ")}</span>}</>}<button type="button" className="text-button" onClick={() => setShowExcluded((current) => !current)}>제외 참가자 {excluded.length}명 {showExcluded ? "닫기" : "보기"}</button>{showExcluded && <span>{excluded.map((item) => `${item.customer.name}: ${item.excludedReason}`).join(" · ")}</span>}</div>
    {createNotice && <p className={`personal-content-notice ${createNotice.skipped ? "" : "is-done"}`} role="status">{createNotice.text}</p>}
    <div className="modal-footer"><div><button type="button" className="secondary-button" disabled={!visibleIds.length} onClick={selectVisible}>전체 선택</button><button type="button" className="text-button" disabled={!visibleIds.some((id) => selected.includes(id))} onClick={clearVisible}>선택 해제</button><span>추천 {eligible.length}명 중 <strong>{selectedItems.length}명</strong> 선택</span></div><div><button type="button" className="secondary-button" disabled={busy} onClick={onClose}>닫기</button><button type="button" className="secondary-button" disabled={!reviewCount || busy} onClick={reviewSelected}><Check size={14} /> 선택한 {reviewCount}명 검토 완료</button><button type="button" className="primary-button" disabled={!sendCount || busy} onClick={() => setSendStep("choose")}><Send size={14} /> 검토 완료 {sendCount}명 발송</button></div></div>
    {sendStep === "choose" && <BulkSendDialog count={sendCount} title={publication.title} busy={busy} onClose={() => setSendStep(null)} onNow={() => void sendSelected()} onSchedule={() => setSendStep("schedule")} />}
    {sendStep === "schedule" && <ScheduleDialog today={today} lead={`검토 완료 ${sendCount}명에게 '${publication.title}'을 예약 발송해요.`} onClose={() => setSendStep("choose")} onConfirm={sendSelected} />}
  </div></div>, document.body);
}

/** 일괄 발송 확인: 검토 완료인 사람에게 지금 보낼지, 예약할지 고름 (실제 메일은 보내지 않음) */
function BulkSendDialog({ count, title, busy, onClose, onNow, onSchedule }: { count: number; title: string; busy: boolean; onClose: () => void; onNow: () => void; onSchedule: () => void }) {
  useModalClose({ onClose, busy });
  return createPortal(<div className="modal-backdrop confirmation-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="personal-content-bulk-send-title">
    <div className="send-confirm-head"><span className="send-confirm-icon" aria-hidden="true"><Send size={20} /></span><h2 id="personal-content-bulk-send-title">맞춤 콘텐츠 발송</h2></div>
    <p>검토 완료 <strong>{count}명</strong>에게 {`'${title}'`}을 지금 보낼까요?</p>
    <p className="send-confirm-warning">발송이 완료되면 취소할 수 없습니다. (실제 메일은 보내지 않고 발송 상태만 기록합니다.)</p>
    <div className="send-confirm-actions"><button type="button" className="secondary-button" disabled={busy} onClick={onClose}>취소</button><button type="button" className="secondary-button" disabled={busy} onClick={onSchedule}><CalendarCheck size={15} /> 예약 발송</button><button type="button" className="primary-button" disabled={busy} onClick={onNow}>{busy ? "처리 중..." : <><Send size={15} /> 지금 발송</>}</button></div>
  </div></div>, document.body);
}

function ContentDraftModal({ publication, recommendation, recommendations, draft, blockedBy, today, onClose, onNavigate, onChange }: { today: string | null; blockedBy?: string; publication: Publication; recommendation: Recommendation; recommendations: Recommendation[]; draft: ContentMailDraft; onClose: () => void; onNavigate: (recommendation: Recommendation) => void; onChange: (change: Partial<ContentMailDraft>) => Promise<ContentMailDraft> }) {
  const [saving, setSaving] = useState(false);
  useModalClose({ onClose, busy: saving });
  const [local, setLocal] = useState(draft);
  const index = recommendations.findIndex((item) => item.id === recommendation.id);
  const disabled = local.status === "sent";
  const locked = disabled || saving;  // 저장 중에는 고치지 못하게 (응답으로 덮어쓰므로)
  const change = (patch: Partial<ContentMailDraft>) => setLocal((current) => ({ ...current, ...patch, reviewed: false, status: current.status === "sent" ? "sent" : "review" }));
  const [scheduling, setScheduling] = useState(false);
  const [notice, setNotice] = useState("");
  /** 저장에 성공하면 서버 값(발송·예약 시각)으로 바꾸고, 실패하면 입력을 그대로 둔 채 알림 */
  const commit = async (patch: Partial<ContentMailDraft>) => {
    setSaving(true);
    setNotice("");
    try { setLocal(await onChange(patch)); return true; }
    catch { setNotice(CONTENT_SAVE_FAILED); return false; }
    finally { setSaving(false); }
  };
  const save = async () => { if (await commit(local)) onClose(); };
  const exclude = async () => { if (await commit({ excluded: true, reviewed: false, status: "draft", scheduledAt: undefined })) onClose(); };
  // 검토 완료·발송·예약은 누르는 즉시 저장 (저장 안 한 제목·본문 수정도 함께). 창은 열어 둠
  const persist = (patch: Partial<ContentMailDraft>) => commit({ ...local, ...patch });
  // 예약해 둔 메일(scheduledAt 있음)을 고친 뒤 다시 검토하면 예약 유지. 그사이 다른 글이 발송·예약됐거나(2주에 1편) 예약일이 기준일 전이면 검토 완료만
  const review = () => persist({ reviewed: true, excluded: false, status: local.scheduledAt && !local.excluded && !blockedBy && !(today && local.scheduledAt.slice(0, 10) < today) ? "scheduled" : "review" });
  const schedule = async (scheduledAt: string) => { const saved = await persist({ scheduledAt, reviewed: true, status: "scheduled" }); if (saved) setScheduling(false); return saved; };
  // 발송 시각은 서버가 기준일 + 실제 시각으로 정함
  const sendNow = () => persist({ status: "sent" });
  const view = viewStatus(local);
  // 파란(주요) 버튼은 상태별로 하나만. 발송 완료·발송 제외는 없음
  const primary = local.excluded || view === "sent" ? null : view === "draft" ? "review" : "send";
  const scheduledMatch = view === "scheduled" ? local.scheduledAt?.match(SCHEDULE_FORMAT) : null;
  const badge = scheduledMatch ? `${statusLabels.scheduled} · ${scheduledMatch[2]}.${scheduledMatch[3]} ${scheduledMatch[4]}` : statusLabels[view];
  const consent = recommendation.customer.consent;
  const consentText = consent === "Y" ? "통과" : consent === "N" ? "미동의" : "확인 필요";
  const duplicateText = local.status === "sent" ? "발송 완료" : blockedBy ? `다른 글 발송·예약됨 (「${blockedBy}」) — 2주에 1편` : "통과";
  const sendable = local.status === "sent" ? { tone: "complete" as const, label: "발송 완료" } : consent !== "Y" ? { tone: "warning" as const, label: consent === "N" ? "수신 미동의" : "동의 확인 필요" } : blockedBy ? { tone: "warning" as const, label: "다른 글 발송·예약됨" } : { tone: "complete" as const, label: "보낼 수 있음" };
  const source = recommendation.evidenceSource.join(" · ");

  return createPortal(<div className="modal-backdrop personal-content-nested-backdrop" role="presentation"><div className="recipient-modal personal-content-draft-modal" role="dialog" aria-modal="true">
    <div className="modal-header">
      <div><div className="personal-content-draft-title"><h2>{recommendation.customer.name} · {recommendation.customer.company}</h2>{local.excluded && view !== "sent" && view !== "scheduled" ? <StatusText tone="muted">발송 제외</StatusText> : <StatusText tone={statusTones[view]}>{badge}</StatusText>}</div><p>{recommendation.customer.title || "직함 미등록"} · {recommendation.customer.email}</p></div>
      <div className="personal-content-navigation"><button type="button" className="secondary-button" disabled={saving || index <= 0} onClick={() => onNavigate(recommendations[index - 1])}><ChevronLeft size={14} /> 이전 참가자</button><span>{index + 1} / {recommendations.length}</span><button type="button" className="secondary-button" disabled={saving || index < 0 || index >= recommendations.length - 1} onClick={() => onNavigate(recommendations[index + 1])}>다음 참가자 <ChevronRight size={14} /></button><button className="icon-button" type="button" disabled={saving} onClick={onClose} aria-label="닫기"><X size={20} /></button></div>
    </div>
    <div className="personal-content-draft-grid">
      <aside className="personal-content-evidence-panel" aria-label="문안 반영 정보">
        <EvidenceBlock title="참가자 기본 정보" sections={[{ label: "이름", value: recommendation.customer.name }, { label: "회사", value: recommendation.customer.company }, { label: "실제 직함", value: recommendation.customer.title || "미확인" }, { label: "확인된 직무 분류", value: recommendation.roleClassification }]} />
        <EvidenceBlock title="발송 콘텐츠" aside={<a href={publication.link} target="_blank" rel="noreferrer">원문 보기 ↗</a>} sections={[{ label: "제목", value: publication.title }, { label: "주제", value: publication.topic }, { label: "대상 독자", value: publication.audience }, { label: "발행일", value: shortDate(publication.publishedAt) }]} />
        <EvidenceBlock title="추천 근거" aside={<StatusText tone="pending">{reasonName(recommendation.type)}</StatusText>} sections={[...recommendation.evidenceSections, ...(recommendation.reason ? [{ label: "추천 이유", value: recommendation.reason }] : []), ...(source ? [{ label: "근거 자료", value: source }] : [])]} />
        <EvidenceBlock title="발송 가능 여부" aside={<StatusText tone={sendable.tone}>{sendable.label}</StatusText>} sections={[{ label: "마케팅 수신 동의", value: consentText }, { label: "중복 발송 검사", value: duplicateText }]} />
      </aside>
      <section className="personal-content-compose">
        <StoryNotice publication={publication as ContentPublication} />
        <label>발신자<input value={local.sender} readOnly={locked} onChange={(event) => change({ sender: event.target.value })} /></label>
        <label>받는 사람<input value={`${recommendation.customer.name} <${recommendation.customer.email}>`} readOnly /></label>
        <label>메일 제목<input value={local.subject} readOnly={locked} onChange={(event) => change({ subject: event.target.value })} /></label>
        <div className="personal-content-body-head"><label htmlFor="personal-content-body">메일 본문</label><button type="button" className="secondary-button" disabled={locked} onClick={() => setLocal((current) => ({ ...createContentDraft(recommendation, publication), scheduledAt: current.scheduledAt, excluded: current.excluded }))}><RefreshCw size={14} /> 재작성</button></div>
        <div className={`personal-content-editable ${disabled ? "is-locked" : ""}`}><textarea id="personal-content-body" value={local.body} readOnly={locked} onChange={(event) => change({ body: event.target.value })} />{!disabled && <span className="personal-content-editable-hint" aria-hidden="true"><Pencil size={14} /></span>}</div>
      </section>
    </div>
    {notice && <p className="personal-content-notice" role="alert">{notice}</p>}
    <div className="modal-footer">
      <button type="button" className="secondary-button" disabled={locked} onClick={exclude}>발송 제외</button>
      <div><button type="button" className="secondary-button" disabled={saving} onClick={onClose}>취소</button><button type="button" className="secondary-button" disabled={saving} onClick={save}>저장</button><button type="button" className={primary === "review" ? "primary-button" : "secondary-button"} disabled={locked || local.status === "scheduled"} onClick={review}><Check size={14} /> 검토 완료</button><button type="button" className="secondary-button" disabled={locked || !local.reviewed || Boolean(blockedBy)} onClick={() => setScheduling(true)}>예약 발송</button><button type="button" className={primary === "send" ? "primary-button" : "secondary-button"} disabled={locked || !local.reviewed || Boolean(blockedBy)} onClick={sendNow}><Send size={14} /> 지금 발송</button></div>
    </div>
    {scheduling && <ScheduleDialog today={today} initial={local.scheduledAt} onClose={() => setScheduling(false)} onConfirm={schedule} />}
  </div></div>, document.body);
}

/** 예약 발송 일시 선택. 뉴스레터 6단계 예약과 같은 달력·시간 선택, 기준일 이전·지난 시각은 막음 */
function ScheduleDialog({ today, initial, lead, onClose, onConfirm }: { today: string | null; initial?: string; lead?: string; onClose: () => void; onConfirm: (scheduledAt: string) => Promise<boolean> }) {
  const [saving, setSaving] = useState(false);
  useModalClose({ onClose, busy: saving });
  const match = initial?.match(SCHEDULE_FORMAT);
  const [date, setDate] = useState(match && (!today || match[1] >= today) ? match[1] : "");
  const [time, setTime] = useState(match?.[4] ?? "09:00");
  const [notice, setNotice] = useState("");
  const submit = async () => {
    if (!date || (today && `${date} ${time}` <= nowOn(today))) return setNotice("발송 날짜와 지금 이후 시각을 골라 주세요.");
    setSaving(true);
    setNotice("");
    // 성공하면 부모가 이 창을 닫음
    if (!(await onConfirm(`${date} ${time}`))) { setSaving(false); setNotice(CONTENT_SAVE_FAILED); }
  };
  return createPortal(<div className="modal-backdrop personal-content-schedule-backdrop" role="presentation"><div className="send-confirm-modal personal-content-schedule-modal" role="dialog" aria-modal="true" aria-labelledby="personal-content-schedule-title">
    <h2 id="personal-content-schedule-title">예약 발송</h2>
    {lead && <p>{lead}</p>}
    <div className="newsletter-schedule-grid"><label>발송 예정일<ScheduleDateField value={date} min={today || undefined} onChange={(value) => { setDate(value); setNotice(""); }} /></label><label>발송 예정 시간<TimeFields value={time} onChange={(value) => { setTime(value); setNotice(""); }} /></label></div>
    {today === "" && <p>기준일을 불러오지 못해 발송 날짜를 직접 골라 주세요.</p>}
    {notice && <p className="personal-content-schedule-notice" role="alert">{notice}</p>}
    <div className="send-confirm-actions"><button type="button" className="secondary-button" disabled={saving} onClick={onClose}>취소</button><button type="button" className="primary-button" disabled={today === null || saving} onClick={submit}>예약 발송</button></div>
  </div></div>, document.body);
}

/** 이 메일 문장이 어디서 왔는지: 외부 글 출처, 장면·핵심 문장 검수 상태, 자동 검사 결과 */
function StoryNotice({ publication }: { publication: ContentPublication }) { const note = publication.note; const story = hasStory(publication); return <div className="personal-content-story-notice">{publication.external && <span className="story-chip story-external">외부 글 · 출처: {note?.source ?? "확인 필요"}{note?.source_type ? ` (${note.source_type})` : ""}</span>}{story ? <span className={`story-chip ${note?.status === "confirmed" ? "story-ok" : "story-warn"}`}>이 글의 맞춤 문장으로 썼어요 · {note?.status === "confirmed" ? "확인 완료" : "검수 전"}{note?.written_by ? ` · ${note.written_by}` : ""}</span> : <span className="story-chip">이 글에는 맞춤 문장이 없어 기본 문안으로 썼어요. 문장을 넣으면 바뀌어요.</span>}{note?.flags?.length ? <span className="story-chip story-warn">자동 검사: {note.flags.join(", ")}</span> : null}{story && note?.basis && <details><summary>문장 근거 보기</summary><p>{note.basis}</p></details>}</div>; }

function EvidenceBlock({ title, aside, sections }: { title: string; aside?: ReactNode; sections: { label: string; value: string }[] }) { return <section className="personal-content-evidence-block"><div className="personal-content-evidence-head"><h3>{title}</h3>{aside}</div>{sections.map((item) => <div className="personal-content-evidence-line" key={`${item.label}-${item.value}`}><small>{item.label}</small><span>{item.value}</span></div>)}</section>; }
