# 맞춤 메일 화면 (`/follow-up/personal-mail`)

담당: 나혜 · 행사 뒤 질문·설문 응답이 있는 참가자에게 보낼 맞춤 메일을 확인하고 승인·발송(시뮬레이션)합니다.
초안 문장은 소민 님 `backend/custom_mail` 규칙(`build_mails.py`)으로 DB 기준으로 만들어 둔 `custom_mail_rows` 표를 그대로 씁니다 (초안 규칙은 [custom-mail.md](custom-mail.md)).
CSV는 옵션 없이 `python backend/custom_mail/build_mails.py`로 만듭니다. `--include-drafts`는 검수 전 답변을 미리 보는 용도(시연·발송용 아님)입니다.

## 하는 일

- 행사마다 맞춤 메일 받는 사람을 보여 주고, 사람마다 **이 메일의 근거**(남긴 질문·연락 기록·설문 응답·참석 이력·답한 방법·담당자)와 초안을 나란히 봅니다.
- 제목·본문을 직접 고치고, 한 건씩 승인하거나 목록에서 골라 선택 승인한 뒤 승인된 메일만 지금 발송·예약 발송합니다.
- **실제 메일은 보내지 않고 상태만 기록합니다** (화면 머리의 "발송 시뮬레이션" 배지).

## 입력·출력

| 구분 | 곳 | 내용 |
|---|---|---|
| 초안 | `custom_mail_rows` 표 (`backend/custom_mail/generate.py`) | 제목·본문·답변 방식(`branch`)·승인 방식(`approval`)·추천 글·담당자·약속 날짜·경고. 이 화면은 고치지 않음 |
| 받는 사람 | DB `participation` (`attended='Y'`) + `event_uploads` | 감사 메일에서 업로드한 참석 명단 |
| 근거 | DB `participation`·`interactions`·`surveys`·`contents` | 아래 "근거 데이터" |
| 상태 | DB `personal_mail_drafts` (새 표) | 승인·제외·직접 고친 제목/본문·요청함 연결·예약·발송 |

`personal_mail_drafts`는 서버 시작 때 `backend/db/event_data.py` `ensure_schema`가 만듭니다 (`backend/db/schema.sql` 맨 끝). `load.py`는 이 표를 비우지 않고, DB 기준본(`ieum_demo_base.db`)에는 없습니다.

| 열 | 뜻 |
|---|---|
| `event_id`, `email` | 기본 키 (이메일은 소문자) |
| `status` | `review` / `scheduled` / `sent`. 읽을 때 `scheduled_at`이 지났으면 발송으로 봄 |
| `approved`, `approved_by`, `approved_at`, `approved_hash` | 승인 여부·승인한 사람(`backend/app/users.py` `current_user_name()`)·시각·승인 당시 제목+본문 hash |
| `excluded` | 제외 |
| `subject_edited`, `body_edited` | 직접 고친 제목·본문 (NULL이면 CSV 원본) |
| `request_send`, `request_dept`, `request_due` | 부서 요청함에 보낼지·부서·기한 (NULL이면 기본값) |
| `scheduled_at`, `sent_at`, `updated_at` | 예약 시각, 지금 발송 시각, 마지막 변경 |

행은 처음 승인·제외·편집·요청함 저장을 할 때 만듭니다. 행이 없으면 "검토 대기 · 승인 안 함"입니다.

## 규칙

### 받는 사람

- 참석 명단(감사 메일에서 업로드) ⋈ CSV를 **행사 + 이메일**로 짝짓습니다. 답변 방식 `THANKS_ONLY`(감사 메일만)는 뺍니다.
- 행사 전(행사일 > 기준일) → **행사 전**, 참석 명단 업로드 기록이 없음 → **작성 대기** (CSV에 초안이 있어도 보여 주지 않음).
- 명단엔 있는데 CSV에 없는 사람은 목록에서 빼고 개수만 `unmatchedCount`로 내려 줍니다. 화면 안내 줄: "참석 명단 n명 중 질문·설문 응답이 있는 m명에게 맞춤 메일을 써요. 나머지는 감사 메일만 받아요."

