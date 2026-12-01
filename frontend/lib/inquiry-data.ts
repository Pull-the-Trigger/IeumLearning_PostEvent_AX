/**
 * 문의 처리(문의 답변 · 부서별 요청함 · 부서 회신 모아보기) 예시 데이터와 타입, 기한 규칙.
 * - 백엔드 연결 전 화면용. 실제 메일·사내 알림·저장 없음 (화면 상태는 components/inquiry-flow-provider.tsx).
 * - 고객 문의 27건: data/test/test_replies.json(R01~R27)의 제목·본문, 분류는 out/reply_results.csv 의 category 를 옮겨 적음.
 *   이름은 데이터에 있는 가명 그대로. 접수일·상태·부서 요청은 화면 흐름을 보여 주려고 정한 예시 값.
 * - 부서·직함 기준: backend/config/org.json (docs/org-standard.md)
 */
import type { StatusTone } from "@/lib/dashboard-data";

// ---------------------------------------------------------------------------
// 기준값
// ---------------------------------------------------------------------------

/** 문의 처리 화면의 "오늘". 나중에 백엔드 today(DEMO_TODAY)로 바꾼다 */
export const INQUIRY_TODAY = "2026-12-01";

/** 기한 규칙 — backend/config/org.json 의 deadline 과 같은 값 */
export const INQUIRY_DEADLINE = { lateBusinessDays: 3, overdueBusinessDays: 7 } as const;
/** 공휴일(YYYY-MM-DD) — backend/config/org.json 의 deadline.holidays 와 같은 값. 지금은 자리만 */
export const HOLIDAYS: string[] = [];

/** 부서 5개와 맡는 문의 — backend/config/org.json 의 departments 와 같은 값 */
export const DEPARTMENTS = [
  { name: "마케팅", handles: ["행사", "발행 콘텐츠", "자료 요청", "수신 동의"] },
  { name: "영업", handles: ["도입", "견적", "미팅", "비용"] },
  { name: "교육", handles: ["과정", "커리큘럼", "수강 일정", "실습 환경", "참석 확인서"] },
  { name: "기술지원", handles: ["API", "시스템 연동", "이용 중 오류"] },
  { name: "경영지원", handles: ["증빙", "세금계산서", "결제", "환불", "계약", "개인정보"] },
] as const;
export type DepartmentName = (typeof DEPARTMENTS)[number]["name"];
export const DEPARTMENT_NAMES: DepartmentName[] = DEPARTMENTS.map((item) => item.name);

/** ★ 대표·임원 직함 — backend/config/org.json 의 roles 중 important=true(경영진)와 같은 값. 앞뒤 공백만 정리하고 정확히 일치 */
export const IMPORTANT_TITLES = ["대표", "대표이사", "부사장", "전무", "상무", "경영기획실장", "경영지원본부장"];
export function isImportant(title?: string) { return Boolean(title && IMPORTANT_TITLES.includes(title.trim())); }

/** 요청자는 마케팅 담당자 (예시 가명) */
export const REQUESTER = "마케팅 · 김서연";
export const SIGNATURE = "이음러닝 마케팅본부장 드림";

// ---------------------------------------------------------------------------
// 타입
// ---------------------------------------------------------------------------

export type InquiryStatus = "answer_pending" | "review" | "department" | "answered" | "no_reply";
export const INQUIRY_STATUS_ORDER: InquiryStatus[] = ["answer_pending", "review", "department", "answered", "no_reply"];
export const INQUIRY_STATUS_LABEL: Record<InquiryStatus, string> = { answer_pending: "답변 대기", review: "검토 대기", department: "부서 확인중", answered: "답변 완료", no_reply: "답변 불필요" };
export const INQUIRY_STATUS_TONE: Record<InquiryStatus, StatusTone> = { answer_pending: "warning", review: "pending", department: "muted", answered: "complete", no_reply: "muted" };

export const INQUIRY_CATEGORIES = ["영업 문의", "자료 요청", "사실 확인", "담당자 확인", "수신 거부", "자동 회신", "감사 인사"] as const;
export type InquiryCategory = (typeof INQUIRY_CATEGORIES)[number];

export const INQUIRY_CHANNELS = ["감사 메일", "맞춤 메일", "뉴스레터", "기타"] as const;
export type InquiryChannel = (typeof INQUIRY_CHANNELS)[number];

export type MessageKind = "보낸 메일" | "문의" | "답변" | "중간 답변";
/** 첨부파일 (예시 단계: 실제 업로드 없이 이름·크기만) */
export type Attachment = { id: string; name: string; size?: number };
export type InquiryMessage = { id: string; at: string; direction: "inbound" | "outbound"; kind: MessageKind; subject?: string; body: string; attachments?: Attachment[] };

/** 고객 한 명 + 문의 한 건의 근거. 문의 답변의 문의와 맞춤 메일 담당자 연결 건이 같이 씀 */
export type CaseSubject = {
  id: string;
  name: string; title: string; company: string; email: string; consent?: boolean;
  eventId?: string; eventName?: string; preQuestion?: string; surveyAnswer?: string;
  channel: InquiryChannel;
  /** 지금까지 보낸 연락 */
  sentContacts: string[];
  /** 문의 원문 (맞춤 메일 건은 보낸 맞춤 메일 제목 + 본문) */
  body: string;
  /** 맞춤 메일 건만: 원문 자리 이름표("보낸 맞춤 메일"), 현장·연락 기록 줄, 발송일 */
  bodyLabel?: string;
  contactLog?: string[];
  sentAt?: string;
};

