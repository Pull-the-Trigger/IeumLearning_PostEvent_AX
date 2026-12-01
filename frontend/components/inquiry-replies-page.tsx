"use client";

/** 문의 답변 (마케팅이 보는 화면). 데이터·동작 — components/inquiry-reply-flow.tsx (API, 안 되면 예시 데이터) */
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Plus, Search, Send, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { AttachmentChips, AttachmentPicker, CheckDropdown, CountBoxes, CustomerEvidence, DeadlineBadge, InquiryFilterBar, StarName, matchesQuery } from "@/components/inquiry-common";
import { type NewInquiryInput } from "@/components/inquiry-flow-provider";
import { ReplyFlowProvider, useReplyFlow } from "@/components/inquiry-reply-flow";
import { ConfirmDialog, DatePicker } from "@/components/mail-common";
import { PageHeader } from "@/components/page-header";
import { SimulationBadge, StatusText } from "@/components/status-text";
import {
  DEPARTMENTS, INQUIRY_CATEGORIES, INQUIRY_CHANNELS, INQUIRY_STATUS_LABEL, INQUIRY_STATUS_ORDER, INQUIRY_STATUS_TONE, EMPTY_PERIOD, REPLY_MODE_LABEL, activeRequests, inPeriod, isPeriodSet, addBusinessDays, caseStatus, directSummary, needsMailAnswer, readyForDirectClose, readyForReflect, interimText, md, requestOverdue,
  type Attachment, type Attendance, type CaseSubject, type DepartmentName, type DepartmentRequest, type Inquiry, type InquiryCategory, type InquiryDeadline, type InquiryMessage, type InquiryChannel, type InquiryStatus, type Period,
} from "@/lib/inquiry-data";
import { useModalClose } from "@/lib/use-modal-close";

const DEADLINE_OPTIONS = ["답변 늦음", "기한 지남"] as const;
type DeadlineOption = (typeof DEADLINE_OPTIONS)[number];
function deadlineOption(kind: InquiryDeadline): DeadlineOption | null {
  return kind === "overdue" ? "기한 지남" : kind === "late" ? "답변 늦음" : null;
}
function firstLine(text: string) { return text.split("\n").find((line) => line.trim()) ?? ""; }

export function InquiryRepliesPage() {
  return <ReplyFlowProvider><RepliesScreen /></ReplyFlowProvider>;
}

