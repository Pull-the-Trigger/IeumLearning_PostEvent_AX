"use client";

import { createPortal } from "react-dom";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CalendarCheck, ChevronLeft, ChevronRight, GripVertical, Plus, RotateCcw, Search, Send, Trash2, X } from "lucide-react";
import { Toast } from "@/components/toast";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import { CountBoxes } from "@/components/inquiry-common";
import { getHealth } from "@/lib/thanks-api";
import { PageHeader } from "@/components/page-header";
import { isValidUrl } from "@/lib/thank-you-mail-data";
import { isEmptyDraft, newsletterShortDate, newsletterStatusLabels, newsletterStatusTones, normalizeNewsletterRecord, type NewsletterContentCandidateState, type NewsletterRecord, type NewsletterStatus } from "@/lib/newsletter-data";
import { MailPreviewModal, NewsletterWizard, resolveContents } from "@/components/newsletter-wizard";
import { useModalClose } from "@/lib/use-modal-close";
import { LoadError } from "@/components/mail-common";
import { createNewsletter, deleteNewsletter, getNewsletter, listNewsletters, type NewsletterSummary } from "@/lib/newsletter-api";
import { createNewsletterSaver, migrateLegacyDrafts, type NewsletterSaver } from "@/lib/newsletter-storage";
const labels = newsletterStatusLabels;
const tones = newsletterStatusTones;
const statusKeys = Object.keys(newsletterStatusLabels) as NewsletterStatus[];
const SAVE_FAILED = "저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.";
export function NewsletterPage() {
  const [records, setRecords] = useState<NewsletterSummary[]>([]);
  const [listState, setListState] = useState<"loading" | "error" | "ready">("loading");
  const [selected, setSelected] = useState<NewsletterRecord | null>(null);  // 작성 창에 연 것
  const [preview, setPreview] = useState<NewsletterRecord | null>(null);  // 발송 완료 미리보기
  const [filter, setFilter] = useState<NewsletterStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [notice, setNotice] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<NewsletterSummary | null>(null);
  // 수정일 필터 달력이 기준일의 달에서 열리게. 못 받으면 브라우저 달
  const [today, setToday] = useState<string>();
  useEffect(() => { getHealth().then((health) => setToday(health.today)).catch(() => {}); }, []);
  const savers = useRef(new Map<string, NewsletterSaver>());
  const listRequest = useRef(0);
  const busy = useRef(false);  // 열기·새로 만들기 중복 클릭 막기

  const refresh = useCallback(async () => {
    const request = ++listRequest.current;
    const { items } = await listNewsletters();
    // 빈 초안은 숨기기만 함 (삭제는 그 창을 닫을 때, 하루 지난 것은 서버가)
    if (request === listRequest.current) setRecords(items.filter((item) => !item.empty));
  }, []);

  const startSaver = (record: NewsletterRecord) => {
    savers.current.set(record.id, createNewsletterSaver(record, {
      onSaved: (saved) => {
        setSelected((current) => (current?.id === saved.id ? { ...current, updatedAt: saved.updatedAt, sentAt: saved.sentAt, reviewRequestedAt: saved.reviewRequestedAt } : current));
        void refresh().catch(() => {});
      },
      onError: () => setNotice(SAVE_FAILED),
    }));
  };

  const load = useCallback(async () => {
    setListState("loading");
    let migrated = true;
    try { await migrateLegacyDrafts(); } catch { migrated = false; }
    try {
      await refresh();
      setListState("ready");
      if (!migrated) setNotice(SAVE_FAILED);
    } catch {
      setListState("error");
    }
  }, [refresh]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // 새로고침·탭 닫기·다른 화면 이동 때 아직 못 보낸 입력 저장
  useEffect(() => {
    const map = savers.current;
    const leave = () => map.forEach((saver) => saver.leave());
    window.addEventListener("pagehide", leave);
    return () => { window.removeEventListener("pagehide", leave); map.forEach((saver) => void saver.flush()); };
  }, []);

  useEffect(() => {
    if (!selected && !preview) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";  // Esc 닫기는 NewsletterWizardModal 의 useModalClose (DESIGN_RULES 6-5)
    return () => { document.body.style.overflow = previousOverflow; };
  }, [selected, preview]);

  const filtered = useMemo(() => records.filter((item) => {
    return (!query || item.title.toLowerCase().includes(query.toLowerCase()))
      && (filter === "all" || item.status === filter)
      && (!from || !item.updatedAt || item.updatedAt >= from)
      && (!to || !item.updatedAt || item.updatedAt <= to);
  }), [filter, from, query, records, to]);
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const counts = useMemo(() => Object.fromEntries(statusKeys.map((status) => [status, records.filter((item) => item.status === status).length])) as Record<NewsletterStatus, number>, [records]);

  // 연 시점의 상태로 정함: 발송 완료는 미리보기, 나머지는 작성 창 (작성 창에서 방금 발송해도 창은 그대로)
  const show = (record: NewsletterRecord) => (record.status === "sent" ? setPreview(record) : setSelected(record));
  const open = async (id: string) => {
    if (busy.current) return;
    busy.current = true;
    try {
      const saver = savers.current.get(id);
      await saver?.flush();
      if (saver?.unsaved()) { show(saver.record()); return; }  // 저장에 실패한 입력은 그대로 다시 보여 줌
      const record = normalizeNewsletterRecord(await getNewsletter(id));
      startSaver(record);
      show(record);
    } catch {
      setNotice("데이터를 불러오지 못했습니다. 다시 시도해 주세요.");
    } finally {
      busy.current = false;
    }
  };

  const removeDraft = async (id: string) => {
    const saver = savers.current.get(id);
    await (saver ? saver.remove() : deleteNewsletter(id));
    savers.current.delete(id);
    setRecords((items) => items.filter((item) => item.id !== id));
  };

  const closeWizard = () => {
    if (!selected) return;
    const id = selected.id;
    const saver = savers.current.get(id);
    setSelected(null);
    if (!saver) return;
    if (isEmptyDraft(saver.record())) void removeDraft(id).then(refresh).catch(() => setNotice(SAVE_FAILED));
    else void saver.flush();
  };

  // 늦게 끝난 AI 생성 결과도 그 뉴스레터에 반영되도록 id 로 받음
  const update = (id: string, patch: Partial<NewsletterRecord>) => {
    const saver = savers.current.get(id);
    if (!saver) return;
    const item = saver.record();
    const next: NewsletterRecord = { ...item, ...patch, status: patch.status ?? (item.status === "scheduled" && !item.historical ? "review" : item.status) };
    saver.change(next, patch.wizardStep !== undefined || next.status !== item.status);  // 단계 이동·상태 변경은 바로 저장
    setSelected((current) => (current?.id === id ? next : current));
  };

  const addNew = async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const record = await createNewsletter();
      startSaver(record);
      setSelected(record);
      void refresh().catch(() => {});
    } catch {
      setNotice(SAVE_FAILED);
    } finally {
      busy.current = false;
    }
  };

  const deleteDraft = async () => {
    if (!deleteTarget || deleteTarget.status !== "draft" || deleteTarget.historical) return;
    const { id } = deleteTarget;
    setDeleteTarget(null);
    try {
      await removeDraft(id);
      setNotice("작성 중인 뉴스레터 초안을 삭제했습니다.");
    } catch {
      setNotice("삭제하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
    }
  };

  return <div className="mail-page newsletter-page">
    <PageHeader href="/broadcast/newsletter" badge="발송 시뮬레이션" description="수신 동의 참가자에게 보내는 정기 뉴스레터를 만들고 발송 상태를 관리해요." actions={<button type="button" className="primary-button" onClick={addNew} disabled={listState !== "ready"}><Plus size={15} /> 새 뉴스레터</button>} trail={selected ? [{ label: selected.title || "새 뉴스레터" }] : undefined} onMenuClick={closeWizard} />
    {listState === "ready" ? <NewsletterList today={today} records={records} counts={counts} visible={visible} filtered={filtered} query={query} filter={filter} from={from} to={to} page={page} pageSize={pageSize} setQuery={(value) => { setQuery(value); setPage(1); }} setFilter={(value) => { setFilter(value); setPage(1); }} setFrom={(value) => { setFrom(value); setPage(1); }} setTo={(value) => { setTo(value); setPage(1); }} setPage={setPage} setPageSize={(value) => { setPageSize(value); setPage(1); }} onReset={() => { setQuery(""); setFilter("all"); setFrom(""); setTo(""); setPage(1); }} onOpen={(id) => void open(id)} onDelete={setDeleteTarget} /> : <section className="mail-section"><div className="mail-card newsletter-list-card">{listState === "error" ? <LoadError onRetry={() => void load()} /> : <div className="newsletter-list-skeleton" aria-label="불러오는 중…">{[0, 1, 2].map((n) => <span key={n} className="skeleton skeleton-line" />)}</div>}</div></section>}
    {selected && <NewsletterWizardModal key={selected.id} record={selected} onChange={(patch) => update(selected.id, patch)} onClose={closeWizard} />}
    {preview && createPortal(<MailPreviewModal record={preview} selectedContents={resolveContents(preview)} header={<SentPreviewHeader record={preview} />} emptyMessage={preview.historical && !preview.copyBlocks?.length ? "지난 발송 문안이라 콘텐츠별 소개글이 없어요." : undefined} onClose={() => setPreview(null)} />, document.body)}
    {notice && createPortal(<Toast message={notice} onClose={() => setNotice("")} />, document.body)}  {/* 작성 창 위에 보이게 */}
    {deleteTarget && <DeleteDraftConfirm record={deleteTarget} onClose={() => setDeleteTarget(null)} onConfirm={deleteDraft} />}
  </div>;
}

