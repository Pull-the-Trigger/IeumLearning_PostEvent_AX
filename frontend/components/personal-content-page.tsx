"use client";

import { createPortal } from "react-dom";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Check, ChevronLeft, ChevronRight, Pencil, RefreshCw, RotateCcw, Search, Send, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes } from "@/components/inquiry-common";
import { StatusText } from "@/components/status-text";
import { PageHeader } from "@/components/page-header";
import { buildRecommendations, createContentDraft, getRecommendationType, PERSONAL_CONTENT_STORAGE_KEY, publicationCatalog, readContentDrafts, recommendationTypes, type ContentMailDraft, type ContentMailStatus, type ContentPublication, type Recommendation, type RecommendationType, hasStory } from "@/lib/personal-content-data";
import type { Publication } from "@/lib/newsletter-data";
import { API_BASE_URL } from "@/lib/api";
import { useModalClose } from "@/lib/use-modal-close";

const statusLabels: Record<ContentMailStatus, string> = { draft: "발송 대기", review: "검토 대기", scheduled: "발송 예정", sent: "발송 완료" };
const statusTones: Record<ContentMailStatus, "warning" | "pending" | "complete"> = { draft: "warning", review: "pending", scheduled: "pending", sent: "complete" };
const statusKeys = Object.keys(statusLabels) as ContentMailStatus[];
/** 화면 표시용 이름: "질문 연계형" → "질문 연계" (코드 R01~R06 은 화면에 쓰지 않음) */
const reasonName = (code: RecommendationType) => getRecommendationType(code).label.replace(/형$/, "");
/** "2026-07-05" → "07.05" */
const shortDate = (date: string) => date.slice(5).replace("-", ".");

