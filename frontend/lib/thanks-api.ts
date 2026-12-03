/** 감사 메일 승인 API (/thanks) 호출 함수와 타입. 응답 형식은 backend/app/thanks.py 기준. */
import { apiGet, apiPost, apiPostForm, apiPut } from "@/lib/api";
import type { RowsPreview } from "@/lib/data-upload-api";

export type ThanksStatus = "draft" | "review" | "scheduled" | "sent";
export type ThanksApprovalStatus = "none" | "scheduled" | "sent" | "excluded";
export type ThanksPhase = "before" | "after";
/** 참석 명단 업로드 기록 (event_uploads). uploaded=false 면 나머지 키가 없음. */
export type ThanksAttendance = { uploaded: boolean; fileName?: string; rowCount?: number; uploadedAt?: string; source?: "initial_load" | "upload" };

/** GET /thanks 한 행. 값이 없으면 키가 빠짐 (sendBy, sendByPassed, scheduledAt, sentAt, sentSource).
 *  phase: 행사일 > 기준일이면 before. sentSource: 발송 완료일 때 record(원본 기록) / approval(시스템 승인).
 *  sendBy: 초안이 없어도 행사일 다음 날 12:00. personalMailDeadline: 맞춤 메일 기한(행사일 + 7일, 홈과 같음). */
export type ThanksSummary = {
  eventId: string;
  eventName: string;
  eventDate: string;
  draftCount: number;
  excludedCount: number;
  status: ThanksStatus;
  sendBy?: string;
  sendByPassed?: boolean;
  scheduledAt?: string;
  sentAt?: string;
  phase: ThanksPhase;
  sentSource?: "record" | "approval";
  attendance: ThanksAttendance;
  slidesShared: boolean;
  personalMailDeadline?: string;
  /** 이 시스템에서 승인한 사람 (원본 기록 발송·예전 승인이면 없음) */
  approvedBy?: string;
};

export type ThanksRecipient = {
  draftId: string;
  email: string;
  name: string;
  company: string;
  title: string;
  subject: string;
  body: string;
  sender: string;
  surveyIncluded: boolean;
  approvalStatus: ThanksApprovalStatus;
  approvalInvalid: boolean;
};

/** exclusions: 제외할 이메일 (검토 대기는 저장된 목록, 발송 예정·완료는 실제 승인 기록) */
export type ThanksDetail = ThanksSummary & { recipients: ThanksRecipient[]; exclusions: string[] };

/** 제외 대상은 보내지 않음: PUT /thanks/{id}/exclusions 로 저장한 목록을 서버가 씀 */
export type ThanksApproveBody = { mode: "now" | "scheduled"; scheduledAt?: string };
export type ThanksApproveResult = ThanksSummary & { warnings: string[] };

export type HealthInfo = { status: string; db: string; today: string; demo: boolean };

/** 행사별 감사 메일 문안 (POST /thanks/{id}/template 본문). 링크·자료 공유 여부는 settings API 로 저장. */
export type ThanksTemplateInput = { subjectTemplate: string; bodyTemplate: string; surveyAskBlock: string };
export type ThanksTemplateField = keyof ThanksTemplateInput;

/** GET /thanks/{id}/template. customized=false 면 template.txt + config.json 기본값. */
export type ThanksTemplate = ThanksTemplateInput & {
  eventId: string;
  /** 승인자 표시 이름 (config.json sender 에서 이메일을 뺀 값) */
  approver: string;
  slidesUrl: string;
  surveyUrl: string;
  customized: boolean;
  updatedAt?: string;
  placeholders: { subjectTemplate: string[]; bodyTemplate: string[]; surveyAskBlock: string[] };
  slidesShared: boolean;
  unsharedReason: "instructor" | "other" | null;
  fixed: { surveyThanksBlock: string; signature: string; slidesSharedBlock: string; slidesUnsharedBlocks: { instructor: string; other: string } };
};

/** 저장·되돌리기 응답: 저장 후 문안 + 행사 상태, 이번에 무효가 된 승인 수, 글쓰기 기준 경고. */
export type ThanksTemplateSaveResult = ThanksTemplate & { status: ThanksStatus; invalidatedCount: number; warnings: string[] };

/** 초안 변화 (명단·설문 저장 응답). frozen=true 면 발송 완료 행사라 초안을 바꾸지 않음. */
export type ThanksDraftChange = { created: number; updated: number; removed: number; surveyAskRemoved: number; invalidated: number; frozen: boolean };

/** 저장 뒤 자동 분석 결과 (backend/app/auto_analysis.py after_save). 실패해도 저장은 된 상태 */
export type AutoAnalysis = { lines: string[]; failed: boolean };

/** POST /thanks/{id}/attendance/preview (저장 안 함). columns: 원본 열 → 표준 열(못 맞추면 null, 무시하면 "(무시)"). */
export type AttendancePreview = {
  eventId: string; fileName: string; fileEventId: string | null; rowCount: number; validRows: number;
  attendedCount: number; consentCount: number; newPeople: number; columns: Record<string, string | null>;
  /** 찾지 못한 필수 열 이름 (이메일·이름·출석) */
  missingColumns: string[];
  errors: string[]; warnings: string[]; canSave: boolean;
  /** 새로 들어옴 / 바뀜 / 그대로 / 넣지 않음 (행 단위) */
  rowsPreview?: RowsPreview;
};
export type AttendanceSaveResult = AttendancePreview & { uploadId: number; uploadedAt: string; drafts: ThanksDraftChange; status: ThanksStatus; draftCount: number; phase: ThanksPhase; autoAnalysis: AutoAnalysis };