type NewsletterListProps = { today?: string; records: NewsletterSummary[]; counts: Record<NewsletterStatus, number>; visible: NewsletterSummary[]; filtered: NewsletterSummary[]; query: string; filter: NewsletterStatus | "all"; from: string; to: string; page: number; pageSize: number; setQuery: (value: string) => void; setFilter: (value: NewsletterStatus | "all") => void; setFrom: (value: string) => void; setTo: (value: string) => void; setPage: (value: number) => void; setPageSize: (value: number) => void; onReset: () => void; onOpen: (id: string) => void; onDelete: (record: NewsletterSummary) => void };
function NewsletterList({ today, records, counts, visible, filtered, query, filter, from, to, page, pageSize, setQuery, setFilter, setFrom, setTo, setPage, setPageSize, onReset, onOpen, onDelete }: NewsletterListProps) {
  const chips = ["all", ...statusKeys] as const;
  return <section className="mail-section">
    <CountBoxes items={statusKeys.map((status) => ({ label: labels[status], count: counts[status], tone: tones[status], active: filter === status, onClick: () => setFilter(filter === status ? "all" : status) }))} />
    <div className="mail-card newsletter-list-card">
      <div className="newsletter-chip-row"><div className="thank-you-chips" role="group" aria-label="상태로 보기">{chips.map((status) => { const count = status === "all" ? records.length : counts[status]; return <button key={status} type="button" className={`${filter === status ? "active" : ""} ${count ? "" : "is-empty"}`} aria-pressed={filter === status} onClick={() => setFilter(status)}>{status === "all" ? "전체" : labels[status]} <span>{count}</span></button>; })}</div><button type="button" className="inquiry-reset" onClick={onReset} disabled={!query && filter === "all" && !from && !to} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button></div>
      <div className="newsletter-filters"><label className="search-input newsletter-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="뉴스레터 제목 검색" /></label><div className="newsletter-date-filter"><span>수정일</span><DateField value={from} base={today} onChange={setFrom} /><span>~</span><DateField value={to} base={today} onChange={setTo} /></div></div>
      <div className="newsletter-table-wrap">
        <table className="recipient-table newsletter-table">
          <thead><tr><th>제목</th><th>수신 대상</th><th>콘텐츠</th><th>수정일</th><th>발송일</th><th>상태</th><th aria-label="삭제" /><th aria-hidden="true" /></tr></thead>
          <tbody>{visible.map((item) => <NewsletterRow key={item.id} item={item} onOpen={onOpen} onDelete={onDelete} />)}</tbody>
        </table>
        {!visible.length && <EmptyState message="조건에 맞는 뉴스레터가 없습니다." />}
      </div>
      <div className="pagination"><span>전체 {filtered.length}건 · 데이터 {records.length}건</span><div><select value={pageSize} onChange={(event) => setPageSize(Number(event.target.value))}><option value="10">10건</option><option value="20">20건</option><option value="50">50건</option></select><button className="page-button" disabled={page <= 1} onClick={() => setPage(page - 1)} type="button"><ChevronLeft size={15} /></button><span>{page} / {Math.max(1, Math.ceil(filtered.length / pageSize))}</span><button className="page-button" disabled={page >= Math.ceil(filtered.length / pageSize)} onClick={() => setPage(page + 1)} type="button"><ChevronRight size={15} /></button></div></div>
    </div>
  </section>;
}

