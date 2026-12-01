"use client";
import React from "react";
import { CalendarCheck, Check, ChevronLeft, ChevronRight, ClipboardCheck, Clock3, Eye, FileText, GripVertical, Mail, Plus, RefreshCw, Send, Sparkles, Trash2, X } from "lucide-react";
import { Confirm, ContentModal, DateField, LinkModal, TimeFields } from "@/components/newsletter-page";
import { NewsletterCopyEditor } from "@/components/newsletter-copy-editor";
import { newsletterShortDate, newsletterStatusLabels, newsletterStatusTones, publicationCatalog, type NewsletterApprovalMode, type NewsletterContentCandidateState, type NewsletterContentRecommendationState, type NewsletterCopyBlock, type NewsletterRecord, type Publication } from "@/lib/newsletter-data";
import { generateNewsletterContentRecommendations, generateNewsletterCopy, generateNewsletterTitle, getNewsletterAudienceOptions, getNewsletterContentVersion, getNewsletterKeywords, previewNewsletterAudience, rerunNewsletterContentRecommendations, type NewsletterAudienceOptions, type NewsletterAudienceProfile, type NewsletterTitlePlan } from "@/lib/newsletter-api";
import { NewsletterAudienceStep } from "@/components/newsletter-audience-step";
import { AiMark } from "@/components/ai-mark";
import { Toast } from "@/components/toast";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import { useModalClose } from "@/lib/use-modal-close";
import { getHealth } from "@/lib/thanks-api";
import type { CustomerProfile } from "@/lib/thank-you-mail-data";
type WizardProps = {
  record: NewsletterRecord;
  onChange: (patch: Partial<NewsletterRecord>) => void;
  onBack: () => void;
};

type ModalKind = "content" | "link" | "preview" | "send" | "schedule" | "review" | null;

const steps = ["기본 정보", "콘텐츠 선정", "원고 작성", "수신 대상", "메일 검토", "발송 승인"] as const;
/** 기본 호수는 기준일(백엔드 today())의 달. 기준일을 아직 모르면 비움 */
function issueLabel(today: string | null) {
  return today ? `${today.slice(0, 4)}년 ${Number(today.slice(5, 7))}월호` : "";
}
/** 서버 now() 와 같은 규칙: 날짜는 기준일, 시·분은 지금(Asia/Seoul) */
function nowOn(today: string) {
  return `${today} ${new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date())}`;
}

type AudienceResult = { status: "ready" | "loading" | "error" | "no_match" | "unavailable"; profiles: Array<CustomerProfile | NewsletterAudienceProfile>; count: number | null };
type KeywordPoolStatus = "loading" | "ready" | "empty" | "error";

function chooseKeywordSuggestions(pool: string[], selected: string[], previous: string[] = []) {
  const available = pool.filter((item) => !selected.includes(item));
  const fresh = available.filter((item) => !previous.includes(item));
  const source = fresh.length >= 5 ? fresh : available;
  const shuffled = [...source].sort(() => Math.random() - 0.5);
  const next = shuffled.slice(0, 5);
  if (next.length > 1 && previous.length === next.length && next.every((item) => previous.includes(item))) {
    const replacement = available.find((item) => !next.includes(item));
    if (replacement) next[next.length - 1] = replacement;
  }
  return next;
}

function draftIntro(item: Publication) {
  return item.topic
    ? `${item.topic} 주제를 다루는 콘텐츠입니다. 자세한 내용은 원문에서 확인할 수 있습니다.`
    : "콘텐츠 본문을 확인할 수 없어 원문에서 확인해 주세요.";
}

type RecommendationOption = NewsletterContentRecommendationState;

function sameIds(left: string[], right: string[]) {
  return left.length === right.length && left.every((id, index) => id === right[index]);
}

