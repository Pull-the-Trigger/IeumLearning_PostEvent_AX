"use client";

/**
 * 부서 회신 모아보기 화면(/requests/department-replies)이 쓰는 데이터·동작.
 * - 백엔드(GET /department-replies)가 되면 API 모드: 카드(상태·버튼·기한 지남·끝난 표시)와 기준일을 API 값으로.
 *   [답변에 반영]·[답변 완료]는 POST /inquiries/{id}/reflect · /close-direct 후 그 카드만 다시 받음.
 * - 백엔드가 안 되면 예시 모드: components/inquiry-flow-provider.tsx 예시 상태로 같은 모양의 카드를 만듦 ("예시 데이터" 배지).
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useInquiryFlow } from "@/components/inquiry-flow-provider";
import * as api from "@/lib/department-replies-api";
import { closeInquiryDirect, reflectInquiry } from "@/lib/inquiry-api";
import { activeRequests, caseStatus, needsMailAnswer, requestOverdue } from "@/lib/inquiry-data";

export type RepliesFlowMode = "loading" | "api" | "sample";

type RepliesFlow = {
  mode: RepliesFlowMode;
  /** 불러오기 실패 이유 (예시 모드일 때) */
  loadError: string;
  reload: () => void;
  /** 처리 중(버튼 막음) · 마지막 저장 실패 문구 */
  busy: boolean;
  actionError: string;
  clearActionError: () => void;
  today: string;
  /** 마지막 요청일 최신순 */
  cases: api.ReplyCase[];
  /** [답변에 반영] / [답변 완료](모두 고객에게 직접 연락) */
  reflectCase: (caseId: string) => Promise<boolean>;
  closeCase: (caseId: string) => Promise<boolean>;
  /** [확인 완료] 맞춤 메일 건 (API 모드만) */
  confirmCase: (caseId: string) => Promise<boolean>;
};

const RepliesFlowContext = createContext<RepliesFlow | null>(null);

export function useRepliesFlow() {
  const flow = useContext(RepliesFlowContext);
  if (!flow) throw new Error("useRepliesFlow 는 RepliesFlowProvider 안에서만 씁니다");
  return flow;
}

function errorText(error: unknown) { return error instanceof Error ? error.message : String(error); }

export function RepliesFlowProvider({ children }: { children: React.ReactNode }) {
  const sample = useInquiryFlow();
  const [mode, setMode] = useState<RepliesFlowMode>("loading");
  const [loadError, setLoadError] = useState("");
  const [data, setData] = useState<api.ReplyCaseListResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api.getDepartmentReplies()
      .then((response) => { if (!cancelled) { setData(response); setMode("api"); setLoadError(""); } })
      .catch((error: unknown) => { if (!cancelled) { setData(null); setMode("sample"); setLoadError(errorText(error)); } });
    return () => { cancelled = true; };
  }, [attempt]);

  const reload = useCallback(() => { setMode("loading"); setAttempt((value) => value + 1); }, []);
  /** 처리 API → 그 카드만 다시 받아 바꿈. 실패하면 화면 상태는 그대로 두고 오류 문구 */
  const run = useCallback(async (caseId: string, call: () => Promise<unknown>) => {
    setBusy(true); setActionError("");
    try {
      await call();
      const card = await api.getDepartmentReplyCase(caseId);
      setData((current) => current && { ...current, cases: current.cases.map((item) => item.id === card.id ? card : item) });
      return true;
    } catch (error) { setActionError(errorText(error)); return false; }
    finally { setBusy(false); }
  }, []);

  const sampleCases = useMemo(() => {
    const ids = [...new Set(sample.requests.map((item) => item.caseId))];
    return ids.map((id): api.ReplyCase => {
      const requests = sample.requestsOf(id);
      const active = activeRequests(requests);
      const closure = sample.closures[id];
      const status = caseStatus(requests, Boolean(closure));
      const inquiry = sample.inquiryOf(id);
      const subject = sample.subjectOf(id);
      return {
        id, origin: requests[0]?.origin ?? "문의 답변", isInquiry: Boolean(inquiry),
        subject: subject && { ...subject, receivedAt: inquiry?.receivedAt },
        requests, status, action: status === "reflect" ? (needsMailAnswer(active) ? "reflect" : "close") : null,
        overdue: status !== "done" && active.some((item) => requestOverdue(item, sample.today)),
        firstSentAt: requests.reduce((min, item) => !min || item.sentAt < min ? item.sentAt : min, ""),
        lastSentAt: requests.reduce((max, item) => item.sentAt > max ? item.sentAt : max, ""),
        closure,
      };
    }).sort(api.compareReplyCases);
  }, [sample]);

  const value = useMemo<RepliesFlow>(() => {
    const common = { mode, loadError, reload, busy, actionError, clearActionError: () => setActionError("") };
    if (mode === "api" && data) {
      return {
        ...common,
        // 백엔드도 같은 순서로 주지만, 버튼 처리 뒤 카드만 바뀌므로 다시 정렬
        today: data.today, cases: [...data.cases].sort(api.compareReplyCases),
        reflectCase: (id) => run(id, () => reflectInquiry(id)),
        closeCase: (id) => run(id, () => closeInquiryDirect(id)),
        confirmCase: (id) => run(id, () => api.confirmDepartmentReply(id)),
      };
    }
    return {
      ...common,
      today: sample.today, cases: sampleCases,
      reflectCase: async (id) => { sample.reflectCase(id); return true; },
      closeCase: async (id) => { sample.closeCase(id); return true; },
      confirmCase: async () => false,
    };
  }, [mode, loadError, reload, busy, actionError, data, run, sample, sampleCases]);

  return <RepliesFlowContext.Provider value={value}>{children}</RepliesFlowContext.Provider>;
}
