# 용어 정리 체크리스트 (frontend)

`frontend/DESIGN_RULES.md` 2-2 용어표와 2-3 사이드바 구성 기준으로, 옛 용어가 남아 있는 곳을 모은 목록이다. **아직 수정하지 않았다.** 화면별 작업 단계에서 이 목록을 보고 고친다.

- 만든 날: 2026-11-29 (브랜치 `nahye`, 사이드바 정리 커밋 기준)
- 검색 범위: `frontend/app`, `frontend/components`, `frontend/lib` (`.ts`, `.tsx`)
- 사이드바(`lib/navigation.ts`)와 홈 카드 항목 이름은 이번 단계에서 이미 바꿨으므로 목록에 없다.
- 한 줄짜리 컴포넌트가 많아서 "횟수"는 그 줄에서 찾은 횟수다. 긴 말을 먼저 찾았기 때문에 "고객 질문 및 요청 처리" 안의 "고객"·"요청"은 따로 세지 않았다.
- 구분
  - **UI 문구**: 컴포넌트 안에 직접 쓴 화면 문구
  - **프론트 예시 데이터**: `lib/*-data.ts`의 예시 값·라벨
  - **백엔드 데이터 값**: `lib/`의 문자열이 `backend/` 또는 `data/`(py·sql·csv·json)에도 똑같이 있는 것. 백엔드나 원본 데이터와 같이 바꿔야 하므로 5장에 따로 모았다. 같은 문자열이 있는지만 본 것이라, 짧고 흔한 말("행사 정보" 등)은 우연히 일치했을 수 있다.

## 요약

- 줄 단위 항목 172건 (찾은 횟수 합계 253회), 영어 문구 33건
- 종류별: 옛 메뉴 이름 22 · 용어표 "쓰지 않는 말" 111 · "요청"(확인 필요) 39
- 구분별: UI 문구 122 · 프론트 예시 데이터 46 · 백엔드 데이터 값 4 (+ API 필드명 4건, 5장)
- **해결(4단계, 공통 페이지 머리)**: 줄 단위 23건 중 완전 해결 19건 · 일부 해결 4건 (옛 메뉴 11 · 용어 11 · 요청 1), 영어 문구 9건. 남은 항목 153건(일부 해결 4건 포함) · 영어 문구 24건. 줄 번호는 4단계 이전 기준
- **해결(5단계, 홈 화면 API 연결)**: 줄 단위 9건, 영어 문구 1건 (`dashboard-home.tsx`·`dashboard-data.ts`를 다시 쓰고 `event-followup-card.tsx`·`schedule-item.tsx`·`task-summary-card.tsx`를 삭제)
- **해결(영업 관리 화면 삭제, 2026-11-30)**: `sales-pipeline-page.tsx` 줄 단위 12건(일부 해결 1건 포함), 영어 문구 5건. 팀 결정으로 `/sales/pipeline` 화면과 파일을 지워서 해당 없음
- **해결(6-3단계, 감사 메일 화면 재배치)**: `thank-you-mail-page.tsx` 줄 단위 5건(영어 `RECIPIENTS` 포함), "설문 요청" 6건은 유지로 정리. 줄 번호는 6-3 이전 기준. `survey-management-modal.tsx` 항목은 6-4에서 해결
- **해결(6-4단계, 만족도 설문 관리 창)**: `survey-management-modal.tsx` 줄 단위 2건("만족도 조사 관리" → "만족도 설문 관리", "전체 참석자" → "참석한 참가자"), 영어 문구 2건(`SURVEY MANAGEMENT`·`SURVEY RESPONSE` 삭제). 응답 엑셀 파일 이름도 `만족도설문_응답`으로. 감사 메일 관련 남은 항목 없음 (`lib/thank-you-mail-data.ts` 4건은 맞춤 메일·행사 성과 화면이 쓰는 예시 데이터라 남음)
- **정리(6-5단계, 감사 메일 마무리)**: 6-1~6-4f 에서 감사 메일 화면이 정한 이름을 6장에 모았다. DESIGN_RULES 용어표·버튼 규칙과 어긋나는 곳은 6-2에 적었다 (화면은 고치지 않음). 홈에는 "감사 메일 작성 대기" 줄을 더했다 (`dashboard-home.tsx`)
- **해결(7단계, 맞춤 메일 화면 재작성, 2026-11-30)**: `personal-mail-page.tsx`를 새로 써서 그 파일의 줄 단위 26건·영어 문구(`ATTENDANCE HISTORY`·`PERSONAL RECIPIENTS`·`PERSONAL MAIL HISTORY`) 해결. 새 이름은 7장

## 1. 옛 메뉴 이름