/** POST /thanks/{id}/surveys/preview (저장 안 함). */
export type SurveyFilePreview = {
  eventId: string; fileName: string; rowCount: number; eventRows: number; otherEventRows: number; futureRows: number;
  duplicateRows: number; newRows: number; unknownEmailRows: number; linkedAttendees: number;
  errors: string[]; warnings: string[]; canSave: boolean;
};
export type SurveyFileSaveResult = SurveyFilePreview & { newResponses: number; surveyAskRemoved: number; invalidatedCount: number; drafts: ThanksDraftChange; responseCount: number; status: ThanksStatus; draftCount: number; phase: ThanksPhase; autoAnalysis: AutoAnalysis };

/** GET /thanks/{id}/survey-sync. responseCount = 기준일까지 DB 에 들어온 그 행사 설문 응답 수. */
export type SurveySync = { eventId: string; connected: boolean; sheetUrl: string | null; connectedAt: string | null; lastSyncedAt: string | null; lastNewCount: number | null; responseCount: number; source: string };

/** 행사별 발표 자료·설문 링크 설정 (GET/POST /thanks/{id}/settings). unsharedReason: 강사 요청(instructor) / 기타(other). */
export type UnsharedReason = "instructor" | "other";
export type ThanksMailSettings = { eventId: string; surveyUrl: string; slidesUrl: string; slidesShared: boolean; unsharedReason: UnsharedReason | null; updatedAt?: string };
export type ThanksMailSettingsInput = { surveyUrl: string; slidesUrl?: string; slidesShared: boolean; unsharedReason?: UnsharedReason | null };
export type ThanksMailSettingsSaveResult = ThanksMailSettings & { status: ThanksStatus; invalidatedCount: number; warnings: string[] };

/** POST /thanks/{id}/survey-sync/pull (응답 새로 가져오기, 시뮬레이션). draftsFrozen=true 면 발송 완료라 초안 안 바뀜. */
export type SurveyPullResult = { eventId: string; newResponses: number; linkedAttendees: number; surveyAskRemoved: number; invalidatedCount: number; draftsFrozen: boolean; lastSyncedAt: string; responseCount: number; status: ThanksStatus; draftCount: number; phase: ThanksPhase; autoAnalysis: AutoAnalysis };

const eventPath = (eventId: string) => `/thanks/${encodeURIComponent(eventId)}`;
const fileForm = (file: File) => { const form = new FormData(); form.append("file", file); return form; };

export function getThanksList() { return apiGet<ThanksSummary[]>("/thanks"); }
export function getThanksDetail(eventId: string) { return apiGet<ThanksDetail>(eventPath(eventId)); }
export function approveThanks(eventId: string, body: ThanksApproveBody) { return apiPost<ThanksApproveResult>(`${eventPath(eventId)}/approve`, body); }
export function saveThanksExclusions(eventId: string, excludedEmails: string[]) { return apiPut<ThanksSummary & { exclusions: string[] }>(`${eventPath(eventId)}/exclusions`, { excludedEmails }); }
export function cancelThanks(eventId: string) { return apiPost<ThanksSummary>(`${eventPath(eventId)}/cancel`); }
export function getHealth() { return apiGet<HealthInfo>("/health"); }
export function getThanksTemplate(eventId: string) { return apiGet<ThanksTemplate>(`${eventPath(eventId)}/template`); }
export function saveThanksTemplate(eventId: string, body: ThanksTemplateInput) { return apiPost<ThanksTemplateSaveResult>(`${eventPath(eventId)}/template`, body); }
export function resetThanksTemplate(eventId: string) { return apiPost<ThanksTemplateSaveResult>(`${eventPath(eventId)}/template/reset`); }
export function previewAttendance(eventId: string, file: File) { return apiPostForm<AttendancePreview>(`${eventPath(eventId)}/attendance/preview`, fileForm(file)); }
export function saveAttendance(eventId: string, file: File) { return apiPostForm<AttendanceSaveResult>(`${eventPath(eventId)}/attendance`, fileForm(file)); }
export function previewSurveyFile(eventId: string, file: File) { return apiPostForm<SurveyFilePreview>(`${eventPath(eventId)}/surveys/preview`, fileForm(file)); }
export function saveSurveyFile(eventId: string, file: File) { return apiPostForm<SurveyFileSaveResult>(`${eventPath(eventId)}/surveys`, fileForm(file)); }
export function getSurveySync(eventId: string) { return apiGet<SurveySync>(`${eventPath(eventId)}/survey-sync`); }
export function templateInput(t: ThanksTemplateInput): ThanksTemplateInput { return { subjectTemplate: t.subjectTemplate, bodyTemplate: t.bodyTemplate, surveyAskBlock: t.surveyAskBlock }; }
export function getThanksSettings(eventId: string) { return apiGet<ThanksMailSettings>(`${eventPath(eventId)}/settings`); }
export function saveThanksSettings(eventId: string, body: ThanksMailSettingsInput) { return apiPost<ThanksMailSettingsSaveResult>(`${eventPath(eventId)}/settings`, body); }
export function saveSurveySync(eventId: string, body: { connected: boolean; sheetUrl?: string | null }) { return apiPost<SurveySync>(`${eventPath(eventId)}/survey-sync`, body); }
export function pullSurveySync(eventId: string) { return apiPost<SurveyPullResult>(`${eventPath(eventId)}/survey-sync/pull`); }

/** 'YYYY-MM-DD' 다음 날 (브라우저 날짜·시간대와 무관하게 문자열 기준으로 계산). */
export function nextDay(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + 1)).toISOString().slice(0, 10);
}
