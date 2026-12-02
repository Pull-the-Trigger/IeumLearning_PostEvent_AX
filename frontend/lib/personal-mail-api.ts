/** 맞춤 메일 API (/personal-mail) 호출 함수와 타입. 응답 형식은 backend/app/personal_mail.py 기준 (docs/personal-mail.md). */
import { ApiError, apiGet, apiPost, apiPut } from "@/lib/api";
import type { MailStatus } from "@/components/mail-common";

export type PersonalMailPhase = "before" | "after";
/** 받는 사람 상태: 검토 대기 / 발송 예정 / 발송 완료 */
export type PersonalRecipientStatus = "review" | "scheduled" | "sent";
export type ApprovalType = "individual" | "bulk";
export type AnswerBranch = "SALES" | "ARTICLE" | "STAFF" | "CUSTOM_TOPIC";

export type PersonalMailSummary = {
  eventId: string; eventName: string; eventDate: string; phase: PersonalMailPhase; status: MailStatus; attendanceUploaded: boolean;
  /** 참석 명단 인원 · 맞춤 메일 받는 사람 · 명단엔 있는데 맞춤 메일 초안이 없는 사람 */
  attendedCount: number; recipientCount: number; unmatchedCount: number;
  excludedCount: number; finalCount: number; individualCount: number;
  /** 지금 보낼 수 있는(승인이 유효한) 메일 수 · 재승인이 필요한 수 · 승인 안 한 메일 수 (individual = 중요 / bulk = 그 밖) */
  approvedCount: number; invalidCount: number; individualLeft: number; bulkLeft: number;
  /** 검토 대기 중 승인한(유효) 메일 수 (individual = 중요 / bulk = 그 밖) */
  individualApproved: number; bulkApproved: number;
  scheduledCount: number; sentCount: number; pendingCount: number;
  /** 'YYYY-MM-DD 23:59' (행사 다음 날부터 영업일 5일째 = 일주일) */
  sendBy: string | null; sendByPassed: boolean | null;
  /** 목표일 'YYYY-MM-DD 23:59' (행사 다음 날부터 영업일 3일째). 지나면 '목표 지남'(주의) */
  targetBy?: string | null; targetPassed?: boolean | null; scheduledAt?: string; sentAt?: string;
  /** 발송 완료 근거: 이 화면 승인(approval) / 기존 발송 기록(record, 행사별 설정 event_mail_settings.personal_mail_record_sent) */
  sentSource?: "approval" | "record" | null;
};

export type ContactRecord = { date?: string; method?: string; memo?: string; result?: string };
export type AttendHistoryItem = { eventId: string; eventName: string; eventDate: string; preQuestion?: string; surveyResponded?: boolean; current?: boolean };
export type PersonalEvidence = {
  question?: string;
  contacts?: ContactRecord[];
  survey?: { topic?: string; adoption?: string; contactWish?: string };
  attendCount?: number;
  attendHistory?: AttendHistoryItem[];
  article?: { id: string; title: string; publishedDate?: string | null };
  /** 추천 글이 없을 때 그 사유 */
  articleReason?: string;
  /** 담당자 연결 갈래(SALES·STAFF)면 true. 담당자 이름·기한은 화면에 보내지 않음 */
  staff?: boolean;
  consent?: "Y" | "N";
};
export type PersonalRecipient = {
  email: string; name: string; company?: string | null; title?: string | null;
  approvalType: ApprovalType; approvalReason?: string | null;
  /** 중요 이유 짧은 이름: "대표·임원" / "설문 연락 요청" (배지 옆) */
  approvalTags: string[];
  branch: AnswerBranch; branchLabel: string; questionTopic?: string | null;

  /** 초안이 만들어진 시각. 승인·예약 때 그대로 돌려보내면, 그사이 초안이 다시 만들어졌을 때 서버가 처리하지 않고 409 를 줌 */
  version?: string | null;
  status: PersonalRecipientStatus; approved: boolean; approvalInvalid: boolean; excluded: boolean; edited: boolean; approvedBy?: string | null;
  subject: string; body: string; sentenceSource: "template" | "ai";
  evidence: PersonalEvidence; warnings: string[];
  /** 요청함 연결. dept = backend/config/org.json 부서, due = 회신 기한 (null 이면 발송일 + 3영업일). 메일이 발송되면 부서 요청이 만들어짐 */
  request: { send: boolean; dept: string; due?: string | null };
  validEmail: boolean;
};
export type PersonalHistoryItem = { at: string; mode: "now" | "scheduled" | "record"; count: number; status: "sent" | "scheduled"; approvedBy?: string };
export type PersonalMailDetail = PersonalMailSummary & {
  recipients: PersonalRecipient[]; history: PersonalHistoryItem[]; departments: string[];
  result?: { approved?: number; mode?: "now" | "scheduled"; count?: number; remaining?: number; at?: string; warnings?: string[]; canceled?: number; unapproved?: number; skipped?: number; stale?: string[] };
};