| 파일:줄 | 찾은 말 | 바꿀 말 | 횟수 | 문맥 | 구분 |
|---|---|---|---|---|---|
| `components/collaboration-page.tsx:23` | 고객 질문 및 요청 처리 | 문의 처리 | 1 | 고객 질문 및 요청 처리 | UI 문구 · **해결(4단계)** |
| `components/collaboration-page.tsx:23` | 부서 협업 관리 | 부서별 요청함 | 2 | 부서 협업 관리 | UI 문구 · **해결(4단계)** |
| `components/dashboard-home.tsx:12` | 행사별 후속 관리 | 행사 후속 연락 | 1 | 행사별 후속 관리 현황 | UI 문구 · **해결(5단계)** |
| `components/data-management-page-v2.tsx:126` | 콘텐츠 및 자료 | 콘텐츠·자료 | 1 | 콘텐츠 및 자료 조회 | UI 문구 |
| `components/data-management-page-v2.tsx:146` | 콘텐츠 및 자료 | 콘텐츠·자료 | 1 | 콘텐츠 및 자료 등록 | UI 문구 |
| `components/event-performance-page.tsx:35` | 행사 성과 확인 & 영업 관리 | 성과 | 1 | 행사 성과 확인 &amp; 영업 관리 | UI 문구 · **해결(4단계)** |
| `components/event-performance-page.tsx:35` | 행사 성과 확인 | 행사 성과 | 1 | 행사 성과 확인 | UI 문구 · **해결(4단계)** |
| `components/event-performance-page.tsx:36` | 행사 성과 확인 | 행사 성과 | 1 | 행사 성과 확인 | UI 문구 · **해결(4단계)** |
| `components/inquiry-replies-page.tsx:42` | 고객 질문 및 요청 처리 | 문의 처리 | 1 | 고객 질문 및 요청 처리 | UI 문구 · **해결(4단계)** |
| `components/newsletter-page.tsx:98` | 정기 발송 | 콘텐츠 발송 | 1 | 정기 발송 | UI 문구 · **해결(4단계)** |
| `components/personal-content-page.tsx:57` | 정기 발송 | 콘텐츠 발송 | 1 | 정기 발송 | UI 문구 · **해결(4단계)** |
| `components/personal-mail-page.tsx:106` | 행사별 후속 관리 | 행사 후속 연락 | 1 | 행사별 후속 관리 | UI 문구 · **해결(4단계)** |
| `components/personal-mail-page.tsx:134` | 참가자 및 고객 정보 | 참가자 | 1 | 데이터 연동 대기 · 현장 질문 및 요청 등록은 참가자 및 고객 정보에서 관리합니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:153` | 행사 정보 | 행사 | 1 | 참가자 프로필·행사 정보 | UI 문구 · **해결(7단계)** |
| `components/request-modals.tsx:57` | 부서 협업 관리 | 부서별 요청함 | 1 | 부서 협업 관리에서 상세 진행 상황을 확인하세요. | UI 문구 |
| `components/sales-pipeline-page.tsx:59` | 행사 성과 확인 & 영업 관리 | 성과 | 1 | 행사 성과 확인 &amp; 영업 관리 | UI 문구 · **해결(4단계)** |
| `components/thank-you-mail-page.tsx:286` | 행사별 후속 관리 | 행사 후속 연락 | 1 | 행사별 후속 관리 | UI 문구 · **해결(4단계)** |
| `lib/dashboard-data.ts:29` | 정기 발송 | 콘텐츠 발송 | 1 | 정기 발송 대상 고객 | 프론트 예시 데이터 · **해결(5단계)** |
| `lib/data-management-data.ts:38` | 참가자 및 고객 정보 | 참가자 | 1 | 참가자 및 고객 정보 | 프론트 예시 데이터 |
| `lib/data-management-data.ts:38` | 콘텐츠 및 자료 | 콘텐츠·자료 | 1 | 콘텐츠 및 자료 | 프론트 예시 데이터 |
| `lib/personal-content-data.ts:25` | 행사 정보 | 행사 | 1 | 행사 정보 미연동 | 프론트 예시 데이터 |

## 2. 용어표 "쓰지 않는 말"

"고객"은 참가자 개인을 가리킬 때만 "참가자"로 바꾼다. "고객사"처럼 회사를 가리키는 말이면 그대로 둘지 화면별로 판단한다.

| 파일:줄 | 찾은 말 | 바꿀 말 | 횟수 | 문맥 | 구분 |
|---|---|---|---|---|---|
| `components/collaboration-page.tsx:23` | 협업 요청 | 부서 요청 | 5 | 문의 답변과 자료 전달을 위해 등록한 부서 협업 요청을 관리합니다. | UI 문구 · **일부 해결(4단계: 머리 설명만, 같은 줄 본문은 남음)** |
| `components/collaboration-page.tsx:23` | 고객 | 참가자 | 2 | 고객명, 회사, 요청 제목, 내용 검색 | UI 문구 |
| `components/data-management-page-v2.tsx:26` | 개인 맞춤 메일 | 맞춤 메일 | 2 | personalGoalDate\|개인 맞춤 메일 목표일 | UI 문구 |
| `components/data-management-page-v2.tsx:27` | 고객 | 참가자 | 2 | existingCustomer\|기존 고객 여부 | UI 문구 |
| `components/data-management-page-v2.tsx:29` | 고객 | 참가자 | 1 | linkedState\|고객 연결 상태 | UI 문구 |
| `components/data-management-page-v2.tsx:124` | 고객 | 참가자 | 1 | 통합 고객 | UI 문구 |
| `components/data-management-page-v2.tsx:144` | 고객 | 참가자 | 1 | 기존 고객 연락 기록 등록 | UI 문구 |
| `components/data-management-page-v2.tsx:146` | 고객 | 참가자 | 1 | 고객 데이터 등록 | UI 문구 |
| `components/data-management-page-v2.tsx:155` | 고객 | 참가자 | 1 | 아래 값은 입력 형식을 설명하기 위한 가상 예시이며 실제 고객 정보가 아닙니다. | UI 문구 |
| `components/data-management-page-v2.tsx:160` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 · 3영업일 기준 | UI 문구 |
| `components/data-management-page-v2.tsx:164` | 고객 | 참가자 | 1 | 고객 | UI 문구 |
| `components/event-followup-card.tsx:8` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 | UI 문구 · **해결(5단계)** |
| `components/event-followup-card.tsx:8` | 만족도 조사 | 만족도 설문 | 1 | 만족도 조사 응답 | UI 문구 · **해결(5단계)** |
| `components/event-followup-card.tsx:8` | 참석자 | 참가자 | 1 | — | UI 문구 · **해결(5단계)** |
| `components/event-performance-page.tsx:36` | 고객 | 참가자 | 1 | 행사별 참여 현황, 고객 반응 및 후속 관리 성과를 확인합니다. | UI 문구 · **해결(4단계)** |
| `components/event-performance-page.tsx:41` | 고객 | 참가자 | 1 | 참석 고객 분석 | UI 문구 |
| `components/event-performance-page.tsx:42` | 고객 | 참가자 | 1 | 고객 경험 및 만족도 | UI 문구 |
| `components/event-performance-page.tsx:43` | 고객 | 참가자 | 1 | 고객 관심사 및 수요 분석 | UI 문구 |
| `components/event-performance-page.tsx:52` | 참석자 | 참가자 | 1 | 참석자 ${event.attendedCount}명 기준 | UI 문구 |
| `components/event-performance-page.tsx:52` | 고객 | 참가자 | 1 | 실제 영업 문의 고객 | UI 문구 |
| `components/event-performance-page.tsx:56` | 고객 | 참가자 | 5 | 첫 참여 고객 | UI 문구 |
| `components/event-performance-page.tsx:59` | 고객 | 참가자 | 1 | 고객 수요 상세 분석 | UI 문구 |
| `components/event-performance-page.tsx:61` | 참석자 | 참가자 | 1 | — | UI 문구 |
| `components/event-performance-page.tsx:61` | 고객 | 참가자 | 1 | 고객 경험 및 만족도 상세 분석 | UI 문구 |
| `components/event-performance-page.tsx:63` | 고객 | 참가자 | 2 | 고객 관심사 및 수요 상세 분석 | UI 문구 |
| `components/event-performance-page.tsx:67` | 개인 맞춤 메일 | 맞춤 메일 | 3 | 개인 맞춤 메일 | UI 문구 |
| `components/inquiry-replies-page.tsx:42` | 고객 | 참가자 | 3 | 고객의 질문과 자료 요청을 확인하고 답변 및 부서 협업을 관리합니다. | UI 문구 · **일부 해결(4단계: 머리 설명만, 같은 줄 본문은 남음)** |
| `components/newsletter-page.tsx:99` | 고객 | 참가자 | 1 | 고객에게 발송할 뉴스레터를 작성하고 예약 및 발송 상태를 관리합니다. | UI 문구 · **해결(4단계)** |
| `components/newsletter-page.tsx:113` | 고객 | 참가자 | 1 | 전체 수신 동의 고객 | UI 문구 |
| `components/newsletter-page.tsx:122` | 고객 | 참가자 | 1 | 전체 수신 동의 고객 | UI 문구 |
| `components/newsletter-page.tsx:135` | 고객 | 참가자 | 1 | 고객 관심 주제 | UI 문구 |
| `components/people-registration-card.tsx:96` | 고객 | 참가자 | 1 | 기존 고객 연락 기록 등록 | UI 문구 |
| `components/people-registration-card.tsx:110` | 고객 | 참가자 | 1 | 고객 데이터 등록 | UI 문구 |
| `components/personal-content-page.tsx:52` | 고객 | 참가자 | 1 | — | UI 문구 |
| `components/personal-content-page.tsx:57` | 개인 맞춤 콘텐츠 | 맞춤 콘텐츠 | 1 | 개인 맞춤 콘텐츠 | UI 문구 · **해결(4단계)** |
| `components/personal-content-page.tsx:58` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 발행 콘텐츠에 적합한 고객을 추천하고 개인 맞춤 메일을 전달합니다. | UI 문구 · **해결(4단계)** |
| `components/personal-content-page.tsx:58` | 개인 맞춤 콘텐츠 | 맞춤 콘텐츠 | 1 | 개인 맞춤 콘텐츠 | UI 문구 · **해결(4단계)** |
| `components/personal-content-page.tsx:58` | 고객 | 참가자 | 1 | 발행 콘텐츠에 적합한 고객을 추천하고 개인 맞춤 메일을 전달합니다. | UI 문구 · **해결(4단계)** |
| `components/personal-content-page.tsx:60` | 고객 | 참가자 | 1 | 모든 글의 추천을 합친 숫자입니다. 한 사람이 여러 글에 추천될 수 있어 고객 수는 따로  | UI 문구 |
| `components/personal-content-page.tsx:61` | 고객 | 참가자 | 2 | 기존 발행 콘텐츠를 기준으로 추천 고객과 후속 문안을 관리합니다. | UI 문구 |
| `components/personal-content-page.tsx:72` | 고객 | 참가자 | 5 | 조건에 맞는 추천 고객이 없습니다. | UI 문구 |
| `components/personal-content-page.tsx:74` | 고객 | 참가자 | 3 | 고객 기본 정보 | UI 문구 |
| `components/personal-mail-page.tsx:106` | 개인 맞춤 메일 | 맞춤 메일 | 2 | 개인 맞춤 메일 | UI 문구 · **해결(4단계)** |
| `components/personal-mail-page.tsx:107` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 고객별 개인 맞춤 메일 상태를 기준으로 집계합니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:107` | 고객 | 참가자 | 1 | 고객별 개인 맞춤 메일 상태를 기준으로 집계합니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:108` | 참석자 | 참가자 | 1 | 전체 참석자 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:109` | 고객 | 참가자 | 1 | — | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:110` | 고객 | 참가자 | 1 | — | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:111` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 고객을 선택하면 개인 맞춤 메일 초안을 작성하고 검토할 수 있습니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:111` | 고객 | 참가자 | 4 | 고객별 메일 작성 및 검토 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:113` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 선택한 행사에 발송된 개인 맞춤 메일이 없습니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:122` | 고객 | 참가자 | 1 | 고객 목록 보기 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:149` | 고객 질문 | 문의 | 1 | 고객 질문 및 요청 반영 현황 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:149` | 고객 | 참가자 | 1 | 고객이 남긴 질문과 요청의 분석 결과 및 현재 메일의 반영 여부를 확인합니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:153` | 고객 | 참가자 | 3 | 이전 고객 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:179` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 발송 이력 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:179` | 만족도 조사 | 만족도 설문 | 1 | 만족도 조사 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:188` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 발송 대상 편집 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:188` | 참석자 | 참가자 | 2 | 참석자 추가 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:191` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 발송 이력 | UI 문구 · **해결(7단계)** |
| `components/request-modals.tsx:16` | 고객 | 참가자 | 2 | 고객 ID | UI 문구 |
| `components/request-modals.tsx:47` | 고객 | 참가자 | 1 | 고객 프로필 | UI 문구 |
| `components/request-modals.tsx:59` | 협업 요청 | 부서 요청 | 1 | 부서 협업 요청 | UI 문구 |
| `components/request-modals.tsx:71` | 고객 | 참가자 | 1 | 고객명 * | UI 문구 |
| `components/request-modals.tsx:88` | 협업 요청 | 부서 요청 | 1 | 협업 요청 | UI 문구 |
| `components/request-modals.tsx:93` | 협업 요청 | 부서 요청 | 2 | 부서 협업 요청 | UI 문구 |
| `components/sales-pipeline-page.tsx:15` | 고객 | 참가자 | 3 | 고객 상세 정보 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:21` | 고객 | 참가자 | 1 | 고객 문의 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:28` | 고객 | 참가자 | 1 | 고객 관심사 및 요구사항이 확인되지 않았습니다. | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:29` | 고객 | 참가자 | 3 | 1. 고객 기본 정보 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:37` | 고객 | 참가자 | 1 | — | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:47` | 고객 질문 | 문의 | 1 | 고객 질문 및 요청 원문 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:47` | 고객 | 참가자 | 10 | 고객 기본 정보 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:53` | 고객 | 참가자 | 3 | 실제 근거가 있는 고객만 검토 대상으로 등록합니다. | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:59` | 고객 | 참가자 | 3 | 영업 후보를 발굴하고 고객 정보를 검토하여 영업팀에 전달합니다. | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/survey-form.tsx:54` | 만족도 조사 | 만족도 설문 | 1 | 이음러닝 \| 행사 만족도 조사 | UI 문구 |
| `components/survey-management-modal.tsx:127` | 만족도 조사 | 만족도 설문 | 1 | 만족도 조사 관리 | UI 문구 · **해결(6-4)** |
| `components/survey-management-modal.tsx:127` | 참석자 | 참가자 | 1 | 전체 참석자 | UI 문구 · **해결(6-4)** |
| `components/survey-management-page.tsx:17` | 만족도 조사 | 만족도 설문 | 1 | 만족도 조사 | UI 문구 |
| `components/thank-you-mail-page.tsx:210` | 참석자 | 참가자 | 1 | 감사 메일 초안이 만들어진 참석자가 기본 대상입니다. 제외할 사람은 대상 편집에서 체크를  | UI 문구 · **해결(6-3)** |
| `components/thank-you-mail-page.tsx:212` | 만족도 조사 | 만족도 설문 | 2 | 만족도 조사 연동 현황 | UI 문구 · **해결(6-3)** |
| `components/thank-you-mail-page.tsx:212` | 참석자 | 참가자 | 1 | 행사 당일 이메일을 적어 설문에 응답한 참석자는 설문 요청 문단이 빠진 초안으로 만들어집니 | UI 문구 · **해결(6-3)** |
| `components/thank-you-mail-page.tsx:287` | 참석자 | 참가자 | 1 | 행사 참석자에게 감사 인사와 행사 관련 안내를 전달합니다. | UI 문구 · **해결(4단계)** |
| `components/thank-you-mail-page.tsx:393` | 참석자 | 참가자 | 2 | 참석자 추가 | UI 문구 · **해결(6-3)** |
| `lib/dashboard-data.ts:27` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 발송 | 프론트 예시 데이터 · **해결(5단계)** |
| `lib/dashboard-data.ts:28` | 고객 | 참가자 | 1 | 고객 문의 추가 답변 기한 | 프론트 예시 데이터 · **해결(5단계)** |
| `lib/dashboard-data.ts:29` | 개인 맞춤 콘텐츠 | 맞춤 콘텐츠 | 1 | 개인 맞춤 콘텐츠 발송 | 프론트 예시 데이터 · **해결(5단계)** |
| `lib/dashboard-data.ts:29` | 고객 | 참가자 | 1 | 정기 발송 대상 고객 | 프론트 예시 데이터 · **해결(5단계)** |
| `lib/personal-content-data.ts:25` | 고객 | 참가자 | 1 | 고객 프로필 · 기존 연락 | 프론트 예시 데이터 |
| `lib/request-data.ts:5` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 회신 | 프론트 예시 데이터 |
| `lib/request-data.ts:5` | 개인 맞춤 콘텐츠 | 맞춤 콘텐츠 | 1 | 개인 맞춤 콘텐츠 회신 | 프론트 예시 데이터 |
| `lib/request-data.ts:29` | 협업 요청 | 부서 요청 | 1 | 협업 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:45` | 고객 | 참가자 | 1 | 고객지원팀 | 프론트 예시 데이터 |
| `lib/request-data.ts:46` | 개인 맞춤 메일 | 맞춤 메일 | 1 | 개인 맞춤 메일 회신 | 프론트 예시 데이터 |
| `lib/request-data.ts:46` | 개인 맞춤 콘텐츠 | 맞춤 콘텐츠 | 1 | 개인 맞춤 콘텐츠 회신 | 프론트 예시 데이터 |
| `lib/request-data.ts:56` | 고객 | 참가자 | 2 | 예시 고객 01 | 프론트 예시 데이터 |
| `lib/request-data.ts:57` | 고객 | 참가자 | 2 | 예시 고객 02 | 프론트 예시 데이터 |
| `lib/request-data.ts:58` | 고객 | 참가자 | 2 | 예시 고객 03 | 프론트 예시 데이터 |
| `lib/request-data.ts:59` | 고객 | 참가자 | 2 | 예시 고객 04 | 프론트 예시 데이터 |
| `lib/request-data.ts:60` | 개인 맞춤 메일 | 맞춤 메일 | 2 | 개인 맞춤 메일 회신 | 프론트 예시 데이터 |
| `lib/request-data.ts:60` | 고객 | 참가자 | 2 | 예시 고객 05 | 프론트 예시 데이터 |
| `lib/request-data.ts:64` | 협업 요청 | 부서 요청 | 1 | 협업 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:64` | 고객 | 참가자 | 3 | 예시 고객 02 | 프론트 예시 데이터 |
| `lib/request-data.ts:65` | 고객 | 참가자 | 1 | 예시 고객 03 | 프론트 예시 데이터 |
| `lib/sales-data.ts:36` | 고객 | 참가자 | 2 | 고객이 "${sourceText}"라고 문의했으며 ${typeText} 관련 관심과 확인  | 프론트 예시 데이터 |
| `lib/sales-data.ts:45` | 고객 | 참가자 | 1 | 고객 문의 자동 분석 | 프론트 예시 데이터 |
| `lib/thank-you-mail-data.ts:59` | 참석자 | 참가자 | 1 | 참석자 ${String(index + 1).padStart(2, "0")} | 프론트 예시 데이터 |
| `lib/thank-you-mail-data.ts:73` | 만족도 조사 | 만족도 설문 | 1 | 더 유익한 행사를 준비할 수 있도록 만족도 조사에 참여해 주시면 감사하겠습니다.\n\n이미 | 프론트 예시 데이터 |
| `lib/thank-you-mail-data.ts:74` | 만족도 조사 | 만족도 설문 | 1 | 더 유익한 행사를 준비할 수 있도록 만족도 조사에 참여해 주시면 감사하겠습니다.\n\n이미 | 프론트 예시 데이터 |
| `lib/thank-you-mail-data.ts:75` | 만족도 조사 | 만족도 설문 | 1 | 더 유익한 행사를 준비할 수 있도록 만족도 조사에 참여해 주시면 감사하겠습니다.\n\n이미 | 프론트 예시 데이터 |

