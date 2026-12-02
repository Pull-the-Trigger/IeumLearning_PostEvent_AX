import { apiGet, apiPost } from "@/lib/api";
import type { SurveyAnalysisStatus } from "@/lib/survey-analysis-api";
import type { AnalysisApi } from "@/components/survey-analysis-action";

/** 영업 수요 분석 S01~S06 (backend/app/auto_analysis.py). pendingCount = 아직 분석 안 된 근거, aiCount = 그중 AI 가 필요한 근거 */
const path = (eventId: string) => `/event-performance/${encodeURIComponent(eventId)}/sales-analysis`;
export const salesAnalysisApi: AnalysisApi = {
  get: (eventId) => apiGet<SurveyAnalysisStatus>(path(eventId)),
  start: (eventId) => apiPost<SurveyAnalysisStatus>(path(eventId)),
};