const eventPath = (eventId: string) => `/personal-mail/${encodeURIComponent(eventId)}`;
const personPath = (eventId: string, email: string) => `${eventPath(eventId)}/recipients/${encodeURIComponent(email)}`;

export function getPersonalMailList() { return apiGet<PersonalMailSummary[]>("/personal-mail"); }
export function getPersonalMailDetail(eventId: string) { return apiGet<PersonalMailDetail>(eventPath(eventId)); }
export function approvePersonalMail(eventId: string, email: string, version?: string | null) { return apiPost<PersonalMailDetail>(`${personPath(eventId, email)}/approve`, version ? { version } : undefined); }
export function unapprovePersonalMail(eventId: string, email: string) { return apiPost<PersonalMailDetail>(`${personPath(eventId, email)}/unapprove`); }
export function approvePersonalMailSelected(eventId: string, emails: string[], versions?: Record<string, string>) { return apiPost<PersonalMailDetail>(`${eventPath(eventId)}/approve-selected`, { emails, versions }); }
export function unapprovePersonalMailAll(eventId: string) { return apiPost<PersonalMailDetail>(`${eventPath(eventId)}/unapprove-all`); }
export function setPersonalMailExcluded(eventId: string, email: string, excluded: boolean) { return apiPut<PersonalMailDetail>(`${personPath(eventId, email)}/excluded`, { excluded }); }
export function savePersonalMailExclusions(eventId: string, excludedEmails: string[]) { return apiPut<PersonalMailDetail>(`${eventPath(eventId)}/exclusions`, { excludedEmails }); }
export function savePersonalMailDraft(eventId: string, email: string, subject: string, body: string) { return apiPut<PersonalMailDetail>(`${personPath(eventId, email)}/draft`, { subject, body }); }
export function restorePersonalMailDraft(eventId: string, email: string) { return apiPost<PersonalMailDetail>(`${personPath(eventId, email)}/restore`); }
export function savePersonalMailRequest(eventId: string, email: string, body: { send: boolean; dept: string; due?: string | null }) { return apiPut<PersonalMailDetail>(`${personPath(eventId, email)}/request`, body); }
export const STALE_DRAFT_MESSAGE = "업로드로 초안이 새로 만들어졌어요. 다시 확인해 주세요.";
/** 승인·예약 때 화면이 본 초안이 그사이 다시 만들어졌을 때 서버가 주는 409 */
export function isStaleDraftError(error: unknown) { return error instanceof ApiError && error.status === 409 && (error.detail as { code?: string } | undefined)?.code === "stale_draft"; }
export function sendPersonalMail(eventId: string, body: { mode: "now" | "scheduled"; scheduledAt?: string; versions?: Record<string, string> }) { return apiPost<PersonalMailDetail>(`${eventPath(eventId)}/send`, body); }
export function cancelPersonalMail(eventId: string) { return apiPost<PersonalMailDetail>(`${eventPath(eventId)}/cancel`); }
