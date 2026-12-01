"use client";

/**
 * 문의 처리 세 화면(문의 답변 · 부서별 요청함 · 부서 회신 모아보기)의 예시 데이터 상태. API 가 안 될 때만 쓴다.
 * 세 화면은 모두 백엔드 API 를 먼저 부르고(components/inquiry-reply-flow.tsx · department-inbox-flow.tsx · department-replies-flow.tsx),
 * 불러오기에 실패하면 이 상태로 보여 준다 ("예시 데이터" 배지).
 * app/requests/layout.tsx 가 감싸므로 예시 모드에서는 화면을 옮겨 다녀도 이어진다. 새로고침하면 처음 예시 데이터로 돌아간다.
 * 실제 메일·사내 알림·저장은 하지 않는다.
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import {
  INQUIRY_TODAY, REQUESTER, directNote, exampleClosures, exampleInquiries, examplePersonalMailCases, exampleRequests, finalDraft, activeRequests, readyForReview,
  type Attachment, type CaseClosure, type CaseSubject, type DepartmentName, type DepartmentReply, type DepartmentRequest, type Inquiry, type InquiryCategory, type InquiryChannel,
} from "@/lib/inquiry-data";

export type NewInquiryInput = { name: string; company: string; title: string; email: string; channel: InquiryChannel; category: InquiryCategory; receivedAt: string; body: string; eventId?: string; eventName?: string; preQuestion?: string; consent?: boolean };

type Flow = {
  today: string;
  inquiries: Inquiry[];
  requests: DepartmentRequest[];
  /** 끝낸 건: 답변에 반영(reflected) / 답변 완료(direct) + 날짜 */
  closures: Record<string, CaseClosure>;
  subjectOf: (caseId: string) => CaseSubject | undefined;
  inquiryOf: (caseId: string) => Inquiry | undefined;
  requestsOf: (caseId: string) => DepartmentRequest[];
  registerInquiry: (input: NewInquiryInput) => string;
  sendDepartmentRequest: (caseId: string, items: { department: DepartmentName; ask: string }[], dueDate: string) => void;
  openRequest: (id: string) => void;
  replyRequest: (id: string, reply: DepartmentReply) => void;
  transferRequest: (id: string, to: DepartmentName, reason: string) => void;
  sendInterim: (inquiryId: string, text: string, attachments: Attachment[]) => void;
  reflectCase: (caseId: string) => void;
  closeCase: (caseId: string) => void;
  markNoReply: (inquiryId: string) => void;
  saveDraft: (inquiryId: string, text: string, attachments: Attachment[]) => void;
  /** [검토 요청] 답변 대기 → 검토 대기 (수정 요청 메모는 지움) */
  requestReview: (inquiryId: string, text: string, attachments: Attachment[]) => void;
  /** [수정 요청] 검토 대기 → 답변 대기 + 메모 */
  requestRevision: (inquiryId: string, note: string) => void;
  sendAnswer: (inquiryId: string, text: string, attachments: Attachment[]) => void;
};

const FlowContext = createContext<Flow | null>(null);

export function useInquiryFlow() {
  const flow = useContext(FlowContext);
  if (!flow) throw new Error("useInquiryFlow 는 InquiryFlowProvider 안에서만 씁니다");
  return flow;
}

function nowAt() { return `${INQUIRY_TODAY} ${new Date().toTimeString().slice(0, 5)}`; }

