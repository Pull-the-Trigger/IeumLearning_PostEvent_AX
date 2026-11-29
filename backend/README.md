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

LLM 설정은 루트 `.env`에 `OPENAI_API_KEY`, `OPENAI_MODEL`을 적습니다. 키가 없으면 LLM 없이 실행됩니다.

## 실행 순서

원본 엑셀을 `data/raw/`에 넣은 뒤 아래 순서로 실행합니다.

### 1. 데이터 준비: `backend/data/` → `data/processed/`
```bash
python backend/data/build_profile.py                # 변환 + 산업군 분류 + 통합 프로필 + 확인 출력
python backend/data/build_profile.py --no-classify  # LLM 산업군 분류 없이 실행
python backend/data/build_profile.py --make-test    # 테스트 명단(E07)을 다시 만들 때
python backend/data/make_ksic.py                    # KSIC 엑셀이 바뀌었을 때만 (backend/data/ksic.json 재생성)
python backend/db/load.py                           # build_profile.py 다음에: data/processed/*.csv → SQLite (data/processed/ieum.db)
                                                    # out/thanks_mails.csv 가 있으면 감사 메일 초안도 넣음 (없으면 안내만, 2번 뒤 다시 실행)
```

### API 서버 (데이터 관리·감사 메일 승인·개인 맞춤 메일·개인 맞춤 콘텐츠 화면용): `backend/app/` ← `data/processed/ieum.db`, `out/custom_mails.csv`

> **현재 로그인·접근 제한 없음. 로컬 개발·시연용이며 서버 배포 전 인증 필요.**

```bash
python backend/db/load.py              # DB가 없거나 CSV가 바뀌었으면 먼저
python backend/custom_mail/build_mails.py --include-drafts  # /personal-mail 용 맞춤 메일 초안 (out/custom_mails.csv)
uvicorn backend.app.main:app --reload  # http://127.0.0.1:8000 (문서 페이지: /docs)
```
조회는 GET, 감사 메일 승인·취소·문안 저장만 POST입니다. 응답 필드는 화면 타입과 같은 camelCase입니다.

