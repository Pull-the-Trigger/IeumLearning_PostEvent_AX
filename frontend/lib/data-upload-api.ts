/** 데이터 관리 화면의 등록·업로드 API. 파일 업로드는 미리보기(저장 안 함) → 같은 파일로 저장. */
import { apiPost, apiPostForm } from "@/lib/api";

type FilePreviewBase = { fileName: string; rowCount: number; errors: string[]; warnings: string[]; canSave: boolean };

export type EventInput = { eventName: string; eventDate: string; eventType?: string; appliedCount?: number; attendedCount?: number; note?: string };
export type EventCreateResult = { eventId: string; created: boolean; warnings: string[] };
export type EventsFilePreview = FilePreviewBase & { newEvents: number; updatedEvents: number; unchangedEvents: number; rows: { eventId: string; eventName: string; eventDate: string; change: "new" | "update" | "same" }[] };

const fileForm = (file: File) => { const form = new FormData(); form.append("file", file); return form; };

export function createEvent(body: EventInput) { return apiPost<EventCreateResult>("/events", body); }
export function previewEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload/preview", fileForm(file)); }
export function saveEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload", fileForm(file)); }
