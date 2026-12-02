"use client";

/**
 * 맞춤 메일 화면 (/follow-up/personal-mail). 데이터·상태는 백엔드 /personal-mail (backend/app/personal_mail.py, docs/personal-mail.md).
 * 화면 구성·부품은 감사 메일(thank-you-mail-page.tsx)과 같게: 행사 머리 카드 → 안내 줄 → 작업 칸(사람 목록 + 메일 칸) → 하단 발송 바 → 발송 이력.
 * 실제 메일은 보내지 않고 상태만 기록한다 (발송 시뮬레이션).
 */
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, AlertTriangle, CalendarCheck, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, History, RotateCcw, Save, Search, Send, Settings2, Upload, Users, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { StatusText } from "@/components/status-text";
import { ConfirmDialog, useMetricFlash, DatePicker, EventList, LoadError, Metric, NoticeBanner, RecipientEditorDialog, STAGE_LABEL, STAGE_TONE, SendConfirmationDialog, TimeSelect, errorMessage, koDateTime, md, mdTime, type EventRow, type Load, type MailStage, type NoticeTone, type Schedule, type StageFilter } from "@/components/mail-common";
import type { StatusTone } from "@/lib/dashboard-data";
import { branchFilters, questionTypes, type BranchFilter } from "@/lib/personal-mail-data";
import { STALE_DRAFT_MESSAGE, approvePersonalMail, approvePersonalMailSelected, cancelPersonalMail, isStaleDraftError, unapprovePersonalMail, unapprovePersonalMailAll, getPersonalMailDetail, getPersonalMailList, restorePersonalMailDraft, savePersonalMailDraft, savePersonalMailExclusions, savePersonalMailRequest, sendPersonalMail, setPersonalMailExcluded, type PersonalMailDetail, type PersonalMailSummary, type PersonalRecipient } from "@/lib/personal-mail-api";
import { getHealth, nextDay } from "@/lib/thanks-api";
import { useModalClose } from "@/lib/use-modal-close";

const DEFAULT_SCHEDULE_TIME = "09:00";
const IMPORTANT_TIP = "대표·임원, 설문에서 연락을 원한 분이에요";
const RESTORE_TIP = "직접 고친 내용을 지우고 처음 초안으로 돌려요";
const EXCLUDE_TIP = "이 분께는 맞춤 메일을 보내지 않아요 (감사 메일은 그대로 가요)";

type Notice = { eventId: string; area: "mail" | "bar" | "summary"; tone: NoticeTone; lines: string[] };
type TypeFilter = "all" | "important" | "review" | "sent";
type DraftText = { subject: string; body: string };

// ---- 행사 목록 ----

function stageOf(row: PersonalMailSummary): MailStage { return row.phase === "before" ? "before" : row.status; }
/** 기한 지남: 끝난 행사이고 다 보내지 않았는데 발송 기한(sendBy)이 지남 (sendByPassed 는 API 값) */
function isOverdue(row: PersonalMailSummary) { return row.phase === "after" && row.status !== "sent" && !!row.sendByPassed; }
/** 목표 지남: 기한 전이지만 목표일(행사 다음 날부터 영업일 3일)이 지남 — 주의만 (인터뷰 7 '목표는 영업일 3일') */
function isPastTarget(row: PersonalMailSummary) { return row.phase === "after" && row.status !== "sent" && !row.sendByPassed && !!row.targetPassed; }
function rowMeta(row: PersonalMailSummary) {
  if (row.phase === "before") return `${md(row.eventDate)} 개최 예정`;
  if (!row.attendanceUploaded) return `${md(row.eventDate)} · 참석 명단 없음`;
  return `${md(row.eventDate)} · 맞춤 메일 ${row.recipientCount}건`;
}
function eventRowOf(row: PersonalMailSummary): EventRow { return { eventId: row.eventId, eventName: row.eventName, stage: stageOf(row), overdue: isOverdue(row), meta: rowMeta(row) }; }
/** 행사일 내림차순 (최근 행사가 위) — 감사 메일과 같음 */
function sortEvents(rows: PersonalMailSummary[]) { return [...rows].sort((a, b) => b.eventDate.localeCompare(a.eventDate) || a.eventId.localeCompare(b.eventId)); }
/** 처음 선택: 발송 완료·행사 전이 아닌 가장 최근 행사, 없으면 첫 행 (감사 메일 defaultEvent 와 같은 규칙) */
function defaultEvent(rows: PersonalMailSummary[]) { return rows.find((row) => stageOf(row) !== "sent" && stageOf(row) !== "before") ?? rows[0]; }
function summaryOf(detail: PersonalMailDetail): PersonalMailSummary {
  const { recipients, history, departments, result, ...summary } = detail;
  void recipients; void history; void departments; void result;
  return summary;
}

// ---- 받는 사람 ----

function personStatus(person: PersonalRecipient): { label: string; tone: StatusTone } {
  if (person.excluded) return { label: "발송 제외", tone: "muted" };
  if (person.status === "sent") return { label: "발송 완료", tone: "complete" };
  if (person.status === "scheduled") return { label: "발송 예정", tone: "pending" };
  if (person.approvalInvalid) return { label: "재승인 필요", tone: "warning" };
  if (person.approved) return { label: "승인 완료", tone: "complete" };
  return { label: "검토 대기", tone: "pending" };
}
function canApprove(person: PersonalRecipient) { return !person.excluded && person.status === "review" && !person.approved; }
function isLocked(person: PersonalRecipient) { return person.status !== "review"; }
const isImportant = (person: PersonalRecipient) => person.approvalType === "individual";
/** 칩: 중요 = 중요 대상 전체 / 검토 대기 = 아직 승인 안 함(재승인 필요 포함, 제외 빼고) / 발송 완료 = 발송 완료 + 발송 예정 */
const TYPE_LABEL: Record<TypeFilter, string> = { all: "전체", important: "중요", review: "검토 대기", sent: "발송 완료" };
function matchesType(person: PersonalRecipient, type: TypeFilter) {
  if (type === "important") return isImportant(person);
  if (type === "review") return canApprove(person);
  if (type === "sent") return person.status === "sent" || person.status === "scheduled";
  return true;
}
const topicLabel = (id?: string | null) => questionTypes.find(([code]) => code === id)?.[1];