## 3. "요청" (확인 필요)

용어표에서 참가자가 남긴 "요청"은 "문의"로 쓰기로 했다. 하지만 "자료 요청"·"요청 제목"처럼 부서 요청이나 자료 전달을 가리키는 경우도 많아서 하나씩 확인해야 한다. "부서 요청"·"요청함"은 맞는 말이라 제외했다.

| 파일:줄 | 찾은 말 | 바꿀 말 | 횟수 | 문맥 | 구분 |
|---|---|---|---|---|---|
| `app/survey/[token]/page.tsx:7` | 요청 | 문의 (확인 필요) | 1 | 주소를 확인하거나 담당자에게 새 링크를 요청해 주세요. | UI 문구 |
| `components/collaboration-page.tsx:23` | 요청 | 문의 (확인 필요) | 2 | 고객명, 회사, 요청 제목, 내용 검색 | UI 문구 |
| `components/data-management-page-v2.tsx:35` | 요청 | 문의 (확인 필요) | 1 | 자료 요청 없음 | UI 문구 |
| `components/inquiry-replies-page.tsx:42` | 요청 | 문의 (확인 필요) | 3 | 고객의 질문과 자료 요청을 확인하고 답변 및 부서 협업을 관리합니다. | UI 문구 · **일부 해결(4단계: 머리 설명만, 같은 줄 본문은 남음)** |
| `components/personal-mail-page.tsx:134` | 요청 | 문의 (확인 필요) | 3 | 현장 추가 질문 및 요청 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:146` | 요청 | 문의 (확인 필요) | 3 | 요청은 언급되었지만 요청 자료가 현재 첨부되지 않았습니다. | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:148` | 요청 | 문의 (확인 필요) | 1 | 확인 가능한 질문 및 요청 없음 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:149` | 요청 | 문의 (확인 필요) | 2 | 고객 질문 및 요청 반영 현황 | UI 문구 · **해결(7단계)** |
| `components/personal-mail-page.tsx:179` | 요청 | 문의 (확인 필요) | 1 | 미해결 질문 및 요청 | UI 문구 |
| `components/request-modals.tsx:26` | 요청 | 문의 (확인 필요) | 2 | 요청 대기 | UI 문구 |
| `components/request-modals.tsx:57` | 요청 | 문의 (확인 필요) | 2 | 질문 및 요청 유형 | UI 문구 |
| `components/request-modals.tsx:93` | 요청 | 문의 (확인 필요) | 1 | 부서별 요청 내용 | UI 문구 |
| `components/sales-pipeline-page.tsx:29` | 요청 | 문의 (확인 필요) | 2 | 6. 미처리 요청 사항 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:47` | 요청 | 문의 (확인 필요) | 1 | 고객 질문 및 요청 원문 | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:53` | 요청 | 문의 (확인 필요) | 1 | 고객의 실제 문의 또는 요청 내용을 입력하세요. | UI 문구 · **해결(영업 관리 화면 삭제)** |
| `components/thank-you-mail-page.tsx:210` | 요청 | 문의 (확인 필요) | 1 | 설문 요청 포함 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `components/thank-you-mail-page.tsx:212` | 요청 | 문의 (확인 필요) | 3 | 설문 요청 포함 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `components/thank-you-mail-page.tsx:218` | 요청 | 문의 (확인 필요) | 1 | 설문 요청 포함 대상 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `components/thank-you-mail-page.tsx:277` | 요청 | 문의 (확인 필요) | 1 | 설문 요청 문단 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `components/thank-you-mail-page.tsx:350` | 요청 | 문의 (확인 필요) | 2 | 설문 요청 포함 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `components/thank-you-mail-page.tsx:393` | 요청 | 문의 (확인 필요) | 2 | 설문 요청 포함 | UI 문구 · **유지(6-3): "설문 요청"은 만족도 설문 요청이라 문의가 아님** |
| `lib/api.ts:11` | 요청 | 문의 (확인 필요) | 1 | — | 프론트 예시 데이터 |
| `lib/api.ts:23` | 요청 | 문의 (확인 필요) | 1 | — | 프론트 예시 데이터 |
| `lib/personal-content-data.ts:12` | 요청 | 문의 (확인 필요) | 1 | 문의·상담·자료 요청 | 프론트 예시 데이터 |
| `lib/personal-content-data.ts:27` | 요청 | 문의 (확인 필요) | 1 | 이전에 남긴 문의·요청 내용과 ${publication.topic} 주제가 직접 연결되어  | 프론트 예시 데이터 |
| `lib/personal-content-data.ts:30` | 요청 | 문의 (확인 필요) | 1 | 이전에 문의·요청해 주신 내용과 관련하여 참고하실 수 있는 글을 공유드립니다. | 프론트 예시 데이터 |
| `lib/request-data.ts:5` | 요청 | 문의 (확인 필요) | 1 | 현장 자료 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:7` | 요청 | 문의 (확인 필요) | 1 | 영업 관련 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:29` | 요청 | 문의 (확인 필요) | 1 | 추가 확인 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:46` | 요청 | 문의 (확인 필요) | 1 | 현장 자료 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:48` | 요청 | 문의 (확인 필요) | 1 | 영업 관련 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:50` | 요청 | 문의 (확인 필요) | 1 | 요청 대기 | 프론트 예시 데이터 |
| `lib/request-data.ts:57` | 요청 | 문의 (확인 필요) | 1 | 교육운영팀과 기술개발팀에 실습 환경 확인 요청을 등록했습니다. | 프론트 예시 데이터 |
| `lib/request-data.ts:58` | 요청 | 문의 (확인 필요) | 2 | 현장 자료 요청 | 프론트 예시 데이터 |
| `lib/request-data.ts:60` | 요청 | 문의 (확인 필요) | 2 | 개인 맞춤 메일에 회신하여 도입 관련 상담을 요청했습니다. | 프론트 예시 데이터 |
| `lib/request-data.ts:64` | 요청 | 문의 (확인 필요) | 2 | 요청 전달 | 프론트 예시 데이터 |
| `lib/sales-data.ts:36` | 요청 | 문의 (확인 필요) | 1 | 고객이 "${sourceText}"라고 문의했으며 ${typeText} 관련 관심과 확인  | 프론트 예시 데이터 |

