import { apiDelete, apiGet, apiPost, apiPut } from "@/lib/api";
import type { NewsletterRecord, NewsletterStatus } from "@/lib/newsletter-data";

export type NewsletterAudienceOption = { value: string; label: string; fullLabel: string; totalCustomerCount: number; eligibleCustomerCount: number };
export type NewsletterAudienceOptions = { roles: NewsletterAudienceOption[]; industries: NewsletterAudienceOption[]; interests: NewsletterAudienceOption[]; companySizes: NewsletterAudienceOption[]; companySizeStatus: "unavailable" | "available"; source: string };
export type NewsletterAudienceProfile = { id: string; name: string; company: string; title: string; email: string; consent: "Y" | "N"; role: string; industry: string; interests: string[] };
export type NewsletterAudiencePreview = { status: "ready" | "no_match" | "error"; count: number; profiles: NewsletterAudienceProfile[]; conditions: { roles: string[]; industries: string[]; interests: string[] }; source: string };
export type NewsletterKeyword = { id: string; name: string; occurrenceCount: number; updatedAt: string };
export type NewsletterKeywordPool = { status: "ready" | "empty"; keywords: NewsletterKeyword[]; candidateCount: number; generatedAt: string | null; source: string };
export type NewsletterTitleEvidence = { id: string; type: "publication" | "event"; reason: string };
export type NewsletterTitlePlan = { title: string; selectedKeywords: string[]; usedKeywords: string[]; editorialAngle: string; interestTypes: string[]; evidence: Pick<NewsletterTitleEvidence, "id" | "type">[] };
export type NewsletterTitleGeneration = { status: "ready" | "insufficient_content"; title: string | null; reason?: string; usedKeywords: string[]; editorialAngle: string; interestTypes: string[]; evidence: NewsletterTitleEvidence[]; model: string; contentCount: number; eventCount: number; attemptCount: number; usage: { inputTokens: number; outputTokens: number } };
export type NewsletterMetadataEvidence = { field: "title" | "topic" | "audience" | "channel" | "date" | "type"; value: string };
export type NewsletterTitleElementEvidence = NewsletterMetadataEvidence & { element: string; contentId: string };
export type NewsletterContentTitleAnalysis = { coreQuestion: string; requiredElements: string[]; supported: boolean; elementEvidence: NewsletterTitleElementEvidence[]; missingElements: string[]; unsupportedReason: string };
export type NewsletterContentCandidate = { id: string; type: "publication" | "event"; title: string; channel: string; topic: string; audience: string; date: string; url: string; relevanceType: "direct" | "supplementary"; reason: string; usageAngle: string; metadataEvidence?: NewsletterMetadataEvidence[]; supportsElements?: string[] };
export type NewsletterContentRecommendation = { id: "A" | "B"; name: string; ids: string[]; reason: string; itemReasons: Record<string, string>; supportedElements?: string[]; isRepeated?: boolean };
export type NewsletterContentResult = { status: "ready" | "insufficient_candidates" | "no_valid_combination"; title: string; keywords: string[]; asOfDate: string; sourceFingerprint: string; titleAnalysis?: NewsletterContentTitleAnalysis; candidates: NewsletterContentCandidate[]; recommendations: NewsletterContentRecommendation[]; upcomingEventStatus: "available" | "none"; model: string; usage: { relevance: { inputTokens: number; outputTokens: number }; combination: { inputTokens: number; outputTokens: number } }; elapsedSeconds?: { relevance: number; combination: number; total: number }; calls: { relevance: number; combination: number }; structuralCombinationCount?: number; diversityStatus?: "initial" | "new" | "repeated_only" | "not_applicable" };
export type NewsletterContentVersion = { asOfDate: string; sourceFingerprint: string };
export type NewsletterCombinationResult = { status: "ready" | "insufficient_candidates" | "no_valid_combination"; recommendations: NewsletterContentRecommendation[]; model: string; usage: { inputTokens: number; outputTokens: number }; elapsedSeconds?: number; llmCalled: boolean; structuralCombinationCount?: number; diversityStatus?: "initial" | "new" | "repeated_only" | "not_applicable" };
export type NewsletterCopyResult = {
  status: "ready";
  title: string;
  issue: string;
  sourceFingerprint: string;
  contentIds: string[];
  editorialMessage: string;
  readerQuestion: string;
  storyFlow: string;
  contentRoles: Array<{ id: string; role: string }>;
  intro: string;
  closing: string;
  contents: Array<{ id: string; type: "publication" | "event"; title: string; topic: string; audience: string; date: string; url: string; copy: string }>;
  model: string;
  usage: { inputTokens: number; outputTokens: number };
  elapsedSeconds: number;
  calls: 1;
};