function NewsletterRow({ item, onOpen, onDelete }: { item: NewsletterSummary; onOpen: (id: string) => void; onDelete: (record: NewsletterSummary) => void }) {
  const title = item.title || "제목 없는 초안";
  const [scheduledDay, scheduledTime] = (item.scheduledAt ?? "").split(" ");
  const scheduled = newsletterShortDate(scheduledDay);
  const sentDate = item.historical ? item.issue : newsletterShortDate(item.sentAt ?? undefined) ?? (scheduled ? `${scheduled} ${scheduledTime ?? ""}` : "");
  return <tr tabIndex={0} className="newsletter-clickable-row" onClick={() => onOpen(item.id)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onOpen(item.id); } }}>
    <td><strong className={item.title ? "" : "is-untitled"}>{title}</strong>{item.historical && <small>지난 발송 문안 · 원본 자료</small>}</td>
    <td>{item.historical ? "—" : <>{item.audienceConditional ? "조건 선택" : "수신 동의 참가자 전체"}<small>{item.recipientCount === null ? "—" : `${item.recipientCount}명`}</small></>}</td>
    <td>{item.historical ? "—" : `${item.contentCount}건`}</td>
    <td>{newsletterShortDate(item.updatedAt ?? undefined) ?? "—"}</td>
    <td>{sentDate || "—"}</td>
    <td><StatusText tone={tones[item.status]}>{labels[item.status]}</StatusText></td>
    <td onClick={(event) => event.stopPropagation()} onKeyDown={(event) => event.stopPropagation()}>{item.status === "draft" && !item.historical && <button type="button" className="icon-button newsletter-row-delete" aria-label={`${title} 초안 삭제`} title="초안 삭제" onClick={() => onDelete(item)}><Trash2 size={14} /></button>}</td>
    <td className="newsletter-row-chevron" aria-hidden="true">›</td>
  </tr>;
}

