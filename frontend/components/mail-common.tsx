"use client";

/** 메일 화면 공통 부품 (감사 메일·맞춤 메일). 감사 메일 화면(thank-you-mail-page.tsx)에서 옮김 — 모양·동작은 그대로 둔다. */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CalendarCheck, CalendarDays, ChevronLeft, ChevronRight, Search, Send, UserPlus, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import type { StatusTone } from "@/lib/dashboard-data";
import type { RecipientFilter } from "@/lib/thank-you-mail-data";
import { useModalClose } from "@/lib/use-modal-close";

export type Load<T> = { status: "loading" } | { status: "error" } | { status: "ready"; data: T };
export type Schedule = { date: string; time: string };
/** 행사 단위 메일 상태 (감사 메일 /thanks · 맞춤 메일 /personal-mail 공통 값) */
export type MailStatus = "draft" | "review" | "scheduled" | "sent";
/** 화면 단계: 행사 전(phase before)은 API 상태와 따로 표시 */
export type MailStage = "before" | MailStatus;
export type StageFilter = "all" | MailStatus;

export const STAGE_LABEL: Record<MailStage, string> = { before: "행사 전", draft: "작성 대기", review: "검토 대기", scheduled: "발송 예정", sent: "발송 완료" };
export const STAGE_TONE: Record<MailStage, StatusTone> = { before: "muted", draft: "warning", review: "pending", scheduled: "pending", sent: "complete" };
/** 단계·기한 판정 (감사 메일·맞춤 메일·데이터 관리 행사 표 공통). 값은 모두 API 가 계산해 준 것 */
type MailJudge = { phase: "before" | "after"; status: MailStatus; sendByPassed?: boolean | null; targetPassed?: boolean | null };
export function stageOf(row: Pick<MailJudge, "phase" | "status">): MailStage { return row.phase === "before" ? "before" : row.status; }
/** 기한 지남: 끝난 행사이고 다 보내지 않았는데 발송 기한(sendBy)이 지남 */
export function isOverdue(row: MailJudge) { return row.phase === "after" && row.status !== "sent" && !!row.sendByPassed; }
/** 발송 늦음(맞춤 메일): 기한 전이지만 목표일(행사 다음 날부터 영업일 3일)이 지남 — 주의만 */
export function isPastTarget(row: MailJudge) { return row.phase === "after" && row.status !== "sent" && !row.sendByPassed && !!row.targetPassed; }
export const FILTERS: StageFilter[] = ["all", "draft", "review", "scheduled", "sent"];

export function errorMessage(error: unknown) { return error instanceof Error ? error.message : String(error); }
export function shortTime(value?: string) { return value ? value.slice(0, 16) : ""; }
/** 'YYYY-MM-DD…' → '09.10' */
export function md(value?: string) { return value ? `${value.slice(5, 7)}.${value.slice(8, 10)}` : "—"; }
/** 'YYYY-MM-DD HH:MM…' → '09.10 12:00' (시간이 없으면 날짜만) */
export function mdTime(value?: string) { if (!value) return "—"; const time = value.slice(11, 16); return time ? `${md(value)} ${time}` : md(value); }
/** 'YYYY-MM-DD…' → '9월 10일' (+ 시간) */
export function koDate(value: string) { const [, month, day] = value.slice(0, 10).split("-").map(Number); return `${month}월 ${day}일`; }
export function koDateTime(value: string) { const time = value.slice(11, 16); return time ? `${koDate(value)} ${time}` : koDate(value); }
export function daysBetween(from: string, to: string) { const utc = (v: string) => { const [y, m, d] = v.slice(0, 10).split("-").map(Number); return Date.UTC(y, m - 1, d); }; return Math.round((utc(to) - utc(from)) / 86400000); }

/** 행사 목록 한 줄 (화면마다 단계·기한 지남·설명 줄을 계산해서 넘김) */
export type EventRow = { eventId: string; eventName: string; stage: MailStage; overdue: boolean; meta: string };

