"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import * as XLSX from "xlsx";
import { Download, FilePlus2, FileSpreadsheet, Info, Link2, Search, Upload, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { DataUploadDialog, type UploadOutcome } from "@/components/data-upload-dialog";
import { EventNameCell, PersonalMailCell, ThanksMailCell, attendanceText, eventNameText, personalMailText, thanksMailText } from "@/components/data-event-cells";
import { PageHeader } from "@/components/page-header";
import { PeopleRegistrationCard } from "@/components/people-registration-card";
import { DatePicker } from "@/components/thank-you-mail-page";
import { getContentRows, getCustomerRows, getDataTitle, getEventRows, getInteractionRows, getParticipationRows, getSurveyRows, uploadSchemas, type ParticipationRow, type DataManagementKind, type DataTab, type EventRow } from "@/lib/data-management-data";
import { createContent, createEvent, createInteraction, getUploadHistory, type ContentInput, type EventInput, type InteractionInput, type UploadHistoryItem, type UploadHistoryKind } from "@/lib/data-upload-api";
import { uploadJob, type UploadJob } from "@/lib/data-upload-jobs";
import { getHealth } from "@/lib/dashboard-data";
import { classifyRole } from "@/lib/personal-content-data";
import { useModalClose } from "@/lib/use-modal-close";

// 3단계에서 코드째 삭제할 기능: 지금은 화면에서만 숨김
const SHOW_PARTICIPANT_FORM = false;
const SHOW_ASSETS = false;

type Column = { key: string; label: string; render?: (row: Record<string, unknown>) => ReactNode; text?: (row: Record<string, unknown>) => string; hidden?: boolean };
type UploadSchemaKey = keyof typeof uploadSchemas;
type UploadResult = { dismissed?: boolean; file: File; selected: UploadSchemaKey; detected: UploadSchemaKey | "unknown"; headers: string[]; rows: number; sheets: string[]; status: "valid" | "mismatch" | "unknown"; reason: string; outcome?: UploadOutcome };
type AssetRow = { assetId: string; name: string; type: string; eventName: string; service: string; topic: string; description: string; fileName: string; format: string; size: string; url: string; registeredAt: string; source: string };
type PublicationRow = { contentId: string; publishedDate: string; channel: string; title: string; topic: string; audience: string; url: string };
type RemoteKey = "events" | "customers" | "participation" | "surveys" | "interactions" | "contents";
type RemoteState = Partial<Record<RemoteKey, { status: "ready" | "error"; rows: Record<string, unknown>[] }>>;

/** 등록 이력에 보여 줄 종류 (화면별) */
const HISTORY_KINDS: Record<DataManagementKind, UploadHistoryKind[]> = { events: ["events"], people: ["attendance", "survey", "interactions"], content: ["contents"] };
const loaders: Record<RemoteKey, () => Promise<unknown[]>> = { events: getEventRows, customers: getCustomerRows, participation: getParticipationRows, surveys: getSurveyRows, interactions: getInteractionRows, contents: getContentRows };
const LOAD_ERROR_MESSAGE = "데이터를 불러오지 못했습니다. 백엔드 서버가 켜져 있는지 확인해 주세요.";

const columns = (items: string[]): Column[] => items.map((item) => { const [key, label] = item.split("|"); return { key, label }; });
const eventColumns: Column[] = [
  { key: "eventName", label: "행사", render: (row) => <EventNameCell row={row} />, text: eventNameText },
  { key: "eventDate", label: "개최일" },
  { key: "attendedCount", label: "참석 / 신청", text: attendanceText },
  { key: "thanksMail", label: "감사 메일", render: (row) => <ThanksMailCell row={row} />, text: thanksMailText },
  { key: "personalMail", label: "맞춤 메일", render: (row) => <PersonalMailCell row={row} />, text: personalMailText },
  { key: "surveyCount", label: "설문 응답" },
  { key: "note", label: "비고", hidden: true },
];
const customerColumns = columns(["name|이름", "company|회사", "title|직함", "email|이메일", "industry|산업군", "role|직무 분류", "existingCustomer|기존 참가자 여부", "consent|마케팅 수신 동의", "firstEventId|최초 신청 행사", "lastEventId|최근 신청 행사", "appliedCount|신청 횟수", "attendedCount|참석 횟수", "interests|참가자 관심 주제"]);
const participationColumns = columns(["eventId|행사 ID", "eventName|행사명", "name|이름", "company|회사", "title|직함", "email|이메일", "preQuestion|사전 질문", "attended|참석 여부", "consent|마케팅 수신 동의", "note|비고"]);
const surveyColumns = columns(["eventId|행사 ID", "eventName|행사명", "responseDate|응답일", "answers.Q1|Q1 만족도", "answers.Q2|Q2 도움 정도", "answers.Q3|Q3 추천 의향", "answers.Q4|Q4 도움이 된 내용", "answers.Q5|Q5 듣고 싶은 주제", "answers.Q6|Q6 도입 검토", "answers.Q7|Q7 연락 희망", "email|Q8 이메일", "linkedState|참가자 연결 상태"]);
const interactionColumns = columns(["eventId|행사 ID", "eventName|행사명", "name|이름", "company|회사", "email|이메일", "contactDate|연락일", "method|연락 방법", "memo|메모", "result|결과"]);
const publicationColumns = columns(["contentId|콘텐츠 ID", "publishedDate|발행일", "channel|발행 채널", "title|제목", "topic|주제", "audience|대상 독자", "url|링크"]);
const assetColumns = columns(["assetId|자료 ID", "name|자료명", "type|자료 유형", "eventName|관련 행사", "service|관련 서비스", "topic|자료 주제", "description|자료 설명", "fileName|파일명", "format|파일 형식", "size|파일 크기", "url|외부 링크", "registeredAt|등록일"]);

const examples: Record<string, string[]> = {
  participation: ["김예시", "예시테크", "팀장", "example@example.com", "AI 도입 관련 질문", "Y", "Y", "자료 요청 없음"],
  surveys: ["E01", "2026-07-10", "5", "5", "9", "실무 자동화 사례", "AI 도입 검토", "연락 희망", "example@example.com"],
  interactions: ["E01", "김예시", "예시테크", "2026-07-11", "이메일", "발표자료 전달", "자료 전달 예정"],
  events: ["E99", "신규 행사 예시", "2026-10-01", "CEO 특강", "30", "25", "2026-10-02", "", ""],
  contents: ["1", "2026-10-01", "블로그", "콘텐츠 제목 예시", "행사 후기", "교육 담당자", "https://example.com"],
};

function valueAt(row: Record<string, unknown>, key: string) { if (!key.includes(".")) return row[key] === "" || row[key] == null ? "—" : String(row[key]); const [parent, child] = key.split("."); return String((row[parent] as Record<string, unknown> | undefined)?.[child] ?? "—"); }
function cellText(row: Record<string, unknown>, column: Column) { return column.text ? column.text(row) : valueAt(row, column.key); }
function searchRow(row: Record<string, unknown>, query: string, cols: Column[]) { return !query || [...Object.values(row).filter((value) => typeof value !== "object"), ...cols.filter((column) => column.text).map((column) => column.text!(row))].join(" ").toLowerCase().includes(query.toLowerCase()); }
function uploadLabel(key: UploadSchemaKey) { return key === "participation" ? "참가자 명단" : key === "surveys" ? "만족도 설문" : key === "interactions" ? "후속 연락 기록" : key === "events" ? "행사 목록" : "발행 콘텐츠"; }
function outcomeLabel(outcome: UploadOutcome) { return outcome.failed ? "저장 실패" : "저장 완료"; }
function looksLike(headers: string[], key: UploadSchemaKey) { const normalized = headers.join(" ").toLowerCase(); if (key === "participation") return /(이름|성함|성명|신청자명|참가자)/.test(normalized) && /(이메일|e-?mail|메일)/.test(normalized) && /(참석|출석)/.test(normalized); if (key === "surveys") return /(q1|만족)/.test(normalized) && /(q8|이메일|e-?mail)/.test(normalized); if (key === "interactions") return /(행사 id|행사ID|event)/.test(normalized) && /(연락일|방법|메모|결과)/.test(normalized); if (key === "events") return /(행사 id|행사ID)/.test(normalized) && /(개최|행사명)/.test(normalized); return /(발행|제목|콘텐츠)/.test(normalized) && /(링크|url|채널)/.test(normalized); }
function detectSchema(headers: string[]): { key: UploadSchemaKey | "unknown"; reason: string } { const keys: UploadSchemaKey[] = ["participation", "surveys", "interactions", "events", "contents"]; const matched = keys.filter((key) => looksLike(headers, key)); return matched.length === 1 ? { key: matched[0], reason: headers.filter((header) => /이름|email|이메일|참석|q1|q8|행사|연락|메모|제목|발행|링크/i.test(header)).slice(0, 5).join(", ") } : { key: "unknown", reason: headers.join(", ") || "헤더를 읽지 못했습니다." }; }

export function DataManagementPageV2({ kind }: { kind: DataManagementKind }) {
  const [events, setEvents] = useState<EventRow[]>([]);
  const [assets, setAssets] = useState<AssetRow[]>([]);
  const [publications, setPublications] = useState<PublicationRow[]>([]);
  const [manualParticipants, setManualParticipants] = useState<Record<string, unknown>[]>([]);
  const [uploads, setUploads] = useState<UploadResult[]>([]);
  const [notice, setNotice] = useState<{ text: string; failed: boolean } | null>(null);   // 한 건 저장 결과 줄 (✕로 닫기)
  const [schemaKey, setSchemaKey] = useState<UploadSchemaKey | null>(null);
  const [mismatch, setMismatch] = useState<UploadResult | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [detail, setDetail] = useState<Record<string, unknown> | null>(null);
  const [eventModal, setEventModal] = useState(false);
  const [interactionModal, setInteractionModal] = useState(false);
  const [participantModal, setParticipantModal] = useState(false);
  const [publicationModal, setPublicationModal] = useState(false);
  const [assetModal, setAssetModal] = useState(false);
  const [query, setQuery] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [tab, setTab] = useState<DataTab>("customers");
  const [contentTab, setContentTab] = useState<"publications" | "assets">("publications");
  const [eventType, setEventType] = useState("all");
  const [channel, setChannel] = useState("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const fileRefs = useRef<Record<string, HTMLInputElement | null>>({});
  const [remote, setRemote] = useState<RemoteState>({});
  const requested = useRef(new Set<RemoteKey>());
  const [reloadCount, setReloadCount] = useState(0);
  const [jobs, setJobs] = useState<UploadJob[]>([]);
  const primaryKey: RemoteKey | null = kind === "events" ? "events" : kind === "content" ? (contentTab === "assets" ? null : "contents") : tab;

  useEffect(() => {
    const needed: RemoteKey[] = kind === "events" ? ["events"] : kind === "content" ? ["contents", "events"] : [tab, "events"];
    for (const key of needed) {
      if (requested.current.has(key)) continue;
      requested.current.add(key);
      loaders[key]().then((rows) => {
        const data = rows as Record<string, unknown>[];
        if (key === "events") setEvents(data as unknown as EventRow[]);
        if (key === "contents") setPublications(data as unknown as PublicationRow[]);
        setRemote((cur) => ({ ...cur, [key]: { status: "ready", rows: data } }));
      }).catch(() => {
        requested.current.delete(key);
        setRemote((cur) => ({ ...cur, [key]: { status: "error", rows: [] } }));
      });
    }
  }, [kind, tab, reloadCount]);

  /** 저장한 뒤 다시 불러오기 (지금 보이는 행은 새 응답이 올 때까지 그대로) */
  function reload(keys: RemoteKey[]) { keys.forEach((key) => requested.current.delete(key)); setReloadCount((count) => count + 1); }
  async function registerEvent(body: EventInput) { await createEvent(body); reload(["events"]); setEventModal(false); }
  async function registerInteraction(body: InteractionInput) { const saved = await createInteraction(body); reload(["interactions", "participation", "customers"]); setInteractionModal(false); setNotice({ text: `후속 연락 기록 ${saved.id}을 ${saved.created ? "저장" : "고쳐 저장"}했어요. ${saved.autoAnalysis.lines.join(" ")}`, failed: saved.autoAnalysis.failed }); }
  async function registerContent(body: ContentInput) { const saved = await createContent(body); reload(["contents"]); setPublicationModal(false); setNotice({ text: `발행 글 ${saved.contentId}을 저장했어요. ${saved.autoAnalysis.lines.join(" ")}`, failed: saved.autoAnalysis.failed }); }
  function recordOutcome(job: UploadJob, outcome: UploadOutcome) {
    setUploads((current) => current.map((item) => item.file === job.file ? { ...item, outcome } : item));
    reload(job.reloads);
  }

  const loadStatus = primaryKey ? remote[primaryKey]?.status ?? "loading" : "ready";

  const current = useMemo<{ rows: Record<string, unknown>[]; cols: Column[] }>(() => {
    if (kind === "events") return { rows: events as unknown as Record<string, unknown>[], cols: eventColumns };
    if (kind === "content" && contentTab === "assets") return { rows: assets as unknown as Record<string, unknown>[], cols: assetColumns };
    if (kind === "content") return { rows: publications as unknown as Record<string, unknown>[], cols: publicationColumns };
    const rows = remote[tab]?.rows ?? [];
    if (tab === "customers") return { rows: rows.map((row) => ({ ...row, role: classifyRole(String(row.title ?? "")), interests: row.interests || "미확인" })), cols: customerColumns };
    if (tab === "participation") return { rows: [...rows, ...manualParticipants].map((row) => ({ ...row, attended: row.attended === true || row.attended === "Y" ? "참석" : "불참" })), cols: participationColumns };
    if (tab === "surveys") return { rows, cols: surveyColumns };
    return { rows, cols: interactionColumns };
  }, [assets, contentTab, events, kind, manualParticipants, publications, remote, tab]);
  const filtered = current.rows.filter((row) => searchRow(row, query, current.cols)).filter((row) => { const date = String(row.eventDate ?? row.publishedDate ?? row.responseDate ?? row.contactDate ?? row.registeredAt ?? ""); return (!from || date >= from) && (!to || date <= to); }).filter((row) => kind !== "events" || eventType === "all" || row.eventType === eventType).filter((row) => kind !== "content" || contentTab === "assets" || channel === "all" || row.channel === channel);
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const typeOptions = [...new Set(events.map((row) => row.eventType))].filter(Boolean);
  const channelOptions = [...new Set(publications.map((row) => row.channel))];

  async function inspectFiles(key: UploadSchemaKey, files: File[]) { for (const file of files) { let headers: string[] = []; let rows = 0; let sheets: string[] = []; try { const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" }); sheets = workbook.SheetNames; const values = XLSX.utils.sheet_to_json(workbook.Sheets[sheets.includes("응답") ? "응답" : sheets[0]], { header: 1, defval: "" }) as unknown[][]; headers = (values[0] ?? []).map(String); rows = Math.max(0, values.length - 1); } catch { setUploads((current) => [...current, { file, selected: key, detected: "unknown", headers: [], rows: 0, sheets: [], status: "unknown", reason: "파일을 읽지 못했습니다." }]); continue; } const detected = detectSchema(headers); const result: UploadResult = { file, selected: key, detected: detected.key, headers, rows, sheets, status: detected.key === key ? "valid" : detected.key === "unknown" ? "unknown" : "mismatch", reason: detected.reason }; setUploads((current) => [...current, result]); if (result.status !== "valid") { setMismatch(result); continue; } setJobs((current) => [...current, uploadJob(key, file)]); } }
  function chooseFile(key: UploadSchemaKey) { fileRefs.current[key]?.click(); }
  function downloadTemplate(key: UploadSchemaKey) { const schema = uploadSchemas[key]; const worksheet = XLSX.utils.aoa_to_sheet([schema.columns.map((column) => column.name), examples[key] ?? schema.columns.map(() => "예시")]); const workbook = XLSX.utils.book_new(); XLSX.utils.book_append_sheet(workbook, worksheet, `${uploadLabel(key)} 양식`); XLSX.writeFile(workbook, `${uploadLabel(key)}_표준양식.xlsx`); }
  function resetFilters() { setQuery(""); setFrom(""); setTo(""); setEventType("all"); setChannel("all"); setPage(1); }

  return <div className="mail-page data-management-page">
    <PageHeader href={`/data/${kind}`} description="원본 자료를 등록하고 표준화·통합된 데이터를 확인합니다." />
    {kind === "people" ? <PeopleRegistrationCard onSchema={setSchemaKey} onHistory={() => setHistoryOpen(true)} onFiles={inspectFiles} onInteraction={() => setInteractionModal(true)} results={<UploadResults uploads={uploads} onDismiss={(file) => setUploads((current) => current.map((item) => item.file === file ? { ...item, dismissed: true } : item))} />} /> : <RegistrationCard kind={kind} uploads={uploads} onSchema={setSchemaKey} onHistory={() => setHistoryOpen(true)} onChooseFile={chooseFile} onFiles={inspectFiles} onEvent={() => setEventModal(true)} onInteraction={() => setInteractionModal(true)} onPublication={() => setPublicationModal(true)} onAsset={() => setAssetModal(true)} onDismiss={(file) => setUploads((current) => current.map((item) => item.file === file ? { ...item, dismissed: true } : item))} fileRefs={fileRefs} />}
    {notice && <div className="data-upload-results"><div className="data-upload-result"><FileSpreadsheet size={16} /><div><strong>{notice.failed ? "저장했지만 확인이 필요해요" : "저장 완료"}</strong><small>{notice.text}</small></div><button className="icon-button" type="button" onClick={() => setNotice(null)} aria-label="저장 결과 닫기"><X size={14} /></button></div></div>}
    {kind === "people" && <div className="data-tabs">{([['customers', '참가자 통합'], ['participation', '참가 기록'], ['surveys', '설문 응답'], ['interactions', '연락 기록']] as [DataTab, string][]).map(([id, label]) => <button type="button" className={tab === id ? "active" : ""} key={id} onClick={() => { setTab(id); setPage(1); }}>{label}</button>)}</div>}
    {kind === "content" && SHOW_ASSETS && <div className="data-tabs"><button type="button" className={contentTab === "publications" ? "active" : ""} onClick={() => { setContentTab("publications"); setPage(1); }}>발행 콘텐츠</button><button type="button" className={contentTab === "assets" ? "active" : ""} onClick={() => { setContentTab("assets"); setPage(1); }}>전달 자료</button></div>}
    <section className="mail-card data-table-card"><div className="card-heading"><div><span className="card-kicker">02</span><h2>{kind === "events" ? "통합 행사 목록" : kind === "people" ? "데이터 조회" : "콘텐츠 데이터 조회"}</h2></div><button className="secondary-button" type="button" onClick={() => exportRows(filtered, current.cols, getDataTitle(kind))}><FileSpreadsheet size={14} /> 조회 결과 내보내기</button></div>
      <div className="data-toolbar"><label className="search-input"><Search size={16} /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="이름, 제목, 회사, 이메일 검색" /></label>{kind === "events" && <select aria-label="행사 유형" value={eventType} onChange={(event) => { setEventType(event.target.value); setPage(1); }}><option value="all">전체 행사 유형</option>{typeOptions.map((item) => <option key={item}>{item}</option>)}</select>}{kind === "content" && contentTab === "publications" && <select aria-label="발행 채널" value={channel} onChange={(event) => { setChannel(event.target.value); setPage(1); }}><option value="all">전체 발행 채널</option>{channelOptions.map((item) => <option key={item}>{item}</option>)}</select>}<div className="data-date-range"><DatePicker value={from} onChange={(value) => { setFrom(value); setPage(1); }} /><span>~</span><DatePicker value={to} onChange={(value) => { setTo(value); setPage(1); }} /></div><button className="text-button" type="button" onClick={resetFilters}>필터 초기화</button></div>
      <div className="data-table-wrap"><table className="recipient-table data-table"><thead><tr>{current.cols.filter((column) => !column.hidden).map((column) => <th key={column.key}>{column.label}</th>)}</tr></thead><tbody>{visible.map((row, index) => <tr key={kind === "people" && tab === "participation" ? `${String(row.eventId)}-${String(row.id ?? `manual-${index}`)}` : `${String(row.id ?? row.eventId ?? row.contentId ?? row.assetId ?? index)}-${index}`} onClick={() => setDetail(row)} tabIndex={0}>{current.cols.filter((column) => !column.hidden).map((column) => <td key={column.key} title={cellText(row, column)}>{column.key === "url" && valueAt(row, column.key) !== "—" ? <a href={valueAt(row, column.key)} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>{valueAt(row, column.key)}</a> : column.render ? column.render(row) : valueAt(row, column.key)}</td>)}</tr>)}</tbody></table>{loadStatus === "loading" ? <EmptyState message="데이터를 불러오는 중입니다." /> : loadStatus === "error" ? <EmptyState message={LOAD_ERROR_MESSAGE} /> : visible.length === 0 && <EmptyState message="조건에 맞는 데이터가 없습니다." />}</div>
      <div className="pagination"><span>전체 {filtered.length}건</span><div><select value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} aria-label="페이지당 표시 수"><option value="10">10건</option><option value="20">20건</option><option value="50">50건</option></select><button className="page-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button><span>{page} / {pageCount}</span><button className="page-button" type="button" disabled={page >= pageCount} onClick={() => setPage(page + 1)}>›</button></div></div>
    </section>
    {kind !== "people" && <input ref={(node) => { fileRefs.current[kind === "events" ? "events" : "contents"] = node; }} type="file" accept=".xlsx" hidden aria-label={`${uploadLabel(kind === "events" ? "events" : "contents")} 파일 선택`} onChange={(event) => { const files = [...(event.target.files ?? [])]; event.target.value = ""; inspectFiles(kind === "events" ? "events" : "contents", files); }} />}
    {schemaKey && <SchemaModal schemaKey={schemaKey} onClose={() => setSchemaKey(null)} onDownload={() => downloadTemplate(schemaKey)} />}
    {historyOpen && <HistoryModal kinds={HISTORY_KINDS[kind]} onClose={() => setHistoryOpen(false)} />}
    {mismatch && <MismatchModal result={mismatch} onClose={() => setMismatch(null)} onChangeType={() => { if (mismatch.detected !== "unknown") { setUploads((current) => current.map((item) => item.file === mismatch.file ? { ...item, selected: mismatch.detected as UploadSchemaKey, status: "valid" } : item)); } setMismatch(null); }} />}
    {detail && <DetailModal row={detail} columns={current.cols} onClose={() => setDetail(null)} />}
    {eventModal && <EventModal events={events} onClose={() => setEventModal(false)} onSave={registerEvent} />}
    {jobs[0] && <DataUploadDialog key={`${jobs[0].title}-${jobs[0].file.name}-${jobs[0].file.lastModified}`} title={jobs[0].title} fileName={jobs[0].file.name} prepare={jobs[0].prepare} events={jobs[0].needsEvent ? events : undefined} initialEventId={events.find((item) => item.eventId === jobs[0].file.name.normalize("NFC").match(/_(E\d+)_/)?.[1])?.eventId} onSaved={(outcome) => recordOutcome(jobs[0], outcome)} onClose={() => setJobs((current) => current.slice(1))} />}
    {SHOW_PARTICIPANT_FORM && participantModal && <ParticipantModal events={events} onClose={() => setParticipantModal(false)} onSave={(row) => { setManualParticipants((current) => [...current, row]); setParticipantModal(false); }} />}
    {interactionModal && <InteractionModal events={events} onClose={() => setInteractionModal(false)} onSave={registerInteraction} />}
    {publicationModal && <PublicationModal channels={channelOptions} onClose={() => setPublicationModal(false)} onSave={registerContent} />}
    {assetModal && <AssetModal events={events} onClose={() => setAssetModal(false)} onSave={(asset) => { setAssets((current) => [...current, { ...asset, assetId: `A${String(current.length + 1).padStart(3, "0")}`, registeredAt: new Date().toISOString().slice(0, 10), source: "현재 세션" }]); setAssetModal(false); }} />}
  </div>;
}

function RegistrationCard({ kind, uploads, onSchema, onHistory, onChooseFile, onFiles, onEvent, onInteraction, onPublication, onAsset, onDismiss, fileRefs }: { kind: DataManagementKind; uploads: UploadResult[]; onSchema: (key: UploadSchemaKey) => void; onHistory: () => void; onChooseFile: (key: UploadSchemaKey) => void; onFiles: (key: UploadSchemaKey, files: File[]) => void; onEvent: () => void; onInteraction: () => void; onPublication: () => void; onAsset: () => void; onDismiss: (file: File) => void; fileRefs: React.MutableRefObject<Record<string, HTMLInputElement | null>> }) {
  const cards: { key: UploadSchemaKey; title: string; description: string; action?: ReactNode }[] = kind === "people" ? [{ key: "participation", title: "참가자 명단", description: "행사별 참가자 명단 등록" }, { key: "surveys", title: "만족도 설문", description: "설문 응답 파일(02)을 올려요. 기준일 뒤 응답은 넣지 않아요." }, { key: "interactions", title: "후속 연락 기록", description: "기존 고객 연락 기록 등록", action: <button className="text-button" type="button" onClick={onInteraction}>연락 기록 직접 등록</button> }] : [];
  function cardUpload(card: { key: UploadSchemaKey; title: string; description: string; action?: ReactNode }) { return <div className="registration-card" key={card.key}><div className="registration-card-heading"><strong>{card.title}</strong><button className="text-button" type="button" onClick={() => onSchema(card.key)}><Info size={13} /> 입력 양식 안내</button></div><small>{card.description}</small><label className="registration-dropzone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); onFiles(card.key, [...event.dataTransfer.files]); }}><Upload size={18} /><span>파일 선택 또는 드래그 앤 드롭</span><em>{uploadSchemas[card.key].files.join(" · ")}</em><input ref={(node) => { fileRefs.current[card.key] = node; }} type="file" multiple accept=".xlsx,.xls,.csv" onChange={(event) => onFiles(card.key, [...(event.target.files ?? [])])} /></label><div className="registration-card-actions"><button className="secondary-button compact-button" type="button" onClick={() => onChooseFile(card.key)}><Upload size={13} /> 파일 선택</button>{card.action}</div></div>; }
  return <section className="mail-card data-registration-card"><div className="card-heading"><div><span className="card-kicker">01</span><h2>{kind === "events" ? "행사 데이터 등록" : kind === "people" ? "참가자 데이터 등록" : "콘텐츠 데이터 등록"}</h2></div><div className="data-management-actions"><button className="secondary-button" type="button" onClick={() => onSchema(kind === "events" ? "events" : kind === "content" ? "contents" : "participation")}><Info size={14} /> 입력 양식 안내</button><button className="secondary-button" type="button" onClick={onHistory}>등록 이력</button></div></div>{kind === "events" && <div className="registration-actions"><button className="secondary-button" type="button" onClick={() => onChooseFile("events")}><Upload size={14} /> 행사 목록 일괄 등록</button><button className="secondary-button" type="button" onClick={onEvent}><FilePlus2 size={14} /> 행사 개별 등록</button></div>}{kind === "content" && <div className="registration-actions"><button className="secondary-button" type="button" onClick={() => onChooseFile("contents")}><Upload size={14} /> 발행글 목록 일괄 등록</button><button className="secondary-button" type="button" onClick={onPublication}><FilePlus2 size={14} /> 발행 글 개별 등록</button>{SHOW_ASSETS && <button className="secondary-button" type="button" onClick={onAsset}><FilePlus2 size={14} /> 전달 자료 등록</button>}</div>}{kind === "people" ? <div className="registration-grid">{cards.map(cardUpload)}</div> : <p className="form-help">파일 구조와 헤더를 확인한 뒤, 미리보기에서 저장합니다.</p>}<UploadResults uploads={uploads} onDismiss={onDismiss} /></section>;
}

function UploadResults({ uploads, onDismiss }: { uploads: UploadResult[]; onDismiss: (file: File) => void }) {
  if (!uploads.some((item) => !item.dismissed)) return null;
  return <div className="data-upload-results">{uploads.map((item, index) => item.dismissed ? null : <div className="data-upload-result" key={`${item.file.name}-${index}`}><FileSpreadsheet size={16} /><div><strong>{item.file.name}</strong><small>{item.outcome ? `${outcomeLabel(item.outcome)} · ${item.outcome.lines[0]}` : item.status === "valid" ? `${uploadLabel(item.selected)} 양식 확인 · ${item.rows}행 · ${item.sheets.join(", ")}` : `${item.status === "mismatch" ? "유형 불일치" : "확인 필요"} · ${item.reason}`}</small></div><button className="icon-button" type="button" onClick={() => onDismiss(item.file)} aria-label="업로드 결과 닫기"><X size={14} /></button></div>)}</div>;
}

function exportRows(rows: Record<string, unknown>[], cols: Column[], title: string) { const sheet = XLSX.utils.json_to_sheet(rows.map((row) => Object.fromEntries(cols.map((column) => [column.label, cellText(row, column)])))); const workbook = XLSX.utils.book_new(); XLSX.utils.book_append_sheet(workbook, sheet, "조회 결과"); XLSX.writeFile(workbook, `${title}_조회.xlsx`); }

function Modal({ children, title, onClose }: { children: ReactNode; title: string; onClose: () => void }) { useModalClose({ onClose }); if (typeof document === "undefined") return null; return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal data-form-modal" role="dialog" aria-modal="true"><div className="modal-header"><h2>{title}</h2><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div>{children}</div></div>, document.body); }
function Field({ label, children }: { label: string; children: ReactNode }) { return <label className="data-form-field"><span>{label}</span>{children}</label>; }
function Footer({ onClose, onSave, label = "저장", disabled = false }: { onClose: () => void; onSave?: () => void; label?: string; disabled?: boolean }) { return <div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={disabled} onClick={onSave ?? onClose}>{label}</button></div>; }

function SchemaModal({ schemaKey, onClose, onDownload }: { schemaKey: UploadSchemaKey; onClose: () => void; onDownload: () => void }) { const schema = uploadSchemas[schemaKey]; const isSurvey = schemaKey === "surveys"; return <Modal title={`${uploadLabel(schemaKey)} 입력 양식 안내`} onClose={onClose}><div className="data-info-body"><div className="data-form-section"><h3>표준 양식 예시</h3><p className="form-help">아래 값은 입력 형식을 설명하기 위한 가상 예시이며 실제 참가자 정보가 아닙니다.</p><div className="data-schema-preview"><table className="recipient-table"><thead><tr>{schema.columns.map((column) => <th key={column.name}>{column.name}{column.required ? " *" : ""}</th>)}</tr></thead><tbody><tr>{(examples[schemaKey] ?? schema.columns.map(() => "예시")).map((value, index) => <td key={`${schema.columns[index]?.name ?? index}-1`}>{value}</td>)}</tr><tr>{schema.columns.map((column, index) => <td key={`${column.name}-2`}>{index % 3 === 0 ? "예시 값" : ""}</td>)}</tr></tbody></table></div></div>{isSurvey && <div className="data-form-section"><h3>설문 문항 시트</h3><table className="recipient-table"><thead><tr><th>번호</th><th>문항</th><th>응답 형식</th></tr></thead><tbody>{["Q1 만족도", "Q2 도움 정도", "Q3 추천 의향", "Q4 도움이 된 내용", "Q5 듣고 싶은 주제", "Q6 도입 검토", "Q7 연락 희망", "Q8 이메일"].map((item, index) => <tr key={item}><td>{index + 1}</td><td>{item}</td><td>{index < 2 ? "1~5점" : index === 2 ? "0~10점" : index < 5 ? "서술형" : index < 7 ? "선택형" : "이메일(선택)"}</td></tr>)}</tbody></table></div>}<div className="data-form-section"><h3>컬럼별 입력 및 매핑 기준</h3><table className="recipient-table"><thead><tr><th>표준 컬럼</th><th>필수 여부</th><th>인식 가능한 컬럼명</th><th>입력 예시</th></tr></thead><tbody>{schema.columns.map((column, index) => <tr key={column.name}><td>{column.name}</td><td>{column.required ? "필수" : "선택"}</td><td>{column.aliases.join(", ")}</td><td>{examples[schemaKey]?.[index] ?? "예시 값"}</td></tr>)}</tbody></table></div><p className="data-info-warning">원본에 없는 값은 임의로 채우지 않습니다.</p></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onDownload}><Download size={14} /> 표준 XLSX 다운로드</button><button className="primary-button" type="button" onClick={onClose}>닫기</button></div></Modal>; }
function HistoryModal({ kinds, onClose }: { kinds: UploadHistoryKind[]; onClose: () => void }) {
  const [state, setState] = useState<{ status: "loading" } | { status: "error" } | { status: "ready"; items: UploadHistoryItem[] }>({ status: "loading" });
  useEffect(() => { let stale = false; getUploadHistory(kinds).then((items) => { if (!stale) setState({ status: "ready", items }); }).catch(() => { if (!stale) setState({ status: "error" }); }); return () => { stale = true; }; }, [kinds]);
  return <Modal title="등록 이력" onClose={onClose}><div className="data-info-body">{state.status === "loading" ? <span className="skeleton skeleton-line" /> : state.status === "error" ? <EmptyState message="등록 이력을 불러오지 못했습니다. 다시 열어 주세요." /> : state.items.length === 0 ? <EmptyState message="아직 업로드한 파일이 없어요. 파일을 올리면 여기에 남아요." /> : state.items.map((item) => <div className="data-history-row" key={item.uploadId}><FileSpreadsheet size={16} /><div><strong>{item.fileName ?? "—"}</strong><span>{item.kindLabel}{item.eventId ? ` · ${item.eventId}` : ""} · {item.uploadedAt.slice(0, 16)}</span><span>{item.result}</span></div></div>)}</div><Footer onClose={onClose} label="닫기" /></Modal>;
}
function MismatchModal({ result, onClose, onChangeType }: { result: UploadResult; onClose: () => void; onChangeType: () => void }) { return <Modal title="파일 유형 확인 필요" onClose={onClose}><div className="data-info-body"><dl className="data-detail-grid"><div><dt>파일명</dt><dd>{result.file.name}</dd></div><div><dt>선택한 등록 유형</dt><dd>{uploadLabel(result.selected)}</dd></div><div><dt>인식한 유형</dt><dd>{result.detected === "unknown" ? "판단 불가" : uploadLabel(result.detected)}</dd></div><div><dt>판단 근거</dt><dd>{result.reason}</dd></div></dl><p className="data-info-warning">선택한 등록 유형과 파일의 양식이 다릅니다. 유형을 변경해도 필수값 검증 및 행사 연결 확인을 통과해야 합니다.</p></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>취소</button>{result.detected !== "unknown" && <button className="primary-button" type="button" onClick={onChangeType}>{uploadLabel(result.detected)}로 변경</button>}</div></Modal>; }
function DetailModal({ row, columns, onClose }: { row: Record<string, unknown>; columns: Column[]; onClose: () => void }) { return <Modal title="데이터 상세" onClose={onClose}><div className="data-detail-grid">{columns.map((column) => <div key={column.key}><dt>{column.label}</dt><dd>{cellText(row, column)}</dd></div>)}</div><Footer onClose={onClose} label="닫기" /></Modal>; }

function EventModal({ events, onClose, onSave }: { events: EventRow[]; onClose: () => void; onSave: (body: EventInput) => Promise<void> }) { const [saving, setSaving] = useState(false); const [saveError, setSaveError] = useState(""); const [name, setName] = useState(""); const [date, setDate] = useState(""); const [type, setType] = useState(events[0]?.eventType ?? ""); const [customType, setCustomType] = useState(""); const [applied, setApplied] = useState(""); const [attended, setAttended] = useState(""); const [note, setNote] = useState(""); const types = [...new Set(events.map((row) => row.eventType))].filter(Boolean); const selectedType = type === "__custom__" ? customType.trim() : type; const customTypeIsDuplicate = type === "__custom__" && types.includes(selectedType); const save = async () => { if (!name.trim() || !date || !selectedType || selectedType === "직접 입력" || customTypeIsDuplicate || saving) return; setSaving(true); setSaveError(""); try { await onSave({ eventName: name.trim(), eventDate: date, eventType: selectedType, appliedCount: applied === "" ? undefined : Number(applied), attendedCount: attended === "" ? undefined : Number(attended), note: note.trim() || undefined }); } catch (error) { setSaveError(error instanceof Error ? error.message : String(error)); setSaving(false); } }; return <Modal title="행사 개별 등록" onClose={onClose}><div className="data-form-body"><div className="data-form-grid"><Field label="행사명 *"><input value={name} onChange={(event) => setName(event.target.value)} /></Field><Field label="개최일 *"><DatePicker value={date} onChange={setDate} /></Field><Field label="행사 유형 *"><select value={type} onChange={(event) => setType(event.target.value)}><option value="">선택하세요</option>{types.map((item) => <option key={item}>{item}</option>)}<option value="__custom__">직접 입력</option></select>{type === "__custom__" && <input value={customType} onChange={(event) => setCustomType(event.target.value)} placeholder="새 행사 유형" />}</Field><Field label="신청 인원"><input type="number" min="0" value={applied} onChange={(event) => setApplied(event.target.value)} /></Field><Field label="참석 인원"><input type="number" min="0" value={attended} onChange={(event) => setAttended(event.target.value)} /></Field><Field label="비고"><input value={note} onChange={(event) => setNote(event.target.value)} /></Field></div><div className="goal-preview"><span>감사 메일 · 행사 다음 날 12:00까지</span><span style={{ gridColumn: "1 / -1" }}>맞춤 메일 · 목표 3영업일, 기한 5영업일 (주말·공휴일 제외)</span></div><p className="form-help">직접 입력 유형은 기존 유형과 중복될 수 없습니다.</p>{saveError && <p className="form-error" role="alert">{saveError}</p>}</div><Footer onClose={onClose} onSave={save} label="행사 등록" disabled={saving || !name.trim() || !date || !selectedType || selectedType === "직접 입력" || customTypeIsDuplicate} /></Modal>; }

function ParticipantModal({ events, onClose, onSave }: { events: EventRow[]; onClose: () => void; onSave: (row: Record<string, unknown>) => void }) { const [eventId, setEventId] = useState(""); const [name, setName] = useState(""); const [company, setCompany] = useState(""); const [title, setTitle] = useState(""); const [email, setEmail] = useState(""); const [attended, setAttended] = useState("Y"); const [consent, setConsent] = useState("Y"); return <Modal title="참가자 직접 등록" onClose={onClose}><div className="data-form-body"><div className="data-form-grid"><Field label="행사 *"><select value={eventId} onChange={(event) => setEventId(event.target.value)}><option value="">선택하세요</option>{events.map((event) => <option key={event.eventId} value={event.eventId}>{event.eventId} · {event.eventName}</option>)}</select></Field><Field label="이름 *"><input value={name} onChange={(event) => setName(event.target.value)} /></Field><Field label="회사"><input value={company} onChange={(event) => setCompany(event.target.value)} /></Field><Field label="직함"><input value={title} onChange={(event) => setTitle(event.target.value)} /></Field><Field label="이메일 *"><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} /></Field><Field label="참석"><select value={attended} onChange={(event) => setAttended(event.target.value)}><option>Y</option><option>N</option></select></Field><Field label="마케팅 수신 동의"><select value={consent} onChange={(event) => setConsent(event.target.value)}><option>Y</option><option>N</option><option>UNKNOWN</option></select></Field></div><p className="form-help">직접 등록 기록은 현재 세션의 참가 기록 조회에만 반영됩니다.</p></div><Footer onClose={onClose} onSave={() => onSave({ eventId, eventName: events.find((event) => event.eventId === eventId)?.eventName ?? "", name: name.trim(), company: company.trim(), title: title.trim(), email: email.trim(), attended, consent, preQuestion: "", note: "" })} label="참가자 등록" disabled={!eventId || !name.trim() || !email.trim()} /></Modal>; }

function InteractionModal({ events, onClose, onSave }: { events: EventRow[]; onClose: () => void; onSave: (body: InteractionInput) => Promise<void> }) {
  const [eventId, setEventId] = useState("");
  const [people, setPeople] = useState<{ status: "idle" } | { status: "loading" } | { status: "error" } | { status: "ready"; eventId: string; rows: ParticipationRow[] }>({ status: "idle" });
  const [search, setSearch] = useState("");
  const [email, setEmail] = useState("");
  const [date, setDate] = useState("");
  const [method, setMethod] = useState("이메일");
  const [memo, setMemo] = useState("");
  const [result, setResult] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  useEffect(() => { let stale = false; getHealth().then((health) => { if (!stale) setDate((current) => current || health.today); }).catch(() => undefined); return () => { stale = true; }; }, []);   // 연락일 기본값 = 서버 기준일
  function chooseEvent(value: string) {
    setEventId(value); setEmail(""); setSearch(""); setSaveError("");
    if (!value) { setPeople({ status: "idle" }); return; }
    setPeople({ status: "loading" });
    getParticipationRows().then((rows) => setPeople({ status: "ready", eventId: value, rows: rows.filter((row) => row.eventId === value) })).catch(() => setPeople({ status: "error" }));
  }
  const list = people.status === "ready" && people.eventId === eventId ? people.rows : [];
  const matches = list.filter((row) => !search.trim() || `${row.name} ${row.company}`.toLowerCase().includes(search.trim().toLowerCase()));
  const canSave = !!eventId && !!email && !!date && !!memo.trim() && !saving;
  const save = async () => { if (!canSave) return; setSaving(true); setSaveError(""); try { await onSave({ eventId, email, contactDate: date, method, memo: memo.trim(), result: result.trim() || undefined }); } catch (error) { setSaveError(error instanceof Error ? error.message : String(error)); setSaving(false); } };
  return <Modal title="후속 연락 기록 직접 등록" onClose={onClose}><div className="data-form-body"><div className="data-form-grid">
    <Field label="관련 행사 *"><select value={eventId} onChange={(event) => chooseEvent(event.target.value)}><option value="">선택하세요</option>{events.map((event) => <option key={event.eventId} value={event.eventId}>{event.eventId} · {event.eventName}</option>)}</select></Field>
    <Field label="참가자 *"><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={eventId ? "이름, 회사 검색" : "행사를 먼저 고르세요"} disabled={!eventId || people.status !== "ready"} /><select value={email} onChange={(event) => setEmail(event.target.value)} disabled={!eventId || people.status !== "ready"}><option value="">{people.status === "loading" ? "참가자 불러오는 중…" : people.status === "error" ? "참가자를 불러오지 못했어요" : `선택하세요 (${matches.length}명)`}</option>{matches.map((row) => <option key={row.email} value={row.email}>{row.name} · {row.company || "회사 없음"}</option>)}</select></Field>
    <Field label="연락일 *"><DatePicker value={date} onChange={setDate} /></Field>
    <Field label="연락 방법"><select value={method} onChange={(event) => setMethod(event.target.value)}><option>전화</option><option>이메일</option><option>대면</option><option>메신저</option></select></Field>
    <Field label="연락 내용 및 메모 *"><textarea value={memo} onChange={(event) => setMemo(event.target.value)} rows={6} /></Field>
    <Field label="연락 결과"><input value={result} onChange={(event) => setResult(event.target.value)} /></Field>
  </div><p className="form-help">저장하면 연락 기록 목록과 맞춤 메일 근거에 반영돼요. 같은 행사·참가자·연락일·방법이면 메모와 결과를 고쳐 저장해요.</p>{saveError && <p className="form-error" role="alert">{saveError}</p>}</div><Footer onClose={onClose} onSave={save} label="연락 기록 등록" disabled={!canSave} /></Modal>;
}

function PublicationModal({ channels, onClose, onSave }: { channels: string[]; onClose: () => void; onSave: (body: ContentInput) => Promise<void> }) {
  const [title, setTitle] = useState(""); const [date, setDate] = useState(""); const [channel, setChannel] = useState(channels[0] ?? ""); const [customChannel, setCustomChannel] = useState("");
  const [topic, setTopic] = useState(""); const [audience, setAudience] = useState(""); const [url, setUrl] = useState("");
  const [saving, setSaving] = useState(false); const [saveError, setSaveError] = useState("");
  const finalChannel = channel === "__custom__" ? customChannel.trim() : channel;
  const customChannelIsDuplicate = channel === "__custom__" && channels.includes(finalChannel);
  const invalid = !title.trim() || !date || !finalChannel || finalChannel === "직접 입력" || customChannelIsDuplicate;
  const save = async () => { if (invalid || saving) return; setSaving(true); setSaveError(""); try { await onSave({ title: title.trim(), publishedDate: date, channel: finalChannel, topic: topic.trim() || undefined, audience: audience.trim() || undefined, url: url.trim() || undefined }); } catch (error) { setSaveError(error instanceof Error ? error.message : String(error)); setSaving(false); } };
  return <Modal title="발행 글 개별 등록" onClose={onClose}><div className="data-form-body"><div className="data-form-grid"><Field label="제목 *"><input value={title} onChange={(event) => setTitle(event.target.value)} /></Field><Field label="발행일 *"><DatePicker value={date} onChange={setDate} /></Field><Field label="발행 채널 *"><select value={channel} onChange={(event) => setChannel(event.target.value)}><option value="">선택하세요</option>{channels.map((item) => <option key={item}>{item}</option>)}<option value="__custom__">직접 입력</option></select>{channel === "__custom__" && <input value={customChannel} onChange={(event) => setCustomChannel(event.target.value)} placeholder="새 발행 채널" />}</Field><Field label="주제"><input value={topic} onChange={(event) => setTopic(event.target.value)} /></Field><Field label="대상 독자"><input value={audience} onChange={(event) => setAudience(event.target.value)} /></Field><Field label="원문 URL"><input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" /></Field></div><p className="form-help">저장하면 콘텐츠 번호가 자동으로 정해지고, 뉴스레터 키워드 후보를 다시 만들어요. 기준일 뒤 발행일은 저장할 수 없어요.</p>{saveError && <p className="form-error" role="alert">{saveError}</p>}</div><Footer onClose={onClose} onSave={save} label="발행 글 등록" disabled={invalid || saving} /></Modal>;
}

function AssetModal({ events, onClose, onSave }: { events: EventRow[]; onClose: () => void; onSave: (asset: Omit<AssetRow, "assetId" | "registeredAt" | "source">) => void }) { const [name, setName] = useState(""); const [type, setType] = useState("행사 발표 자료"); const [eventName, setEventName] = useState(""); const [service, setService] = useState("공통 서비스 소개"); const [topic, setTopic] = useState(""); const [description, setDescription] = useState(""); const [file, setFile] = useState<File | null>(null); const [url, setUrl] = useState(""); const validUrl = !url || /^https?:\/\//i.test(url); return <Modal title="전달 자료 등록" onClose={onClose}><div className="data-form-body"><div className="data-form-grid"><Field label="자료명 *"><input value={name} onChange={(event) => setName(event.target.value)} /></Field><Field label="자료 유형"><select value={type} onChange={(event) => setType(event.target.value)}><option>행사 발표 자료</option><option>행사 후속 자료</option><option>서비스 소개서</option><option>기타 참고 자료</option></select></Field><Field label="관련 행사"><select value={eventName} onChange={(event) => setEventName(event.target.value)}><option value="">공통 자료</option>{events.map((event) => <option key={event.eventId}>{event.eventName}</option>)}</select></Field>{type === "서비스 소개서" && <Field label="관련 서비스"><input value={service} onChange={(event) => setService(event.target.value)} /></Field>}<Field label="자료 주제"><input value={topic} onChange={(event) => setTopic(event.target.value)} /></Field><Field label="자료 설명"><textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={4} /></Field><Field label="파일"><input type="file" onChange={(event) => { const selected = event.target.files?.[0] ?? null; setFile(selected); if (selected && !name) setName(selected.name.replace(/\.[^.]+$/, "")); }} /></Field><Field label="외부 링크"><div className="input-with-action"><input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" /><button className="secondary-button compact-button" type="button" disabled={!/^https?:\/\//i.test(url)} onClick={() => window.open(url, "_blank", "noopener,noreferrer")}><Link2 size={14} /> 열기</button></div></Field></div>{!validUrl && <p className="form-error">HTTP 또는 HTTPS URL만 등록할 수 있습니다.</p>}</div><Footer onClose={onClose} onSave={() => onSave({ name: name.trim(), type, eventName: eventName || "공통 자료", service: type === "서비스 소개서" ? service : "해당 없음", topic, description, fileName: file?.name ?? "—", format: file?.name.split(".").pop()?.toUpperCase() ?? "URL", size: file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : "—", url })} label="자료 등록" disabled={!name.trim() || (!file && !url) || !validUrl} /></Modal>; }
