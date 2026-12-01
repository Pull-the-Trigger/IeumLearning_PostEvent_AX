"use client";

/** 부서별 요청함 (부서 담당자가 보는 화면). 데이터·동작은 components/department-inbox-flow.tsx (API, 안 되면 예시 데이터) */
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { createPortal } from "react-dom";
import { ArrowRightLeft, Send, X } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { CountBoxes, CustomerEvidence, InquiryFilterBar, NewDot, StarName, matchesQuery } from "@/components/inquiry-common";
import { InboxFlowProvider, useInboxFlow } from "@/components/department-inbox-flow";
import { DatePicker } from "@/components/mail-common";
import { PageHeader } from "@/components/page-header";
import { StatusText } from "@/components/status-text";
import {
  DEPARTMENTS, DIRECT_RESULTS, REPLY_MODE_LABEL, REQUEST_STATUS_LABEL, REQUEST_STATUS_TONE, SALES_LEAD_LABEL, EMPTY_PERIOD, inPeriod, isPeriodSet, md, requestOverdue,
  type CaseSubject, type DepartmentName, type DepartmentReply, type DepartmentRequest, type DirectResult, type Period, type RequestStatus,
} from "@/lib/inquiry-data";
import { useModalClose } from "@/lib/use-modal-close";

const STATUS_CHIPS: RequestStatus[] = ["checking", "replied", "transferred"];

/**
 * 처음 선택하는 부서 탭. 로그인 붙이기 전까지는 "선택한 부서 탭 = 내 부서"로 보고 그 탭의 요청에 회신·이관한다.
 * 로그인을 붙이면 여기서 로그인 사용자의 부서를 돌려주도록 바꾼다.
 */
/** 처음 탭: ?dept=부서 (홈 부서별 요청함 줄에서 들어옴)가 있는 부서면 그 부서, 아니면 영업 */
function initialDepartment(dept: string | null): DepartmentName {
  return DEPARTMENTS.find((item) => item.name === dept)?.name ?? "영업";
}

export function DepartmentInboxPage() {
  return <InboxFlowProvider><InboxScreen /></InboxFlowProvider>;
}