export type Inquiry = CaseSubject & {
  category: InquiryCategory;
  /** 접수일 (YYYY-MM-DD) — 기한 계산 */
  receivedAt: string;
  /** 접수 일시 (YYYY-MM-DD HH:MM) — 목록 정렬·원문 카드 */
  receivedAtTime: string;
  subject: string;
  status: InquiryStatus;
  messages: InquiryMessage[];
  aiTodo: string[];
  /** AI 분류와 할 일 표: 영업 집계 / 확인 (값이 없으면 행을 뺌) */
  salesCount?: string;
  checks: string[];
  recommendedDepartment: DepartmentName;
  /** 답변 초안 (검토 대기면 정식 초안) */
  draft: string;
  draftAttachments: Attachment[];
  /** 검토 대기에서 [수정 요청]한 메모. 다시 [검토 요청]하면 지움 */
  revisionNote?: { note: string; at: string };
  /** 부서가 고객에게 직접 연락한 결과 — 정식 초안 아래 참고로 보여 줌 */
  directNotes?: string[];
  interimSentAt?: string;
  /** API(backend/app/inquiries.py)에서만 오는 값: 분류 방식(규칙·AI·직접 등록), 근거, 기한(백엔드 기준일로 계산), 요청 현황 */
  classifiedBy?: "rule" | "llm" | "manual";
  aiReasons?: string[];
  deadline?: InquiryDeadline;
  requests?: DepartmentRequest[];
  answeredAt?: string;
  answeredBy?: string;
  /** API 만: [답변에 반영]·[답변 완료]로 끝낸 방식과 날짜 (예시 모드는 provider 의 closures) */
  closure?: CaseClosure;
};

export type RequestOrigin = "문의 답변" | "맞춤 메일";
export type RequestStatus = "checking" | "replied" | "transferred";
export const REQUEST_STATUS_LABEL: Record<RequestStatus, string> = { checking: "확인중", replied: "회신 완료", transferred: "이관됨" };
export const REQUEST_STATUS_TONE: Record<RequestStatus, StatusTone> = { checking: "pending", replied: "complete", transferred: "muted" };

/** 고객에게 직접 연락한 결과 (모든 부서 공통) */
export const DIRECT_RESULTS = [
  { value: "안내 완료", hint: "고객 문의가 해결됨" },
  { value: "추가 진행 예정", hint: "답은 했고 견적·미팅·추가 상담 등이 이어짐" },
  { value: "연락 안 닿음", hint: "전화·메일에 응답 없음" },
] as const;
export type DirectResult = (typeof DIRECT_RESULTS)[number]["value"];
/** 연락이 안 닿으면 마케팅이 메일로 답변해야 함 */
export const NO_CONTACT: DirectResult = "연락 안 닿음";
export const SALES_LEAD_LABEL = "영업 문의로 집계";
export type DepartmentReply =
  | { mode: "marketing"; text: string }
  /** salesLead: 영업 문의로 집계. 지금은 저장만 하고 행사 성과 집계 연결은 백엔드 때 */
  | { mode: "direct"; contactedAt: string; result: DirectResult; salesLead: boolean; memo: string };
export const REPLY_MODE_LABEL: Record<DepartmentReply["mode"], string> = { marketing: "마케팅 팀에 회신", direct: "고객에게 직접 연락" };

export type DepartmentRequest = {
  id: string;
  caseId: string;
  origin: RequestOrigin;
  requester: string;
  department: DepartmentName;
  ask: string;
  dueDate: string;
  sentAt: string;
  status: RequestStatus;
  /** 아직 안 열어본 요청 (N) */
  unread: boolean;
  reply?: DepartmentReply;
  repliedAt?: string;
  /** 회신한 사람 (API 만. 로그인 전까지 "<부서> 담당자") */
  repliedBy?: string;
  transferredTo?: DepartmentName;
  transferredFrom?: DepartmentName;
  transferReason?: string;
};

/** 모아보기 카드 상태 */
export type CaseStatus = "waiting" | "reflect" | "done";
/** 끝낸 방식: [답변에 반영] = reflected, [답변 완료](모두 고객에게 직접 연락) = direct */
/** 끝낸 방식: reflected 답변에 반영 / direct 답변 완료(부서 직접 연락) / confirmed 확인 완료(맞춤 메일 건) */
export type CaseClosure = { kind: "reflected" | "direct" | "confirmed"; at: string };
export const CASE_STATUS_LABEL: Record<CaseStatus, string> = { waiting: "회신 대기", reflect: "반영 필요", done: "완료" };

// ---------------------------------------------------------------------------
// 날짜·영업일·기한
// ---------------------------------------------------------------------------

function toUtc(value: string) { const [y, m, d] = value.slice(0, 10).split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); }
function fromUtc(date: Date) { return date.toISOString().slice(0, 10); }
export function isBusinessDay(value: string, holidays: string[] = HOLIDAYS) { const day = toUtc(value).getUTCDay(); return day !== 0 && day !== 6 && !holidays.includes(value.slice(0, 10)); }
/** value 다음 영업일부터 n 영업일 뒤 날짜 (주말·공휴일 제외). holidays 를 넘기면 그 목록(백엔드 org.json)을 씀 */
export function addBusinessDays(value: string, n: number, holidays: string[] = HOLIDAYS) {
  const date = toUtc(value);
  let left = n;
  while (left > 0) { date.setUTCDate(date.getUTCDate() + 1); if (isBusinessDay(fromUtc(date), holidays)) left -= 1; }
  return fromUtc(date);
}
/** "MM.DD" */
export function md(value?: string) { return value ? `${value.slice(5, 7)}.${value.slice(8, 10)}` : "—"; }

/** 기간 필터 (YYYY-MM-DD, 빈 값이면 그쪽 끝 없음). 시작일 00:00 ~ 종료일 23:59 포함 */
export type Period = { from: string; to: string };
export const EMPTY_PERIOD: Period = { from: "", to: "" };
export function addDays(value: string, n: number) { const date = toUtc(value); date.setUTCDate(date.getUTCDate() + n); return fromUtc(date); }
/** 최근 N일: 오늘 포함 N일 (INQUIRY_TODAY 기준) */
export function recentPeriod(days: number, today = INQUIRY_TODAY): Period { return { from: addDays(today, -(days - 1)), to: today }; }
export function inPeriod(value: string, period: Period) {
  const day = value.slice(0, 10);
  return (!period.from || day >= period.from) && (!period.to || day <= period.to);
}
export function isPeriodSet(period: Period) { return Boolean(period.from || period.to); }

export type InquiryDeadline = "late" | "overdue" | null;
/** 접수 후 3영업일이 지나면 답변 늦음, 7영업일이 지나면 기한 지남. 답변 완료·답변 불필요면 없음 */
export function inquiryDeadline(inquiry: Pick<Inquiry, "receivedAt" | "status">, today = INQUIRY_TODAY): InquiryDeadline {
  if (inquiry.status === "answered" || inquiry.status === "no_reply") return null;
  if (today > addBusinessDays(inquiry.receivedAt, INQUIRY_DEADLINE.overdueBusinessDays)) return "overdue";
  if (today > addBusinessDays(inquiry.receivedAt, INQUIRY_DEADLINE.lateBusinessDays)) return "late";
  return null;
}
/** 부서 회신 기한일이 지났는데 확인중 */
export function requestOverdue(request: Pick<DepartmentRequest, "status" | "dueDate">, today = INQUIRY_TODAY) { return request.status === "checking" && today > request.dueDate; }