### 중요 · 선택 승인

- CSV `approval`이 `한 통씩 승인`이면 **중요**(API `approvalType: "individual"`), 나머지(`묶음 승인`)는 `"bulk"`. 이 값은 `backend/pre_question/plan_followups.py`가 정합니다 (대표·임원 직함 `EXEC_TITLES`, 설문 연락 희망). 화면에는 "개별 승인/일괄 승인"이라는 말을 쓰지 않고 "중요"만 표시합니다.
- 중요 이유는 같은 `EXEC_TITLES`(import)로 직함을 보고, 설문 Q7 연락 희망과 함께 "대표·임원 직함(전무)", "설문에서 연락을 원함"처럼 보여 줍니다.
- 승인은 중요 여부와 상관없이 같습니다. [승인 후 다음]은 한 건씩, **[선택 승인 n건]**은 목록 체크박스로 고른 사람 중 검토 대기(재승인 필요 포함, 제외 아님)만 승인합니다 (`approve-selected`, 나머지는 건너뛰고 `result.skipped`).
- **승인 취소**: 승인한 사람(발송 전)은 [승인 후 다음] 자리에 [승인 취소]가 떠서 그 사람 승인만 풉니다. 아래 바의 **[승인 취소 n건]**은 아직 발송 예정이 아닌 승인 완료 전체(중요 포함)를 풉니다 (`unapprove-all`). 감사 메일의 [승인 취소](예약·승인 함께 취소)와 뜻이 다릅니다. 예약은 [예약 취소]로 따로 풉니다.
- **재승인 필요**: 승인한 뒤 제목·본문이 바뀌면(직접 편집, 또는 CSV가 다시 만들어짐) 승인 당시 hash와 달라져 승인이 무효가 됩니다. 사람 목록 배지는 "재승인 필요", 메일 칸·머리 카드 맨 위에 "승인 뒤 내용이 바뀌었어요. 다시 확인하고 승인해 주세요" 안내가 뜨고(카드 안 맨 위에 고정, 감사 메일 info-banner와 같음), 승인 수에서 빠집니다. [초안 복원]으로 승인 때 내용과 같아지면 승인이 다시 유효해집니다.
- [발송 제외]하면 승인이 풀리고 목록·메일 칸에 "발송 제외" 상태가 보입니다 (감사 메일은 그대로 감). [다시 포함]하면 다시 승인해야 합니다.

### 상태

| 대상 | 상태 | 조건 |
|---|---|---|
| 행사 | 행사 전 | 행사일 > 기준일 |
| 행사 | 작성 대기 | 참석 명단 업로드 없음 |
| 행사 | 검토 대기 | 제외하지 않은 사람 중 안 보낸 사람이 있음 (일부만 보낸 행사 포함) |
| 행사 | 발송 예정 | 안 보낸 사람이 모두 예약됨 |
| 행사 | 발송 완료 | 제외하지 않은 사람 모두 발송 |
| 사람 | 검토 대기 / 승인 완료 / 재승인 필요 / 발송 예정 / 발송 완료 / 발송 제외 | |

### 발송 기한

- 행사 다음 날부터 **영업일 5일째 23:59** = 기한 (REQ-A16, 12/2 7 → 5영업일). 영업일 3일째 목표가 지나면 화면에 '발송 늦음'(주의), 5일째 기한이 지나면 '기한 지남'(경고). 영업일 = 주말과 `backend/config/org.json` `deadline.holidays`를 뺀 날 (문의 처리와 같은 `backend/inquiry/rules.py add_business_days`). 예: 9/10(목) → 9/17(목), 9/24(목) → 10/1(목).
- `backend/app/mail_approvals.py` `personal_mail_deadline` 하나로 계산하고, 이 화면(`sendBy`)·감사 메일 하단 "다음 할 일"(`personalMailDeadline`)·홈 맞춤 메일 줄과 일정이 모두 씁니다. (예전 "행사일 + 7일" `PERSONAL_MAIL_DAYS`는 없앰)

