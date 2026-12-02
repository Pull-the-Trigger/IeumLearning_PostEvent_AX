# backend

행사 데이터를 정리하고 메일 초안·연락 계획·회신 분류를 만드는 Python 스크립트입니다.
모든 명령은 **저장소 루트에서** 실행합니다.

## 설치

가상환경(`.venv`, git에는 올라가지 않음)을 만들고 그 안에 설치합니다.

```bash
python -m venv .venv                              # 처음 한 번
source .venv/bin/activate                         # 새 터미널을 열 때마다
python -m pip install -r backend/requirements.txt
which python                                      # .../.venv/bin/python 이 나와야 함
```

- 새 터미널마다 `source .venv/bin/activate`를 다시 실행해야 합니다.
- 주의: `~/.zshrc`에 `alias python=...`가 있으면 가상환경을 켜도 다른 python이 실행됩니다. `which python`으로 `.venv` 경로인지 확인하세요.

LLM 설정은 루트 `.env` 또는 배포 환경에 `OPENAI_API_KEY`를 적습니다. 선택적으로 `OPENAI_MODEL`, `OPENAI_BASE_URL`을 설정할 수 있으며, 제목 생성 기본 모델은 `gpt-5.4-mini`입니다. 키가 없으면 제목 생성 API만 실패하고 나머지 조회 기능은 실행됩니다.

뉴스레터 제목 생성 API와 입력 범위는 [docs/newsletter-title-generation.md](../docs/newsletter-title-generation.md)를 참고하세요.

## 실행 순서

원본 엑셀을 `data/raw/`에 넣은 뒤 아래 순서로 실행합니다.

### 1. 데이터 준비: `backend/data/` → `data/processed/`
```bash
python backend/data/build_profile.py                # 변환 + 산업군 분류 + 통합 프로필 + 확인 출력
python backend/data/build_profile.py --no-classify  # LLM 산업군 분류 없이 실행
python backend/data/build_profile.py --make-test    # 테스트 명단(E07)을 다시 만들 때
python backend/data/make_ksic.py                    # KSIC 엑셀이 바뀌었을 때만 (backend/data/ksic.json 재생성)
python backend/db/load.py                           # build_profile.py 다음에: data/processed/*.csv → SQLite (data/processed/ieum.db)
                                                    # 감사 메일 초안도 DB 기준으로 맞춤 (아래 "load.py 가 지키는 데이터")
```

### 빈 DB에서 시작하기 (업로드로 채우는 방식): `backend/db/init.py`
```bash
python -m backend.db.init --db data/processed/new.db
DB_PATH=data/processed/new.db uvicorn backend.app.main:app
```
- 모든 표를 만들고 **지난 호 뉴스레터(`newsletters`)만** 넣습니다. 엑셀 파일은 필요 없습니다 (`--seed-dir`·`SEED_DIR`는 없어졌습니다). 행사·참가자·설문·발행 글(03)·후속 연락 기록(04)·감사 메일 초안은 모두 비어 있고, 화면(업로드 API)으로 넣습니다. 기준일 뒤 날짜의 발행 글·연락 기록은 업로드 때 걸러지므로, 실무 흐름과 같게 03·04도 업로드로 넣습니다.
- 이미 데이터가 있는 DB에는 실행을 거부합니다. 임시 파일에 만든 뒤 옮기므로 실패하면 아무것도 남지 않습니다.
- 후속 연락 기록은 행사·명단보다 먼저 들어갈 수 있게 원본 행사 ID(`interactions.source_event_id`)·이름·회사를 저장합니다. 행사 등록·참석 명단 업로드 때 `event_id`와 `email`을 채웁니다 (연결 규칙은 `load.py`와 같음: (행사, 이름, 회사)가 같은 참가자가 1명일 때만).
- 맞춤 메일·맞춤 콘텐츠는 이 DB의 데이터를 읽습니다. 참석 명단·설문·발행 글·후속 연락 기록·행사를 올리면(화면 업로드·행사 등록) 서버가 백그라운드로 맞춤 메일 초안을 맞춥니다 (`backend/custom_mail/generate.py`, 작업 상태는 `analysis_jobs` kind `custom_mails`).
  새로 생긴 사람·입력이 바뀐 사람만 다시 만들고(AI 문장도 그 사람들만), 승인·예약·발송·제외·직접 편집한 메일은 그대로 둡니다. 같은 파일을 다시 올리면 AI 를 부르지 않습니다. 키가 없으면 기본 문장입니다.
  지금 DB 에서 한 번 맞추기: `python -m backend.custom_mail.generate --db data/processed/ieum.db`. 예전 `out/custom_mails.csv` 를 한 번 옮기기: `python -m backend.custom_mail.store --db <DB> --import-csv out/custom_mails.csv` (표가 비어 있을 때만).

### API 서버 (데이터 관리·감사 메일 승인·개인 맞춤 메일·개인 맞춤 콘텐츠 화면용): `backend/app/` ← `data/processed/ieum.db`

> **현재 로그인·접근 제한 없음. 로컬 개발·시연용이며 서버 배포 전 인증 필요.**

