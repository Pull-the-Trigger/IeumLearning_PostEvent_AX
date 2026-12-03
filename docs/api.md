# API 정리 (`backend/app/`)

서버를 켜는 법은 [backend/README.md](../backend/README.md)에 있습니다. 여기서는 주소와 응답, 상태 규칙만 모아 둡니다.

> **현재 로그인·접근 제한 없음. 로컬 개발·시연용이며 서버 배포 전 인증 필요.**

조회는 GET, 감사 메일 승인·취소·문안 저장·파일 업로드·가져오기는 POST입니다(뉴스레터 저장은 PUT·DELETE, 맞춤 콘텐츠 초안 저장은 PUT도 씁니다). 응답 필드는 화면 타입과 같은 camelCase입니다.
파일 업로드는 `multipart/form-data`의 `file` 칸으로 보냅니다 (`python-multipart` 필요, `pip install -r backend/requirements.txt`).

| 주소 | 내용 |
|---|---|
| `/health` | 서버·DB 확인 (DB가 없으면 503) |
| `/events` | 행사 |
| `POST /events` | 행사 한 건 등록·갱신 (`backend/app/event_registry.py`). 본문 `{eventId?, eventName, eventDate, eventType?, appliedCount?, attendedCount?, thanksMailDate?, surveyCount?, note?}`. `eventId`를 비우면 다음 번호(테스트 행사 번호 E07은 건너뜀). 같은 ID면 보낸 칸만 갱신. 응답 `{eventId, created, warnings}` |
| `POST /events/upload/preview` · `POST /events/upload` | 00 행사목록 파일 미리보기 → 저장(같은 파일 다시 보냄). 같은 ID는 파일에 있는 열을 갱신. 응답 `rowCount`, `newEvents`, `updatedEvents`, `unchangedEvents`, `columns`, `missingColumns`, `rows`, `errors`, `warnings`, `canSave`. 오류가 한 행이라도 있으면 저장 안 함. 감사 메일 발송일은 `events.thanks_mail_date`·`thanks_mail_sent`에 저장. 저장하면 명단이 있는 행사는 신청·참석 인원을 명단 기준으로, `event_mail_settings` 기본값(`config.json` `links`에 없는 행사는 빈 링크), 후속 연락 기록 연결, 감사 메일 초안까지 맞춤 |
| `POST /contents/upload/preview` · `POST /contents/upload` | 03 발행글목록 업로드 (`backend/app/data_uploads.py`). 같은 번호(`content_id`)는 갱신, 없으면 추가. 응답 `rowCount`, `newRows`, `updatedRows`, `unchangedRows`, `columns`, `missingColumns`, `errors`, `warnings`, `canSave`. 오류가 한 행이라도 있으면 저장 안 함. 저장하면 맞춤 콘텐츠·맞춤 메일 초안도 이 표를 읽어 다시 맞춤 |
| `POST /interactions/upload/preview` · `POST /interactions/upload` | 04 후속연락기록 업로드. 파일에 ID가 없어 (행사 ID, 이름, 회사, 연락일, 방법)이 같으면 메모·결과 갱신, 없으면 다음 번호로 추가. 응답에 `linkedRows`·`unlinkedRows`(참석 명단에서 한 사람으로 찾은/못 찾은 건수) 추가. 등록 전 행사의 기록도 저장하고 나중에 연결 |
| `/customers` | 고객 (산업군, 신청·참석 횟수, 설문 응답 여부 포함) |
| `/participation` | 행사별 신청 (행사명, 설문 답, 후속연락 메모 포함) |
| `/surveys` | 설문 응답 (행사명, 고객 연결 상태 포함) |
| `/interactions` | 후속 연락 기록 (행사명 포함) |
| `/contents` | 발행 글 |
| `GET /event-performance/{event_id}/survey-analysis` · `POST` 같은 주소 | 설문 희망 주제·긍정 평가 AI 분석 (`backend/app/auto_analysis.py`). GET `{eventId, aiAvailable, pendingCount, job}` (`pendingCount` = 아직 분석 안 된 Q4·Q5 응답 수, `job` `{status: running/completed/failed, requestedCount, startedAt, completedAt}` 또는 null). POST 는 그 행사만 백그라운드 분석: OpenAI 키 없음·진행 중·분석할 응답 없음 409 |
| `GET /thanks` | 감사 메일 행사별 요약: `eventId`, `eventName`, `eventDate`, `draftCount`, `excludedCount`, `status`, `sendBy`, `sendByPassed`, `scheduledAt`(있으면), `sentAt`(있으면), `phase`(`before` 행사 전 / `after`), `sentSource`(발송 완료일 때 `approval` 시스템 승인 / `record` 원본 기록), `attendance`(`uploaded`, 업로드됐으면 `fileName`·`rowCount`·`uploadedAt`·`source`), `slidesShared`, `personalMailDeadline`(행사 다음 날부터 5영업일째 23:59, 홈과 같은 기한), `approvedBy`(이 시스템에서 승인했으면 승인한 사람 이름, 원본 기록 발송·예전 승인 기록이면 없음). `sendBy`는 초안이 없는 행사도 `config.json` 기준(행사일 다음 날 12:00)으로 나옴 |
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
| `/personal-content` | 개인 맞춤 콘텐츠 화면: 발행 글마다 추천 고객. R01 질문·R04 교류·R02 관심 주제·R06 불참 신청자 후기는 마케팅 발송, R03 도입 검토는 영업 담당 전달, R05 직무는 글 고를 때만. 수신 동의자만, 맞춤 메일에서 보낸 글 제외, 2주에 1편은 보낼 때 막음(화면과 `/personal-content/drafts` 저장 모두) (`backend/app/personal_content.py`) |
| `/personal-content/drafts` | 맞춤 콘텐츠 메일 초안 저장 (`backend/app/personal_content_drafts.py`, `content_mail_drafts` 표). `GET`(전체 초안 `items`) · `PUT /{recommendationId}`(ContentMailDraft 한 건) · `PUT`(본문 `{drafts: []}`, 일괄 생성용, 한 트랜잭션. `?legacy=true`는 브라우저에 남은 초안 옮기기: DB에 없는 것만 넣고 발송·예약 시각 유지). `updatedAt`과 `sentAt`(발송 완료로 바뀔 때)은 서버가 기준일 + 실제 시각으로 정함. 기준일 이전 예약 422, 발송 완료를 다른 상태로 되돌리면 409, 발송 완료·예약으로 새로 바꿀 때 발송 제외·검토 전·같은 사람이 기준일 앞뒤 14일 안에 다른 글을 발송·예약(날짜 모르면 포함)이면 409 |
| `/newsletters` | 뉴스레터 저장 (`backend/app/newsletters.py`, `newsletters` 표). `GET /newsletters`(목록 요약, record 제외) · `GET /newsletters/{id}`(NewsletterRecord 통째) · `POST /newsletters`(빈 초안, 본문 `{record}`를 주면 그 초안. 같은 id 409) · `PUT /newsletters/{id}`(record 통째 저장, 지난 호·발송 완료 409) · `DELETE /newsletters/{id}`(작성 대기 초안만, 아니면 409). `createdAt`·`updatedAt`은 기준일, `sentAt`·`reviewRequestedAt`은 저장할 때 서버가 기준일 + 실제 시각으로 정함(화면이 보낸 값은 무시). 만든 지 하루가 지난 빈 초안은 `GET /newsletters` 때 지움, `recipient_count`는 저장할 때 `/newsletter/audience/preview`와 같은 함수로 계산(지난 호 NULL). 지난 호(5·6월호)는 서버 시작 때 넣음 |
| `/dashboard` | 홈 화면 집계 (읽기만 함, `backend/app/dashboard.py`). `today`, `tasks`(처리 대기 카드: `key`, `href`, `team`?, `count`, `unit`, `tone`, `ready`, `reason`?, 맞춤 메일만 `done`·`total` = 끝난 행사 받는 사람 중 완료·전체), `events`(`total` + 행사별 후속 진행 최대 3개: 감사 메일·설문 `응답 수 / 참석 인원`·맞춤 메일 상태), `schedules`(감사 메일 기한·맞춤 메일 기한·맞춤 콘텐츠 회차·행사 개최). 아래 "홈 집계 규칙" 참고 |
| `/newsletter/audience` | 뉴스레터 수신 대상: 수신 동의 고객별 직무(직함 사전)·산업군(KSIC 묶음)·관심 주제(사전 질문·설문 Q5 → Q01~Q08). 직함 사전은 `backend/app/audience.py`의 `TITLE_ROLE` 한 곳에서 관리하고 개인 맞춤 콘텐츠도 같은 기준을 씀 |
| `/newsletter/keywords` · `/newsletter/title/generate` · `/newsletter/copy/generate` · `/newsletter/content/*` · `/newsletter/audience/preview` | 뉴스레터 키워드 후보·제목·문구 생성·콘텐츠 추천·수신 대상 미리보기. 설명은 `docs/newsletter-*.md` |
| `/data-uploads` | 등록 이력 조회 (`backend/app/upload_history.py`). [data-management.md](data-management.md) |
| `/inquiries` | 문의 답변 (`backend/app/inquiries.py`). 목록·`/attendees`·상세, `PUT /{id}/draft`, `POST /{id}/review`·`send`·`no-reply`·`interim`·`reflect`·`close-direct`·`department-requests`, `POST /inquiries`(한 건 등록). 흐름은 [inquiry-flow.md](inquiry-flow.md) |
| `/department-requests` | 부서별 요청함 (`backend/app/department_requests.py`). 목록, `POST /{id}/open`·`reply`·`transfer` |
| `/department-replies` | 부서 회신 모아보기 (`backend/app/department_replies.py`). 목록·상세, `POST /{case_id}/confirm` |
| `/sales/candidates` · `/sales/requests` · `/sales/performance/{event_id}` | 영업 후보·영업 요청·행사별 영업 성과 (`backend/app/sales.py`). [sales-performance.md](sales-performance.md) |
| `/event-performance/{event_id}` | 행사 성과 화면 집계 (`backend/app/main.py`). 설문 분석은 위 `survey-analysis` |

