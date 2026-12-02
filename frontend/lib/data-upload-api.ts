/** 데이터 관리 화면의 등록·업로드 API. 파일 업로드는 미리보기(저장 안 함) → 같은 파일로 저장. */
import type { AutoAnalysis } from "@/lib/thanks-api";
import { apiGet, apiPost, apiPostForm } from "@/lib/api";

/** 참가자 명단·후속 연락 기록·발행 글 미리보기의 행 단위 안내. 저장 결과에도 같은 값이 들어 있음 (backend/app/upload_rows.py) */
export type RowChange = { field: string; before: string; after: string };
export type RowsPreview = {
  fileRows: number; newRows: number; changedRows: number; sameRows: number; skippedRows: number; saveRows: number;
  newSamples: { line: number; label: string }[]; changedSamples: { line: number; label: string; changes: RowChange[] }[];
  skipped: { line: number; label: string; reason: string }[];
};

type FilePreviewBase = { fileName: string; rowCount: number; errors: string[]; warnings: string[]; canSave: boolean };

export type EventInput = { eventName: string; eventDate: string; eventType?: string; appliedCount?: number; attendedCount?: number; note?: string };
export type EventCreateResult = { eventId: string; created: boolean; warnings: string[] };
export type EventsFilePreview = FilePreviewBase & { newEvents: number; updatedEvents: number; unchangedEvents: number; rows: { eventId: string; eventName: string; eventDate: string; change: "new" | "update" | "same" }[] };

const fileForm = (file: File) => { const form = new FormData(); form.append("file", file); return form; };

export function createEvent(body: EventInput) { return apiPost<EventCreateResult>("/events", body); }
export function previewEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload/preview", fileForm(file)); }
export function saveEventsFile(file: File) { return apiPostForm<EventsFilePreview>("/events/upload", fileForm(file)); }

/** 03 발행 글 · 04 후속 연락 기록 (같은 기록은 갱신, 없으면 추가) */
export type RecordsFilePreview = FilePreviewBase & { newRows: number; updatedRows: number; unchangedRows: number; rowsPreview?: RowsPreview };
export type InteractionsFilePreview = RecordsFilePreview & { linkedRows: number; unlinkedRows: number };

export function previewContentsFile(file: File) { return apiPostForm<RecordsFilePreview>("/contents/upload/preview", fileForm(file)); }
export function saveContentsFile(file: File) { return apiPostForm<RecordsFilePreview & { autoAnalysis: AutoAnalysis }>("/contents/upload", fileForm(file)); }
export function previewInteractionsFile(file: File) { return apiPostForm<InteractionsFilePreview>("/interactions/upload/preview", fileForm(file)); }
export function saveInteractionsFile(file: File) { return apiPostForm<InteractionsFilePreview>("/interactions/upload", fileForm(file)); }

/** 후속 연락 기록 한 건 (04 업로드와 같은 표·같은 규칙). email 은 그 행사 참가자 */
export type InteractionInput = { eventId: string; email: string; contactDate: string; method?: string; memo: string; result?: string };
export type InteractionCreateResult = { id: string; created: boolean; autoAnalysis: AutoAnalysis };
export function createInteraction(body: InteractionInput) { return apiPost<InteractionCreateResult>("/interactions", body); }

/** 발행 글 한 건 (03 업로드와 같은 표·같은 규칙). 콘텐츠 ID 는 서버가 정함 */
export type ContentInput = { publishedDate: string; channel?: string; title: string; topic?: string; audience?: string; url?: string };
export type ContentCreateResult = { contentId: string; autoAnalysis: AutoAnalysis };
export function createContent(body: ContentInput) { return apiPost<ContentCreateResult>("/contents", body); }

/** 등록 이력 (GET /data-uploads). 결과 글은 서버가 한글로 만든 것 */
export type UploadHistoryKind = "events" | "attendance" | "survey" | "interactions" | "contents";
export type UploadHistoryItem = { uploadId: string; kind: UploadHistoryKind; kindLabel: string; eventId: string | null; eventName: string | null; fileName: string | null; uploadedAt: string; result: string };
export function getUploadHistory(kinds: UploadHistoryKind[]) { return apiGet<UploadHistoryItem[]>(`/data-uploads?kinds=${kinds.join(",")}`); }
