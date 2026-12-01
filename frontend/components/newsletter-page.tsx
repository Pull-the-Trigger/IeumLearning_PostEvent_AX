"use client";

import { createPortal } from "react-dom";
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { CalendarCheck, ChevronLeft, ChevronRight, ExternalLink, Eye, FileText, GripVertical, MoreHorizontal, Plus, RotateCcw, Search, Send, Trash2, Users, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import { PageHeader } from "@/components/page-header";
import { isValidUrl } from "@/lib/thank-you-mail-data";
import { getNewsletterProfiles, initialNewsletters, newsletterShortDate, newsletterStatusLabels, newsletterStatusTones, newsletterCompanySizes, newsletterIndustries, newsletterInterests, newsletterRoles, newsletterStorageKey, publicationCatalog, type NewsletterAudience, type NewsletterContentCandidateState, type NewsletterRecord, type NewsletterStatus, type Publication } from "@/lib/newsletter-data";
import { NewsletterWizard } from "@/components/newsletter-wizard";
import { useModalClose } from "@/lib/use-modal-close";
const labels = newsletterStatusLabels;
const tones = newsletterStatusTones;
const statusKeys = Object.keys(newsletterStatusLabels) as NewsletterStatus[];
const emptyAudience = (): NewsletterAudience => ({ mode: "all-consent", roles: [], industries: [], companySizes: [], interests: [] });

function recipientCount(audience: NewsletterAudience) {
  const profiles = getNewsletterProfiles();
  if (audience.industries.length || audience.companySizes.length) return null;
  if (audience.mode === "all-consent" || (!audience.roles.length && !audience.interests.length)) return profiles.length;
  return profiles.filter((person) => !audience.roles.length || audience.roles.some((role) => role === "경영진" ? /대표|임원|경영/.test(person.title) : role === "HR" ? /HR|인사/.test(person.title) : role === "교육" ? /교육|인재개발/.test(person.title) : role === "DX·AX" ? /DX|AX/.test(person.title) : role === "IT" ? /IT/.test(person.title) : role === "개발" ? /개발/.test(person.title) : role === "영업" ? /영업|생산|재무/.test(person.title) : !person.title)).length;
}

export function NewsletterPage() {
  const [records, setRecords] = useState<NewsletterRecord[]>(initialNewsletters);
  const [hydrated, setHydrated] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [filter, setFilter] = useState<NewsletterStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [notice, setNotice] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<NewsletterRecord | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        const saved = window.localStorage.getItem(newsletterStorageKey);
        if (saved) setRecords((JSON.parse(saved) as NewsletterRecord[]).map((item) => {
          const keywords = item.keywords ?? [];
          const legacyConfirmedKeywords = item.confirmedKeywords ?? (item.keywordsConfirmed === undefined && keywords.length ? [...keywords] : undefined);
          return {
            ...item,
            customLinks: item.customLinks ?? [],
            ...(legacyConfirmedKeywords ? { confirmedKeywords: legacyConfirmedKeywords, keywordsConfirmed: true } : {}),
            ...(item.titleConfirmed && item.confirmedTitle === undefined ? { confirmedTitle: item.title } : {}),
          };
        }));
      } catch { /* keep seed data */ }
      setHydrated(true);
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (hydrated) window.localStorage.setItem(newsletterStorageKey, JSON.stringify(records));
  }, [hydrated, records]);

  useEffect(() => {
    if (!selectedId) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";  // Esc 닫기는 NewsletterWizardModal 의 useModalClose (DESIGN_RULES 6-5)
    return () => { document.body.style.overflow = previousOverflow; };
  }, [selectedId]);

  const filtered = useMemo(() => records.filter((item) => {
    return (!query || item.title.toLowerCase().includes(query.toLowerCase()))
      && (filter === "all" || item.status === filter)
      && (!from || item.updatedAt === "미확인" || item.updatedAt >= from)
      && (!to || item.updatedAt === "미확인" || item.updatedAt <= to);
  }), [filter, from, query, records, to]);
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const selected = records.find((item) => item.id === selectedId) ?? null;
  const counts = useMemo(() => Object.fromEntries(statusKeys.map((status) => [status, records.filter((item) => item.status === status).length])) as Record<NewsletterStatus, number>, [records]);

  const update = (patch: Partial<NewsletterRecord>) => {
    if (!selected) return;
    setRecords((items) => items.map((item) => item.id === selected.id ? {
      ...item,
      ...patch,
      updatedAt: item.historical ? item.updatedAt : "2026-11-26",
      status: patch.status ?? (item.status === "scheduled" && !item.historical ? "review" : item.status),
    } : item));
  };

  const addNew = () => {
    const id = `newsletter-${Date.now()}`;
    setRecords((items) => [{ id, title: "", purpose: "", issue: "", createdAt: "2026-11-26", updatedAt: "2026-11-26", status: "draft", audience: emptyAudience(), publicationIds: [], customLinks: [], intro: "", sender: "이음러닝 마케팅본부장 한서윤", subject: "", body: "", attachments: [], history: [] }, ...items]);
    setSelectedId(id);
  };

  const deleteDraft = () => {
    if (!deleteTarget || deleteTarget.status !== "draft" || deleteTarget.historical) return;
    setRecords((items) => items.filter((item) => item.id !== deleteTarget.id));
    setDeleteTarget(null);
    setNotice("작성 중인 뉴스레터 초안을 삭제했습니다.");
  };

  return <div className="mail-page newsletter-page">
    <PageHeader href="/broadcast/newsletter" description="수신 동의 참가자에게 보내는 정기 뉴스레터를 만들고 발송 상태를 관리해요." badge="예시 데이터" actions={<button type="button" className="primary-button" onClick={addNew}><Plus size={15} /> 새 뉴스레터</button>} trail={selected ? [{ label: selected.title || "새 뉴스레터" }] : undefined} onMenuClick={() => setSelectedId(null)} />
    <NewsletterList records={records} counts={counts} visible={visible} filtered={filtered} query={query} filter={filter} from={from} to={to} page={page} pageSize={pageSize} setQuery={(value) => { setQuery(value); setPage(1); }} setFilter={(value) => { setFilter(value); setPage(1); }} setFrom={(value) => { setFrom(value); setPage(1); }} setTo={(value) => { setTo(value); setPage(1); }} setPage={setPage} setPageSize={(value) => { setPageSize(value); setPage(1); }} onOpen={setSelectedId} onDelete={setDeleteTarget} />
    {selected && <NewsletterWizardModal record={selected} onChange={update} onClose={() => setSelectedId(null)} />}
    {notice && <div className="newsletter-toast" role="status">{notice}<button type="button" onClick={() => setNotice("")}><X size={14} /></button></div>}
    {deleteTarget && <DeleteDraftConfirm record={deleteTarget} onClose={() => setDeleteTarget(null)} onConfirm={deleteDraft} />}
  </div>;
}