| 주소 | 내용 |
|---|---|
| `/health` | 서버·DB 확인 (DB가 없으면 503) |
| `/events` | 행사 |
| `/customers` | 고객 (산업군, 신청·참석 횟수, 설문 응답 여부 포함) |
| `/participation` | 행사별 신청 (행사명, 설문 답, 후속연락 메모 포함) |
| `/surveys` | 설문 응답 (행사명, 고객 연결 상태 포함) |
| `/interactions` | 후속 연락 기록 (행사명 포함) |
| `/contents` | 발행 글 |
| `GET /thanks` | 감사 메일 행사별 요약: `eventId`, `eventName`, `eventDate`, `draftCount`, `excludedCount`, `status`, `sendBy`, `sendByPassed`, `scheduledAt`(있으면), `sentAt`(있으면), `phase`(`before` 행사 전 / `after`), `sentSource`(발송 완료일 때 `approval` 시스템 승인 / `record` 원본 기록), `attendance`(`uploaded`, 올라왔으면 `fileName`·`rowCount`·`uploadedAt`·`source`), `slidesShared` |
| `GET /thanks/{event_id}` | 위 요약 + `recipients`: `draftId`, `email`, `name`, `company`, `title`, `subject`, `body`, `sender`, `surveyIncluded`, `approvalStatus`(`none`/`scheduled`/`sent`/`excluded`), `approvalInvalid` |
| `POST /thanks/{event_id}/approve` | 본문 `{mode: "now" \| "scheduled", scheduledAt?: "YYYY-MM-DD HH:MM", excludedEmails?: []}`. 과거 예약 400, 발송 기한 이후 예약은 저장 + `warnings`, 이미 발송(원본 기록 포함) 409, 참석 명단이 안 올라온 행사 409, 발송 예정이면 덮어씀 |
| `POST /thanks/{event_id}/cancel` | 발송 예정(예약 시각 전)일 때만 그 행사 승인 기록 삭제. 발송 완료 409 |
| `GET /thanks/{event_id}/template` | 그 행사 감사 메일 문안: `customized`(저장된 문안이면 true, 아니면 template.txt 기본값), `subjectTemplate`, `bodyTemplate`(서명 앞까지), `surveyAskBlock`, `updatedAt`(있으면), `placeholders`(칸별 쓸 수 있는 자리 표시), `fixed`(`surveyThanksBlock`, `signature`, `slidesSharedBlock`, `slidesUnsharedBlocks: {instructor, other}`, 수정 불가). 자료·설문 설정도 같이: `slidesUrl`, `surveyUrl`, `slidesShared`, `unsharedReason` (`event_mail_settings`) |
| `POST /thanks/{event_id}/template` | 본문 `{subjectTemplate, bodyTemplate, surveyAskBlock, slidesUrl?, surveyUrl?}`. 문안은 `thanks_settings`, 링크를 보내면 `event_mail_settings`에 저장 → 그 행사 초안 전체 다시 만들기(제목·본문이 바뀐 사람만 승인 무효). 응답 = 위 내용 + `status`, `invalidatedCount`, `warnings`(글쓰기 기준). 모르는 자리 표시·빈 칸·`{자료 문단}`/`{설문 문단}`이 한 번이 아님·http/https 아닌 링크 400, 발송 완료(원본 기록 포함) 409 |
| `POST /thanks/{event_id}/template/reset` | 저장된 문안만 삭제 → 기본 문안으로 다시 만들기 (자료·설문 설정은 그대로). 응답 형식 같음. 발송 완료 409 |
| `GET /thanks/{event_id}/settings` | 그 행사 자료·설문 설정: `eventId`, `surveyUrl`, `slidesUrl`, `slidesShared`(bool), `unsharedReason`(`instructor` 강사 요청 / `other` 기타 / null), `updatedAt`(DB에 행이 있으면) |
| `POST /thanks/{event_id}/settings` | 본문 `{surveyUrl, slidesUrl?, slidesShared, unsharedReason?}`. `event_mail_settings`에 저장 → 그 행사 초안 전체 다시 만들기(제목·본문이 바뀐 사람만 승인 무효). 응답 = 위 내용 + `status`, `invalidatedCount`, `warnings`. 설문 링크 없음·공유인데 자료 링크 없음·미공유인데 사유 없음·http/https 아닌 링크 400, 발송 완료(원본 기록 포함) 409 |
| `/personal-mail` | 개인 맞춤 메일 화면: 행사별 받는 사람(맞춤 메일 대상만), AI 초안, 갈래·약속·승인 방식. DB가 아니라 `out/custom_mails.csv`를 읽음 (`backend/app/personal_mail.py`) |
| `/personal-content` | 개인 맞춤 콘텐츠 화면: 발행 글마다 추천 고객. R01 질문·R04 교류·R02 관심 주제·R06 불참 신청자 후기는 마케팅 발송, R03 도입 검토는 영업 담당 전달, R05 직무는 글 고를 때만. 수신 동의자만, 맞춤 메일에서 보낸 글 제외, 2주에 1편은 화면에서 보낼 때 막음 (`backend/app/personal_content.py`) |
| `/dashboard` | 홈 화면 집계 (읽기만 함, `backend/app/dashboard.py`). `today`, `tasks`(처리 대기 카드: `key`, `href`, `team`?, `count`, `unit`, `tone`, `ready`, `reason`?, 맞춤 메일만 `done`·`total` = 끝난 행사 받는 사람 중 완료·전체), `events`(`total` + 행사별 후속 진행 최대 3개: 감사 메일·설문 `응답 수 / 참석 인원`·맞춤 메일 상태), `schedules`(감사 메일 기한·맞춤 메일 기한·맞춤 콘텐츠 회차·행사 개최). 아래 "홈 집계 규칙" 참고 |

