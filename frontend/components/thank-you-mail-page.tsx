"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, AlertTriangle, CalendarCheck, CalendarDays, Check, ChevronRight, ClipboardList, History, Info, Lock, RotateCcw, Save, Send, Settings2, Upload, Users, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import { PageHeader } from "@/components/page-header";
import { approveThanks, cancelThanks, getHealth, getSurveySync, getThanksDetail, getThanksList, getThanksSettings, getThanksTemplate, nextDay, previewAttendance, saveThanksExclusions, previewSurveyFile, pullSurveySync, resetThanksTemplate, saveAttendance, saveSurveyFile, saveSurveySync, saveThanksSettings, saveThanksTemplate, templateInput, type SurveyPullResult, type ThanksMailSettings, type AttendancePreview, type AttendanceSaveResult, type SurveyFilePreview, type SurveyFileSaveResult, type SurveySync, type ThanksApprovalStatus, type ThanksDetail, type ThanksRecipient, type ThanksSummary, type ThanksTemplate, type ThanksTemplateField, type ThanksTemplateInput, type ThanksTemplateSaveResult } from "@/lib/thanks-api";
import { SurveyManagementModal } from "@/components/survey-management-modal";
import { MailContentPreview } from "@/components/thank-you-mail-preview";
import { SurveySyncBox, type SyncNotice } from "@/components/survey-sync-box";
import { MailSettingsForm, type SettingsDraft } from "@/components/thank-you-settings-tab";
import { useModalClose } from "@/lib/use-modal-close";
import { useMetricFlash, DatePicker, EventList, LoadError, Metric, NoticeBanner, RecipientEditorDialog, STAGE_LABEL, STAGE_TONE, SendConfirmationDialog, TimeSelect, daysBetween, errorMessage, koDateTime, md, mdTime, shortTime, type EventRow, type Load, type MailStage, type Schedule, type StageFilter } from "@/components/mail-common";

/** 다른 화면(부서 요청·문의 답변·데이터 관리)이 이 파일에서 가져다 쓰던 날짜 선택. 위치만 mail-common 으로 옮김 */
export { DatePicker };

const DEFAULT_SCHEDULE_TIME = "09:00";

type Stage = MailStage;
type Notice = { eventId: string; area: "approval" | "template" | "upload" | "settings" | "sync"; tone: "complete" | "warning" | "danger"; lines: string[] };
/** 화면 단계: 행사 전(phase before)은 API 상태와 따로 표시 */
/** 업로드 창: all = 참석 명단(+설문 응답), survey = 설문 응답 파일만, replace = 대상 편집의 [참석 명단 수정] */
type UploadMode = "all" | "survey" | "replace";
const STEPS = ["행사 진행", "명단 업로드", "검토", "발송"];


const TEXT_FIELDS = ["subjectTemplate", "bodyTemplate", "surveyAskBlock"] as const;
function settingsDraftOf(settings: ThanksMailSettings): SettingsDraft { return { surveyUrl: settings.surveyUrl, slidesUrl: settings.slidesUrl, slidesShared: settings.slidesShared, unsharedReason: settings.unsharedReason }; }
function sameSettings(a: SettingsDraft, b: SettingsDraft) { return a.surveyUrl === b.surveyUrl && a.slidesShared === b.slidesShared && (!a.slidesShared || a.slidesUrl === b.slidesUrl) && (a.slidesShared || a.unsharedReason === b.unsharedReason); }
/** 동기화 결과 안내 문구 ([동기화] 버튼·행사를 열 때 자동 동기화 공통) */
function pullNotice(result: SurveyPullResult): SyncNotice {
  const lines = [result.newResponses
    ? `동기화 완료 · 새 응답 ${result.newResponses}건 · 설문 요청이 빠진 사람 ${result.surveyAskRemoved}명 · 승인 무효 ${result.invalidatedCount}명`
    : "동기화 완료 · 새 응답 없음"];
  if (result.draftsFrozen && result.newResponses) lines.push("발송 완료된 행사라 초안은 바뀌지 않았어요.");
  lines.push(...result.autoAnalysis.lines);
  return { tone: result.invalidatedCount || result.autoAnalysis.failed ? "warning" : "complete", lines };
}
function sameFields(a: ThanksTemplateInput, b: ThanksTemplateInput, fields: readonly ThanksTemplateField[]) { return fields.every((key) => a[key] === b[key]); }

function stageOf(row: ThanksSummary): Stage { return row.phase === "before" ? "before" : row.status; }
/** 기한 지남: 끝난 행사이고 아직 안 보냈는데 발송 기한(sendBy)이 지남 (sendByPassed 는 API 값) */
function isOverdue(row: ThanksSummary) { return row.phase === "after" && row.status !== "sent" && !!row.sendByPassed; }
function rowMeta(row: ThanksSummary) {
  if (row.phase === "before") return `${md(row.eventDate)} 개최 예정`;
  if (!row.attendance.uploaded) return `${md(row.eventDate)} · 참석 명단 없음`;
  return `${md(row.eventDate)} · 참석 ${row.draftCount}명`;
}
/** 순서: 행사일 내림차순 (최근 행사가 위, 행사 전 행사도 날짜대로). 같은 날이면 행사 ID 순 */
function sortEvents(rows: ThanksSummary[]) {
  return [...rows].sort((a, b) => b.eventDate.localeCompare(a.eventDate) || a.eventId.localeCompare(b.eventId));
}
/** 처음 선택: 발송 완료·행사 전이 아닌 행사 중 가장 최근 행사, 없으면 목록 첫 행 (rows 는 sortEvents 결과) */
function defaultEvent(rows: ThanksSummary[]) {
  return rows.find((row) => stageOf(row) !== "sent" && stageOf(row) !== "before") ?? rows[0];
}
function filterRows(rows: ThanksSummary[], filter: StageFilter) { return filter === "all" ? rows : rows.filter((row) => stageOf(row) === filter); }