export function InquiryFlowProvider({ children }: { children: React.ReactNode }) {
  const [inquiries, setInquiries] = useState<Inquiry[]>(exampleInquiries);
  const [requests, setRequests] = useState<DepartmentRequest[]>(exampleRequests);
  const [closures, setClosures] = useState<Record<string, CaseClosure>>(exampleClosures);
  const seq = useRef(0);
  const nextId = (prefix: string) => { seq.current += 1; return `${prefix}${String(seq.current).padStart(3, "0")}`; };

  const patchInquiry = useCallback((id: string, patch: (item: Inquiry) => Inquiry) => setInquiries((list) => list.map((item) => item.id === id ? patch(item) : item)), []);

  const subjectOf = useCallback((caseId: string): CaseSubject | undefined => inquiries.find((item) => item.id === caseId) ?? examplePersonalMailCases.find((item) => item.id === caseId), [inquiries]);
  const inquiryOf = useCallback((caseId: string) => inquiries.find((item) => item.id === caseId), [inquiries]);
  const requestsOf = useCallback((caseId: string) => requests.filter((item) => item.caseId === caseId), [requests]);

  const value = useMemo<Flow>(() => ({
    today: INQUIRY_TODAY, inquiries, requests, closures, subjectOf, inquiryOf, requestsOf,

    registerInquiry: (input) => {
      const id = nextId("N");
      // 접수일 + 등록한 시각 (목록은 접수 일시 최신순)
      const at = `${input.receivedAt} ${new Date().toTimeString().slice(0, 5)}`;
      const subject = `${input.channel === "기타" ? "" : "RE: "}${input.body.split("\n")[0].slice(0, 30)}`;
      const inquiry: Inquiry = {
        id, name: input.name, title: input.title, company: input.company, email: input.email, consent: input.consent,
        eventId: input.eventId, eventName: input.eventName, preQuestion: input.preQuestion, channel: input.channel,
        sentContacts: input.channel === "기타" ? [] : [input.channel], body: input.body,
        category: input.category, receivedAt: input.receivedAt, receivedAtTime: at, subject, status: "answer_pending",
        messages: [{ id: `${id}-in`, at, direction: "inbound", kind: "문의", subject, body: input.body }],
        aiTodo: ["직접 등록한 문의 — 담당자 확인 후 답변"], checks: [], draftAttachments: [], recommendedDepartment: input.category === "영업 문의" ? "영업" : "마케팅",
        draft: `${input.name}${input.title ? ` ${input.title}` : ""}님, 문의 주셔서 감사합니다.\n\n\n\n이음러닝 마케팅본부장 드림`,
      };
      setInquiries((list) => [inquiry, ...list]);
      return id;
    },

    sendDepartmentRequest: (caseId, items, dueDate) => {
      const created = items.map((item): DepartmentRequest => ({ id: nextId("Q"), caseId, origin: inquiries.some((inq) => inq.id === caseId) ? "문의 답변" : "맞춤 메일", requester: REQUESTER, department: item.department, ask: item.ask.trim(), dueDate, sentAt: INQUIRY_TODAY, status: "checking", unread: true }));
      setRequests((list) => [...list, ...created]);
      setClosures((map) => { const next = { ...map }; delete next[caseId]; return next; });
      patchInquiry(caseId, (item) => ({ ...item, status: "department" }));
    },

    openRequest: (id) => setRequests((list) => list.map((item) => item.id === id && item.unread ? { ...item, unread: false } : item)),

    /** 회신 뒤 그 문의의 모든 부서가 회신하면(처리 방식 상관없음) 부서 확인중 → 검토 대기 (초안은 그대로, backend reply_request 와 같음) */
    replyRequest: (id, reply) => {
      const next = requests.map((item) => item.id === id ? { ...item, status: "replied" as const, reply, repliedAt: INQUIRY_TODAY, unread: false } : item);
      setRequests(next);
      const caseId = next.find((item) => item.id === id)?.caseId;
      if (caseId && readyForReview(next.filter((item) => item.caseId === caseId), Boolean(closures[caseId]))) {
        patchInquiry(caseId, (item) => item.status === "department" ? { ...item, status: "review" } : item);
      }
    },

    transferRequest: (id, to, reason) => setRequests((list) => {
      const source = list.find((item) => item.id === id);
      if (!source || source.status !== "checking") return list;
      const moved: DepartmentRequest = { ...source, id: nextId("Q"), department: to, status: "checking", unread: true, transferredFrom: source.department, transferReason: reason.trim(), transferredTo: undefined, sentAt: INQUIRY_TODAY };
      return [...list.map((item) => item.id === id ? { ...item, status: "transferred" as const, transferredTo: to, transferReason: reason.trim(), unread: false } : item), moved];
    }),

    sendInterim: (inquiryId, text, attachments) => patchInquiry(inquiryId, (item) => item.interimSentAt ? item : { ...item, interimSentAt: INQUIRY_TODAY, messages: [...item.messages, { id: `${item.id}-interim`, at: nowAt(), direction: "outbound", kind: "중간 답변", body: text, attachments: attachments.length ? attachments : undefined }] }),

    reflectCase: (caseId) => {
      const caseRequests = requests.filter((item) => item.caseId === caseId);
      const notes = activeRequests(caseRequests).flatMap((item) => item.reply?.mode === "direct" ? [directNote(item.department, item.reply)] : []);
      // 상태는 그대로 (검토 대기 / 답변 대기), 초안만 정식 답변으로
      patchInquiry(caseId, (item) => ({ ...item, draft: finalDraft(item, caseRequests), directNotes: notes.length ? notes : undefined }));
      setClosures((map) => ({ ...map, [caseId]: { kind: "reflected", at: INQUIRY_TODAY } }));
    },

    /** [답변 완료]: 모든 부서가 고객에게 직접 연락(안내 완료·추가 진행 예정) → 검토 대기에서 답변 완료 (고객에게 메일은 안 보냄) */
    closeCase: (caseId) => {
      patchInquiry(caseId, (item) => ({ ...item, status: "answered" }));
      setClosures((map) => ({ ...map, [caseId]: { kind: "direct", at: INQUIRY_TODAY } }));
    },

    markNoReply: (inquiryId) => patchInquiry(inquiryId, (item) => ({ ...item, status: "no_reply" })),

    saveDraft: (inquiryId, text, attachments) => patchInquiry(inquiryId, (item) => ({ ...item, draft: text, draftAttachments: attachments })),

    requestReview: (inquiryId, text, attachments) => patchInquiry(inquiryId, (item) => ({ ...item, draft: text, draftAttachments: attachments, status: "review", revisionNote: undefined })),

    requestRevision: (inquiryId, note) => patchInquiry(inquiryId, (item) => ({ ...item, status: "answer_pending", revisionNote: { note: note.trim(), at: INQUIRY_TODAY } })),

    sendAnswer: (inquiryId, text, attachments) => patchInquiry(inquiryId, (item) => ({ ...item, draft: text, draftAttachments: attachments, status: "answered", revisionNote: undefined, messages: [...item.messages, { id: `${item.id}-out-${item.messages.length}`, at: nowAt(), direction: "outbound", kind: "답변", subject: item.subject.startsWith("RE:") ? item.subject : `RE: ${item.subject}`, body: text, attachments: attachments.length ? attachments : undefined }] })),
  }), [inquiries, requests, closures, subjectOf, inquiryOf, requestsOf, patchInquiry]);

  return <FlowContext.Provider value={value}>{children}</FlowContext.Provider>;
}