function RepliesScreen() {
  const flow = useReplyFlow();
  const params = useSearchParams();
  // ?id= (모아보기 [문의 보기]) 또는 예전 ?inquiry= 로 들어오면 그 문의를 선택
  const [selectedId, setSelectedId] = useState<string | null>(() => params.get("id") ?? params.get("inquiry"));
  const [status, setStatus] = useState<InquiryStatus | "all">("all");
  const [categories, setCategories] = useState<InquiryCategory[]>([]);
  const [channels, setChannels] = useState<InquiryChannel[]>([]);
  const [deadlines, setDeadlines] = useState<DeadlineOption[]>([]);
  const [query, setQuery] = useState("");
  const [period, setPeriod] = useState<Period>(EMPTY_PERIOD);
  const [registerOpen, setRegisterOpen] = useState(false);
  const [requestOpen, setRequestOpen] = useState(false);

  const { inquiries } = flow;
  const overdue = (item: Inquiry) => flow.deadlineOf(item) === "overdue";
  const counts = useMemo(() => Object.fromEntries(INQUIRY_STATUS_ORDER.map((key) => [key, inquiries.filter((item) => item.status === key).length])) as Record<InquiryStatus, number>, [inquiries]);
  const overdueCount = inquiries.filter(overdue).length;
  const filtered = inquiries.filter((item) => (status === "all" || item.status === status)
    && (!categories.length || categories.includes(item.category))
    && (!channels.length || channels.includes(item.channel))
    && (!deadlines.length || deadlines.includes(deadlineOption(flow.deadlineOf(item)) as DeadlineOption))
    && inPeriod(item.receivedAt, period)
    && matchesQuery(query, item.name, item.title, item.email, item.company, item.subject, item.body))
    .sort((x, y) => y.receivedAtTime.localeCompare(x.receivedAtTime)); // 접수 일시 최신순
  const selected = filtered.find((item) => item.id === selectedId) ?? filtered[0];
  const hasFilter = status !== "all" || categories.length + channels.length + deadlines.length > 0 || Boolean(query) || isPeriodSet(period);
  const resetFilters = () => { setStatus("all"); setCategories([]); setChannels([]); setDeadlines([]); setQuery(""); setPeriod(EMPTY_PERIOD); };

  const header = <PageHeader href="/requests/replies" badge={flow.mode === "sample" ? "예시 데이터" : undefined} actions={<>
    {flow.loadError && <span className="inquiry-load-error" title={`백엔드 연결 실패: ${flow.loadError}`}><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button type="button" className="text-button" onClick={flow.reload}>다시 시도하기</button></span>}
    <button type="button" className="primary-button" disabled={flow.mode === "loading"} onClick={() => setRegisterOpen(true)}><Plus size={15} /> 문의 등록</button>
  </>} />;
  if (flow.mode === "loading") return <div className="mail-page inquiry-page inquiry-replies-page">{header}<section className="mail-card"><p className="inquiry-note">불러오는 중…</p></section></div>;

  return <div className="mail-page inquiry-page inquiry-replies-page">
    {header}
    {flow.actionError && <div className="info-banner inquiry-action-error" role="alert"><StatusText tone="danger">저장하지 못했습니다</StatusText><span>{flow.actionError}</span><button type="button" className="text-button" onClick={flow.clearActionError}>닫기</button></div>}
    <CountBoxes items={[
      { label: "답변 대기", count: counts.answer_pending },
      { label: "검토 대기", count: counts.review },
      { label: "부서 확인중", count: counts.department, tone: "pending" },
      { label: "기한 지남", count: overdueCount, tone: "danger" },
    ]} />
    <InquiryFilterBar
      chips={[{ key: "all" as const, label: "전체", count: inquiries.length }, ...INQUIRY_STATUS_ORDER.map((key) => ({ key, label: INQUIRY_STATUS_LABEL[key], count: counts[key] }))]}
      active={status} onChip={setStatus}
      extra={<div className="inquiry-dropdowns">
        <CheckDropdown label="분류" options={INQUIRY_CATEGORIES} selected={categories} onChange={setCategories} />
        <CheckDropdown label="접수 경로" options={INQUIRY_CHANNELS} selected={channels} onChange={setChannels} />
        <CheckDropdown label="기한" options={DEADLINE_OPTIONS} selected={deadlines} onChange={setDeadlines} />
      </div>}
      query={query} onQuery={setQuery} period={period} onPeriod={setPeriod} periodBasis="접수일 기준" today={flow.today} onReset={resetFilters} canReset={hasFilter} />

    <div className="inquiry-work">
      <section className="mail-card inquiry-list-card" aria-label="문의 목록">
        {filtered.length === 0 ? <EmptyState message="조건에 맞는 문의가 없어요. 필터를 바꿔 보세요." /> : <ul className="inquiry-list">{filtered.map((item) => <li key={item.id}>
          <button type="button" className={selected?.id === item.id ? "selected" : ""} onClick={() => setSelectedId(item.id)}>
            <span className="inquiry-row-main">
              <strong><StarName name={item.name} title={item.title} /></strong>
              <small>{[item.title, item.company].filter(Boolean).join(" · ")}</small>
              <span className="inquiry-row-text">{firstLine(item.body)}</span>
              <span className="inquiry-row-meta">{item.channel} · {item.category} · {md(item.receivedAt)}<DeadlineBadge kind={flow.deadlineOf(item)} /></span>
            </span>
            <StatusText tone={INQUIRY_STATUS_TONE[item.status]}>{INQUIRY_STATUS_LABEL[item.status]}</StatusText>
          </button>
        </li>)}</ul>}
      </section>
      {selected ? <InquiryDetail key={selected.id} inquiry={selected} onRequest={() => setRequestOpen(true)} /> : <section className="mail-card"><EmptyState message="왼쪽에서 문의를 골라 주세요." /></section>}
    </div>

    {requestOpen && selected && <DepartmentRequestModal subject={selected} recommended={selected.recommendedDepartment} onClose={() => setRequestOpen(false)} onSend={async (items, due) => { if (await flow.sendDepartmentRequest(selected.id, items, due)) setRequestOpen(false); }} />}
    {registerOpen && <RegisterInquiryModal people={inquiries} onClose={() => setRegisterOpen(false)} onSave={async (input) => { const id = await flow.registerInquiry(input); if (!id) return; setStatus("all"); setSelectedId(id); setRegisterOpen(false); }} />}
  </div>;
}

