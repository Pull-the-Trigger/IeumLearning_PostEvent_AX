# 표준 데이터 스키마

이음러닝 행사 후속 관리용 원본 엑셀(00~04)을 아래 7개 표로 바꿔 DB에 넣습니다. 지금은 화면 업로드가 넣습니다([data-management.md](data-management.md)).
변환 규칙(열 이름·값 사전)은 `backend/data/mapping.json`에 있고, 변환 함수는 `backend/data/build_profile.py`에 있습니다. 업로드가 이 함수를 그대로 씁니다. 파일(`data/processed/*.csv`)로 만드는 옛 단독 실행은 [backend/README.md](../backend/README.md)의 "옛 단독 스크립트"에 있습니다.
DB의 모든 표(42개)는 아래 "DB 구성"에 있습니다.

- 사람은 **이메일**로 구분합니다 (소문자로 바꾸고 앞뒤 공백 제거). 이름은 동명이인이 있어서 키로 쓰지 않습니다.
- 회사명은 `(주)`, `㈜`, `주식회사`, 띄어쓰기를 지워서 통일합니다 (`(주)동명메디칼` → `동명메디칼`).
- Y/N 값: 참석 `참석·O·출석 → Y`, `불참·X·결석 → N` / 수신 동의 `동의·Y·예 → Y`, `미동의·N·아니오 → N`.

## Event — 행사 (`00_행사목록_2026년3분기.xlsx`)

| 열 | 타입 | 뜻 | 원본 열 |
|---|---|---|---|
| event_id | 문자 | 행사 ID (E01~) | 행사 ID |
| event_name | 문자 | 행사명 | 행사명 |
| event_date | 날짜 | 개최일 | 개최일 |
| event_type | 문자 | 유형 | 유형 |
| applied_count | 정수 | 신청 인원 | 신청 인원 |
| attended_count | 정수 | 참석 인원 | 참석 인원 |
| thanks_mail_date | 날짜 | 감사 메일 발송일 (“발송하지 못함”은 빈 값) | 감사 메일 발송일 |
| thanks_mail_sent | Y/N | 감사 메일 발송 여부 | 감사 메일 발송일에서 계산 |
| survey_count | 정수 | 설문 응답 수 | 설문 응답 수 |
| note | 문자 | 비고 | 비고 |

## Customer — 사람 (참가자 명단에서 생성, 1명 1행)

| 열 | 타입 | 뜻 | 원본 |
|---|---|---|---|
| email | 문자 | 사람 키 | 명단의 이메일 열 |
| name | 문자 | 이름 | 가장 최근 행사 명단의 값 |
| company | 문자 | 회사명 (정규화) | 〃 |
| company_key | 문자 | Company 표와 연결하는 키 (= company) | 〃 |
| title | 문자 | 직함 | 〃 |
| consent | Y/N | 마케팅 수신 동의 | 〃 |
| first_event_id / last_event_id | 문자 | 처음 / 마지막 신청 행사 | 명단 파일 이름의 행사 ID |

## Company — 회사 (`companies.csv`, Customer에서 생성, 1개 회사 1행)

> **규칙: industry 필드는 내부용입니다** (영업 전달 카드, 성과 분석, 고객군 제안).
> 고객에게 가는 메일 문장에는 쓰지 않습니다.

| 열 | 타입 | 뜻 | 원본 |
|---|---|---|---|
| company_key | 문자 | 기본키. 정규화된 회사명 (Customer와 같은 규칙) | Customer의 company |
| company_name | 문자 | 표시용 회사명 | 명단의 회사명 원본 중 가장 많이 나온 값 |
| domain | 문자 | 이메일 도메인 | 그 회사 사람들 이메일 도메인 중 가장 많이 나온 값 |
| industry_major | 문자 | KSIC 대분류 코드+이름 (예: `C 제조업`) | industry_mid에서 ksic.json으로 찾음 |
| industry_mid | 문자 | KSIC 중분류 코드+이름 (예: `26 전자 부품, 컴퓨터, 영상, 음향 및 통신장비 제조업`) | 아래 분류 방식 |
| industry_source | 문자 | `manual`(사람이 확인·수정) / `llm`(LLM 추정) / 빈칸(미분류) | |

`profiles.json`·`profiles_test.json`의 각 사람에도 `industry_major`, `industry_mid` 두 필드가 `company` 바로 뒤에 들어갑니다 (회사가 Company에 없거나 미분류면 `null`).

**KSIC 출처**: 한국표준산업분류 제11차 개정 (통계청 고시 제2024-2호, 2024-07-01 시행), 통계분류포털 자료실 2024-06-26 게시본
(`data/ref/한국표준산업분류_제11차_분류체계.xlsx`의 "11차개정한국표준산업분류" 시트).
`backend/data/make_ksic.py`가 대분류 21개·중분류 77개만 뽑아 `backend/data/ksic.json`으로 만듭니다 (개수가 다르면 멈춤).