```bash
python backend/db/load.py              # DB가 없거나 CSV가 바뀌었으면 먼저
python -m backend.custom_mail.generate --db data/processed/ieum.db  # /personal-mail 용 맞춤 메일 초안 (custom_mail_rows 표. 업로드하면 서버가 알아서 맞추므로 보통 필요 없음)
python -m backend.newsletter_keywords --db data/processed/ieum.db --build-simple  # 뉴스레터 키워드 후보 (LLM 안 씀, 표는 처음 조회할 때도 만들어지지만 후보는 이 명령으로 채움)
uvicorn backend.app.main:app --reload  # http://127.0.0.1:8000 (문서 페이지: /docs)
```
조회는 GET, 감사 메일 승인·취소·문안 저장·파일 업로드·가져오기는 POST입니다(뉴스레터 저장은 PUT·DELETE, 맞춤 콘텐츠 초안 저장은 PUT도 씁니다). 응답 필드는 화면 타입과 같은 camelCase입니다.
파일 업로드는 `multipart/form-data`의 `file` 칸으로 보냅니다 (`python-multipart` 필요, `pip install -r backend/requirements.txt`).

| 주소 | 내용 |
|---|---|
| `/health` | 서버·DB 확인 (DB가 없으면 503) |
| `/events` | 행사 |
| `POST /events` | 행사 한 건 등록·갱신 (`backend/app/event_registry.py`). 본문 `{eventId?, eventName, eventDate, eventType?, appliedCount?, attendedCount?, thanksMailDate?, surveyCount?, note?}`. `eventId`를 비우면 다음 번호(테스트 행사 번호 E07은 건너뜀). 같은 ID면 보낸 칸만 갱신. 응답 `{eventId, created, warnings}` |
| `POST /events/upload/preview` · `POST /events/upload` | 00 행사목록 파일 미리보기 → 저장(같은 파일 다시 보냄). 같은 ID는 파일에 있는 열을 갱신. 응답 `rowCount`, `newEvents`, `updatedEvents`, `unchangedEvents`, `columns`, `missingColumns`, `rows`, `errors`, `warnings`, `canSave`. 오류가 한 행이라도 있으면 저장 안 함. 감사 메일 발송일은 `events.thanks_mail_date`·`thanks_mail_sent`에 저장. 저장하면 명단이 있는 행사는 신청·참석 인원을 명단 기준으로, `event_mail_settings` 기본값(`config.json` `links`에 없는 행사는 빈 링크), 후속 연락 기록 연결, 감사 메일 초안까지 맞춤 |
| `POST /contents/upload/preview` · `POST /contents/upload` | 03 발행글목록 업로드 (`backend/app/data_uploads.py`). 같은 번호(`content_id`)는 갱신, 없으면 추가. 응답 `rowCount`, `newRows`, `updatedRows`, `unchangedRows`, `columns`, `missingColumns`, `errors`, `warnings`, `canSave`. 오류가 한 행이라도 있으면 저장 안 함. 맞춤 콘텐츠·맞춤 메일은 아직 CSV를 읽어 반영되지 않음 |
| `POST /interactions/upload/preview` · `POST /interactions/upload` | 04 후속연락기록 업로드. 파일에 ID가 없어 (행사 ID, 이름, 회사, 연락일, 방법)이 같으면 메모·결과 갱신, 없으면 다음 번호로 추가. 응답에 `linkedRows`·`unlinkedRows`(참석 명단에서 한 사람으로 찾은/못 찾은 건수) 추가. 등록 전 행사의 기록도 저장하고 나중에 연결 |
| `/customers` | 고객 (산업군, 신청·참석 횟수, 설문 응답 여부 포함) |
| `/participation` | 행사별 신청 (행사명, 설문 답, 후속연락 메모 포함) |
| `/surveys` | 설문 응답 (행사명, 고객 연결 상태 포함) |
| `/interactions` | 후속 연락 기록 (행사명 포함) |
| `/contents` | 발행 글 |
| `GET /event-performance/{event_id}/survey-analysis` · `POST` 같은 주소 | 설문 희망 주제·긍정 평가 AI 분석 (`backend/app/auto_analysis.py`). GET `{eventId, aiAvailable, pendingCount, job}` (`pendingCount` = 아직 분석 안 된 Q4·Q5 응답 수, `job` `{status: running/completed/failed, requestedCount, startedAt, completedAt}` 또는 null). POST 는 그 행사만 백그라운드 분석: OpenAI 키 없음·진행 중·분석할 응답 없음 409 |
| `GET /thanks` | 감사 메일 행사별 요약: `eventId`, `eventName`, `eventDate`, `draftCount`, `excludedCount`, `status`, `sendBy`, `sendByPassed`, `scheduledAt`(있으면), `sentAt`(있으면), `phase`(`before` 행사 전 / `after`), `sentSource`(발송 완료일 때 `approval` 시스템 승인 / `record` 원본 기록), `attendance`(`uploaded`, 업로드됐으면 `fileName`·`rowCount`·`uploadedAt`·`source`), `slidesShared`, `personalMailDeadline`(행사일 + 7일, 홈과 같은 기한), `approvedBy`(이 시스템에서 승인했으면 승인한 사람 이름, 원본 기록 발송·예전 승인 기록이면 없음). `sendBy`는 초안이 없는 행사도 `config.json` 기준(행사일 다음 날 12:00)으로 나옴 |
| `GET /thanks/{event_id}` | 위 요약 + `recipients`: `draftId`, `email`, `name`, `company`, `title`, `subject`, `body`, `sender`, `surveyIncluded`, `approvalStatus`(`none`/`scheduled`/`sent`/`excluded`), `approvalInvalid` + `exclusions`(제외할 이메일 목록: 검토·작성 대기는 저장된 제외 목록 중 지금 초안에 있는 사람, 발송 예정·완료는 실제 승인 기록의 excluded) |
| `PUT /thanks/{event_id}/exclusions` | 본문 `{excludedEmails: []}`. 발송 대상 제외 목록을 `thanks_exclusions`에 통째로 저장(화면 [적용]). 응답 = 상세(받는 사람 빼고). 초안에 없는 이메일·전원 제외 400, 명단 없음·발송 예정·발송 완료 409. 명단을 수정해도 지우지 않음(새 명단에 남은 사람의 제외 유지) |
| `POST /thanks/{event_id}/approve` | 본문 `{mode: "now" \| "scheduled", scheduledAt?: "YYYY-MM-DD HH:MM"}`. 제외 대상은 저장된 제외 목록(`PUT .../exclusions`)을 씀. `mail_approvals.approved_by` = 현재 사용자 이름만(`backend/app/users.py` `current_user_name`, 예: 한서윤). 과거 예약 400, 발송 기한 이후 예약은 저장 + `warnings`, 이미 발송(원본 기록 포함) 409, 참석 명단이 업로드되지 않은 행사 409, 설문 링크가 비었거나 자료를 공유하는데 자료 링크가 비면 409("설문 링크를 넣어 주세요." / "발표 자료 링크를 넣어 주세요."), 발송 예정이면 덮어씀 |
| `POST /thanks/{event_id}/cancel` | 발송 예정(예약 시각 전)일 때만 그 행사 승인 기록 삭제. 발송 완료 409 |
| `GET /thanks/{event_id}/template` | 그 행사 감사 메일 문안: `approver`(승인자 표시 = `config.json` `sender`에서 이메일을 뺀 값, 직함 포함), `customized`(저장된 문안이면 true, 아니면 template.txt 기본값), `subjectTemplate`, `bodyTemplate`(서명 앞까지), `surveyAskBlock`, `updatedAt`(있으면), `placeholders`(칸별 쓸 수 있는 자리 표시), `fixed`(`surveyThanksBlock`, `signature`, `slidesSharedBlock`, `slidesUnsharedBlocks: {instructor, other}`, 수정 불가). 자료·설문 설정도 같이: `slidesUrl`, `surveyUrl`, `slidesShared`, `unsharedReason` (`event_mail_settings`) |
| `POST /thanks/{event_id}/template` | 본문 `{subjectTemplate, bodyTemplate, surveyAskBlock, slidesUrl?, surveyUrl?}`. 문안은 `thanks_settings`, 링크를 보내면 `event_mail_settings`에 저장 → 그 행사 초안 전체 다시 만들기(제목·본문이 바뀐 사람만 승인 무효). 응답 = 위 내용 + `status`, `invalidatedCount`, `warnings`(글쓰기 기준). 모르는 자리 표시·빈 칸·`{자료 문단}`/`{설문 문단}`이 한 번이 아님·http/https 아닌 링크 400, 발송 완료(원본 기록 포함) 409 |
| `POST /thanks/{event_id}/template/reset` | 저장된 문안만 삭제 → 기본 문안으로 다시 만들기 (자료·설문 설정은 그대로). 응답 형식 같음. 발송 완료 409 |
| `GET /thanks/{event_id}/settings` | 그 행사 자료·설문 설정: `eventId`, `surveyUrl`, `slidesUrl`, `slidesShared`(bool), `unsharedReason`(`instructor` 강사 요청 / `other` 기타 / null), `updatedAt`(DB에 행이 있으면) |
| `POST /thanks/{event_id}/settings` | 본문 `{surveyUrl, slidesUrl?, slidesShared, unsharedReason?}`. `event_mail_settings`에 저장 → 그 행사 초안 전체 다시 만들기(제목·본문이 바뀐 사람만 승인 무효). 응답 = 위 내용 + `status`, `invalidatedCount`, `warnings`. 설문 링크 없음·공유인데 자료 링크 없음·미공유인데 사유 없음·http/https 아닌 링크 400, 발송 완료(원본 기록 포함) 409 |
| `POST /thanks/{event_id}/attendance/preview` | 참석 명단 엑셀(01_참가자명단 형식, 행사마다 열 이름이 달라도 됨) 미리보기, 저장 안 함: `fileName`, `fileEventId`(파일 이름의 E0x), `rowCount`, `validRows`, `attendedCount`, `consentCount`, `newPeople`(처음 보는 이메일 수), `columns`(원본 열 → 표준 열), `missingColumns`(찾지 못한 필수 열 이름: 이메일·이름·출석), `errors`, `warnings`, `canSave`. 오류: 다른 행사 파일·이메일/이름/출석 열 없음·저장할 행 없음·테스트/제외 행사·행사 전. 경고: 빈 칸 행·중복 이메일·값 사전에 없는 값·쓰지 않는 열 |
| `POST /thanks/{event_id}/attendance` | 같은 파일로 저장: 그 행사 `participation` 교체, `customers`·`companies` 갱신, `events` 신청·참석 인원 다시 계산, `event_uploads` 1행(source `upload`), 감사 메일 초안 DB 기준으로 맞춤(바뀐 사람만 승인 무효). 응답 = 미리보기 + `uploadId`, `uploadedAt`, `drafts`(`created`·`updated`·`removed`·`surveyAskRemoved`·`invalidated`·`frozen`), `status`, `draftCount`, `phase`. 행사 전 409, 오류 400. 발송 완료 행사는 명단만 저장(초안 그대로) |
| `POST /thanks/{event_id}/surveys/preview` | 설문 응답 엑셀(02_만족도설문 형식, '응답' 시트) 미리보기 — 구글 연결이 안 될 때 쓰는 예비 경로: `rowCount`, `eventRows`, `otherEventRows`, `futureRows`(응답일 > 기준일), `duplicateRows`(이미 있음), `newRows`, `unknownEmailRows`, `linkedAttendees`, `errors`, `warnings`, `canSave` |
| `POST /thanks/{event_id}/surveys` | 같은 파일로 저장: 새 응답만 `surveys`에 추가, `event_uploads`(kind `survey`, source `upload`), 초안 맞춤. 응답 = 미리보기 + `newResponses`, `surveyAskRemoved`, `invalidatedCount`, `drafts`, `responseCount`, `status`. 같은 파일 두 번 = 새 0건. 행사 전 409 |
| `GET /thanks/{event_id}/survey-sync` | 설문 응답 시트 연결 상태(시뮬레이션): `connected`, `sheetUrl`, `connectedAt`, `lastSyncedAt`, `lastNewCount`, `responseCount`(기준일까지), `source: "simulation"` |
| `POST /thanks/{event_id}/survey-sync` | 본문 `{connected, sheetUrl?}`. 연결이면 `sheetUrl` 필수(http/https, 공백·`@` 없음) |
| `POST /thanks/{event_id}/survey-sync/pull` | 동기화(화면의 [동기화] 버튼): 원본 `data/raw/02_만족도설문_문항과응답.xlsx`에서 그 행사·응답일 ≤ 기준일 중 아직 없는 응답만 추가 → 초안 맞춤. 응답 `newResponses`, `linkedAttendees`(새 응답 중 그 행사 참석자 이메일), `surveyAskRemoved`, `invalidatedCount`, `draftsFrozen`, `lastSyncedAt`, `responseCount`, `status`. 연결 안 됨·행사 전 409 |
| `/personal-mail` | 맞춤 메일 화면 (`backend/app/personal_mail.py`). 받는 사람 = DB 참석 명단 ⋈ `custom_mail_rows`(맞춤 메일 초안), 상태 = `personal_mail_drafts`. `GET /personal-mail`(행사 요약) · `GET /personal-mail/{id}`(받는 사람·초안·근거·이력) · 승인 · 선택 승인 · 승인 취소 · 제외 · 편집 · 초안 복원 · 요청함 연결 · 지금/예약 발송 · 예약 취소. 경로·입출력은 [docs/personal-mail.md](../docs/personal-mail.md) |
| `/personal-content` | 개인 맞춤 콘텐츠 화면: 발행 글마다 추천 고객. R01 질문·R04 교류·R02 관심 주제·R06 불참 신청자 후기는 마케팅 발송, R03 도입 검토는 영업 담당 전달, R05 직무는 글 고를 때만. 수신 동의자만, 맞춤 메일에서 보낸 글 제외, 2주에 1편은 화면에서 보낼 때 막음 (`backend/app/personal_content.py`) |
| `/personal-content/drafts` | 맞춤 콘텐츠 메일 초안 저장 (`backend/app/personal_content_drafts.py`, `content_mail_drafts` 표). `GET`(전체 초안 `items`) · `PUT /{recommendationId}`(ContentMailDraft 한 건) · `PUT`(본문 `{drafts: []}`, 일괄 생성용, 한 트랜잭션. `?legacy=true`는 브라우저에 남은 초안 옮기기: DB에 없는 것만 넣고 발송·예약 시각 유지). `updatedAt`과 `sentAt`(발송 완료로 바뀔 때)은 서버가 기준일 + 실제 시각으로 정함. 기준일 이전 예약 422, 발송 완료를 다른 상태로 되돌리면 409 |
| `/newsletters` | 뉴스레터 저장 (`backend/app/newsletters.py`, `newsletters` 표). `GET /newsletters`(목록 요약, record 제외) · `GET /newsletters/{id}`(NewsletterRecord 통째) · `POST /newsletters`(빈 초안, 본문 `{record}`를 주면 그 초안. 같은 id 409) · `PUT /newsletters/{id}`(record 통째 저장, 지난 호·발송 완료 409) · `DELETE /newsletters/{id}`(작성 대기 초안만, 아니면 409). `createdAt`·`updatedAt`은 기준일, `sentAt`·`reviewRequestedAt`은 저장할 때 서버가 기준일 + 실제 시각으로 정함(화면이 보낸 값은 무시). 만든 지 하루가 지난 빈 초안은 `GET /newsletters` 때 지움, `recipient_count`는 저장할 때 `/newsletter/audience/preview`와 같은 함수로 계산(지난 호 NULL). 지난 호(5·6월호)는 서버 시작 때 넣음 |
| `/dashboard` | 홈 화면 집계 (읽기만 함, `backend/app/dashboard.py`). `today`, `tasks`(처리 대기 카드: `key`, `href`, `team`?, `count`, `unit`, `tone`, `ready`, `reason`?, 맞춤 메일만 `done`·`total` = 끝난 행사 받는 사람 중 완료·전체), `events`(`total` + 행사별 후속 진행 최대 3개: 감사 메일·설문 `응답 수 / 참석 인원`·맞춤 메일 상태), `schedules`(감사 메일 기한·맞춤 메일 기한·맞춤 콘텐츠 회차·행사 개최). 아래 "홈 집계 규칙" 참고 |
| `/newsletter/audience` | 뉴스레터 수신 대상: 수신 동의 고객별 직무(직함 사전)·산업군(KSIC 묶음)·관심 주제(사전 질문·설문 Q5 → Q01~Q08). 직함 사전은 `backend/app/audience.py`의 `TITLE_ROLE` 한 곳에서 관리하고 개인 맞춤 콘텐츠도 같은 기준을 씀 |