export function ThankYouMailPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const requestedEventId = searchParams.get("event") ?? "";
  const [list, setList] = useState<Load<ThanksSummary[]>>({ status: "loading" });
  const [details, setDetails] = useState<Record<string, Load<ThanksDetail>>>({});
  const metricFlash = useMetricFlash();
  const [syncs, setSyncs] = useState<Record<string, Load<SurveySync>>>({});
  const [today, setToday] = useState<string | null>(null);
  const [filter, setFilter] = useState<StageFilter>("all");
  const [scheduleByEvent, setScheduleByEvent] = useState<Record<string, Schedule>>({});
  const [editorOpen, setEditorOpen] = useState(false);
  const [surveyManagementOpen, setSurveyManagementOpen] = useState(false);
  const [uploadMode, setUploadMode] = useState<UploadMode | null>(null);
  const [settings, setSettings] = useState<Record<string, Load<ThanksMailSettings>>>({});
  const [settingsDrafts, setSettingsDrafts] = useState<Record<string, SettingsDraft>>({});
  const [syncNotices, setSyncNotices] = useState<Record<string, SyncNotice>>({});
  const [syncBusy, setSyncBusy] = useState(false);
  const [surveyRefresh, setSurveyRefresh] = useState(0);
  const [mailTab, setMailTab] = useState<"content" | "links">("content");
  const [confirmation, setConfirmation] = useState<"immediate" | "scheduled" | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [templates, setTemplates] = useState<Record<string, Load<ThanksTemplate>>>({});
  const [templateDrafts, setTemplateDrafts] = useState<Record<string, ThanksTemplateInput>>({});
  const requested = useRef(new Set<string>());
  const requestedTemplates = useRef(new Set<string>());
  const requestedSyncs = useRef(new Set<string>());
  const requestedSettings = useRef(new Set<string>());
  const autoPulled = useRef(new Set<string>());

  function fetchList() {
    return getThanksList().then((rows) => setList({ status: "ready", data: rows })).catch(() => setList({ status: "error" }));
  }

  useEffect(() => {
    void fetchList();
    getHealth().then((health) => setToday(health.today)).catch(() => setToday(""));
  }, []);

  const sorted = useMemo(() => (list.status === "ready" ? sortEvents(list.data) : []), [list]);
  const eventRows = useMemo(() => sorted.map(eventRowOf), [sorted]);
  // 주소에 ?event= 가 있으면 그 행사, 없으면 defaultEvent
  const eventId = (sorted.find((row) => row.eventId === requestedEventId) ?? defaultEvent(sorted))?.eventId ?? "";

  /** 상세(받는 사람·저장된 제외 목록)를 다시 읽음. 제외 목록은 서버(thanks_exclusions)가 기준 */
  function loadDetail(id: string) {
    return getThanksDetail(id).then((detail) => {
      setDetails((current) => ({ ...current, [id]: { status: "ready", data: detail } }));
      setList((current) => current.status === "ready" ? { status: "ready", data: current.data.map((row) => row.eventId === id ? summaryOf(detail) : row) } : current);
    }).catch(() => {
      requested.current.delete(id);
      setDetails((current) => ({ ...current, [id]: { status: "error" } }));
    });
  }

  function loadTemplate(id: string) {
    requestedTemplates.current.add(id);
    return getThanksTemplate(id).then((template) => applyTemplate(id, template, false)).catch(() => {
      requestedTemplates.current.delete(id);
      setTemplates((current) => ({ ...current, [id]: { status: "error" } }));
    });
  }

  function loadSync(id: string) {
    requestedSyncs.current.add(id);
    return getSurveySync(id).then((sync) => setSyncs((current) => ({ ...current, [id]: { status: "ready", data: sync } }))).catch(() => {
      requestedSyncs.current.delete(id);
      setSyncs((current) => ({ ...current, [id]: { status: "error" } }));
    });
  }

  function loadSettings(id: string) {
    requestedSettings.current.add(id);
    return getThanksSettings(id).then((data) => {
      setSettings((current) => ({ ...current, [id]: { status: "ready", data } }));
      setSettingsDrafts((current) => current[id] ? current : { ...current, [id]: settingsDraftOf(data) });
    }).catch(() => {
      requestedSettings.current.delete(id);
      setSettings((current) => ({ ...current, [id]: { status: "error" } }));
    });
  }

  /** 동기화 (시뮬레이션). auto=true(행사를 열 때 자동)면 새 응답이 있을 때만 안내 */
  function runPull(id: string, auto: boolean) {
    return pullSurveySync(id).then((result) => {
      if (!auto || result.newResponses > 0) setSyncNotices((current) => ({ ...current, [id]: pullNotice(result) }));
      if (auto && result.newResponses > 0) setNotice({ eventId: id, area: "sync", ...pullNotice(result) });
      if (result.newResponses > 0) { setSurveyRefresh((n) => n + 1); void loadDetail(id); void fetchList(); }
      return loadSync(id);
    }).catch((error) => {
      if (!auto) setSyncNotices((current) => ({ ...current, [id]: { tone: "danger", lines: [errorMessage(error)] } }));
    });
  }

  function applyTemplate(id: string, template: ThanksTemplate, syncDraft: boolean) {
    setTemplates((current) => ({ ...current, [id]: { status: "ready", data: template } }));
    setTemplateDrafts((current) => (syncDraft || !current[id] ? { ...current, [id]: templateInput(template) } : current));
  }

  useEffect(() => {
    if (!eventId) return;
    if (!requested.current.has(eventId)) {
      requested.current.add(eventId);
      void loadDetail(eventId);
    }
    if (!requestedTemplates.current.has(eventId)) void loadTemplate(eventId);
    if (!requestedSyncs.current.has(eventId)) void loadSync(eventId);
    if (!requestedSettings.current.has(eventId)) void loadSettings(eventId);
    // 선택한 행사가 바뀔 때만 불러옴 (불러오기 함수는 상태 setter 만 씀)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId]);

  // 자동 동기화: 행사를 고를 때 한 번, 응답 시트가 연결돼 있고 행사가 끝났고 아직 안 보냈으면
  const syncStatus = syncs[eventId]?.status;
  useEffect(() => {
    const row = list.status === "ready" ? list.data.find((item) => item.eventId === eventId) : undefined;
    const sync = syncs[eventId];
    if (!row || sync?.status !== "ready" || autoPulled.current.has(eventId)) return;
    if (!sync.data.connected || row.phase !== "after" || row.status === "sent") return;
    autoPulled.current.add(eventId);
    void runPull(eventId, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, syncStatus]);

  function retryList() { setList({ status: "loading" }); void fetchList(); }

  if (list.status !== "ready") {
    return <div className="mail-page thank-you-page">
      <ThankYouHeader />
      {list.status === "loading" ? <div className="thank-you-layout"><div className="mail-card thank-you-events"><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></div><div className="thank-you-work"><div className="mail-card"><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /></div></div></div> : <LoadError onRetry={retryList} />}
    </div>;
  }

  const found = sorted.find((row) => row.eventId === eventId);
  if (!found) return <div className="mail-page thank-you-page"><ThankYouHeader /><EmptyState message="감사 메일을 보낼 행사가 없습니다. 데이터 관리에서 행사를 먼저 등록해 주세요." /></div>;

  const event: ThanksSummary = found;
  const stage = stageOf(event);
  const overdue = isOverdue(event);
  const detailLoad = details[event.eventId] ?? { status: "loading" as const };
  const detail = detailLoad.status === "ready" ? detailLoad.data : null;
  const recipients = detail?.recipients ?? [];
  const editorRecipients = recipients.map((person) => ({ ...person, key: person.draftId }));
  const excluded = new Set(detail?.exclusions ?? []);
  const included = recipients.filter((person) => !excluded.has(person.email));
  const finalCount = included.length;
  const serverFinalCount = event.draftCount - event.excludedCount;
  const approvalInvalid = recipients.some((person) => person.approvalInvalid);
  const isSent = event.status === "sent";
  const isScheduled = event.status === "scheduled";
  const editLocked = event.status !== "review";
  const defaultSchedule: Schedule = event.scheduledAt ? { date: event.scheduledAt.slice(0, 10), time: event.scheduledAt.slice(11, 16) } : { date: today ? nextDay(today) : "", time: DEFAULT_SCHEDULE_TIME };
  const schedule = scheduleByEvent[event.eventId] ?? defaultSchedule;
  const surveyIncludedCount = included.filter((person) => person.surveyIncluded).length;
  const respondedCount = recipients.filter((person) => !person.surveyIncluded).length;
  const syncLoad = syncs[event.eventId] ?? { status: "loading" as const };
  const templateLoad = templates[event.eventId] ?? { status: "loading" as const };
  const template = templateLoad.status === "ready" ? templateLoad.data : null;
  const templateDraft = templateDrafts[event.eventId] ?? (template ? templateInput(template) : null);
  const savedInput = template ? templateInput(template) : null;
  const textDirty = !!savedInput && !!templateDraft && !sameFields(templateDraft, savedInput, TEXT_FIELDS);
  const settingsLoad = settings[event.eventId] ?? { status: "loading" as const };
  const savedSettings = settingsLoad.status === "ready" ? settingsDraftOf(settingsLoad.data) : null;
  const settingsDraft = settingsDrafts[event.eventId] ?? savedSettings;
  const linksDirty = !!savedSettings && !!settingsDraft && !sameSettings(settingsDraft, savedSettings);
  const templateLocked = editLocked || busy;
  const approvalNotice = notice?.eventId === event.eventId && notice.area === "approval" ? notice : null;
  const templateNotice = notice?.eventId === event.eventId && notice.area === "template" ? notice : null;
  const settingsNotice = notice?.eventId === event.eventId && notice.area === "settings" ? notice : null;
  const summaryNotice = notice?.eventId === event.eventId && (notice.area === "upload" || notice.area === "sync") ? notice : null;
  // 저장된 링크가 비어 있으면 승인·발송을 막음 (서버도 409)
  const linkMissing = !savedSettings ? null : !savedSettings.surveyUrl.trim() ? "설문 링크를 넣어 주세요" : savedSettings.slidesShared && !savedSettings.slidesUrl.trim() ? "발표 자료 링크를 넣어 주세요" : null;
  const canApprove = !!detail && event.status === "review" && !busy && finalCount > 0 && !linkMissing;
  const stageBadges = <><StatusText tone={STAGE_TONE[stage]}>{STAGE_LABEL[stage]}</StatusText>{overdue && <StatusText tone="danger">기한 지남</StatusText>}</>;

  function openLinkSettings() {
    setMailTab("links");
    document.getElementById("thank-you-mail-card")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function selectEvent(id: string) {
    setNotice(null);
    router.replace(`${pathname}?event=${encodeURIComponent(id)}`, { scroll: false });
  }
  /** 칩으로 걸렀을 때 선택된 행사가 목록에서 빠지면 걸러진 목록의 첫 행을 선택 */
  function changeFilter(next: StageFilter) {
    setFilter(next);
    const visible = filterRows(sorted, next);
    if (visible.length && !visible.some((row) => row.eventId === event.eventId)) selectEvent(visible[0].eventId);
  }
  /** [메일 내용] 탭에서 적용만 하고 저장 안 한 문안을 저장된 값으로 되돌림 (링크 칸은 그대로) */
  function discardText() {
    if (!templateDraft || !savedInput) return;
    setTemplateDrafts((current) => ({ ...current, [event.eventId]: { ...templateDraft, subjectTemplate: savedInput.subjectTemplate, bodyTemplate: savedInput.bodyTemplate, surveyAskBlock: savedInput.surveyAskBlock } }));
  }
  function editTemplate(field: ThanksTemplateField, value: string) {
    if (!templateDraft) return;
    setTemplateDrafts((current) => ({ ...current, [event.eventId]: { ...templateDraft, [field]: value } }));
  }
  function retryDetail() {
    const id = event.eventId;
    setDetails((current) => ({ ...current, [id]: { status: "loading" } }));
    requested.current.add(id);
    void loadDetail(id);
  }
  function retryTemplate() { setTemplates((current) => ({ ...current, [event.eventId]: { status: "loading" } })); void loadTemplate(event.eventId); }
  function retrySync() { setSyncs((current) => ({ ...current, [event.eventId]: { status: "loading" } })); void loadSync(event.eventId); }
  function retrySettings() { setSettings((current) => ({ ...current, [event.eventId]: { status: "loading" } })); void loadSettings(event.eventId); }
  function editSettings(patch: Partial<SettingsDraft>) {
    if (!settingsDraft) return;
    setSettingsDrafts((current) => ({ ...current, [event.eventId]: { ...settingsDraft, ...patch } }));
  }

  function discardSettings() { if (savedSettings) setSettingsDrafts((current) => ({ ...current, [event.eventId]: savedSettings })); }

  async function saveSettings() {
    if (busy || !settingsDraft) return;
    const id = event.eventId;
    setBusy(true);
    try {
      const result = await saveThanksSettings(id, { surveyUrl: settingsDraft.surveyUrl.trim(), slidesUrl: settingsDraft.slidesUrl.trim(), slidesShared: settingsDraft.slidesShared, unsharedReason: settingsDraft.slidesShared ? null : settingsDraft.unsharedReason });
      setSettings((current) => ({ ...current, [id]: { status: "ready", data: result } }));
      setSettingsDrafts((current) => ({ ...current, [id]: settingsDraftOf(result) }));
      const lines = [`설정을 저장했어요 · 초안 ${event.draftCount}명분을 다시 만들었어요${result.invalidatedCount ? ` · 재승인 필요 ${result.invalidatedCount}명` : ""}.`, ...result.warnings.map((warning) => `글쓰기 기준: ${warning}`)];
      setNotice({ eventId: id, area: "settings", tone: result.invalidatedCount || result.warnings.length ? "warning" : "complete", lines });
      await Promise.all([loadTemplate(id), loadDetail(id), fetchList()]);
    } catch (error) {
      setNotice({ eventId: id, area: "settings", tone: "danger", lines: [errorMessage(error)] });
    } finally {
      setBusy(false);
    }
  }

  async function connectSync(sheetUrl: string) {
    const id = event.eventId;
    setSyncBusy(true);
    try {
      const data = await saveSurveySync(id, { connected: true, sheetUrl });
      setSyncs((current) => ({ ...current, [id]: { status: "ready", data } }));
      setSyncNotices((current) => ({ ...current, [id]: { tone: "complete", lines: ["응답 시트를 연결했어요. [동기화]를 눌러 주세요."] } }));
    } catch (error) {
      setSyncNotices((current) => ({ ...current, [id]: { tone: "danger", lines: [errorMessage(error)] } }));
    } finally {
      setSyncBusy(false);
    }
  }

  async function disconnectSync() {
    if (!window.confirm("응답 시트 연결을 끊을까요? 이미 가져온 응답은 그대로 남아요.")) return;
    const id = event.eventId;
    const current = syncs[id];
    setSyncBusy(true);
    try {
      const data = await saveSurveySync(id, { connected: false, sheetUrl: current?.status === "ready" ? current.data.sheetUrl : null });
      setSyncs((all) => ({ ...all, [id]: { status: "ready", data } }));
      setSyncNotices((all) => { const next = { ...all }; delete next[id]; return next; });
    } catch (error) {
      setSyncNotices((all) => ({ ...all, [id]: { tone: "danger", lines: [errorMessage(error)] } }));
    } finally {
      setSyncBusy(false);
    }
  }

  async function pullNow() {
    setSyncBusy(true);
    await runPull(event.eventId, false);
    setSyncBusy(false);
  }

  async function changeTemplate(kind: "save" | "reset") {
    if (busy || !templateDraft) return;
    if (kind === "reset" && !window.confirm("기본 문안으로 복원할까요? 이 행사용으로 저장한 문안이 지워지고 초안 전체가 다시 만들어져요. (자료·설문 링크는 그대로)")) return;
    if (kind === "save" && !templateDraft.bodyTemplate.includes("{이름}") && !window.confirm("이름이 메일에 들어가지 않아요. 그대로 저장할까요?")) return;
    const id = event.eventId;
    setBusy(true);
    try {
      const result: ThanksTemplateSaveResult = kind === "save" ? await saveThanksTemplate(id, templateDraft) : await resetThanksTemplate(id);
      applyTemplate(id, result, true);
      const lines = [kind === "save" ? `문안을 저장하고 초안 ${event.draftCount}명분을 다시 만들었어요.` : "기본 문안으로 복원하고 초안을 다시 만들었어요."];
      if (result.invalidatedCount > 0) lines.push(`재승인 필요 ${result.invalidatedCount}명 · 승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요.`);
      lines.push(...result.warnings.map((warning) => `글쓰기 기준: ${warning}`));
      setNotice({ eventId: id, area: "template", tone: result.invalidatedCount > 0 || result.warnings.length ? "warning" : "complete", lines });
    } catch (error) {
      setNotice({ eventId: id, area: "template", tone: "danger", lines: [errorMessage(error).replaceAll("자리 표시", "자동 입력 항목")] });
    } finally {
      await loadDetail(id);
      setBusy(false);
    }
  }

  /** 발송 대상 편집 [적용]: 제외 목록을 바로 저장 (PUT /thanks/{id}/exclusions). 실패하면 창에 오류를 보여 주도록 던짐 */
  async function applyExclusions(next: Set<string>) {
    const id = event.eventId;
    await saveThanksExclusions(id, [...next]);
    await Promise.all([loadDetail(id), fetchList()]);
    setEditorOpen(false);
    // 완료 안내 없이 바뀐 숫자 상자만 강조 (실패하면 창 안에 오류)
    const nextIncluded = recipients.filter((person) => !next.has(person.email));
    metricFlash.flash({ excluded: excluded.size, survey: surveyIncludedCount, final: finalCount },
      { excluded: next.size, survey: nextIncluded.filter((person) => person.surveyIncluded).length, final: nextIncluded.length });
  }

  function setSchedule(patch: Partial<Schedule>) { setScheduleByEvent((current) => ({ ...current, [event.eventId]: { ...schedule, ...patch } })); }

  function requestConfirmation(type: "immediate" | "scheduled") {
    if (type === "scheduled" && (!schedule.date || !schedule.time)) { setNotice({ eventId: event.eventId, area: "approval", tone: "danger", lines: ["발송 일시(날짜와 시간)를 골라 주세요."] }); return; }
    setConfirmation(type);
  }

  async function approve(mode: "now" | "scheduled") {
    if (busy) return;
    const id = event.eventId;
    setBusy(true);
    try {
      const result = await approveThanks(id, { mode, scheduledAt: mode === "scheduled" ? `${schedule.date} ${schedule.time}` : undefined });
      const done = mode === "now" ? `발송 처리했어요 · ${shortTime(result.sentAt)} · ${result.draftCount - result.excludedCount}명 (실제 메일은 보내지 않고 상태만 기록)` : `예약 발송을 걸었어요 · ${shortTime(result.scheduledAt)} · ${result.draftCount - result.excludedCount}명`;
      setNotice({ eventId: id, area: "approval", tone: result.warnings.length ? "warning" : "complete", lines: [done, ...result.warnings] });
      await loadDetail(id);
    } catch (error) {
      setNotice({ eventId: id, area: "approval", tone: "danger", lines: [errorMessage(error)] });
      await loadDetail(id);
    } finally {
      setBusy(false);
      setConfirmation(null);
    }
  }

  async function cancel() {
    if (busy) return;
    const id = event.eventId;
    setBusy(true);
    try {
      await cancelThanks(id);
      setNotice({ eventId: id, area: "approval", tone: "complete", lines: ["예약 발송을 취소했어요. 문안과 대상을 고친 뒤 다시 [예약 발송] 또는 [지금 발송]을 눌러 주세요."] });
    } catch (error) {
      setNotice({ eventId: id, area: "approval", tone: "danger", lines: [errorMessage(error)] });
    } finally {
      await loadDetail(id);
      setBusy(false);
    }
  }

  async function afterUpload(id: string, { attendance, survey, surveyError }: UploadResult) {
    setUploadMode(null);
    setSurveyRefresh((n) => n + 1);
    if (!attendance) {
      if (survey) setSyncNotices((current) => ({ ...current, [id]: { tone: survey.invalidatedCount ? "warning" : "complete", lines: [`응답 파일을 올렸어요 · 새 응답 ${survey.newResponses}건 · 설문 요청이 빠진 사람 ${survey.surveyAskRemoved}명 · 승인 무효 ${survey.invalidatedCount}명`, ...survey.warnings, ...survey.autoAnalysis.lines] } }));
      await Promise.all([fetchList(), loadDetail(id), loadSync(id)]);
      return;
    }
    const d = attendance.drafts;
    const changes = [d.created && `초안 ${d.created}명분이 만들어졌어요`, d.updated && `${d.updated}명분이 바뀌었어요`, d.removed && `명단에서 빠진 ${d.removed}명분을 지웠어요`].filter(Boolean);
    const lines = [`참석 명단을 저장했어요 · ${changes.length ? changes.join(" · ") : "초안은 그대로예요"}.`];
    if (d.invalidated) lines.push(`재승인 필요 ${d.invalidated}명 · 승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요.`);
    if (survey) lines.push(`만족도 설문 응답 ${survey.newResponses}건을 넣었어요${survey.surveyAskRemoved ? ` · 설문 요청이 빠진 사람 ${survey.surveyAskRemoved}명` : ""}.`);
    if (surveyError) lines.push(`만족도 설문 응답은 저장하지 못했어요: ${surveyError}`);
    lines.push(...attendance.warnings);
    lines.push(...new Set([...attendance.autoAnalysis.lines, ...(survey?.autoAnalysis.lines ?? [])]));
    setNotice({ eventId: id, area: "upload", tone: surveyError ? "warning" : "complete", lines });
    await Promise.all([fetchList(), loadDetail(id), loadSync(id)]);
  }

  const surveyLine = syncLoad.status === "ready"
    ? <>만족도 설문 응답 <strong>{syncLoad.data.responseCount}</strong>건 · 이메일 확인 <strong>{respondedCount}</strong>명 → 설문 요청 미포함</>
    : syncLoad.status === "loading" ? "만족도 설문 응답 수를 불러오는 중…" : null;
  // 회색 줄 전체가 [만족도 설문 관리] 창을 여는 버튼. 끝의 "만족도 설문 관리 ›" 는 맞춤 메일 "맞춤 메일로 이어가기 ›" 와 같은 text-button 모양
  const syncSummary = <button type="button" className="thank-you-sync-summary" onClick={() => setSurveyManagementOpen(true)}>
    {syncLoad.status === "ready" ? (syncLoad.data.connected
      ? <span>응답 {syncLoad.data.responseCount}건 · {syncLoad.data.lastSyncedAt ? `${mdTime(syncLoad.data.lastSyncedAt)} 동기화됨` : "아직 동기화 안 함"}</span>
      : <span>응답 시트 연결 안 됨</span>) : syncLoad.status === "loading" ? <span>응답 시트 상태를 불러오는 중…</span> : <span>응답 시트 상태를 불러오지 못했어요</span>}
    <span className="text-button thank-you-sync-open">만족도 설문 관리 ›</span>
  </button>;
  const lockBand = isScheduled && event.scheduledAt
    ? `${koDateTime(event.scheduledAt)}에 ${serverFinalCount}명에게 발송돼요. 문안이나 대상을 고치려면 승인을 취소하세요.`
    : isSent ? "발송된 메일은 고칠 수 없어요." : null;
  const personalMailDays = event.personalMailDeadline ? daysBetween(event.eventDate, event.personalMailDeadline) : null;

  const syncBox = <SurveySyncBox compact sync={syncLoad} status={event.status} busy={syncBusy} notice={syncNotices[event.eventId] ?? null} onConnect={connectSync} onDisconnect={disconnectSync} onPull={pullNow} onRetry={retrySync} onUploadFile={() => setUploadMode("survey")} />;

  let work: React.ReactNode;
  if (stage === "before") {
    work = <section className="mail-card thank-you-stage-card">
      <div className="thank-you-summary-head"><h2>{event.eventName}</h2>{stageBadges}</div>
      <div className="thank-you-stage-box">
        <span className="thank-you-stage-icon is-muted" aria-hidden="true"><CalendarDays size={22} /></span>
        <strong>{md(event.eventDate)} 개최 예정</strong>
        <p>행사가 끝나면<br />참석 명단과 설문 응답을 업로드해 주세요.</p>
        <StageSteps current={0} />
      </div>
    </section>;
  } else if (stage === "draft") {
    work = <section className="mail-card thank-you-stage-card">
      <div className="thank-you-summary-head"><h2>{event.eventName}</h2>{stageBadges}</div>
      <div className="thank-you-stage-box">
        <span className="thank-you-stage-icon is-accent" aria-hidden="true"><Upload size={22} /></span>
        <strong>{event.attendance.uploaded ? "참석으로 표시된 참가자가 없어요" : "참석 명단을 업로드해 주세요"}</strong>
        <p>{event.attendance.uploaded ? <>업로드한 명단에서 출석한 사람을 찾지 못했어요.<br />명단을 확인해 다시 업로드해 주세요.</> : <>명단을 업로드하면 받는 사람과<br />메일 초안이 자동으로 만들어져요.</>}</p>
        {overdue && event.sendBy && <p className="thank-you-danger-text">발송 기한({mdTime(event.sendBy)})이 지났어요.</p>}
        <button className="primary-button" type="button" onClick={() => setUploadMode("all")}><Upload size={15} /> 참석 명단 업로드</button>
        <Link className="text-button" href="/data/people">여러 행사를 한꺼번에 업로드하려면 데이터 관리 › 참가자</Link>
        <StageSteps current={1} />
      </div>
    </section>;
  } else if (detailLoad.status !== "ready") {
    work = <section className="mail-card">{detailLoad.status === "loading" ? <><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></> : <LoadError onRetry={retryDetail} />}</section>;
  } else {
    work = <>
      <section className="mail-card thank-you-summary">
        {summaryNotice && <NoticeBanner notice={summaryNotice} />}
        {approvalInvalid && <div className="info-banner"><AlertTriangle size={16} /><span>승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요 (재승인 필요 {recipients.filter((person) => person.approvalInvalid).length}명)</span></div>}
        <div className="thank-you-summary-head"><h2>{event.eventName}</h2>{stageBadges}</div>
        <dl className="thank-you-facts"><div><dt>개최</dt><dd>{md(event.eventDate)}</dd></div><div><dt>참석</dt><dd>{event.draftCount}명</dd></div><div><dt>발송 기한</dt><dd>{mdTime(event.sendBy)}</dd></div></dl>
        <div className="recipient-summary-grid"><Metric label="기본 대상" value={`${recipients.length}명`} /><Metric label="제외" value={`${excluded.size}명`} flash={metricFlash.flashing("excluded")} /><Metric label="설문 요청" value={`${surveyIncludedCount}명`} flash={metricFlash.flashing("survey")} /><Metric label="최종 발송" value={`${finalCount}명`} accent flash={metricFlash.flashing("final")} /></div>
      </section>

      <div className="thank-you-guide">
        <span>{surveyLine ?? <>만족도 설문 응답 수를 불러오지 못했어요. <button className="text-button" type="button" onClick={retrySync}>다시 시도하기</button></>}</span>
        <div className="thank-you-guide-actions">
          <button className="secondary-button" type="button" onClick={() => setEditorOpen(true)} disabled={recipients.length === 0}>{editLocked ? <><Users size={15} /> 대상 보기</> : <><Settings2 size={15} /> 대상 편집</>}</button>
          <button className="secondary-button" type="button" onClick={() => setSurveyManagementOpen(true)}><ClipboardList size={14} /> 만족도 설문 관리</button>
        </div>
      </div>

      <section className="mail-card thank-you-mail-card" id="thank-you-mail-card">
        {templateNotice && <NoticeBanner notice={templateNotice} />}
        {settingsNotice && <NoticeBanner notice={settingsNotice} />}
        <div className="card-heading"><div className="thank-you-card-title"><h2>메일 내용</h2>{textDirty && <StatusText tone="warning">저장 안 됨</StatusText>}</div><StatusText tone="muted">{template?.customized ? `이 행사용 문안${template.updatedAt ? ` · ${shortTime(template.updatedAt)} 저장` : ""}` : "기본 문안"}</StatusText></div>
        {lockBand && <div className="info-banner muted-banner thank-you-lock-band"><Lock size={15} /><span>{lockBand}</span></div>}
        <div className="mail-tabs" role="tablist"><button className={mailTab === "content" ? "active" : ""} role="tab" aria-selected={mailTab === "content"} onClick={() => setMailTab("content")} type="button">메일 내용{textDirty ? " •" : ""}</button><button className={mailTab === "links" ? "active" : ""} role="tab" aria-selected={mailTab === "links"} onClick={() => setMailTab("links")} type="button">자료·설문 링크{linksDirty ? " •" : ""}</button></div>
        {!template || !templateDraft ? (templateLoad.status === "error" ? <LoadError onRetry={retryTemplate} /> : <span className="skeleton skeleton-line" />) : mailTab === "content" ? <>
          <MailContentPreview key={event.eventId} template={template} draft={templateDraft} recipients={recipients} excluded={excluded} event={event} locked={templateLocked} textDirty={textDirty} onChange={editTemplate} />
          <div className="thank-you-card-actions">{template.customized && <button className="text-button" type="button" onClick={() => changeTemplate("reset")} disabled={templateLocked}><RotateCcw size={14} /> 기본 문안 복원</button>}<span className="thank-you-actions-spacer" />{textDirty && <button className="secondary-button" type="button" onClick={discardText} disabled={busy}>취소</button>}<button className="primary-button" type="button" onClick={() => changeTemplate("save")} disabled={templateLocked || !textDirty}><Save size={15} /> 저장</button></div>
        </> : <>
          {settingsLoad.status === "error" ? <LoadError onRetry={retrySettings} /> : !settingsDraft ? <span className="skeleton skeleton-line" /> : <MailSettingsForm template={template} draft={settingsDraft} dirty={linksDirty} locked={editLocked} busy={busy} syncSummary={syncSummary} onChange={editSettings} onCancel={discardSettings} onSave={saveSettings} />}
        </>}
      </section>

      <section className="thank-you-approval-bar" aria-label="발송 승인">
        {approvalNotice && <NoticeBanner notice={approvalNotice} />}
        {linkMissing && event.status === "review" && <div className="info-banner thank-you-link-missing"><AlertTriangle size={16} /><span>{linkMissing}</span><button className="text-button" type="button" onClick={openLinkSettings}>자료·설문 링크 ›</button></div>}
        {event.status === "review" ? <>
          <div className="thank-you-bar-row">
            <div className="thank-you-bar-count"><strong>최종 발송 {finalCount}명</strong>{overdue && <span className="thank-you-danger-text thank-you-bar-alert"><span className="history-icon thank-you-alert-icon" aria-hidden="true"><AlertCircle size={16} /></span><span>발송 기한({md(event.sendBy)})이 지났어요<br />확인 후 바로 보내 주세요</span></span>}</div>
            <div className="thank-you-bar-schedule"><span className="thank-you-bar-label" id="send-at-label">발송 일시</span><div className="thank-you-bar-inputs" role="group" aria-labelledby="send-at-label"><DatePicker value={schedule.date} onChange={(date) => setSchedule({ date })} clearable={false} calendarIcon ariaLabel="발송 날짜" /><TimeSelect value={schedule.time} onChange={(time) => setSchedule({ time })} /></div></div>
            <div className="thank-you-bar-actions"><button className="secondary-button" type="button" onClick={() => requestConfirmation("immediate")} disabled={!canApprove}><Send size={15} /> 지금 발송</button><button className="primary-button" type="button" onClick={() => requestConfirmation("scheduled")} disabled={!canApprove}><CalendarCheck size={15} /> 예약 발송</button></div>
          </div>
          {today === "" && <p className="thank-you-bar-note">기준일을 불러오지 못해 발송 날짜를 직접 골라 주세요.</p>}
        </> : isScheduled ? <div className="thank-you-bar-row">
          <div className="thank-you-bar-count"><strong>{mdTime(event.scheduledAt)} 발송 예정 · {serverFinalCount}명</strong></div>
          <div className="thank-you-bar-actions"><button className="secondary-button" type="button" onClick={cancel} disabled={busy}>승인 취소</button></div>
        </div> : <>
          <div className="thank-you-bar-row">
            <dl className="thank-you-bar-facts"><div><dt>발송 일시</dt><dd>{mdTime(event.sentAt)}</dd></div><div><dt>받는 사람</dt><dd>{serverFinalCount}명</dd></div></dl>
            <div className="thank-you-bar-actions"><button className="secondary-button" type="button" disabled><Send size={15} /> 지금 발송</button><button className="primary-button" type="button" disabled><CalendarCheck size={15} /> 예약 발송</button></div>
          </div>
          {event.personalMailDeadline && <p className="thank-you-bar-next"><span>다음 할 일: 행사 후 {personalMailDays}일 안에 맞춤 메일 (기한 {md(event.personalMailDeadline)})</span><Link className="text-button" href="/follow-up/personal-mail">맞춤 메일로 이어가기 ›</Link></p>}
        </>}
      </section>

      <details className="mail-card thank-you-history" key={`history-${event.eventId}-${event.status}`} open={isSent}>
        <summary>발송 이력{!isSent && <span>없음</span>}</summary>
        <div className="history-list">{isSent ? <div className="history-row"><span className="history-icon"><History size={16} /></span><span className="history-line">{event.sentSource === "record" ? md(event.sentAt) : mdTime(event.sentAt)} · {serverFinalCount}명 발송 · 제외 {event.excludedCount}명{event.approvedBy ? ` · 승인 ${event.approvedBy}` : ""}</span></div> : <EmptyState message="아직 발송된 감사 메일이 없습니다." />}</div>
      </details>
    </>;
  }

  return <div className="mail-page thank-you-page">
    <ThankYouHeader />
    <div className="thank-you-layout">
      <EventList rows={eventRows} selectedId={event.eventId} filter={filter} onFilter={changeFilter} onSelect={selectEvent} />
      <div className="thank-you-work">
        {work}
      </div>
    </div>

    {editorOpen && detail && <RecipientEditorDialog eventName={event.eventName} recipients={editorRecipients} extraMetric={SURVEY_METRIC} columns={EDITOR_COLUMNS} initialExcluded={excluded} readOnly={editLocked} readOnlyReason={isSent ? "발송 완료(보기 전용)" : "발송 예정(보기 전용 · 고치려면 승인 취소)"} onClose={() => setEditorOpen(false)} onApply={applyExclusions} onReupload={editLocked ? undefined : () => { setEditorOpen(false); setUploadMode("replace"); }} />}
    {surveyManagementOpen && <SurveyManagementModal eventId={event.eventId} eventName={event.eventName} eventDate={event.eventDate} syncSlot={syncBox} refreshKey={surveyRefresh} onClose={() => setSurveyManagementOpen(false)} />}
    {uploadMode && <UploadDialog event={event} mode={uploadMode} onClose={() => setUploadMode(null)} onSaved={(result) => afterUpload(event.eventId, result)} />}
    {confirmation && <SendConfirmationDialog type={confirmation} mailName="감사 메일" notes={event.status === "scheduled" && <p className="send-confirm-warning">현재 예약 발송은 즉시 발송으로 대체됩니다.</p>} count={finalCount} schedule={schedule} busy={busy} onClose={() => setConfirmation(null)} onConfirm={() => approve(confirmation === "immediate" ? "now" : "scheduled")} />}
  </div>;
}

const APPROVAL_LABEL: Record<ThanksApprovalStatus, string> = { none: "미승인", scheduled: "예약", sent: "발송", excluded: "제외" };

type EditorRecipient = ThanksRecipient & { key: string };
const SURVEY_METRIC = { label: "설문 요청 포함", count: (included: EditorRecipient[]) => included.filter((person) => person.surveyIncluded).length };
const EDITOR_COLUMNS = [
  { label: "설문 요청", cell: (person: EditorRecipient) => <span className={`survey-dot ${person.surveyIncluded ? "unanswered" : "answered"}`}>{person.surveyIncluded ? "포함" : "미포함"}</span> },
  { label: "승인 상태", cell: (person: EditorRecipient) => <>{APPROVAL_LABEL[person.approvalStatus]}{person.approvalInvalid ? " · 재승인 필요" : ""}</> },
];
function eventRowOf(row: ThanksSummary): EventRow { return { eventId: row.eventId, eventName: row.eventName, stage: stageOf(row), overdue: isOverdue(row), meta: rowMeta(row) }; }

function summaryOf(detail: ThanksDetail): ThanksSummary {
  const { recipients, ...summary } = detail;
  void recipients;
  return summary;
}





function ThankYouHeader() {
  return <PageHeader href="/follow-up/thank-you" description="행사 참가자에게 감사 인사와 행사 관련 안내를 전달합니다." badge="발송 시뮬레이션" />;
}

function Fact({ label, value }: { label: string; value: string }) { return <div className="fact"><span>{label}</span><strong>{value}</strong></div>; }

/** 단계 칩: 지난 단계 초록 ✓, 지금 단계 파랑, 나머지 회색 */
function StageSteps({ current }: { current: number }) {
  return <ol className="thank-you-steps" aria-label="진행 단계">{STEPS.map((step, index) => <li key={step} className={index < current ? "done" : index === current ? "current" : ""} aria-current={index === current ? "step" : undefined}>
    {index > 0 && <ChevronRight size={14} aria-hidden="true" className="thank-you-step-sep" />}
    <span>{index < current && <Check size={13} aria-hidden="true" />}{step}</span>
  </li>)}</ol>;
}

// ---- 행사 자료 업로드 (참석 명단 필수 · 설문 응답 선택) ----

type FilePick<P> = { file: File; status: "loading" } | { file: File; status: "ready"; preview: P } | { file: File; status: "error"; message: string };

/** 파일 칸 (점선 상자). invalid 가 있으면 같은 자리를 붉은 점선 오류 칸으로 바꿔 이유 + [다른 파일 선택] + 파일명을 보여 줌 (끌어 놓기도 그대로 됨) */
function FileDrop({ label, disabled, onFile, invalid }: { label: string; disabled: boolean; onFile: (file: File) => void; invalid?: { title: string; fileName: string; reason: React.ReactNode } }) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const open = () => { if (!disabled) inputRef.current?.click(); };
  const dropProps = {
    onDragEnter: (e: React.DragEvent) => { e.preventDefault(); if (!disabled) setDragging(true); }, onDragOver: (e: React.DragEvent) => e.preventDefault(), onDragLeave: () => setDragging(false),
    onDrop: (e: React.DragEvent) => { e.preventDefault(); setDragging(false); const file = e.dataTransfer.files[0]; if (file && !disabled) onFile(file); },
  };
  const input = <input ref={inputRef} type="file" accept=".xlsx" aria-label={`${label} 파일 선택`} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) onFile(file); }} />;
  if (invalid) {
    return <div className={`registration-dropzone upload-drop is-invalid${dragging ? " dragging" : ""}`} role="alert" {...dropProps}>
      <strong className="upload-invalid-title"><AlertTriangle size={16} aria-hidden="true" /> {invalid.title}</strong>
      <div className="upload-invalid-reason">{invalid.reason}</div>
      <button className="secondary-button" type="button" onClick={open} disabled={disabled}><Upload size={15} /> 다른 파일 선택</button>
      <em>{invalid.fileName}</em>
      {input}
    </div>;
  }
  return <div className={`registration-dropzone upload-drop${dragging ? " dragging" : ""}`} role="button" tabIndex={disabled ? -1 : 0} aria-disabled={disabled} aria-label={`${label} 파일 선택`} onClick={open}
    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } }} {...dropProps}>
    <Upload size={20} aria-hidden="true" />
    <span>파일을 끌어 놓거나 <b className="upload-drop-pick">파일 선택</b></span>
    <em>저장하기 전에 내용을 먼저 확인해요</em>
    {input}
  </div>;
}

