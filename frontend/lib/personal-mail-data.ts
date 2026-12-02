/** 맞춤 메일 화면의 고정 선택지 (질문 유형·답변 방식). 데이터는 lib/personal-mail-api.ts 로 받는다. */
import type { AnswerBranch } from "@/lib/personal-mail-api";

/** 질문 유형 Q01~Q08 (backend/pre_question/question_map.json 규칙의 topic 과 같은 번호) */
export const questionTypes = [
  ["Q01", "AI 활용 및 도입 사례"],
  ["Q02", "교육 과정 및 대상"],
  ["Q03", "보안 및 AI 활용 정책"],
  ["Q04", "성과 측정 및 평가"],
  ["Q05", "AI 도입 전략 및 로드맵"],
  ["Q06", "조직 운영"],
  ["Q07", "서비스 세부 사항"],
  ["Q08", "기타"],
] as const;

export type QuestionTypeId = (typeof questionTypes)[number][0];

/** 답변 방식 필터 (갈래 코드는 화면에 쓰지 않고 이 이름만 보여 준다). 담당자 연결 = SALES + STAFF */
export type BranchFilter = "all" | "contact" | "article" | "topic";
export const branchFilters: { id: BranchFilter; label: string; match: (branch: AnswerBranch) => boolean }[] = [
  { id: "contact", label: "담당자 연결", match: (branch) => branch === "SALES" || branch === "STAFF" },
  { id: "article", label: "글 안내", match: (branch) => branch === "ARTICLE" },
  { id: "topic", label: "관심 글 추천", match: (branch) => branch === "CUSTOM_TOPIC" },
];