type NewsletterListProps = { records: NewsletterRecord[]; counts: Record<NewsletterStatus, number>; visible: NewsletterRecord[]; filtered: NewsletterRecord[]; query: string; filter: NewsletterStatus | "all"; from: string; to: string; page: number; pageSize: number; setQuery: (value: string) => void; setFilter: (value: NewsletterStatus | "all") => void; setFrom: (value: string) => void; setTo: (value: string) => void; setPage: (value: number) => void; setPageSize: (value: number) => void; onOpen: (id: string) => void; onDelete: (record: NewsletterRecord) => void };
function NewsletterList({ records, counts, visible, filtered, query, filter, from, to, page, pageSize, setQuery, setFilter, setFrom, setTo, setPage, setPageSize, onOpen, onDelete }: NewsletterListProps) {
  const chips = ["all", ...statusKeys] as const;
  return <section className="mail-section">
    <div className="mail-card newsletter-list-card">
      <div className="thank-you-chips" role="group" aria-label="상태로 보기">{chips.map((status) => { const count = status === "all" ? records.length : counts[status]; return <button key={status} type="button" className={`${filter === status ? "active" : ""} ${count ? "" : "is-empty"}`} aria-pressed={filter === status} onClick={() => setFilter(status)}>{status === "all" ? "전체" : labels[status]} <span>{count}</span></button>; })}</div>
      <div className="newsletter-filters"><label className="search-input newsletter-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="뉴스레터 제목 검색" /></label><div className="newsletter-date-filter"><span>수정일</span><DateField value={from} onChange={setFrom} /><span>~</span><DateField value={to} onChange={setTo} /><button className="text-button" type="button" onClick={() => { setFrom(""); setTo(""); }}>초기화</button></div></div>
      <div className="newsletter-table-wrap">
        <table className="recipient-table newsletter-table">
          <thead><tr><th>제목</th><th>수신 대상</th><th>콘텐츠</th><th>수정일</th><th>발송일</th><th>상태</th><th aria-label="더보기" /><th aria-hidden="true" /></tr></thead>
          <tbody>{visible.map((item) => <NewsletterRow key={item.id} item={item} onOpen={onOpen} onDelete={onDelete} />)}</tbody>
        </table>
        {!visible.length && <EmptyState message="조건에 맞는 뉴스레터가 없습니다." />}
      </div>
      <div className="pagination"><span>전체 {filtered.length}건 · 데이터 {records.length}건</span><div><select value={pageSize} onChange={(event) => setPageSize(Number(event.target.value))}><option value="10">10건</option><option value="20">20건</option><option value="50">50건</option></select><button className="page-button" disabled={page <= 1} onClick={() => setPage(page - 1)} type="button"><ChevronLeft size={15} /></button><span>{page} / {Math.max(1, Math.ceil(filtered.length / pageSize))}</span><button className="page-button" disabled={page >= Math.ceil(filtered.length / pageSize)} onClick={() => setPage(page + 1)} type="button"><ChevronRight size={15} /></button></div></div>
    </div>
  </section>;
}