업로드 뒤 자동 분석 (`backend/app/auto_analysis.py` `after_save`, AI 안 씀):
- 참석 명단 저장 → 그 행사 사전 질문 분류(`question_analysis`, 요청 안에서 실행)
- 참석 명단·설문 파일·설문 가져오기(새 응답이 있을 때)·발행 글 저장 → 뉴스레터 키워드 후보 다시 만들기(`--build-simple`과 같은 것, 백그라운드. 도는 중에 온 요청은 끝난 뒤 한 번으로 합침)
- 저장 응답의 `autoAnalysis` `{lines, failed}`에 결과 한 줄씩. 분석이 실패해도 업로드는 저장된 채이고 "자동 분석 실패: …" 한 줄
- 백그라운드 작업 상태는 `analysis_jobs` 표. 서버를 다시 시작하면 남은 `running`은 `failed`
- 참석 명단·설문·발행 글·후속 연락 기록·행사 등록 뒤 맞춤 메일 초안도 백그라운드로 맞춤 (`analysis_jobs` kind `custom_mails`, `generate.py`). 같은 작업이 영업 후보(`sales_candidates`)도 event_id 기준으로 맞춤: 새 후보 추가, 근거 갱신, 더는 영업이 아닌 후보 중 손대지 않은 것만 삭제 (AI 없음). 영업 수요 분류(S01~S06)는 자동으로 안 돌림

