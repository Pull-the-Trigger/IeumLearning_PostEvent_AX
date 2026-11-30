import { apiGet } from "@/lib/api";

export type SalesApiType = "S01" | "S02" | "S03" | "S04" | "S05" | "S06";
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
  industryMajor: string | null;
  industryMid: string | null;
  demandTypes: SalesApiType[];
  evidenceSources: string[];
  evidenceCount: number;
  demandTypeCount: number;
  analysisStatus: "completed" | "no_match" | "pending" | "failed" | "needs_review" | "not_available";
  salesStatusRaw: string | null;
  contactModeRaw: string | null;
  contactDueRaw: string | null;
  prerequisiteStatus: "waiting" | "reviewable" | "hold";
  handoffStatus: "review_pending" | "transferred" | "excluded";
  contactStatus: "not_applicable" | "reply_pending" | "contact_pending" | "contact_completed";
  assignedStaffRaw: string | null;
  staffEmailRaw: string | null;
  currentAssignee: string | null;
  currentContactDue: string | null;
  previousEvent: string | null;
  previousCandidateId: string | null;
  pastContacts: string | null;
  sentArticle: string | null;
  salesTriggers: string | null;
  transferredAt: string | null;
  contactedAt: string | null;
  exclusionReason: string | null;
  createdAt: string;
  updatedAt: string;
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
  activities: Array<Record<string, unknown>>;
  mail: { status: "loaded" | "not_loaded"; items: Array<Record<string, unknown>> };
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
  candidateCount: number;
  uniqueCustomerCount: number;
  uniqueCompanyCount: number;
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

export type SalesEventOption = { eventId: string; eventName: string; eventDate?: string | null };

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

export function getSalesEvents(signal?: AbortSignal) {
  return apiGet<SalesEventOption[]>("/events", { signal });
}