## 4. 화면 영어 문구 (2-2 하단 규칙)

| 파일:줄 | 문구 |
|---|---|
| `components/collaboration-page.tsx:23` | `TEAM COLLABORATION` · **해결(4단계)** |
| `components/dashboard-home.tsx:12` | `MARKETING OPERATIONS` · **해결(5단계)** |
| `components/data-management-page-v2.tsx:122` | `DATA MANAGEMENT` · **해결(4단계)** |
| `components/data-management-page-v2.tsx:162` | `UNKNOWN` |
| `components/event-performance-page.tsx:36` | `EVENT PERFORMANCE` · **해결(4단계)** |
| `components/event-performance-page.tsx:65` | `EVENT PERFORMANCE ANALYSIS` |
| `components/inquiry-replies-page.tsx:42` | `INQUIRY RESPONSES` · **해결(4단계)** |
| `components/newsletter-page.tsx:99` | `NEWSLETTER` · **해결(4단계)** |
| `components/newsletter-page.tsx:135` | `NEWSLETTER AUDIENCE` |
| `components/newsletter-page.tsx:137` | `PUBLICATIONS` |
| `components/newsletter-page.tsx:139` | `CUSTOM LINK` |
| `components/newsletter-page.tsx:141` | `FINAL MAIL PREVIEW` |
| `components/personal-content-page.tsx:58` | `PERSONALIZED CONTENT` · **해결(4단계)** |
| `components/personal-mail-page.tsx:106` | `PERSONAL FOLLOW-UP` · **해결(4단계)** |
| `components/personal-mail-page.tsx:175` | `ATTENDANCE HISTORY` · **해결(7단계)** |
| `components/personal-mail-page.tsx:188` | `PERSONAL RECIPIENTS` · **해결(7단계)** |
| `components/personal-mail-page.tsx:191` | `PERSONAL MAIL HISTORY` · **해결(7단계)** |
| `components/request-modals.tsx:16` | `CUSTOMER PROFILE` |
| `components/request-modals.tsx:47` | `COLLABORATION DETAIL` |
| `components/request-modals.tsx:47` | `INQUIRY DETAIL` |
| `components/request-modals.tsx:71` | `NEW INQUIRY` |
| `components/request-modals.tsx:93` | `TEAM COLLABORATION` |
| `components/sales-pipeline-page.tsx:15` | `CUSTOMER PROFILE` · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:37` | `REPORT PREVIEW · INTERNAL` · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:47` | `SALES CANDIDATE DETAIL` · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:47` | `CONFIRMATION` · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:53` | `DIRECT REGISTRATION` · **해결(영업 관리 화면 삭제)** |
| `components/sales-pipeline-page.tsx:59` | `SALES PIPELINE` · **해결(4단계)** |
| `components/survey-management-modal.tsx:127` | `SURVEY MANAGEMENT` · **해결(6-4)** |
| `components/survey-management-modal.tsx:138` | `SURVEY RESPONSE` · **해결(6-4)** |
| `components/survey-management-page.tsx:17` | `DATA MANAGEMENT` |
| `components/thank-you-mail-page.tsx:287` | `FOLLOW-UP MAIL` · **해결(4단계)** |
| `components/thank-you-mail-page.tsx:393` | `RECIPIENTS` · **해결(6-3)** |