// ---------------------------------------------------------------------------
// 오른쪽 상세
// ---------------------------------------------------------------------------

function InquiryDetail({ inquiry, onRequest }: { inquiry: Inquiry; onRequest: () => void }) {
  const flow = useReplyFlow();
  const closure = flow.closures[inquiry.id];
  const editable = inquiry.status === "answer_pending" || inquiry.status === "review";
  const directClose = inquiry.status === "review" && readyForDirectClose(flow.requestsOf(inquiry.id), Boolean(closure));
  return <section className="inquiry-detail" aria-label="문의 상세">
    <div className="mail-card inquiry-head-card">
      <div className="inquiry-head-who">
        <h2><StarName name={inquiry.name} title={inquiry.title} /></h2>
        <p>{[inquiry.title, inquiry.company].filter(Boolean).join(" · ")}{inquiry.email && <> · <span className="email-cell">{inquiry.email}</span></>}</p>
      </div>
      <StatusText tone={INQUIRY_STATUS_TONE[inquiry.status]}>{INQUIRY_STATUS_LABEL[inquiry.status]}</StatusText>
      <dl className="inquiry-head-facts">
        <div><dt>접수 경로</dt><dd>{inquiry.channel}</dd></div>
        <div><dt>접수일</dt><dd>{inquiry.receivedAt.replaceAll("-", ".")}<DeadlineBadge kind={flow.deadlineOf(inquiry)} /></dd></div>
        {inquiry.eventName && <div><dt>참석 행사</dt><dd>{inquiry.eventName}</dd></div>}
      </dl>
    </div>

    <div className="mail-card">
      <div className="card-heading"><h2>고객 문의 원문</h2><span className="inquiry-note">{mdTime(inquiry.receivedAtTime)} 받음</span></div>
      <p className="inquiry-mail-subject">{inquiry.subject}</p>
      <p className="inquiry-mail-body is-received">{inquiry.body}</p>
    </div>

    <AiCard inquiry={inquiry} onRequest={onRequest} />

    {editable && readyForReflect(flow.requestsOf(inquiry.id), Boolean(closure)) && <div className="info-banner inquiry-reflect-banner"><span>부서 회신이 도착했어요. [답변에 반영]을 누르면 초안에 들어가요.</span></div>}
    {directClose && <div className="info-banner inquiry-reflect-banner"><span>부서가 고객에게 직접 연락했어요. 확인했으면 [답변 완료]를 눌러 주세요.</span></div>}
    {/* [답변에 반영]으로 초안이 바뀌면 다시 그림 */}
    {editable && <DraftCard key={closure ? `${closure.kind}-${closure.at}` : "draft"} inquiry={inquiry} reflected={closure?.kind === "reflected"} directClose={directClose} />}
    {inquiry.status === "department" && <InterimCard inquiry={inquiry} />}
    {inquiry.status === "answered" && (closure?.kind === "direct" ? <DirectContactCard requests={flow.requestsOf(inquiry.id)} /> : <SentAnswerCard inquiry={inquiry} />)}

    {inquiry.status === "answered"
      ? <div className="mail-card"><div className="card-heading"><h2>주고받은 내용</h2><span className="inquiry-note">{inquiry.messages.length}건</span></div><Thread inquiry={inquiry} /></div>
      : <details className="mail-card inquiry-thread-fold"><summary>주고받은 내용 {inquiry.messages.length}건 ›</summary><Thread inquiry={inquiry} /></details>}
  </section>;
}

/** "MM.DD HH:MM" */
function mdTime(value: string) { return `${md(value)}${value.length > 10 ? ` ${value.slice(11, 16)}` : ""}`; }