function NewsletterRow({ item, onOpen, onDelete }: { item: NewsletterRecord; onOpen: (id: string) => void; onDelete: (record: NewsletterRecord) => void }) {
  const title = item.title || "제목 없는 초안";
  const conditional = item.audience.roles.length || item.audience.interests.length;
  const count = item.historical ? null : recipientCount(item.audience);
  const scheduled = newsletterShortDate(item.scheduledDate);
  const sentDate = item.historical ? item.issue : newsletterShortDate(item.sentAt) ?? (scheduled ? `${scheduled} ${item.scheduledTime ?? ""}` : "");
  return <tr tabIndex={0} className="newsletter-clickable-row" onClick={() => onOpen(item.id)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onOpen(item.id); } }}>
    <td><strong className={item.title ? "" : "is-untitled"}>{title}</strong>{item.historical && <small>지난 발송 문안 · 원본 자료</small>}</td>
    <td>{item.historical ? "—" : <>{conditional ? "조건 선택" : "수신 동의 참가자 전체"}<small>{count === null ? "—" : `${count}명`}</small></>}</td>
    <td>{item.historical ? "—" : `${item.publicationIds.length + item.customLinks.length}건`}</td>
    <td>{newsletterShortDate(item.updatedAt) ?? "—"}</td>
    <td>{sentDate || "—"}</td>
    <td><StatusText tone={tones[item.status]}>{labels[item.status]}</StatusText></td>
    <td onClick={(event) => event.stopPropagation()} onKeyDown={(event) => event.stopPropagation()}>{item.status === "draft" && !item.historical && <RowMenu title={title} onDelete={() => onDelete(item)} />}</td>
    <td className="newsletter-row-chevron" aria-hidden="true">›</td>
  </tr>;
}

function RowMenu({ title, onDelete }: { title: string; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => { if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); };
  }, [open]);
  return <div className="newsletter-row-menu" ref={ref}>
    <button type="button" className="newsletter-row-more" aria-label={`${title} 더보기`} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((current) => !current)}><MoreHorizontal size={16} /></button>
    {open && <div className="newsletter-row-menu-list" role="menu"><button type="button" role="menuitem" onClick={() => { setOpen(false); onDelete(); }}>초안 삭제</button></div>}
  </div>;
}

function NewsletterWizardModal({ record, onChange, onClose }: { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onClose: () => void }) {
  useModalClose({ onClose });
  return createPortal(<div className="newsletter-wizard-overlay" role="presentation"><div className="newsletter-wizard-modal" role="dialog" aria-modal="true" aria-labelledby="newsletter-wizard-title"><NewsletterWizard record={record} onChange={onChange} onBack={onClose} /></div></div>, document.body);
}