`UNKNOWN`처럼 화면에 보이지 않는 내부 값일 수 있는 것도 들어 있다. 수정 전에 실제로 화면에 나오는지 확인한다.

## 5. 백엔드 데이터 값 · API 필드명 (프론트만 고치면 안 됨)

### 5-1. 백엔드·원본 데이터와 같은 문자열

| 파일:줄 | 찾은 말 | 바꿀 말 | 횟수 | 문맥 | 구분 |
|---|---|---|---|---|---|
| `lib/data-management-data.ts:38` | 행사 정보 | 행사 | 1 | 행사 정보 | 백엔드 데이터 값 |
| `lib/newsletter-data.ts:56` | 고객 | 참가자 | 1 | 고객 문의 분류를 자동화할 때의 검수 절차 | 백엔드 데이터 값 |
| `lib/personal-content-data.ts:25` | 요청 | 문의 (확인 필요) | 1 | 문의 및 요청 | 백엔드 데이터 값 |
| `lib/sales-data.ts:13` | 요청 | 문의 (확인 필요) | 3 | 서비스 자료 요청 | 백엔드 데이터 값 |

### 5-2. API 필드명

API 응답의 키 이름이다. 화면 문구가 아니므로 바꾸려면 백엔드와 함께 바꾼다. 지금은 그대로 둔다.

