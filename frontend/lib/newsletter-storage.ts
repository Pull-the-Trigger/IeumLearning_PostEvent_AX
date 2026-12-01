import { ApiError } from "@/lib/api";
import { createNewsletter, deleteNewsletter, saveNewsletter } from "@/lib/newsletter-api";
import { isEmptyDraft, legacyNewsletterStorageKey, normalizeNewsletterRecord, type NewsletterRecord } from "@/lib/newsletter-data";

const SAVE_DELAY_MS = 700;

export type NewsletterSaver = ReturnType<typeof createNewsletterSaver>;

/** 뉴스레터 한 건의 자동 저장. 입력은 모아서 보내고, 한 번에 요청 하나만 보냄. 발송 완료로 저장한 뒤에는 보내지 않음 */
export function createNewsletterSaver(initial: NewsletterRecord, handlers: { onSaved: (record: NewsletterRecord) => void; onError: () => void }) {
  let record = initial;
  let savedStatus = initial.status;
  let dirty = false;
  let removed = false;
  let timer: number | undefined;
  let inflight: Promise<void> | null = null;

  const flush = (): Promise<void> => {
    window.clearTimeout(timer);
    if (inflight) return inflight.then(flush);
    if (!dirty || removed || savedStatus === "sent") return Promise.resolve();
    dirty = false;
    inflight = saveNewsletter(record)
      .then((saved) => {
        savedStatus = saved.status;
        // 발송·검토 요청 시각은 서버가 정함
        record = { ...record, updatedAt: saved.updatedAt, sentAt: saved.sentAt, reviewRequestedAt: saved.reviewRequestedAt };
        handlers.onSaved(record);
      }, () => {
        dirty = true;  // 입력은 그대로 두고 다음 변경·닫기 때 다시 보냄
        handlers.onError();
      })
      .finally(() => { inflight = null; });
    return inflight;
  };

  return {
    record: () => record,
    unsaved: () => dirty && !removed && savedStatus !== "sent",
    change(next: NewsletterRecord, immediate: boolean) {
      if (removed) return;
      record = next;
      dirty = true;
      window.clearTimeout(timer);
      if (immediate) void flush();
      else timer = window.setTimeout(() => void flush(), SAVE_DELAY_MS);
    },
    flush,
    /** 화면을 떠날 때: 응답을 기다리지 않고 마지막 내용을 보냄 */
    leave() {
      if (removed || savedStatus === "sent" || (!dirty && !inflight)) return;
      window.clearTimeout(timer);
      void saveNewsletter(record, { keepalive: true }).catch(() => {});
    },
    async remove() {
      removed = true;
      window.clearTimeout(timer);
      await inflight;
      try {
        await deleteNewsletter(record.id);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return;
        removed = false;
        throw error;
      }
    },
  };
}

/** 예전에 브라우저에 저장한 초안(지난 호·빈 초안 제외)을 DB 로 옮김. 모두 옮기면 키를 지우고, 남으면 남기고 오류를 던짐 */
export async function migrateLegacyDrafts() {
  let drafts: NewsletterRecord[];
  try {
    const saved = window.localStorage.getItem(legacyNewsletterStorageKey);
    if (!saved) return;
    drafts = (JSON.parse(saved) as NewsletterRecord[]).map(normalizeNewsletterRecord).filter((item) => !item.historical && !isEmptyDraft(item));
  } catch {
    return;  // 읽을 수 없는 값은 그대로 둠
  }
  const failed: NewsletterRecord[] = [];
  for (const draft of drafts.reverse()) {  // 오래된 것부터 만들어야 목록 순서가 같음
    try {
      await createNewsletter(draft);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 409)) failed.unshift(draft);  // 409 = 이미 DB 에 있음
    }
  }
  if (failed.length) {
    window.localStorage.setItem(legacyNewsletterStorageKey, JSON.stringify(failed));
    throw new Error("브라우저에 남은 초안을 옮기지 못했습니다.");
  }
  window.localStorage.removeItem(legacyNewsletterStorageKey);
}
