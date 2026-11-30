/** 부서 회신 모아보기 API (backend/app/department_replies.py). 주소는 lib/api.ts (NEXT_PUBLIC_API_URL)
 * [답변에 반영]·[답변 완료]는 문의 API(lib/inquiry-api.ts reflectInquiry · closeInquiryDirect)를 그대로 씀. */
import { apiGet } from "@/lib/api";
import type { CaseClosure, CaseStatus, CaseSubject, DepartmentRequest, RequestOrigin } from "@/lib/inquiry-data";

/** 요청 + 기한 지남 (백엔드 기준일로 계산) */
export type ReplyCaseRequest = DepartmentRequest & { overdue?: boolean };

/** 문의 하나 = 카드 하나. 카드 상태·버튼·기한 지남은 백엔드 규칙(backend/inquiry/department_requests.py)으로 계산한 값 */
export type ReplyCase = {
  id: string;
  origin: RequestOrigin;
  /** 문의 답변의 문의 (false = 맞춤 메일 건) */
  isInquiry: boolean;
  /** 고객 요약 + 문의 원문 + 접수일 (맞춤 메일 건은 아직 없음) */
  subject?: CaseSubject & { receivedAt?: string };
  /** 이관된 요청 포함 */
  requests: ReplyCaseRequest[];
  status: CaseStatus;
  /** 반영 필요일 때 버튼: reflect = [답변에 반영], close = [답변 완료] */
  action: "reflect" | "close" | null;
  overdue: boolean;
  /** 처음 요청일 (기간 필터 기준) · 마지막 요청일 (정렬) */
  firstSentAt: string;
  lastSentAt: string;
  closure?: CaseClosure;
};

export type ReplyCaseListResponse = {
  /** 백엔드 기준일 (DEMO_TODAY) */
  today: string;
  cases: ReplyCase[];
};

export const getDepartmentReplies = () => apiGet<ReplyCaseListResponse>("/department-replies");
export const getDepartmentReplyCase = (id: string) => apiGet<ReplyCase>(`/department-replies/${encodeURIComponent(id)}`);