| 프론트 위치 | 필드 | 백엔드 위치 | 비고 |
|---|---|---|---|
| `lib/personal-mail-api.ts` `AnswerBranch`·`PersonalEvidence` | `branch: "ARTICLE"`, `article`, `articleReason` | `backend/app/personal_mail.py` `_recipient` | "아티클" → 발행 글. 화면에는 갈래 코드 대신 `branchLabel`(답변 방식)만 보임. 7단계에서 파일이 바뀜 |
| `lib/personal-content-data.ts:8` | `customer` | `backend/app/personal_content.py:101` | 고객 → 참가자 |
| `lib/data-management-data.ts:6` | `customers` | — | 프론트 타입 이름. API와 연결돼 있는지 확인 필요 |
| `lib/dashboard-data.ts:6` | `attendees` | — | 참석자 수(예시 데이터). 이름은 유지해도 무방 |

`branchLabel` 같은 백엔드 생성 문구는 `backend/app/*.py` 안에 있어서 이번 검색 범위에서 빠졌다. 백엔드 용어를 정리할 때 따로 찾는다.

## 6. 감사 메일 화면에서 정한 이름 (6-1~6-4f, 6-5에 정리)

줄 번호는 6-5 시점 기준. "DESIGN_RULES"는 `frontend/DESIGN_RULES.md` 에 이미 적혀 있는지다.

