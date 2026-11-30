"use client";

/**
 * 문의 답변 화면(/requests/replies)이 쓰는 데이터·동작.
 * - 백엔드(GET /inquiries)가 되면 API 모드: 목록·기준일·서명·기한을 API 값으로, 동작은 API 호출 후 돌려받은 문의로 바꿈.
 * - 백엔드가 안 되면 예시 모드: components/inquiry-flow-provider.tsx 예시 상태를 그대로 씀 ("예시 데이터" 배지).
 * 부서별 요청함은 components/department-inbox-flow.tsx, 모아보기는 components/department-replies-flow.tsx (같은 API DB).
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useInquiryFlow, type NewInquiryInput } from "@/components/inquiry-flow-provider";
import * as api from "@/lib/inquiry-api";
import {
  SIGNATURE, exampleExtraAttendances, inquiryDeadline,
  type Attachment, type Attendance, type CaseClosure, type DepartmentName, type DepartmentRequest, type Inquiry, type InquiryDeadline,
} from "@/lib/inquiry-data";

export type ReplyFlowMode = "loading" | "api" | "sample";

type ReplyFlow = {
  mode: ReplyFlowMode;
  /** 불러오기 실패 이유 (예시 모드일 때) */
  loadError: string;
  reload: () => void;
  /** 처리 중(버튼 막음) · 마지막 저장 실패 문구 */
  busy: boolean;
  actionError: string;
  clearActionError: () => void;
  today: string;
  holidays: string[] | undefined;
  signature: string;
  inquiries: Inquiry[];
  closures: Record<string, CaseClosure>;
  requestsOf: (caseId: string) => DepartmentRequest[];
  deadlineOf: (inquiry: Inquiry) => InquiryDeadline;
  /** 문의 등록의 기존 참석자 (사람 + 행사 한 줄씩) */
  loadAttendees: (people: Inquiry[]) => Promise<Attendance[]>;
  registerInquiry: (input: NewInquiryInput) => Promise<string | null>;
  sendDepartmentRequest: (caseId: string, items: { department: DepartmentName; ask: string }[], dueDate: string) => Promise<boolean>;
  sendInterim: (inquiryId: string, text: string, attachments: Attachment[]) => Promise<boolean>;
  markNoReply: (inquiryId: string) => Promise<boolean>;
  saveDraft: (inquiryId: string, text: string, attachments: Attachment[]) => Promise<boolean>;
  requestReview: (inquiryId: string, text: string, attachments: Attachment[]) => Promise<boolean>;
  /** [수정 요청]: 그때 보던 초안도 같이 저장 */
  requestRevision: (inquiryId: string, note: string, text: string, attachments: Attachment[]) => Promise<boolean>;
  sendAnswer: (inquiryId: string, text: string, attachments: Attachment[]) => Promise<boolean>;
  /** 부서 회신 뒤 동작: [답변에 반영] / [답변 완료](모두 고객에게 직접 연락) */
  reflectCase: (caseId: string) => Promise<boolean>;
  closeCase: (caseId: string) => Promise<boolean>;
};

const ReplyFlowContext = createContext<ReplyFlow | null>(null);

export function useReplyFlow() {
  const flow = useContext(ReplyFlowContext);
  if (!flow) throw new Error("useReplyFlow 는 ReplyFlowProvider 안에서만 씁니다");
  return flow;
}

/** 예시 모드 참석자 목록: 예시 문의 고객 + 추가 참석자 (사람 + 행사 한 줄씩) */
function sampleAttendees(people: Inquiry[]): Attendance[] {
  const seen = new Set<string>();
  const rows: Attendance[] = [...people.map((item): Attendance => ({ name: item.name, title: item.title, company: item.company, email: item.email, consent: item.consent, eventId: item.eventId, eventName: item.eventName, preQuestion: item.preQuestion })), ...exampleExtraAttendances];
  return rows.filter((item) => { const key = `${item.email || item.name}|${item.eventId ?? ""}`; if (!item.eventId || seen.has(key)) return false; seen.add(key); return true; });
}

function errorText(error: unknown) { return error instanceof Error ? error.message : String(error); }