/** 행사 목록 (단계 칩 + 상태 배지 + 기한 지남). variant aside = 감사 메일 왼쪽 고정 목록, dropdown = 맞춤 메일 행사 이름 아래로 펼치는 목록 */
export function EventList({ rows, selectedId, filter, onFilter, onSelect, variant = "aside" }: { rows: EventRow[]; selectedId: string; filter: StageFilter; onFilter: (filter: StageFilter) => void; onSelect: (eventId: string) => void; variant?: "aside" | "dropdown" }) {
  // 행사 전은 단계 숫자에 세지 않고 전체에만 포함
  const count = (item: StageFilter) => item === "all" ? rows.length : rows.filter((row) => row.stage === item).length;
  const visible = filter === "all" ? rows : rows.filter((row) => row.stage === filter);
  const body = <>
    <div className="thank-you-chips" role="group" aria-label="단계별로 보기">{FILTERS.map((item) => <button key={item} type="button" className={filter === item ? "active" : ""} aria-pressed={filter === item} onClick={() => onFilter(item)}>{item === "all" ? "전체" : STAGE_LABEL[item]} <span>{count(item)}</span></button>)}</div>
    {visible.length === 0 ? <EmptyState message="이 단계의 행사가 없습니다." /> : <ul className="thank-you-event-list">{visible.map((row) => {
      const stage = row.stage;
      const selected = row.eventId === selectedId;
      return <li key={row.eventId}><button type="button" className={selected ? "selected" : ""} aria-current={selected ? "true" : undefined} onClick={() => onSelect(row.eventId)}>
        <span className="thank-you-event-text"><strong>{row.eventName}</strong><small>{row.meta}</small></span>
        <span className="thank-you-event-badges"><StatusText tone={STAGE_TONE[stage]}>{STAGE_LABEL[stage]}</StatusText>{row.overdue && <StatusText tone="danger">기한 지남</StatusText>}</span>
      </button></li>;
    })}</ul>}
  </>;
  if (variant === "dropdown") return <div className="mail-card thank-you-events mail-event-dropdown" role="region" aria-label="행사 목록">{body}</div>;
  return <aside className="mail-card thank-you-events" aria-label="행사">
    <div className="card-heading"><div><h2>행사</h2></div></div>
    {body}
  </aside>;
}

export function LoadError({ onRetry }: { onRetry: () => void }) {
  return <div className="thank-you-load-error" role="alert"><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button type="button" className="secondary-button" onClick={onRetry}>다시 시도하기</button></div>;
}

export type NoticeTone = "complete" | "warning" | "danger";
export function NoticeBanner({ notice }: { notice: { tone: NoticeTone; lines: string[] } }) {
  return <div className={`info-banner ${notice.tone === "warning" ? "" : "muted-banner"}`}><StatusText tone={notice.tone}>{notice.tone === "danger" ? "오류" : notice.tone === "warning" ? "확인 필요" : "완료"}</StatusText><span>{notice.lines.map((line, index) => <span key={`${index}-${line}`}>{index > 0 && <br />}{line}</span>)}</span></div>;
}

/** sub: 숫자 아래 작은 글씨 (선택) */
export function Metric({ label, value, sub, accent, flash }: { label: string; value: string; sub?: string; accent?: boolean; flash?: boolean }) { return <div className={`metric ${accent ? "metric-accent" : ""} ${flash ? "metric-flash" : ""}`}><span>{label}</span><strong>{value}</strong>{sub && <small>{sub}</small>}</div>; }

/** 대상 편집 [적용] 뒤 값이 바뀐 Metric 상자만 잠깐 테두리 강조 (완료 안내 대신). flash(전, 후) → 바뀐 키만 ms 동안 flashing(key)=true.
 *  움직임 줄이기(prefers-reduced-motion)면 CSS 에서 강조를 끔 */