감사 메일 상태 규칙 (`backend/app/thanks.py` `event_status`, 행사 단위, `/thanks`와 `/dashboard`가 같은 함수를 씀):
- `draft` 초안 없음 / `review` 초안은 있고 유효한 승인 없음 / `scheduled` 예약 시각 전 / `sent` 지금 발송했거나 예약 시각이 지남 (`mail_approvals.py` `event_state`)
- 원본 기록(`events.thanks_mail_sent='Y'`이고 `thanks_mail_date <= 기준일`)도 `sent` (`sentSource: "record"`, `sentAt` = 원본 발송일). 시스템 승인이 있으면 그쪽이 우선(`"approval"`)
- 참석 명단 업로드 기록(`event_uploads`, kind=`attendance`)이 없는 행사는 DB에 초안이 있어도 무시 → `draft`, 초안 0건, 받는 사람 없음
- 초안(받는 사람·설문 응답 여부·문안)은 DB 기준으로 계산합니다 (`backend/db/event_data.py` `sync_thanks_drafts`). 설문 응답 여부 = 그 행사·이메일 응답이 `surveys`에 있고 응답일 ≤ 기준일. 명단 업로드·설문 업로드·가져오기·`load.py` 때 다시 맞추며, 발송 완료 행사(원본 기록 포함)의 초안은 바꾸지 않습니다
- `phase`: 행사일 > 기준일이면 `before`, 아니면 `after`
- 행사 성과(`/event-performance/{id}`)의 `thankYouStats`도 원본 발송 기록을 같은 판정으로 씁니다: 초안이 참석자 전체를 덮는 행사는 제외를 뺀 대상 전원이 발송 완료, `sentAt` = 원본 발송일, 소요 일수·기한 준수는 날짜 기준(발송일이 기한 날짜보다 뒤면 기한 지남)
- 승인 당시 `body_hash`(제목+본문)가 지금 초안과 다르면 승인 무효(`approvalInvalid`) → 발송 전이면 행사는 `review`. 이미 발송된 행사는 `sent` 유지
- 시간은 Asia/Seoul, 저장 형식 `YYYY-MM-DD HH:MM:SS`. **실제 메일은 보내지 않고 상태만 기록합니다.**
- 먼저 `build_thanks.py` → `load.py`로 초안을 DB에 넣어야 합니다 (메일 표가 없으면 503).
- 문안 수정: 행사별 문안은 `thanks_settings`, 설문·발표 자료 링크와 자료 공유 여부는 `event_mail_settings`(둘 다 행사당 1행)에 저장합니다. 메일 구성 4가지·자리 표시·검사 규칙은 [docs/thank-you-mail.md](../docs/thank-you-mail.md)의 "메일 구성"과 "화면에서 문안·설정 고치기"