**분류 방식** (`backend/data/classify_industry.py`)

1. **확정 사전** `backend/data/industry_manual.json` — `{"동명화학": "20"}`처럼 회사 키 → 중분류 코드. 여기 있으면 그 값을 쓰고 `manual`, LLM은 부르지 않습니다. `""`은 "사람이 확인했지만 미분류".
2. **LLM** — 기본 실행에서 `.env`에 `OPENAI_API_KEY`가 있으면 자동으로 (`--no-classify`로 끌 수 있음), 1에도 지난 결과(`backend/data/industry_llm.json`)에도 없는 회사의 회사명+도메인을 50개씩 묶어 OpenAI API에 보내고 중분류 코드 하나만 고르게 합니다 (주된 사업 하나, 확신 없으면 빈칸). 결과는 `backend/data/industry_llm.json`에 쌓여 다음 실행부터 LLM 없이 재사용되며 `llm`으로 표시됩니다. 대분류는 LLM에 묻지 않습니다.
3. **사람이 수정** — 틀린 값은 `backend/data/industry_manual.json`에 직접 고쳐 넣으면 다음 실행부터 반영됩니다 (확인용 화면은 없음).

**두 파일의 관계** (둘 다 처음엔 `{}`, 형식은 `{company_key: 중분류 코드}`로 같음, 둘 다 커밋 대상)

| 순서 | 파일 | 누가 쓰나 | industry_source |
|---|---|---|---|
| 1 | `backend/data/industry_manual.json` | 사람이 수정한 값, LLM 결과보다 우선 | `manual` |
| 2 | `backend/data/industry_llm.json` | 기본 실행의 LLM 분류 (LLM 결과를 쌓아 둠) | `llm` |
| 3 | 둘 다 없음 | | 빈칸 (미분류) |

같은 회사가 두 파일에 다 있으면 `industry_manual.json`이 이깁니다. 그래서 LLM 결과를 고칠 때 `industry_llm.json`은 건드리지 않고 `industry_manual.json`에만 추가하면 됩니다.

`data/processed/companies.csv`(회사 표)는 이 두 파일과 별개로, 실행할 때마다 다시 만들어지는 결과물입니다.

목록에 없는 코드(사전·LLM 모두)는 `errors.csv`에 남기고 빈칸으로 둡니다.

### 실제 회사 적용 시

**지금(제출본)**: 가상 회사라 회사명·도메인만 보고 LLM이 추측합니다. LLM이 애매하다고 비워 둔 41개는 도메인 힌트(`co09tech.example`의 `tech`) 기준으로 수동 보정했습니다. 힌트가 같은 회사들 중 LLM이 가장 많이 고른 산업군으로 채워 `industry_manual.json`에 넣었습니다.

**실제 운영 순서**

1. 회사 도메인이 있으면 → 홈페이지 회사 소개 글을 근거로 분류
2. 개인 메일(gmail.com 등)이거나 1의 결과가 애매하면 → 웹검색 결과를 근거로 분류
3. 그래도 애매하면 → 빈칸(확인 필요)으로 둠 → 담당자가 확인해 `industry_manual.json`에 작성

manual이 LLM보다 우선하고, 한 번 분류한 회사(`industry_manual.json`·`industry_llm.json`에 있는 회사)는 다시 분류하지 않습니다.

**주의**

- 도메인은 회사를 구분하는 키가 아니라 홈페이지를 찾는 단서입니다. 계열사끼리 같은 도메인을 쓰는 경우가 있으므로 회사 구분은 `company_key`로 합니다.
- 실제 고객 회사 목록과 분류 결과는 GitHub에 올리지 말고 DB에 저장합니다 (지금의 `industry_manual.json`·`industry_llm.json`은 가상 회사라 커밋 대상).
- 홈페이지 조회와 웹검색은 외부 접속이 필요하므로, 서버에서 외부 접속이 허용되는지 먼저 확인합니다.

프롬프트 초안은 `backend/data/classify_industry.py` 주석 참고.

## Participation — 신청 1건 1행 (`01_참가자명단_E0X_*.xlsx`)