/** 이관되지 않은(지금 살아 있는) 요청 */
export function activeRequests(requests: DepartmentRequest[]) { return requests.filter((item) => item.status !== "transferred"); }
/** 모든 부서가 회신했을 때: 마케팅에 회신 또는 연락 안 닿음이 하나라도 있으면 [답변에 반영](메일로 답변), 아니면 [답변 완료] */
export function needsMailAnswer(requests: DepartmentRequest[]) {
  return activeRequests(requests).some((item) => item.reply?.mode === "marketing" || (item.reply?.mode === "direct" && item.reply.result === NO_CONTACT));
}
/** 모든 부서가 회신했고 아직 끝내지 않음 (backend ready_for_review). 처리 방식과 상관없이
 * 회신 보낼 때 문의가 부서 확인중이면 검토 대기로 바뀜 */
export function readyForReview(requests: DepartmentRequest[], closed: boolean) {
  return caseStatus(requests, closed) === "reflect";
}
/** 검토 대기로 왔고 메일로 답변해야 함 → 문의 답변 화면에 안내 띠 + [답변에 반영] */
export function readyForReflect(requests: DepartmentRequest[], closed: boolean) {
  return readyForReview(requests, closed) && needsMailAnswer(requests);
}
/** 검토 대기로 왔고 모두 고객에게 직접 연락함 → 안내 띠 + 주요 버튼 [답변 완료] (메일 안 보냄) */
export function readyForDirectClose(requests: DepartmentRequest[], closed: boolean) {
  return readyForReview(requests, closed) && !needsMailAnswer(requests);
}
export function caseStatus(requests: DepartmentRequest[], closed: boolean): CaseStatus {
  if (closed) return "done";
  const active = activeRequests(requests);
  return active.length > 0 && active.every((item) => item.status === "replied") ? "reflect" : "waiting";
}

// ---------------------------------------------------------------------------
// 문구
// ---------------------------------------------------------------------------

export function honorific(subject: Pick<CaseSubject, "name" | "title">) { return `${subject.name}${subject.title ? ` ${subject.title}` : ""}님`; }
export function interimText(subject: Pick<CaseSubject, "name" | "title">, signature = SIGNATURE) { return `${honorific(subject)}, 회신 주셔서 감사합니다. 문의 주신 내용은 담당 부서와 확인 후 안내드리겠습니다.\n\n${signature}`; }
/** 직접 연락 결과 한 줄: "추가 진행 예정 · 영업 문의 집계 · 메모" */
export function directSummary(reply: Extract<DepartmentReply, { mode: "direct" }>, withDate = false) {
  return [withDate ? `${md(reply.contactedAt)} 연락` : "", reply.result, reply.salesLead ? "영업 문의 집계" : "", reply.memo].filter(Boolean).join(" · ");
}
export function directNote(department: string, reply: Extract<DepartmentReply, { mode: "direct" }>) { return `${department} · ${md(reply.contactedAt)} 고객에게 직접 연락 · ${directSummary(reply)}`; }
/** [답변에 반영]: 부서가 마케팅에 회신한 내용으로 정식 답변 초안. 연락 안 닿음이 있으면 첫 문단에 메일로 안내한다는 말 + 부서 메모 */
export function finalDraft(subject: Pick<CaseSubject, "name" | "title">, requests: DepartmentRequest[]) {
  const active = activeRequests(requests);
  const noContactMemos = active.flatMap((item) => item.reply?.mode === "direct" && item.reply.result === NO_CONTACT ? [item.reply.memo.trim()] : []);
  const noContact = noContactMemos.length ? [["담당자가 연락드렸으나 닿지 않아 메일로 안내드립니다.", ...noContactMemos.filter(Boolean)].join("\n")] : [];
  const lines = active.flatMap((item) => item.reply?.mode === "marketing" ? [item.reply.text.trim()] : []);
  return `${honorific(subject)}, 문의 주셔서 감사합니다.\n\n${[...noContact, ...lines].join("\n\n")}\n\n더 궁금하신 점이 있으면 편하게 회신 주세요.\n\n${SIGNATURE}`;
}
/** 고객 근거 표 (라벨/값). 없는 값은 만들지 않고 "기록 없음" */
export function evidenceRows(subject: CaseSubject): { label: string; value: string }[] {
  return [
    { label: "고객 정보", value: [`${subject.name}${subject.title ? ` ${subject.title}` : ""}`, subject.company, subject.email, subject.consent === undefined ? "" : `수신 동의 ${subject.consent ? "Y" : "N"}`].filter(Boolean).join(" · ") },
    { label: "참석 행사", value: subject.eventName ?? "기록 없음" },
    { label: "사전 질문", value: subject.preQuestion ?? "기록 없음" },
    { label: "설문 응답", value: subject.surveyAnswer ?? "기록 없음" },
    ...(subject.contactLog ? [{ label: "현장·연락 기록", value: subject.contactLog.join(" / ") }] : []),
    { label: "지금까지 보낸 연락", value: subject.sentContacts.length ? subject.sentContacts.join(" · ") : "기록 없음" },
    { label: subject.bodyLabel ?? "문의 원문", value: subject.body },
  ];
}

// ---------------------------------------------------------------------------
// 예시 데이터
// ---------------------------------------------------------------------------

const EVENTS: Record<string, string> = { E01: "CEO 인사이트 특강 · 서울", E02: "HR 담당자 AI 특강", E04: "CEO 인사이트 특강 · 부산", E06: "여성 개발자 커뮤니티 밋업" };
type Via = "thank_you" | "custom_followup" | "periodic";
const CHANNEL_OF: Record<Via, InquiryChannel> = { thank_you: "감사 메일", custom_followup: "맞춤 메일", periodic: "뉴스레터" };
const SENT_OF: Record<Via, string[]> = { thank_you: ["감사 메일"], custom_followup: ["감사 메일", "맞춤 메일"], periodic: ["감사 메일", "뉴스레터"] };
const CATEGORY_OF = { SALES: "영업 문의", MATERIAL: "자료 요청", FACT: "사실 확인", STAFF: "담당자 확인", UNSUBSCRIBE: "수신 거부", AUTO_REPLY: "자동 회신", THANKS_ONLY: "감사 인사" } as const satisfies Record<string, InquiryCategory>;

