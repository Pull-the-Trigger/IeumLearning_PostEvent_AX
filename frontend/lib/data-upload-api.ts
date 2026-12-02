/** 데이터 관리 화면의 등록·업로드 API. 파일 업로드는 미리보기(저장 안 함) → 같은 파일로 저장. */
import type { AutoAnalysis } from "@/lib/thanks-api";
import { apiGet, apiPost, apiPostForm } from "@/lib/api";

type FilePreviewBase = { fileName: string; rowCount: number; errors: string[]; warnings: string[]; canSave: boolean };

export type EventInput = { eventName: string; eventDate: string; eventType?: string; appliedCount?: number; attendedCount?: number; note?: string };
export type EventCreateResult = { eventId: string; created: boolean; warnings: string[] };
export type EventsFilePreview = FilePreviewBase & { newEvents: number; updatedEvents: number; unchangedEvents: number; rows: { eventId: string; eventName: string; eventDate: string; change: "new" | "update" | "same" }[] };

const fileForm = (file: File) => { const form = new FormData(); form.append("file", file); return form; };

export function createEvent(body: EventInput) { return apiPost<EventCreateResult>("/events", body); }
export function previewEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload/preview", fileForm(file)); }
export function saveEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload", fileForm(file)); }

/** 03 발행 글 · 04 후속 연락 기록 (같은 기록은 갱신, 없으면 추가) */
export type RecordsFilePreview = FilePreviewBase & { newRows: number; updatedRows: number; unchangedRows: number };
export type InteractionsFilePreview = RecordsFilePreview & { linkedRows: number; unlinkedRows: number };

export function previewContentsFile(file: File) { return apiPostForm<RecordsFilePreview>("/contents/upload/preview", fileForm(file)); }
export function saveContentsFile(file: File) { return apiPostForm<RecordsFilePreview & { autoAnalysis: AutoAnalysis }>("/contents/upload", fileForm(file)); }
export function previewInteractionsFile(file: File) { return apiPostForm<InteractionsFilePreview>("/interactions/upload/preview", fileForm(file)); }
export function saveInteractionsFile(file: File) { return apiPostForm<InteractionsFilePreview>("/interactions/upload", fileForm(file)); }

/** 등록 이력 (GET /data-uploads). 결과 글은 서버가 한글로 만든 것 */
export type UploadHistoryKind = "events" | "attendance" | "survey" | "interactions" | "contents";
export type UploadHistoryItem = { uploadId: string; kind: UploadHistoryKind; kindLabel: string; eventId: string | null; eventName: string | null; fileName: string | null; uploadedAt: string; result: string };
export function getUploadHistory(kinds: UploadHistoryKind[]) { return apiGet<UploadHistoryItem[]>(`/data-uploads?kinds=${kinds.join(",")}`); }