| 열 | 타입 | 뜻 | E01·E04 | E02·E05 | E03·E06 |
|---|---|---|---|---|---|
| event_id | 문자 | 행사 ID | 파일 이름 | 파일 이름 | 파일 이름 |
| email | 문자 | 이메일 (필수) | 이메일 | 메일 주소 | E-mail |
| name | 문자 | 이름 (필수) | 이름 | 성함 | 신청자명 |
| company | 문자 | 회사명 (정규화) | 회사 | 소속 | 회사명 |
| company_raw | 문자 | 회사명 원본 | 회사 | 소속 | 회사명 |
| title | 문자 | 직함 | 직함 | 직책 | 직급/직책 |
| pre_question | 문자 | 사전 질문 | 사전 질문 | 궁금한 점 | 질문사항 |
| attended | Y/N | 참석 여부 (필수) | 참석 | 출석여부 | 출석 |
| consent | Y/N | 마케팅 수신 동의 | 마케팅 수신 동의 | 뉴스레터 수신 | 수신동의 여부 |
| note | 문자 | 자유 기입 (비고·메모 열이 들어오면 여기로) | – | – | – |
| source_file / source_row | 문자 / 정수 | 원본 파일과 엑셀 행 번호 | | | |
| is_test | 참/거짓 | 테스트 행사 여부 (`mapping.json`의 test_events) | | | |

E03·E06의 `No`(순번) 열은 무시합니다.

## Survey — 만족도 설문 (`02_만족도설문_문항과응답.xlsx`, 응답 시트)

| 열 | 타입 | 뜻 | 원본 열 |
|---|---|---|---|
| survey_id | 문자 | 응답 ID (S001~) | 행 순서 |
| event_id | 문자 | 행사 ID | 행사 ID |
| response_date | 날짜 | 응답일 | 응답일 |
| q1_satisfaction | 정수 1–5 | 전반 만족도 | Q1 만족도 |
| q2_helpfulness | 정수 1–5 | 업무 도움 정도 | Q2 도움 정도 |
| q3_recommend | 정수 0–10 | 추천 의향 | Q3 추천 의향 |
| q4_helpful_content | 문자 | 가장 도움이 된 내용 | Q4 도움이 된 내용 |
| q5_wanted_topic | 문자 | 듣고 싶은 주제 | Q5 듣고 싶은 주제 |
| q6_adoption | Y/REVIEW/N | 도입 검토 (예/검토 중/아니오) | Q6 도입 검토 |
| q7_contact_wish | Y/N | 담당자 연락 희망 | Q7 연락 희망 |
| email | 문자 | 이메일 (선택, 없으면 빈 값) | Q8 이메일 |
| matched | Y/N | 참가자 명단의 사람과 연결됐는지 | 계산 |

## Interaction — 후속 연락 (`04_후속연락기록_담당자메모.xlsx`)

| 열 | 타입 | 뜻 | 원본 열 |
|---|---|---|---|
| interaction_id | 문자 | 기록 ID (I001~) | 행 순서 |
| event_id | 문자 | 행사 ID | 행사 ID |
| name | 문자 | 이름 | 이름 |
| company | 문자 | 회사명 (정규화) | 회사 |
| contact_date | 날짜 | 연락일 | 연락일 |
| method | 문자 | 연락 방법 | 방법 |
| memo | 문자 | 담당자 메모 | 메모 |
| result | 문자 | 결과 | 결과 |
| email | 문자 | 연결된 사람 | 이메일이 없어서 **행사 + 이름 + 회사**로 명단에서 찾아 채움 |

## Content — 발행 글 (`03_발행글목록_2026년3분기.xlsx`)

| 열 | 타입 | 뜻 | 원본 열 |
|---|---|---|---|
| content_id | 문자 | 글 ID (C001~) | 번호 |
| published_date | 날짜 | 발행일 | 발행일 |
| channel | 문자 | 채널 | 채널 |
| title | 문자 | 제목 | 제목 |
| topic | 문자 | 주제 | 주제 |
| audience | 문자 | 대상 독자 | 대상 독자 |
| url | 문자 | 링크 | 링크 |

## 참가자 명단의 열 이름 변환 순서

1. 사전(`mapping.json`의 columns)과 정확히 일치
2. 띄어쓰기·대소문자·기호를 지우고 비교 (`메일주소` = `메일 주소`)
3. 핵심 단어 포함 여부 (메일→email, 질문·궁금→pre_question, 참석·출석→attended, 동의·수신→consent,
   회사·소속→company, 직함·직책·직급→title, 비고·메모→note, 이름·성명·~명→name)
4. 값으로 검증 (email은 `@` 포함, attended·consent는 값 사전에 있는 값).
   3단계 후보가 검증에 실패하면 다음 후보로 다시 시도합니다 (`이메일 수신 동의` → email 실패 → consent).

이걸로도 못 맞춘 열은 변환하지 않고 `data/processed/errors.csv`에 남깁니다. 필수값 누락도 같은 파일에 남습니다.
이메일 열을 못 찾은 명단이 있으면 통합 프로필을 만들지 않고 멈춥니다.

---

## DB 구성

SQLite DB 하나에 표 42개가 있습니다. 설계도는 [backend/db/schema.sql](../backend/db/schema.sql)입니다. 서버를 시작할 때 `event_data.ensure_schema`가 없는 표를 만들고, `python -m backend.db.init`이 빈 DB를 만듭니다.

