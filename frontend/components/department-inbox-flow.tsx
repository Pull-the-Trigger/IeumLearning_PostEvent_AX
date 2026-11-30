"use client";

/**
 * 부서별 요청함 화면(/requests/collaboration)이 쓰는 데이터·동작.
 * - 백엔드(GET /department-requests)가 되면 API 모드: 요청·문의 요약·기준일을 API 값으로, 동작은 API 호출 후 돌려받은 요청으로 바꿈.
 * - 백엔드가 안 되면 예시 모드: components/inquiry-flow-provider.tsx 예시 상태를 그대로 씀 ("예시 데이터" 배지).
 * 부서 회신 모아보기는 components/department-replies-flow.tsx.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useInquiryFlow } from "@/components/inquiry-flow-provider";
import * as api from "@/lib/department-request-api";
import type { CaseSubject, DepartmentName, DepartmentReply, DepartmentRequest } from "@/lib/inquiry-data";

export type InboxFlowMode = "loading" | "api" | "sample";

type InboxFlow = {
  mode: InboxFlowMode;
  /** 불러오기 실패 이유 (예시 모드일 때) */
  loadError: string;
  reload: () => void;
  /** 처리 중(버튼 막음) · 마지막 저장 실패 문구 */
  busy: boolean;
  actionError: string;
  clearActionError: () => void;
  today: string;
  requests: DepartmentRequest[];
  subjectOf: (caseId: string) => CaseSubject | undefined;
  /** 마케팅 팀이 고객에게 중간 답변을 보낸 날 */
  interimOf: (caseId: string) => string | undefined;
  openRequest: (id: string) => void;
  replyRequest: (id: string, reply: DepartmentReply) => Promise<boolean>;
  transferRequest: (id: string, to: DepartmentName, reason: string) => Promise<boolean>;
};

const InboxFlowContext = createContext<InboxFlow | null>(null);

export function useInboxFlow() {
  const flow = useContext(InboxFlowContext);
  if (!flow) throw new Error("useInboxFlow 는 InboxFlowProvider 안에서만 씁니다");
  return flow;
}

function errorText(error: unknown) { return error instanceof Error ? error.message : String(error); }

export function InboxFlowProvider({ children }: { children: React.ReactNode }) {
  const sample = useInquiryFlow();
  const [mode, setMode] = useState<InboxFlowMode>("loading");
  const [loadError, setLoadError] = useState("");
  const [data, setData] = useState<api.InboxListResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api.getDepartmentRequests()
      .then((response) => { if (!cancelled) { setData(response); setMode("api"); setLoadError(""); } })
      .catch((error: unknown) => { if (!cancelled) { setData(null); setMode("sample"); setLoadError(errorText(error)); } });
    return () => { cancelled = true; };
  }, [attempt]);

  const reload = useCallback(() => { setMode("loading"); setAttempt((value) => value + 1); }, []);
  /** 돌려받은 요청으로 바꾸거나 추가. 쓰기 응답엔 문의 요약이 없어서 같은 문의의 요약을 이어 씀 */
  const merge = useCallback((changed: api.InboxRequest[]) => setData((current) => {
    if (!current) return current;
    const subjectOf = (caseId: string) => current.requests.find((item) => item.caseId === caseId && item.subject)?.subject;
    const list = [...current.requests];
    for (const item of changed) {
      const next = { ...item, subject: item.subject ?? subjectOf(item.caseId) };
      const index = list.findIndex((old) => old.id === item.id);
      if (index >= 0) list[index] = next; else list.push(next);
    }
    return { ...current, requests: list };
  }), []);
  /** API 호출 → 돌려받은 요청으로 바꿈. 실패하면 화면 상태는 그대로 두고 오류 문구 */
  const run = useCallback(async (call: () => Promise<api.InboxRequest[]>) => {
    setBusy(true); setActionError("");
    try { merge(await call()); return true; }
    catch (error) { setActionError(errorText(error)); return false; }
    finally { setBusy(false); }
  }, [merge]);

  const value = useMemo<InboxFlow>(() => {
    const common = { mode, loadError, reload, busy, actionError, clearActionError: () => setActionError("") };
    if (mode === "api" && data) {
      const subject = (caseId: string) => data.requests.find((item) => item.caseId === caseId && item.subject)?.subject;
      return {
        ...common,
        today: data.today, requests: data.requests,
        subjectOf: subject,
        interimOf: (caseId) => subject(caseId)?.interimSentAt,
        // 열람은 버튼을 막지 않음. 실패하면 N 이 그대로 남고 오류 문구만
        openRequest: (id) => {
          if (!data.requests.some((item) => item.id === id && item.unread)) return;
          api.openDepartmentRequest(id).then((item) => merge([item])).catch((error: unknown) => setActionError(errorText(error)));
        },
        replyRequest: (id, reply) => run(async () => [await api.replyDepartmentRequest(id, reply)]),
        transferRequest: (id, to, reason) => run(async () => (await api.transferDepartmentRequest(id, to, reason)).requests),
      };
    }
    return {
      ...common,
      today: sample.today, requests: sample.requests,
      subjectOf: sample.subjectOf,
      interimOf: (caseId) => sample.inquiryOf(caseId)?.interimSentAt,
      openRequest: sample.openRequest,
      replyRequest: async (id, reply) => { sample.replyRequest(id, reply); return true; },
      transferRequest: async (id, to, reason) => { sample.transferRequest(id, to, reason); return true; },
    };
  }, [mode, loadError, reload, busy, actionError, data, run, merge, sample]);

  return <InboxFlowContext.Provider value={value}>{children}</InboxFlowContext.Provider>;
}