function DeleteDraftConfirm({ record, onClose, onConfirm }: { record: NewsletterRecord; onClose: () => void; onConfirm: () => void }) {
  useModalClose({ onClose });
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="delete-newsletter-title"><h2 id="delete-newsletter-title">뉴스레터 초안 삭제</h2><p>{record.title || "제목 없는 초안"} 초안을 삭제하시겠습니까?</p><p className="newsletter-warning">작성 중인 내용과 임시 저장 데이터가 목록에서 제거됩니다. 발송 완료 이력은 삭제할 수 없습니다.</p><div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" onClick={onConfirm}><Trash2 size={14} /> 삭제</button></div></div></div>, document.body);
}

type EditorProps = { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onBack: () => void; onAudience: () => void; onContent: () => void; onLink: () => void; onPreview: () => void; onAction: (kind: "send" | "schedule") => void };
function Editor({ record, onChange, onBack, onAudience, onContent, onLink, onPreview, onAction }: EditorProps) {
  const contents = record.publicationIds.map((id) => publicationCatalog.find((item) => item.id === id)).filter(Boolean) as Publication[];
  const registerMaterials = () => { const registered = contents.filter((item) => !record.attachments.some((file) => file.name === item.title)).map((item) => ({ id: `publication-file-${item.id}`, name: item.title, source: "등록 자료" as const })); onChange({ attachments: [...record.attachments, ...registered] }); };
  return <section className="mail-section newsletter-editor"><div className="mail-section-heading"><div><button className="text-button" type="button" onClick={onBack}>← 목록으로</button><h2>{record.title || "새 뉴스레터"}</h2><p>상태: {labels[record.status]} · 변경 시 재검토가 필요합니다.</p></div><StatusText tone={tones[record.status]}>{labels[record.status]}</StatusText></div><div className="mail-card newsletter-editor-card">
    <section className="newsletter-editor-section"><Section index="01" title="뉴스레터 기본 정보" /><div className="newsletter-form-grid"><label>제목<input disabled={record.historical} value={record.title} onChange={(event) => onChange({ title: event.target.value })} /></label><label>발행 목적<input disabled={record.historical} value={record.purpose} onChange={(event) => onChange({ purpose: event.target.value })} /></label><label>호수(선택)<input disabled={record.historical} value={record.issue} onChange={(event) => onChange({ issue: event.target.value })} /></label><div className="newsletter-meta-fields"><span>작성일 · {record.createdAt}</span><span>수정일 · {record.updatedAt}</span></div></div></section>
    <section className="newsletter-editor-section"><Section index="02" title="수신 대상 설정" action={<button className="secondary-button" onClick={onAudience} type="button"><Users size={15} /> 대상 설정</button>} /><p className="newsletter-audience-summary">{record.historical ? "발송 조건 미확인" : record.audience.roles.length || record.audience.industries.length || record.audience.companySizes.length || record.audience.interests.length ? "조건 선택" : "전체 수신 동의 고객"} · {record.historical ? "미확인" : recipientCount(record.audience) === null ? "추정 불가" : `${recipientCount(record.audience)}명`}</p></section>
    <section className="newsletter-editor-section"><Section index="03" title="콘텐츠 구성" action={<div className="newsletter-inline-actions"><button className="secondary-button" onClick={onContent} type="button"><FileText size={15} /> 발행 콘텐츠 선택</button><button className="secondary-button" onClick={onLink} type="button"><Plus size={15} /> 추가 링크 등록</button><button className="secondary-button" onClick={registerMaterials} type="button"><FileText size={15} /> 추가 파일 첨부</button></div>} /><p className="newsletter-selected-content">선택된 콘텐츠 {contents.length + record.customLinks.length}건 · 첨부파일 {record.attachments.length}개</p><div className="newsletter-selected-list">{contents.map((item) => <div key={item.id}><span><strong>{item.title}</strong><small>{item.audience} · {item.channel} · {item.publishedAt} · 등록 콘텐츠</small></span><button className="icon-button" type="button" onClick={() => onChange({ publicationIds: record.publicationIds.filter((id) => id !== item.id) })} aria-label="제거"><Trash2 size={14} /></button></div>)}{record.customLinks.map((item) => <div key={item.id}><span><strong>{item.title}</strong><small>{item.kind} · 직접 등록 링크 · {item.url}</small></span><button className="icon-button" type="button" onClick={() => onChange({ customLinks: record.customLinks.filter((link) => link.id !== item.id) })} aria-label="링크 제거"><Trash2 size={14} /></button></div>)}{!contents.length && !record.customLinks.length && <p className="newsletter-empty-inline">선택된 콘텐츠가 없습니다.</p>}</div><AttachmentBox record={record} onChange={onChange} onRegister={registerMaterials} /><label className="newsletter-wide-field">뉴스레터 소개 문구<textarea value={record.intro} onChange={(event) => onChange({ intro: event.target.value })} /></label></section>
    <section className="newsletter-editor-section"><Section index="04" title="메일 작성 및 검토" action={<div className="newsletter-inline-actions"><button className="secondary-button" type="button" onClick={() => onChange({ body: `안녕하세요.\n\n${record.intro || "이번 뉴스레터의 주요 콘텐츠를 안내드립니다."}` })}>초안 생성</button><button className="secondary-button" type="button" onClick={onPreview}><Eye size={15} /> 최종 메일 미리보기</button></div>} /><div className="newsletter-form-grid"><label>발신자<input disabled={record.historical} value={record.sender} onChange={(event) => onChange({ sender: event.target.value })} /></label><label>메일 제목<input disabled={record.historical} value={record.subject} onChange={(event) => onChange({ subject: event.target.value })} /></label></div><label className="newsletter-wide-field">메일 본문<textarea disabled={record.historical} value={record.body} onChange={(event) => onChange({ body: event.target.value })} /></label></section>
    <section className="newsletter-editor-section"><Section index="05" title="발송 일정 및 승인" /><div className="newsletter-schedule-grid"><label>발송 예정일<DateField value={record.scheduledDate ?? ""} min="2026-11-27" onChange={(value) => onChange({ scheduledDate: value, status: "review" })} /></label><label>발송 예정 시간<TimeFields value={record.scheduledTime ?? "09:00"} onChange={(scheduledTime) => onChange({ scheduledTime, status: "review" })} /></label></div><div className="newsletter-action-row"><button className="primary-button" type="button" disabled={record.historical} onClick={() => onAction("send")}><Send size={15} /> 지금 발송</button><button className="primary-button" type="button" disabled={record.historical} onClick={() => onAction("schedule")}><CalendarCheck size={15} /> 예약 발송 승인</button></div></section>
  </div></section>;
}

