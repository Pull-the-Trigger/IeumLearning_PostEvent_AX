/** 문의 답변 화면 API (backend/app/inquiries.py). 주소는 lib/api.ts (NEXT_PUBLIC_API_URL) */
import { apiGet, apiPost, apiPut } from "@/lib/api";
import type { Attachment, Attendance, DepartmentName, Inquiry, InquiryCategory, InquiryChannel } from "@/lib/inquiry-data";

export type InquiryListResponse = {
  /** 백엔드 기준일 (DEMO_TODAY) */
  today: string;
  deadline: { lateBusinessDays: number; overdueBusinessDays: number };
  holidays: string[];
  /** 답변·중간 답변 서명 (예: "이음러닝 한서윤 드림") */
  signature: string;
  requester: string;
  inquiries: Inquiry[];
};

export type RegisterInquiryBody = { name: string; company: string; title: string; email: string; channel: InquiryChannel; category: InquiryCategory; receivedAt: string; body: string; eventId?: string };

const path = (id: string, action = "") => `/inquiries/${encodeURIComponent(id)}${action}`;

export const getInquiries = () => apiGet<InquiryListResponse>("/inquiries");
export const getAttendees = () => apiGet<{ attendees: Attendance[] }>("/inquiries/attendees").then((data) => data.attendees);
export const saveInquiryDraft = (id: string, draft: string, attachments: Attachment[]) => apiPut<Inquiry>(path(id, "/draft"), { draft, attachments });
export const requestInquiryReview = (id: string, draft: string, attachments: Attachment[]) => apiPost<Inquiry>(path(id, "/review"), { draft, attachments });
export const requestInquiryRevision = (id: string, note: string, draft: string, attachments: Attachment[]) => apiPost<Inquiry>(path(id, "/revision"), { note, draft, attachments });
export const sendInquiryAnswer = (id: string, draft: string, attachments: Attachment[]) => apiPost<Inquiry>(path(id, "/send"), { draft, attachments });
export const markInquiryNoReply = (id: string) => apiPost<Inquiry>(path(id, "/no-reply"));
export const sendInquiryInterim = (id: string, text: string, attachments: Attachment[]) => apiPost<Inquiry>(path(id, "/interim"), { text, attachments });
export const sendInquiryDepartmentRequest = (id: string, items: { department: DepartmentName; ask: string }[], dueDate: string) => apiPost<Inquiry>(path(id, "/department-requests"), { items, dueDate });
/** [답변에 반영]: 부서 회신으로 정식 답변 초안 → 검토 대기 */
export const reflectInquiry = (id: string) => apiPost<Inquiry>(path(id, "/reflect"));
/** [답변 완료]: 모든 부서가 고객에게 직접 연락 → 검토 대기에서 답변 완료 (메일 안 보냄) */
export const closeInquiryDirect = (id: string) => apiPost<Inquiry>(path(id, "/close-direct"));
export const registerInquiry = (body: RegisterInquiryBody) => apiPost<Inquiry>("/inquiries", body);