function InboxScreen() {
  const flow = useInboxFlow();
  /** 선택한 부서 탭 = 내 부서 */
  const dept = useSearchParams().get("dept");
  const [tab, setTab] = useState<DepartmentName>(() => initialDepartment(dept));
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [status, setStatus] = useState<RequestStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [period, setPeriod] = useState<Period>(EMPTY_PERIOD);

  const hasFilter = status !== "all" || Boolean(query) || overdueOnly || isPeriodSet(period);
  const resetFilters = () => { setStatus("all"); setQuery(""); setOverdueOnly(false); setPeriod(EMPTY_PERIOD); };
  const inTab = flow.requests.filter((item) => item.department === tab);
  const count = (statusKey: RequestStatus) => inTab.filter((item) => item.status === statusKey).length;
  const overdue = (item: DepartmentRequest) => requestOverdue(item, flow.today);
  const overdueCount = inTab.filter(overdue).length;
  const filtered = inTab.filter((item) => {
    const subject = flow.subjectOf(item.caseId);
    return (status === "all" || item.status === status) && (!overdueOnly || overdue(item)) && inPeriod(item.sentAt, period)
      && matchesQuery(query, subject?.name, subject?.title, subject?.email, subject?.company, item.ask, subject?.body);
  }).sort((a, b) => Number(b.unread) - Number(a.unread) || Number(a.status !== "checking") - Number(b.status !== "checking") || a.dueDate.localeCompare(b.dueDate));
  const selected = filtered.find((item) => item.id === selectedId) ?? filtered[0];
  const select = (item: DepartmentRequest) => { setSelectedId(item.id); flow.openRequest(item.id); };

  const header = <PageHeader href="/requests/collaboration" badge={flow.mode === "sample" ? "예시 데이터" : undefined} actions={flow.loadError
    ? <span className="inquiry-load-error" title={`백엔드 연결 실패: ${flow.loadError}`}><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button type="button" className="text-button" onClick={flow.reload}>다시 시도하기</button></span>
    : undefined} />;
  if (flow.mode === "loading") return <div className="mail-page inquiry-page department-inbox-page">{header}<section className="mail-card"><p className="inquiry-note">불러오는 중…</p></section></div>;

  return <div className="mail-page inquiry-page department-inbox-page">
    {header}
    {flow.actionError && <div className="info-banner inquiry-action-error" role="alert"><StatusText tone="danger">저장하지 못했습니다</StatusText><span>{flow.actionError}</span><button type="button" className="text-button" onClick={flow.clearActionError}>닫기</button></div>}

    <div className="inquiry-dept-tabs" role="tablist" aria-label="부서">{DEPARTMENTS.map((dept) => {
      const list = flow.requests.filter((item) => item.department === dept.name);
      const hasNew = list.some((item) => item.unread && item.status === "checking");
      return <button key={dept.name} type="button" role="tab" aria-selected={tab === dept.name} className={tab === dept.name ? "selected" : ""} onClick={() => { setTab(dept.name); setSelectedId(null); }}>
        {dept.name} <span>{list.filter((item) => item.status === "checking").length}</span>{hasNew && <i className="inquiry-tab-dot" aria-label="새 요청 있음" />}
      </button>;
    })}</div>

    <CountBoxes items={[
      { label: "새 요청", count: inTab.filter((item) => item.unread && item.status === "checking").length, newDot: true },
      { label: "확인중", count: count("checking"), tone: "pending" },
      { label: "회신 완료", count: count("replied"), tone: "complete" },
      { label: "기한 지남", count: overdueCount, tone: "danger" },
    ]} />
    <InquiryFilterBar
      chips={[{ key: "all" as const, label: "전체", count: inTab.length }, ...STATUS_CHIPS.map((key) => ({ key, label: REQUEST_STATUS_LABEL[key], count: count(key) }))]}
      active={status} onChip={setStatus} query={query} onQuery={setQuery} period={period} onPeriod={setPeriod} periodBasis="요청일 기준" today={flow.today} overdueOnly={overdueOnly} onOverdueOnly={setOverdueOnly} overdueCount={overdueCount} onReset={resetFilters} canReset={hasFilter} />

    <div className="inquiry-work">
      <section className="mail-card inquiry-list-card" aria-label="요청 목록">
        {filtered.length === 0 ? <EmptyState message={inTab.length ? "조건에 맞는 요청이 없어요. 필터를 바꿔 보세요." : `${tab}에 온 요청이 없어요.`} /> : <ul className="inquiry-list">{filtered.map((item) => {
          const subject = flow.subjectOf(item.caseId);
          return <li key={item.id}><button type="button" className={selected?.id === item.id ? "selected" : ""} onClick={() => select(item)}>
            <span className="inquiry-row-main">
              <strong>{item.unread && item.status === "checking" && <NewDot />}{subject ? <StarName name={subject.name} title={subject.title} /> : "—"}{subject?.company && <small className="inquiry-row-company"> · {subject.company}</small>}</strong>
              <span className="inquiry-row-text">{item.ask}</span>
              <small>{item.origin} · {item.requester}</small>
              <span className="inquiry-row-meta">회신 기한 {md(item.dueDate)}{overdue(item) && <span className="status-text status-outline status-danger">기한 지남</span>}</span>
            </span>
            <StatusText tone={REQUEST_STATUS_TONE[item.status]}>{REQUEST_STATUS_LABEL[item.status]}</StatusText>
          </button></li>;
        })}</ul>}
      </section>
      {selected ? <RequestDetail key={selected.id} request={selected} subject={flow.subjectOf(selected.caseId)} /> : <section className="mail-card"><EmptyState message="왼쪽에서 요청을 골라 주세요." /></section>}
    </div>
  </div>;
}