### 발송 (시뮬레이션)

- [지금 발송]·[예약 발송]은 **승인이 유효하고 제외하지 않은 검토 대기 메일만** 보냅니다. 승인 안 된 메일이 남아 있으면 확인창에 "검토 대기 k건(중요 j건)이 남았어요. 승인된 n건만 보낼까요?"가 뜨고 (중요 0건이면 괄호 생략), 남은 메일은 검토 대기로 남습니다.
- [예약 취소]는 확인창("승인은 그대로 남아요")을 거쳐 예약 시각 전 메일을 검토 대기로 돌립니다 (승인은 유지).
- 발송 이력은 같은 시각에 보낸(예약한) 메일을 한 줄로 묶어 보여 줍니다.
- 단위는 화면·확인창·안내 문구 모두 "건"입니다.

### 기존 발송 기록 (시연용 가정)

- 원본 데이터에는 맞춤 메일 발송 칸이 없습니다. 그래서 **감사 메일 원본 발송 기록(`events.thanks_mail_sent='Y'`)과 같은 E01·E02·E04**를 맞춤 메일도 보낸 것으로 가정했습니다. E03(감사 메일도 못 보냄)·E05·E06은 그대로입니다.
- 행사별 설정 `event_mail_settings.personal_mail_record_sent`(Y/N)가 기준입니다. `backend/app/personal_mail_config.json` `record_sent`는 처음 넣는 값으로만 씁니다(기존 DB는 칸을 추가할 때, 빈 DB는 행사 설정 행을 만들 때). 새 행사는 `N`입니다.
- 감사 메일처럼 **읽을 때 판정**하고 DB에는 쓰지 않습니다: 목록에 있는 행사이고 발송 기한 날짜 ≤ 기준일이면 제외하지 않은 받는 사람 모두 발송 완료(`sentSource: "record"`, `sentAt` = 발송 기한 날짜). 발송 이력은 "MM.DD · n건 · 기존 발송 기록" 한 줄, 쓰기 API는 409입니다.
- 9/24 기준: E01·E02·E04 발송 완료, 처리할 행사는 E03·E05 (둘 다 기한 지남). E06 은 기준본에 없고 시연 때 화면에서 등록합니다.
- 발송 예정·발송 완료 메일은 편집·제외·복원할 수 없습니다(409).

### 홈 (`/dashboard`) 집계

- 맞춤 메일 받는 사람 = 위와 같은 함수(`personal_mail.event_summaries`), 완료 = **이 표에서 발송된 사람만**. 예전 "행사 뒤 후속 연락 기록이 있으면 완료" 규칙은 없앴습니다.
- 참석 명단이 없는 끝난 행사는 "작성 대기".

## 근거 데이터 ("이 메일의 근거" 상자)

DB에 있으면 DB, DB 표를 읽지 못할 때만 `data/processed/profiles.json`을 씁니다. 시연 DB에서는 모두 DB입니다. 값이 있는 줄만 보여 주고 "기록 없음" 줄은 두지 않습니다.

| 줄 | 곳 |
|---|---|
| 남긴 질문 (+ 질문 유형 Q01~Q08) | `participation.pre_question` (없으면 CSV). 유형은 `question_map.json` 규칙의 `topic` 칸 (질문에 규칙의 `match` 가 들어 있으면 그 규칙의 topic, 없으면 Q08) |
| 현장·연락 기록 | `interactions` 이번 행사 + 이 사람, 연락일 ≤ 기준일 (날짜 · 방법 · 메모 → 결과) |
| 설문 응답 | `surveys` 이번 행사 + 이 사람, 응답일 ≤ 기준일: 듣고 싶은 주제(Q5)·도입 검토(Q6)·연락 희망(Q7) |
| 참석 이력 | `participation` 참석 + 행사일 ≤ 기준일. "누적 행사 참석 n회 ›" → 참석 이력 창 |
| 답한 방법 | CSV `article`(ID로 `contents`에서 제목·발행일) → 추천 글 「제목」, 없으면 사유(CSV `article_reason`). 담당자 연결 갈래(SALES·STAFF)는 이 줄에 "담당자 연결 · [부서 ▾] ☑ 요청함에 보내기 · 회신 기한 [날짜]"만 붙음 |
| 중요 이유 | 위 "중요 · 선택 승인" |
| 수신 동의 | 미동의일 때만 "질문 관련 글 1편까지만" |
| 경고 줄 (주황) | CSV `note`의 "검수 전 답변 포함"(본부장 확인 필요), `lint` |