export function useMetricFlash(ms = 1600) {
  const [keys, setKeys] = useState<Set<string>>(() => new Set());
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  function flash(before: Record<string, number>, after: Record<string, number>) {
    const changed = new Set(Object.keys(after).filter((key) => before[key] !== after[key]));
    if (!changed.size) return;
    window.clearTimeout(timer.current);
    setKeys(changed);
    timer.current = window.setTimeout(() => setKeys(new Set()), ms);
  }
  return { flashing: (key: string) => keys.has(key), flash };
}

function parseLocalDate(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  return year && month && day ? new Date(year, month - 1, day) : new Date();
}

function formatDateValue(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

/** 날짜 선택. 다른 화면도 쓰므로 기본 모양(× 지우기, ▣ 표시)은 그대로 두고, 감사 메일 승인 바만 clearable={false}·calendarIcon 을 씀 */
/** max(YYYY-MM-DD)를 넘기면 그 뒤 날짜는 고를 수 없음 (안 넘기면 제한 없음) */
/** min·max: 고를 수 있는 날짜 범위 (YYYY-MM-DD, 밖은 비활성). placeholder: 값이 없을 때 흐린 글씨 */
export function DatePicker({ value, onChange, clearable = true, calendarIcon = false, ariaLabel, max, min, placeholder }: { value: string; onChange: (value: string) => void; clearable?: boolean; calendarIcon?: boolean; ariaLabel?: string; max?: string; min?: string; placeholder?: string }) {
  const [open, setOpen] = useState(false);
  // 값이 없으면 max(없으면 min)가 있는 달부터 보여 줌 (둘 다 없으면 지금 달)
  const [viewDate, setViewDate] = useState(() => parseLocalDate(value || max || min || ""));
  const selectedDate = parseLocalDate(value);
  const firstDay = new Date(viewDate.getFullYear(), viewDate.getMonth(), 1).getDay();
  const daysInMonth = new Date(viewDate.getFullYear(), viewDate.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: firstDay + daysInMonth }, (_, index) => index < firstDay ? null : index - firstDay + 1);
  const selectDate = (day: number) => {
    onChange(formatDateValue(new Date(viewDate.getFullYear(), viewDate.getMonth(), day)));
    setOpen(false);
  };
  const outOfRange = (date: string) => (!!max && date > max) || (!!min && date < min);
  const triggerRef = useRef<HTMLButtonElement>(null);
  // 펼친 달력은 Esc 로 닫는다. 창(모달) 안이면 창은 그대로 두도록 preventDefault (DESIGN_RULES 6-5)
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.defaultPrevented) return;
      event.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [open]);

  return <div className="date-picker"><button ref={triggerRef} className="date-picker-trigger" type="button" onClick={() => { setViewDate(parseLocalDate(value || max || min || "")); setOpen((current) => !current); }} aria-haspopup="dialog" aria-expanded={open} aria-label={ariaLabel ? `${ariaLabel}: ${value || "선택 안 함"}` : undefined}><span className={value ? undefined : "date-picker-placeholder"}>{value || placeholder}</span><span aria-hidden="true">{calendarIcon ? <CalendarDays size={16} /> : "▣"}</span></button>{clearable && value && <button className="date-picker-clear" type="button" onClick={(event) => { event.stopPropagation(); onChange(""); setOpen(false); }} aria-label="날짜 초기화">×</button>}{open && <div className="date-picker-popover" role="dialog" aria-label="발송 예정일 선택"><div className="calendar-header"><button className="icon-button" type="button" onClick={() => setViewDate(new Date(viewDate.getFullYear(), viewDate.getMonth() - 1, 1))} aria-label="이전 달"><ChevronLeft size={15} /></button><strong>{viewDate.getFullYear()}년 {viewDate.getMonth() + 1}월</strong><button className="icon-button" type="button" onClick={() => setViewDate(new Date(viewDate.getFullYear(), viewDate.getMonth() + 1, 1))} aria-label="다음 달"><ChevronRight size={15} /></button></div><div className="calendar-weekdays">{["일", "월", "화", "수", "목", "금", "토"].map((day) => <span key={day}>{day}</span>)}</div><div className="calendar-grid">{cells.map((day, index) => day ? <button className={value && selectedDate.getFullYear() === viewDate.getFullYear() && selectedDate.getMonth() === viewDate.getMonth() && selectedDate.getDate() === day ? "selected" : ""} key={day} type="button" disabled={outOfRange(formatDateValue(new Date(viewDate.getFullYear(), viewDate.getMonth(), day)))} onClick={() => selectDate(day)}>{day}</button> : <span key={`empty-${index}`} />)}</div></div>}</div>;
}