function RequestDetail({ request, subject }: { request: DepartmentRequest; subject?: CaseSubject }) {
  const flow = useInboxFlow();
  const interimSentAt = flow.interimOf(request.caseId);
  const [transferOpen, setTransferOpen] = useState(false);
  return <section className="inquiry-detail" aria-label="요청 상세">
    <div className="mail-card inquiry-head-card">
      <div className="inquiry-head-who">
        <h2>{subject ? <StarName name={subject.name} title={subject.title} /> : "—"}<StatusText tone={REQUEST_STATUS_TONE[request.status]}>{REQUEST_STATUS_LABEL[request.status]}</StatusText></h2>
        <p>{[subject?.company, request.origin, `${request.requester} ${md(request.sentAt)}`].filter(Boolean).join(" · ")}</p>
      </div>
      <div className="inquiry-head-due"><span>회신 기한</span><strong>{md(request.dueDate)}</strong>{requestOverdue(request, flow.today) && <span className="status-text status-outline status-danger">기한 지남</span>}</div>
    </div>

    <div className="mail-card">
      <div className="card-heading"><h2>요청 내용</h2></div>
      {request.transferredFrom && <p className="inquiry-note inquiry-transfer-note">{request.transferredFrom}에서 이관 · {request.transferReason}</p>}
      <p className="inquiry-ask">{request.ask}</p>
      {subject && <div className="inquiry-original"><span>{subject.bodyLabel ?? "고객 문의 원문"}</span><p>{subject.body}</p></div>}
      {interimSentAt && <p className="inquiry-note">마케팅 팀이 고객에게 {md(interimSentAt)} 중간 답변을 보냈어요</p>}
    </div>

    {subject && <div className="mail-card"><div className="card-heading"><h2>고객 근거</h2></div><CustomerEvidence subject={subject} /></div>}

    <div className="mail-card inquiry-reply-card">
      <div className="card-heading"><h2>회신</h2><span className="inquiry-note">마케팅 팀에게 가는 내부 회신</span></div>
      {request.status === "checking" ? <ReplyForm today={flow.today} busy={flow.busy} onTransfer={() => setTransferOpen(true)} onSend={(reply) => flow.replyRequest(request.id, reply)} />
        : request.status === "replied" && request.reply ? <ReplySummary reply={request.reply} repliedAt={request.repliedAt} />
          : <p className="inquiry-note">{request.transferredTo}(으)로 이관했어요 · {request.transferReason}</p>}
    </div>

    {transferOpen && <TransferModal from={request.department} busy={flow.busy} error={flow.actionError} onClose={() => setTransferOpen(false)} onTransfer={async (to, reason) => { if (await flow.transferRequest(request.id, to, reason)) setTransferOpen(false); }} />}
  </section>;
}

function ReplyForm({ today, busy, onTransfer, onSend }: { today: string; busy: boolean; onTransfer: () => void; onSend: (reply: DepartmentReply) => Promise<boolean> }) {
  const [mode, setMode] = useState<DepartmentReply["mode"] | null>(null);
  const [text, setText] = useState("");
  const [contactedAt, setContactedAt] = useState("");
  const [result, setResult] = useState<DirectResult | "">("");
  const [salesLead, setSalesLead] = useState(false);
  const [memo, setMemo] = useState("");
  const ready = mode === "marketing" ? Boolean(text.trim()) : mode === "direct" ? Boolean(contactedAt && result) : false;
  const send = () => {
    if (mode === "marketing") onSend({ mode, text: text.trim() });
    else if (mode === "direct" && result) onSend({ mode, contactedAt, result, salesLead, memo: memo.trim() });
  };
  return <>
    <div className="inquiry-mode-buttons" role="radiogroup" aria-label="처리 방식">
      <button type="button" role="radio" aria-checked={mode === "marketing"} className={mode === "marketing" ? "selected" : ""} onClick={() => setMode("marketing")}><strong>마케팅 팀에 회신</strong><span>확인한 내용을 적으면 마케팅 팀이 고객에게 답변해요</span></button>
      <button type="button" role="radio" aria-checked={mode === "direct"} className={mode === "direct" ? "selected" : ""} onClick={() => setMode("direct")}><strong>고객에게 직접 연락</strong><span>연락한 뒤 결과를 적어 주세요</span></button>
    </div>
    {mode === "marketing" && <label className="inquiry-form-field"><span>회신 내용</span><textarea rows={5} value={text} onChange={(event) => setText(event.target.value)} /></label>}
    {mode === "direct" && <div className="inquiry-direct-form">
      <div className="inquiry-direct-row">
        <div className="inquiry-form-field"><span>연락한 날 <b className="inquiry-required">*</b></span><DatePicker value={contactedAt} onChange={setContactedAt} max={today} ariaLabel="연락한 날" /></div>
        <label className="inquiry-form-field inquiry-direct-result"><span>결과 <b className="inquiry-required">*</b></span>
          <select value={result} onChange={(event) => setResult(event.target.value as DirectResult)}>
            <option value="" disabled>결과 선택</option>
            {DIRECT_RESULTS.map((item) => <option key={item.value} value={item.value}>{item.value} — {item.hint}</option>)}
          </select>
        </label>
      </div>
      <label className="inquiry-direct-check"><input type="checkbox" checked={salesLead} onChange={(event) => setSalesLead(event.target.checked)} /> {SALES_LEAD_LABEL}</label>
      <label className="inquiry-form-field"><span>메모</span><textarea rows={3} value={memo} onChange={(event) => setMemo(event.target.value)} placeholder="연락 결과나 마케팅 팀에 전달할 내용을 적어 주세요." /></label>
    </div>}
    <div className="inquiry-compose-actions">
      <button type="button" className="secondary-button" disabled={busy} onClick={onTransfer}><ArrowRightLeft size={15} /> 다른 부서로 이관</button>
      <span className="inquiry-spacer" />
      <button type="button" className="primary-button" disabled={!ready || busy} onClick={send}><Send size={15} /> 회신 보내기</button>
    </div>
  </>;
}