function SentPreviewHeader({ record }: { record: NewsletterRecord }) {
  const sent = newsletterShortDate(record.sentAt);
  return <div><div className="newsletter-wizard-title-row"><h2>{record.title || "제목 없는 뉴스레터"}</h2><StatusText tone={tones[record.status]}>{labels[record.status]}</StatusText>{record.historical && <StatusText tone="muted">지난 발송 문안</StatusText>}</div><p className="newsletter-preview-subtitle">{[record.issue || "호수 미설정", sent && `발송 ${sent}`].filter(Boolean).join(" · ")}</p></div>;
}

function NewsletterWizardModal({ record, onChange, onClose }: { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onClose: () => void }) {
  useModalClose({ onClose });
  return createPortal(<div className="newsletter-wizard-overlay" role="presentation"><div className="newsletter-wizard-modal" role="dialog" aria-modal="true" aria-labelledby="newsletter-wizard-title"><NewsletterWizard record={record} onChange={onChange} onBack={onClose} /></div></div>, document.body);
}

function DeleteDraftConfirm({ record, onClose, onConfirm }: { record: NewsletterSummary; onClose: () => void; onConfirm: () => void }) {
  useModalClose({ onClose });
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="delete-newsletter-title"><h2 id="delete-newsletter-title">뉴스레터 초안 삭제</h2><p>{record.title || "제목 없는 초안"} 초안을 삭제하시겠습니까?</p><p className="newsletter-warning">작성 중인 내용과 임시 저장 데이터가 목록에서 제거됩니다. 발송 완료 이력은 삭제할 수 없습니다.</p><div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" onClick={onConfirm}><Trash2 size={14} /> 삭제</button></div></div></div>, document.body);
}