export function getNewsletterAudienceOptions() { return apiGet<NewsletterAudienceOptions>("/newsletter/audience/options"); }
export function previewNewsletterAudience(payload: { roles: string[]; industries: string[]; interests: string[]; search?: string }) { return apiPost<NewsletterAudiencePreview>("/newsletter/audience/preview", payload); }
export function getNewsletterKeywords() { return apiGet<NewsletterKeywordPool>("/newsletter/keywords"); }
export function generateNewsletterTitle(keywords: string[], options?: { signal?: AbortSignal; previousTitle?: string; regenerate?: boolean; previousPlans?: NewsletterTitlePlan[] }) { return apiPost<NewsletterTitleGeneration>("/newsletter/title/generate", { keywords, previousTitle: options?.previousTitle ?? "", regenerate: options?.regenerate ?? false, previousPlans: options?.previousPlans ?? [] }, { signal: options?.signal }); }
export function getNewsletterContentVersion(signal?: AbortSignal) { return apiGet<NewsletterContentVersion>("/newsletter/content/version", { signal }); }
export function generateNewsletterContentRecommendations(payload: { title: string; keywords: string[]; titlePlan?: { validForTitle: boolean; usedKeywords: string[]; editorialAngle: string; evidence: Array<{ id: string; type: string; reason?: string }> } }, signal?: AbortSignal) { return apiPost<NewsletterContentResult>("/newsletter/content/recommend", payload, { signal }); }
export function rerunNewsletterContentRecommendations(payload: { title: string; keywords: string[]; titleAnalysis?: NewsletterContentTitleAnalysis; candidates: NewsletterContentCandidate[]; previousRecommendations: NewsletterContentRecommendation[] }, signal?: AbortSignal) { return apiPost<NewsletterCombinationResult>("/newsletter/content/recommendations", payload, { signal }); }
export function generateNewsletterCopy(payload: {
  title: string;
  issue: string;
  keywords: string[];
  usedKeywords: string[];
  editorialAngle: string;
  selectedContents: Array<{ id: string; type: "publication" | "event"; relevanceReason: string; usageAngle: string }>;
  regenerate: boolean;
  previousDraft?: { editorialMessage: string; readerQuestion: string; storyFlow: string; contentRoles: Array<{ id: string; role: string }> };
}, signal?: AbortSignal) { return apiPost<NewsletterCopyResult>("/newsletter/copy/generate", payload, { signal }); }

// ---- 뉴스레터 저장 (backend/app/newsletters.py) ----
export type NewsletterSummary = { id: string; title: string; issue: string; status: NewsletterStatus; historical: boolean; recipientCount: number | null; scheduledAt: string | null; sentAt: string | null; createdAt: string | null; updatedAt: string | null; audienceConditional: boolean; contentCount: number; empty: boolean };
const recordPath = (id: string) => `/newsletters/${encodeURIComponent(id)}`;
export function listNewsletters() { return apiGet<{ items: NewsletterSummary[] }>("/newsletters"); }
export function getNewsletter(id: string) { return apiGet<NewsletterRecord>(recordPath(id)); }
/** record 가 없으면 서버가 빈 초안을 만듦. record 는 브라우저에 남은 초안을 옮길 때만 */
export function createNewsletter(record?: NewsletterRecord) { return apiPost<NewsletterRecord>("/newsletters", record ? { record } : {}); }
export function saveNewsletter(record: NewsletterRecord, options?: { keepalive?: boolean }) {
  // keepalive 요청은 본문 64KB 까지만 보낼 수 있어서, 더 크면 보통 요청으로 보냄
  const keepalive = Boolean(options?.keepalive) && new Blob([JSON.stringify(record)]).size < 60000;
  return apiPut<NewsletterRecord>(recordPath(record.id), record, { keepalive });
}
export function deleteNewsletter(id: string) { return apiDelete<{ id: string }>(recordPath(id)); }