// 할 일 문구는 backend/reply_classifier/classify_replies.py decide_actions 와 같음
const TODO_SALES = ["영업에 부서 확인 요청 (근거: 참석 행사·사전 질문·설문·보낸 연락)", "이 참가자 정기 발송 중단", "영업 연락은 접수 후 3영업일 안에"];
const TODO_MATERIAL = ["요청 자료를 답변에 첨부해 발송"];
const TODO_FACT = ["확보된 정보로 답변 초안 작성 → 검토 요청", "확보된 정보에 답이 없으면 부서 확인 요청 (AI가 지어내지 않음)"];
const TODO_STAFF = ["부서 확인 요청 후 답변", "확인이 길어지면 중간 답변 보내기"];
const TODO_UNSUB = ["수신 동의를 N으로 바꾸고 정기 발송에서 제외"];
const TODO_OF: Record<keyof typeof CATEGORY_OF, string[]> = { SALES: TODO_SALES, MATERIAL: TODO_MATERIAL, FACT: TODO_FACT, STAFF: TODO_STAFF, UNSUBSCRIBE: TODO_UNSUB, AUTO_REPLY: ["답변 불필요 (다시 보내거나 연락하지 않음)"], THANKS_ONLY: ["답변 불필요"] };

const DRAFT_SALES = "말씀하신 내용은 담당자가 확인해 12월 1일까지 직접 연락드리겠습니다.";
const DRAFT_MATERIAL = "요청하신 자료를 첨부해 드립니다.\n[자료 첨부/링크]";
const DRAFT_FACT = "[확보된 정보로 답변 — 정보가 없으면 담당자 확인]";
const DRAFT_STAFF = "문의하신 내용은 담당자가 확인한 뒤 따로 답변드리겠습니다.";
function aiDraft(cat: keyof typeof CATEGORY_OF, name: string, title: string) {
  const who = `${name} ${title}님`;
  if (cat === "SALES") return `${who}, 회신 주셔서 감사합니다.\n${DRAFT_SALES}\n\n${SIGNATURE}`;
  if (cat === "MATERIAL") return `${who}, ${DRAFT_MATERIAL}\n\n${SIGNATURE}`;
  if (cat === "FACT") return `${who}, 문의 주셔서 감사합니다.\n${DRAFT_FACT}\n\n${SIGNATURE}`;
  if (cat === "STAFF") return `${who}, 회신 주셔서 감사합니다.\n${DRAFT_STAFF}\n\n${SIGNATURE}`;
  return "";
}

type Row = {
  id: string; ev: string; via: Via; name: string; title: string; company: string; email: string; consent: boolean;
  pq?: string; subject: string; body: string; cat: keyof typeof CATEGORY_OF;
  at: string; status: InquiryStatus; dept: DepartmentName; extraTodo?: string[];
  reply?: { at: string; body: string; attachments?: Attachment[] }; interimAt?: string; draft?: string; directNotes?: string[];
  /** 답변 초안에 미리 넣어 둔 첨부 */
  attachments?: Attachment[];
  /** reply_results.csv needs_human / flags, test_replies.json expected.count_as_inquiry */
  human?: true; flags?: string[]; counted?: true;
};
const FLAG_NO_CONSENT = "수신 미동의: 답변에 서비스 소개·다음 행사·뉴스레터 권유 넣지 말 것";
const FLAG_BROCHURE = "소개서 요청 시 영업 판단 참고 표시";

