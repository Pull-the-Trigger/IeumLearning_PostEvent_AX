"use client";

/** 문의 처리 세 화면(문의 답변 · 부서별 요청함 · 부서 회신 모아보기) 공통 부품 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { CalendarDays, ChevronDown, FileText, Paperclip, RotateCcw, Search, X } from "lucide-react";
import { DatePicker } from "@/components/mail-common";
import { evidenceRows, isImportant, isPeriodSet, md, recentPeriod, type Attachment, type CaseSubject, type InquiryDeadline, type Period } from "@/lib/inquiry-data";

export const SEARCH_PLACEHOLDER = "고객, 회사, 내용 검색";

/** 검색: 고객(이름·직함·이메일), 회사, 내용 */
export function matchesQuery(query: string, ...fields: (string | undefined)[]) {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return fields.some((field) => field?.toLowerCase().includes(q));
}

// ---- 필터 줄: 상태 칩 → (extra) → 검색창 → 기간 → 기한 지남만 보기 → ↺(맨 오른쪽) ----

export type ChipOption<K extends string> = { key: K; label: string; count: number };

/** onOverdueOnly 를 안 넘기면 "기한 지남만 보기"를 그리지 않음 (문의 답변은 기한 드롭다운으로 대신함) */
export function InquiryFilterBar<K extends string>({ chips, active, onChip, extra, query, onQuery, period, onPeriod, periodBasis, today, overdueOnly = false, onOverdueOnly, overdueCount = 0, onReset, canReset }: {
  chips: ChipOption<K>[]; active: K; onChip: (key: K) => void;
  extra?: React.ReactNode;
  query: string; onQuery: (value: string) => void;
  /** 기간 필터. periodBasis = 팝오버 맨 위 "접수일 기준" 등 */
  period: Period; onPeriod: (value: Period) => void; periodBasis: string;
  /** 기간 빠른 선택(최근 7일·30일)의 기준일. 없으면 예시 데이터 기준일 */
  today?: string;
  overdueOnly?: boolean; onOverdueOnly?: (value: boolean) => void; overdueCount?: number;
  /** ↺: 그 화면의 필터 전부 처음으로. canReset=false 면 흐리게 */
  onReset: () => void; canReset: boolean;
}) {
  return <div className="inquiry-filter-bar">
    <div className="inquiry-chips" role="group" aria-label="상태">
      {chips.map((chip) => <button key={chip.key} type="button" className={active === chip.key ? "active" : ""} aria-pressed={active === chip.key} onClick={() => onChip(chip.key)}>{chip.label} <span>{chip.count}</span></button>)}
    </div>
    <div className="inquiry-filter-row">
      {extra}
      <label className="search-input inquiry-search"><Search size={16} aria-hidden="true" /><input value={query} onChange={(event) => onQuery(event.target.value)} placeholder={SEARCH_PLACEHOLDER} aria-label={SEARCH_PLACEHOLDER} /></label>
      <PeriodFilter value={period} onChange={onPeriod} basis={periodBasis} today={today} />
      {onOverdueOnly && <label className="inquiry-overdue-check"><input type="checkbox" checked={overdueOnly} onChange={(event) => onOverdueOnly(event.target.checked)} /> 기한 지남만 보기 <b className={overdueCount ? "" : "is-zero"}>{overdueCount}</b></label>}
      <button type="button" className="inquiry-reset" onClick={onReset} disabled={!canReset} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button>
    </div>
  </div>;
}

/** 바깥 클릭·Esc 로 닫기. 안의 날짜 선택기가 Esc 를 먼저 쓰면(preventDefault) 닫지 않음 */
function useDismiss(open: boolean, close: () => void, ref: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) close(); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !event.isComposing && !event.defaultPrevented) { event.preventDefault(); close(); } };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open, close, ref]);
}

/** 팝오버가 보일 수 있는 영역: 본문 스크롤 영역(.main-content, 헤더·사이드바 제외)과 창이 겹치는 곳 */
function visibleBounds(from: HTMLElement) {
  const area = from.closest(".main-content")?.getBoundingClientRect();
  return { left: Math.max(area?.left ?? 0, 0), top: Math.max(area?.top ?? 0, 0), right: Math.min(area?.right ?? window.innerWidth, window.innerWidth), bottom: Math.min(area?.bottom ?? window.innerHeight, window.innerHeight) };
}
const EDGE = 8;

/**
 * 기간 팝오버 위치 맞추기. 기본은 버튼 오른쪽 끝 기준(right: 0)으로 왼쪽으로 펼침(CSS).
 * 왼쪽이 잘리면 안쪽으로 밀고, 아래 공간이 모자라고 위가 더 넓으면 버튼 위로 펼침.
 * 안의 날짜 선택기 달력(.date-picker-popover)도 열릴 때마다 같은 방식으로 맞춤.
 * React 가 style 을 쓰지 않는 요소라 style 을 직접 고친다.
 */