function Section({ index, title, action }: { index: string; title: string; action?: ReactNode }) { return <div className="mail-section-heading newsletter-subheading"><div><span className="card-kicker">{index}</span><h3>{title}</h3></div>{action}</div>; }
function TimeFields({ value, onChange }: { value: string; onChange: (value: string) => void }) { const [rawHour, minute] = value.split(":").map(Number); const am = rawHour < 12; const hour = rawHour % 12 || 12; const set = (nextAm: boolean, nextHour: number, nextMinute: number) => onChange(`${String(nextAm ? nextHour % 12 : nextHour % 12 + 12).padStart(2, "0")}:${String(nextMinute).padStart(2, "0")}`); return <div className="newsletter-time-fields"><select value={am ? "AM" : "PM"} onChange={(event) => set(event.target.value === "AM", hour, minute)}><option value="AM">오전</option><option value="PM">오후</option></select><select value={hour} onChange={(event) => set(am, Number(event.target.value), minute)}>{Array.from({ length: 12 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}시</option>)}</select><select value={minute} onChange={(event) => set(am, hour, Number(event.target.value))}>{Array.from({ length: 12 }, (_, index) => <option key={index * 5} value={index * 5}>{String(index * 5).padStart(2, "0")}분</option>)}</select></div>; }
function AttachmentBox({ record, onChange, onRegister }: { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onRegister: () => void }) { const addFiles = (event: ChangeEvent<HTMLInputElement>) => { const files = [...(event.target.files ?? [])].filter((file) => !record.attachments.some((item) => item.name === file.name && item.size === file.size)).map((file) => ({ id: `file-${Date.now()}-${file.name}`, name: file.name, size: file.size, source: "직접 첨부" as const })); onChange({ attachments: [...record.attachments, ...files] }); event.currentTarget.value = ""; }; return <div className="newsletter-attachments"><div className="newsletter-attachment-heading"><strong><FileText size={15} /> 첨부파일 ({record.attachments.length})</strong><div className="newsletter-inline-actions"><button type="button" className="secondary-button" onClick={onRegister}>등록 자료 선택</button><label className="secondary-button">직접 파일 첨부<input hidden type="file" multiple onChange={addFiles} /></label></div></div><p className="newsletter-attachment-help">선택한 발행 콘텐츠를 등록 자료로 첨부하거나 PC에서 파일을 직접 첨부합니다.</p>{record.attachments.length ? <div className="newsletter-attachment-list">{record.attachments.map((file) => <div key={file.id}><FileText size={15} /><span title={file.name}><strong>{file.name}</strong><small>{file.size ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : "용량 미확인"} · {file.source}</small></span><button className="icon-button" onClick={() => onChange({ attachments: record.attachments.filter((item) => item.id !== file.id) })} type="button" aria-label="첨부 해제"><Trash2 size={14} /></button></div>)}</div> : <p>첨부된 파일이 없습니다.</p>}</div>; }