- **파일 위치**: 기본 `data/processed/ieum.db`. `.env`의 `DB_PATH`로 바꿀 수 있습니다 (`.env.example` 참고). `data/processed/`라서 GitHub에 올라가지 않습니다.
- **외래 키**: 위 7개 데이터 표만 걸었습니다. 나머지(메일·승인·설문 분석·문의 등)는 데이터를 다시 넣어도 기록이 남게 일부러 걸지 않았습니다. 외래 키는 연결할 때마다 켜야 해서 `backend/db/conn.py`의 `connect()`로 연결합니다.
- **안 씀** 표시는 예전 DB와 맞추려고 열만 남긴 것입니다.

### 데이터 표 7개

| 표 | 기본 키 | 연결 (외래 키) |
|---|---|---|
| events | event_id (E01~) | |
| companies | company_key | |
| customers | email | company_key → companies, first_event_id·last_event_id → events |
| participation | (event_id, email) | event_id → events, email → customers |
| surveys | survey_id (S001~, 새 응답은 `R`+내용 해시) | event_id → events, email → customers (익명이면 빈 값) |
| interactions | interaction_id (I001~) | event_id → events, email → customers |
| contents | content_id (C001~C100 파일, C101~ 화면 등록) | |

### 전체 표 (42개)

**데이터 (7)** 위 표와 같음. 추가 칸: `interactions.source_event_id`(원본 행사 ID, 행사가 등록되기 전이면 `event_id`는 NULL), `participation.is_test`(테스트 행사 행).

**메일 (7)** 감사 메일·맞춤 메일·맞춤 콘텐츠의 초안과 상태

| 표 | 한 줄 설명 | 주요 칸 |
|---|---|---|
| mail_drafts | 메일 초안 공통 표(`mail_type`: `thanks`·`custom`·`content`). 감사 메일 초안이 여기에 저장됨. 맞춤 메일 초안은 custom_mail_rows, 맞춤 콘텐츠 초안은 content_mail_drafts | `draft_id`, `mail_type`, `event_id`, `email`, `subject`, `body`, `send_by`, `body_hash`, `extra` |
| mail_approvals | 감사 메일 승인 기록(초안과 분리) | `draft_id`, `status`, `body_hash`, `approved_by`, `scheduled_at`, `sent_at` |
| thanks_exclusions | 감사 메일 발송 대상 제외(행사·이메일당 1행) | `event_id`, `email` |
| thanks_settings | 행사별 감사 메일 문안(행사당 1행) | `subject_template`, `body_template`, `survey_ask_block`. `slides_url`·`survey_url`은 **안 씀**(링크는 event_mail_settings) |
| event_mail_settings | 행사별 설문·자료 링크와 공유 여부 | `survey_url`, `slides_url`, `slides_shared`, `unshared_reason`, `personal_mail_record_sent` |
| personal_mail_drafts | 맞춤 메일 받는 사람별 상태(승인·제외·직접 편집·예약·발송·부서 요청 설정) | `event_id`, `email`, `approved`, `excluded`, `subject_edited`, `body_edited`, `request_send`·`request_dept`·`request_due`, `scheduled_at`, `sent_at` |
| content_mail_drafts | 맞춤 콘텐츠 메일 초안(화면 값 통째 + 조회용 칸) | `recommendation_id`(`글ID:이메일`), `publication_id`, `customer_email`, `status`, `reviewed`, `excluded`, `draft_json` |

**맞춤 메일 생성 (2)**

| 표 | 한 줄 설명 | 주요 칸 |
|---|---|---|
| custom_mail_rows | 맞춤 메일 초안 원본(`backend/custom_mail/store.py`). 화면이 읽음 | `event_id`, `email`, `row_json`, `input_hash`(입력이 바뀌었는지 판단), `generated_at` |
| custom_mail_ai_cache | 사전에 없는 질문의 AI 분류·글 고르기 결과. 같은 입력이면 AI를 다시 안 부름 | `kind`, `key`, `value_json` |

**업로드·작업 (4)**

| 표 | 한 줄 설명 | 주요 칸 |
|---|---|---|
| upload_history | 등록 이력. 파일을 저장할 때마다 1행([data-management.md](data-management.md)) | `kind`, `event_id`, `file_name`, `file_rows`, `new_rows`, `changed_rows`, `same_rows`, `skipped_rows`, `uploaded_at` |
| event_uploads | 행사별 참가자 명단·설문 업로드 기록. 감사 메일이 "명단 업로드됨"을 판단하는 데 씀 | `event_id`, `kind`, `file_name`, `row_count`, `source`(`upload` / 처음 적재 `initial_load`) |
| survey_connections | 행사별 설문 응답 시트 연결(시뮬레이션). [동기화]는 지금 비활성이라 연결 정보만 저장 | `event_id`, `connected`, `sheet_url`, `last_synced_at` |
| analysis_jobs | 백그라운드 작업 상태(맞춤 메일 초안·키워드 후보·설문 AI 분석) | `job_id`, `kind`, `event_id`, `status`, `started_at`, `completed_at`. 종류 `sales_ai`(영업 수요 분석)는 **안 씀** |

