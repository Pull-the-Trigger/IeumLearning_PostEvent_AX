/** 부서 회신 모아보기 API (backend/app/department_replies.py). 주소는 lib/api.ts (NEXT_PUBLIC_API_URL)
 * [답변에 반영]·[답변 완료]는 문의 API(lib/inquiry-api.ts reflectInquiry · closeInquiryDirect)를 그대로 씀.
 * 맞춤 메일 건 [확인 완료]는 confirmDepartmentReply. */
import { apiGet, apiPost } from "@/lib/api";
import type { CaseClosure, CaseStatus, CaseSubject, DepartmentRequest, RequestOrigin } from "@/lib/inquiry-data";

/** 요청 + 기한 지남 (백엔드 기준일로 계산) */
export type ReplyCaseRequest = DepartmentRequest & { overdue?: boolean };

/** 문의 하나 = 카드 하나. 카드 상태·버튼·기한 지남은 백엔드 규칙(backend/inquiry/department_requests.py)으로 계산한 값 */
export type ReplyCase = {
  id: string;
  origin: RequestOrigin;
  /** 문의 답변의 문의 (false = 맞춤 메일 건) */
  isInquiry: boolean;
  /** 고객 요약 + 문의 원문 + 접수일 (맞춤 메일 건은 보낸 맞춤 메일 + 발송일 sentAt) */
  subject?: CaseSubject & { receivedAt?: string };
  /** 이관된 요청 포함 */
  requests: ReplyCaseRequest[];
  status: CaseStatus;
  /** 반영 필요일 때 버튼: reflect = [답변에 반영], close = [답변 완료], confirm = [확인 완료](맞춤 메일 건) */
  action: "reflect" | "close" | "confirm" | null;
  overdue: boolean;
  /** 처음 요청일 (기간 필터 기준) · 마지막 요청일 (정렬 동점 처리) */
  firstSentAt: string;
  lastSentAt: string;
  closure?: CaseClosure;
};

/**
 * 카드 정렬 (backend/inquiry/department_requests.py case_sort_key 와 같은 규칙. 필터는 이 순서에서 거르기만 함)
 * 1) 상태 묶음: 반영 필요 → 회신 대기 → 완료
 * 2) 묶음 안
 *    반영 필요: 마지막 회신일(repliedAt 최댓값) 최신순
 *    회신 대기: 기한 지남 먼저 → 확인중 요청 중 가장 이른 회신 기한 순 → 마지막 요청일 최신순
 *    완료: 끝낸 날(closure.at) 최신순
 * 3) 그래도 같으면 마지막 요청일 최신순, 그다음 카드 ID 순
 */
const CASE_GROUP: Record<CaseStatus, number> = { reflect: 0, waiting: 1, done: 2 };
function maxOf(values: (string | undefined)[]) { return values.reduce<string>((max, value) => value && value > max ? value : max, ""); }
function minOf(values: (string | undefined)[]) { return values.reduce<string>((min, value) => value && (!min || value < min) ? value : min, ""); }
function caseSortKey(card: ReplyCase): string[] {
  const active = card.requests.filter((item) => item.status !== "transferred");
  if (card.status === "reflect") return [maxOf(active.map((item) => item.repliedAt))];
  if (card.status === "waiting") return [card.overdue ? "0" : "1", minOf(active.filter((item) => item.status === "checking").map((item) => item.dueDate))];
  return [card.closure?.at ?? ""];
}
/** caseSortKey 각 칸의 방향: true = 최신(큰 값) 먼저 */
const DESC: Record<CaseStatus, boolean[]> = { reflect: [true], waiting: [false, false], done: [true] };
export function compareReplyCases(a: ReplyCase, b: ReplyCase) {
  if (a.status !== b.status) return CASE_GROUP[a.status] - CASE_GROUP[b.status];
  const ka = caseSortKey(a), kb = caseSortKey(b);
  for (let i = 0; i < ka.length; i += 1) {
    if (ka[i] !== kb[i]) return (ka[i] < kb[i] ? -1 : 1) * (DESC[a.status][i] ? -1 : 1);
  }
  if (a.lastSentAt !== b.lastSentAt) return b.lastSentAt.localeCompare(a.lastSentAt);
  return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
}

export type ReplyCaseListResponse = {
  /** 백엔드 기준일 (DEMO_TODAY) */
  today: string;
  cases: ReplyCase[];
};

export const getDepartmentReplies = () => apiGet<ReplyCaseListResponse>("/department-replies");
export const getDepartmentReplyCase = (id: string) => apiGet<ReplyCase>(`/department-replies/${encodeURIComponent(id)}`);
/** [확인 완료] 맞춤 메일 건: 모든 활성 요청이 회신 완료면 끝냄 (처리 방식·결과 상관없이). 응답 = 그 카드 */
export const confirmDepartmentReply = (id: string) => apiPost<ReplyCase>(`/department-replies/${encodeURIComponent(id)}/confirm`);
