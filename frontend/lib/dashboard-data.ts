import { apiGet } from "@/lib/api";

/** DESIGN_RULES 3-2장 상태 tone. 다른 파일은 이 타입을 가져다 쓴다. */
export type StatusTone = "warning" | "pending" | "complete" | "muted" | "danger";

// ---- GET /dashboard 응답 (backend/app/dashboard.py) ----
export type DashboardTaskKey = "thanks" | "thanksDraft" | "personalMail" | "personalContent" | "newsletter" | "inquiryReplies" | "departmentReplies" | "departmentRequests";
export type DashboardTask = { key: DashboardTaskKey; href: string; team?: string; count: number | null; unit: string | null; tone: StatusTone; ready: boolean; reason?: string; done?: number; total?: number };
export type DashboardStatus = { status: string; label: string; tone: StatusTone; deadline: string | null; overdue: boolean; sendBy?: string };
export type DashboardEvent = {
  eventId: string; eventName: string; eventDate: string; attendedCount: number;
  thanks: DashboardStatus; survey: { responses: number; attended: number; label: string };
  personalMail: DashboardStatus & { total: number; done: number; pending: number };
};
export type DashboardScheduleKind = "thanksDeadline" | "personalMailDeadline" | "personalContentRound" | "departmentReplyDue" | "eventDay";
/** departmentReplyDue: 같은 날·같은 부서의 확인중 요청을 한 줄로 (department, count 건) */
export type DashboardSchedule = { date: string; kind: DashboardScheduleKind; title: string; eventId?: string; eventName?: string; department?: string; count?: number; label: string; tone: StatusTone; overdue: boolean; href: string };
export type DashboardResponse = { today: string; tasks: DashboardTask[]; events: { total: number; items: DashboardEvent[] }; schedules: DashboardSchedule[] };

export function getDashboard() { return apiGet<DashboardResponse>("/dashboard"); }
export function getHealth() { return apiGet<{ status: string; today: string; demo: boolean }>("/health"); }

// ---- 날짜 표시 (기준일은 백엔드 today 를 받아서 쓴다. 화면에서 오늘 날짜를 새로 구하지 않음) ----
function toDate(value: string) { return new Date(`${value.slice(0, 10)}T00:00:00+09:00`); }
const SEOUL = { timeZone: "Asia/Seoul" } as const;
/** "2026년 9월 17일 목요일" */
export function formatLongDate(value: string) { return new Intl.DateTimeFormat("ko-KR", { ...SEOUL, year: "numeric", month: "long", day: "numeric", weekday: "long" }).format(toDate(value)); }
/** "2026.09.17" */
export function formatDotDate(value: string) { return value.slice(0, 10).replaceAll("-", "."); }
/** "09.10" */
export function formatShortDate(value: string) { return value.slice(5, 10).replace("-", "."); }
/** { month: "9월", day: "17" } */
export function formatMonthDay(value: string) { const d = toDate(value); const parts = new Intl.DateTimeFormat("ko-KR", { ...SEOUL, month: "numeric", day: "numeric" }).formatToParts(d); return { month: `${parts.find((p) => p.type === "month")?.value ?? ""}월`, day: parts.find((p) => p.type === "day")?.value ?? "" }; }
