"use client";

import { useEffect, useRef, useState } from "react";
import { AiMark } from "@/components/ai-mark";
import { ConfirmDialog } from "@/components/mail-common";
import { StatusText } from "@/components/status-text";
import { getSurveyAnalysis, startSurveyAnalysis, type SurveyAnalysisStatus } from "@/lib/survey-analysis-api";

/** 행사별 AI 분석 [분석하기]의 호출 두 개. 설문 희망 주제와 영업 수요 분석이 같은 모양을 씀 */
export type AnalysisApi = { get: (eventId: string) => Promise<SurveyAnalysisStatus>; start: (eventId: string) => Promise<SurveyAnalysisStatus> };
const surveyApi: AnalysisApi = { get: getSurveyAnalysis, start: startSurveyAnalysis };

/** 확인 창·"새 …" 문구. 기본값은 설문 응답 */
export type AnalysisLabels = { subject: string; fresh: string; note: string };
const surveyLabels: AnalysisLabels = { subject: "설문 답변", fresh: "새 응답", note: "이미 분석한 응답은 다시 분석하지 않아요." };

const NO_KEY = "AI 분석을 쓰려면 OpenAI 키가 필요해요";
const POLL_MS = 2000;

export type SurveyAnalysis = { status: SurveyAnalysisStatus | null; running: boolean; error: string; start: () => Promise<void> };

/** 그 행사 분석 상태. 진행 중이면 2초마다 다시 확인하고, 끝나면 onFinished (결과 다시 불러오기). enabled=false 면 아무것도 안 함 */
export function useSurveyAnalysis(eventId: string, enabled: boolean, onFinished: () => void): SurveyAnalysis {
  return useAnalysis(surveyApi, eventId, enabled, onFinished);
}

export function useAnalysis(api: AnalysisApi, eventId: string, enabled: boolean, onFinished: () => void): SurveyAnalysis {
  const [status, setStatus] = useState<SurveyAnalysisStatus | null>(null);
  const [error, setError] = useState("");
  const finished = useRef(onFinished);
  useEffect(() => { finished.current = onFinished; });
  const current = status?.eventId === eventId ? status : null;
  const running = current?.job?.status === "running";

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    api.get(eventId).then((data) => { if (!cancelled) setStatus(data); }).catch(() => {});
    return () => { cancelled = true; };
  }, [api, eventId, enabled]);

  useEffect(() => {
    if (!enabled || !running) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      api.get(eventId).then((data) => {
        if (cancelled) return;
        setStatus(data);
        if (data.job?.status !== "running") finished.current();
      }).catch(() => {});
    }, POLL_MS);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [api, eventId, enabled, running]);

  async function start() {
    setError("");
    try {
      const data = await api.start(eventId);
      setStatus(data);
      if (data.job?.status !== "running") finished.current();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  return { status: current, running, error, start };
}

/** [분석하기] (빈 상태 자리) 또는 "새 응답 n건 · 다시 분석하기" (결과 옆, hasResult). 누르면 확인 창 */
export function SurveyAnalysisAction({ analysis, hasResult = false }: { analysis: SurveyAnalysis; hasResult?: boolean }) {
  return <AnalysisAction analysis={analysis} hasResult={hasResult} />;
}

/** 설문 밖에서도 씀 (영업 수요 분석). AI 가 필요한 건(aiCount)이 없으면 키 없이도 누를 수 있음 */
export function AnalysisAction({ analysis, hasResult = false, labels = surveyLabels }: { analysis: SurveyAnalysis; hasResult?: boolean; labels?: AnalysisLabels }) {
  const [confirming, setConfirming] = useState(false);
  const [starting, setStarting] = useState(false);
  const { status, running, error } = analysis;
  if (!status) return null;
  const pending = status.pendingCount;
  if (hasResult && !pending && !running) return null;
  const needsAi = status.aiCount === undefined || status.aiCount > 0;
  const disabled = (needsAi && !status.aiAvailable) || running || !pending;

  async function confirm() {
    setStarting(true);
    await analysis.start();
    setStarting(false);
    setConfirming(false);
  }

  return <div className={`survey-analysis-action ${hasResult ? "has-result" : ""}`}>
    <div>
      {hasResult && !running && <span>{labels.fresh} {pending}건 ·</span>}
      <button className={hasResult ? "text-button" : "secondary-button"} type="button" onClick={() => setConfirming(true)} disabled={disabled}>{running ? "분석 중" : hasResult ? "다시 분석하기" : "분석하기"} <AiMark /></button>
    </div>
    {needsAi && !status.aiAvailable && <small>{NO_KEY}</small>}
    {error ? <StatusText tone="danger">{error}</StatusText> : status.job?.status === "failed" && pending > 0 && <StatusText tone="danger">분석에 실패했어요. 다시 시도해 주세요.</StatusText>}
    {confirming && <ConfirmDialog title={`${labels.subject} ${pending}건을 ${needsAi ? "AI로 " : ""}분석해요`} confirmLabel="분석하기" busy={starting} onClose={() => setConfirming(false)} onConfirm={confirm}><p>{labels.note}</p></ConfirmDialog>}
  </div>;
}