/** 주고받은 내용 (시간순 목록). 본문은 2줄 말줄임, 누르면 펼침/접힘 */
function Thread({ inquiry }: { inquiry: Inquiry }) {
  const [open, setOpen] = useState<Set<string>>(() => new Set());
  const messages = [...inquiry.messages].sort((x, y) => x.at.localeCompare(y.at));
  const toggle = (id: string) => setOpen((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const kindLabel = (kind: InquiryMessage["kind"]) => kind === "보낸 메일" ? inquiry.channel : kind === "문의" ? "고객 문의" : kind;
  return <ol className="inquiry-timeline">{messages.map((message) => <li key={message.id}>
    <div className="inquiry-timeline-top">
      <StatusText tone={message.direction === "inbound" ? "pending" : "muted"}>{message.direction === "inbound" ? "받음" : "보냄"}</StatusText>
      <span>{kindLabel(message.kind)}</span>
      <time>{mdTime(message.at)}</time>
    </div>
    {message.subject && <p className="inquiry-timeline-subject">{message.subject}</p>}
    <button type="button" className={`inquiry-timeline-body ${open.has(message.id) ? "" : "is-clamped"}`} aria-expanded={open.has(message.id)} onClick={() => toggle(message.id)}>{message.body}</button>
    {message.attachments?.length ? <AttachmentChips files={message.attachments} /> : null}
  </li>)}</ol>;
}

/** AI 분류와 할 일 (라벨-값 표) + 아래 띠: 추천 부서 또는 요청 현황 */
function AiCard({ inquiry, onRequest }: { inquiry: Inquiry; onRequest: () => void }) {
  const flow = useReplyFlow();
  const requests = flow.requestsOf(inquiry.id);
  const canRequest = inquiry.status === "answer_pending" || inquiry.status === "review";
  const rows: { label: string; value: React.ReactNode }[] = [
    { label: "분류", value: inquiry.category },
    ...(inquiry.aiTodo.length ? [{ label: "할 일", value: <ul>{inquiry.aiTodo.map((line) => <li key={line}>{line}</li>)}</ul> }] : []),
    ...(inquiry.salesCount ? [{ label: "영업 집계", value: inquiry.salesCount }] : []),
    ...(inquiry.checks.length ? [{ label: "확인", value: <ul>{inquiry.checks.map((line) => <li key={line}>{line}</li>)}</ul> }] : []),
  ];
  return <div className="mail-card">
    <div className="card-heading"><h2>AI 분류와 할 일</h2></div>
    <dl className="inquiry-evidence inquiry-ai-table">{rows.map((row) => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl>
    {requests.length === 0
      ? <div className="inquiry-recommend">
        <span>추천 부서: <strong>{inquiry.recommendedDepartment}</strong></span>
        {canRequest && <button type="button" className="secondary-button" onClick={onRequest}>부서 확인 요청</button>}
      </div>
      : <RequestStatus caseId={inquiry.id} requests={requests} inquiryStatus={inquiry.status} />}
  </div>;
}

function requestState(item: DepartmentRequest, today: string): { text: string; tone: "is-complete" | "is-danger" | "is-muted" } {
  if (item.status === "transferred") return { text: `이관됨 → ${item.transferredTo}`, tone: "is-muted" };
  if (item.status === "replied") return { text: "회신 완료", tone: "is-complete" };
  if (requestOverdue(item, today)) return { text: "기한 지남", tone: "is-danger" };
  return { text: "확인중", tone: "is-muted" };
}

/** 요청 현황. 모두 회신하면 [답변에 반영](메일 답변 필요, 답변 대기·검토 대기일 때) / [답변 완료](모두 직접 연락).
 * 모두 직접 연락인 검토 대기는 답변 초안 카드의 주요 버튼 [답변 완료]를 쓰고, 여기엔 부서 확인중(규칙 변경 전 데이터)일 때만 */
function RequestStatus({ caseId, requests, inquiryStatus }: { caseId: string; requests: DepartmentRequest[]; inquiryStatus: Inquiry["status"] }) {
  const flow = useReplyFlow();
  const closure = flow.closures[caseId];
  const status = caseStatus(requests, Boolean(closure));
  const mailAnswer = needsMailAnswer(requests);
  const canAct = mailAnswer ? inquiryStatus === "answer_pending" || inquiryStatus === "review" : inquiryStatus === "department";  // 검토 대기 + 모두 직접 연락은 초안 카드의 [답변 완료]
  return <div className="inquiry-request-status">
    <div className="inquiry-request-status-head"><strong>요청 현황</strong><Link className="text-button" href={`/requests/department-replies?case=${encodeURIComponent(caseId)}`}>모아보기에서 보기 ›</Link></div>
    <ul className="inquiry-req-list">{requests.map((item) => {
      const state = requestState(item, flow.today);
      return <li key={item.id}>
        <div className="inquiry-req-line"><strong>{item.department}</strong><span>요청 {md(item.sentAt)} · 기한 {md(item.dueDate)}</span><em className={`inquiry-req-state ${state.tone}`}>{state.text}</em></div>
        {item.reply && <p className="inquiry-req-reply">{REPLY_MODE_LABEL[item.reply.mode]} · {item.reply.mode === "marketing" ? item.reply.text : directSummary(item.reply, true)}</p>}
      </li>;
    })}</ul>
    {closure ? <p className="inquiry-request-status-foot"><span className="inquiry-req-state is-complete">{closure.kind === "reflected" ? "답변 초안에 반영함" : "부서 직접 연락"} {md(closure.at)}</span></p>
      : status === "reflect" && canAct && <p className="inquiry-request-status-foot">{mailAnswer
        ? <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.reflectCase(caseId)}>답변에 반영</button>
        : <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.closeCase(caseId)}>답변 완료</button>}</p>}
  </div>;
}

function SentAnswerCard({ inquiry }: { inquiry: Inquiry }) {
  const sent = [...inquiry.messages].reverse().find((message) => message.kind === "답변");
  return <div className="mail-card">
    <div className="card-heading"><h2>보낸 답변</h2>{sent && <span className="inquiry-note">{mdTime(sent.at)} 보냄 · 발송 시뮬레이션</span>}</div>
    {sent ? <>
      {sent.subject && <p className="inquiry-mail-subject">{sent.subject}</p>}
      <p className="inquiry-mail-body is-sent">{sent.body}</p>
      {sent.attachments?.length ? <AttachmentChips files={sent.attachments} /> : null}
    </> : <p className="inquiry-note">보낸 답변 기록이 없어요.</p>}
  </div>;
}

function DirectContactCard({ requests }: { requests: DepartmentRequest[] }) {
  const direct = activeRequests(requests).flatMap((item) => item.reply?.mode === "direct" ? [{ department: item.department, reply: item.reply }] : []);
  return <div className="mail-card">
    <div className="card-heading"><h2>부서 직접 연락</h2></div>
    <div className="inquiry-direct-list">{direct.map(({ department, reply }) => <dl key={department} className="inquiry-evidence">
      <div><dt>부서</dt><dd>{department}</dd></div>
      <div><dt>연락한 날</dt><dd>{reply.contactedAt.replaceAll("-", ".")}</dd></div>
      <div><dt>결과</dt><dd>{reply.result}{reply.salesLead ? " · 영업 문의 집계" : ""}</dd></div>
      {reply.memo && <div><dt>메모</dt><dd>{reply.memo}</dd></div>}
    </dl>)}</div>
  </div>;
}

function InterimCard({ inquiry }: { inquiry: Inquiry }) {
  const flow = useReplyFlow();
  const [text, setText] = useState(() => interimText(inquiry, flow.signature));
  const [files, setFiles] = useState<Attachment[]>([]);
  return <div className="mail-card inquiry-compose">
    <div className="card-heading"><h2>중간 답변</h2><SimulationBadge label="발송 시뮬레이션" tip="실제 메일은 발송되지 않아요" /></div>
    {inquiry.interimSentAt ? <p className="inquiry-note">{md(inquiry.interimSentAt)} 중간 답변을 보냈어요. 부서 회신을 답변에 반영하면 이 자리에 정식 답변 초안이 채워져요.</p> : <>
      <textarea value={text} onChange={(event) => setText(event.target.value)} rows={6} aria-label="중간 답변" />
      <AttachmentPicker files={files} onChange={setFiles} />
      <div className="inquiry-compose-actions">
        <p className="inquiry-note">보내도 상태는 부서 확인중 그대로예요 · 한 번만 보낼 수 있어요</p>
        <button type="button" className="primary-button" disabled={!text.trim() || flow.busy} onClick={() => flow.sendInterim(inquiry.id, text.trim(), files)}><Send size={15} /> 중간 답변 보내기</button>
      </div>
    </>}
  </div>;
}

function sameFiles(a: Attachment[], b: Attachment[]) { return a.length === b.length && a.every((file, index) => file.id === b[index].id); }

/** 답변 초안. 답변 대기: [임시 저장][검토 요청] / 검토 대기: [수정 요청][승인 후 발송]. 왼쪽은 둘 다 [답변 불필요] */
/** directClose: 검토 대기 + 모두 고객에게 직접 연락 → 확인만 하는 단계라 [승인 후 발송](보조) · [답변 완료](주요) 두 개만 */
function DraftCard({ inquiry, reflected, directClose }: { inquiry: Inquiry; reflected: boolean; directClose: boolean }) {
  const flow = useReplyFlow();
  const [text, setText] = useState(inquiry.draft);
  const [files, setFiles] = useState<Attachment[]>(inquiry.draftAttachments);
  const [confirm, setConfirm] = useState(false);
  const [revisionOpen, setRevisionOpen] = useState(false);
  const review = inquiry.status === "review";
  const dirty = text !== inquiry.draft || !sameFiles(files, inquiry.draftAttachments);
  return <div className="mail-card inquiry-compose">
    <div className="card-heading"><div className="inquiry-card-title"><h2>답변 초안</h2>{dirty && <StatusText tone="warning">저장 안 됨</StatusText>}</div><div className="inquiry-card-title">{reflected && <StatusText tone="muted">부서 회신 반영</StatusText>}<SimulationBadge label="발송 시뮬레이션" tip="실제 메일은 발송되지 않아요" /></div></div>
    {inquiry.revisionNote && !review && <div className="info-banner inquiry-revision-note"><span>수정 요청: {inquiry.revisionNote.note} · {md(inquiry.revisionNote.at)}</span></div>}
    <textarea value={text} onChange={(event) => setText(event.target.value)} rows={10} aria-label="답변 초안" />
    <AttachmentPicker files={files} onChange={setFiles} />
    {inquiry.directNotes?.length ? <div className="inquiry-direct-notes"><strong>참고 · 부서가 고객에게 직접 연락한 결과</strong><ul>{inquiry.directNotes.map((line) => <li key={line}>{line}</li>)}</ul></div> : null}
    <div className="inquiry-compose-actions">
      {!directClose && <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => flow.markNoReply(inquiry.id)}>답변 불필요</button>}
      <span className="inquiry-spacer" />
      {directClose ? <>
        <button type="button" className="secondary-button" disabled={!text.trim() || flow.busy} onClick={() => setConfirm(true)}><Send size={15} /> 승인 후 발송</button>
        <button type="button" className="primary-button" disabled={flow.busy} onClick={() => flow.closeCase(inquiry.id)}>답변 완료</button>
      </> : review ? <>
        <button type="button" className="secondary-button" disabled={flow.busy} onClick={() => setRevisionOpen(true)}>수정 요청</button>
        <button type="button" className="primary-button" disabled={!text.trim() || flow.busy} onClick={() => setConfirm(true)}><Send size={15} /> 승인 후 발송</button>
      </> : <>
        <button type="button" className="secondary-button" disabled={!dirty || flow.busy} onClick={() => flow.saveDraft(inquiry.id, text, files)}>임시 저장</button>
        <button type="button" className="primary-button" disabled={!text.trim() || flow.busy} onClick={() => flow.requestReview(inquiry.id, text, files)}>검토 요청</button>
      </>}
    </div>
    {confirm && <ConfirmDialog title="승인 후 발송" confirmLabel="승인 후 발송" busy={flow.busy} onClose={() => setConfirm(false)} onConfirm={async () => { await flow.sendAnswer(inquiry.id, text.trim(), files); setConfirm(false); }}>
      <p><strong>{inquiry.name}</strong>님에게 이 답변을 보낼까요? 보내면 답변 완료가 돼요.</p>
      <p className="send-confirm-note">실제 메일은 보내지 않고 주고받은 내용에 기록만 해요.</p>
    </ConfirmDialog>}
    {revisionOpen && <RevisionDialog busy={flow.busy} onClose={() => setRevisionOpen(false)} onConfirm={async (note) => { if (await flow.requestRevision(inquiry.id, note, text, files)) setRevisionOpen(false); }} />}
  </div>;
}

/** [수정 요청] 메모 한 줄(필수) → 답변 대기로 돌아감 */
function RevisionDialog({ busy, onClose, onConfirm }: { busy: boolean; onClose: () => void; onConfirm: (note: string) => void }) {
  useModalClose({ onClose, busy });
  const [note, setNote] = useState("");
  if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop confirmation-backdrop" role="presentation"><div className="send-confirm-modal" role="dialog" aria-modal="true" aria-labelledby="revision-title">
    <div className="send-confirm-head"><h2 id="revision-title">수정 요청</h2></div>
    <p>무엇을 고쳐야 하는지 한 줄로 적어 주세요. 이 문의는 답변 대기로 돌아가요.</p>
    <label className="inquiry-form-field"><span>메모 <b className="inquiry-required">*</b></span><input className="inquiry-revision-input" value={note} onChange={(event) => setNote(event.target.value)} /></label>
    <div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!note.trim() || busy} onClick={() => onConfirm(note)}>수정 요청</button></div>
  </div></div>, document.body);
}