const TIME_FIRST = 6 * 60, TIME_LAST = 22 * 60, TIME_STEP = 30;   // 발송 시간 목록: 오전 6:00 ~ 오후 10:00, 30분 단위
function hhmm(minutes: number) { return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`; }
function timeLabel(value: string) { const [h, m] = value.split(":").map(Number); return `${h < 12 ? "오전" : "오후"} ${h % 12 || 12}:${String(m).padStart(2, "0")}`; }

/** 발송 시간 한 목록. 저장된 예약 시각이 범위 밖이거나 30분 단위가 아니면 그 값만 목록에 더함 */
export function TimeSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const options: string[] = [];
  for (let minutes = TIME_FIRST; minutes <= TIME_LAST; minutes += TIME_STEP) options.push(hhmm(minutes));
  if (value && !options.includes(value)) { options.push(value); options.sort(); }
  return <div className="select-wrap time-select"><select value={value} onChange={(event) => onChange(event.target.value)} aria-label="발송 시간">{options.map((option) => <option key={option} value={option}>{timeLabel(option)}</option>)}</select></div>;
}

/** 발송 확인창. mailName = "감사 메일" 등, unit = 명/통. lead 가 있으면 첫 문장을 바꾸고, notes 는 지금 발송 경고 아래에 더 붙임 */
export function SendConfirmationDialog({ type, mailName, count, unit = "명", lead, notes, schedule, busy, onClose, onConfirm }: { type: "immediate" | "scheduled"; mailName: string; count: number; unit?: string; lead?: React.ReactNode; notes?: React.ReactNode; schedule: Schedule; busy: boolean; onClose: () => void; onConfirm: () => void }) { useModalClose({ onClose, busy });
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);
  if (typeof document === "undefined") return null;
  const immediate = type === "immediate";
  return createPortal(<div className="modal-backdrop confirmation-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="send-confirm-title"><div className="send-confirm-head"><span className="send-confirm-icon" aria-hidden="true">{immediate ? <Send size={20} /> : <CalendarCheck size={20} />}</span><h2 id="send-confirm-title">{immediate ? `${mailName} 지금 발송` : `${mailName} 예약 발송`}</h2></div>{immediate ? <>{lead ?? <p>최종 발송 대상 <strong>{count}{unit}</strong>에게 {mailName}을 지금 발송하시겠습니까?</p>}<p className="send-confirm-warning">발송이 완료되면 취소할 수 없습니다. (실제 메일은 보내지 않고 발송 상태만 기록합니다.)</p>{notes}</> : <>{lead ?? <p>다음 일정으로 {mailName}을 예약 발송할까요?</p>}<dl className="send-confirm-facts"><dt>발송 대상</dt><dd>{count}{unit}</dd><dt>발송 예정일</dt><dd>{schedule.date}</dd><dt>발송 예정 시간</dt><dd>{schedule.time} (Asia/Seoul)</dd></dl><p className="send-confirm-note">예약 발송은 발송 예정 시각 전까지 변경하거나 취소할 수 있습니다.</p></>}<div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose} disabled={busy}>취소</button><button className="primary-button" type="button" onClick={onConfirm} disabled={busy}>{busy ? "처리 중..." : immediate ? <><Send size={15} /> 지금 발송</> : <><CalendarCheck size={15} /> 예약 발송</>}</button></div></div></div>, document.body);
}

/** 간단한 확인창 (예: 예약 취소). Esc·[취소]로 닫힘, 처리 중엔 안 닫힘 */
export function ConfirmDialog({ title, children, confirmLabel, cancelLabel = "취소", busy, onClose, onConfirm }: { title: string; children: React.ReactNode; confirmLabel: string; cancelLabel?: string; busy: boolean; onClose: () => void; onConfirm: () => void }) { useModalClose({ onClose, busy });
  if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop confirmation-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="confirm-dialog-title"><div className="send-confirm-head"><h2 id="confirm-dialog-title">{title}</h2></div>{children}<div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose} disabled={busy}>{cancelLabel}</button><button className="primary-button" type="button" onClick={onConfirm} disabled={busy}>{busy ? "처리 중..." : confirmLabel}</button></div></div></div>, document.body);
}

/** 발송 대상 편집 창. [적용]하면 제외 목록을 바로 저장(onApply, 실패하면 창에 오류). onReupload 가 있으면(검토 대기) [참석 명단 수정] 으로 업로드 창을 염 */
/** 발송 대상 편집 창의 한 사람. key 는 줄 key, 나머지는 검색·표에 씀 */
export type EditorPerson = { key: string; email: string; name: string; company?: string | null; title?: string | null };
/** 화면마다 다른 칸: 요약 상자 하나(extraMetric)와 표 끝 칸들(columns) */
export type EditorColumn<T> = { label: string; cell: (person: T) => React.ReactNode };
export function RecipientEditorDialog<T extends EditorPerson>({ eventName, recipients, initialExcluded, readOnly, readOnlyReason, draftLabel = "메일 초안", extraMetric, columns, footerNote, onClose, onApply, onReupload }: { eventName: string; recipients: T[]; initialExcluded: Set<string>; readOnly: boolean; readOnlyReason: string; draftLabel?: string; extraMetric: { label: string; count: (included: T[]) => number }; columns: EditorColumn<T>[]; footerNote?: React.ReactNode; onClose: () => void; onApply: (excluded: Set<string>) => Promise<void>; onReupload?: () => void }) { useModalClose({ onClose });
  const [excluded, setExcluded] = useState(() => new Set(initialExcluded));
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  async function apply() {
    setSaving(true);
    setSaveError("");
    try { await onApply(excluded); } catch (error) { setSaveError(errorMessage(error)); setSaving(false); }
  }
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<RecipientFilter>("all");
  const [pageSize, setPageSize] = useState(20);
  const [page, setPage] = useState(1);
  const filtered = recipients.filter((person) => {
    const matchesQuery = [person.name, person.company, person.title, person.email].some((value) => (value ?? "").toLowerCase().includes(query.toLowerCase()));
    const included = !excluded.has(person.email);
    return matchesQuery && (filter === "all" || (filter === "included" && included) || (filter === "excluded" && !included));
  });
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const finalCount = recipients.filter((person) => !excluded.has(person.email)).length;
  const toggle = (email: string) => setExcluded((current) => { const next = new Set(current); if (next.has(email)) next.delete(email); else next.add(email); return next; });
  const allFilteredIncluded = filtered.length > 0 && filtered.every((person) => !excluded.has(person.email));
  const toggleFiltered = () => setExcluded((current) => { const next = new Set(current); filtered.forEach((person) => allFilteredIncluded ? next.add(person.email) : next.delete(person.email)); return next; });
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);

  if (typeof document === "undefined") return null;

  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal thanks-dialog" role="dialog" aria-modal="true" aria-label={readOnly ? "발송 대상 보기" : "발송 대상 편집"}><div className="modal-header"><div><h2>{readOnly ? "발송 대상 보기" : "발송 대상 편집"}</h2><p>{eventName} · {draftLabel} {recipients.length}명{readOnly ? ` · ${readOnlyReason}` : ""}</p></div><button className="icon-button" onClick={onClose} type="button" aria-label="닫기"><X size={20} /></button></div><div className="modal-summary"><Metric label="기본 대상" value={`${recipients.length}명`} /><Metric label="제외 대상" value={`${excluded.size}명`} /><Metric label={extraMetric.label} value={`${extraMetric.count(recipients.filter((person) => !excluded.has(person.email)))}명`} /><Metric label="최종 발송" value={`${finalCount}명`} accent /></div><div className="modal-toolbar"><div className="search-input"><Search size={16} /><input value={query} onChange={(e) => { setQuery(e.target.value); setPage(1); }} placeholder="이름, 회사, 직함, 이메일 검색" aria-label="받는 사람 검색" /></div><div className="dialog-chips" role="group" aria-label="대상 보기">{(["all", "included", "excluded"] as RecipientFilter[]).map((item) => <button className={filter === item ? "active" : ""} aria-pressed={filter === item} key={item} onClick={() => { setFilter(item); setPage(1); }} type="button">{{ all: "전체", included: "발송 대상", excluded: "제외" }[item]} <span>{({ all: recipients.length, included: finalCount, excluded: recipients.length - finalCount })[item]}</span></button>)}</div>{onReupload && <button className="secondary-button dialog-toolbar-end" type="button" onClick={onReupload}><UserPlus size={15} /> 참석 명단 수정</button>}</div><div className="recipient-table-wrap"><table className="recipient-table"><thead><tr><th><input type="checkbox" checked={allFilteredIncluded} onChange={toggleFiltered} disabled={readOnly} aria-label="현재 결과 전체 선택" /></th><th>이름</th><th>회사</th><th>직함</th><th>이메일</th>{columns.map((column) => <th key={column.label}>{column.label}</th>)}</tr></thead><tbody>{visible.map((person) => { const included = !excluded.has(person.email); return <tr key={person.key} className={!included ? "excluded-row" : ""}><td><input type="checkbox" checked={included} onChange={() => toggle(person.email)} disabled={readOnly} aria-label={`${person.name} 발송 대상`} /></td><td>{person.name}</td><td>{person.company || "미등록"}</td><td>{person.title || "미등록"}</td><td className="email-cell">{person.email}</td>{columns.map((column) => <td key={column.label}>{column.cell(person)}</td>)}</tr>; })}</tbody></table>{visible.length === 0 && <EmptyState message="조건에 맞는 대상이 없습니다." />}</div><div className="pagination"><span>전체 {filtered.length}명 중 {filtered.length ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, filtered.length)}` : "0"}명</span><div><select value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} aria-label="페이지당 표시 수"><option value="10">10명</option><option value="20">20명</option><option value="50">50명</option></select><button className="page-button" disabled={page <= 1} onClick={() => setPage(page - 1)} type="button"><ChevronLeft size={15} /></button><span>{page} / {pageCount}</span><button className="page-button" disabled={page >= pageCount} onClick={() => setPage(page + 1)} type="button"><ChevronRight size={15} /></button></div></div>{footerNote && <div className="recipient-editor-note">{footerNote}</div>}<div className="modal-footer">{saveError ? <span className="thank-you-danger-text" role="alert">{saveError}</span> : <strong>최종 발송 대상 {finalCount}명</strong>}<div><button className="text-button" type="button" onClick={() => setExcluded(new Set())} disabled={readOnly || saving}>전체 복원</button><button className="secondary-button" type="button" onClick={onClose} disabled={saving}>취소</button><button className="primary-button" type="button" onClick={apply} disabled={readOnly || saving}>{saving ? "저장하는 중…" : "적용"}</button></div></div></div></div>, document.body);
}
