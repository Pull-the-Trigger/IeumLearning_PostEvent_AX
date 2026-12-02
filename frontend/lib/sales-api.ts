import { apiGet } from "@/lib/api";

export type SalesApiType = "S01" | "S02" | "S03" | "S04" | "S05" | "S06";
export type SalesApiRecord = {
  recordId: string;
  eventId: string | null;
  route: "custom_mail" | "inquiry_reply" | "historical_followup" | "unknown";
  occurredAt: string | null;
  workStatus: "checking" | "replied" | "transferred" | "historical_unknown";
  verifiedHandoff: boolean;
  salesInquiry: boolean;
  salesPerformance: boolean;
  inquiryKind: "quote_request" | "meeting_confirmed" | "staff_confirmed" | null;
  sourceType: string;
  sourceRecordKey: string;
  customerText: string | null;
  staffContext: string | null;
  replyMode: "marketing" | "direct" | null;
  contactResult: "안내 완료" | "추가 진행 예정" | "연락 안 닿음" | null;
  contactMemo: string | null;
  requestIds: string[];
};

export type SalesRequestItem = SalesApiRecord & {
  requestId: string;
  eventName: string | null;
  eventDate: string | null;
  customerEmail: string | null;
  customerName: string | null;
  companyName: string | null;
  companyKey: string | null;
  title: string | null;
};

export type SalesRequestDetail = SalesRequestItem & {
  participationHistory: Array<Record<string, unknown>>;
  currentParticipation: Record<string, unknown> | null;
  surveys: Array<Record<string, unknown>>;
  interactions: Array<Record<string, unknown>>;
  departmentRequests: SalesApiRecord[];
};

export type SalesRequestListResponse = {
  items: SalesRequestItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
};
export type SalesApiCandidate = {
  candidateId: string;
  eventId: string;
  eventName: string | null;
  eventDate: string | null;
  customerEmail: string | null;
  customerName: string | null;
  companyName: string | null;
  companyKey: string | null;
  title: string | null;
  demandTypes: SalesApiType[];
  evidenceSources: string[];
  evidenceCount: number;
  demandTypeCount: number;
  analysisStatus: "completed" | "no_match" | "pending" | "failed" | "needs_review" | "not_available";
  handoffRoutes: string[];
  workStatuses: string[];
  workStatus: string;
  verifiedHandoff: boolean;
  salesInquiry: boolean;
  handoffRecordCount: number;
  records: SalesApiRecord[];
};

export type SalesApiEvidence = {
  evidenceId: string;
  sourceType: string;
  sourceRecordKey: string | null;
  reasonText: string;
  responseHash: string;
  types: SalesApiType[];
  analysisStatus: string;
  analysisVersion: string | null;
  classificationMethod: string | null;
  classificationReason: string | null;
  classifiedAt: string | null;
};

export type SalesApiDetail = SalesApiCandidate & {
  evidence: SalesApiEvidence[];
  participationHistory: Array<Record<string, unknown>>;
  currentParticipation: Record<string, unknown> | null;
  surveys: Array<Record<string, unknown>>;
  interactions: Array<Record<string, unknown>>;
  departmentRequests: SalesApiRecord[];
};

export type SalesCandidateListResponse = {
  items: SalesApiCandidate[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
};

export type SalesPerformance = {
  eventId: string;
  eventName: string | null;
  eventDate: string | null;
  attendedCount: number;
  totalRequestCount: number;
  completedRequestCount: number;
  salesPerformanceCount: number;
  conversionPerformanceCount: number;
  salesPerformanceConversionRate: number | null;
  directCompletedCount: number;
  contactResults: Record<string, number>;
  candidateCount: number;
  uniqueCustomerCount: number;
  uniqueCompanyCount: number;
  handoffCustomerCount: number;
  handoffCompanyCount: number;
  handoffRecordCount: number;
  salesInquiryCount: number;
  salesInquiryCustomerCount: number;
  conversionCustomerCount: number;
  salesInquiryConversionRate: number | null;
  baseDate: string;
  routes: Record<string, number>;
  aggregationNote: string;
  demandTypeCandidateCount: number;
  demandTypeCandidates: Record<SalesApiType, number>;
  noDemandTypeCandidateCount: number;
  multiDemandTypeCandidateCount: number;
  handoffStatus: Record<string, number>;
  contactStatus: Record<string, number>;
  contactManagement: {
    transferredCandidateCount: number;
    managementTargetCount: number;
    contactPendingCount: number;
    replyPendingCount: number;
    contactCompletedCount: number;
    notApplicableCount: number;
    unknownCount: number;
    completionRate: number | null;
  };
  processingStatus: Record<string, number>;
  analysisStatus: Record<string, number>;
  evidenceSources: Array<{ source_type: string; candidateCount: number; evidenceCount: number }>;
};

export function getSalesCandidates(params: Record<string, string | number | boolean | undefined>, signal?: AbortSignal) {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== "") query.set(key, String(value));
  });
  return apiGet<SalesCandidateListResponse>(`/sales/candidates?${query.toString()}`, { signal });
}

export function getSalesCandidate(candidateId: string, signal?: AbortSignal) {
  return apiGet<SalesApiDetail>(`/sales/candidates/${encodeURIComponent(candidateId)}`, { signal });
}

export function getSalesPerformance(eventId: string, signal?: AbortSignal) {
  return apiGet<SalesPerformance>(`/sales/performance/${encodeURIComponent(eventId)}`, { signal });
}

export function getSalesRequests(params: Record<string, string | number | boolean | undefined>, signal?: AbortSignal) {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== "") query.set(key, String(value));
  });
  return apiGet<SalesRequestListResponse>(`/sales/requests?${query.toString()}`, { signal });
}

export function getSalesRequest(requestId: string, signal?: AbortSignal) {
  return apiGet<SalesRequestDetail>(`/sales/requests/${encodeURIComponent(requestId)}`, { signal });
}