홈 집계 규칙 (`/dashboard`, 기준일 T = `today()`):
- T 이후 날짜의 기록(감사 메일 발송일, 설문 응답, 후속 연락, 발행 글, 행사)은 계산에서 뺍니다. 끝난 행사 = `event_date <= T`
- "끝났다" 기준은 원본 기록과 이 시스템의 승인 기록을 둘 다 인정합니다
  - 감사 메일(행사): `thanks_mail_sent='Y'`이고 `thanks_mail_date <= T`, 또는 `mail_approvals` 상태가 `sent` (위 감사 메일 상태 규칙, `/thanks`와 같은 `event_status`)
  - 맞춤 메일(사람): `personal_mail_drafts`에서 발송(시뮬레이션)된 사람. 대상은 `/personal-mail`과 같은 받는 사람(제외한 사람 빼고, `event_summaries` 같은 함수). 참석 명단이 없는 행사는 작성 대기
  - 맞춤 콘텐츠: `/personal-content`의 이번 회차 추천(`primary`, 제외 사유 없음)을 T 기준 기록으로 다시 계산(`build_personal_content(as_of=T)`)하고, 이번 회차 기간(직전 회차 다음 날 ~ 회차일, 첫 회차는 시작 제한 없음)에 `content_mail_drafts`에서 어느 글이든 발송 완료(발송일)·발송 예정(예약일)·발송 제외(마지막 저장일)인 사람은 뺍니다. 발송 제외도 그 기간에만 빼고 다음 회차에는 다시 셉니다