function TimeFields({ value, onChange }: { value: string; onChange: (value: string) => void }) { const [rawHour, minute] = value.split(":").map(Number); const am = rawHour < 12; const hour = rawHour % 12 || 12; const set = (nextAm: boolean, nextHour: number, nextMinute: number) => onChange(`${String(nextAm ? nextHour % 12 : nextHour % 12 + 12).padStart(2, "0")}:${String(nextMinute).padStart(2, "0")}`); return <div className="newsletter-time-fields"><select value={am ? "AM" : "PM"} onChange={(event) => set(event.target.value === "AM", hour, minute)}><option value="AM">오전</option><option value="PM">오후</option></select><select value={hour} onChange={(event) => set(am, Number(event.target.value), minute)}>{Array.from({ length: 12 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}시</option>)}</select><select value={minute} onChange={(event) => set(am, hour, Number(event.target.value))}>{Array.from({ length: 12 }, (_, index) => <option key={index * 5} value={index * 5}>{String(index * 5).padStart(2, "0")}분</option>)}</select></div>; }

/** 달력이 보이는 영역(본문 스크롤 영역·작성 창 본문과 창이 겹치는 곳)을 벗어나면 오른쪽 맞춤·위로 펼침. 문의 화면 기간 팝오버와 같은 규칙 */
function useCalendarFit(open: boolean, month: Date, popoverRef: React.RefObject<HTMLDivElement | null>) {
  useLayoutEffect(() => {
    const pop = popoverRef.current;
    if (!open || !pop) return;
    const fit = () => {
      Object.assign(pop.style, { left: "", right: "", top: "", bottom: "" });
      const area = pop.closest(".newsletter-wizard-card, .main-content")?.getBoundingClientRect();
      const right = Math.min(area?.right ?? window.innerWidth, window.innerWidth);
      const top = Math.max(area?.top ?? 0, 0);
      const bottom = Math.min(area?.bottom ?? window.innerHeight, window.innerHeight);
      const rect = pop.getBoundingClientRect();
      const trigger = pop.parentElement!.getBoundingClientRect();
      if (rect.right > right - 8) { pop.style.left = "auto"; pop.style.right = "0"; }
      if (rect.bottom <= bottom - 8) return;
      if (trigger.top - rect.height - 8 >= top) { pop.style.top = "auto"; pop.style.bottom = "calc(100% + 6px)"; }
      else pop.style.top = `${Math.max(top + 8, bottom - 8 - rect.height) - trigger.top}px`;  // 위·아래 다 모자라면 버튼에 겹쳐 화면 안으로
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [open, month, popoverRef]);
}

function DateField({ value, onChange, min, base }: { value: string; onChange: (value: string) => void; min?: string; base?: string }) { const initial = value ? new Date(`${value}T00:00:00`) : new Date(); const [open, setOpen] = useState(false); const [month, setMonth] = useState(new Date(initial.getFullYear(), initial.getMonth(), 1)); const ref = useRef<HTMLDivElement>(null); const popoverRef = useRef<HTMLDivElement>(null); useCalendarFit(open, month, popoverRef); useEffect(() => { if (!open) return; const close = (event: MouseEvent) => { if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false); }; const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } }; document.addEventListener("mousedown", close); document.addEventListener("keydown", escape); return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); }; }, [open]); const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate(); const offset = new Date(month.getFullYear(), month.getMonth(), 1).getDay(); const choose = (day: number) => { const next = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; if (!min || next >= min) { onChange(next); setOpen(false); } }; return <div className="newsletter-date-field" ref={ref}><button type="button" aria-haspopup="dialog" aria-expanded={open} onClick={() => { const shown = value || min || base;  /* 고른 날, 없으면 최소 날짜·기준일의 달에서 열기 */ setMonth(shown ? new Date(`${shown}T00:00:00`) : month); setOpen((current) => !current); }}>{value || "날짜 선택"}</button>{open && <div ref={popoverRef} className="newsletter-calendar" role="dialog" aria-label="날짜 선택"><div className="newsletter-calendar-head"><strong>{new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "long" }).format(month)}</strong><div className="newsletter-calendar-nav"><button type="button" aria-label="이전 달" onClick={() => setMonth((current) => new Date(current.getFullYear(), current.getMonth() - 1, 1))}><ChevronLeft size={14} /></button><button type="button" aria-label="다음 달" onClick={() => setMonth((current) => new Date(current.getFullYear(), current.getMonth() + 1, 1))}><ChevronRight size={14} /></button></div></div><div className="newsletter-calendar-grid"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span>{Array.from({ length: offset }, (_, index) => <span key={`blank-${index}`} />)}{Array.from({ length: days }, (_, index) => { const day = index + 1; const date = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; return <button key={date} type="button" disabled={!!min && date < min} className={date === value ? "selected" : ""} onClick={() => choose(day)}>{day}</button>; })}</div></div>}</div>; }