업로드 뒤 자동 분석(`autoAnalysis` 응답 한 줄, 분석 실패해도 업로드는 저장됨)은 [data-management.md](data-management.md)의 "업로드 뒤 자동 실행"에 있습니다.

감사 메일 상태 규칙 (`backend/app/thanks.py` `event_status`, 행사 단위, `/thanks`와 `/dashboard`가 같은 함수를 씀):
- `draft` 초안 없음 / `review` 초안은 있고 유효한 승인 없음 / `scheduled` 예약 시각 전 / `sent` 지금 발송했거나 예약 시각이 지남 (`mail_approvals.py` `event_state`)
- 원본 기록(`events.thanks_mail_sent='Y'`이고 `thanks_mail_date <= 기준일`)도 `sent` (`sentSource: "record"`, `sentAt` = 원본 발송일). 시스템 승인이 있으면 그쪽이 우선(`"approval"`)
- 참석 명단 업로드 기록(`event_uploads`, kind=`attendance`)이 없는 행사는 DB에 초안이 있어도 무시 → `draft`, 초안 0건, 받는 사람 없음
- 초안(받는 사람·설문 응답 여부·문안)은 DB 기준으로 계산합니다 (`backend/db/event_data.py` `sync_thanks_drafts`). 설문 응답 여부 = 그 행사·이메일 응답이 `surveys`에 있고 응답일 ≤ 기준일. 명단 업로드·설문 업로드·가져오기 때 다시 맞추며, 발송 완료 행사(원본 기록 포함)의 초안은 바꾸지 않습니다
- `phase`: 행사일 > 기준일이면 `before`, 아니면 `after`
- 행사 성과(`/event-performance/{id}`)의 `thankYouStats`도 원본 발송 기록을 같은 판정으로 씁니다: 초안이 참석자 전체를 덮는 행사는 제외를 뺀 대상 전원이 발송 완료, `sentAt` = 원본 발송일, 소요 일수·기한 준수는 날짜 기준(발송일이 기한 날짜보다 뒤면 기한 지남)
- 승인 당시 `body_hash`(제목+본문)가 지금 초안과 다르면 승인 무효(`approvalInvalid`) → 발송 전이면 행사는 `review`. 이미 발송된 행사는 `sent` 유지
- 시간은 Asia/Seoul, 저장 형식 `YYYY-MM-DD HH:MM:SS`. **실제 메일은 보내지 않고 상태만 기록합니다.**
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