function UploadMessages({ errors, warnings }: { errors: string[]; warnings: string[] }) {
  if (!errors.length && !warnings.length) return <p className="upload-ok"><StatusText tone="complete">확인 완료</StatusText> 오류·경고가 없어요.</p>;
  return <ul className="upload-messages">{errors.map((line) => <li key={`e-${line}`}><StatusText tone="danger">오류</StatusText><span>{line}</span></li>)}{warnings.map((line) => <li key={`w-${line}`}><StatusText tone="warning">확인</StatusText><span>{line}</span></li>)}</ul>;
}

function AttendanceResult({ preview }: { preview: AttendancePreview }) {
  return <>
    <div className="upload-facts"><Fact label="행 수" value={`${preview.rowCount}행`} /><Fact label="저장할 행" value={`${preview.validRows}행`} /><Fact label="출석" value={`${preview.attendedCount}명`} /><Fact label="수신 동의" value={`${preview.consentCount}명`} /><Fact label="처음 보는 참가자" value={`${preview.newPeople}명`} /></div>
    <UploadMessages errors={preview.errors} warnings={preview.warnings} />
    <ColumnTable preview={preview} />
  </>;
}

/** 열 변환 결과 표 (항상 접힌 채 시작): 원래 열 → 바뀐 이름 · ✓. 변환 못 한 열만 빨간 줄, 쓰지 않는 열은 회색 */
function ColumnTable({ preview }: { preview: AttendancePreview }) {
  const entries = Object.entries(preview.columns);
  const failed = entries.filter(([, field]) => !field).length;
  return <details className="upload-columns">
    <summary>열 변환 결과 ({entries.length}개 열 · 변환 못 함 {failed}개)</summary>
    <table className="upload-column-table"><thead><tr><th>원래 열</th><th aria-label="바뀜" /><th>바뀐 이름</th><th aria-label="결과" /></tr></thead><tbody>
      {entries.map(([column, field]) => <tr key={column} className={!field ? "is-failed" : field === "(무시)" ? "is-ignored" : ""}>
        <td>{column}</td><td aria-hidden="true">→</td>
        <td>{field === "(무시)" ? "쓰지 않음" : field ? COLUMN_LABEL[field] ?? field : "변환 못 함"}</td>
        <td>{field && field !== "(무시)" ? <Check size={14} aria-label="변환됨" /> : !field ? <X size={14} aria-label="변환 못 함" /> : null}</td>
      </tr>)}
    </tbody></table>
  </details>;
}