// 접수일(at)·상태·추천 부서·답변 기록은 예시 값. 나머지는 test_replies.json / reply_results.csv 에서 옮김
const ROWS: Row[] = [
  { id: "R01", ev: "E04", via: "custom_followup", name: "임예린", title: "전무", company: "영진메디칼", email: "user188@co22med.example", consent: true, pq: "전 직원 대상으로 진단하면 기간이 얼마나 걸리나요?", subject: "RE: 지난 세미나 질문 관련 안내드립니다", body: "보내주신 글 잘 읽었습니다. 저희가 내년 상반기에 전 직원 대상 AI 교육을 검토 중인데, 300명 기준으로 대략적인 견적을 받아볼 수 있을까요?", cat: "SALES", at: "2026-11-26 10:12", status: "department", dept: "영업", counted: true },
  { id: "R02", ev: "E02", via: "custom_followup", name: "윤건우", title: "인사팀장", company: "성진기공", email: "user125@co17eng.example", consent: true, pq: "1년 계획을 세울 때 참고할 단계가 있나요?", subject: "RE: 문의하신 내용 관련", body: "관련 글 감사합니다. 혹시 다음 주 중에 30분 정도 온라인 미팅 가능할까요? 저희 팀 상황을 설명드리고 어떤 과정이 맞을지 상의드리고 싶습니다.", cat: "SALES", at: "2026-11-27 14:40", status: "review", dept: "영업" },
  { id: "R03", ev: "E02", via: "custom_followup", name: "윤경민", title: "인사팀장", company: "청운금속", email: "user116@co06metal.example", consent: false, pq: "작은 회사는 무엇부터 해야 하나요?", subject: "RE: 질문 주신 내용 안내", body: "직원이 20명 정도인 작은 회사인데요, 비개발 직군도 들을 수 있는 과정이 있다면 구성과 비용을 알고 싶습니다.", cat: "SALES", at: "2026-11-23 09:35", status: "review", dept: "영업", flags: [FLAG_NO_CONSENT] },
  { id: "R04", ev: "E01", via: "thank_you", name: "성수빈", title: "대표", company: "세림모빌리티", email: "user080@co02mob.example", consent: true, pq: "예산이 한정적일 때의 순서가 궁금합니다.", subject: "RE: 참석해 주셔서 감사합니다", body: "발표 자료 잘 받았습니다. 회사 소개서도 같이 받아볼 수 있을까요? 그리고 팀장님께 보고드리려는데 1년 과정 운영 시 대략 비용 범위도 알려주시면 좋겠습니다.", cat: "SALES", at: "2026-11-24 16:05", status: "department", dept: "영업", extraTodo: ["요청한 자료·소개서는 답변에 첨부해 바로 발송"] },
  { id: "R05", ev: "E04", via: "periodic", name: "곽정훈", title: "전무", company: "일신에너지", email: "user194@co26energy.example", consent: true, pq: "어느 부서부터 시작하는 것이 좋을까요?", subject: "RE: 이번 주 추천 글", body: "글 재밌게 봤습니다. 저희도 도입을 진지하게 고민하고 있어서요, 진행 절차가 어떻게 되는지 궁금합니다.", cat: "SALES", at: "2026-11-25 11:20", status: "review", dept: "영업" },
  { id: "R06", ev: "E02", via: "custom_followup", name: "노혜원", title: "인사팀장", company: "성진바이오", email: "user127@co17bio.example", consent: true, pq: "부서별 수준 차이를 어떻게 비교하나요?", subject: "RE: 문의 관련 안내", body: "답변 감사합니다. 저희 쪽에서 맞춤형으로 진단부터 교육까지 묶어서 진행하는 게 가능한지요? 가능하면 제안서를 받아보고 싶습니다.", cat: "SALES", at: "2026-11-27 09:50", status: "answered", dept: "영업" },
  { id: "R07", ev: "E02", via: "thank_you", name: "윤수아", title: "HRD 파트장", company: "보광물산", email: "user103@co18corp.example", consent: true, subject: "RE: 참석해 주셔서 감사합니다", body: "메일에 있는 발표 자료 링크가 열리지 않네요. 다시 보내주실 수 있을까요?", cat: "MATERIAL", at: "2026-11-30 13:15", status: "review", dept: "마케팅", flags: [FLAG_BROCHURE] },
  { id: "R08", ev: "E04", via: "custom_followup", name: "김현우", title: "대표", company: "신화건설", email: "user199@co08const.example", consent: true, pq: "경영진 보고용 지표가 있나요?", subject: "RE: 질문 주신 내용 안내", body: "내부 공유용으로 회사 소개서 PDF 한 부 부탁드립니다.", cat: "MATERIAL", at: "2026-11-24 10:02", status: "answered", dept: "마케팅", reply: { at: "2026-11-24 15:30", body: "김현우 대표님, 요청하신 회사 소개서 PDF를 첨부해 드립니다.\n\n이음러닝 마케팅본부장 드림", attachments: [{ id: "R08-a1", name: "이음러닝_회사소개서.pdf", size: 3_150_000 }] }, flags: [FLAG_BROCHURE] },
  { id: "R09", ev: "E06", via: "thank_you", name: "류영호", title: "교육 담당 과장", company: "유림기공", email: "user223@co16eng.example", consent: false, subject: "RE: 참석해 주셔서 감사합니다", body: "두 번째 발표하신 분 자료만 따로 받을 수 있을까요? 팀원들에게 공유하려고 합니다.", cat: "MATERIAL", at: "2026-11-19 17:44", status: "answer_pending", dept: "마케팅", flags: [FLAG_BROCHURE, FLAG_NO_CONSENT] },
  { id: "R10", ev: "E01", via: "periodic", name: "장시우", title: "상무", company: "보광물산", email: "user076@co18corp.example", consent: true, pq: "반복 보고서 작성을 줄인 사례가 있나요?", subject: "RE: 이번 주 추천 글", body: "글에 나온 사례 보고서 원문도 볼 수 있나요?", cat: "MATERIAL", at: "2026-11-26 08:58", status: "answer_pending", dept: "마케팅", flags: [FLAG_BROCHURE], attachments: [{ id: "R10-a1", name: "발표자료_CEO인사이트특강.pdf", size: 2_480_000 }] },
  { id: "R11", ev: "E01", via: "thank_you", name: "하지우", title: "경영기획실장", company: "동명메디칼", email: "user061@co01med.example", consent: true, subject: "RE: 참석해 주셔서 감사합니다", body: "다음 세미나는 언제쯤 열리나요? 일정 나오면 미리 알고 싶어요.", cat: "FACT", at: "2026-11-27 11:31", status: "review", dept: "마케팅" },
  { id: "R12", ev: "E04", via: "thank_you", name: "안경민", title: "공장장", company: "누리모빌리티", email: "user200@co10mob.example", consent: false, subject: "RE: 참석해 주셔서 감사합니다", body: "다음 행사 일정도 알려주실 수 있나요?", cat: "FACT", at: "2026-11-20 09:12", status: "answered", dept: "마케팅", reply: { at: "2026-11-20 16:10", body: "안경민 공장장님, 문의 주셔서 감사합니다.\n다음 행사 일정이 정해지면 바로 안내드리겠습니다.\n\n이음러닝 마케팅본부장 드림" }, flags: [FLAG_NO_CONSENT] },
  { id: "R13", ev: "E02", via: "thank_you", name: "류보람", title: "대표이사", company: "영진전자", email: "user007@co22elec.example", consent: true, subject: "RE: 참석해 주셔서 감사합니다", body: "설문 링크를 어디서 찾을 수 있을까요? 메일에서 못 찾겠어요.", cat: "FACT", at: "2026-11-24 14:26", status: "review", dept: "마케팅" },
  { id: "R14", ev: "E06", via: "thank_you", name: "곽도현", title: "데이터 분석가", company: "일신테크", email: "user273@co26tech.example", consent: true, subject: "RE: 참석해 주셔서 감사합니다", body: "행사 당일 녹화본도 올라오나요? 못 들은 세션이 있어서요.", cat: "FACT", at: "2026-11-30 10:47", status: "answer_pending", dept: "마케팅" },
  { id: "R15", ev: "E02", via: "thank_you", name: "오하린", title: "교육팀장", company: "서광제약", email: "user135@co21pharm.example", consent: true, subject: "RE: 참석해 주셔서 감사합니다", body: "참석 확인서를 받을 수 있을까요? 사내 교육 이수로 등록하려고 합니다.", cat: "STAFF", at: "2026-11-24 09:18", status: "review", dept: "교육", interimAt: "2026-11-25 10:00", human: true },
  { id: "R16", ev: "E01", via: "custom_followup", name: "남지안", title: "상무", company: "미래솔루션", email: "user083@co04sol.example", consent: true, pq: "사내 자료를 넣어도 되는지 기준이 있나요?", subject: "RE: 질문 주신 내용 안내", body: "보내주신 글은 참고했는데, 결국 사내 고객 데이터를 AI 도구에 넣어도 되는지 이음러닝 입장이 궁금합니다. 저희는 금융권이라 기준이 까다롭습니다.", cat: "SALES", at: "2026-11-20 15:03", status: "department", dept: "경영지원", interimAt: "2026-11-23 09:30" },
  { id: "R17", ev: "E01", via: "custom_followup", name: "최승현", title: "상무", company: "다솜전자", email: "user015@co11elec.example", consent: true, pq: "코딩 테스트에 AI 사용을 허용해야 하나요?", subject: "RE: 질문 주신 내용 안내", body: "코딩 테스트에서 지원자가 AI를 쓰는 걸 허용해야 할지 아직 결론을 못 냈습니다. 다른 회사들은 보통 어떻게 하나요?", cat: "STAFF", at: "2026-11-25 13:37", status: "department", dept: "교육", human: true },
  { id: "R18", ev: "E01", via: "custom_followup", name: "최정훈", title: "대표이사", company: "서광기공", email: "user050@co21eng.example", consent: true, pq: "진단 결과를 인사 평가와 연결해도 되는지 궁금합니다.", subject: "RE: 질문 주신 내용 안내", body: "진단 결과를 인사 평가에 반영하는 회사가 실제로 있나요? 저희는 노조 이슈가 있어서 조심스럽습니다.", cat: "SALES", at: "2026-11-18 11:09", status: "answer_pending", dept: "영업" },
  { id: "R19", ev: "E02", via: "thank_you", name: "최예린", title: "인사 담당 과장", company: "보광물산", email: "user138@co18corp.example", consent: false, subject: "RE: 참석해 주셔서 감사합니다", body: "감사합니다. 그런데 이 메일 주소는 어떻게 아신 건가요? 제가 수신 동의를 한 기억이 없는데요.", cat: "STAFF", at: "2026-11-30 16:22", status: "department", dept: "경영지원", human: true, flags: [FLAG_NO_CONSENT] },
  { id: "R20", ev: "E04", via: "periodic", name: "유태윤", title: "경영지원본부장", company: "미래에너지", email: "user185@co04energy.example", consent: true, pq: "사용 규정을 어떻게 만들었는지 사례가 궁금합니다.", subject: "RE: 이번 주 추천 글", body: "음… 저희 상황이랑은 좀 안 맞는 것 같아요. 다른 것도 있나요?", cat: "STAFF", at: "2026-11-23 17:55", status: "answer_pending", dept: "마케팅", human: true },
  { id: "R21", ev: "E01", via: "custom_followup", name: "허기현", title: "상무", company: "남양물산", email: "user037@co15corp.example", consent: true, pq: "영업 조직에 맞는 실습 사례가 궁금합니다.", subject: "RE: 질문 주신 내용 안내", body: "지난번 행사장에서 상무님께서 사례집 따로 보내주신다고 하셨는데 아직 못 받았습니다.", cat: "STAFF", at: "2026-11-26 15:48", status: "answer_pending", dept: "마케팅", human: true },
  { id: "R22", ev: "E04", via: "periodic", name: "성진혁", title: "경영지원본부장", company: "호연시스템", email: "user206@co29sys.example", consent: true, subject: "RE: 이번 주 추천 글", body: "더 이상 이런 메일 보내지 말아주세요.", cat: "UNSUBSCRIBE", at: "2026-11-25 08:40", status: "no_reply", dept: "마케팅" },
  { id: "R23", ev: "E04", via: "periodic", name: "안재현", title: "상무", company: "청운유통", email: "user186@co06dist.example", consent: true, pq: "교육 전후 차이를 숫자로 보여 줄 수 있나요?", subject: "RE: 이번 주 추천 글", body: "글은 좋은데 빈도가 좀 잦네요. 정기 메일은 그만 받고, 행사 소식만 받고 싶습니다.", cat: "UNSUBSCRIBE", at: "2026-12-01 09:05", status: "answer_pending", dept: "마케팅", human: true },
  { id: "R24", ev: "E01", via: "thank_you", name: "송유나", title: "대표이사", company: "다솜정밀", email: "user043@co11prec.example", consent: true, subject: "Automatic reply: 참석해 주셔서 감사합니다", body: "I am out of the office until Dec 3 with limited access to email. For urgent matters, please contact my colleague.", cat: "AUTO_REPLY", at: "2026-11-21 09:00", status: "no_reply", dept: "마케팅" },
  { id: "R25", ev: "E06", via: "custom_followup", name: "윤경민", title: "프로덕트 매니저", company: "동아금속", email: "user281@co14metal.example", consent: true, subject: "[자동회신] RE: 질문 주신 내용 안내", body: "안녕하세요. 11월 28일까지 휴가로 메일 확인이 어렵습니다. 복귀 후 회신드리겠습니다.", cat: "AUTO_REPLY", at: "2026-11-24 07:30", status: "no_reply", dept: "마케팅" },
  { id: "R26", ev: "E01", via: "thank_you", name: "남성민", title: "부사장", company: "중앙메디칼", email: "user032@co23med.example", consent: false, subject: "RE: 참석해 주셔서 감사합니다", body: "좋은 행사 감사했습니다!", cat: "THANKS_ONLY", at: "2026-11-21 10:14", status: "no_reply", dept: "마케팅" },
  { id: "R27", ev: "E04", via: "custom_followup", name: "배보람", title: "대표이사", company: "다솜정밀", email: "user202@co11prec.example", consent: true, subject: "RE: 질문 주신 내용 안내", body: "자세히 정리해 주셔서 고맙습니다. 내부에서 먼저 검토해 보고 필요하면 다시 연락드리겠습니다.", cat: "STAFF", at: "2026-11-25 14:02", status: "answered", dept: "영업", reply: { at: "2026-11-26 10:20", body: "배보람 대표이사님, 회신 주셔서 감사합니다.\n검토하시다가 궁금하신 점이 생기면 언제든 편하게 연락 주세요.\n\n이음러닝 마케팅본부장 드림" }, human: true },
];