function ContentModal({ title, keywords, candidates, selectedIds, onClose, onApply }: { title: string; keywords: string[]; candidates: NewsletterContentCandidateState[]; selectedIds: string[]; onClose: () => void; onApply: (ids: string[]) => void }) {
  useModalClose({ onClose });
  const [selected, setSelected] = useState(selectedIds);
  const [type, setType] = useState("all");
  const [, setDraggingId] = useState<string | null>(null);
  const [dragOverId, setDragOverId] = useState<string | null>(null);
  const candidateById = useMemo(() => new Map(candidates.map((item) => [item.id, item])), [candidates]);
  const visible = candidates.filter((item) => type === "all" || (type === "event" ? item.type === "event" : item.type === "publication" && item.channel.toLowerCase().includes(type)));
  const eventCount = candidates.filter((item) => item.type === "event").length;
  const toggle = (id: string) => setSelected((current) => {
    if (current.includes(id)) return current.filter((item) => item !== id);
    if (current.length >= 3) return current;
    const item = candidateById.get(id);
    if (!item) return current;
    if (item.type === "event") return [...current.filter((candidateId) => candidateById.get(candidateId)?.type !== "event"), id];
    const eventId = current.find((candidateId) => candidateById.get(candidateId)?.type === "event");
    return eventId ? [...current.filter((candidateId) => candidateId !== eventId), id, eventId] : [...current, id];
  });
  const reorder = useCallback((fromId: string, toId: string) => setSelected((current) => {
    if (candidateById.get(fromId)?.type === "event" || candidateById.get(toId)?.type === "event") return current;
    const next = [...current]; const from = next.indexOf(fromId); const to = next.indexOf(toId); if (from < 0 || to < 0 || from === to) return current; next.splice(from, 1); next.splice(to, 0, fromId); return next;
  }), [candidateById]);
  const startDrag = useCallback((id: string, event: React.PointerEvent<HTMLElement> | PointerEvent) => {
    event.preventDefault();
    setDraggingId(id);
    setDragOverId(id);
    const move = (current: PointerEvent) => {
      const target = document.elementFromPoint(current.clientX, current.clientY) as HTMLElement | null;
      setDragOverId(target?.closest<HTMLElement>("[data-modal-sortable-id]")?.dataset.modalSortableId ?? null);
    };
    const end = (current: PointerEvent) => {
      const target = document.elementFromPoint(current.clientX, current.clientY) as HTMLElement | null;
      const targetId = target?.closest<HTMLElement>("[data-modal-sortable-id]")?.dataset.modalSortableId;
      if (targetId && targetId !== id) reorder(id, targetId);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      setDraggingId(null);
      setDragOverId(null);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end, { once: true });
  }, [reorder]);
  const startDragRef = useRef(startDrag);
  useEffect(() => { startDragRef.current = startDrag; }, [startDrag]);
  useEffect(() => {
    const beginDrag = (event: PointerEvent) => {
      const target = event.target as HTMLElement;
      if (target.closest("a, button, input, textarea, select, [data-drag-exclude=\"true\"]") && !target.closest(".newsletter-drag-handle")) return;
      const row = target.closest<HTMLElement>("[data-modal-sortable-id]");
      const id = row?.dataset.modalSortableId;
      if (id) startDragRef.current(id, event);
    };
    document.addEventListener("pointerdown", beginDrag);
    return () => document.removeEventListener("pointerdown", beginDrag);
  }, []);
  const moveDrag = () => undefined;
  const endDrag = () => undefined;
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal newsletter-content-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><h2>콘텐츠 직접 선택 및 편집</h2><strong className="newsletter-modal-context-title">{title || "제목 미확정"}</strong><span className="newsletter-modal-keywords">{keywords.length ? keywords.join(" · ") : "핵심 키워드 미확정"}</span></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><div className="modal-toolbar newsletter-content-toolbar"><span className="newsletter-muted">제목과 키워드에 관련된 콘텐츠만 표시합니다.</span><select value={type} onChange={(event) => setType(event.target.value)} aria-label="콘텐츠 유형"><option value="all">전체 유형</option><option value="blog">블로그</option><option value="linkedin">링크드인</option><option value="event" disabled={!eventCount}>예정 행사 ({eventCount})</option></select></div><div className="newsletter-content-picker"><div className="newsletter-content-picker-list"><div className="newsletter-picker-heading"><strong>관련 콘텐츠 후보</strong><span>{visible.length}개</span></div>{visible.map((item) => <label className={`newsletter-picker-item ${selected.includes(item.id) ? "selected" : ""}`} key={item.id}><input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggle(item.id)} /><span><strong>{item.title}</strong><small>{item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠")} · {item.topic} · {item.date}</small><small className="newsletter-content-description">콘텐츠 본문을 확인할 수 없습니다.</small>{item.url && <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크 확인</a>}</span></label>)}{!visible.length && <p className="newsletter-empty-inline">관련 콘텐츠가 없습니다.</p>}</div><aside className="newsletter-content-picker-selected"><div className="newsletter-picker-heading"><strong>최종 선택 콘텐츠</strong><span>{selected.length} / 3개</span></div>{selected.map((id, index) => { const item = candidateById.get(id); return item ? <div className={`newsletter-picker-selected-item ${dragOverId === id ? "is-drag-over" : ""}`} key={id} data-modal-sortable-id={id} data-drag-exclude={item.type === "event" ? "true" : undefined}><button className="newsletter-drag-handle" type="button" disabled={item.type === "event"} onPointerDown={(event) => item.type !== "event" && startDrag(id, event)} onPointerMove={moveDrag} onPointerUp={endDrag} aria-label={`${item.title} 순서 변경`}><GripVertical size={16} /></button><span><b>{index + 1}</b><strong>{item.title}</strong><small>{item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠")}{item.url && <> · <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크</a></>}</small></span><button className="icon-button" type="button" onClick={() => toggle(id)} aria-label="선택 해제"><Trash2 size={13} /></button></div> : null; })}{!selected.length && <p className="newsletter-empty-inline">선택한 콘텐츠가 없습니다.</p>}</aside></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={selected.length < 2 || selected.length > 3 || !selected.some((id) => candidateById.get(id)?.type === "publication")} onClick={() => onApply(selected)}>선택 완료</button></div></div></div>, document.body);
}
function LinkModal({ record, onChange, onClose }: { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onClose: () => void }) { useModalClose({ onClose }); const [title, setTitle] = useState(""); const [url, setUrl] = useState(""); const [kind, setKind] = useState("기타"); const [intro, setIntro] = useState(""); const submit = () => { if (!title.trim() || !isValidUrl(url)) return; onChange({ customLinks: [...record.customLinks, { id: `link-${Date.now()}`, title: title.trim(), url, kind, intro }] }); onClose(); }; return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal newsletter-link-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><h2>추가 링크 등록</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><label>콘텐츠 제목<input value={title} onChange={(event) => setTitle(event.target.value)} /></label><label>URL<input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" /></label><label>콘텐츠 종류<select value={kind} onChange={(event) => setKind(event.target.value)}>{["블로그", "LinkedIn", "YouTube", "랜딩페이지", "행사 안내", "기타"].map((item) => <option key={item}>{item}</option>)}</select></label><label>소개 문구<textarea value={intro} onChange={(event) => setIntro(event.target.value)} /></label><div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!title.trim() || !isValidUrl(url)} onClick={submit}><Plus size={15} /> 링크 추가</button></div></div></div>, document.body); }

function Confirm({ kind, count, onClose, onConfirm }: { kind: "send" | "schedule"; count: number; onClose: () => void; onConfirm: () => void }) { useModalClose({ onClose }); return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true"><h2>{kind === "send" ? "뉴스레터 지금 발송" : "뉴스레터 예약 발송"}</h2><p>{count}명에게 {kind === "send" ? "뉴스레터를 지금 모의 발송" : "뉴스레터를 예약 발송"}하시겠습니까?</p><p className="newsletter-warning">실제 외부 이메일은 발송되지 않습니다.</p><div className="send-confirm-actions"><button className="secondary-button" onClick={onClose} type="button">취소</button><button className="primary-button" onClick={onConfirm} type="button">{kind === "send" ? <><Send size={15} /> 지금 발송</> : <><CalendarCheck size={15} /> 예약 발송</>}</button></div></div></div>, document.body); }

export { Confirm, ContentModal, DateField, LinkModal, TimeFields };