const COLUMN_LABEL: Record<string, string> = { name: "이름", company: "회사", title: "직함", email: "이메일", pre_question: "사전 질문", attended: "출석", consent: "수신 동의", note: "비고" };

function SurveyResult({ preview }: { preview: SurveyFilePreview }) {
  return <>
    <div className="upload-facts"><Fact label="이 행사 응답" value={`${preview.eventRows}건`} /><Fact label="새 응답" value={`${preview.newRows}건`} /><Fact label="이미 있는 응답" value={`${preview.duplicateRows}건`} /><Fact label="참가자 연결" value={`${preview.linkedAttendees}명`} /></div>
    <UploadMessages errors={preview.errors} warnings={preview.warnings} />
  </>;
}

/** 저장을 막는 오류(읽기 실패, canSave=false: 필수 열 없음·다른 행사 파일·저장할 행 없음 등)는 전부 파일 칸 자리의 붉은 점선 오류 칸 하나로.
 *  저장되는 주의(warnings)는 주황 "확인" 목록 그대로 (오류 칸이 있으면 숨김). invalid 로 그 종류 파일만의 제목·이유·덧붙일 내용을 바꿀 수 있음 */
type Checked = { canSave: boolean; errors: string[]; warnings: string[] };
type InvalidSpec<P> = { titleOf?: (preview: P) => string | null; reasonOf?: (preview: P) => React.ReactNode | null; extra?: (preview: P) => React.ReactNode };

