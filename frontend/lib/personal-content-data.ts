import { getNewsletterProfiles, publicationCatalog, type Publication } from "@/lib/newsletter-data";
import { initialThankYouEvents, isValidEmail, type CustomerProfile, type ThankYouEvent } from "@/lib/thank-you-mail-data";

export type RecommendationType = "R01" | "R02" | "R03" | "R04" | "R05" | "R06";
export type ContentMailStatus = "draft" | "review" | "scheduled" | "sent";
export type RoleClassification = "경영진" | "HR" | "교육" | "DX·AX" | "IT" | "개발" | "현업" | "기타(미확인)";
export type EvidenceSection = { label: string; value: string };
export type Recommendation = { id: string; publicationId: string; customer: CustomerProfile; type: RecommendationType; supportingEvidence: string[]; evidenceSource: string[]; evidenceSections: EvidenceSection[]; reason: string; roleClassification: RoleClassification; relatedEvent?: { name: string; eventDate: string }; excludedReason?: string; primary?: boolean; otherPublicationTitles?: string[] };
export type ContentMailDraft = { recommendationId: string; sender: string; subject: string; body: string; status: ContentMailStatus; reviewed: boolean; excluded?: boolean; scheduledAt?: string; sentAt?: string };

export const recommendationTypes: { code: RecommendationType; label: string; description: string }[] = [
  { code: "R01", label: "질문 연계형", description: "사전 질문·현장 질문" }, { code: "R02", label: "관심 주제형", description: "설문 관심 주제" }, { code: "R03", label: "도입 검토형", description: "설문 도입 검토 응답" }, { code: "R04", label: "교류 이력형", description: "문의·상담·자료 요청" }, { code: "R05", label: "직무 연계형", description: "직무 (여러 글 중 고를 때 참고)" }, { code: "R06", label: "행사 연계형", description: "신청 후 불참한 행사의 후기" },
];
/** 예전에 초안을 두던 브라우저 키. DB 로 옮길 때만 읽음 (lib/personal-content-api.ts) */
export const LEGACY_CONTENT_STORAGE_KEY = "ieum-learning-personal-content-v1";