감사 메일 상태 규칙 (`backend/app/thanks.py` `event_status`, 행사 단위, `/thanks`와 `/dashboard`가 같은 함수를 씀):
- `draft` 초안 없음 / `review` 초안은 있고 유효한 승인 없음 / `scheduled` 예약 시각 전 / `sent` 지금 발송했거나 예약 시각이 지남 (`mail_approvals.py` `event_state`)
- 원본 기록(`events.thanks_mail_sent='Y'`이고 `thanks_mail_date <= 기준일`)도 `sent` (`sentSource: "record"`, `sentAt` = 원본 발송일). 시스템 승인이 있으면 그쪽이 우선(`"approval"`)
- 참석 명단 업로드 기록(`event_uploads`, kind=`attendance`)이 없는 행사는 DB에 초안이 있어도 무시 → `draft`, 초안 0건, 받는 사람 없음
- `phase`: 행사일 > 기준일이면 `before`, 아니면 `after`
- 승인 당시 `body_hash`(제목+본문)가 지금 초안과 다르면 승인 무효(`approvalInvalid`) → 발송 전이면 행사는 `review`. 이미 발송된 행사는 `sent` 유지
- 시간은 Asia/Seoul, 저장 형식 `YYYY-MM-DD HH:MM:SS`. **실제 메일은 보내지 않고 상태만 기록합니다.**
- 먼저 `build_thanks.py` → `load.py`로 초안을 DB에 넣어야 합니다 (메일 표가 없으면 503).
- 문안 수정: 행사별 문안은 `thanks_settings`, 설문·발표 자료 링크와 자료 공유 여부는 `event_mail_settings`(둘 다 행사당 1행)에 저장합니다. 메일 구성 4가지·자리 표시·검사 규칙은 [docs/thank-you-mail.md](../docs/thank-you-mail.md)의 "메일 구성"과 "화면에서 문안·설정 고치기"

홈 집계 규칙 (`/dashboard`, 기준일 T = `today()`):
- T 이후 날짜의 기록(감사 메일 발송일, 설문 응답, 후속 연락, 발행 글, 행사)은 계산에서 뺍니다. 끝난 행사 = `event_date <= T`
- "끝났다" 기준은 원본 기록과 이 시스템의 승인 기록을 둘 다 인정합니다
  - 감사 메일(행사): `thanks_mail_sent='Y'`이고 `thanks_mail_date <= T`, 또는 `mail_approvals` 상태가 `sent` (위 감사 메일 상태 규칙, `/thanks`와 같은 `event_status`)
  - 맞춤 메일(사람): 그 행사의 후속 연락 기록(`interactions`)이 행사일~T 사이에 있음, 또는 `mail_approvals`의 `custom:행사:이메일`이 `sent`. 대상은 `/personal-mail`과 같은 받는 사람
  - 맞춤 콘텐츠: `/personal-content`의 이번 회차 추천(`primary`, 제외 사유 없음)을 T 기준 기록으로 다시 계산(`build_personal_content(as_of=T)`)하고, 이번 회차에 `content:` 승인이 `sent`인 사람은 뺍니다
- 기한: 감사 메일 = 행사일 + 1일, 맞춤 메일 = 행사일 + 7일 (인터뷰 7). ※ REQ-A16의 "다음 날부터 영업일 3일"(`custom_mails.csv`의 `send_by`)과 다릅니다. 시작점 확인이 끝나면 `dashboard.py`의 `PERSONAL_MAIL_DAYS`를 맞춥니다
- 맞춤 콘텐츠 회차: 첫 행사일 + 7일부터 14일마다 (REQ-B04). T 이후(T 포함) 가장 가까운 회차 하나, 보낼 추천이 있을 때만 일정에 넣습니다
- 안 끝난 일은 기한이 지나도 남기고 `기한 지남`(`danger`)으로 표시합니다. 기한 당일은 지남이 아닙니다. `tone`은 `frontend/DESIGN_RULES.md` 3-2장 값
- 표 정렬: 기한 지난 행사(최근 행사 먼저) → 남은 기한이 가까운 순 → 최근 행사. 뉴스레터·문의·부서 요청·부서 회신은 DB에 데이터가 없어 `ready: false`