function ReplySummary({ reply, repliedAt }: { reply: DepartmentReply; repliedAt?: string }) {
  return <dl className="inquiry-evidence">
    <div><dt>처리 방식</dt><dd>{REPLY_MODE_LABEL[reply.mode]}</dd></div>
    {reply.mode === "marketing" ? <div><dt>회신 내용</dt><dd>{reply.text}</dd></div> : <>
      <div><dt>연락한 날</dt><dd>{reply.contactedAt.replaceAll("-", ".")}</dd></div>
      <div><dt>결과</dt><dd>{reply.result}{reply.salesLead ? " · 영업 문의 집계" : ""}</dd></div>
      {reply.memo && <div><dt>메모</dt><dd>{reply.memo}</dd></div>}
    </>}
    <div><dt>회신한 날</dt><dd>{repliedAt ? repliedAt.replaceAll("-", ".") : "—"}</dd></div>
  </dl>;
}

function TransferModal({ from, busy, error, onClose, onTransfer }: { from: DepartmentName; busy: boolean; error: string; onClose: () => void; onTransfer: (to: DepartmentName, reason: string) => void }) {
  useModalClose({ onClose, busy });
  const [to, setTo] = useState<DepartmentName | null>(null);
  const [reason, setReason] = useState("");
  if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop" role="presentation"><div className="recipient-modal inquiry-modal inquiry-modal-sm" role="dialog" aria-modal="true" aria-labelledby="transfer-title">
    <div className="modal-header"><div><h2 id="transfer-title">다른 부서로 이관</h2></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={18} /></button></div>
    <div className="inquiry-modal-body">
      <section><h3>받을 부서</h3>
        <div className="inquiry-dept-cards">{DEPARTMENTS.filter((dept) => dept.name !== from).map((dept) => <button key={dept.name} type="button" className={to === dept.name ? "selected" : ""} aria-pressed={to === dept.name} onClick={() => setTo(dept.name)}><strong>{dept.name}</strong><span>{dept.handles.join(" · ")}</span></button>)}</div>
      </section>
      <section><label className="inquiry-form-field"><span>이관 사유 <b className="inquiry-required">*</b></span><textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} /></label></section>
      {error && <p className="inquiry-note" role="alert"><StatusText tone="danger">이관하지 못했습니다</StatusText> {error}</p>}
    </div>
    <div className="modal-footer"><span /><div><button className="secondary-button" type="button" disabled={busy} onClick={onClose}>취소</button><button className="primary-button" type="button" disabled={!to || !reason.trim() || busy} onClick={() => to && onTransfer(to, reason)}><ArrowRightLeft size={15} /> 다른 부서로 이관</button></div></div>
  </div></div>, document.body);
}