/** R03: 영업 회신을 이미 반영해 검토 대기 (모아보기 완료 카드) */
const R03_FINAL = "윤경민 인사팀장님, 문의 주셔서 감사합니다.\n\n20명 규모라면 비개발 직군 대상 4주 기초 과정부터 시작하시길 권해 드립니다. 과정 구성표와 1인당 비용 범위를 첨부해 드립니다.\n\n더 궁금하신 점이 있으면 편하게 회신 주세요.\n\n이음러닝 마케팅본부장 드림";

/** 고객이 회신한 원래 메일 제목 (RE:·자동회신 머리말을 뗌) */
function originalSubject(subject: string) { return subject.replace(/^(\[자동회신\]\s*)?(Automatic reply:\s*)?(RE:\s*)?/i, ""); }
/** 예시: 고객이 회신한 메일은 접수 전날 09:00 에 보낸 것으로 둠 */
function dayBefore(value: string) { const date = toUtc(value); date.setUTCDate(date.getUTCDate() - 1); return fromUtc(date); }

function toInquiry(row: Row): Inquiry {
  const channel = CHANNEL_OF[row.via];
  const messages: InquiryMessage[] = [
    { id: `${row.id}-sent`, at: `${dayBefore(row.at)} 09:00`, direction: "outbound", kind: "보낸 메일", subject: originalSubject(row.subject), body: `이음러닝이 보낸 ${channel}이에요. 고객이 이 메일에 회신했어요.` },
    { id: `${row.id}-in`, at: row.at, direction: "inbound", kind: "문의", subject: row.subject, body: row.body },
  ];
  if (row.interimAt) messages.push({ id: `${row.id}-interim`, at: row.interimAt, direction: "outbound", kind: "중간 답변", body: interimText(row) });
  if (row.reply) messages.push({ id: `${row.id}-out`, at: row.reply.at, direction: "outbound", kind: "답변", subject: row.subject.startsWith("RE:") ? row.subject : `RE: ${row.subject}`, body: row.reply.body, attachments: row.reply.attachments });
  messages.sort((x, y) => x.at.localeCompare(y.at));
  const replies = !["UNSUBSCRIBE", "AUTO_REPLY", "THANKS_ONLY"].includes(row.cat);
  const checks = [
    ...(replies ? [isImportant(row.title) ? "개별 승인 (대표·임원)" : "일괄 승인"] : []),
    ...(row.human ? ["담당자 확인 필요"] : []),
    ...(row.flags ?? []),
  ];
  return {
    id: row.id, name: row.name, title: row.title, company: row.company, email: row.email, consent: row.consent,
    eventId: row.ev, eventName: EVENTS[row.ev], preQuestion: row.pq, channel, sentContacts: SENT_OF[row.via], body: row.body,
    category: CATEGORY_OF[row.cat], receivedAt: row.at.slice(0, 10), receivedAtTime: row.at, subject: row.subject, status: row.status, messages,
    aiTodo: [...TODO_OF[row.cat], ...(row.extraTodo ?? [])], salesCount: row.counted ? "영업 문의 1건 (견적 요청)" : undefined, checks, recommendedDepartment: row.dept,
    draft: row.id === "R03" ? R03_FINAL : row.draft ?? aiDraft(row.cat, row.name, row.title), draftAttachments: row.attachments ?? [],
    directNotes: row.directNotes, interimSentAt: row.interimAt?.slice(0, 10),
  };
}