function DateField({ value, onChange, min }: { value: string; onChange: (value: string) => void; min?: string }) { const initial = value ? new Date(`${value}T00:00:00`) : new Date(); const [open, setOpen] = useState(false); const [month, setMonth] = useState(new Date(initial.getFullYear(), initial.getMonth(), 1)); const ref = useRef<HTMLDivElement>(null); useEffect(() => { if (!open) return; const close = (event: MouseEvent) => { if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false); }; const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } }; document.addEventListener("mousedown", close); document.addEventListener("keydown", escape); return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); }; }, [open]); const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate(); const offset = new Date(month.getFullYear(), month.getMonth(), 1).getDay(); const choose = (day: number) => { const next = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; if (!min || next >= min) { onChange(next); setOpen(false); } }; return <div className="newsletter-date-field" ref={ref}><button type="button" aria-haspopup="dialog" aria-expanded={open} onClick={() => { setMonth(value ? new Date(`${value}T00:00:00`) : month); setOpen((current) => !current); }}>{value || "날짜 선택"}</button>{open && <div className="newsletter-calendar" role="dialog" aria-label="날짜 선택"><div className="newsletter-calendar-head"><strong>{new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "long" }).format(month)}</strong><div className="newsletter-calendar-nav"><button type="button" aria-label="이전 달" onClick={() => setMonth((current) => new Date(current.getFullYear(), current.getMonth() - 1, 1))}><ChevronLeft size={14} /></button><button type="button" aria-label="다음 달" onClick={() => setMonth((current) => new Date(current.getFullYear(), current.getMonth() + 1, 1))}><ChevronRight size={14} /></button></div></div><div className="newsletter-calendar-grid"><span>일</span><span>월</span><span>화</span><span>수</span><span>목</span><span>금</span><span>토</span>{Array.from({ length: offset }, (_, index) => <span key={`blank-${index}`} />)}{Array.from({ length: days }, (_, index) => { const day = index + 1; const date = `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`; return <button key={date} type="button" disabled={!!min && date < min} className={date === value ? "selected" : ""} onClick={() => choose(day)}>{day}</button>; })}</div></div>}</div>; }