// ---------------------------------------------------------------------------
// 부서 확인 요청 창
// ---------------------------------------------------------------------------

function DepartmentRequestModal({ subject, recommended, onClose, onSend }: { subject: CaseSubject; recommended?: DepartmentName; onClose: () => void; onSend: (items: { department: DepartmentName; ask: string }[], dueDate: string) => void }) {
  const flow = useReplyFlow();
  useModalClose({ onClose, busy: flow.busy });
  const after = (n: number) => addBusinessDays(flow.today, n, flow.holidays);
  const [picked, setPicked] = useState<DepartmentName[]>(recommended ? [recommended] : []);
  const [asks, setAsks] = useState<Partial<Record<DepartmentName, string>>>({});
  const [due, setDue] = useState("");
  const toggle = (name: DepartmentName) => setPicked((list) => list.includes(name) ? list.filter((item) => item !== name) : DEPARTMENTS.map((item) => item.name).filter((item) => item === name || list.includes(item)));
  const ready = picked.length > 0 && Boolean(due) && picked.every((name) => asks[name]?.trim());
  if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal inquiry-modal" role="dialog" aria-modal="true" aria-labelledby="dept-request-title">
    <div className="modal-header"><div><h2 id="dept-request-title">부서 확인 요청</h2><p>{subject.name}{subject.title ? ` ${subject.title}` : ""} · {subject.company} · {firstLine(subject.body).slice(0, 60)}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={18} /></button></div>
    <div className="inquiry-modal-body">
      <section><h3>받을 부서 <small>여러 개 고를 수 있어요</small></h3>
        <div className="inquiry-dept-cards">{DEPARTMENTS.map((dept) => <button key={dept.name} type="button" className={picked.includes(dept.name) ? "selected" : ""} aria-pressed={picked.includes(dept.name)} onClick={() => toggle(dept.name)}><strong>{dept.name}</strong><span>{dept.handles.join(" · ")}</span></button>)}</div>
      </section>
      {picked.length > 0 && <section><h3>요청 사항</h3>
        <div className="inquiry-ask-list">{picked.map((name) => <label key={name}><span>{name}</span><textarea rows={2} value={asks[name] ?? ""} onChange={(event) => setAsks((value) => ({ ...value, [name]: event.target.value }))} placeholder={`${name}에 확인할 내용을 적어 주세요`} /></label>)}</div>
      </section>}
      <section><h3>회신 기한 <b className="inquiry-required">*</b></h3>
        <div className="inquiry-due-row"><DatePicker value={due} onChange={setDue} ariaLabel="회신 기한" />{[1, 2, 3].map((n) => <button key={n} type="button" className={`secondary-button ${due === after(n) ? "is-on" : ""}`} onClick={() => setDue(after(n))}>{n}영업일 후</button>)}</div>
        <p className="inquiry-note">고른 부서 모두 같은 기한이에요. 주말·공휴일은 빼고 계산해요.</p>
      </section>
      <section><h3>함께 보내는 고객 근거 <small>자동</small></h3><CustomerEvidence subject={subject} compact /></section>
    </div>
    <div className="modal-footer">
      <p className="inquiry-note">요청을 보내면 이 문의는 &lsquo;부서 확인중&rsquo;이 돼요. 고객에게 중간 답변이 필요하면 문의 답변 화면에서 보낼 수 있어요.</p>
      <div><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!ready || flow.busy} onClick={() => onSend(picked.map((name) => ({ department: name, ask: asks[name] ?? "" })), due)}><Send size={15} /> 요청 보내기</button></div>
    </div>
  </div></div>, document.body);
}