export function ReplyFlowProvider({ children }: { children: React.ReactNode }) {
  const sample = useInquiryFlow();
  const [mode, setMode] = useState<ReplyFlowMode>("loading");
  const [loadError, setLoadError] = useState("");
  const [data, setData] = useState<api.InquiryListResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api.getInquiries()
      .then((response) => { if (!cancelled) { setData(response); setMode("api"); setLoadError(""); } })
      .catch((error: unknown) => { if (!cancelled) { setData(null); setMode("sample"); setLoadError(errorText(error)); } });
    return () => { cancelled = true; };
  }, [attempt]);

  const loadApiAttendees = useCallback(() => api.getAttendees(), []);
  const loadSampleAttendees = useCallback(async (people: Inquiry[]) => sampleAttendees(people), []);
  const reload = useCallback(() => { setMode("loading"); setAttempt((value) => value + 1); }, []);
  const replace = useCallback((inquiry: Inquiry) => setData((current) => current && ({
    ...current,
    inquiries: current.inquiries.some((item) => item.id === inquiry.id) ? current.inquiries.map((item) => item.id === inquiry.id ? inquiry : item) : [inquiry, ...current.inquiries],
  })), []);
  /** API 호출 → 돌려받은 문의로 바꿈. 실패하면 화면 상태는 그대로 두고 오류 문구 */
  const run = useCallback(async (call: () => Promise<Inquiry>) => {
    setBusy(true); setActionError("");
    try { const inquiry = await call(); replace(inquiry); return inquiry; }
    catch (error) { setActionError(errorText(error)); return null; }
    finally { setBusy(false); }
  }, [replace]);

  const value = useMemo<ReplyFlow>(() => {
    const common = { mode, loadError, reload, busy, actionError, clearActionError: () => setActionError("") };
    if (mode === "api" && data) {
      return {
        ...common,
        today: data.today, holidays: data.holidays, signature: data.signature, inquiries: data.inquiries,
        closures: Object.fromEntries(data.inquiries.flatMap((item) => item.closure ? [[item.id, item.closure]] : [])),
        requestsOf: (caseId) => data.inquiries.find((item) => item.id === caseId)?.requests ?? [],
        deadlineOf: (inquiry) => inquiry.deadline ?? null,
        loadAttendees: loadApiAttendees,
        registerInquiry: async (input) => (await run(() => api.registerInquiry({ name: input.name, company: input.company, title: input.title, email: input.email, channel: input.channel, category: input.category, receivedAt: input.receivedAt, body: input.body, eventId: input.eventId })))?.id ?? null,
        sendDepartmentRequest: async (caseId, items, dueDate) => Boolean(await run(() => api.sendInquiryDepartmentRequest(caseId, items, dueDate))),
        sendInterim: async (id, text, attachments) => Boolean(await run(() => api.sendInquiryInterim(id, text, attachments))),
        markNoReply: async (id) => Boolean(await run(() => api.markInquiryNoReply(id))),
        saveDraft: async (id, text, attachments) => Boolean(await run(() => api.saveInquiryDraft(id, text, attachments))),
        requestReview: async (id, text, attachments) => Boolean(await run(() => api.requestInquiryReview(id, text, attachments))),
        requestRevision: async (id, note, text, attachments) => Boolean(await run(() => api.requestInquiryRevision(id, note, text, attachments))),
        sendAnswer: async (id, text, attachments) => Boolean(await run(() => api.sendInquiryAnswer(id, text, attachments))),
        reflectCase: async (id) => Boolean(await run(() => api.reflectInquiry(id))),
        closeCase: async (id) => Boolean(await run(() => api.closeInquiryDirect(id))),
      };
    }
    return {
      ...common,
      today: sample.today, holidays: undefined, signature: SIGNATURE, inquiries: sample.inquiries, closures: sample.closures,
      requestsOf: sample.requestsOf,
      deadlineOf: (inquiry) => inquiryDeadline(inquiry, sample.today),
      loadAttendees: loadSampleAttendees,
      registerInquiry: async (input) => sample.registerInquiry(input),
      sendDepartmentRequest: async (caseId, items, dueDate) => { sample.sendDepartmentRequest(caseId, items, dueDate); return true; },
      sendInterim: async (id, text, attachments) => { sample.sendInterim(id, text, attachments); return true; },
      markNoReply: async (id) => { sample.markNoReply(id); return true; },
      saveDraft: async (id, text, attachments) => { sample.saveDraft(id, text, attachments); return true; },
      requestReview: async (id, text, attachments) => { sample.requestReview(id, text, attachments); return true; },
      requestRevision: async (id, note, text, attachments) => { sample.saveDraft(id, text, attachments); sample.requestRevision(id, note); return true; },
      sendAnswer: async (id, text, attachments) => { sample.sendAnswer(id, text, attachments); return true; },
      reflectCase: async (id) => { sample.reflectCase(id); return true; },
      closeCase: async (id) => { sample.closeCase(id); return true; },
    };
  }, [mode, loadError, reload, busy, actionError, data, run, sample, loadApiAttendees, loadSampleAttendees]);

  return <ReplyFlowContext.Provider value={value}>{children}</ReplyFlowContext.Provider>;
}