function usePopoverFit(open: boolean, menuRef: React.RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const menu = menuRef.current;
    if (!open || !menu) return;
    const fitMenu = () => {
      Object.assign(menu.style, { left: "", right: "", top: "", bottom: "" });
      const anchor = menu.parentElement!.getBoundingClientRect();
      const rect = menu.getBoundingClientRect();
      const b = visibleBounds(menu);
      if (rect.left < b.left + EDGE) { menu.style.right = "auto"; menu.style.left = `${b.left + EDGE - anchor.left}px`; }
      else if (rect.right > b.right - EDGE) { menu.style.right = `${rect.right - (b.right - EDGE) + (anchor.right - rect.right)}px`; }
      const below = b.bottom - anchor.bottom, above = anchor.top - b.top;
      if (rect.height + EDGE > below && above > below) { menu.style.top = "auto"; menu.style.bottom = "calc(100% + 4px)"; }
    };
    const fitCalendar = () => {
      const pop = menu.querySelector<HTMLElement>(".date-picker-popover");
      if (!pop) return;
      Object.assign(pop.style, { transform: "", top: "", bottom: "" });
      const rect = pop.getBoundingClientRect();
      const b = visibleBounds(menu);
      let dx = 0;
      if (rect.right > b.right - EDGE) dx = b.right - EDGE - rect.right;
      if (rect.left + dx < b.left + EDGE) dx = b.left + EDGE - rect.left;
      if (dx) pop.style.transform = `translateX(${dx}px)`;
      const trigger = pop.parentElement!.getBoundingClientRect();
      const below = b.bottom - trigger.bottom, above = trigger.top - b.top;
      if (rect.bottom > b.bottom - EDGE && above > below) { pop.style.top = "auto"; pop.style.bottom = "calc(100% + 8px)"; }
    };
    const fit = () => { fitMenu(); fitCalendar(); };
    fit();
    // 달력을 열고 닫거나 달을 넘길 때
    const observer = new MutationObserver(fitCalendar);
    observer.observe(menu, { childList: true, subtree: true });
    window.addEventListener("resize", fit);
    return () => { observer.disconnect(); window.removeEventListener("resize", fit); };
  }, [open, menuRef]);
}

function periodText(period: Period) { return `${period.from ? md(period.from) : ""} ~ ${period.to ? md(period.to) : ""}`.trim(); }