- 담당자 이름·연락 기한·연락 방식(CSV `assigned_staff`·`promise_due`·`contact_mode`)은 화면에 보여 주지 않습니다 (API에도 내리지 않음, `promise_due`는 회신 기한에도 쓰지 않음). 부서는 `backend/config/org.json` 5개(마케팅·영업·교육·기술지원·경영지원, `org.department_names()`)입니다. 예전에 저장된 이름(마케팅팀·콘텐츠팀→마케팅, 영업팀→영업, 개발팀→기술지원)은 읽을 때 `org.current_department`(merged_from)로 새 이름으로 바꿔 보여 주고 DB 값은 그대로 둡니다.
- 요청함 기본값 (`personal_mail._request_default`): SALES → 영업 ☑, STAFF → 사전 질문(없으면 메일에 쓴 질문 문장)을 문의 처리 추천 부서 규칙(`backend/inquiry/rules.py recommend_department`, org.json `handles`)으로 맞춘 부서 ☑ (못 찾으면 기본 부서 마케팅), 글 안내·관심 글 추천 → 마케팅 ☐.
- **회신 기한** 날짜 칸(비울 수 있음, 기준일 이전 날짜는 못 고름): 비워 두면 흐린 글씨 "발송일 + 3영업일". 고르면 `request_due`에 저장.

### 부서 요청 만들기 (요청함 연결)

- 맞춤 메일이 **발송될 때** 그 사람이 담당자 연결 갈래(SALES·STAFF)이고 [요청함에 보내기]가 켜져 있으면 `department_requests`에 요청 1건을 만듭니다 (`personal_mail._create_request`).
  - 지금 발송: 발송 저장과 같은 트랜잭션. 예약 발송: 예약 시각이 지난 뒤 처음 읽을 때(`sync_personal_requests`, `GET /personal-mail`·`/personal-mail/{id}`·`/department-requests`·`/department-replies`·`/dashboard`), `requested_at` = 예약 시각.
  - 발송 전·예약 후 취소·발송 제외·[요청함에 보내기] 끔·기존 발송 기록 행사(E01·E02·E04)는 만들지 않습니다. 발송 뒤에 부서·회신 기한을 바꿔도 이미 만든 요청은 그대로입니다.
- 값: `case_id` = `PM-<행사ID>-<이메일>` (다시 발송해도 같고, 이미 있으면 다시 만들지 않음), `origin` '맞춤 메일', `department` = 고른 부서, `requester` = "마케팅 · 현재 사용자", `unread` 1, 확인중.
  - `due_date` = `request_due`가 발송일 이후(같은 날 포함)면 그 값, 비었거나 더 이르면 발송일 + 3영업일 (주말·`org.json` holidays 제외).
  - `ask` = "맞춤 메일에서 담당자 연결을 안내했어요. 연락 부탁드려요." + 사전 질문이 있으면 다음 줄에 "남긴 질문: …".
- 요청함·모아보기 고객 요약 (`personal_mail.request_subjects`): 이름·직함·회사(★ 대표·임원)·행사·사전 질문·설문 응답·현장·연락 기록, 문의 원문 자리에는 **보낸 맞춤 메일**(제목 + 본문). 요청함 회신·이관은 문의 건과 같습니다.
- 모아보기 맞춤 메일 카드: [맞춤 메일 보기 ›] → `/follow-up/personal-mail?event=행사ID&person=이메일` (그 사람이 선택됨). 모든 활성 요청이 회신 완료면 [확인 완료] (처리 방식·결과 상관없이, `POST /department-replies/{case_id}/confirm` → `closure_kind` `confirmed`), 끝난 뱃지 "확인 완료 MM.DD". 반영 필요 숫자·정렬·홈 숫자는 문의 건과 같은 규칙.