- 기한: 감사 메일 = 행사일 + 1일 12:00, 맞춤 메일 = 행사 다음 날부터 영업일 5일째 23:59 (REQ-A16, 12/2 7 → 5영업일. 3영업일째 목표가 지나면 '발송 늦음', 주말·org.json holidays 제외, `mail_approvals.personal_mail_deadline`, `/personal-mail`·`/thanks`의 `personalMailDeadline`·홈 공통)
- 맞춤 콘텐츠 회차: 첫 행사일 + 7일부터 14일마다 (REQ-B04). T 이후(T 포함) 가장 가까운 회차 하나, 보낼 추천이 있을 때만 일정에 넣습니다
- 안 끝난 일은 기한이 지나도 남기고 `기한 지남`(`danger`)으로 표시합니다. 기한 시각이 지나야 지남입니다. `tone`은 `frontend/DESIGN_RULES.md` 3-2장 값
- 표 정렬: 기한 지난 행사(최근 행사 먼저) → 남은 기한이 가까운 순 → 최근 행사. 뉴스레터 카드는 `newsletters` 표의 검토 대기 + 발송 예정 수(지난 호 제외)

`/customers` 필드 참고:
- `interests`: 그 고객의 설문 Q5(듣고 싶은 주제)를 중복 없이 최근 응답 순으로 `", "` 연결 (설문이 없거나 Q5가 비면 `""`)
- `existingCustomer`: DB에 등록된 행사 중 참석(`attended='Y'`) 2회 이상이면 `"Y"`, 아니면 `"N"`
- `role` 필드는 없음 (직무 분류는 화면에서 계산)

설정은 루트 `.env`의 `DB_PATH`(DB 위치), `CORS_ORIGINS`(허용할 화면 주소, 기본 `http://localhost:3000`, `http://127.0.0.1:3000`)입니다. `.env.example` 참고.
- `DEMO_TODAY`: 시연용 기준일(`YYYY-MM-DD`, 예: `2026-07-09`). 비우면 실제 오늘(Asia/Seoul). 날짜만 바뀌고 시·분·초는 실제 현재 시각이며, 마감 지남·예약 시각 검사에 쓰입니다. 형식이 틀리면 서버가 시작되지 않습니다. `/health`의 `today`·`demo`로 확인.
- 다른 코드에서 기준일·현재 시각 쓰기: `from backend.db.conn import today, now`