/** [기간] 버튼 + 팝오버: 최근 7일·30일 / 시작일 ~ 종료일(하나만 골라도 됨) / [적용]. 기간 풀기는 필터 줄 ↺ */
export function PeriodFilter({ value, onChange, basis, today }: { value: Period; onChange: (value: Period) => void; basis: string; today?: string }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Period>(value);
  const ref = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);
  usePopoverFit(open, menuRef);
  const active = isPeriodSet(value);
  const invalid = Boolean(draft.from && draft.to && draft.from > draft.to);
  const quick = [{ label: "최근 7일", period: recentPeriod(7, today) }, { label: "최근 30일", period: recentPeriod(30, today) }];
  return <div className="inquiry-dropdown inquiry-period" ref={ref}>
    <button type="button" className={`inquiry-dropdown-trigger ${active ? "has-value" : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={() => { if (!open) setDraft(value); setOpen((current) => !current); }}>
      <CalendarDays size={14} aria-hidden="true" />{active ? `기간 · ${periodText(value)}` : "기간"}<ChevronDown size={14} aria-hidden="true" />
    </button>
    {open && <div ref={menuRef} className="inquiry-dropdown-menu inquiry-period-menu" role="dialog" aria-label="기간">
      <small className="inquiry-period-basis">{basis}</small>
      <div className="inquiry-chips" role="group" aria-label="빠른 선택">{quick.map((item) => {
        const on = draft.from === item.period.from && draft.to === item.period.to;
        return <button key={item.label} type="button" className={on ? "active" : ""} aria-pressed={on} onClick={() => setDraft(item.period)}>{item.label}</button>;
      })}</div>
      <div className="inquiry-period-range">
        <DatePicker value={draft.from} onChange={(from) => setDraft((current) => ({ ...current, from }))} ariaLabel="시작일" />
        <span aria-hidden="true">~</span>
        <DatePicker value={draft.to} onChange={(to) => setDraft((current) => ({ ...current, to }))} ariaLabel="종료일" />
      </div>
      {invalid && <p className="inquiry-period-error">시작일이 종료일보다 늦어요.</p>}
      <div className="inquiry-period-actions">
        <button type="button" className="primary-button" disabled={invalid} onClick={() => { onChange(draft); setOpen(false); }}>적용</button>
      </div>
    </div>}
  </div>;
}

/** 체크박스 목록 드롭다운. 누르면 바로 적용 */
export function CheckDropdown<T extends string>({ label, options, selected, onChange }: { label: string; options: readonly T[]; selected: T[]; onChange: (next: T[]) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !event.isComposing) { event.preventDefault(); setOpen(false); } };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey, true); };
  }, [open]);
  const toggle = (option: T) => onChange(selected.includes(option) ? selected.filter((item) => item !== option) : [...selected, option]);
  return <div className="inquiry-dropdown" ref={ref}>
    <button type="button" className={`inquiry-dropdown-trigger ${selected.length ? "has-value" : ""}`} aria-haspopup="true" aria-expanded={open} onClick={() => setOpen((value) => !value)}>{label}{selected.length > 0 && <span>{selected.length}</span>}<ChevronDown size={14} aria-hidden="true" /></button>
    {open && <div className="inquiry-dropdown-menu" role="group" aria-label={label}>
      {options.map((option) => <label key={option}><input type="checkbox" checked={selected.includes(option)} onChange={() => toggle(option)} /> {option}</label>)}
    </div>}
  </div>;
}

// ---- 숫자 박스: 흰 박스 4개 ----

export type CountBoxItem = { label: string; count: number; unit?: string; tone?: "default" | "warning" | "pending" | "complete" | "danger" | "muted"; newDot?: boolean; active?: boolean; onClick?: () => void };
/** onClick 이 있는 칸은 버튼(필터), active 는 선택 표시 */
export function CountBoxes({ items }: { items: CountBoxItem[] }) {
  return <div className="inquiry-count-boxes">{items.map((item) => {
    const className = `inquiry-count-box tone-${item.tone ?? "default"} ${item.count === 0 ? "is-zero" : ""} ${item.active ? "active" : ""}`;
    const content = <><span>{item.newDot && <NewDot />}{item.label}</span><strong>{item.count}<small>{item.unit ?? "건"}</small></strong></>;
    return item.onClick
      ? <button key={item.label} type="button" className={className} aria-pressed={item.active} onClick={item.onClick}>{content}</button>
      : <div key={item.label} className={className}>{content}</div>;
  })}</div>;
}

// ---- 작은 표시 ----

/** 기한 뱃지 (테두리). 문의: 답변 늦음 / 기한 지남, 요청: 기한 지남 */
export function DeadlineBadge({ kind }: { kind: InquiryDeadline }) {
  if (!kind) return null;
  return <span className={`status-text status-outline ${kind === "overdue" ? "status-danger" : "status-warning"}`}>{kind === "overdue" ? "기한 지남" : "답변 늦음"}</span>;
}

/** 안 열어본 요청 표시 (빨간 N 동그라미) */
export function NewDot() { return <span className="inquiry-new-dot" aria-label="새 요청" title="새 요청">N</span>; }

/** 대표·임원 직함이면 ★ */
export function StarName({ name, title }: { name: string; title?: string }) {
  return <>{isImportant(title) && <span className="inquiry-star" title="대표·임원" aria-label="대표·임원">★</span>}{name}</>;
}

/** 고객 근거 표 (라벨/값) */
export function CustomerEvidence({ subject, compact }: { subject: CaseSubject; compact?: boolean }) {
  return <dl className={`inquiry-evidence ${compact ? "is-compact" : ""}`}>{evidenceRows(subject).map((row) => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl>;
}

// ---- 첨부파일 (예시 단계: 실제 업로드 없이 고른 파일의 이름·크기만 상태에 둠) ----
// 파일 고르기 방식: 숨긴 file input + 같은 이름·크기 중복 제외

function fileSize(size?: number) {
  if (!size) return "";
  return size >= 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(size / 1024))} KB`;
}

/** 파일 이름 칩. onRemove 가 있으면 × 로 빼기 */
export function AttachmentChips({ files, onRemove }: { files: Attachment[]; onRemove?: (id: string) => void }) {
  if (!files.length) return null;
  return <ul className="inquiry-attach-chips">{files.map((file) => <li key={file.id} title={file.name}>
    <FileText size={14} aria-hidden="true" /><span>{file.name}</span>{file.size ? <small>{fileSize(file.size)}</small> : null}
    {onRemove && <button type="button" className="icon-button" onClick={() => onRemove(file.id)} aria-label={`${file.name} 빼기`}><X size={13} /></button>}
  </li>)}</ul>;
}

/** "첨부파일" 줄: [파일 첨부] + 칩 */
export function AttachmentPicker({ files, onChange }: { files: Attachment[]; onChange: (files: Attachment[]) => void }) {
  const add = (event: React.ChangeEvent<HTMLInputElement>) => {
    const picked = [...(event.target.files ?? [])]
      .filter((file) => !files.some((item) => item.name === file.name && item.size === file.size))
      .map((file, index) => ({ id: `file-${Date.now()}-${index}-${file.name}`, name: file.name, size: file.size }));
    onChange([...files, ...picked]);
    event.currentTarget.value = "";
  };
  return <div className="inquiry-attach-row">
    <span className="inquiry-attach-label">첨부파일</span>
    <label className="secondary-button"><Paperclip size={14} aria-hidden="true" /> 파일 첨부<input hidden type="file" multiple onChange={add} /></label>
    <AttachmentChips files={files} onRemove={(id) => onChange(files.filter((file) => file.id !== id))} />
  </div>;
}