### 답변 방식 (화면 이름, CSV `branch` 값은 그대로)

| CSV `branch` | 화면 | 비고 |
|---|---|---|
| `SALES` | 담당자 연결 | 요청함 기본 부서 영업 (`sales_handoff.csv`에도 들어감) |
| `STAFF` | 담당자 연결 | |
| `ARTICLE` | 글 안내 | |
| `CUSTOM_TOPIC` | 관심 글 추천 | |

사람 목록 [답변 방식]: 전체 / 담당자 연결 / 글 안내 / 관심 글 추천. 칩·답변 방식·질문 유형·검색 중 하나라도 기본값이 아니면 필터 줄 끝에 [필터 초기화] 아이콘 버튼(↺)이 보입니다. ("영업 전달" 태그·"영업 전달만" 필터는 11/30 뺐습니다. 부서 기본값 영업으로 충분)

메일 칸 머리의 "중요" 배지(중요 대상이면 상태와 상관없이) 옆에는 이유를 짧게 붙입니다: "대표·임원" / "설문 연락 요청" (`approvalTags`, 근거 상자 "중요 이유" 줄과 같은 기준). 사람 목록은 중요 대상이 검토 대기(재승인 필요 포함)일 때만 상태 앞에 ★. 메일 내용 카드 머리에는 "직접 고침"만 보이고 문장 출처(`sentenceSource`)는 API 값만 남기고 화면에 표시하지 않습니다.

## API (`backend/app/personal_mail.py`)

| 경로 | 입력 | 출력 |
|---|---|---|
| `GET /personal-mail` | — | 행사 요약 목록: `eventId, eventName, eventDate, phase, status, attendanceUploaded, attendedCount, recipientCount, unmatchedCount, excludedCount, finalCount, individualCount, approvedCount, invalidCount, individualLeft, bulkLeft, individualApproved, bulkApproved, scheduledCount, sentCount, pendingCount, sendBy, sendByPassed, scheduledAt?, sentAt?, sentSource` |
| `GET /personal-mail/{event_id}` | — | 요약 + `recipients[]`(`email, name, company, title, approvalType, approvalReason, approvalTags, branch, branchLabel, questionTopic, status, approved, approvalInvalid, excluded, edited, approvedBy, subject, body, sentenceSource, evidence{…}, warnings[], request{send, dept, due}, validEmail`) + `history[]` + `departments[]` |
| `POST /personal-mail/{id}/recipients/{email}/approve` | `{version?}` (없어도 됨) | 상세. `version` 이 지금 초안 버전과 다르면 처리하지 않고 409 (아래 "초안 버전") |
| `POST /personal-mail/{id}/recipients/{email}/unapprove` | — | 상세 + `result.unapproved` (승인 취소, 검토 대기인 사람만. 아니면 409) |
| `POST /personal-mail/{id}/approve-selected` | `{emails[], versions?{이메일: 버전}}` | 상세 + `result{approved, skipped, stale?}` (선택 승인: 검토 대기만 승인, 나머지는 건너뜀. 빈 목록 400, 승인한 사람 0명이면 409) |
| `POST /personal-mail/{id}/unapprove-all` | — | 상세 + `result.unapproved` (승인 취소 n건: 검토 대기 중 승인 완료 전체, 중요 포함. 없으면 409) |
| `PUT /personal-mail/{id}/recipients/{email}/excluded` | `{excluded}` | 상세 |
| `PUT /personal-mail/{id}/exclusions` | `{excludedEmails[]}` | 상세 (대상 편집 창 [적용]) |
| `PUT /personal-mail/{id}/recipients/{email}/draft` | `{subject, body}` | 상세 |
| `POST /personal-mail/{id}/recipients/{email}/restore` | — | 상세 |
| `PUT /personal-mail/{id}/recipients/{email}/request` | `{send, dept, due?}` | 상세. dept 는 org.json 부서, due(회신 기한)가 기준일보다 이르면 400 |
| `POST /personal-mail/{id}/send` | `{mode: "now"\|"scheduled", scheduledAt?: "YYYY-MM-DD HH:MM"}` | 상세 + `result{mode, count, remaining, at, warnings}`. 보낼 메일 0건이면 400. 지금 발송이면 담당자 연결 부서 요청도 만듦 |
| `POST /personal-mail/{id}/cancel` | — | 상세 + `result.canceled`. 예약이 없으면 409 |