### 시연 초기화
시연(명단 업로드·승인·가져오기)을 여러 번 반복할 때, DB를 기준일 9/24 기준본 상태로 되돌립니다.
- **기준본** = 빈 DB에 00~04 파일을 화면 업로드(API)로만 넣은 상태입니다 (E01~E06 업로드만 한 상태, `backend/db/build_base.py`가 만듦). 승인·발송·제외·편집·부서 요청·새 뉴스레터·[분석하기] 같은 사람이 한 작업은 없습니다. 맞춤 메일 초안·영업 후보 등 업로드 뒤 자동 실행 결과와, 고객 회신 24건(문의 미확인 19: 기한 지남 7·답변 늦음 1·기한 전 11 (12/2 기한 지남 7 → 5영업일 반영, 회신 날짜는 링크용 DB를 만들 때 다시 맞춤), 답변 불필요 5)만 기본값으로 들어 있습니다.
- E06도 기준본에 들어 있습니다(행사 6개, 감사 메일 초안 25건, 맞춤 메일 받는 사람 14명). 기준일 뒤 날짜의 기록(E06 감사 메일 발송일, 9/26·9/28 발행 글, 9/30 이후 연락, 9/26·9/28 설문 응답 3건)만 없습니다.
- 파일은 `data/processed/ieum_demo_base.db`입니다(`data/processed/`는 git에 올라가지 않음).
```bash
# 1. API 서버 끄기 (Ctrl+C)
python backend/db/reset_demo.py          # 2. 기준본 → ieum.db 복사 + .env DEMO_TODAY=2026-09-24 (직전 DB 는 ieum_before_reset.db 로 남김)
source .venv/bin/activate && uvicorn backend.app.main:app --reload   # 3. 서버 다시 켜기
```
- 스크립트 없이 하려면: 서버 끄기 → `data/processed/ieum_demo_base.db`를 `data/processed/ieum.db`로 복사 → `.env`의 `DEMO_TODAY=2026-09-24` → 서버 켜기
- 초기화하면 시연 중 만든 것(승인·업로드·뉴스레터·문의 처리 등)은 모두 지워지고 기준본 상태가 됩니다.
- 기준본을 다시 만들기: 아래 "기준본 다시 만들기" (`python -m backend.db.build_base --db <새 경로>`, 엑셀 폴더는 `--in`). 만든 DB를 기준본으로 쓰려면 `ieum_demo_base.db`로 복사하세요.
- 기준본을 지금 `ieum.db` 상태로 바꿀 때만(권장하지 않음, 작업 상태가 섞임): `python backend/db/reset_demo.py --save`

### 기준본 다시 만들기: `backend/db/build_base.py`
빈 DB에 파일 업로드만 해서(사람이 한 작업 없이) 기준일 9/24 기준본을 만듭니다. 서버 없이 업로드 API 함수를 그대로 부르므로 서버는 끄거나 켜 둬도 상관없지만, 만드는 DB 파일은 새 경로여야 합니다.
```bash
python -m backend.db.build_base --db data/processed/new_base.db          # [--in data/raw] [--today 2026-09-24] [--exclude <행사ID ...>] [--skip-replies]   # 기본은 제외 없음(E01~E06 전부)
cp data/processed/new_base.db data/processed/ieum_demo_base.db            # 쓰려면: 기준본 파일로 복사한 뒤 reset_demo.py (서버는 끄고)
```
- 순서: 빈 DB(`init`) → 00 행사목록(기본은 전부, `--exclude`로 준 행사만 메모리에서 뺌, 원본 파일은 그대로) → 01 명단 E01~E06 → 02 설문 → 03 발행 글 → 04 후속 연락 기록 → 자동 실행(사전 질문 분류·키워드 후보·맞춤 메일 초안·영업 후보) 끝날 때까지 기다림 → 고객 회신 들여오기(`out/reply_results.json`, `data/test/test_replies.json`).
- [분석하기](설문 희망 주제·영업 수요)는 돌리지 않고, 승인·발송·편집 같은 작업도 없습니다.
- **AI 키(`OPENAI_API_KEY`)가 있으면** 맞춤 메일 초안 문장을 AI 로 만들고(약 3분, 호출 130여 회), **없으면** 기본 문장으로 진행합니다. 시연용은 키를 켜고 만드세요.
- 기준일 뒤 날짜의 기록(E06 감사 메일 발송일, 9/26·9/28 발행 글, 9/30 이후 연락)은 업로드 규칙대로 들어가지 않습니다. 이미 있는 `--db` 경로는 거부하고, 실패하면 아무것도 남기지 않습니다.

### 2. 감사 메일: `backend/thanks_mail/` → `out/thanks_mails.csv` (검토용), DB 초안은 `load.py`
```bash
python backend/thanks_mail/build_thanks.py   # 검토용 CSV (load.py 는 이 CSV 를 읽지 않음)
python backend/db/load.py                    # 감사 메일 초안을 DB 기준으로 맞춤 (mail_drafts, mail_type='thanks')
```
옵션: `--config`, `--template`, `--signature`, `--out` (다른 설정·문안으로 시험할 때)

#### load.py 가 지키는 데이터
| 표 | load.py 동작 |
|---|---|
| `events`, `companies`, `customers`, `participation`, `interactions`, `contents` | CSV로 비우고 다시 넣음. 단 **화면에서 참석 명단을 업로드한 행사**(`event_uploads` attendance source `upload`)는 DB에 있던 명단을 그대로 다시 넣고, 그 사람들의 `customers`·`companies`와 그 행사 신청·참석 인원을 명단 기준으로 다시 계산 |
| `surveys` | **비우지 않음.** 처음 한 번(`event_uploads`에 survey `initial_load` 기록이 없을 때)만 CSV 중 응답일 ≤ `config.json` `initial_uploads.survey_until`(2026-09-17, 초기 적재 때만 쓰는 값)인 응답을 넣고 행사별 survey `initial_load` 기록. 그 뒤로는 화면의 가져오기·파일 업로드로만 늘어남 |
| `mail_drafts` (thanks) | CSV를 읽지 않고 행사마다 DB 기준으로 맞춤(`event_data.sync_thanks_drafts`). 바뀐 사람만 승인 무효, 발송 완료 행사는 그대로, 명단 기록 없는 행사는 초안 없음. custom·content 초안은 건드리지 않음 |
| `mail_approvals`, `thanks_exclusions`, `thanks_settings`, `event_mail_settings`, `event_uploads`, `survey_connections`, `newsletters`, `content_mail_drafts` | 비우지 않음 |
- 처음 한 번만 넣는 값: `event_uploads`에 `config.json` `initial_uploads.attendance` 행사(E01~E05)의 참석 명단 기록(`source='initial_load'`), `event_mail_settings`에 행이 없는 행사의 `config.json` `links`(자료 공유 `Y`, `links`에 없으면 빈 링크). 맞춤 메일 기존 발송 간주(`personal_mail_record_sent`)는 처음 넣을 때만 `backend/app/personal_mail_config.json` 값, 새 행사는 `N`.