export function PersonalMailPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const requestedEventId = searchParams.get("event") ?? "";
  /** ?person=이메일 (부서 회신 모아보기 [맞춤 메일 보기 ›]): 그 행사에서 처음 고를 사람 */
  const requestedPerson = searchParams.get("person") ?? "";
  const [list, setList] = useState<Load<PersonalMailSummary[]>>({ status: "loading" });
  const [details, setDetails] = useState<Record<string, Load<PersonalMailDetail>>>({});
  const [today, setToday] = useState<string | null>(null);
  const [filter, setFilter] = useState<StageFilter>("all");
  const [listOpen, setListOpen] = useState(false);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [typeFilter, setTypeFilterState] = useState<TypeFilter>("all");
  const [branchFilter, setBranchFilterState] = useState<BranchFilter>("all");
  /** 선택 승인 체크 (그 행사 기준). 행사·칩·필터·검색을 바꾸면 비움 */
  const [checked, setChecked] = useState<{ eventId: string; emails: Set<string> }>({ eventId: "", emails: new Set() });
  const [cancelOpen, setCancelOpen] = useState(false);
  const metricFlash = useMetricFlash();
  const [topicFilter, setTopicFilterState] = useState("all");
  const [query, setQueryState] = useState("");
  function clearChecked() { setChecked((value) => value.emails.size ? { eventId: "", emails: new Set() } : value); }
  function setTypeFilter(value: TypeFilter) { setTypeFilterState(value); clearChecked(); }
  function setBranchFilter(value: BranchFilter) { setBranchFilterState(value); clearChecked(); }
  function setTopicFilter(value: string) { setTopicFilterState(value); clearChecked(); }
  function setQuery(value: string) { setQueryState(value); clearChecked(); }
  /** 저장하지 않은 편집 (행사:이메일 → 제목·본문). 사람·행사를 옮겨도 지우지 않음 */
  const [drafts, setDrafts] = useState<Record<string, DraftText>>({});
  const [scheduleByEvent, setScheduleByEvent] = useState<Record<string, Schedule>>({});
  const [confirmation, setConfirmation] = useState<"immediate" | "scheduled" | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [historyPerson, setHistoryPerson] = useState<PersonalRecipient | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  /** 아래 바 안내는 바 위에 겹쳐 뜨는 알림: 완료 4초, 확인 필요·오류 8초 뒤 사라짐 */
  useEffect(() => {
    if (notice?.area !== "bar") return;
    const timer = setTimeout(() => setNotice((current) => current === notice ? null : current), notice.tone === "complete" ? 4000 : 8000);
    return () => clearTimeout(timer);
  }, [notice]);
  const requested = useRef(new Set<string>());

  function fetchList() {
    return getPersonalMailList().then((rows) => setList({ status: "ready", data: rows })).catch(() => setList({ status: "error" }));
  }

  useEffect(() => {
    void fetchList();
    getHealth().then((health) => setToday(health.today)).catch(() => setToday(""));
  }, []);

  const sorted = useMemo(() => (list.status === "ready" ? sortEvents(list.data) : []), [list]);
  const eventRows = useMemo(() => sorted.map(eventRowOf), [sorted]);
  const eventId = (sorted.find((row) => row.eventId === requestedEventId) ?? defaultEvent(sorted))?.eventId ?? "";

  function applyDetail(id: string, detail: PersonalMailDetail) {
    setDetails((current) => ({ ...current, [id]: { status: "ready", data: detail } }));
    setList((current) => current.status === "ready" ? { status: "ready", data: current.data.map((row) => row.eventId === id ? summaryOf(detail) : row) } : current);
  }

  function loadDetail(id: string) {
    requested.current.add(id);
    return getPersonalMailDetail(id).then((detail) => applyDetail(id, detail)).catch(() => {
      requested.current.delete(id);
      setDetails((current) => ({ ...current, [id]: { status: "error" } }));
    });
  }

  const event = sorted.find((row) => row.eventId === eventId);
  const stage = event ? stageOf(event) : null;
  useEffect(() => {
    if (!eventId || !event || stage === "before" || stage === "draft" || requested.current.has(eventId)) return;
    void loadDetail(eventId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, event, stage]);

  function selectEvent(id: string) {
    setListOpen(false);
    clearChecked();
    setConfirmation(null);
    setEditorOpen(false);
    router.replace(`${pathname}?event=${encodeURIComponent(id)}`, { scroll: false });
  }

  function retryList() { setList({ status: "loading" }); void fetchList(); }
  function retryDetail() { if (!eventId) return; setDetails((current) => ({ ...current, [eventId]: { status: "loading" } })); void loadDetail(eventId); }

  if (list.status !== "ready") {
    return <div className="mail-page thank-you-page personal-mail-page">
      <Header />
      <section className="mail-card">{list.status === "loading" ? <><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></> : <LoadError onRetry={retryList} />}</section>
    </div>;
  }
  if (!event || !stage) {
    return <div className="mail-page thank-you-page personal-mail-page"><Header /><section className="mail-card"><EmptyState message="행사가 없습니다. 데이터 관리 › 행사에서 행사를 먼저 등록해 주세요." /></section></div>;
  }

  const detailLoad = details[event.eventId];
  const detail = detailLoad?.status === "ready" ? detailLoad.data : null;
  const recipients = detail?.recipients ?? [];
  const todo = sorted.filter((row) => stageOf(row) === "draft" || stageOf(row) === "review");
  const overdue = isOverdue(event);
  const sendByDate = event.sendBy ? md(event.sendBy) : "—";
  const pastTarget = isPastTarget(event);
  const targetDate = event.targetBy ? md(event.targetBy) : "—";
  const eventNotice = notice?.eventId === event.eventId ? notice : null;

  // ---- 사람 목록 ----
  const typeCount = (type: TypeFilter) => recipients.filter((person) => matchesType(person, type)).length;
  const q = query.trim().toLowerCase();
  const visible = recipients.filter((person) => matchesType(person, typeFilter)
    && (branchFilter === "all" || !!branchFilters.find((item) => item.id === branchFilter)?.match(person.branch))
    && (topicFilter === "all" || (topicFilter === "none" ? !person.questionTopic : person.questionTopic === topicFilter))
    && (!q || [person.name, person.company, person.evidence.question].some((value) => (value ?? "").toLowerCase().includes(q))));
  const selectedEmail = selected[event.eventId] ?? (event.eventId === requestedEventId ? requestedPerson : undefined);
  const current = visible.find((person) => person.email === selectedEmail) ?? visible[0] ?? null;
  const index = current ? visible.indexOf(current) : -1;
  const key = (email: string) => `${event.eventId}:${email}`;
  const draft = current ? drafts[key(current.email)] : undefined;
  const dirty = !!current && !!draft && (draft.subject !== current.subject || draft.body !== current.body);
  const text: DraftText | null = current ? draft ?? { subject: current.subject, body: current.body } : null;

  function selectPerson(email: string) { setSelected((value) => ({ ...value, [event!.eventId]: email })); }
  // ---- 선택 승인 ----
  const checkedEmails = checked.eventId === event.eventId ? checked.emails : new Set<string>();
  const checkedApprovable = recipients.filter((person) => checkedEmails.has(person.email) && canApprove(person));
  const selectable = visible.filter(canApprove);
  const allChecked = selectable.length > 0 && selectable.every((person) => checkedEmails.has(person.email));
  const someChecked = selectable.some((person) => checkedEmails.has(person.email));
  function setCheckedEmails(next: Set<string>) { setChecked({ eventId: event!.eventId, emails: next }); }
  function toggleChecked(email: string) { const next = new Set(checkedEmails); if (next.has(email)) next.delete(email); else next.add(email); setCheckedEmails(next); }
  function toggleAllChecked() { setCheckedEmails(allChecked ? new Set() : new Set(selectable.map((person) => person.email))); }
  function move(step: number) { const next = visible[index + step]; if (next) selectPerson(next.email); }
  const filtered = typeFilter !== "all" || branchFilter !== "all" || topicFilter !== "all" || query !== "";
  function resetFilters() { setTypeFilter("all"); setBranchFilter("all"); setTopicFilter("all"); setQuery(""); }

  /** 쓰기 공통: 서버 응답(최신 상세)으로 바꾸고, 실패하면 안내 + 다시 읽기 */
  async function run(area: Notice["area"], call: () => Promise<PersonalMailDetail>, done?: (detail: PersonalMailDetail) => string[] | null) {
    if (busy) return null;
    const id = event!.eventId;
    setBusy(true);
    try {
      const result = await call();
      applyDetail(id, result);
      const lines = done?.(result);
      const stale = result.result?.stale?.length ? [STALE_DRAFT_MESSAGE] : [];
      setNotice(lines ? { eventId: id, area, tone: result.result?.warnings?.length || stale.length ? "warning" : "complete", lines: [...lines, ...(result.result?.warnings ?? []), ...stale] } : null);
      return result;
    } catch (error) {
      // 그사이 업로드로 초안이 새로 만들어졌으면 처리하지 않고, 새 초안을 다시 불러와 보여 줌
      setNotice(isStaleDraftError(error) ? { eventId: id, area, tone: "warning", lines: [STALE_DRAFT_MESSAGE] } : { eventId: id, area, tone: "danger", lines: [errorMessage(error)] });
      await loadDetail(id);
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function approveAndNext() {
    if (!current) return;
    const email = current.email;
    const result = await run("mail", () => approvePersonalMail(event!.eventId, email, current.version));
    if (!result) return;
    if (checkedEmails.has(email)) { const rest = new Set(checkedEmails); rest.delete(email); setCheckedEmails(rest); }
    // 같은 필터 목록에서 다음으로 승인할 사람 (없으면 그대로)
    const order = visible.map((person) => person.email);
    const fresh = new Map(result.recipients.map((person) => [person.email, person]));
    const next = [...order.slice(order.indexOf(email) + 1), ...order.slice(0, order.indexOf(email))].find((value) => { const person = fresh.get(value); return person && canApprove(person); });
    if (next) selectPerson(next);
  }

  async function unapprove() {
    if (!current) return;
    const email = current.email;
    await run("mail", () => unapprovePersonalMail(event!.eventId, email), () => ["승인을 취소했어요."]);
  }

  async function saveDraft() {
    if (!current || !text) return;
    const email = current.email;
    const result = await run("mail", () => savePersonalMailDraft(event!.eventId, email, text.subject, text.body), () => ["저장했어요."]);
    if (result) setDrafts((value) => { const next = { ...value }; delete next[key(email)]; return next; });
  }

  function discardDraft() { if (current) setDrafts((value) => { const next = { ...value }; delete next[key(current.email)]; return next; }); }

  async function restoreDraft() {
    if (!current) return;
    const email = current.email;
    const result = await run("mail", () => restorePersonalMailDraft(event!.eventId, email), () => ["초안을 복원했어요."]);
    if (result) setDrafts((value) => { const next = { ...value }; delete next[key(email)]; return next; });
  }

  // ---- 발송 바 ----
  const today10 = today ?? "";
  const defaultSchedule: Schedule = event.scheduledAt && event.status === "scheduled" ? { date: event.scheduledAt.slice(0, 10), time: event.scheduledAt.slice(11, 16) } : { date: today10 ? nextDay(today10) : "", time: DEFAULT_SCHEDULE_TIME };
  const schedule = scheduleByEvent[event.eventId] ?? defaultSchedule;
  const setSchedule = (patch: Partial<Schedule>) => setScheduleByEvent((value) => ({ ...value, [event.eventId]: { ...schedule, ...patch } }));
  const leftCount = event.individualLeft + event.bulkLeft;
  const leftParts = leftCount ? [`검토 대기 ${leftCount}건${event.individualLeft ? `(중요 ${event.individualLeft}건)` : ""}`] : [];
  // ① 승인 집계 (검토 대기 기준: 제외·발송 예정·발송 완료는 뺌)
  const individualTotal = event.individualApproved + event.individualLeft;
  const bulkTotal = event.bulkApproved + event.bulkLeft;
  const reviewTotal = individualTotal + bulkTotal;
  const approvedPercent = reviewTotal ? Math.round((event.approvedCount / reviewTotal) * 100) : 0;

  async function approveSelected() {
    const emails = checkedApprovable.map((person) => person.email);
    const versions = Object.fromEntries(checkedApprovable.filter((person) => person.version).map((person) => [person.email, person.version as string]));
    const result = await run("bar", () => approvePersonalMailSelected(event!.eventId, emails, versions), (d) => [`${d.result?.approved ?? 0}건을 승인했어요.`]);
    if (result) clearChecked();
  }

  async function send(mode: "now" | "scheduled") {
    const versions = Object.fromEntries(recipients.filter((person) => person.approved && person.status === "review" && !person.excluded && person.version).map((person) => [person.email, person.version as string]));
    const result = await run("bar", () => sendPersonalMail(event!.eventId, mode === "scheduled" ? { mode, scheduledAt: `${schedule.date} ${schedule.time}`, versions } : { mode, versions }), (detail) => {
      const r = detail.result;
      const head = mode === "now" ? `발송 처리했어요 · ${mdTime(r?.at)} · ${r?.count ?? 0}건 (실제 메일은 보내지 않고 상태만 기록)` : `예약 발송을 걸었어요 · ${mdTime(r?.at)} · ${r?.count ?? 0}건`;
      return r?.remaining ? [head, `승인 안 된 ${r.remaining}건은 남아 있어요.`] : [head];
    });
    void result;
    setConfirmation(null);
  }

  async function cancelSchedule() {
    await run("bar", () => cancelPersonalMail(event!.eventId), (d) => [`예약 발송 ${d.result?.canceled ?? 0}건을 취소했어요. 승인은 그대로예요.`]);
    setCancelOpen(false);
  }

  const header = <Header />;

  // 행사 전 · 작성 대기
  if (stage === "before" || stage === "draft") {
    return <div className="mail-page thank-you-page personal-mail-page">
      {header}
      <section className="mail-card thank-you-stage-card">
        <EventHead event={event} stage={stage} overdue={overdue} rows={eventRows} todoCount={todo.length} filter={filter} onFilter={setFilter} listOpen={listOpen} setListOpen={setListOpen} onSelect={selectEvent} />
        <div className="thank-you-stage-box">
          {stage === "before" ? <>
            <span className="thank-you-stage-icon is-muted" aria-hidden="true"><CalendarDays size={22} /></span>
            <strong>{md(event.eventDate)} 개최 예정</strong>
            <p>행사가 끝나고 감사 메일에서 참석 명단을 업로드하면<br />질문·설문 응답이 있는 참가자에게 보낼 맞춤 메일이 보여요.</p>
          </> : <>
            <span className="thank-you-stage-icon is-accent" aria-hidden="true"><Upload size={22} /></span>
            <strong>참석 명단을 업로드해 주세요</strong>
            <p>감사 메일에서 참석 명단을 업로드하면<br />맞춤 메일 받는 사람과 초안이 보여요.</p>
            {overdue && <p className="thank-you-danger-text">발송 기한({sendByDate})이 지났어요.</p>}
            <Link className="primary-button" href={`/follow-up/thank-you?event=${encodeURIComponent(event.eventId)}`}>감사 메일로 가기 ›</Link>
          </>}
        </div>
      </section>
    </div>;
  }

  if (!detail) {
    return <div className="mail-page thank-you-page personal-mail-page">
      {header}
      <section className="mail-card">{detailLoad?.status === "error" ? <LoadError onRetry={retryDetail} /> : <><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></>}</section>
    </div>;
  }

  const allLocked = event.status === "sent" || event.status === "scheduled";
  const editorRows = recipients.map((person) => ({ ...person, key: person.email }));

  return <div className="mail-page thank-you-page personal-mail-page">
    {header}
    <div className="thank-you-work">
    <section className="mail-card thank-you-summary">
      {eventNotice?.area === "summary" && <NoticeBanner notice={eventNotice} />}
      {event.invalidCount > 0 && <div className="info-banner"><AlertTriangle size={16} /><span>승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요 (재승인 필요 {event.invalidCount}건)</span></div>}
      <EventHead event={event} stage={stage} overdue={overdue} rows={eventRows} todoCount={todo.length} filter={filter} onFilter={setFilter} listOpen={listOpen} setListOpen={setListOpen} onSelect={selectEvent} />
      <dl className="thank-you-facts"><div><dt>개최</dt><dd>{md(event.eventDate)}</dd></div><div><dt>참석</dt><dd>{event.attendedCount}명</dd></div><div><dt>목표</dt><dd>{event.targetBy ? md(event.targetBy) : "—"}</dd></div><div><dt>발송 기한</dt><dd>{sendByDate}</dd></div></dl>
      <div className="recipient-summary-grid"><Metric label="기본 대상" value={`${event.recipientCount}명`} /><Metric label="제외" value={`${event.excludedCount}명`} flash={metricFlash.flashing("excluded")} /><Metric label="중요" value={`${event.individualCount}명`} sub={event.individualLeft ? `검토 대기 ${event.individualLeft}` : undefined} flash={metricFlash.flashing("individual")} /><Metric label="최종 발송" value={`${event.finalCount}명`} accent flash={metricFlash.flashing("final")} /></div>
    </section>

    <div className="thank-you-guide">
      <span>참석 명단 <strong>{event.attendedCount}</strong>명 중 질문·설문 응답이 있는 <strong>{event.recipientCount}</strong>명에게 맞춤 메일을 써요. 나머지는 감사 메일만 받아요.</span>
      <div className="thank-you-guide-actions">
        <button className="secondary-button" type="button" onClick={() => setEditorOpen(true)} disabled={recipients.length === 0}>{allLocked ? <><Users size={15} /> 대상 보기</> : <><Settings2 size={15} /> 대상 편집</>}</button>
      </div>
    </div>

    {recipients.length === 0 ? <section className="mail-card"><EmptyState message="이 행사에는 맞춤 메일 초안이 있는 참가자가 없습니다. 모두 감사 메일만 받아요." /></section> : <div className="personal-work">
      <aside className="mail-card personal-people" aria-label="받는 사람">
        <div className="personal-people-chips-row">
          <div className="thank-you-chips" role="group" aria-label="상태로 보기">{(["all", "important", "review", "sent"] as TypeFilter[]).map((type) => <button key={type} type="button" className={typeFilter === type ? "active" : ""} aria-pressed={typeFilter === type} onClick={() => setTypeFilter(type)}>{TYPE_LABEL[type]} <span>{typeCount(type)}</span></button>)}</div>
        </div>
        <div className="personal-people-filters">
          <select className="select-sm" value={branchFilter} onChange={(e) => setBranchFilter(e.target.value as BranchFilter)} aria-label="답변 방식"><option value="all">답변 방식 전체</option>{branchFilters.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select>
          <select className="select-sm" value={topicFilter} onChange={(e) => setTopicFilter(e.target.value)} aria-label="질문 유형"><option value="all">질문 유형 전체</option>{questionTypes.map(([id, label]) => <option key={id} value={id}>{id} {label}</option>)}<option value="none">질문 없음</option></select>
        </div>
        <div className="personal-people-search-row">
          <div className="search-input"><Search size={16} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="이름, 회사, 질문 검색" aria-label="받는 사람 검색" /></div>
          <button className="icon-button personal-filter-reset" type="button" onClick={resetFilters} disabled={!filtered} aria-label="필터 초기화" title="필터 초기화"><RotateCcw size={15} /></button>
        </div>
        {visible.length > 0 && <label className="personal-people-checkall"><input type="checkbox" checked={allChecked} ref={(el) => { if (el) el.indeterminate = someChecked && !allChecked; }} onChange={toggleAllChecked} disabled={busy || selectable.length === 0} /> 전체 선택</label>}
        {visible.length === 0 ? <div className="personal-people-empty"><EmptyState message="조건에 맞는 사람이 없습니다." /><button className="text-button" type="button" onClick={resetFilters}>초기화</button></div> : <ul className="personal-people-list">{visible.map((person) => {
          const st = personStatus(person);
          const active = person.email === current?.email;
          const unsaved = !!drafts[key(person.email)];
          return <li key={person.email}><input type="checkbox" className="personal-person-check" checked={canApprove(person) && checkedEmails.has(person.email)} onChange={() => toggleChecked(person.email)} disabled={busy || !canApprove(person)} aria-label={`${person.name} 선택`} /><button type="button" className={active ? "selected" : ""} aria-current={active ? "true" : undefined} onClick={() => selectPerson(person.email)}>
            <span className="personal-person-text">
              <strong>{person.name}{person.title ? <small> {person.title}</small> : null}{unsaved && <span className="personal-unsaved" title="저장 안 된 편집이 있어요" aria-label="저장 안 됨">•</span>}</strong>
              <small>{person.company || "회사 미등록"} · {person.branchLabel}</small>
            </span>
            <span className="personal-person-badges"><span className="personal-person-status">{isImportant(person) && canApprove(person) && <span className="personal-important-mark" title={IMPORTANT_TIP} aria-label="중요">★</span>}<StatusText tone={st.tone}>{st.label}</StatusText></span></span>
          </button></li>;
        })}</ul>}
      </aside>

      {current && text ? <section className="mail-card personal-mail-panel" aria-label="메일">
        {eventNotice?.area === "mail" && <NoticeBanner notice={eventNotice} />}
        {current.approvalInvalid && <div className="info-banner"><AlertTriangle size={16} /><span>승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요</span></div>}
        <div className="personal-mail-head">
          <div className="personal-mail-who">
            <h2>{current.name}{current.title ? <span> {current.title}</span> : null}{isImportant(current) && <span className="personal-individual-badge" title={IMPORTANT_TIP}><StatusText tone="warning">중요</StatusText>{current.approvalTags.length > 0 && <small className="personal-individual-why">{current.approvalTags.join(" · ")}</small>}</span>}{current.excluded && <span className="personal-individual-badge"><StatusText tone="muted">발송 제외</StatusText></span>}</h2>
            <p>{current.company || "회사 미등록"} · <span className="email-cell">{current.email}</span></p>
          </div>
          <div className="personal-mail-nav" role="group" aria-label="받는 사람 이동">
            <button className="icon-button" type="button" onClick={() => move(-1)} disabled={index <= 0} aria-label="이전 사람"><ChevronLeft size={16} /></button>
            <span>{index + 1} / {visible.length}</span>
            <button className="icon-button" type="button" onClick={() => move(1)} disabled={index >= visible.length - 1} aria-label="다음 사람"><ChevronRight size={16} /></button>
          </div>
        </div>

        {!current.validEmail && <div className="info-banner"><AlertTriangle size={16} /><span>이메일 형식이 맞지 않아 이 메일은 보낼 수 없어요.</span></div>}

        <Evidence person={current} departments={detail.departments} today={today ?? ""} busy={busy} onHistory={() => setHistoryPerson(current)} onRequest={(body) => run("mail", () => savePersonalMailRequest(event.eventId, current.email, body))} />
        {current.warnings.length > 0 && <ul className="personal-warnings">{current.warnings.map((line) => <li key={line}><AlertTriangle size={14} aria-hidden="true" />{line}</li>)}</ul>}

        <div className="personal-compose">
          <div className="card-heading"><div className="thank-you-card-title"><h2>메일 내용</h2>{dirty && <StatusText tone="warning">저장 안 됨</StatusText>}</div><div className="personal-compose-badges">{current.edited && <StatusText tone="muted">직접 고침</StatusText>}</div></div>
          {isLocked(current) && <div className="info-banner muted-banner"><span>{current.status === "sent" ? "발송한 메일은 고칠 수 없어요." : "발송 예정인 메일은 고칠 수 없어요. 고치려면 [예약 취소]를 눌러 주세요."}</span></div>}
          <label className="personal-field"><span>제목</span><input value={text.subject} disabled={isLocked(current)} onChange={(e) => setDrafts((value) => ({ ...value, [key(current.email)]: { ...text, subject: e.target.value } }))} /></label>
          <label className="personal-field"><span>본문</span><textarea value={text.body} disabled={isLocked(current)} rows={16} onChange={(e) => setDrafts((value) => ({ ...value, [key(current.email)]: { ...text, body: e.target.value } }))} /></label>
        </div>

        <div className="thank-you-card-actions personal-mail-actions">
          {current.edited && <button className="text-button" type="button" title={RESTORE_TIP} onClick={restoreDraft} disabled={busy || isLocked(current)}><RotateCcw size={14} /> 초안 복원</button>}
          <button className="secondary-button" type="button" title={EXCLUDE_TIP} onClick={() => run("mail", () => setPersonalMailExcluded(event.eventId, current.email, !current.excluded))} disabled={busy || isLocked(current)}>{current.excluded ? "다시 포함" : "발송 제외"}</button>
          <span className="thank-you-actions-spacer" />
          {dirty ? <>
            <button className="secondary-button" type="button" onClick={discardDraft} disabled={busy}>취소</button>
            <button className="primary-button" type="button" onClick={saveDraft} disabled={busy || !text.subject.trim() || !text.body.trim()}><Save size={15} /> 저장</button>
          </> : current.approved && current.status === "review" ? <button className="secondary-button" type="button" onClick={unapprove} disabled={busy}><RotateCcw size={15} /> 승인 취소</button>
            : <button className="primary-button" type="button" onClick={approveAndNext} disabled={busy || !canApprove(current)}><Check size={15} /> 승인 후 다음</button>}
        </div>
        {current.approved && current.status === "review" && <p className="personal-approved-note">승인 완료{current.approvedBy ? ` · ${current.approvedBy}` : ""}</p>}
      </section> : <section className="mail-card"><EmptyState message="왼쪽에서 받는 사람을 골라 주세요." /></section>}
    </div>}

    <section className="thank-you-approval-bar personal-send-bar" aria-label="승인·발송">
      {/* 안내는 바 위 테두리에 겹쳐 뜸 (레이아웃 자리 차지 안 함 → 바 높이·버튼 위치 그대로) */}
      {eventNotice?.area === "bar" && <div className="personal-bar-toast" role="status"><NoticeBanner notice={eventNotice} /></div>}
      {event.status === "sent" ? <div className="thank-you-bar-row">
        <dl className="thank-you-bar-facts"><div><dt>발송 일시</dt><dd>{event.sentSource === "record" ? `${md(event.sentAt)} · 기존 발송 기록` : mdTime(event.sentAt)}</dd></div><div><dt>받는 사람</dt><dd>{event.sentCount}명</dd></div></dl>
        <div className="thank-you-bar-actions"><button className="secondary-button" type="button" disabled><Send size={15} /> 지금 발송</button><button className="primary-button" type="button" disabled><CalendarCheck size={15} /> 예약 발송</button></div>
      </div> : <div className="personal-bar-zones">
        <div className="personal-bar-zone personal-bar-approve" role="group" aria-label="승인">
          <span className="personal-bar-step" aria-hidden="true">①</span>
          <div className="personal-bar-progress">
            {reviewTotal > 0 ? <>
              <strong>승인 {event.approvedCount} / {reviewTotal}건</strong>
              <span className="personal-progress" role="progressbar" aria-label="승인 진행" aria-valuemin={0} aria-valuemax={reviewTotal} aria-valuenow={event.approvedCount}><span style={{ width: `${approvedPercent}%` }} /></span>
              <small>중요 승인 {event.individualApproved}/{individualTotal} · 제외 {event.excludedCount}</small>
            </> : <><strong>승인할 메일이 없어요</strong><small>남은 메일은 모두 발송 예정이에요 · 제외 {event.excludedCount}</small></>}
            {overdue && <span className="thank-you-danger-text personal-bar-alert"><AlertCircle size={14} aria-hidden="true" /> 발송 기한({sendByDate})이 지났어요</span>}
            {pastTarget && <span className="personal-bar-alert"><StatusText tone="warning">목표({targetDate}) 지남</StatusText> 발송 기한은 {sendByDate}까지예요</span>}
          </div>
          <div className="personal-bar-approve-actions">
            <button className="secondary-button" type="button" onClick={() => run("bar", () => unapprovePersonalMailAll(event.eventId), (d) => [`${d.result?.unapproved ?? 0}건 승인을 취소했어요.`])} disabled={busy || event.approvedCount === 0}><RotateCcw size={15} /> 승인 취소 {event.approvedCount}건</button>
            <button className="secondary-button" type="button" onClick={approveSelected} disabled={busy || checkedApprovable.length === 0}><Check size={15} /> 선택 승인 {checkedApprovable.length}건</button>
          </div>
        </div>
        <div className="personal-bar-zone personal-bar-send" role="group" aria-label="발송">
          <span className="personal-bar-step" aria-hidden="true">②</span>
          <div className="personal-bar-send-body">
          {event.scheduledCount > 0 && <span className="personal-bar-scheduled"><strong>{mdTime(event.scheduledAt)} 발송 예정</strong> · {event.scheduledCount}건 · <button className="text-button" type="button" onClick={() => setCancelOpen(true)} disabled={busy}>예약 취소</button></span>}
          {reviewTotal > 0 && <div className="personal-bar-send-row">
            <div className="thank-you-bar-schedule"><span className="thank-you-bar-label" id="pm-send-at">발송 일시</span><div className="thank-you-bar-inputs" role="group" aria-labelledby="pm-send-at"><DatePicker value={schedule.date} onChange={(date) => setSchedule({ date })} clearable={false} calendarIcon ariaLabel="발송 날짜" /><TimeSelect value={schedule.time} onChange={(time) => setSchedule({ time })} /></div></div>
            <div className="thank-you-bar-actions"><button className="secondary-button" type="button" onClick={() => setConfirmation("immediate")} disabled={busy || event.approvedCount === 0}><Send size={15} /> 지금 발송</button><button className="primary-button" type="button" onClick={() => setConfirmation("scheduled")} disabled={busy || event.approvedCount === 0 || !schedule.date}><CalendarCheck size={15} /> 예약 발송</button></div>
          </div>}
          </div>
        </div>
      </div>}
      {event.status !== "sent" && today === "" && <p className="thank-you-bar-note">기준일을 불러오지 못해 발송 날짜를 직접 골라 주세요.</p>}
    </section>

    <details className="mail-card thank-you-history" key={`history-${event.eventId}-${detail.history.length}`}>
      <summary>발송 이력{detail.history.length === 0 && <span>없음</span>}</summary>
      <div className="history-list">{detail.history.length ? detail.history.map((item) => <div className="history-row" key={`${item.at}-${item.mode}`}><span className="history-icon"><History size={16} /></span><span className="history-line">{item.mode === "record" ? `${md(item.at)} · ${item.count}건 · 기존 발송 기록` : <>{mdTime(item.at)} · {item.count}건 {item.status === "sent" ? "발송" : "발송 예정"}{item.mode === "scheduled" ? " (예약)" : ""}{item.approvedBy ? ` · 승인 ${item.approvedBy}` : ""}</>}</span></div>) : <EmptyState message="아직 발송된 맞춤 메일이 없습니다." />}</div>
    </details>
    </div>

    {editorOpen && <RecipientEditorDialog eventName={event.eventName} recipients={editorRows} initialExcluded={new Set(recipients.filter((person) => person.excluded).map((person) => person.email))} readOnly={allLocked} readOnlyReason={event.status === "sent" ? "발송 완료(보기 전용)" : "발송 예정(보기 전용 · 고치려면 예약 취소)"} draftLabel="맞춤 메일 초안" extraMetric={IMPORTANT_METRIC} columns={EDITOR_COLUMNS}
      footerNote={<Link className="text-button" href={`/follow-up/thank-you?event=${encodeURIComponent(event.eventId)}`}>참석 명단 수정은 감사 메일에서 해요 ›</Link>}
      onClose={() => setEditorOpen(false)}
      onApply={async (excluded) => { const result = await savePersonalMailExclusions(event.eventId, [...excluded]); applyDetail(event.eventId, result); setEditorOpen(false); /* 완료 안내 없이 바뀐 숫자 상자만 강조. 실패하면 창 안에 오류 */ metricFlash.flash({ excluded: event.excludedCount, individual: event.individualCount, final: event.finalCount }, { excluded: result.excludedCount, individual: result.individualCount, final: result.finalCount }); }} />}
    {historyPerson && <AttendanceHistoryModal person={historyPerson} onClose={() => setHistoryPerson(null)} />}
    {cancelOpen && <ConfirmDialog title="예약 취소" confirmLabel="예약 취소" cancelLabel="닫기" busy={busy} onClose={() => setCancelOpen(false)} onConfirm={cancelSchedule}>
      <p>{mdTime(event.scheduledAt)} 발송 예정인 맞춤 메일 <strong>{event.scheduledCount}건</strong>의 예약을 취소할까요?</p>
      <p className="send-confirm-note">승인은 그대로 남아요. 취소한 메일은 검토 대기로 돌아가요.</p>
    </ConfirmDialog>}
    {confirmation && <SendConfirmationDialog type={confirmation} mailName="맞춤 메일" unit="건" count={event.approvedCount} schedule={schedule} busy={busy}
      lead={leftParts.length ? <p>{leftParts.join(" · ")}이 남았어요. 승인된 <strong>{event.approvedCount}건</strong>만 {confirmation === "immediate" ? "지금 발송할까요?" : "예약 발송할까요?"}</p> : undefined}
      notes={leftParts.length ? <p className="send-confirm-note">남은 메일은 검토 대기로 남아요.</p> : undefined}
      onClose={() => setConfirmation(null)} onConfirm={() => send(confirmation === "immediate" ? "now" : "scheduled")} />}
  </div>;
}

function Header() {
  return <PageHeader href="/follow-up/personal-mail" description="참가자가 남긴 질문과 설문 응답에 맞춰 행사 후 맞춤 메일을 보냅니다." badge="발송 시뮬레이션" />;
}

type EditorRow = PersonalRecipient & { key: string };
const IMPORTANT_METRIC = { label: "중요", count: (included: EditorRow[]) => included.filter(isImportant).length };
const EDITOR_COLUMNS = [
  { label: "답변 방식", cell: (person: EditorRow) => person.branchLabel },
  { label: "중요", cell: (person: EditorRow) => isImportant(person) ? <span className="personal-important-mark" title={IMPORTANT_TIP} aria-label="중요">★</span> : null },
  { label: "상태", cell: (person: EditorRow) => { const st = personStatus(person); return <StatusText tone={st.tone}>{st.label}</StatusText>; } },
];

/** 행사 머리: 행사 이름(선택 상자 모양 버튼 → 행사 목록이 아래로 겹쳐 뜸) + 단계 배지 + [처리할 행사 n건 ›]. 열 때마다 필터는 전체, [처리할 행사]로 열 때만 검토 대기 */
function EventHead({ event, stage, overdue, rows, todoCount, filter, onFilter, listOpen, setListOpen, onSelect }: { event: PersonalMailSummary; stage: MailStage; overdue: boolean; rows: EventRow[]; todoCount: number; filter: StageFilter; onFilter: (filter: StageFilter) => void; listOpen: boolean; setListOpen: (open: boolean) => void; onSelect: (eventId: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!listOpen) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setListOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.isComposing && !e.defaultPrevented) { e.preventDefault(); setListOpen(false); } };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [listOpen, setListOpen]);
  return <div className="personal-event-head" ref={ref}>
    <div className="thank-you-summary-head">
      <button type="button" className="personal-event-trigger" aria-haspopup="true" aria-expanded={listOpen} onClick={() => { if (!listOpen) onFilter("all"); setListOpen(!listOpen); }}><span>{event.eventName}</span><ChevronDown size={16} aria-hidden="true" /></button>
      <StatusText tone={STAGE_TONE[stage]}>{STAGE_LABEL[stage]}</StatusText>
      {overdue && <StatusText tone="danger">기한 지남</StatusText>}
      {isPastTarget(event) && <StatusText tone="warning">목표 지남</StatusText>}
      {todoCount >= 2 && <button type="button" className="personal-todo-button" onClick={() => { onFilter("review"); setListOpen(true); }}>처리할 행사 {todoCount}건 ›</button>}
    </div>
    {listOpen && <EventList variant="dropdown" rows={rows} selectedId={event.eventId} filter={filter} onFilter={onFilter} onSelect={onSelect} />}
  </div>;
}

/** 이 메일의 근거: 값이 있는 줄만 보여 준다 */
function Evidence({ person, departments, today, busy, onHistory, onRequest }: { person: PersonalRecipient; departments: string[]; today: string; busy: boolean; onHistory: () => void; onRequest: (body: { send: boolean; dept: string; due?: string | null }) => void }) {
  const e = person.evidence;
  const survey = e.survey && [e.survey.topic && `듣고 싶은 주제 ${e.survey.topic}`, e.survey.adoption && `도입 검토 ${e.survey.adoption}`, e.survey.contactWish && `연락 희망 ${e.survey.contactWish}`].filter(Boolean).join(" · ");
  const rows: { label: string; value: React.ReactNode }[] = [];
  if (e.question) rows.push({ label: "남긴 질문", value: <>“{e.question}”{topicLabel(person.questionTopic) && <small className="personal-evidence-sub"> {person.questionTopic} {topicLabel(person.questionTopic)}</small>}</> });
  if (e.contacts?.length) rows.push({ label: "현장·연락 기록", value: <ul className="personal-evidence-list">{e.contacts.map((c, i) => <li key={`${c.date}-${i}`}>{c.date ? `${md(c.date)} ` : ""}{c.method ? `${c.method} · ` : ""}{c.memo}{c.result ? ` → ${c.result}` : ""}</li>)}</ul> });
  if (survey) rows.push({ label: "설문 응답", value: survey });
  if (e.attendCount) rows.push({ label: "참석 이력", value: <button className="text-button" type="button" onClick={onHistory}>누적 행사 참석 {e.attendCount}회 ›</button> });
  // 담당자 연결: 담당자 이름·연락 방식은 보여 주지 않고 부서·요청함·회신 기한만. 메일이 발송되면 요청함에 요청이 만들어짐
  // 영업 + 요청함에 보내기면 메일 발송 전에 요청이 먼저 생기므로(backend sync_sales_requests) 기한 기준은 요청일. 그 밖에는
  // 회신 기한을 비우면 발송일 + 3영업일 (고른 날이 발송일보다 이르면 그것도 발송일 + 3영업일, backend personal_mail.request_due)
  const request = e.staff ? <div className="personal-request">
    <span>담당자 연결 ·</span>
    <select className="select-sm" value={person.request.dept} disabled={busy} onChange={(ev) => onRequest({ ...person.request, dept: ev.target.value })} aria-label="요청할 부서">{departments.map((dept) => <option key={dept} value={dept}>{dept}</option>)}</select>
    <label className="personal-request-check"><input type="checkbox" checked={person.request.send} disabled={busy} onChange={(ev) => onRequest({ ...person.request, send: ev.target.checked })} /> 요청함에 보내기</label>
    <span className="personal-request-due"><span className="personal-request-sep" aria-hidden="true">·</span>회신 기한<DatePicker value={person.request.due ?? ""} onChange={(due) => onRequest({ ...person.request, due: due || null })} min={today || undefined} placeholder={person.request.send && person.request.dept === "영업" ? "요청일 + 3영업일" : "발송일 + 3영업일"} ariaLabel="회신 기한" /></span>
  </div> : null;
  if (e.article) rows.push({ label: "답한 방법", value: <>추천 글 「{e.article.title}」{e.article.publishedDate ? <small className="personal-evidence-sub"> {md(e.article.publishedDate)} 발행</small> : null}{request}</> });
  else if (e.staff || e.articleReason) rows.push({ label: "답한 방법", value: <>{request ?? "추천 글 없음"}{e.articleReason && <small className="personal-evidence-sub personal-evidence-reason">{e.articleReason}</small>}</> });
  if (isImportant(person) && person.approvalReason) rows.push({ label: "중요 이유", value: person.approvalReason });
  if (e.consent === "N") rows.push({ label: "수신 동의", value: "미동의 · 질문 관련 글 1편까지만" });
  return <div className="personal-evidence">
    <div className="personal-evidence-head"><h3>이 메일의 근거</h3><StatusText tone="muted">{person.branchLabel}</StatusText></div>
    {rows.length ? <dl>{rows.map((row) => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl> : <p className="form-help">이 메일의 근거로 보여 줄 기록이 없어요.</p>}
  </div>;
}

/** 행사 참석 이력 창 (그 사람이 기준일까지 참석한 행사) */
function AttendanceHistoryModal({ person, onClose }: { person: PersonalRecipient; onClose: () => void }) {
  useModalClose({ onClose });
  useEffect(() => {
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previous; };
  }, []);
  if (typeof document === "undefined") return null;
  const items = person.evidence.attendHistory ?? [];
  const previous = items.filter((item) => !item.current).length;
  return createPortal(<div className="modal-backdrop attendance-backdrop" role="presentation"><div className="recipient-modal attendance-modal" role="dialog" aria-modal="true" aria-label="행사 참석 이력">
    <div className="modal-header"><div><h2>행사 참석 이력</h2><p>{[person.name, person.company, person.title].filter(Boolean).join(" · ")}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div>
    <div className="attendance-summary"><div><span>누적 참석</span><strong>{items.length}회</strong></div><div><span>이번 행사 이전</span><strong>{previous}회</strong></div></div>
    <div className="attendance-list">{items.map((item) => <details className="attendance-event-card" key={item.eventId} open={item.current}>
      <summary><span className="attendance-event-tag">{item.current ? "이번 행사" : "이전 행사"}</span><span className="attendance-event-main"><strong>{item.eventName}</strong><small>{koDateTime(item.eventDate)} · 참석</small></span><ChevronRight size={15} /></summary>
      <div className="attendance-event-detail">
        {item.preQuestion && <div className="attendance-detail-pair"><span>남긴 질문</span><strong>{item.preQuestion}</strong></div>}
        <div className="attendance-detail-pair"><span>만족도 설문</span><strong>{item.surveyResponded ? "응답함" : "응답 안 함"}</strong></div>
      </div>
    </details>)}</div>
    <div className="modal-footer"><span /><div><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div></div>
  </div></div>, document.body);
}