**분석 (7)** 업로드 뒤 자동 분류와 설문 AI 분석 결과

| 표 | 한 줄 설명 |
|---|---|
| question_analysis_runs · question_analysis_items · question_response_types | 사전 질문 분류(Q01~Q08, 규칙). 실행 기록·응답별 상태·응답별 분류 |
| survey_analysis_runs · survey_topics · survey_analysis_items · survey_response_topics | 설문 Q4(도움 된 내용)·Q5(듣고 싶은 주제) 자유 응답 AI 주제 분석. 실행 기록·주제 목록·응답별 상태·응답-주제 연결 |

**뉴스레터 (6)**

| 표 | 한 줄 설명 | 주요 칸 |
|---|---|---|
| newsletters | 뉴스레터(화면 값 통째 + 목록용 칸). 지난 호는 서버 시작 때 넣음 | `id`, `title`, `status`, `recipient_count`, `scheduled_at`, `sent_at`, `record_json` |
| newsletter_keyword_candidates · newsletter_keyword_evidence · newsletter_keyword_source_analysis | 키워드 후보군·근거·원천 분석. 다시 만들 때 비활성 이력을 보존 | `keyword_name`, `active`, `occurrence_count` |
| newsletter_keyword_refinement_runs · newsletter_keyword_refinement_items | AI 정리 제안 실행·항목(지금 화면에서 쓰지 않음) | |

**영업 (6)** [sales-performance.md](sales-performance.md)

| 표 | 한 줄 설명 | 주요 칸 |
|---|---|---|
| sales_candidates | 영업 후보. 맞춤 메일 생성 때 맞춤 | `candidate_id`, `event_id`, `customer_email`, `handoff_status`, `contact_status`, `current_assignee` |
| sales_candidate_evidence | 후보의 근거와 원본 기록 연결 | `candidate_id`, `source_type`, `reason_text` |
| sales_activities | 후보 처리 이력 | `candidate_id`, `activity_type`, `occurred_at`, `result` |
| sales_evidence_types · sales_demand_analysis_runs · sales_demand_analysis_items | 영업 수요 분류(S01~S06) 결과. 분석 실행을 지워 **안 씀**(표만 남음) | |

**문의 (3)** [inquiry-flow.md](inquiry-flow.md)

| 표 | 한 줄 설명 |
|---|---|
| inquiries | 문의 한 건당 1행(회신 들여오기 또는 화면 등록). 아래 "문의 표" |
| inquiry_messages | 문의별 주고받은 내용 |
| department_requests | 부서 확인 요청(문의 답변·맞춤 메일 공통). `sales_lead`는 **안 씀**(예전 영업 문의 체크박스) |

합계: 데이터 7 + 메일 7 + 맞춤 메일 생성 2 + 업로드·작업 4 + 분석 7 + 뉴스레터 6 + 영업 6 + 문의 3 = 42개 (`schema.sql`의 `CREATE TABLE` 수와 같음).

### 메일 표

- **mail_drafts** — 메일 초안. 감사 메일(`thanks`)·맞춤 메일(`custom`)·맞춤 콘텐츠(`content`)가 한 표를 같이 씁니다.
  - 열: `draft_id`, `mail_type`, `event_id`, `email`, `name`, `company`, `title`, `sender`, `subject`, `body`, `send_by`, `body_hash`, `extra`, `created_at`
  - **draft_id 규칙**: `"{mail_type}:{event_id 또는 content_id}:{email}"` (예: `thanks:E01:user001@co07chem.example`). 같은 메일은 다시 만들어도 같은 ID가 나옵니다.
  - `body_hash`: 제목과 본문으로 만든 sha256 값 (`subject + "\n" + body`). 제목이나 본문이 한 글자라도 바뀌면 달라집니다.
  - `extra`: 메일 종류별 정보를 담는 JSON 문자열. 감사 메일은 `{"survey_included": "Y", "consent": "Y"}`
  - `created_at`: 초안을 DB에 넣은 시각 `YYYY-MM-DD HH:MM:SS`
- **mail_approvals** — 승인 기록. 초안과 분리해 둡니다.
  - 열: `draft_id`, `status`(`scheduled` / `sent` / `excluded`), `body_hash`(승인 당시 값), `approved_at`, `scheduled_at`, `sent_at`
  - **승인 기록은 초안을 다시 만들어도 유지됩니다.** 초안이 지워져도 기록이 남도록 외래 키를 걸지 않았습니다.
  - 승인 당시 `body_hash`가 지금 초안의 `body_hash`와 다르면 승인 후 문안이 바뀐 것이므로 승인 무효로 봅니다 (판단은 API에서).