### 3. 출석자별 후속 연락 계획: `backend/pre_question/` → `out/followup_plan.csv`
```bash
python backend/pre_question/plan_followups.py [--out out/followup_plan]
```

### 4. 맞춤 메일 + 영업 전달: `backend/custom_mail/` → `out/custom_mails.csv`, `out/sales_handoff.csv`
> 아래는 파일(`data/processed/*.csv`)로 만드는 원본 실행입니다 (`out/sales_handoff.csv` 는 여기서만 만들어짐). 화면에서 쓰는 초안은 `generate.py` 가 같은 규칙(`build_mails.py`)으로 DB 에서 만들어 `custom_mail_rows` 에 저장하고, 같은 실행에서 나온 영업 전달 행으로 `sales_candidates` 도 맞춥니다 (`python -m backend.sales.load` 는 CSV 로 한 번 넣는 용도).
```bash
python backend/custom_mail/build_mails.py                   # 메일 보내는 날까지 발행된 글만 사용 (실제 상황)
python backend/custom_mail/build_mails.py --as-of today     # 지금 있는 글 전부 사용 (다음 행사 시연용)
python backend/custom_mail/build_mails.py --include-drafts  # 검수 전 답변을 미리 보는 용도(시연·발송용 아님)
```
내부에서 3번(`plan_followups.py`)을 먼저 돌립니다.

### 5. 회신 분류: `backend/reply_classifier/` → `out/reply_results.json` / `.csv`
```bash
python backend/reply_classifier/classify_replies.py data/test/test_replies.json  # [--out out/reply_results] [--today YYYY-MM-DD] [--no-llm]
python backend/reply_classifier/evaluate.py data/test/test_replies.json --no-llm # 정확도 측정 (규칙만)
```

### 6. 개인 맞춤 콘텐츠 외부 글: `backend/personal_content/` → `content_notes.json`
```bash
python backend/personal_content/fetch_external.py --dry-run   # 믿을 곳 목록(sources.json)의 RSS에서 새 글 확인 + AI 초안 미리 보기
python backend/personal_content/fetch_external.py             # AI 초안을 content_notes.json 에 검수 전(draft)으로 저장
```
지금은 켜진 출처가 없습니다 (자사 블로그 주소 연결 전). `OPENAI_API_KEY` 가 없으면 새 글 목록만 보여 주고 저장하지 않습니다. 글 한 편당 AI를 한 번만 부릅니다.
외부 글은 중립적인 언론·연구기관·공공기관·협회의 1년 이내 무료 자료만 사람이 골라 `content_notes.json` 에 넣습니다 (교육·컨설팅처럼 겹치는 사업을 하는 회사 글은 제외).
글별 메일 문장(제목·장면 한 줄·핵심)은 `content_notes.json` 에서 고칩니다. 문장이 있는 글은 메일이 그 문장으로, 없는 글은 기본 문안으로 만들어집니다.

### 평가·테스트 도구
```bash
python backend/pre_question/evaluate_pre.py data/test/pre_question_tests.json   # 사전 질문 분류 채점 ('문장 사전만' vs '사전 + AI')
python backend/test_data/make_pre_question_tests.py                             # 사전 질문 시험지 생성 (data/test/pre_question_tests.json을 덮어씀)
```

## 기능 폴더

| 폴더 | 하는 일 | 담당 | 문서 |
|---|---|---|---|
| `data/` | 원본 엑셀 → 표준 표·통합 프로필, 회사 산업군 분류 | 나혜 | [docs/data-schema.md](../docs/data-schema.md) |
| `thanks_mail/` | 감사 메일 초안 | 나혜 | [docs/thank-you-mail.md](../docs/thank-you-mail.md) |
| `custom_mail/` | 맞춤 메일 초안 + 영업 전달 패키지 | 소민 | [docs/custom-mail.md](../docs/custom-mail.md) |
| `pre_question/` | 사전 질문 분류 → 출석자별 후속 연락 계획 | 소민 | [docs/pre-question.md](../docs/pre-question.md) |
| `reply_classifier/` | 회신 메일 분류 + 답변 초안 | 소민 | [docs/reply-classifier.md](../docs/reply-classifier.md) |
| `test_data/` | 사전 질문 시험지 생성 | 소민 | — |
| `config/` | 여러 화면이 같이 쓰는 회사 기준 설정 (부서 5개·직무 7개, `org.json` + 읽는 함수 `org.py`) | 나혜 | [docs/org-standard.md](../docs/org-standard.md) |