쓰기 API는 행사 전·참석 명단 없음·기존 발송 기록 행사에서 409, CSV 파일이 없으면 503입니다.

## 화면 구성 (`frontend/components/personal-mail-page.tsx`)

감사 메일 화면과 같은 구성·부품을 씁니다 (`frontend/components/mail-common.tsx`: 행사 목록·발송 확인창·확인창·대상 편집 창·날짜/시간 선택·오류 안내). 버튼 자리: **메일 칸 아래 = 이 사람, 하단 바 = 이 행사 전체**.

1. 머리: 맞춤 메일 + "발송 시뮬레이션" 배지
2. 행사 머리 카드: 행사 이름 버튼(▾) → 감사 메일과 같은 행사 목록(단계 칩·상태 배지·기한 지남)이 버튼 아래로 겹쳐 뜸(카드 높이 그대로, 길면 안에서 스크롤, 바깥 클릭·Esc로 닫힘). 열 때마다 필터는 "전체". 작성·검토 대기 행사가 2건 이상이면 [처리할 행사 n건 ›] (이걸로 열 때만 "검토 대기" 필터). 개최·참석·발송 기한, 기본 대상·제외·중요(아래 작은 글씨 "검토 대기 n", 0이면 생략)·최종 발송
3. 안내 줄 + [대상 편집] (발송 예정·완료면 [대상 보기]). [적용]하면 완료 안내 없이 창만 닫히고, 값이 바뀐 머리 카드 숫자 상자(제외·중요·최종 발송)만 1.6초 테두리 강조 (움직임 줄이기 설정이면 강조 없음, 감사 메일도 같음). 실패하면 창 안에 오류. 대상 편집 창에는 [참석 명단 수정]이 없고, 아래에 "참석 명단 수정은 감사 메일에서 해요 ›" 링크(감사 메일 그 행사로 이동)
4. 작업 칸: 사람 목록(전체/중요/검토 대기/발송 완료 칩 — 검토 대기 = 재승인 필요 포함·제외 빼고, 발송 완료 = 발송 예정 포함 — 답변 방식·질문 유형 선택, 이름·회사·질문 검색, 전체 선택 체크박스 + 줄마다 체크박스(검토 대기 줄만 선택 가능, 행사·칩·필터·검색을 바꾸면 선택 해제)) + 메일 칸(이 메일의 근거 → 경고 → 메일 내용 편집 → 왼쪽 [초안 복원](직접 고친 메일만) [발송 제외]/[다시 포함] · 오른쪽 [승인 후 다음] 또는 [승인 취소])
5. 작업 칸 아래 승인·발송 바 (감사 메일 승인 바처럼 제자리, 스크롤해도 따라오지 않음), 세로 구분선으로 두 구역. 구역 표시는 "①"·"②" 번호만 (aria-label "승인"·"발송")
   - ① 승인: "승인 n / m건" + 진행 막대, "승인 x/y · 중요 승인 a/b · 제외 e", 기한 지남 안내, [승인 취소 n건](승인 완료가 있을 때) · [선택 승인 n건](0건이면 막힘 + "목록에서 승인할 메일을 골라 주세요")
   - ② 발송: 발송 일시, [지금 발송] [예약 발송]. 예약이 있으면 "MM.DD HH:MM 발송 예정 · n건 · [예약 취소]"
6. 발송 이력 (접힘)