- **thanks_settings** — 화면에서 고친 감사 메일 행사별 문안·링크. 행사당 1행, 저장할 때마다 덮어씀. 행이 없으면 `template.txt` + `config.json` 기본값을 씁니다.
  - 열: `event_id`, `subject_template`, `body_template`(서명 앞까지), `survey_ask_block`(설문 요청 문단), `slides_url`, `survey_url`, `updated_at`
  - 외래 키를 걸지 않았습니다(`mail_approvals`와 같은 보호). 행이 있는 행사의 감사 메일 초안은 이 문안으로 만듭니다.
  - 자리 표시·검사 규칙은 [thank-you-mail.md](thank-you-mail.md)의 "화면에서 문안·링크 고치기"

### 문의 표

문의 답변 화면(`/requests/replies`, API `backend/app/inquiries.py`)이 씁니다. 표 정의는 `backend/db/schema.sql` 끝에 있고, 서버를 시작할 때 `event_data.ensure_schema`가 없으면 만듭니다. `customers`·`events`를 다시 넣어도 남도록 외래 키는 걸지 않았습니다. 상태·분류 값은 화면 코드값(`frontend/lib/inquiry-data.ts`)과 같습니다.

- **inquiries** — 문의 한 건당 1행. 고객 회신을 들여오거나(`backend/inquiry/import_replies.py`, [reply-classifier.md](reply-classifier.md)) 화면 [문의 등록]으로 만듭니다.
  - 열: `inquiry_id`(들여온 건 = 회신 ID `R01`, 등록 건 = `N001`…), `source_reply_id`(원본 회신 ID, UNIQUE → 같은 회신은 두 번 안 들어감), `email`·`name`·`company`·`title`(접수 때 `customers` 값 복사), `event_id`, `channel`(감사 메일 / 맞춤 메일 / 뉴스레터 / 기타), `subject`, `body`, `received_at`(`YYYY-MM-DD HH:MM`), `category`(영업 문의 / 자료 요청 / 사실 확인 / 담당자 확인 / 수신 거부 / 자동 회신 / 감사 인사), `classified_by`(`rule` 규칙 / `llm` AI / `manual` 화면 등록), `confidence`, `ai_reasons`·`ai_todo`·`ai_checks`(JSON 배열: 근거·할 일·확인 항목), `recommended_department`, `draft_subject`, `draft_body`, `draft_attachments`(JSON `[{id, name, size}]`, 파일 이름·크기만), `status`, `revision_note`·`revision_at`(안 씀), `interim_sent_at`(중간 답변, 한 번만), `answered_at`·`answered_by`(승인 후 발송), `created_at`, `updated_at`
  - `status`: `answer_pending` 미확인, `department` 부서 확인중, `review` 검토 대기, `answered` 답변 완료, `no_reply` 답변 불필요. 검토 요청은 `answer_pending` → `review`, 승인 후 발송은 `review`에서만. 요청함에서 회신을 보내 그 문의의 활성 요청이 전부 회신 완료가 되면 처리 방식과 상관없이 `department` → `review` 자동 (초안 그대로). 메일 답변 필요(마케팅 팀에 회신·연락 안 닿음)면 답변에 반영은 `answer_pending`·`review`에서 초안만 채우고 상태는 그대로, 모두 직접 연락이면 `review`에서 답변 완료 → `answered` (메일 안 보냄). 규칙 변경 전 모두 직접 연락인데 `department`에 남은 문의는 서버 시작 때 `review`로 맞춤 (`backend/db/event_data.py` `_review_all_direct`).
  - 답변 기한(답변 늦음 3영업일 / 기한 지남 5영업일)은 저장하지 않고 `received_at` + `backend/config/org.json` `deadline` + 기준일(`today()`)로 API가 계산합니다.
- **inquiry_messages** — 문의별 주고받은 내용. 그 고객에게 이전에 보낸 메일 + 받은 문의 + 중간 답변·답변.
  - 열: `message_id`, `inquiry_id`, `direction`(`in` 받음 / `out` 보냄), `kind`(`thanks_mail` 감사 메일 / `custom_mail` 맞춤 메일 / `newsletter` 뉴스레터 / `inquiry` 고객 문의 / `interim` 중간 답변 / `answer` 답변), `subject`, `body`, `sent_at`(`YYYY-MM-DD HH:MM`), `attachments`(JSON), `created_at`
  - 실제 메일은 보내지 않습니다. 중간 답변·답변은 '보냄' 기록만 남깁니다 (발송 시뮬레이션).