### 6-1. 이름 목록

| 쓰는 말 | 예전 이름 | 쓰는 곳 | DESIGN_RULES |
|---|---|---|---|
| 동기화 (버튼) · "MM.DD HH:MM 동기화됨" · "아직 동기화 안 함" · 결과 "동기화 완료 · 새 응답 N건 / 새 응답 없음" | 응답 새로 가져오기, 응답을 새로 가져왔어요 | `components/survey-sync-box.tsx:35,39,61,63`, `components/thank-you-mail-page.tsx:306,430` | 5장 버튼 예시에 있음 |
| 기본 문안 복원 (텍스트 버튼) · "기본 문안으로 복원할까요?" | 기본 문안으로 되돌리기 | `components/thank-you-mail-page.tsx:493` | 5장 버튼 예시에 있음 |
| 예약 발송 (주요 버튼) · "예약 발송을 걸었어요 / 취소했어요" · 확인창 "감사 메일 예약 발송" | 예약 발송 승인 | `components/thank-you-mail-page.tsx:378,396,505,514,816` | 5장 버튼 예시에 있음 (지금 발송과 짝) |
| 참석 명단 수정 (대상 편집 버튼 · 업로드 창 제목) | 명단 수정 (7caf1fa) | `components/thank-you-mail-page.tsx:760,854` | 2-2 용어표에 추가 · **해결(6-5)** |
| 설문 요청 포함 / 설문 요청 미포함 (받는 사람 구분, 미리보기 묶음) | — (6-3에서 "설문 요청"은 유지로 정리) | `components/thank-you-mail-page.tsx:425,854`, `components/thank-you-mail-preview.tsx:151-154` | 2-2 용어표에 추가 · **해결(6-5)** |
| 업로드 (참석 명단 업로드 · 만족도 설문 응답 업로드 · 파일 업로드) | 올리기, 참석 명단 올리기, 응답 파일 업로드(→ 파일 업로드, 6-5) | `components/thank-you-mail-page.tsx:448-461,760`, `components/survey-sync-box.tsx:38,43,75` | 2-2 용어표에 있음 |
| 만족도 설문 관리 (창 제목 · 여는 버튼) | 만족도 조사 관리 | `components/survey-management-modal.tsx:120`, `components/thank-you-mail-page.tsx:432,481` | 2-2 "만족도 설문"은 있음, 창 이름은 없음 |
| 발송 시뮬레이션 배지 (화면 머리) | — | `components/thank-you-mail-page.tsx:577`, `components/status-text.tsx` `SimulationBadge` | 7장에 있음 |
| 연결 시뮬레이션 배지 (응답 시트 연결) | — | `components/survey-sync-box.tsx:17` | 7장에 있음 |
| 감사 메일 작성 대기 (홈 처리 대기 줄, 6-5 추가) | — | `components/dashboard-home.tsx` `TASK_LABEL_OVERRIDE` | 상태 문구 "작성 대기"(warning)만 있음 |