- 처음 여는 행사: `?event=` → 없으면 발송 완료·행사 전이 아닌 가장 최근 행사 (감사 메일과 같음)
- 저장하지 않은 편집은 사람·행사를 옮겨도 화면에 남고(목록에 • 표시), [취소]를 눌러야 버립니다.
- 불러오지 못하면 "데이터를 불러오지 못했습니다 · 다시 시도하기". 예시 데이터로 바꾸지 않습니다.

## 시연 순서

`.env`의 `DEMO_TODAY`로 기준일을 바꿉니다. 처음 상태로 돌릴 때는 `python backend/db/reset_demo.py`.

- **9/24**: 처음 열면 실무자 AI 교육 설명회(E05, 기한 9/21 지남, 25건). E01·E02·E04는 기존 발송 기록으로 발송 완료, E03은 검토 대기(기한 지남) → [처리할 행사 2건 ›].
  중요 칩 → 근거 확인 → [승인 후 다음] → 본문을 고쳐 "재승인 필요" 확인 → [초안 복원] → 전체 선택 → [선택 승인] → [지금 발송] (남은 검토 대기 수 확인창) → 발송 이력.
- **E06 시연**: 화면에서 E06을 등록(개최일 9/24)하고 감사 메일에서 참석 명단을 업로드하면 맞춤 메일에 받는 사람 14명이 생기고(기준일 뒤 날짜의 후속 연락 기록은 기준본에 없어서 그 두 사람은 빠짐), 맞춤 메일을 보내면 영업 후보 10건이 보입니다. 홈 일정에는 10/5 맞춤 메일 발송 기한이 생깁니다.

## 남은 일·가정

- 질문 유형 Q01~Q08 짝짓기(`question_map.json` 각 규칙의 `topic`)는 팀 확인 전 초안. 새 규칙을 더할 때 `topic`도 적고, 안 적으면 Q08
- 공휴일은 `org.json` `deadline.holidays`에 넣어야 빠짐 (지금은 빈 목록)
- 기존 발송 기록(E01·E02·E04)은 원본에 맞춤 메일 발송 칸이 없어 둔 시연용 가정

## 알려진 한계

- **근거 상자와 본문이 어긋날 수 있음**: 근거 상자의 설문 응답은 DB(`surveys`)에서 그때그때 읽지만, 메일 본문은 `custom_mail_rows`(만들 때의 설문 응답 기준)에서 읽습니다. 업로드·설문 가져오기 뒤에는 서버가 백그라운드로 바뀐 사람의 초안만 다시 만들기 때문에 잠깐(AI 문장을 만드는 동안) 어긋날 수 있습니다. 승인·예약·발송·제외·직접 편집한 메일은 다시 만들지 않으므로 입력이 바뀌어도 문장이 그대로입니다.

## 초안 버전 (업로드로 초안이 다시 만들어졌을 때)

업로드 뒤 백그라운드에서 손대지 않은 초안이 다시 만들어질 수 있어서, 화면에 옛 문장이 떠 있는 채로 승인하면 읽지 않은 새 문장이 승인될 수 있습니다. 그래서 받는 사람마다 `version`(초안이 만들어진 시각, `custom_mail_rows.generated_at`)을 내려 주고, 화면은 승인·예약 때 그 값을 돌려보냅니다.

- 같으면 지금처럼 처리. 버전을 보내지 않으면(옛 화면·테스트) 비교하지 않고 지금처럼 처리.
- 다르면 처리하지 않고 `409 {detail: {code: "stale_draft", message, emails[]}}`. 화면은 "업로드로 초안이 새로 만들어졌어요. 다시 확인해 주세요."를 띄우고 상세를 다시 불러옵니다.
- 선택 승인·예약 발송은 버전이 같은 사람만 처리하고 다른 사람은 `result.stale`(이메일 목록)로 돌려줍니다. 처리할 사람이 없고 그런 사람만 있으면 409.
- 직접 편집 저장·복원·제외·제외 취소·승인 취소·요청함 설정은 버전을 비교하지 않습니다.