export const exampleInquiries: Inquiry[] = ROWS.map(toInquiry);

/** 맞춤 메일 담당자 연결로 들어온 건 (문의 답변 목록에는 없음). 사전 질문을 문의로 씀 */
export const examplePersonalMailCases: CaseSubject[] = [
  { id: "PM-E01-허기현", name: "허기현", title: "상무", company: "남양물산", email: "user037@co15corp.example", consent: true, eventId: "E01", eventName: EVENTS.E01, preQuestion: "영업 조직에 맞는 실습 사례가 궁금합니다.", channel: "맞춤 메일", sentContacts: ["감사 메일"], body: "영업 조직에 맞는 실습 사례가 궁금합니다." },
  { id: "PM-E04-유태윤", name: "유태윤", title: "경영지원본부장", company: "미래에너지", email: "user185@co04energy.example", consent: true, eventId: "E04", eventName: EVENTS.E04, preQuestion: "사용 규정을 어떻게 만들었는지 사례가 궁금합니다.", channel: "맞춤 메일", sentContacts: ["감사 메일"], body: "사용 규정을 어떻게 만들었는지 사례가 궁금합니다." },
];

function req(input: Omit<DepartmentRequest, "requester" | "unread" | "status"> & Partial<Pick<DepartmentRequest, "unread" | "status">>): DepartmentRequest {
  return { requester: REQUESTER, unread: false, status: "checking", ...input };
}

