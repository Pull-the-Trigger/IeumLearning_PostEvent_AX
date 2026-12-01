"use client";

import { useEffect, useRef, useState } from "react";
import { AiMark } from "@/components/ai-mark";
import { ConfirmDialog } from "@/components/mail-common";
import { StatusText } from "@/components/status-text";
import { getSurveyAnalysis, startSurveyAnalysis, type SurveyAnalysisStatus } from "@/lib/survey-analysis-api";

const NO_KEY = "AI 분석을 쓰려면 OpenAI 키가 필요해요";
const POLL_MS = 2000;

export type SurveyAnalysis = { status: SurveyAnalysisStatus | null; running: boolean; error: string; start: () => Promise<void> };

/** 그 행사 분석 상태. 진행 중이면 2초마다 다시 확인하고, 끝나면 onFinished (결과 다시 불러오기). enabled=false 면 아무것도 안 함 */
export function useSurveyAnalysis(eventId: string, enabled: boolean, onFinished: () => void): SurveyAnalysis {
  const [status, setStatus] = useState<SurveyAnalysisStatus | null>(null);
  const [error, setError] = useState("");
  const finished = useRef(onFinished);
  useEffect(() => { finished.current = onFinished; });
  const current = status?.eventId === eventId ? status : null;
  const running = current?.job?.status === "running";

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    getSurveyAnalysis(eventId).then((data) => { if (!cancelled) setStatus(data); }).catch(() => {});
    return () => { cancelled = true; };
  }, [eventId, enabled]);

  useEffect(() => {
    if (!enabled || !running) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      getSurveyAnalysis(eventId).then((data) => {
        if (cancelled) return;
        setStatus(data);
        if (data.job?.status !== "running") finished.current();
      }).catch(() => {});
    }, POLL_MS);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [eventId, enabled, running]);

  async function start() {
    setError("");
    try {
      const data = await startSurveyAnalysis(eventId);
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
  const [confirming, setConfirming] = useState(false);
  const [starting, setStarting] = useState(false);
  const { status, running, error } = analysis;
  if (!status) return null;
  const pending = status.pendingCount;
  if (hasResult && !pending && !running) return null;
  const disabled = !status.aiAvailable || running || !pending;

  async function confirm() {
    setStarting(true);
    await analysis.start();
    setStarting(false);
    setConfirming(false);
  }

  return <div className={`survey-analysis-action ${hasResult ? "has-result" : ""}`}>
    <div>
      {hasResult && !running && <span>새 응답 {pending}건 ·</span>}
      <button className={hasResult ? "text-button" : "secondary-button"} type="button" onClick={() => setConfirming(true)} disabled={disabled}>{running ? "분석 중" : hasResult ? "다시 분석하기" : "분석하기"} <AiMark /></button>
    </div>
    {!status.aiAvailable && <small>{NO_KEY}</small>}
    {error ? <StatusText tone="danger">{error}</StatusText> : status.job?.status === "failed" && pending > 0 && <StatusText tone="danger">분석에 실패했어요. 다시 시도해 주세요.</StatusText>}
    {confirming && <ConfirmDialog title={`AI로 설문 응답 ${pending}건을 분석해요`} confirmLabel="분석하기" busy={starting} onClose={() => setConfirming(false)} onConfirm={confirm}><p>이미 분석한 응답은 다시 분석하지 않아요.</p></ConfirmDialog>}
  </div>;
}
