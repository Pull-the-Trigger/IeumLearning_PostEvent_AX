import { apiGet, apiPost } from "@/lib/api";

/** 설문 희망 주제·긍정 평가 AI 분석 (backend/app/auto_analysis.py). pendingCount = 아직 분석 안 된 Q4·Q5 응답 수 */
export type SurveyAnalysisStatus = {
  eventId: string; aiAvailable: boolean; pendingCount: number; aiCount?: number;
  job: { status: "running" | "completed" | "failed"; requestedCount: number; startedAt: string; completedAt: string | null } | null;
};

const path = (eventId: string) => `/event-performance/${encodeURIComponent(eventId)}/survey-analysis`;
export function getSurveyAnalysis(eventId: string) { return apiGet<SurveyAnalysisStatus>(path(eventId)); }
export function startSurveyAnalysis(eventId: string) { return apiPost<SurveyAnalysisStatus>(path(eventId)); }