### 6-2. DESIGN_RULES 와 어긋나거나 확인할 곳

| 곳 | 내용 | 제안 |
|---|---|---|
| 2-2 용어표 | "참석 명단 수정", "설문 요청 포함/미포함" 이 없었음 | **해결(6-5)**: 용어표에 추가 (참석 명단 수정은 창 제목·버튼 같은 이름, 쓰지 않는 말: 명단 수정) |
| `components/thank-you-mail-page.tsx:43`, `:306` | 버튼은 [동기화]인데 안내 문구는 "응답을 새로 가져왔어요", "응답을 가져와 주세요" | **해결(6-5)**: "동기화 완료 · 새 응답 N건"(없으면 "새 응답 없음"), "[동기화]를 눌러 주세요" |
| `components/survey-sync-box.tsx:38,43` vs `:75` | 같은 동작(응답 파일 업로드 창 열기)이 한 줄 모양에서는 "파일 업로드", 넓은 모양에서는 "응답 파일 업로드" | **해결(6-5)**: "파일 업로드"로 통일 |
| `components/thank-you-mail-page.tsx:29` | 단계 표시는 "명단 업로드", 버튼·창 제목은 "참석 명단 업로드" | 단계 칸이 좁아 줄인 것으로 보임. 유지 여부 확인 |
| 코드 주석 `thank-you-mail-page.tsx:40,157,187`, `lib/thanks-api.ts:108`, `survey-management-modal.tsx:14` | "가져오기" (화면에는 안 보임) | 화면 문구가 아니라 그대로 둠 |

## 7. 맞춤 메일 화면에서 정한 이름 (7단계, 2026-11-30)

DESIGN_RULES 2-2 용어표에 같이 넣었다. 자세한 규칙은 [personal-mail.md](personal-mail.md).

| 쓰는 말 | 예전 이름 | 쓰는 곳 |
|---|---|---|
| 중요 (사람 목록 ★·칩, 메일 칸 배지, Metric, 대상 편집 칸) / 선택 승인 ([선택 승인 n건]) | 개별 승인 / 일괄 승인 (12/01), 한 통씩 승인 / 묶음 승인 (CSV `approval` 값, 화면에 그대로 보였음) | `components/personal-mail-page.tsx`, `backend/app/personal_mail.py` |
| 답변 방식 (선택 상자, 근거 상자 배지): 담당자 연결 / 글 안내 / 관심 글 추천 ("영업 전달" 태그·"영업 전달만" 필터는 11/30 삭제, 부서 기본값 영업팀으로 구분) | 갈래 (`branch`), 고객 질문 분류, 영업 담당 상담·담당자 확인 후 답변(→ 담당자 연결), 발행 글로 답변(→ 글 안내), 관심 주제 글 추천(→ 관심 글 추천) (11/30) | `components/personal-mail-page.tsx`, `lib/personal-mail-data.ts` `branchFilters`, `backend/app/personal_mail.py` `BRANCH_LABEL` |
| 이 메일의 근거 | 분석 근거, 고객 질문 및 요청 반영 현황 | `components/personal-mail-page.tsx` `Evidence` |
| 재승인 필요 (배지·목록 상태, 개수: 감사 메일 "명" / 맞춤 메일 "건") / "승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요" (카드 안내) | 재승인, 다시 승인 필요, 승인 무효, 승인이 무효가 된 사람, 다시 승인이 필요해요 (11/30) |
| 감사 메일 초안 개수 "n명분" | 초안 n통, 초안 n건 (11/30, 감사 메일 화면 단위는 "명") | 맞춤 메일 사람 목록·메일 칸·머리 카드, 감사 메일 머리 카드·대상 편집 창·미리보기·안내 문구 |
| 중요 배지 옆 이유: 대표·임원 / 설문 연락 요청 | — | 맞춤 메일 메일 칸 (`approvalTags`) |
| ○○팀 요청함에 보내기 | — | 근거 상자 담당자 연결 줄 |
| 초안 복원 · 예약 취소 · 승인 후 다음 | 초안 재작성, 선택 대상 초안 생성 (삭제) | 메일 칸 아래 버튼, 발송 바 |
| 발송 제외 / 다시 포함 | 제외 / 포함 | 메일 칸 아래 버튼, 사람 상태 배지 (11/30) |
| 승인 취소 (화면마다 뜻이 다름) | — | 감사 메일 = 예약·승인을 함께 취소 / 맞춤 메일 = 한 사람 승인만 해제 (예약은 [예약 취소]). 맞춤 메일 [승인 취소 n건] = 발송 예정 전 승인 완료 전체(중요 포함) 해제 |
| 단위 "건" (승인 n / m건, 선택 승인 n건, 승인 취소 n건, 확인창) | 통 | 맞춤 메일 화면 전체 (11/30) |
| 행사 참석 이력 (창 제목) · 누적 행사 참석 n회 › | `ATTENDANCE HISTORY` | 근거 상자, 참석 이력 창 |