export const exampleRequests: DepartmentRequest[] = [
  // R01 영업 · 새 요청(N), 기한 전
  req({ id: "Q01", caseId: "R01", origin: "문의 답변", department: "영업", ask: "300명 기준 대략적인 견적을 고객에게 안내할 수 있을지 확인 부탁드립니다.", dueDate: "2026-12-03", sentAt: "2026-11-30", unread: true }),
  // R02 영업 직접 연락했으나 연락 안 닿음 → 반영 필요 → [답변에 반영] (메일로 답변)
  req({ id: "Q15", caseId: "R02", origin: "문의 답변", department: "영업", ask: "다음 주 30분 온라인 미팅 요청입니다. 가능한 일정 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-11-28", status: "replied", repliedAt: "2026-11-30", reply: { mode: "direct", contactedAt: "2026-11-30", result: "연락 안 닿음", salesLead: false, memo: "다음 주 화·수요일 오후에 30분 온라인 미팅이 가능합니다. 편하신 시간을 회신 주시면 일정을 잡아 드리겠습니다." } }),
  // R03 영업 회신 → 이미 반영 (완료 카드)
  req({ id: "Q02", caseId: "R03", origin: "문의 답변", department: "영업", ask: "20명 규모 비개발 직군 과정 구성과 비용 범위를 알려 주세요.", dueDate: "2026-11-26", sentAt: "2026-11-24", status: "replied", repliedAt: "2026-11-26", reply: { mode: "marketing", text: "20명 규모라면 비개발 직군 대상 4주 기초 과정부터 시작하시길 권해 드립니다. 과정 구성표와 1인당 비용 범위를 첨부해 드립니다." } }),
  // R04 영업(기한 지남) + 마케팅(회신 완료) → 회신 1/2
  req({ id: "Q03", caseId: "R04", origin: "문의 답변", department: "영업", ask: "1년 과정 운영 시 비용 범위를 안내할 수 있을지 확인 부탁드립니다.", dueDate: "2026-11-27", sentAt: "2026-11-25" }),
  req({ id: "Q04", caseId: "R04", origin: "문의 답변", department: "마케팅", ask: "회사 소개서 최신본 전달 부탁드립니다.", dueDate: "2026-11-27", sentAt: "2026-11-25", status: "replied", repliedAt: "2026-11-25", reply: { mode: "marketing", text: "회사 소개서 최신본(2026년 11월판)을 첨부해 드립니다." } }),
  // R05 영업 직접 연락(추가 진행 예정) → 반영 필요 → [답변 완료]
  req({ id: "Q05", caseId: "R05", origin: "문의 답변", department: "영업", ask: "도입 진행 절차 안내가 필요합니다. 상담 가능 여부 확인 부탁드립니다.", dueDate: "2026-11-28", sentAt: "2026-11-26", status: "replied", repliedAt: "2026-11-27", reply: { mode: "direct", contactedAt: "2026-11-27", result: "추가 진행 예정", salesLead: true, memo: "12월 4일 오후 2시 온라인 미팅" } }),
  // R06 영업 직접 연락 → [답변 완료]로 끝남 (부서 직접 연락)
  req({ id: "Q06", caseId: "R06", origin: "문의 답변", department: "영업", ask: "진단부터 교육까지 묶은 맞춤 제안이 가능한지, 제안서 전달 가능 여부 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-11-27", status: "replied", repliedAt: "2026-11-28", reply: { mode: "direct", contactedAt: "2026-11-28", result: "추가 진행 예정", salesLead: true, memo: "맞춤 제안서 12월 5일까지 전달 예정" } }),
  // R15 교육 마케팅에 회신 → 반영 필요 → [답변에 반영]
  req({ id: "Q07", caseId: "R15", origin: "문의 답변", department: "교육", ask: "HR 담당자 AI 특강 참석 확인서 발급이 가능한지 확인 부탁드립니다.", dueDate: "2026-11-27", sentAt: "2026-11-25", status: "replied", repliedAt: "2026-11-26", reply: { mode: "marketing", text: "참석 확인서는 PDF로 발급해 드릴 수 있습니다. 성함과 소속이 맞는지 확인 후 첨부해 드립니다." } }),
  // R16 경영지원(회신 완료) + 기술지원(기한 지남)
  req({ id: "Q08", caseId: "R16", origin: "문의 답변", department: "경영지원", ask: "사내 고객 데이터를 AI 도구에 넣는 것에 대한 회사 입장(개인정보 기준) 확인 부탁드립니다.", dueDate: "2026-11-26", sentAt: "2026-11-23", status: "replied", repliedAt: "2026-11-25", reply: { mode: "marketing", text: "고객 개인정보는 외부 AI 도구에 넣지 않는 것을 원칙으로 안내드리고 있습니다. 금융권 기준에 맞춘 사내 가이드 예시를 함께 보내 드릴 수 있습니다." } }),
  req({ id: "Q09", caseId: "R16", origin: "문의 답변", department: "기술지원", ask: "사내 설치형(외부 전송 없는) 구성이 가능한지 확인 부탁드립니다.", dueDate: "2026-11-26", sentAt: "2026-11-23" }),
  // R17 기술지원 → 교육으로 이관 (교육에 새 요청 N)
  req({ id: "Q10", caseId: "R17", origin: "문의 답변", department: "기술지원", ask: "코딩 테스트에서 AI 사용을 허용하는 다른 회사 사례가 있는지 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-11-26", status: "transferred", transferredTo: "교육", transferReason: "채용 평가 과정 사례는 교육에서 관리합니다." }),
  req({ id: "Q11", caseId: "R17", origin: "문의 답변", department: "교육", ask: "코딩 테스트에서 AI 사용을 허용하는 다른 회사 사례가 있는지 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-11-27", unread: true, transferredFrom: "기술지원", transferReason: "채용 평가 과정 사례는 교육에서 관리합니다." }),
  // R19 경영지원 · 새 요청(N)
  req({ id: "Q12", caseId: "R19", origin: "문의 답변", department: "경영지원", ask: "수신 동의 기록이 있는지, 이메일 수집 경로를 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-12-01", unread: true }),
  // 맞춤 메일 담당자 연결
  req({ id: "Q13", caseId: "PM-E01-허기현", origin: "맞춤 메일", department: "교육", ask: "영업 조직에 맞는 실습 사례 자료가 있는지 확인 부탁드립니다.", dueDate: "2026-12-02", sentAt: "2026-11-28" }),
  // 영업 직접 연락(안내 완료) → [답변 완료]
  req({ id: "Q14", caseId: "PM-E04-유태윤", origin: "맞춤 메일", department: "영업", ask: "AI 사용 규정을 만든 고객사 사례 안내가 가능한지 확인 부탁드립니다.", dueDate: "2026-11-27", sentAt: "2026-11-25", status: "replied", repliedAt: "2026-11-26", reply: { mode: "direct", contactedAt: "2026-11-26", result: "안내 완료", salesLead: false, memo: "규정 사례는 소개서 4장 참고로 안내" } }),
];

/** 이미 끝낸 건 (모아보기 완료). R03 = 답변에 반영, R06 = 부서 직접 연락으로 답변 완료 */
export const exampleClosures: Record<string, CaseClosure> = {
  R03: { kind: "reflected", at: "2026-11-26" },
  R06: { kind: "direct", at: "2026-11-28" },
};

/** 문의 등록 창 기존 참석자 검색용: 문의 27건에 없는 다른 행사 참석 이력 (예시). 같은 사람이 행사마다 한 줄씩 나옴 */
export type Attendance = Pick<CaseSubject, "name" | "title" | "company" | "email" | "consent" | "eventId" | "eventName" | "preQuestion">;
export const exampleExtraAttendances: Attendance[] = [
  { name: "임예린", title: "전무", company: "영진메디칼", email: "user188@co22med.example", consent: true, eventId: "E01", eventName: EVENTS.E01 },
  { name: "장시우", title: "상무", company: "보광물산", email: "user076@co18corp.example", consent: true, eventId: "E02", eventName: EVENTS.E02 },
];