- **department_requests** — 부서 확인 요청. 문의 답변의 [부서 확인 요청]과 맞춤 메일 발송(담당자 연결 + [부서 ▾] 요청함에 보내기)이 같이 씁니다.
  - 열: `request_id`(`Q001`…), `inquiry_id` 또는 `case_id`(맞춤 메일 건, `PM-<행사ID>-<이메일>` 고정 — 다시 발송해도 같아서 한 사람·행사에 한 건), `origin`(문의 답변 / 맞춤 메일), `requester`, `department`, `ask`(요청 사항), `due_date`(회신 기한), `requested_at`, `status`(`checking` 확인중 / `replied` 회신 완료 / `transferred` 이관됨), `unread`(1 = 요청함에서 안 열어 봄), `reply_mode`(`marketing` 마케팅 팀에 회신 / `direct` 고객에게 직접 연락), `reply_text`, `contacted_at`, `contact_result`(안내 완료 / 추가 진행 예정 / 연락 안 닿음), `sales_lead`(영업 문의로 집계), `contact_memo`, `replied_at`, `transferred_to`·`transferred_from`·`transfer_reason`, `closure_kind`(`reflected` 답변에 반영 / `direct` 답변 완료 / `confirmed` 확인 완료 — 맞춤 메일 건), `closed_at`, `created_at`, `updated_at`
  - 맞춤 메일 건: 메일이 발송될 때 만들고(`backend/app/personal_mail.py`, 규칙은 [personal-mail.md](personal-mail.md) "부서 요청 만들기"), `due_date` = `personal_mail_drafts.request_due`가 발송일 이후면 그 값, 아니면 발송일 + 3영업일. 모든 활성 요청이 회신 완료면 모아보기 [확인 완료]로 `confirmed`.
  - `confirmed`는 나중에 더한 값이라, 예전 DB는 서버 시작 때 `event_data.ensure_schema`가 이 표를 한 번 다시 만듭니다 (행은 그대로).

### 데이터를 DB에 넣는 방법

- 지금: 빈 DB(`python -m backend.db.init`)에 화면 업로드로 넣습니다. 업로드 규칙·미리보기·등록 이력은 [data-management.md](data-management.md).
- 옛 방식: `backend/data/build_profile.py`로 CSV를 만들고 `backend/db/load.py`가 DB에 넣었습니다(명령은 [backend/README.md](../backend/README.md) "옛 단독 스크립트"). 스크립트는 남아 있지만 `load.py`가 행사·발행 글·연락 기록 등 데이터 표를 CSV로 다시 채우므로, 업로드로 넣은 데이터가 있는 DB에는 쓰지 않습니다.
- CSV의 빈 값은 NULL, `True`/`False`는 1/0으로 넣습니다. 테스트 행사 행(`is_test`)과 이메일 빈 행은 넣지 않습니다.

## 옛 방식: 엑셀을 CSV로 바꾸기 (`build_profile.py`)

> 이 절은 파일(CSV)로 만드는 옛 단독 실행입니다. 원본 엑셀을 `data/raw/`에 넣고 실행합니다(원본은 GitHub에 올리지 않습니다). 화면 업로드는 [data-management.md](data-management.md).

pandas 2.x와 3.x 둘 다 됩니다 (2.3.3, 3.1.1에서 확인했고 결과 파일이 똑같이 나옵니다).
빈칸은 pandas 버전과 상관없이 항상 None(JSON에서는 `null`)으로 저장되고, JSON에 NaN이 섞이면 저장할 때 바로 오류가 납니다.

설치와 실행 명령(`build_profile.py`의 `--no-classify`·`--make-test`, `make_ksic.py`)은 [backend/README.md](../backend/README.md)를 봐 주세요.

- 기본 실행은 `industry_manual.json`·`industry_llm.json` 어디에도 없는 회사만 LLM으로 분류해 `industry_llm.json`에 쌓습니다.
  이미 모두 분류됐으면 LLM을 부르지 않습니다. `--no-classify`를 주면 LLM 없이 두 파일의 값만 씁니다.
- LLM 설정: `.env`에 `OPENAI_API_KEY`, `OPENAI_MODEL`을 적는다 (`.env`는 GitHub에 올리지 않음).
  `OPENAI_API_KEY`는 필수, `OPENAI_MODEL`은 선택(없으면 `gpt-4.1-mini`).
  키나 `openai` 패키지가 없으면 경고만 내고 미분류 회사는 빈칸으로 둔 채 정상 종료합니다.
- 원본은 수정하지 않고 결과는 `data/processed/`에 저장합니다:
  `events.csv`, `customers.csv`, `companies.csv`, `participation.csv`, `surveys.csv`, `interactions.csv`, `contents.csv`, `errors.csv`,
  `profiles.json`(원본 6개 행사), `profiles_test.json`(테스트 명단만)