export function PersonalContentPage() {
  const [statusFilter, setStatusFilter] = useState<"all" | ContentMailStatus>("all");
  const [query, setQuery] = useState("");
  const [topic, setTopic] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [selectedPublication, setSelectedPublication] = useState<Publication | null>(null);
  const [overviewType, setOverviewType] = useState<RecommendationType | "all">("all");
  const [selectedRecommendation, setSelectedRecommendation] = useState<Recommendation | null>(null);
  const [drafts, setDrafts] = useState<Record<string, ContentMailDraft>>(() => readContentDrafts());
  // 백엔드(/personal-content)가 켜져 있으면 3분기 실제 기록으로 고른 추천, 꺼져 있으면 기존 규칙형 목업.
  const [publications, setPublications] = useState<Publication[]>(publicationCatalog);
  const [apiRecommendations, setApiRecommendations] = useState<Record<string, Recommendation[]> | null>(null);
  const [apiError, setApiError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 15000);
    fetch(`${API_BASE_URL}/personal-content`, { signal: controller.signal })
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error(String(response.status)))))
      .then((data: { publications: Publication[]; recommendations: Record<string, Recommendation[]> }) => { setPublications(data.publications); setApiRecommendations(data.recommendations); setApiError(""); })
      .catch((error: unknown) => setApiError(error instanceof Error ? error.message || error.name : "연결 실패"))
      .finally(() => window.clearTimeout(timer));
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, []);
  const recommendationsFor = (publication: Publication) => apiRecommendations?.[publication.id] ?? buildRecommendations(publication);
  const publicationRows = useMemo(() => publications.map((publication) => ({ publication, recommendations: apiRecommendations?.[publication.id] ?? buildRecommendations(publication) })), [publications, apiRecommendations]);
  const topics = [...new Set(publications.map((item) => item.topic))];
  const filtered = publicationRows.filter(({ publication, recommendations }) => { const haystack = `${publication.title} ${publication.topic}`.toLowerCase(); const status = getPublicationStatus(recommendations, drafts); return (!query || haystack.includes(query.toLowerCase())) && (topic === "all" || publication.topic === topic) && (!from || publication.publishedAt >= from) && (!to || publication.publishedAt <= to) && (statusFilter === "all" || status === statusFilter) && (overviewType === "all" || recommendations.some((item) => item.type === overviewType && (overviewType === "R03" ? item.excludedReason?.startsWith("영업 담당 전달") : overviewType === "R05" ? item.excludedReason?.startsWith("직무만") : isThisRound(item)))); });
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const counts = { all: publicationRows.length, draft: publicationRows.filter(({ recommendations }) => getPublicationStatus(recommendations, drafts) === "draft").length, scheduled: publicationRows.filter(({ recommendations }) => getPublicationStatus(recommendations, drafts) === "scheduled").length, sent: publicationRows.filter(({ recommendations }) => getPublicationStatus(recommendations, drafts) === "sent").length };

  function updateDraft(recommendation: Recommendation, change: Partial<ContentMailDraft>) { const publication = publications.find((item) => item.id === recommendation.publicationId)!; const next = { ...(drafts[recommendation.id] ?? createContentDraft(recommendation, publication)), ...change }; const nextDrafts = { ...drafts, [recommendation.id]: next }; setDrafts(nextDrafts); window.localStorage.setItem(PERSONAL_CONTENT_STORAGE_KEY, JSON.stringify(nextDrafts)); }
  function resetFilters() { setQuery(""); setTopic("all"); setStatusFilter("all"); setFrom(""); setTo(""); setPage(1); }
  function openPublication(publication: Publication) { setSelectedPublication(publication); setSelectedRecommendation(null); }
  // 같은 고객에게 다른 글 콘텐츠 메일이 이미 발송·예약됐는지 (2주에 1편, REQ-B04)
  const otherSentTitle = (recommendation: Recommendation) => { const found = Object.entries(drafts).find(([key, item]) => key !== recommendation.id && key.endsWith(`:${recommendation.customer.id}`) && (item.status === "sent" || item.status === "scheduled")); return found ? publications.find((item) => item.id === found[0].split(":")[0])?.title ?? "다른 글" : undefined; };
  const selectedRecommendations = selectedPublication ? recommendationsFor(selectedPublication).filter(isThisRound) : [];

  const allRecommendations = publicationRows.flatMap((row) => row.recommendations);
  const chipCount = (status: "all" | ContentMailStatus) => status === "all" ? publicationRows.length : publicationRows.filter(({ recommendations }) => getPublicationStatus(recommendations, drafts) === status).length;
  const filterByStatus = (status: "all" | ContentMailStatus) => { setStatusFilter(status); setPage(1); };
  const boxes = [{ status: "all", label: "발행 콘텐츠", count: counts.all, tone: "default" }, { status: "draft", label: "발송 대기", count: counts.draft, tone: "warning" }, { status: "scheduled", label: "발송 예정", count: counts.scheduled, tone: "pending" }, { status: "sent", label: "발송 완료", count: counts.sent, tone: "complete" }] as const;

  return <div className="mail-page personal-content-page">
    <PageHeader href="/broadcast/personal-content" description="새로 발행한 글을 관심 있을 참가자에게 골라 보내요." badge={apiRecommendations ? "발송 시뮬레이션" : "예시 데이터"} actions={apiError ? <span title={`백엔드 연결 실패: ${apiError}`}><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText></span> : undefined} />
    <CountBoxes items={boxes.map((box) => ({ label: box.label, count: box.count, unit: "편", tone: box.tone, active: box.status !== "all" && statusFilter === box.status, onClick: () => filterByStatus(statusFilter === box.status ? "all" : box.status) }))} />
    <section className="mail-card personal-content-reasons">
      <div className="personal-content-reasons-head"><h2>추천 이유별 참가자</h2><p>누르면 그 이유가 있는 글만 남아요 · 한 사람이 여러 글에 추천될 수 있어요</p></div>
      <div className="personal-content-reason-cards">{recommendationTypes.map((item) => {
        const handoff = item.code === "R03";
        const roleOnly = item.code === "R05";
        const matched = allRecommendations.filter((recommendation) => recommendation.type === item.code && (handoff ? recommendation.excludedReason?.startsWith("영업 담당 전달") : roleOnly ? recommendation.excludedReason?.startsWith("직무만") : isThisRound(recommendation)));
        const people = new Set(matched.map((recommendation) => recommendation.customer.id)).size;
        return <button type="button" key={item.code} className={`${overviewType === item.code ? "active" : ""} ${people ? "" : "is-zero"}`} aria-pressed={overviewType === item.code} onClick={() => { setOverviewType(overviewType === item.code ? "all" : item.code); setPage(1); }}><span>{reasonName(item.code)}</span><strong>{people}명</strong><small>{handoff ? "영업 전달 · 보내지 않음" : roleOnly ? "글 고를 때만 참고" : `추천 ${matched.length}건`}</small></button>;
      })}</div>
    </section>
    <section className="mail-card personal-content-list-card">
      <div className="newsletter-chip-row"><div className="thank-you-chips" role="group" aria-label="상태로 보기">{(["all", ...statusKeys] as const).map((status) => { const count = chipCount(status); return <button key={status} type="button" className={`${statusFilter === status ? "active" : ""} ${count ? "" : "is-empty"}`} aria-pressed={statusFilter === status} onClick={() => filterByStatus(status)}>{status === "all" ? "전체" : statusLabels[status]} <span>{count}</span></button>; })}</div><button type="button" className="inquiry-reset" onClick={resetFilters} disabled={!query && topic === "all" && statusFilter === "all" && !from && !to} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button></div>
      <div className="personal-content-filters"><label className="search-input"><Search size={16} /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="콘텐츠 제목 및 주제 검색" /></label><select value={topic} aria-label="주제" onChange={(event) => { setTopic(event.target.value); setPage(1); }}><option value="all">전체 주제</option>{topics.map((item) => <option key={item}>{item}</option>)}</select><div className="personal-content-date-range"><span>발행일</span><DateField value={from} onChange={(value) => { setFrom(value); setPage(1); }} /><span>~</span><DateField value={to} onChange={(value) => { setTo(value); setPage(1); }} /></div></div>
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
            <td><StatusText tone={statusTones[status]}>{statusLabels[status]}</StatusText></td>
            <td className="personal-content-chevron" aria-hidden="true">›</td>
          </tr>;
        })}</tbody>
      </table>{!visible.length && <EmptyState message="조건에 맞는 발행 콘텐츠가 없습니다." />}</div>
      <div className="pagination"><span>전체 {filtered.length}편</span><div><select value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} aria-label="페이지당 콘텐츠 수"><option value="10">10편</option><option value="20">20편</option><option value="50">50편</option></select><button className="page-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="이전 페이지"><ChevronLeft size={15} /></button><span>{page} / {Math.max(1, Math.ceil(filtered.length / pageSize))}</span><button className="page-button" type="button" disabled={page >= Math.ceil(filtered.length / pageSize)} onClick={() => setPage(page + 1)} aria-label="다음 페이지"><ChevronRight size={15} /></button></div></div>
    </section>
    {selectedPublication && <RecommendationModal publication={selectedPublication} recommendations={recommendationsFor(selectedPublication)} drafts={drafts} onClose={() => { setSelectedPublication(null); setSelectedRecommendation(null); }} onOpenCustomer={setSelectedRecommendation} onBulkGenerate={(items) => items.forEach((item) => updateDraft(item, { status: "review", reviewed: false }))} />}
    {selectedPublication && selectedRecommendation && <ContentDraftModal key={selectedRecommendation.id} blockedBy={otherSentTitle(selectedRecommendation)} publication={selectedPublication} recommendation={selectedRecommendation} recommendations={selectedRecommendations} draft={drafts[selectedRecommendation.id] ?? createContentDraft(selectedRecommendation, selectedPublication)} onClose={() => setSelectedRecommendation(null)} onNavigate={setSelectedRecommendation} onChange={(change) => updateDraft(selectedRecommendation, change)} />}
  </div>;
}