// ---------------------------------------------------------------------------
// 문의 등록 창
// ---------------------------------------------------------------------------

type Person = Attendance;

function RegisterInquiryModal({ people, onClose, onSave }: { people: Inquiry[]; onClose: () => void; onSave: (input: NewInquiryInput) => void }) {
  const flow = useReplyFlow();
  useModalClose({ onClose, busy: flow.busy });
  const [search, setSearch] = useState("");
  const [person, setPerson] = useState<Person>({ name: "", title: "", company: "", email: "" });
  const [linked, setLinked] = useState(false);
  const [channel, setChannel] = useState<InquiryChannel>("감사 메일");
  const [category, setCategory] = useState<InquiryCategory>("영업 문의");
  const [receivedAt, setReceivedAt] = useState(flow.today);
  const [body, setBody] = useState("");
  // 기존 참석자 = 사람 + 행사 한 줄씩 (같은 사람이 여러 행사에 참석했으면 행사마다 한 줄). API 모드면 참석 명단(participation)
  const [directory, setDirectory] = useState<Attendance[]>([]);
  const { loadAttendees } = flow;
  useEffect(() => {
    let cancelled = false;
    loadAttendees(people).then((rows) => { if (!cancelled) setDirectory(rows); }).catch(() => { if (!cancelled) setDirectory([]); });
    return () => { cancelled = true; };
  }, [loadAttendees, people]);
  const matches = search.trim() ? directory.filter((item) => matchesQuery(search, item.name, item.company, item.email, item.title, item.eventName)).slice(0, 8) : [];
  const setField = (field: "name" | "title" | "company" | "email", value: string) => { setPerson((current) => ({ ...current, [field]: value })); setLinked(false); };
  const ready = person.name.trim() && receivedAt && body.trim();
  if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal inquiry-modal" role="dialog" aria-modal="true" aria-labelledby="register-title">
    <div className="modal-header"><div><h2 id="register-title">문의 등록</h2><p>메일 밖(전화·대면 등)이나 직접 받은 문의를 목록에 넣어요.</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={18} /></button></div>
    <div className="inquiry-modal-body">
      <section><h3>고객 <small>기존 참석자에서 찾거나 직접 입력해요</small></h3>
        <label className="search-input inquiry-search"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="기존 참석자 이름, 회사, 이메일 검색" aria-label="기존 참석자 검색" /></label>
        {matches.length > 0 && <ul className="inquiry-person-matches">{matches.map((item) => <li key={`${item.email}|${item.eventId}`}><button type="button" onClick={() => { setPerson({ ...item }); setLinked(true); setSearch(""); }}><strong>{item.name}</strong> · {[item.title, item.company, item.eventName].filter(Boolean).join(" · ")}</button></li>)}</ul>}
        {search.trim() && matches.length === 0 && <p className="inquiry-note">찾는 참석자가 없어요. 아래에 직접 입력해 주세요.</p>}
        <div className="inquiry-form-grid">
          <label><span>이름 <b className="inquiry-required">*</b></span><input value={person.name} onChange={(event) => setField("name", event.target.value)} /></label>
          <label><span>회사</span><input value={person.company} onChange={(event) => setField("company", event.target.value)} /></label>
          <label><span>직함</span><input value={person.title} onChange={(event) => setField("title", event.target.value)} /></label>
          <label><span>이메일</span><input type="email" value={person.email} onChange={(event) => setField("email", event.target.value)} /></label>
        </div>
        {linked && <p className="inquiry-note">기존 참석자와 연결했어요{person.eventName ? ` · ${person.eventName}` : ""}{person.preQuestion ? ` · 사전 질문: ${person.preQuestion}` : ""}</p>}
      </section>
      <section className="inquiry-form-grid">
        <label><span>접수 경로</span><select value={channel} onChange={(event) => setChannel(event.target.value as InquiryChannel)}>{INQUIRY_CHANNELS.map((item) => <option key={item}>{item}</option>)}</select></label>
        <label><span>분류</span><select value={category} onChange={(event) => setCategory(event.target.value as InquiryCategory)}>{INQUIRY_CATEGORIES.map((item) => <option key={item}>{item}</option>)}</select></label>
        <div className="inquiry-form-field"><span>접수일 <b className="inquiry-required">*</b></span><DatePicker value={receivedAt} onChange={setReceivedAt} clearable={false} ariaLabel="접수일" /></div>
      </section>
      <section><label className="inquiry-form-field"><span>문의 내용 <b className="inquiry-required">*</b></span><textarea rows={6} value={body} onChange={(event) => setBody(event.target.value)} /></label></section>
    </div>
    <div className="modal-footer">
      <p className="inquiry-note">등록하면 답변 대기로 목록 맨 위에 추가돼요.{flow.mode === "sample" ? " 예시 데이터라 새로고침하면 사라져요." : ""}</p>
      <div><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!ready || flow.busy} onClick={() => onSave({ ...person, name: person.name.trim(), company: person.company.trim(), title: person.title.trim(), email: person.email.trim(), channel, category, receivedAt, body: body.trim() })}><Plus size={15} /> 문의 등록</button></div>
    </div>
  </div></div>, document.body);
}