function AudienceModal({ audience, onChange, onClose }: { audience: NewsletterAudience; onChange: (audience: NewsletterAudience) => void; onClose: () => void }) { useModalClose({ onClose }); const [draft, setDraft] = useState(audience); const group = (label: string, values: string[], key: keyof NewsletterAudience) => { const selected = draft[key] as string[]; return <div className="newsletter-choice-group"><div className="newsletter-choice-title"><strong>{label} <small>{selected.length}개 선택</small></strong><div><button type="button" className="text-button" onClick={() => setDraft({ ...draft, mode: "conditions", [key]: selected.length === values.length ? [] : values })}>전체 선택</button><button type="button" className="text-button" onClick={() => setDraft({ ...draft, [key]: [] })}>초기화</button></div></div><div className="newsletter-chips">{values.map((value) => <button type="button" key={value} className={selected.includes(value) ? "active" : ""} onClick={() => setDraft({ ...draft, mode: "conditions", [key]: selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value] })}>{value}</button>)}</div></div>; }; return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal newsletter-audience-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><p className="eyebrow">NEWSLETTER AUDIENCE</p><h2>수신 대상 설정</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><div className="newsletter-audience-body">{group("직무 및 직책", newsletterRoles, "roles")}{group("산업군", newsletterIndustries, "industries")}{group("회사 규모", newsletterCompanySizes, "companySizes")}{group("고객 관심 주제", newsletterInterests, "interests")}</div><div className="modal-footer"><button className="text-button" type="button" onClick={() => setDraft(emptyAudience())}><RotateCcw size={14} /> 전체 초기화</button><div><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" onClick={() => { onChange(draft); onClose(); }}>적용</button></div></div></div></div>, document.body); }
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
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal newsletter-content-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><p className="eyebrow">CONTENT PICKER</p><h2>콘텐츠 직접 선택 및 편집</h2><strong className="newsletter-modal-context-title">{title || "제목 미확정"}</strong><span className="newsletter-modal-keywords">{keywords.length ? keywords.join(" · ") : "핵심 키워드 미확정"}</span></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><div className="modal-toolbar newsletter-content-toolbar"><span className="newsletter-muted">제목과 키워드에 관련된 콘텐츠만 표시합니다.</span><select value={type} onChange={(event) => setType(event.target.value)} aria-label="콘텐츠 유형"><option value="all">전체 유형</option><option value="blog">블로그</option><option value="linkedin">링크드인</option><option value="event" disabled={!eventCount}>예정 행사 ({eventCount})</option></select></div><div className="newsletter-content-picker"><div className="newsletter-content-picker-list"><div className="newsletter-picker-heading"><strong>관련 콘텐츠 후보</strong><span>{visible.length}개</span></div>{visible.map((item) => <label className={`newsletter-picker-item ${selected.includes(item.id) ? "selected" : ""}`} key={item.id}><input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggle(item.id)} /><span><strong>{item.title}</strong><small>{item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠")} · {item.topic} · {item.date}</small><small className="newsletter-content-description">콘텐츠 본문을 확인할 수 없습니다.</small>{item.url && <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크 확인</a>}</span></label>)}{!visible.length && <p className="newsletter-empty-inline">관련 콘텐츠가 없습니다.</p>}</div><aside className="newsletter-content-picker-selected"><div className="newsletter-picker-heading"><strong>최종 선택 콘텐츠</strong><span>{selected.length} / 3개</span></div>{selected.map((id, index) => { const item = candidateById.get(id); return item ? <div className={`newsletter-picker-selected-item ${dragOverId === id ? "is-drag-over" : ""}`} key={id} data-modal-sortable-id={id} data-drag-exclude={item.type === "event" ? "true" : undefined}><button className="newsletter-drag-handle" type="button" disabled={item.type === "event"} onPointerDown={(event) => item.type !== "event" && startDrag(id, event)} onPointerMove={moveDrag} onPointerUp={endDrag} aria-label={`${item.title} 순서 변경`}><GripVertical size={16} /></button><span><b>{index + 1}</b><strong>{item.title}</strong><small>{item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠")}{item.url && <> · <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크</a></>}</small></span><button className="icon-button" type="button" onClick={() => toggle(id)} aria-label="선택 해제"><Trash2 size={13} /></button></div> : null; })}{!selected.length && <p className="newsletter-empty-inline">선택한 콘텐츠가 없습니다.</p>}</aside></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={selected.length < 2 || selected.length > 3 || !selected.some((id) => candidateById.get(id)?.type === "publication")} onClick={() => onApply(selected)}>선택 완료</button></div></div></div>, document.body);
}
function LinkModal({ record, onChange, onClose }: { record: NewsletterRecord; onChange: (patch: Partial<NewsletterRecord>) => void; onClose: () => void }) { useModalClose({ onClose }); const [title, setTitle] = useState(""); const [url, setUrl] = useState(""); const [kind, setKind] = useState("기타"); const [intro, setIntro] = useState(""); const submit = () => { if (!title.trim() || !isValidUrl(url)) return; onChange({ customLinks: [...record.customLinks, { id: `link-${Date.now()}`, title: title.trim(), url, kind, intro }] }); onClose(); }; return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal newsletter-link-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><p className="eyebrow">CUSTOM LINK</p><h2>추가 링크 등록</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><label>콘텐츠 제목<input value={title} onChange={(event) => setTitle(event.target.value)} /></label><label>URL<input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" /></label><label>콘텐츠 종류<select value={kind} onChange={(event) => setKind(event.target.value)}>{["블로그", "LinkedIn", "YouTube", "랜딩페이지", "행사 안내", "기타"].map((item) => <option key={item}>{item}</option>)}</select></label><label>소개 문구<textarea value={intro} onChange={(event) => setIntro(event.target.value)} /></label><div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!title.trim() || !isValidUrl(url)} onClick={submit}><Plus size={15} /> 링크 추가</button></div></div></div>, document.body); }

function Preview({ record, onClose }: { record: NewsletterRecord; onClose: () => void }) { useModalClose({ onClose }); const contents = record.publicationIds.map((id) => publicationCatalog.find((item) => item.id === id)).filter(Boolean) as Publication[]; return createPortal(<div className="modal-backdrop" role="presentation"><div className="newsletter-preview-modal" role="dialog" aria-modal="true"><div className="modal-header"><div><p className="eyebrow">FINAL MAIL PREVIEW</p><h2>최종 메일 미리보기</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><article className="newsletter-preview-paper"><div className="newsletter-preview-meta"><p><b>발신자</b> {record.sender || "미입력"}</p><p><b>발송 대상</b> {recipientCount(record.audience) ?? "추정 불가"}명</p><p><b>메일 제목</b> {record.subject || "미작성"}</p></div><p className="newsletter-preview-label">이음러닝 뉴스레터</p><h1>{record.title || "뉴스레터 제목 미작성"}</h1><p>{record.intro || "소개 문구가 없습니다."}</p><div className="newsletter-preview-body">{record.body || "메일 본문이 없습니다."}</div>{contents.map((item) => <div className="newsletter-preview-item" key={item.id}><span>{item.topic}</span><h3>{item.title}</h3><a href={item.link} target="_blank" rel="noreferrer">콘텐츠 원문 보기 <ExternalLink size={13} /></a></div>)}{record.customLinks.map((item) => <div className="newsletter-preview-item" key={item.id}><span>{item.kind}</span><h3>{item.title}</h3><p>{item.intro}</p><a href={item.url} target="_blank" rel="noreferrer">링크 열기 <ExternalLink size={13} /></a></div>)}{record.attachments.length > 0 && <div className="newsletter-preview-attachments"><b>추가 첨부파일</b>{record.attachments.map((file) => <span key={file.id}>{file.name} · {file.source}</span>)}</div>}<footer>{record.sender || "이음러닝 마케팅본부장 한서윤"} 드림</footer></article><div className="modal-footer"><button className="secondary-button" onClick={onClose} type="button">닫기</button></div></div></div>, document.body); }

function Confirm({ kind, count, onClose, onConfirm }: { kind: "send" | "schedule"; count: number; onClose: () => void; onConfirm: () => void }) { useModalClose({ onClose }); return createPortal(<div className="modal-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true"><h2>{kind === "send" ? "뉴스레터 즉시 발송" : "뉴스레터 예약 발송 승인"}</h2><p>{count}명에게 {kind === "send" ? "뉴스레터를 지금 모의 발송" : "예약 발송 승인"}하시겠습니까?</p><p className="newsletter-warning">실제 외부 이메일은 발송되지 않습니다.</p><div className="send-confirm-actions"><button className="secondary-button" onClick={onClose} type="button">취소</button><button className="primary-button" onClick={onConfirm} type="button">{kind === "send" ? <><Send size={15} /> 지금 발송</> : <><CalendarCheck size={15} /> 예약 발송 승인</>}</button></div></div></div>, document.body); }

export { AudienceModal, Confirm, ContentModal, DateField, Editor, LinkModal, Preview, TimeFields };