/** 이번 회차에 보낼 사람: 제외 사유가 없고, 2주에 1편 규칙으로 고른 글(primary)인 경우. 같은 사람의 다른 글은 다음 회차 후보 */
const isThisRound = (item: Recommendation) => !item.excludedReason && item.primary !== false;
const isNextRound = (item: Recommendation) => !item.excludedReason && item.primary === false;
function getPublicationStatus(recommendations: Recommendation[], drafts: Record<string, ContentMailDraft>): ContentMailStatus { const eligible = recommendations.filter(isThisRound); if (!eligible.length) return "draft"; if (eligible.every((item) => drafts[item.id]?.status === "sent")) return "sent"; if (eligible.some((item) => drafts[item.id]?.status === "scheduled")) return "scheduled"; if (eligible.some((item) => drafts[item.id]?.status === "review")) return "review"; return "draft"; }

function DateField({ value, onChange }: { value: string; onChange: (value: string) => void }) { const [open, setOpen] = useState(false); const containerRef = useRef<HTMLDivElement>(null); const base = value ? new Date(`${value}T00:00:00`) : new Date(); const [month, setMonth] = useState(new Date(base.getFullYear(), base.getMonth(), 1)); const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate(); const offset = new Date(month.getFullYear(), month.getMonth(), 1).getDay(); useEffect(() => { if (!open) return; const outside = (event: MouseEvent) => { if (containerRef.current && !containerRef.current.contains(event.target as Node)) setOpen(false); }; const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } }; document.addEventListener("mousedown", outside); document.addEventListener("keydown", escape); return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", escape); }; }, [open]); return <div ref={containerRef} className="personal-content-date-field"><button type="button" onClick={() => { setMonth(value ? new Date(`${value}T00:00:00`) : month); setOpen((current) => !current); }}>{value || "날짜 선택"}</button>{open && <div className="newsletter-calendar personal-content-calendar"><div className="newsletter-calendar-head"><strong>{month.getFullYear()}년 {month.getMonth() + 1}월</strong><div className="newsletter-calendar-nav"><button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))} aria-label="이전 달"><ChevronLeft size={14} /></button><button type="button" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))} aria-label="다음 달"><ChevronRight size={14} /></button></div></div><div className="newsletter-calendar-grid"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span>{Array.from({ length: offset }, (_, index) => <span key={`empty-${index}`} />)}{Array.from({ length: days }, (_, index) => { const day = index + 1; const date = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; return <button type="button" key={date} className={date === value ? "selected" : ""} onClick={() => { onChange(date); setOpen(false); }}>{day}</button>; })}</div></div>}</div>; }

function RecommendationModal({ publication, recommendations, drafts, onClose, onOpenCustomer, onBulkGenerate }: { publication: Publication; recommendations: Recommendation[]; drafts: Record<string, ContentMailDraft>; onClose: () => void; onOpenCustomer: (recommendation: Recommendation) => void; onBulkGenerate: (recommendations: Recommendation[]) => void }) {
  useModalClose({ onClose });
  const [query, setQuery] = useState("");
  const [type, setType] = useState<RecommendationType | "all">("all");
  const [status, setStatus] = useState<ContentMailStatus | "all">("all");
  const [selected, setSelected] = useState<string[]>([]);
  const [showExcluded, setShowExcluded] = useState(false);
  const [showNext, setShowNext] = useState(false);
  const eligible = recommendations.filter(isThisRound);
  const nextRound = recommendations.filter(isNextRound);
  const isHandoff = (item: Recommendation) => item.type === "R03" && Boolean(item.excludedReason?.startsWith("영업 담당 전달"));
  const filtered = recommendations.filter((item) => { const haystack = `${item.customer.name} ${item.customer.company} ${item.customer.title} ${item.customer.email}`.toLowerCase(); const itemStatus = drafts[item.id]?.status ?? "draft"; return (isThisRound(item) || (type === "R03" && isHandoff(item))) && (!query || haystack.includes(query.toLowerCase())) && (type === "all" || item.type === type) && (status === "all" || itemStatus === status); });
  const excluded = recommendations.filter((item) => item.excludedReason);
  const selectedItems = eligible.filter((item) => selected.includes(item.id));
  // 전체 선택·선택 해제는 지금 보이는 목록 기준
  const visibleIds = filtered.filter((item) => !item.excludedReason).map((item) => item.id);
  const selectVisible = () => setSelected((current) => [...current, ...visibleIds.filter((id) => !current.includes(id))]);
  const clearVisible = () => setSelected((current) => current.filter((id) => !visibleIds.includes(id)));
  const reasonCount = (code: RecommendationType) => code === "R03" ? recommendations.filter(isHandoff).length : eligible.filter((item) => item.type === code).length;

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
        const itemStatus = drafts[item.id]?.status ?? "draft";
        const evidence = [item.evidenceSource[0], item.supportingEvidence[0], item.reason].filter(Boolean).join(" · ");
        return <tr key={item.id} onClick={() => { if (!item.excludedReason) onOpenCustomer(item); }} className={`personal-content-customer-row ${item.excludedReason ? "is-excluded" : ""}`}>
          <td onClick={(event) => event.stopPropagation()}><input type="checkbox" disabled={Boolean(item.excludedReason)} checked={selected.includes(item.id)} onChange={() => setSelected((current) => current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id])} aria-label={`${item.customer.name} 선택`} /></td>
          <td><strong>{item.customer.name}</strong><small>{item.customer.company || "미등록"} · {item.customer.title || "미등록"}</small></td>
          <td><StatusText tone="pending">{reasonName(item.type)}</StatusText>{item.excludedReason?.startsWith("영업 담당 전달") ? <small>영업 담당 전달</small> : item.primary && item.otherPublicationTitles?.length ? <small>이번 회차 추천</small> : null}</td>
          <td className="personal-content-evidence" title={evidence}>{evidence}</td>
          <td><StatusText tone={statusTones[itemStatus]}>{statusLabels[itemStatus]}</StatusText></td>
          <td className="personal-content-chevron" aria-hidden="true">{item.excludedReason ? "" : "›"}</td>
        </tr>;
      })}</tbody>
    </table>{!filtered.length && <EmptyState message="조건에 맞는 추천 참가자가 없습니다." />}</div>
    <div className="personal-content-excluded">{nextRound.length > 0 && <><button type="button" className="text-button" onClick={() => setShowNext((current) => !current)}>다음 회차 후보 {nextRound.length}명 {showNext ? "닫기" : "보기"}</button>{showNext && <span>2주에 1편만 보내므로 이번 회차에는 다른 글을 받는 분들입니다. 이 글을 보낼 차례가 되면 그때 초안을 만듭니다 — {nextRound.map((item) => `${item.customer.name}${item.customer.title ? ` ${item.customer.title}` : ""}`).join(" · ")}</span>}</>}<button type="button" className="text-button" onClick={() => setShowExcluded((current) => !current)}>제외 참가자 {excluded.length}명 {showExcluded ? "닫기" : "보기"}</button>{showExcluded && <span>{excluded.map((item) => `${item.customer.name}: ${item.excludedReason}`).join(" · ")}</span>}</div>
    <div className="modal-footer"><div><button type="button" className="secondary-button" disabled={!visibleIds.length} onClick={selectVisible}>전체 선택</button><button type="button" className="text-button" disabled={!visibleIds.some((id) => selected.includes(id))} onClick={clearVisible}>선택 해제</button><span>추천 {eligible.length}명 중 <strong>{selectedItems.length}명</strong> 선택</span></div><div><button type="button" className="secondary-button" onClick={onClose}>닫기</button><button type="button" className="primary-button" disabled={!selected.length} onClick={() => onBulkGenerate(selectedItems)}>선택한 {selectedItems.length}명 메일 만들기</button></div></div>
  </div></div>, document.body);
}