/** 필수 열 없음 줄과 겹치는 "… 열을 찾지 못했어요." 오류(backend/app/uploads.py 문구)는 뺀 나머지 */
function otherErrors(errors: string[]) { return errors.filter((line) => !line.endsWith("열을 찾지 못했어요.")); }

function ErrorLines({ lines }: { lines: string[] }) {
  return lines.length === 1 ? <p>{lines[0]}</p> : <ul>{lines.map((line) => <li key={line}>{line}</li>)}</ul>;
}

function UploadSection<P extends Checked>({ title, required, hint, pick, disabled, onFile, onClear, render, invalid }: { title: string; required: boolean; hint: string; pick: FilePick<P> | null; disabled: boolean; onFile: (file: File) => void; onClear: () => void; render: (preview: P) => React.ReactNode; invalid?: InvalidSpec<P> }) {
  const head = <div className="upload-section-head"><strong>{title}</strong><StatusText tone={required ? "warning" : "muted"}>{required ? "필수" : "선택"}</StatusText></div>;
  const blocked = pick?.status === "error" ? { title: "이 파일을 읽지 못했어요", reason: <p>{pick.message}</p> }
    : pick?.status === "ready" && !pick.preview.canSave ? { title: invalid?.titleOf?.(pick.preview) ?? "이 파일은 저장할 수 없어요", reason: invalid?.reasonOf?.(pick.preview) ?? <ErrorLines lines={pick.preview.errors} /> }
    : null;
  if (pick && blocked) {
    return <section className="upload-section">
      {head}
      <FileDrop label={title} disabled={disabled} onFile={onFile} invalid={{ title: blocked.title, fileName: pick.file.name, reason: blocked.reason }} />
      {pick.status === "ready" && invalid?.extra?.(pick.preview)}
    </section>;
  }
  return <section className="upload-section">
    {head}
    <p className="form-help">{hint}</p>
    {!pick ? <FileDrop label={title} disabled={disabled} onFile={onFile} /> : <div className="upload-picked">
      <div className="upload-file-row"><strong>{pick.file.name}</strong><button className="text-button" type="button" onClick={onClear} disabled={disabled}>다른 파일 선택</button></div>
      {pick.status === "loading" ? <><span className="skeleton skeleton-line" /><p className="form-help">파일 내용을 확인하는 중…</p></> : pick.status === "ready" ? render(pick.preview) : null}
    </div>}
  </section>;
}