`/customers` 필드 참고:
- `interests`: 그 고객의 설문 Q5(듣고 싶은 주제)를 중복 없이 최근 응답 순으로 `", "` 연결 (설문이 없거나 Q5가 비면 `""`)
- `existingCustomer`: DB에 등록된 행사 중 참석(`attended='Y'`) 2회 이상이면 `"Y"`, 아니면 `"N"`
- `role` 필드는 없음 (직무 분류는 화면에서 계산)

설정은 루트 `.env`의 `DB_PATH`(DB 위치), `CORS_ORIGINS`(허용할 화면 주소, 기본 `http://localhost:3000`, `http://127.0.0.1:3000`)입니다. `.env.example` 참고.
- `DEMO_TODAY`: 시연용 기준일(`YYYY-MM-DD`, 예: `2026-07-09`). 비우면 실제 오늘(Asia/Seoul). 날짜만 바뀌고 시·분·초는 실제 현재 시각이며, 마감 지남·예약 시각 검사에 쓰입니다. 형식이 틀리면 서버가 시작되지 않습니다. `/health`의 `today`·`demo`로 확인.
- 다른 코드에서 기준일·현재 시각 쓰기: `from backend.db.conn import today, now`

### 2. 감사 메일: `backend/thanks_mail/` → `out/thanks_mails.csv`
```bash
python backend/thanks_mail/build_thanks.py
python backend/db/load.py                    # 감사 메일 초안을 DB(mail_drafts, mail_type='thanks')에 넣기
```
옵션: `--config`, `--template`, `--signature`, `--out` (다른 설정·문안으로 시험할 때)

`load.py`는 `mail_drafts`의 thanks 행만 지우고 다시 넣습니다. 승인 기록(`mail_approvals`), 화면에서 고친 문안(`thanks_settings`), 행사별 자료·설문 설정(`event_mail_settings`), 참석 명단·설문 업로드 기록(`event_uploads`)은 지우지 않습니다.
- 처음 한 번만 넣는 값: `event_uploads`에 `config.json` `initial_uploads` 행사(E01~E05)의 참석 명단 기록(`source='initial_load'`, 파일 이름·행 수는 `participation`에서), `event_mail_settings`에 행이 없는 행사의 `config.json` `links`(자료 공유 `Y`). 이미 있으면 그대로 둡니다.
- 초안 제목·본문은 CSV 원문이 아니라 DB 설정(문안 + 자료·설문 설정, 없으면 기본값)으로 모두 다시 만들어 넣습니다(화면 저장과 같은 함수).
- 다른 위치의 CSV는 `--thanks-csv`로 지정합니다.

### 3. 출석자별 후속 연락 계획: `backend/pre_question/` → `out/followup_plan.csv`
```bash
python backend/pre_question/plan_followups.py [--out out/followup_plan]
```

### 4. 맞춤 메일 + 영업 전달: `backend/custom_mail/` → `out/custom_mails.csv`, `out/sales_handoff.csv`
```bash
python backend/custom_mail/build_mails.py                   # 메일 보내는 날까지 발행된 글만 사용 (실제 상황)
python backend/custom_mail/build_mails.py --as-of today     # 지금 있는 글 전부 사용 (다음 행사 시연용)
python backend/custom_mail/build_mails.py --include-drafts  # 검수 전 답변까지 넣어 미리 보기
```
내부에서 3번(`plan_followups.py`)을 먼저 돌립니다.

### 5. 회신 분류: `backend/reply_classifier/` → `out/reply_results.json` / `.csv`
```bash
python backend/reply_classifier/classify_replies.py data/test/test_replies.json  # [--out out/reply_results] [--today YYYY-MM-DD]
python backend/reply_classifier/evaluate.py data/test/test_replies.json          # 정확도 측정
```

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
| `reply_classifier/` | 회신 메일 분류 + 답장 초안 | 소민 | [docs/reply-classifier.md](../docs/reply-classifier.md) |
| `test_data/` | 사전 질문 시험지 생성 | 소민 | — |