function ContentDraftModal({ publication, recommendation, recommendations, draft, blockedBy, onClose, onNavigate, onChange }: { blockedBy?: string; publication: Publication; recommendation: Recommendation; recommendations: Recommendation[]; draft: ContentMailDraft; onClose: () => void; onNavigate: (recommendation: Recommendation) => void; onChange: (change: Partial<ContentMailDraft>) => void }) {
  useModalClose({ onClose });
  const [local, setLocal] = useState(draft);
  const index = recommendations.findIndex((item) => item.id === recommendation.id);
  const disabled = local.status === "sent";
  const change = (patch: Partial<ContentMailDraft>) => setLocal((current) => ({ ...current, ...patch, reviewed: false, status: current.status === "sent" ? "sent" : "review" }));
  const save = () => { onChange(local); onClose(); };
  const review = () => setLocal((current) => ({ ...current, reviewed: true, status: "review" }));
  const schedule = () => { const value = window.prompt("예약 발송 일시를 입력하세요. 예: 2026-12-01 09:00", local.scheduledAt ?? ""); if (value) setLocal((current) => ({ ...current, scheduledAt: value, reviewed: true, status: "scheduled" })); };
  const sendNow = () => setLocal((current) => ({ ...current, status: "sent", sentAt: new Date().toISOString() }));
  const consent = recommendation.customer.consent;
  const consentText = consent === "Y" ? "통과" : consent === "N" ? "미동의" : "확인 필요";
  const duplicateText = local.status === "sent" ? "발송 완료" : blockedBy ? `다른 글 발송·예약됨 (「${blockedBy}」) — 2주에 1편` : "통과";
  const sendable = local.status === "sent" ? { tone: "complete" as const, label: "발송 완료" } : consent !== "Y" ? { tone: "warning" as const, label: consent === "N" ? "수신 미동의" : "동의 확인 필요" } : blockedBy ? { tone: "warning" as const, label: "다른 글 발송·예약됨" } : { tone: "complete" as const, label: "보낼 수 있음" };
  const source = recommendation.evidenceSource.join(" · ");

  return createPortal(<div className="modal-backdrop personal-content-nested-backdrop" role="presentation"><div className="recipient-modal personal-content-draft-modal" role="dialog" aria-modal="true">
    <div className="modal-header">
      <div><div className="personal-content-draft-title"><h2>{recommendation.customer.name} · {recommendation.customer.company}</h2><StatusText tone={statusTones[local.status]}>{statusLabels[local.status]}</StatusText></div><p>{recommendation.customer.title || "직함 미등록"} · {recommendation.customer.email}</p></div>
      <div className="personal-content-navigation"><button type="button" className="secondary-button" disabled={index <= 0} onClick={() => onNavigate(recommendations[index - 1])}><ChevronLeft size={14} /> 이전 참가자</button><span>{index + 1} / {recommendations.length}</span><button type="button" className="secondary-button" disabled={index < 0 || index >= recommendations.length - 1} onClick={() => onNavigate(recommendations[index + 1])}>다음 참가자 <ChevronRight size={14} /></button><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div>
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
        <label>발신자<input value={local.sender} readOnly={disabled} onChange={(event) => change({ sender: event.target.value })} /></label>
        <label>받는 사람<input value={`${recommendation.customer.name} <${recommendation.customer.email}>`} readOnly /></label>
        <label>메일 제목<input value={local.subject} readOnly={disabled} onChange={(event) => change({ subject: event.target.value })} /></label>
        <div className="personal-content-body-head"><label htmlFor="personal-content-body">메일 본문</label><button type="button" className="secondary-button" disabled={disabled} onClick={() => setLocal(createContentDraft(recommendation, publication))}><RefreshCw size={14} /> 재작성</button></div>
        <div className={`personal-content-editable ${disabled ? "is-locked" : ""}`}><textarea id="personal-content-body" value={local.body} readOnly={disabled} onChange={(event) => change({ body: event.target.value })} />{!disabled && <span className="personal-content-editable-hint" aria-hidden="true"><Pencil size={14} /></span>}</div>
      </section>
    </div>
    <div className="modal-footer">
      <button type="button" className="secondary-button" disabled={disabled} onClick={() => { onChange({ excluded: true, reviewed: false, status: "draft" }); onClose(); }}>발송 제외</button>
      <div><button type="button" className="secondary-button" onClick={onClose}>취소</button><button type="button" className="primary-button" onClick={save}>저장</button><button type="button" className="secondary-button" disabled={disabled} onClick={review}><Check size={14} /> 검토 완료</button><button type="button" className="secondary-button" disabled={disabled || !local.reviewed || Boolean(blockedBy)} onClick={schedule}>예약 발송</button><button type="button" className="secondary-button" disabled={disabled || !local.reviewed || Boolean(blockedBy)} onClick={sendNow}><Send size={14} /> 지금 발송</button></div>
    </div>
  </div></div>, document.body);
}