function eventForCustomer(customer: CustomerProfile): ThankYouEvent | undefined { return initialThankYouEvents.find((event) => event.recipients.some((person) => person.id === customer.id)); }
export function getAllCustomers() { const people = [...initialThankYouEvents.flatMap((event) => event.recipients), ...getNewsletterProfiles()]; const seen = new Set<string>(); return people.filter((person) => { if (seen.has(person.id)) return false; seen.add(person.id); return true; }); }
export function classifyRole(title: string): RoleClassification { const value = title.trim().toLowerCase(); if (!value) return "기타(미확인)"; if (/대표|ceo|임원|전무|상무|부사장|사장/.test(value)) return "경영진"; if (/인사|hr/.test(value)) return "HR"; if (/교육|러닝|l&d/.test(value)) return "교육"; if (/dx|ax|디지털전환/.test(value)) return "DX·AX"; if (/it|정보기술|전산/.test(value)) return "IT"; if (/개발|developer|engineering/.test(value)) return "개발"; if (/생산|영업|재무|마케팅|기획|운영|기술/.test(value)) return "현업"; return "기타(미확인)"; }
function topicKeywords(publication: Publication) { return publication.topic.split(/[·\s]+/).filter((keyword) => keyword.length > 1).map((keyword) => keyword.toLowerCase()); }
function hasRelatedQuestion(customer: CustomerProfile, publication: Publication) { const question = customer.preQuestion?.toLowerCase() ?? ""; const keywords = topicKeywords(publication); return keywords.some((keyword) => question.includes(keyword)) || (question.includes("실무") && /교육|직무|현업/.test(publication.topic)); }
function hasRelatedSurvey(customer: CustomerProfile, publication: Publication) { const interest = customer.surveyAnswers?.q5?.toLowerCase() ?? ""; return Boolean(interest) && topicKeywords(publication).some((keyword) => interest.includes(keyword)); }
function hasRelatedInteraction(customer: CustomerProfile, publication: Publication) { const text = `${customer.interactionMemo ?? ""} ${(customer.requests ?? []).map((item) => item.text).join(" ")}`.toLowerCase(); return Boolean(text) && topicKeywords(publication).some((keyword) => text.includes(keyword)); }
function roleMatchesAudience(role: RoleClassification, publication: Publication) { const audience = publication.audience; if (role === "기타(미확인)") return false; if (audience.includes("HR")) return role === "HR"; if (audience.includes("교육")) return ["교육", "HR", "현업", "DX·AX"].includes(role); if (audience.includes("DX")) return ["DX·AX", "IT", "개발", "현업"].includes(role); if (audience.includes("개발")) return role === "개발"; if (audience.includes("현업")) return ["현업", "DX·AX"].includes(role); if (audience.includes("경영진")) return role === "경영진"; return false; }
function eventSections(event: ThankYouEvent | undefined, labels: [string, string][]) { const values = event ? [{ label: labels[0][0], value: event.name }, { label: labels[1][0], value: event.eventDate }] : [{ label: labels[0][0], value: "미연동" }, { label: labels[1][0], value: "확인 필요" }]; return values; }
function evidenceFor(customer: CustomerProfile, type: RecommendationType, publication: Publication, event?: ThankYouEvent) { if (type === "R01") return { sections: [...eventSections(event, [["관련 행사", ""], ["개최일", ""]]), { label: "사전 질문", value: customer.preQuestion ?? "확인 필요" }], sources: ["참가자 명단 · 사전 질문"], values: [customer.preQuestion ?? "확인 필요"] }; if (type === "R02") return { sections: [...eventSections(event, [["관련 행사", ""], ["개최일", ""]]), { label: "관심 주제", value: customer.surveyAnswers?.q5 ?? "확인 필요" }, { label: "설문 응답일", value: event?.eventDate ?? "확인 필요" }], sources: ["만족도 설문 · Q5"], values: [customer.surveyAnswers?.q5 ?? "확인 필요"] }; if (type === "R03") return { sections: [...eventSections(event, [["관련 행사", ""], ["개최일", ""]]), { label: "도입 검토 응답", value: customer.surveyAnswers?.q6 ?? "확인 필요" }, { label: "기록일", value: event?.eventDate ?? "확인 필요" }], sources: ["만족도 설문 · Q6"], values: [customer.surveyAnswers?.q6 ?? "확인 필요"] }; if (type === "R04") return { sections: [...eventSections(event, [["관련 행사", ""], ["개최일", ""]]), { label: "연락일", value: "확인 필요" }, { label: "연락 방법", value: "확인 필요" }, { label: "문의 및 요청", value: customer.interactionMemo || customer.requests?.[0]?.text || "확인 필요" }], sources: [customer.requests?.length ? "후속 연락 기록" : "고객 프로필 · 기존 연락"], values: [customer.interactionMemo || customer.requests?.[0]?.text || "확인 필요"] }; if (type === "R05") return { sections: [{ label: "실제 직함", value: customer.title || "미확인" }, { label: "확인된 직무 분류", value: classifyRole(customer.title) }, { label: "콘텐츠 대상 독자", value: publication.audience }], sources: ["참가자 프로필 · 실제 직함"], values: [customer.title || "미확인"] }; return { sections: [...eventSections(event, [["행사명", ""], ["개최일", ""]]), { label: "행사 유형", value: "확인 필요" }, { label: "행사 주제", value: "확인 가능한 정보 없음" }], sources: ["행사 참가 이력"], values: [event?.name ?? "행사 정보 미연동"] }; }
function selectType(customer: CustomerProfile, publication: Publication, event?: ThankYouEvent): RecommendationType | null { if (customer.preQuestion?.trim() && hasRelatedQuestion(customer, publication)) return "R01"; if (customer.surveyAnswers?.q5?.trim() && hasRelatedSurvey(customer, publication)) return "R02"; if (customer.surveyAnswers?.q6?.trim() && topicKeywords(publication).some((keyword) => customer.surveyAnswers?.q6?.toLowerCase().includes(keyword))) return "R03"; if ((customer.interactionMemo?.trim() || customer.requests?.length) && hasRelatedInteraction(customer, publication)) return "R04"; if (roleMatchesAudience(classifyRole(customer.title), publication)) return "R05"; if (customer.attended && event && publication.topic.includes("행사 후기")) return "R06"; return null; }
function reasonFor(type: RecommendationType, customer: CustomerProfile, publication: Publication, event?: ThankYouEvent) { if (type === "R01") return `${event?.name ?? "연동된 행사"}에서 남긴 질문의 실무 적용 맥락과 ${publication.topic} 주제가 연결되어 관련 콘텐츠로 소개했습니다.`; if (type === "R02") return `만족도 설문에서 직접 표현한 관심 주제와 ${publication.topic} 주제가 일치해 추가 자료로 소개했습니다.`; if (type === "R03") return `만족도 설문에서 확인된 도입 검토 응답과 ${publication.topic} 주제가 연결되어 검토 자료로 소개했습니다.`; if (type === "R04") return `이전에 남긴 문의·요청 내용과 ${publication.topic} 주제가 직접 연결되어 후속 자료로 소개했습니다.`; if (type === "R05") return `확인된 ${classifyRole(customer.title)} 직무와 ${publication.audience} 대상 콘텐츠가 관련되어 참고 자료로 소개했습니다.`; return `${event?.name ?? "참가 행사"}의 주제와 콘텐츠가 행사 후기 맥락에서 연결되어 소개했습니다.`; }
export function buildRecommendations(publication: Publication): Recommendation[] { return getAllCustomers().map((customer) => { const event = eventForCustomer(customer); const type = selectType(customer, publication, event); const role = classifyRole(customer.title); const selectedType = type ?? "R06"; const evidence = evidenceFor(customer, selectedType, publication, event); const excludedReason = customer.consent !== "Y" ? customer.consent === "N" ? "마케팅 수신 미동의" : "마케팅 수신 동의 여부 미확인" : !isValidEmail(customer.email) ? "유효한 이메일 없음" : !type ? "콘텐츠와 직접 관련된 추천 근거 부족" : undefined; return { id: `${publication.id}:${customer.id}`, publicationId: publication.id, customer, type: selectedType, supportingEvidence: evidence.values, evidenceSource: evidence.sources, evidenceSections: evidence.sections, reason: type ? reasonFor(type, customer, publication, event) : "현재 콘텐츠와 직접 연결되는 질문·설문·교류·직무 근거를 확인하지 못했습니다.", roleClassification: role, relatedEvent: event ? { name: event.name, eventDate: event.eventDate } : undefined, excludedReason }; }); }
export function getRecommendationType(code: RecommendationType) { return recommendationTypes.find((item) => item.code === code) ?? recommendationTypes[0]; }
/** 글별 메일 문장 (백엔드 backend/personal_content/content_notes.json). 장면·핵심이 있으면 그 문장으로 메일을 쓴다 */
export type ContentNote = { subject?: string; scene?: string; key_point?: string; closing?: string; status?: "draft" | "confirmed"; source?: string; source_type?: string; written_by?: string; basis?: string; flags?: string[] };
export type ContentPublication = Publication & { note?: ContentNote; external?: boolean };
export const SENDER = "이음러닝 마케팅본부장 한서윤";

