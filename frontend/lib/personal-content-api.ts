import { apiGet, apiPut } from "@/lib/api";
import { LEGACY_CONTENT_STORAGE_KEY, type ContentMailDraft, type ContentPublication, type Recommendation } from "@/lib/personal-content-data";

export const CONTENT_SAVE_FAILED = "저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.";

export function getPersonalContent(signal?: AbortSignal) { return apiGet<{ publications: ContentPublication[]; recommendations: Record<string, Recommendation[]>; signature?: string }>("/personal-content", { signal }); }

// ---- 메일 초안 저장 (backend/app/personal_content_drafts.py) ----
export function listContentDrafts(signal?: AbortSignal) { return apiGet<{ items: ContentMailDraft[] }>("/personal-content/drafts", { signal }); }
export function saveContentDraft(draft: ContentMailDraft) { return apiPut<ContentMailDraft>(`/personal-content/drafts/${encodeURIComponent(draft.recommendationId)}`, draft); }
/** 여러 건을 한 번에 (일괄 생성). 하나라도 실패하면 전부 저장되지 않음 */
export function saveContentDrafts(drafts: ContentMailDraft[]) { return apiPut<{ items: ContentMailDraft[] }>("/personal-content/drafts", { drafts }); }

/** 예전에 브라우저에 저장한 초안을 DB 로 옮김 (DB 에 없는 것만). 성공하면 키를 지우고, 실패하면 남기고 오류를 던짐 */
export async function migrateLegacyContentDrafts() {
  let drafts: ContentMailDraft[];
  try {
    const saved = window.localStorage.getItem(LEGACY_CONTENT_STORAGE_KEY);
    if (!saved) return;
    drafts = Object.entries(JSON.parse(saved) as Record<string, Partial<ContentMailDraft>>)
      .filter(([id]) => id.includes(":"))
      .map(([id, item]) => ({ ...item, recommendationId: id, sender: item.sender ?? "", subject: item.subject ?? "", body: item.body ?? "", status: item.status ?? "draft", reviewed: Boolean(item.reviewed), excluded: Boolean(item.excluded) }));
  } catch {
    return;  // 읽을 수 없는 값은 그대로 둠
  }
  if (drafts.length) await apiPut("/personal-content/drafts?legacy=true", { drafts });
  window.localStorage.removeItem(LEGACY_CONTENT_STORAGE_KEY);
}
