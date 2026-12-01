/** 부서별 요청함 API (backend/app/department_requests.py). 주소는 lib/api.ts (NEXT_PUBLIC_API_URL) */
import { apiGet, apiPost } from "@/lib/api";
import type { CaseSubject, DepartmentName, DepartmentReply, DepartmentRequest } from "@/lib/inquiry-data";

/** 요청 + 문의 요약 (고객 근거·문의 원문·중간 답변 보낸 날) */
export type InboxRequest = DepartmentRequest & {
  overdue?: boolean;
  subject?: CaseSubject & { interimSentAt?: string };
};

export type InboxListResponse = {
  /** 백엔드 기준일 (DEMO_TODAY) */
  today: string;
  requests: InboxRequest[];
};

const path = (id: string, action: string) => `/department-requests/${encodeURIComponent(id)}${action}`;

export const getDepartmentRequests = () => apiGet<InboxListResponse>("/department-requests");
export const openDepartmentRequest = (id: string) => apiPost<InboxRequest>(path(id, "/open"));
export const replyDepartmentRequest = (id: string, reply: DepartmentReply) => apiPost<InboxRequest>(path(id, "/reply"), reply);
/** 응답: [원래 요청(이관됨), 받은 부서의 새 요청] */
export const transferDepartmentRequest = (id: string, to: DepartmentName, reason: string) => apiPost<{ requests: InboxRequest[] }>(path(id, "/transfer"), { to, reason });