/** 이 메일 문장이 어디서 왔는지: 외부 글 출처, 장면·핵심 문장 검수 상태, 자동 검사 결과 */
function StoryNotice({ publication }: { publication: ContentPublication }) { const note = publication.note; const story = hasStory(publication); return <div className="personal-content-story-notice">{publication.external && <span className="story-chip story-external">외부 글 · 출처: {note?.source ?? "확인 필요"}{note?.source_type ? ` (${note.source_type})` : ""}</span>}{story ? <span className={`story-chip ${note?.status === "confirmed" ? "story-ok" : "story-warn"}`}>이 글의 맞춤 문장으로 썼어요 · {note?.status === "confirmed" ? "확인 완료" : "검수 전"}{note?.written_by ? ` · ${note.written_by}` : ""}</span> : <span className="story-chip">이 글에는 맞춤 문장이 없어 기본 문안으로 썼어요. 문장을 넣으면 바뀌어요.</span>}{note?.flags?.length ? <span className="story-chip story-warn">자동 검사: {note.flags.join(", ")}</span> : null}{story && note?.basis && <details><summary>문장 근거 보기</summary><p>{note.basis}</p></details>}</div>; }

function EvidenceBlock({ title, aside, sections }: { title: string; aside?: ReactNode; sections: { label: string; value: string }[] }) { return <section className="personal-content-evidence-block"><div className="personal-content-evidence-head"><h3>{title}</h3>{aside}</div>{sections.map((item) => <div className="personal-content-evidence-line" key={`${item.label}-${item.value}`}><small>{item.label}</small><span>{item.value}</span></div>)}</section>; }