/** 받침에 따라 을/를. 괄호·기호로 끝나면 그 앞의 한글로 판단 */
function eulReul(word: string) { const ch = [...word.replace(/[^가-힣a-zA-Z0-9]+$/u, "")].pop() ?? ""; const code = ch.charCodeAt(0); if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 ? "을" : "를"; return "을(를)"; }
export function hasStory(publication: ContentPublication) { return Boolean(publication.note?.scene && publication.note?.key_point); }

/** 메일 초안 (12/01 개편)
 *  - 제목: [이음러닝] + 글별 제목 문장(없으면 글 제목)
 *  - 장면·핵심이 있으면(B): 장면 → 근거와 글 소개 → 받는 사람마다 다른 한 줄(왜 보내는지)
 *  - 없으면(A): 왜 보내는지 한 줄만 담백하게
 *  - 이미 답한 사전 질문을 다시 꺼내지 않고, 불참 얘기는 하지 않는다. 따옴표는 쓰지 않는다
 *  - 쉬운 말, 링크는 하나, 외부 글은 출처를 밝힌다 */
function gwaWa(word: string) { const ch = [...word].pop() ?? ""; const code = ch.charCodeAt(0); if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 ? "과" : "와"; return "과(와)"; }
function whyLine(recommendation: Recommendation, publication: ContentPublication, story: boolean) {
  const event = recommendation.relatedEvent?.name?.replace(/\s*(·.*|\([^)]*\))$/u, "").trim();
  const topic = (recommendation.type === "R02" ? recommendation.supportingEvidence[0] || publication.topic : publication.topic).replace(/['"‘’“”]/gu, "");
  const also = story ? "도" : "";
  if (recommendation.type === "R01") return `${event ? `${event}${eulReul(event)} 신청하시며 ` : ""}남겨 주신 질문과${also} 이어지는 ${story ? "이야기라 먼저" : "글이 있어"} 보내 드립니다.`;
  if (recommendation.type === "R02") return `지난 설문에서 다음에 듣고 싶은 주제로 ${topic}${eulReul(topic)} 골라 주셔서 보내 드립니다.`;
  if (recommendation.type === "R03") return "지난 설문에서 AI 교육 도입을 검토하고 있다고 답해 주셔서, 도움이 될 만한 글을 보내 드립니다.";
  if (recommendation.type === "R04") return `지난번 나눠 주신 이야기와${also} 이어지는 내용이라 보내 드립니다.`;
  if (recommendation.type === "R06" && event) return `신청해 주셨던 ${event}${gwaWa(event)} 이어지는 내용이라 보내 드립니다.`;
  return "관심 가지실 만한 글이 있어 보내 드립니다.";
}
/** 서명 블록 (backend/thanks_mail/signature.txt, GET /personal-content 의 signature). 감사·맞춤 메일과 같은 맺음말을 쓰려고 둠 */
let contentSignature = "";
export function setContentSignature(signature: string) { contentSignature = signature.trim(); }
export function createContentDraft(recommendation: Recommendation, publication: ContentPublication): ContentMailDraft {
  const { customer } = recommendation;
  const who = `${customer.name || "고객"} ${customer.title ? `${customer.title}님` : "님"}`.replace(" 님", "님");
  const greeting = `${who}, 안녕하세요. 이음러닝 마케팅본부장 한서윤입니다.`;
  const note = publication.note;
  const story = hasStory(publication);
  const middle = story
    ? `${note!.scene}\n\n${`${note!.key_point} ${note!.closing || ""}`.trim()}\n\n${whyLine(recommendation, publication, true)}`
    : whyLine(recommendation, publication, false);
  const linkTitle = publication.external && note?.source ? `${publication.title} (${note.source})` : publication.title;
  return { recommendationId: recommendation.id, sender: SENDER, subject: `[이음러닝] ${note?.subject || publication.title}`, body: `${greeting}\n\n${middle}\n\n${linkTitle}\n${publication.link}\n\n감사합니다.\n\n이음러닝 한서윤 드림${contentSignature ? `\n\n${contentSignature}` : ""}`, status: "draft", reviewed: false, excluded: false };
}
export { publicationCatalog };