type UploadResult = { attendance?: AttendanceSaveResult; survey?: SurveyFileSaveResult; surveyError?: string };

/** mode="all": 참석 명단(필수) + 설문 응답(선택), mode="replace": 같은 구성이지만 대상 편집의 [참석 명단 수정]으로 연 창,
 *  mode="survey": 설문 응답 파일만 (응답 시트 줄의 "파일 업로드") */
function UploadDialog({ event, mode, onClose, onSaved }: { event: ThanksSummary; mode: UploadMode; onClose: () => void; onSaved: (result: UploadResult) => void }) {
  const [attendance, setAttendance] = useState<FilePick<AttendancePreview> | null>(null);
  const [survey, setSurvey] = useState<FilePick<SurveyFilePreview> | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);

  function pickAttendance(file: File) {
    setSaveError("");
    setAttendance({ file, status: "loading" });
    previewAttendance(event.eventId, file)
      .then((preview) => setAttendance((current) => current?.file === file ? { file, status: "ready", preview } : current))
      .catch((error) => setAttendance((current) => current?.file === file ? { file, status: "error", message: errorMessage(error) } : current));
  }
  function pickSurvey(file: File) {
    setSaveError("");
    setSurvey({ file, status: "loading" });
    previewSurveyFile(event.eventId, file)
      .then((preview) => setSurvey((current) => current?.file === file ? { file, status: "ready", preview } : current))
      .catch((error) => setSurvey((current) => current?.file === file ? { file, status: "error", message: errorMessage(error) } : current));
  }

  const surveyOnly = mode === "survey";
  const attendanceOk = surveyOnly || (attendance?.status === "ready" && attendance.preview.canSave);
  const surveyOk = surveyOnly ? survey?.status === "ready" && survey.preview.canSave : !survey || (survey.status === "ready" && survey.preview.canSave);
  const canSave = attendanceOk && surveyOk && !saving;

  async function save() {
    if (!canSave) return;
    setSaving(true);
    setSaveError("");
    if (surveyOnly) {
      if (survey?.status !== "ready") return;
      try { onSaved({ survey: await saveSurveyFile(event.eventId, survey.file) }); } catch (error) { setSaveError(errorMessage(error)); }
      setSaving(false);
      return;
    }
    if (attendance?.status !== "ready") return;
    let attendanceResult: AttendanceSaveResult;
    try {
      attendanceResult = await saveAttendance(event.eventId, attendance.file);
    } catch (error) {
      setSaveError(errorMessage(error));
      setSaving(false);
      return;
    }
    let surveyResult: SurveyFileSaveResult | undefined;
    let surveyError: string | undefined;
    if (survey?.status === "ready") {
      try { surveyResult = await saveSurveyFile(event.eventId, survey.file); } catch (error) { surveyError = errorMessage(error); }
    }
    setSaving(false);
    onSaved({ attendance: attendanceResult, survey: surveyResult, surveyError });
  }

  useModalClose({ onClose, busy: saving }); if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop upload-backdrop" role="presentation"><div className="upload-modal" role="dialog" aria-modal="true" aria-labelledby="upload-title">
    <div className="modal-header"><div><h2 id="upload-title">{surveyOnly ? "만족도 설문 응답 업로드" : mode === "replace" ? "참석 명단 수정" : "참석 명단 업로드"}</h2><p>{event.eventName} · {md(event.eventDate)}</p></div><button className="icon-button" onClick={onClose} type="button" aria-label="닫기" disabled={saving}><X size={20} /></button></div>
    <div className="upload-modal-body">
      {mode === "replace" && <div className="info-banner muted-banner"><Info size={15} aria-hidden="true" /><span>새 명단 파일로 바꿔요. 이 행사의 참석 기록과 메일 초안이 새 파일 기준으로 바뀌어요.</span></div>}
      {!surveyOnly && <UploadSection title="참석 명단" required hint="참가자 명단 엑셀(01_참가자명단 형식) · 행사마다 열 이름이 달라도 읽어요" pick={attendance} disabled={saving} onFile={pickAttendance} onClear={() => setAttendance(null)} render={(preview) => <AttendanceResult preview={preview} />}
        invalid={{ titleOf: (preview) => preview.missingColumns?.length ? "이 파일은 참석 명단이 아니에요" : null, reasonOf: (preview) => preview.missingColumns?.length ? <><p>참석 명단에 꼭 있어야 하는 열을 찾지 못했어요: {preview.missingColumns.map((name, index) => <span key={name}>{index > 0 && ", "}<strong>{name}</strong></span>)}</p>{otherErrors(preview.errors).length > 0 && <ErrorLines lines={otherErrors(preview.errors)} />}</> : null, extra: (preview) => <ColumnTable preview={preview} /> }} />}
      <UploadSection title={surveyOnly ? "설문 응답 파일" : "설문 응답"} required={surveyOnly} hint={surveyOnly ? "응답 시트를 엑셀('응답' 시트)로 내려받아 업로드해요 · 다른 행사·이미 들어온 응답은 빼요" : "만족도 설문 응답 엑셀('응답' 시트) · 다른 행사·이미 들어온 응답은 빼요"} pick={survey} disabled={saving} onFile={pickSurvey} onClear={() => setSurvey(null)} render={(preview) => <SurveyResult preview={preview} />} />
    </div>
    <div className="modal-footer"><span className="thank-you-danger-text" role={saveError ? "alert" : undefined}>{saveError}</span><div><button className="secondary-button" type="button" onClick={onClose} disabled={saving}>취소</button><button className="primary-button" type="button" onClick={save} disabled={!canSave}>{saving ? "저장하는 중…" : <><Save size={15} /> 저장</>}</button></div></div>
  </div></div>, document.body);
}