- `data/raw/01_*.xlsx`는 모두 자동으로 읽힙니다. 새 열 이름은 `mapping.json`에 추가하면 됩니다.
- 확인 항목 중 FAIL이 있거나 실행이 멈추면 종료 코드 1을 돌려줍니다.

## 확인 결과 (2026-11-24 실행)

원본 6개 행사 — 모두 OK

| 항목 | 기대 | 실제 |
|---|---|---|
| 신청 | 306 | 306 |
| 참석 | 250 | 250 |
| 실제 참석자 | 232명 | 232명 |
| 2회 이상 참석 | 18명 | 18명 |
| 참석자 수신 동의 Y / N | 174 / 58명 | 174 / 58명 |
| 설문 / 이메일 없음 / 그중 연락 희망 | 45 / 20 / 8 | 45 / 20 / 8 |
| 후속연락기록 / 참가자 연결 | 25 / 25 | 25 / 25 |
| profiles.json 인원 | 283명 = 참석자 232 + 신청만 한 사람 51 | 283명 = 232 + 51 |

테스트 명단 `01_참가자명단_E07_테스트행사.xlsx` — 모두 OK (profiles.json에는 섞이지 않음)

| 원본 열 | 결과 | 단계 |
|---|---|---|
| No | 무시 | 무시 목록 |
| 소속 / 비고 | company / note | ① 정확 일치 |
| 직 급 / 메일주소 / 사전질문 | title / email / pre_question | ② 기호·띄어쓰기 제거 |
| 참가자명 / 참석 체크 | name / attended | ③ 핵심 단어 |
| 이메일 수신 동의 | consent | ③ email 후보가 ④ 검증 실패 → 다음 후보 consent |
| 관심 분야 | 오류 목록 | 매칭 실패 |

- 이메일이 빈 행 1건 → 오류 목록(필수값 누락), 프로필에서 제외
- profiles_test.json 3명: 이메일 소문자화(`Test01@Test.example` → `test01@test.example`), 회사명 정규화(`테스트 솔루션㈜` → `테스트솔루션`), O/X·동의/미동의 → Y/N, 비고 → note 확인
- 이메일 열 이름을 바꾼 명단으로 따로 실행 → 통합 프로필을 만들지 않고 멈추는 것 확인

## 통합 프로필 예시 (이름·이메일 가림)

2회 참석 + 설문 응답:

```json
{
  "email": "us***@co01chem.example",
  "name": "백*윤",
  "company": "동명화학",
  "title": "부사장",
  "consent": "Y",
  "first_event_id": "E01",
  "last_event_id": "E05",
  "applied_count": 3,
  "attended_count": 2,
  "events": [
    {"event_id": "E01", "event_name": "CEO 인사이트 특강 (서울)", "event_date": "2026-07-09", "attended": "Y", "pre_question": null, "note": null},
    {"event_id": "E02", "event_name": "HR 담당자 AI 특강", "event_date": "2026-07-23", "attended": "Y", "pre_question": "사내 자료를 넣어도 되는지 기준이 있나요?", "note": null},
    {"event_id": "E05", "event_name": "실무자 AI 교육 설명회", "event_date": "2026-09-10", "attended": "N", "pre_question": "사내 자료를 넣어도 되는지 기준이 있나요?", "note": null}
  ],
  "surveys": [
    {"survey_id": "S004", "event_id": "E01", "response_date": "2026-07-13", "q1_satisfaction": 3, "q2_helpfulness": 5, "q3_recommend": 8,
     "q4_helpful_content": "질의응답 시간", "q5_wanted_topic": "직무별 AI 교육 과정", "q6_adoption": "REVIEW", "q7_contact_wish": "Y", "matched": "Y"}
  ],
  "interactions": []
}
```

설문 응답 + 후속 연락:

```json
{
  "email": "us***@co08sol.example",
  "name": "권*진",
  "company": "신화솔루션",
  "title": "전무",
  "consent": "N",
  "first_event_id": "E04",
  "last_event_id": "E04",
  "applied_count": 1,
  "attended_count": 1,
  "events": [
    {"event_id": "E04", "event_name": "CEO 인사이트 특강 (부산)", "event_date": "2026-08-27", "attended": "Y", "pre_question": null, "note": null}
  ],
  "surveys": [
    {"survey_id": "S028", "event_id": "E04", "response_date": "2026-08-27", "q1_satisfaction": 5, "q2_helpfulness": 4, "q3_recommend": 9,
     "q4_helpful_content": "규정을 만든 과정", "q5_wanted_topic": "현업 부서 자동화", "q6_adoption": "REVIEW", "q7_contact_wish": "Y", "matched": "Y"}
  ],
  "interactions": [
    {"interaction_id": "I015", "event_id": "E04", "contact_date": "2026-09-09", "method": "전화",
     "memo": "사내 규정 사례를 궁금해함", "result": "다음 분기에 다시 연락하기로 함"}
  ]
}
```