function candidateAsPublication(item: NewsletterContentCandidateState): Publication {
  return { id: item.id, publishedAt: item.date, channel: item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠"), title: item.title, topic: item.topic, audience: item.audience, link: item.url, contentType: item.type };
}

/** 레코드에 고른 콘텐츠(발행 글 + 예정 행사)를 화면용 목록으로 */
export function resolveContents(record: NewsletterRecord): Publication[] {
  const candidates = new Map((record.contentRecommendation?.candidates ?? []).map((item) => [item.id, item]));
  return [...record.publicationIds, ...(record.upcomingEventIds ?? [])].map((id) => {
    const candidate = candidates.get(id);
    return candidate ? candidateAsPublication(candidate) : publicationCatalog.find((item) => item.id === id);
  }).filter(Boolean) as Publication[];
}

export function NewsletterWizard({ record, onChange, onBack }: WizardProps) {
  const [step, setStepState] = React.useState(record.status === "review" ? 6 : Math.min(6, Math.max(1, record.wizardStep ?? 1)));  // 검토 대기는 발송 승인으로 바로
  const [modal, setModal] = React.useState<ModalKind>(null);
  const [keywordPool, setKeywordPool] = React.useState<string[]>([]);
  const [keywordPoolStatus, setKeywordPoolStatus] = React.useState<KeywordPoolStatus>("loading");
  const [keywordRetry, setKeywordRetry] = React.useState(0);
  const [suggestions, setSuggestions] = React.useState<string[]>([]);
  const [notice, setNotice] = React.useState("");
  const [today, setToday] = React.useState<string | null>(null);  // 기준일. null 불러오는 중, "" 실패
  React.useEffect(() => { getHealth().then((health) => setToday(health.today)).catch(() => setToday("")); }, []);
  const [recommendations, setRecommendations] = React.useState<RecommendationOption[]>(record.contentRecommendation?.recommendations ?? []);
  const [contentRecommendationStatus, setContentRecommendationStatus] = React.useState<"idle" | "loading" | "refreshing">("idle");
  const contentRecommendationRef = React.useRef<AbortController | null>(null);
  const [recommending, setRecommending] = React.useState(false);  // 실제 추천 요청 중 (저장된 결과 확인 중은 제외)
  const [recommendFailed, setRecommendFailed] = React.useState<"load" | "refresh" | null>(null);
  const [recommendRetry, setRecommendRetry] = React.useState(0);
  const [titleGenerationStatus, setTitleGenerationStatus] = React.useState<"idle" | "loading">("idle");
  const titleGenerationRef = React.useRef<{ id: number; controller: AbortController } | null>(null);
  const [copyGenerationStatus, setCopyGenerationStatus] = React.useState<"idle" | "loading">("idle");
  const copyGenerationRef = React.useRef<{ id: number; controller: AbortController } | null>(null);
  const copyAttemptedSignatureRef = React.useRef("");
  const [copyFailedSignature, setCopyFailedSignature] = React.useState("");
  const copyContextRef = React.useRef("");
  const cardRef = React.useRef<HTMLDivElement>(null);

  const keywords = record.keywords ?? [];
  const contentCandidates = record.contentRecommendation?.candidates ?? [];
  const candidateById = new Map(contentCandidates.map((item) => [item.id, item]));
  const selectedContentIds = [...record.publicationIds, ...(record.upcomingEventIds ?? [])];
  const selectedContents = resolveContents(record);
  const contentCount = selectedContents.length;
  const issue = record.issue || issueLabel(today);
  const copySignature = JSON.stringify([record.title, selectedContentIds]);
  const copyBlocksMatch = sameIds(record.copyBlocks?.map((block) => block.publicationId) ?? [], selectedContentIds)
    && Boolean(record.copyBlocks?.every((block) => block.title.trim() && block.intro.trim()));
  const copyGenerationMatches = !record.copyGeneration
    || (record.copyGeneration.title === record.title && sameIds(record.copyGeneration.contentIds, selectedContentIds));
  const copyReusable = !record.copyReviewRequired && copyGenerationMatches && copyBlocksMatch
    && Boolean(record.intro.trim() && record.closing?.trim() && record.body.trim());
  const [audience, setAudience] = React.useState<AudienceResult>({ status: "loading", profiles: [], count: null });
  const [audienceOptions, setAudienceOptions] = React.useState<NewsletterAudienceOptions | null>(null);
  const [audienceRetry, setAudienceRetry] = React.useState(0);
  const recipients = audience.count;
  const confirmedKeywords = record.confirmedKeywords ?? (record.keywordsConfirmed ? keywords : (!record.titleReviewRequired && keywords.length ? keywords : []));
  const keywordsChanged = confirmedKeywords.length > 0 && !sameIds(keywords, confirmedKeywords);
  const keywordsConfirmed = keywords.length > 0 && !keywordsChanged && (record.keywordsConfirmed !== false || confirmedKeywords.length > 0);
  const patch = (next: Partial<NewsletterRecord>) => onChange(next);

  React.useEffect(() => {
    if (copyContextRef.current && copyContextRef.current !== copySignature) {
      copyGenerationRef.current?.controller.abort();
    }
    copyContextRef.current = copySignature;
  }, [copySignature]);

  React.useEffect(() => {
    let cancelled = false;  // 처음 상태가 "loading", 다시 시도는 recommend() 에서 "loading" 으로 바꾼 뒤 keywordRetry 를 올림
    getNewsletterKeywords().then((result) => {
      if (cancelled) return;
      const pool = result.keywords.map((item) => item.name);
      setKeywordPool(pool);
      setSuggestions((current) => chooseKeywordSuggestions(pool, keywords, current));
      setKeywordPoolStatus(result.status === "ready" ? "ready" : "empty");
    }).catch(() => {
      if (!cancelled) setKeywordPoolStatus("error");
    });
    return () => { cancelled = true; };
  // The candidate pool is fetched on mount and explicit retry only.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [keywordRetry]);

  React.useEffect(() => {
    if (step !== 2 || !record.title.trim()) return;
    const controller = new AbortController();
    contentRecommendationRef.current?.abort();
    contentRecommendationRef.current = controller;
    const load = async () => {
      setContentRecommendationStatus("loading");
      setRecommendFailed(null);
      setRecommending(false);
      try {
        const version = await getNewsletterContentVersion(controller.signal);
        const stored = record.contentRecommendation;
        const reusable = stored && stored.title === record.title && sameIds(stored.keywords, keywords) && stored.asOfDate === version.asOfDate && stored.sourceFingerprint === version.sourceFingerprint;
        if (reusable) {
          setRecommendations(stored.recommendations);
          return;
        }
        setRecommending(true);
        const result = await generateNewsletterContentRecommendations({
          title: record.title,
          keywords,
          titlePlan: record.titleGeneration ? {
            validForTitle: record.titleGeneration.validForTitle,
            usedKeywords: record.titleGeneration.usedKeywords,
            editorialAngle: record.titleGeneration.editorialAngle,
            evidence: record.titleGeneration.evidence,
          } : undefined,
        }, controller.signal);
        if (controller.signal.aborted) return;
        const nextState = { status: result.status, title: result.title, keywords: result.keywords, asOfDate: result.asOfDate, sourceFingerprint: result.sourceFingerprint, titleAnalysis: result.titleAnalysis, candidates: result.candidates, recommendations: result.recommendations, upcomingEventStatus: result.upcomingEventStatus, model: result.model, structuralCombinationCount: result.structuralCombinationCount, diversityStatus: result.diversityStatus };
        const validIds = new Set(result.candidates.map((item) => item.id));
        const keptPublications = record.publicationIds.map((id) => {
          const legacy = /^publication-(\d+)$/.exec(id);
          return legacy ? `C${legacy[1].padStart(3, "0")}` : id;
        }).filter((id) => validIds.has(id));
        const keptEvents = (record.upcomingEventIds ?? []).filter((id) => validIds.has(id));
        setRecommendations(result.recommendations);
        patch({ contentRecommendation: nextState, publicationIds: keptPublications, upcomingEventIds: keptEvents, contentConfirmed: false });
      } catch {
        if (!controller.signal.aborted) setRecommendFailed("load");
      } finally {
        if (!controller.signal.aborted) { setContentRecommendationStatus("idle"); setRecommending(false); }
      }
    };
    void load();
    return () => controller.abort();
  // Recommendation validity is intentionally keyed to confirmed title, keywords, date, and source fingerprint.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, record.title, keywords.join("|"), recommendRetry]);

  React.useEffect(() => {
    if (step !== 4 && step !== 6) return;
    let cancelled = false;
    Promise.all([
      getNewsletterAudienceOptions(),
      previewNewsletterAudience({ roles: record.audience.roles, industries: record.audience.industries, interests: record.audience.interests }),
    ]).then(([options, preview]) => {
      if (cancelled) return;
      setAudienceOptions(options);
      setAudience({ status: preview.status, profiles: preview.profiles, count: preview.count });
    }).catch(() => {
      if (!cancelled) setAudience({ status: "error", profiles: [], count: null });
    });
    return () => { cancelled = true; };
  // The serialized keys intentionally trigger a new preview only when selected values change.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, record.audience.roles.join("|"), record.audience.industries.join("|"), record.audience.interests.join("|"), audienceRetry]);

  const setStep = (next: number) => {
    const bounded = Math.min(6, Math.max(1, next));
    if (bounded === 5 && !record.subject.trim()) patch({ subject: `[이음러닝 ${issue.replace(/호$/, "")}] ${record.title}` });
    setStepState(bounded);
    patch({ wizardStep: bounded });
  };
  React.useEffect(() => {
    cardRef.current?.scrollTo({ top: 0 });
  }, [step]);
  const addKeyword = (value: string) => {
    const normalized = value.trim();
    if (!normalized || keywords.includes(normalized) || keywords.length >= 5) return;
    const nextKeywords = [...keywords, normalized];
    patch({ keywords: nextKeywords, keywordsConfirmed: sameIds(nextKeywords, confirmedKeywords), titleConfirmed: false, titleReviewRequired: true, titleGeneration: record.titleGeneration ? { ...record.titleGeneration, validForTitle: false } : undefined, contentRecommendation: undefined, copyReviewRequired: true, copyConfirmed: false });
  };
  const removeKeyword = (value: string) => { const nextKeywords = keywords.filter((item) => item !== value); patch({ keywords: nextKeywords, keywordsConfirmed: sameIds(nextKeywords, confirmedKeywords), titleConfirmed: false, titleReviewRequired: true, titleGeneration: record.titleGeneration ? { ...record.titleGeneration, validForTitle: false } : undefined, contentRecommendation: undefined, copyReviewRequired: true, copyConfirmed: false }); };
  const requestGeneratedTitle = async (regenerate = false) => {
    const previous = titleGenerationRef.current;
    previous?.controller.abort();
    const controller = new AbortController();
    const id = (previous?.id ?? 0) + 1;
    titleGenerationRef.current = { id, controller };
    setTitleGenerationStatus("loading");
    try {
      const currentGeneration = record.titleGeneration;
      const historyMatchesKeywords = currentGeneration
        && sameIds(currentGeneration.selectedKeywords ?? confirmedKeywords, keywords);
      const currentPlan: NewsletterTitlePlan | null = regenerate && historyMatchesKeywords ? {
        title: currentGeneration.generatedTitle,
        selectedKeywords: currentGeneration.selectedKeywords ?? [...keywords],
        usedKeywords: currentGeneration.usedKeywords,
        editorialAngle: currentGeneration.editorialAngle,
        interestTypes: currentGeneration.interestTypes,
        evidence: currentGeneration.evidence.map(({ id, type }) => ({ id, type })),
      } : null;
      const previousPlans = regenerate && historyMatchesKeywords
        ? [...(currentGeneration.planningHistory ?? []), ...(currentPlan ? [currentPlan] : [])].slice(-6)
        : [];
      const result = await generateNewsletterTitle(keywords, {
        signal: controller.signal,
        previousTitle: currentPlan?.title ?? "",
        regenerate,
        previousPlans,
      });
      if (titleGenerationRef.current?.id !== id) return;
      if (result.status === "insufficient_content" || !result.title) {
        setNotice(result.reason || "관련 콘텐츠가 부족하여 제목을 생성하지 못했습니다. 기존 제목을 유지합니다.");
      } else {
        patch({
          title: result.title,
          titleConfirmed: false,
          titleReviewRequired: true,
          issue: record.issue || issue,
          titleGeneration: {
            generatedTitle: result.title,
            selectedKeywords: [...keywords],
            usedKeywords: result.usedKeywords,
            editorialAngle: result.editorialAngle,
            interestTypes: result.interestTypes,
            evidence: result.evidence,
            validForTitle: true,
            planningHistory: regenerate ? previousPlans : [],
          },
          contentRecommendation: undefined,
          copyReviewRequired: true,
          copyConfirmed: false,
        });
      }
    } catch {
      if (controller.signal.aborted || titleGenerationRef.current?.id !== id) return;
      setNotice("제목을 자동 생성하지 못했습니다. 기존 제목을 유지합니다. 잠시 후 다시 시도해 주세요.");
    } finally {
      if (titleGenerationRef.current?.id === id) {
        titleGenerationRef.current = null;
        setTitleGenerationStatus("idle");
      }
    }
  };
  const confirmKeywords = async () => {
    if (!keywords.length) return setNotice("핵심 키워드를 1개 이상 선택해 주세요.");
    patch({ confirmedKeywords: [...keywords], keywordsConfirmed: true, titleConfirmed: false, titleReviewRequired: false, issue: record.issue || issue });
    await requestGeneratedTitle(false);
  };
  const regenerateTitle = () => {
    if (keywords.length) void requestGeneratedTitle(true);
  };
  const confirmTitle = () => {
    if (!keywordsConfirmed) return setNotice("최종 핵심 키워드를 먼저 확정해 주세요.");
    if (!record.title.trim()) return setNotice("뉴스레터 제목을 입력해 주세요.");
    patch({ confirmedTitle: record.title, titleConfirmed: true, titleReviewRequired: false, titleGeneration: record.titleGeneration ? { ...record.titleGeneration, validForTitle: record.titleGeneration.generatedTitle === record.title } : undefined });
  };
  const recommend = () => {
    if (keywordPoolStatus === "error" || keywordPoolStatus === "loading") {
      setKeywordPoolStatus("loading");
      setKeywordRetry((value) => value + 1);
      return;
    }
    setSuggestions(chooseKeywordSuggestions(keywordPool, keywords, suggestions));
  };
  const patchSelectedContent = (ids: string[]) => {
    const publicationIds = ids.filter((id) => candidateById.get(id)?.type !== "event");
    const upcomingEventIds = ids.filter((id) => candidateById.get(id)?.type === "event");
    patch({ publicationIds, upcomingEventIds, contentConfirmed: false, copyReviewRequired: true, copyConfirmed: false });
  };
  const activeRecommendationId = recommendations.find((option) => sameIds(option.ids, selectedContentIds))?.id ?? null;
  const refreshRecommendations = async () => {
    if (!record.contentRecommendation || contentRecommendationStatus !== "idle") return;
    const controller = new AbortController();
    contentRecommendationRef.current?.abort();
    contentRecommendationRef.current = controller;
    setContentRecommendationStatus("refreshing");
    setRecommendFailed(null);
    setRecommending(true);
    try {
      const result = await rerunNewsletterContentRecommendations({ title: record.title, keywords, titleAnalysis: record.contentRecommendation.titleAnalysis, candidates: record.contentRecommendation.candidates, previousRecommendations: recommendations }, controller.signal);
      if (controller.signal.aborted) return;
      setRecommendations(result.recommendations);
      patch({ contentRecommendation: { ...record.contentRecommendation, status: result.status, recommendations: result.recommendations, structuralCombinationCount: result.structuralCombinationCount, diversityStatus: result.diversityStatus } });
    } catch {
      if (!controller.signal.aborted) setRecommendFailed("refresh");
    } finally {
      if (!controller.signal.aborted) { setContentRecommendationStatus("idle"); setRecommending(false); }
    }
  };
  // [다시 추천]: 첫 추천이 실패했으면 추천을 처음부터 다시 요청, 그 밖에는 조합만 다시
  const retryRecommendations = () => {
    if (recommendFailed === "load") setRecommendRetry((value) => value + 1);
    else void refreshRecommendations();
  };
  const selectRecommended = (optionId: "A" | "B") => {
    const option = recommendations.find((candidate) => candidate.id === optionId);
    if (!option || option.ids.length < 2) return setNotice("관련 콘텐츠가 부족하여 이 조합을 선택할 수 없습니다.");
    if (selectedContentIds.length && activeRecommendationId === null && !sameIds(option.ids, selectedContentIds) && !window.confirm("직접 편집한 콘텐츠 구성을 이 추천 조합으로 바꿀까요?")) return;
    patchSelectedContent([...option.ids]);
  };
  const reorderRecommendation = (optionId: "A" | "B", fromId: string, toId: string) => {
    const option = recommendations.find((candidate) => candidate.id === optionId);
    if (!option) return;
    const ids = [...option.ids];
    const from = ids.indexOf(fromId);
    const to = ids.indexOf(toId);
    if (from < 0 || to < 0 || from === to) return;
    ids.splice(from, 1);
    ids.splice(to, 0, fromId);
    const next = recommendations.map((candidate) => candidate.id === optionId ? { ...candidate, ids } : candidate);
    setRecommendations(next);
    if (record.contentRecommendation) patch({ contentRecommendation: { ...record.contentRecommendation, recommendations: next } });
    if (option.id === activeRecommendationId) patchSelectedContent(ids);
  };
  const reorderFinal = (fromId: string, toId: string) => {
    if (candidateById.get(fromId)?.type === "event" || candidateById.get(toId)?.type === "event") return;
    const ids = [...selectedContentIds];
    const from = ids.indexOf(fromId);
    const to = ids.indexOf(toId);
    if (from < 0 || to < 0 || from === to) return;
    ids.splice(from, 1);
    ids.splice(to, 0, fromId);
    patchSelectedContent(ids);
    if (activeRecommendationId) {
      const next = recommendations.map((option) => option.id === activeRecommendationId ? { ...option, ids } : option);
      setRecommendations(next);
      if (record.contentRecommendation) patch({ contentRecommendation: { ...record.contentRecommendation, recommendations: next } });
    }
  };
  const removeFinal = (id: string) => patchSelectedContent(selectedContentIds.filter((candidate) => candidate !== id));
  const generateCopy = async (regenerate = false) => {
    if (!record.title.trim() || selectedContents.length < 2 || selectedContents.length > 3) {
      setNotice("확정 제목과 최종 콘텐츠 2~3개를 먼저 확인해 주세요.");
      return;
    }
    copyGenerationRef.current?.controller.abort();
    const controller = new AbortController();
    const id = (copyGenerationRef.current?.id ?? 0) + 1;
    const signature = copySignature;
    copyGenerationRef.current = { id, controller };
    copyAttemptedSignatureRef.current = signature;
    setCopyGenerationStatus("loading");
    setCopyFailedSignature("");
    try {
      const result = await generateNewsletterCopy({
        title: record.title,
        issue,
        keywords,
        usedKeywords: record.titleGeneration?.validForTitle ? record.titleGeneration.usedKeywords : [],
        editorialAngle: record.titleGeneration?.validForTitle ? record.titleGeneration.editorialAngle : "",
        selectedContents: selectedContents.map((item) => {
          const candidate = candidateById.get(item.id);
          return {
            id: item.id,
            type: candidate?.type ?? (item.contentType === "event" ? "event" : "publication"),
            relevanceReason: candidate?.reason ?? "",
            usageAngle: candidate?.usageAngle ?? "",
          };
        }),
        regenerate,
        previousDraft: regenerate ? {
          editorialMessage: record.copyGeneration?.editorialMessage ?? "",
          readerQuestion: record.copyGeneration?.readerQuestion ?? "",
          storyFlow: record.copyGeneration?.storyFlow ?? "",
          contentRoles: record.copyGeneration?.contentRoles ?? [],
        } : undefined,
      }, controller.signal);
      if (controller.signal.aborted || copyGenerationRef.current?.id !== id || copyContextRef.current !== signature) return;
      const copyBlocks = result.contents.map((item) => ({
        publicationId: item.id,
        title: item.title,
        intro: item.type === "event" && item.date ? `${item.copy}\n\n행사 일정: ${item.date}` : item.copy,
      }));
      const bodyContents = result.contents.map((item) => ({
        id: item.id,
        publishedAt: item.date,
        channel: item.type === "event" ? "예정 행사" : "발행 콘텐츠",
        title: item.title,
        topic: item.topic,
        audience: item.audience,
        link: item.url,
        contentType: item.type,
      } satisfies Publication));
      patch({
        intro: result.intro,
        copyBlocks,
        closing: result.closing,
        body: serializeCopy(result.intro, copyBlocks, bodyContents, result.closing),
        subject: record.subject || record.title,
        copyGeneration: {
          title: result.title,
          issue: result.issue,
          contentIds: result.contentIds,
          sourceFingerprint: result.sourceFingerprint,
          editorialMessage: result.editorialMessage,
          readerQuestion: result.readerQuestion,
          storyFlow: result.storyFlow,
          contentRoles: result.contentRoles,
          model: result.model,
        },
        copyReviewRequired: false,
        copyConfirmed: false,
      });
    } catch {
      if (!controller.signal.aborted && copyGenerationRef.current?.id === id) {
        setCopyFailedSignature(signature);
        setNotice(regenerate ? "원고를 다시 생성하지 못했습니다. 기존 원고와 첨부파일은 유지됩니다." : "원고를 생성하지 못했습니다. 기존 원고가 있다면 그대로 유지됩니다. 잠시 후 다시 시도해 주세요.");
      }
    } finally {
      if (copyGenerationRef.current?.id === id) {
        copyGenerationRef.current = null;
        setCopyGenerationStatus("idle");
      }
    }
  };

  React.useEffect(() => {
    if (step !== 3 || copyReusable || copyAttemptedSignatureRef.current === copySignature) return;
    void generateCopy(false);
  // Generate only for a new title/content signature; retries remain an explicit user action.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, copySignature, copyReusable]);
  const updateCopyBlock = (publicationId: string, next: Partial<NewsletterCopyBlock>) => {
    const blocks = selectedContents.map((item) => {
      const current = record.copyBlocks?.find((block) => block.publicationId === item.id) ?? { publicationId: item.id, title: item.title, intro: draftIntro(item) };
      return item.id === publicationId ? { ...current, ...next } : current;
    });
    patch({ copyBlocks: blocks, body: serializeCopy(record.intro, blocks, selectedContents, record.closing || ""), copyConfirmed: false });
  };
  const updateClosing = (closing: string) => {
    const blocks = record.copyBlocks ?? selectedContents.map((item) => ({ publicationId: item.id, title: item.title, intro: draftIntro(item) }));
    patch({ closing, body: serializeCopy(record.intro, blocks, selectedContents, closing), copyConfirmed: false });
  };
  const attachFiles = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = [...(event.target.files ?? [])].map((file) => ({ id: `file-${Date.now()}-${file.name}`, name: file.name, size: file.size, source: "직접 첨부" as const }));
    patch({ attachments: [...record.attachments, ...files] });
    event.currentTarget.value = "";
  };
  const removeAttachment = (id: string) => patch({ attachments: record.attachments.filter((file) => file.id !== id) });
  const canNext = step === 1 ? keywords.length > 0 && keywordsConfirmed && Boolean(record.title.trim()) && Boolean(record.titleConfirmed) && Boolean(record.issue || issue) : step === 2 ? contentCount >= 2 && contentCount <= 3 && selectedContents.length > 0 : step === 3 ? copyReusable && copyGenerationStatus === "idle" : step === 4 ? recipients !== null && recipients > 0 : step === 5 ? Boolean(record.copyConfirmed !== false && recipients && recipients > 0 && record.sender.trim() && record.subject.trim() && record.body.trim()) : true;
  const next = () => {
    if (!canNext) return setNotice(step === 4 && recipients === null ? "현재 조건의 수신 대상 수를 확인할 수 없습니다." : "현재 단계의 필수 항목을 확정해 주세요.");
    if (step === 2) patch({ contentConfirmed: true });
    if (step === 3) patch({ copyConfirmed: true, copyReviewRequired: false });
    if (step === 5) patch({ mailReviewConfirmed: true });
    setStep(step + 1);
  };
  const confirmSend = (kind: "send" | "schedule") => {
    const dateValid = kind === "send" || Boolean(record.scheduledDate && (!today || `${record.scheduledDate} ${record.scheduledTime || "09:00"}` > nowOn(today)));
    if (!record.subject.trim() || !record.body.trim() || !contentCount || !dateValid) return setNotice("메일 제목·본문·콘텐츠와 유효한 발송 일정을 확인해 주세요.");
    setModal(kind);
  };
  const approvalReady = Boolean(record.subject.trim() && record.body.trim() && contentCount >= 2 && contentCount <= 3 && recipients !== null && recipients > 0 && record.sender.trim() && record.copyConfirmed !== false && record.mailReviewConfirmed !== false);
  const requestReview = () => {
    if (!approvalReady) return setNotice("원고·메일·수신 대상을 먼저 확정해 주세요.");
    setModal("review");
  };
  const underReview = record.status === "review";
  // 검토 대기는 지금 발송·예약 발송만. 미리 고르지 않음(null) → 하나를 골라야 주요 버튼이 켜짐
  const approvalMode: NewsletterApprovalMode | null = !underReview ? record.approvalMode ?? "review" : record.approvalMode === "send" || record.approvalMode === "schedule" ? record.approvalMode : null;
  const runApproval = () => {
    if (approvalMode === "review") requestReview();
    else if (approvalMode) confirmSend(approvalMode);
  };
  const finishReview = () => {
    patch({ status: "review", approvalMode: "review", history: [...record.history, "상급자 검토 요청"] });
    setModal(null);
    setNotice("검토 요청 상태를 저장했습니다.");
  };
  const finishSend = () => {
    const kind = modal;
    const sent = kind === "send";
    patch({ status: sent ? "sent" : "scheduled", history: [...record.history, sent ? "모의 발송 완료" : "예약 발송 승인 완료"] });
    setModal(null);
    setNotice(sent ? "모의 발송 상태를 저장했습니다. 실제 외부 메일은 발송하지 않았습니다." : "예약 발송 상태를 저장했습니다.");
  };

  return <section className="mail-section newsletter-wizard">
    <div className="mail-section-heading newsletter-wizard-header"><div><div className="newsletter-wizard-title-row"><h2 id="newsletter-wizard-title">{record.title || "새 뉴스레터"}</h2><StatusText tone={newsletterStatusTones[record.status]}>{newsletterStatusLabels[record.status]}</StatusText>{record.historical && <StatusText tone="muted">지난 발송 문안</StatusText>}</div><p className="newsletter-wizard-subtitle">{[issue, newsletterShortDate(record.updatedAt) && `수정 ${newsletterShortDate(record.updatedAt)}`].filter(Boolean).join(" · ")}</p></div><div className="newsletter-wizard-header-actions"><button className="icon-button" type="button" onClick={onBack} aria-label="뉴스레터 제작 닫기" title="닫기" autoFocus><X size={19} /></button></div></div>
    <nav className="newsletter-stepper" aria-label="뉴스레터 제작 단계">{steps.map((label, index) => { const number = index + 1; const done = number < step; return <button key={label} type="button" className={`newsletter-step ${number === step ? "current" : ""} ${done ? "complete" : ""}`} disabled={number > step} onClick={() => setStep(number)}><span>{done ? <Check size={14} /> : `0${number}`}</span><strong>{label}</strong></button>; })}</nav>
    <div ref={cardRef} className="mail-card newsletter-wizard-card">
      {step === 1 && <BasicStep record={record} keywords={keywords} keywordsConfirmed={keywordsConfirmed} keywordsChanged={keywordsChanged} suggestions={suggestions} suggestionStatus={keywordPoolStatus} poolSize={keywordPool.length} issue={issue} titleGenerationStatus={titleGenerationStatus} onAdd={addKeyword} onRemove={removeKeyword} onRecommend={recommend} onConfirmKeywords={confirmKeywords} onRegenerateTitle={regenerateTitle} onConfirmTitle={confirmTitle} onChange={patch} />}
      {step === 2 && <ContentStep record={record} keywords={keywords} />}
      {step === 2 && <NewsletterRecommendationOptions candidates={contentCandidates} options={recommendations} selectedRecommendationId={activeRecommendationId} loading={contentRecommendationStatus !== "idle"} recommending={recommending} failed={recommendFailed} upcomingEventStatus={record.contentRecommendation?.upcomingEventStatus ?? "none"} onSelect={selectRecommended} onRecommend={retryRecommendations} onReorder={reorderRecommendation} />}
      {step === 2 && <ContentSelectionControls record={record} selectedContents={selectedContents} onOpen={() => setModal("content")} onReorder={reorderFinal} onRemove={removeFinal} />}
      {step === 3 && <CopyStep record={record} selectedContents={selectedContents} generating={copyGenerationStatus === "loading"} emptyMessage={record.historical && !record.copyBlocks?.length ? "지난 발송 문안이라 콘텐츠별 소개글이 없어요." : copyFailedSignature === copySignature ? "원고를 만들지 못했어요. [원고 다시 생성]을 눌러 주세요." : undefined} onGenerate={() => void generateCopy(true)} onChange={patch} onAttach={attachFiles} onRemoveAttachment={removeAttachment} onUpdateBlock={updateCopyBlock} onUpdateClosing={updateClosing} />}
      {step === 4 && <NewsletterAudienceStep record={record} result={audience} options={audienceOptions} onChange={(nextAudience) => patch({ audience: nextAudience })} onRetry={() => setAudienceRetry((value) => value + 1)} />}
      {step === 5 && <MailStep record={record} selectedContents={selectedContents} recipients={recipients} profiles={audience.profiles} onChange={(nextPatch) => patch({ ...nextPatch, mailReviewConfirmed: false })} onPreview={() => setModal("preview")} onAudience={() => setStep(4)} />}
      {step === 6 && <ApprovalStep record={record} today={today} recipients={recipients} contentCount={contentCount} mode={approvalMode} onChange={patch} onPreview={() => setModal("preview")} />}
    </div>
    <div className="newsletter-wizard-actions"><button className="secondary-button" type="button" disabled={step === 1} onClick={() => setStep(step - 1)}><ChevronLeft size={15} /> 이전</button><span>단계 {step} / 6</span>{step < 6 ? <button className="primary-button" type="button" disabled={!canNext} onClick={next}>{step === 2 ? <>원고 만들기 <AiMark /></> : "다음"} <ChevronRight size={15} /></button> : <button className="primary-button" type="button" disabled={!approvalReady || !approvalMode} onClick={runApproval}>{!approvalMode ? "발송 방식을 골라 주세요" : approvalMode === "review" ? <><ClipboardCheck size={14} /> 검토 요청</> : approvalMode === "send" ? <><Send size={14} /> 지금 발송</> : <><CalendarCheck size={14} /> 예약 발송</>}</button>}</div>
    {modal === "content" && <ContentModal title={record.title} keywords={keywords} candidates={contentCandidates} selectedIds={selectedContentIds} onClose={() => setModal(null)} onApply={(ids) => { patchSelectedContent(ids); setModal(null); }} />}
    {modal === "link" && <LinkModal record={record} onChange={patch} onClose={() => setModal(null)} />}
    {modal === "preview" && <MailPreviewModal record={record} selectedContents={selectedContents} onClose={() => setModal(null)} />}
    {(modal === "send" || modal === "schedule") && <Confirm kind={modal} count={recipients ?? 0} onClose={() => setModal(null)} onConfirm={finishSend} />}
    {modal === "review" && <ReviewConfirm note={record.reviewRequestNote ?? ""} onChange={(reviewRequestNote) => patch({ reviewRequestNote })} onClose={() => setModal(null)} onConfirm={finishReview} />}
    {notice && <Toast message={notice} onClose={() => setNotice("")} />}
  </section>;
}

function BasicStep({ record, keywords, keywordsConfirmed, keywordsChanged, suggestions, suggestionStatus, poolSize, issue, titleGenerationStatus, onAdd, onRemove, onRecommend, onConfirmKeywords, onRegenerateTitle, onConfirmTitle, onChange }: { record: NewsletterRecord; keywords: string[]; keywordsConfirmed: boolean; keywordsChanged: boolean; suggestions: string[]; suggestionStatus: KeywordPoolStatus; poolSize: number; issue: string; titleGenerationStatus: "idle" | "loading"; onAdd: (value: string) => void; onRemove: (value: string) => void; onRecommend: () => void; onConfirmKeywords: () => void | Promise<void>; onRegenerateTitle: () => void; onConfirmTitle: () => void; onChange: (patch: Partial<NewsletterRecord>) => void }) {
  const [input, setInput] = React.useState("");
  const add = () => { onAdd(input); setInput(""); };
  const titleConfirmed = Boolean(record.titleConfirmed && (!record.confirmedTitle || record.confirmedTitle === record.title));
  return <section className="newsletter-wizard-section newsletter-basic-step">
    <div className="newsletter-basic-grid">
      <section className="newsletter-basic-card newsletter-keyword-card" aria-labelledby="newsletter-keyword-heading">
        <div className="newsletter-basic-card-head"><h3 id="newsletter-keyword-heading">① 키워드</h3><span>{keywords.length} / 5개</span></div>
        <div className="newsletter-keyword-input"><input aria-label="키워드 직접 입력" value={input} maxLength={40} placeholder="키워드 직접 입력" onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); add(); } }} /><button className="secondary-button" type="button" disabled={keywords.length >= 5} onClick={add}><Plus size={14} /> 추가</button></div>
        <div className="newsletter-final-keywords" aria-label="선택한 키워드">{keywords.map((item) => <span key={item}>{item}<button type="button" aria-label={`${item} 삭제`} onClick={() => onRemove(item)}>×</button></span>)}{!keywords.length && <small>키워드를 1개 이상 추가해 주세요.</small>}</div>
        <div className="newsletter-suggestions">
          <div className="newsletter-suggestion-heading"><span>추천 키워드{suggestionStatus === "ready" && <small> · 저장된 후보 {poolSize}개 중</small>}</span><button className="text-button" type="button" onClick={onRecommend}><RefreshCw size={13} /> 다시 추천</button></div>
          {suggestions.length > 0 && <div className="newsletter-keyword-list">{suggestions.map((item) => <button key={item} type="button" className={keywords.includes(item) ? "selected" : ""} disabled={keywords.includes(item) || keywords.length >= 5} onClick={() => onAdd(item)}>{keywords.includes(item) ? "✓ " : "+ "}{item}</button>)}</div>}
          {suggestionStatus === "loading" && <p className="newsletter-muted">키워드 후보를 불러오는 중이에요.</p>}
          {suggestionStatus === "empty" && <EmptyState message="저장된 키워드 후보가 없어요. 직접 입력해 추가해 주세요." />}
          {suggestionStatus === "error" && <EmptyState message="키워드 후보를 불러오지 못했어요. API 서버를 확인한 뒤 다시 추천을 눌러 주세요." />}
        </div>
        <div className="newsletter-basic-confirm-row"><span className={`newsletter-confirmed-label ${keywordsConfirmed ? "" : "is-pending"}`}>{keywordsConfirmed ? "키워드 확정 완료" : keywordsChanged ? "변경된 키워드를 다시 확정해 주세요." : "확정하면 제목을 만들어요"}</span><button className="secondary-button" type="button" disabled={!keywords.length || titleGenerationStatus === "loading"} onClick={() => void onConfirmKeywords()}><Sparkles size={14} /> {titleGenerationStatus === "loading" ? "제목 생성 중" : "키워드 확정"} <AiMark /></button></div>
      </section>
      <div className="newsletter-basic-side">
        <section className="newsletter-basic-card" aria-labelledby="newsletter-title-heading">
          <div className="newsletter-basic-card-head"><h3 id="newsletter-title-heading">② 제목</h3><button className="text-button" type="button" disabled={!keywords.length || titleGenerationStatus === "loading"} onClick={onRegenerateTitle}><RefreshCw size={13} /> 다시 만들기 <AiMark /></button></div>
          <textarea id="newsletter-title" aria-label="뉴스레터 제목" value={record.title} onChange={(event) => onChange({ title: event.target.value, titleConfirmed: false, titleReviewRequired: true, titleGeneration: record.titleGeneration ? { ...record.titleGeneration, validForTitle: false } : undefined, copyReviewRequired: true, copyConfirmed: false })} placeholder="키워드 확정 후 생성하거나 직접 입력" rows={2} />
          <div className="newsletter-basic-confirm-row"><span className={`newsletter-confirmed-label ${titleConfirmed ? "" : "is-pending"}`}>{titleConfirmed ? "제목 확정 완료" : "제목을 확정해 주세요."}</span><button className="secondary-button" type="button" disabled={!record.title.trim() || !keywordsConfirmed || titleGenerationStatus === "loading"} onClick={onConfirmTitle}>제목 확정</button></div>
        </section>
        <section className="newsletter-basic-card newsletter-issue-card">
          <label htmlFor="newsletter-issue">③ 호수</label>
          <input id="newsletter-issue" value={record.issue || issue} onChange={(event) => onChange({ issue: event.target.value })} />
        </section>
      </div>
    </div>
  </section>;
}
function ContentStep({ record, keywords }: { record: NewsletterRecord; keywords: string[] }) {
  return <WizardSection index="02" title="콘텐츠 선정" description="확정된 제목과 키워드에 맞는 발행 글을 조합합니다."><div className="newsletter-wizard-context"><strong>{record.title || "제목 미작성"}</strong><span>{keywords.join(" · ") || "키워드 미확정"}</span></div></WizardSection>;
}

function serializeCopy(intro: string, blocks: NewsletterCopyBlock[], contents: Publication[], closing: string) {
  return [intro, ...blocks.map((block) => {
    const content = contents.find((item) => item.id === block.publicationId);
    return `## ${block.title}\n${block.intro}${content ? `\n${content.link}` : ""}`;
  }), closing].filter(Boolean).join("\n\n");
}

function usePointerReorder(onReorder: (fromId: string, toId: string, group?: string) => void) {
  const [draggingId, setDraggingId] = React.useState<string | null>(null);
  const [overId, setOverId] = React.useState<string | null>(null);
  const dragRef = React.useRef<{ id: string; group?: string } | null>(null);
  const reorderRef = React.useRef(onReorder);
  React.useEffect(() => {
    reorderRef.current = onReorder;
  }, [onReorder]);
  const findTarget = (event: PointerEvent) => {
    const target = document.elementFromPoint(event.clientX, event.clientY) as HTMLElement | null;
    const row = target?.closest<HTMLElement>("[data-sortable-id]");
    return row ? { id: row.dataset.sortableId ?? "", group: row.dataset.sortableGroup } : null;
  };
  const start = (id: string, event: React.PointerEvent<HTMLElement>) => {
    const target = event.target as HTMLElement;
    if (target.closest("a, input, textarea, select, [data-drag-exclude=\"true\"]") && !target.closest(".newsletter-drag-handle")) return;
    event.preventDefault();
    dragRef.current = { id, group: event.currentTarget.closest<HTMLElement>("[data-sortable-group]")?.dataset.sortableGroup };
    setDraggingId(id);
    setOverId(id);
  };
  React.useEffect(() => {
    if (!draggingId) return;
    const move = (event: PointerEvent) => {
      const current = dragRef.current;
      const target = findTarget(event);
      setOverId(target && target.group === current?.group ? target.id : null);
    };
    const end = (event: PointerEvent) => {
      const current = dragRef.current;
      const target = findTarget(event);
      if (current && target && target.id && target.group === current.group && target.id !== current.id) reorderRef.current(current.id, target.id, current.group);
      dragRef.current = null;
      setDraggingId(null);
      setOverId(null);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end, { once: true });
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
    };
  }, [draggingId]);
  const move = () => undefined;
  const end = () => undefined;
  return { draggingId, overId, start, move, end };
}
function ContentSelectionControls({ record, selectedContents, onOpen, onReorder, onRemove }: { record: NewsletterRecord; selectedContents: Publication[]; onOpen: () => void; onReorder: (fromId: string, toId: string) => void; onRemove: (id: string) => void }) {
  const drag = usePointerReorder((fromId, toId) => onReorder(fromId, toId));
  return <section className="newsletter-content-selection-controls"><div className="newsletter-selection-heading"><strong>최종 선택 콘텐츠</strong><span className="newsletter-wizard-count">{selectedContents.length + record.customLinks.length} / 최대 3개</span><button className="secondary-button" type="button" onClick={onOpen}><FileText size={14} /> 콘텐츠 직접 선택 및 편집</button></div><div className="newsletter-selected-list">{selectedContents.map((item, index) => <div key={item.id} data-sortable-id={item.id} data-sortable-group="selected" data-drag-exclude={item.contentType === "event" ? "true" : undefined} className={`newsletter-selected-item ${drag.overId === item.id ? "is-drag-over" : ""}`} onPointerDown={(event) => item.contentType !== "event" && drag.start(item.id, event)}><button className="newsletter-drag-handle" type="button" disabled={item.contentType === "event"} aria-label={`${item.title} 순서 변경`}><GripVertical size={16} /></button><span><strong>{index + 1}. {item.title}</strong><small>{item.topic} · {item.channel} · {item.publishedAt}{item.link && <> · <a href={item.link} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크</a></>}</small></span><button className="icon-button" type="button" onClick={() => onRemove(item.id)} aria-label="콘텐츠 삭제"><Trash2 size={14} /></button></div>)}{!selectedContents.length && <p className="newsletter-empty-inline">선택한 콘텐츠가 없습니다.</p>}</div><p className="newsletter-wizard-count">발행 콘텐츠 최소 1개 · 전체 2~3개 · 예정 행사 최대 1개</p></section>;
}

function NewsletterRecommendationOptions({ candidates, options, selectedRecommendationId, loading, recommending, failed, upcomingEventStatus, onSelect, onRecommend, onReorder }: { candidates: NewsletterContentCandidateState[]; options: RecommendationOption[]; selectedRecommendationId: "A" | "B" | null; loading: boolean; recommending: boolean; failed: "load" | "refresh" | null; upcomingEventStatus: "available" | "none"; onSelect: (id: "A" | "B") => void; onRecommend: () => void; onReorder: (optionId: "A" | "B", fromId: string, toId: string) => void }) {
  const drag = usePointerReorder((fromId, toId, group) => { if (group === "A" || group === "B") onReorder(group, fromId, toId); });
  const candidateById = new Map(candidates.map((item) => [item.id, item]));
  const waiting = recommending || (loading && !options.length);
  return <div className="newsletter-recommendation-options"><div className="newsletter-recommendation-heading"><strong>추천 콘텐츠 조합</strong><button className="text-button" type="button" disabled={loading || (failed !== "load" && !candidates.length)} onClick={onRecommend}><RefreshCw size={13} /> 다시 추천 <AiMark /></button></div>{failed && !waiting && <EmptyState message="추천을 받지 못했어요. [다시 추천]을 눌러 주세요." />}{waiting ? <div role="status"><p className="newsletter-recommendation-waiting">추천 콘텐츠를 고르는 중…</p><div className="newsletter-recommendation-grid" aria-hidden="true">{[0, 1].map((n) => <div className="newsletter-recommendation-card newsletter-recommendation-skeleton" key={n}><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></div>)}</div></div> : <div className="newsletter-recommendation-grid">{options.map((option) => <article className={`newsletter-recommendation-card ${selectedRecommendationId === option.id ? "selected" : ""}`} key={option.id}><span>추천 조합 {option.id}</span><b>{option.name}</b><div className="newsletter-recommendation-items">{option.ids.map((id) => { const item = candidateById.get(id); return item ? <div key={id} data-sortable-id={id} data-sortable-group={option.id} data-drag-exclude={item.type === "event" ? "true" : undefined} className={`newsletter-recommendation-item ${drag.overId === id && drag.draggingId ? "is-drag-over" : ""}`} onPointerDown={(event) => item.type !== "event" && drag.start(id, event)}><button className="newsletter-drag-handle" type="button" disabled={item.type === "event"} aria-label={`${item.title} 순서 변경`}><GripVertical size={16} /></button><span><strong>{item.channel || (item.type === "event" ? "예정 행사" : "발행 콘텐츠")} · {item.title}</strong><em>{option.itemReasons[id] || item.reason}</em>{item.url && <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>원본 링크 확인</a>}</span></div> : null; })}</div><em>{option.reason}</em><button className="newsletter-recommendation-select" type="button" disabled={option.ids.length < 2} onClick={() => onSelect(option.id)}>{selectedRecommendationId === option.id ? "선택 완료" : "이 조합 선택"}</button></article>)}</div>}{!loading && !failed && !options.length && <p className="newsletter-empty-inline">유효한 추천 조합을 구성할 수 없습니다. 관련 콘텐츠 후보에서 직접 선택해 주세요.</p>}{!waiting && !failed && upcomingEventStatus === "none" && <p className="newsletter-muted newsletter-event-empty-note">현재 예정 행사 원천 데이터가 없어 추천 조합에는 포함하지 않습니다.</p>}</div>;
}
function CopyStep({ record, selectedContents, generating, emptyMessage, onGenerate, onChange, onAttach, onRemoveAttachment, onUpdateBlock, onUpdateClosing }: { record: NewsletterRecord; selectedContents: Publication[]; generating: boolean; emptyMessage?: string; onGenerate: () => void; onChange: (patch: Partial<NewsletterRecord>) => void; onAttach: (event: React.ChangeEvent<HTMLInputElement>) => void; onRemoveAttachment: (id: string) => void; onUpdateBlock: (publicationId: string, next: Partial<NewsletterCopyBlock>) => void; onUpdateClosing: (closing: string) => void }) {
  return <NewsletterCopyEditor record={record} selectedContents={selectedContents} generating={generating} emptyMessage={emptyMessage} onGenerate={onGenerate} onChange={onChange} onAttach={onAttach} onRemoveAttachment={onRemoveAttachment} onUpdateBlock={onUpdateBlock} onUpdateClosing={onUpdateClosing} />;
}

function MailStep({ record, selectedContents, recipients, profiles, onChange, onPreview, onAudience }: { record: NewsletterRecord; selectedContents: Publication[]; recipients: number | null; profiles: Array<CustomerProfile | NewsletterAudienceProfile>; onChange: (patch: Partial<NewsletterRecord>) => void; onPreview: () => void; onAudience: () => void }) {
  return <section className="newsletter-wizard-section newsletter-mail-review-step">
    <div className="newsletter-mail-review-grid">
      <section className="newsletter-mail-review-info">
        <div className="newsletter-mail-review-heading"><strong>메일 발송 정보</strong><span>최종 발송 전에 확인해 주세요.</span></div>
        <label>발신자<input value={record.sender} onChange={(event) => onChange({ sender: event.target.value })} /></label>
        <div className="newsletter-mail-review-recipient"><div><strong>수신 대상</strong><b>{recipients === null ? "확인 불가" : `${recipients}명`}</b><small>수신 동의 참가자 기준</small></div><button className="text-button" type="button" onClick={onAudience}>수신 대상 목록 수정 ›</button></div>
        <label>메일 제목<input value={record.subject} onChange={(event) => onChange({ subject: event.target.value.trimStart() })} onBlur={(event) => onChange({ subject: event.currentTarget.value.trim() })} placeholder="메일 제목을 입력하세요." /></label>
        <p className="newsletter-mail-review-help">메일 제목은 뉴스레터 제목과 별도로 수정할 수 있습니다.</p>
        <div className="newsletter-mail-review-attachments"><strong>첨부파일 ({record.attachments.length})</strong>{record.attachments.length ? record.attachments.map((file) => <div key={file.id}><FileText size={14} /><span>{file.name}</span></div>) : <span>첨부파일 없음</span>}<small>첨부파일 변경은 원고 작성 단계에서 진행합니다.</small></div>
        <div className="newsletter-mail-review-recipients"><strong>현재 확인된 수신 대상</strong>{profiles.length ? <div>{profiles.slice(0, 20).map((profile) => <span key={profile.id}>{profile.name} · {profile.company} · {profile.title || "직함 미확인"} · {profile.email}</span>)}{profiles.length > 20 && <small>외 {profiles.length - 20}명</small>}</div> : <span>수신 대상 목록을 확인할 수 없습니다.</span>}</div>
      </section>
      <section className="newsletter-mail-review-preview"><div className="newsletter-mail-review-preview-heading"><div><strong>뉴스레터 미리보기</strong></div><button className="secondary-button" type="button" onClick={onPreview}>전체 보기</button></div><NewsletterCopyEditor record={record} selectedContents={selectedContents} onGenerate={() => undefined} onChange={() => undefined} onUpdateBlock={() => undefined} onUpdateClosing={() => undefined} onAttach={() => undefined} onRemoveAttachment={() => undefined} readOnly showToolbar={false} showAttachments={false} /><p className="newsletter-mail-review-readonly-note">원고 수정이 필요한 경우 원고 작성 단계로 돌아가 주세요.</p></section>
    </div>
  </section>;
}

export function MailPreviewModal({ record, selectedContents, header, emptyMessage, onClose }: { record: NewsletterRecord; selectedContents: Publication[]; header?: React.ReactNode; emptyMessage?: string; onClose: () => void }) {
  useModalClose({ onClose });
  return <div className="newsletter-mail-full-preview" role="dialog" aria-modal="true" aria-label="뉴스레터 전체 보기"><div className="newsletter-mail-full-preview-dialog"><div className="modal-header">{header ?? <div><h2>뉴스레터 전체 보기</h2></div>}<button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div><div className="newsletter-mail-full-preview-body"><NewsletterCopyEditor record={record} selectedContents={selectedContents} onGenerate={() => undefined} onChange={() => undefined} onUpdateBlock={() => undefined} onUpdateClosing={() => undefined} onAttach={() => undefined} onRemoveAttachment={() => undefined} readOnly showToolbar={false} showAttachments={false} emptyMessage={emptyMessage} /></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div></div></div>;
}

function ApprovalStep({ record, today, recipients, contentCount, mode, onChange, onPreview }: { record: NewsletterRecord; today: string | null; recipients: number | null; contentCount: number; mode: NewsletterApprovalMode | null; onChange: (patch: Partial<NewsletterRecord>) => void; onPreview: () => void }) {
  const underReview = record.status === "review";
  // 검토 대기에서 방식·일정을 바꿔도 검토 대기를 유지
  const choose = (next: Partial<NewsletterRecord>) => onChange(underReview ? next : { ...next, status: "draft" });
  const requestedAt = record.reviewRequestedAt;
  // 서버 값은 'YYYY-MM-DD HH:MM:SS'. 예전에 브라우저가 저장한 ISO 값만 시간대를 바꿔 읽음
  const requestedTime = !requestedAt ? "" : requestedAt.includes("T") ? new Date(requestedAt).toTimeString().slice(0, 5) : requestedAt.slice(11, 16);
  const modes: Array<{ id: NewsletterApprovalMode; label: string; icon: React.ReactNode }> = [
    { id: "review", label: "검토 요청", icon: <ClipboardCheck size={17} /> },
    { id: "send", label: "지금 발송", icon: <Mail size={17} /> },
    { id: "schedule", label: "예약 발송", icon: <Clock3 size={17} /> },
  ].filter((item) => !underReview || item.id !== "review") as Array<{ id: NewsletterApprovalMode; label: string; icon: React.ReactNode }>;
  const recipientLabel = recipients === null ? "확인 불가" : `${recipients}명`;
  return <section className="newsletter-wizard-section newsletter-approval-step">
    {underReview && <div className="info-banner pending-banner newsletter-review-banner">
      <p>검토 요청된 뉴스레터예요. 확인했으면 [지금 발송] 또는 [예약 발송]을 눌러 주세요.</p>
      {record.reviewRequestNote?.trim() && <p className="newsletter-review-note">요청 메모 · {record.reviewRequestNote}</p>}
      {requestedAt && <p>요청 일시 · {newsletterShortDate(requestedAt)} {requestedTime}</p>}
    </div>}
    <div className="newsletter-approval-line"><p><strong>{record.title || "제목 미작성"}</strong> · 수신 대상 {recipientLabel} · 콘텐츠 {contentCount}건</p><button className="secondary-button" type="button" onClick={onPreview}><Eye size={14} /> 미리보기</button></div>
    <div className="newsletter-approval-title">최종 발송 정보</div>
    <section className="newsletter-approval-summary" aria-label="최종 발송 정보">
      <div className="newsletter-approval-newsletter"><small>{record.issue || "호수 미설정"}</small><strong>{record.title || "미작성"}</strong></div>
      <div className="newsletter-approval-mail">
        <div><span>메일 제목</span><strong>{record.subject || "미작성"}</strong></div>
        <div><span>발신자</span><strong>{record.sender || "미입력"}</strong></div>
      </div>
      <div className="newsletter-approval-metrics">
        <div className="newsletter-approval-metric newsletter-approval-metric-primary"><span>최종 수신 대상</span><strong>{recipientLabel}</strong><small>수신 동의 참가자</small></div>
        <div className="newsletter-approval-metric"><span>선정 콘텐츠</span><strong>{record.publicationIds.length}개</strong></div>
        <div className="newsletter-approval-metric"><span>첨부파일</span><strong>{record.attachments.length}개</strong></div>
      </div>
    </section>
    <div className="newsletter-approval-title">처리 방식 선택</div>
    <div className="newsletter-approval-modes" aria-label="처리 방식 선택">{modes.map((item) => <button key={item.id} type="button" className={`newsletter-approval-mode ${mode === item.id ? "selected" : ""}`} aria-pressed={mode === item.id} onClick={() => choose({ approvalMode: item.id })}><span className="newsletter-approval-mode-icon">{item.icon}</span><strong>{item.label}</strong>{mode === item.id && <Check size={15} aria-label="선택됨" />}</button>)}</div>
    {mode === "review" && <div className="newsletter-approval-detail newsletter-approval-review"><label><strong>검토 요청 사항 <small>(선택)</small></strong><textarea value={record.reviewRequestNote ?? ""} onChange={(event) => onChange({ reviewRequestNote: event.target.value })} placeholder="검토할 사람에게 전달할 요청 사항을 입력하세요." /></label><p className="newsletter-approval-info">ⓘ 검토 대기 상태로 등록되며, 승인 전에는 발송되지 않습니다.</p></div>}
    {mode === "send" && <div className="newsletter-approval-detail"><p>최종 승인 후 확정된 수신 대상 {recipientLabel}에게 발송합니다.</p></div>}
    {mode === "schedule" && <div className="newsletter-approval-detail"><div className="newsletter-schedule-grid"><label>발송 예정일<DateField value={record.scheduledDate ?? ""} min={today || undefined} onChange={(scheduledDate) => choose({ scheduledDate })} /></label><label>발송 예정 시간<TimeFields value={record.scheduledTime ?? "09:00"} onChange={(scheduledTime) => choose({ scheduledTime })} /></label></div>{today === "" && <p className="newsletter-muted">기준일을 불러오지 못해 발송 날짜를 직접 골라 주세요.</p>}</div>}
    <p className="newsletter-approval-simulation">시뮬레이션 환경 · 실제 외부 메일은 발송되지 않습니다.</p>
  </section>;
}

function ReviewConfirm({ note, onChange, onClose, onConfirm }: { note: string; onChange: (value: string) => void; onClose: () => void; onConfirm: () => void }) {
  useModalClose({ onClose });
  return <div className="modal-backdrop" role="presentation"><div className="send-confirm-modal newsletter-review-confirm" role="dialog" aria-modal="true" aria-labelledby="newsletter-review-confirm-title"><h2 id="newsletter-review-confirm-title">검토 요청</h2><p>뉴스레터를 검토 대기 상태로 전환하시겠습니까?</p><label>검토 요청 내용 <span>(선택)</span><textarea value={note} onChange={(event) => onChange(event.target.value)} placeholder="검토가 필요한 내용을 입력하세요." /></label><div className="send-confirm-actions"><button className="secondary-button" type="button" onClick={onClose}>취소</button><button className="primary-button" type="button" onClick={onConfirm}><ClipboardCheck size={15} /> 검토 요청</button></div></div></div>;
}

function WizardSection({ index, title, description, children }: { index: string; title: string; description: string; children: React.ReactNode }) { return <section className="newsletter-wizard-section"><div className="newsletter-wizard-section-heading"><div><span className="card-kicker">{index}</span><h3>{title}</h3></div><p>{description}</p></div>{children}</section>; }
