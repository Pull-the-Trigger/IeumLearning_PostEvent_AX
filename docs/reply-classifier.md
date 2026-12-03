# 회신 메일 분류 (backend/reply_classifier)

담당: 소민 · 고객 회신을 분류하고 처리할 일과 답변 초안을 만듭니다.

## 하는 일

우리가 보낸 메일(감사 메일·맞춤 메일·뉴스레터)에 고객이 회신하면, 분류하고 처리할 일과 답변 초안을 만듭니다.
**모든 답변은 초안이에요.** 문의 답변 화면에서 검토 요청 → 승인 후 발송 전에는 발송하지 않습니다 (06 글쓰기 기준).

## 입력·출력

```
backend/reply_classifier/
  rules.py             1차 규칙 분류 (인터뷰 9·10번 기준 표현만 사용, 사람·회사 이름 없음)
  llm.py               규칙으로 판단 못 한 회신만 OpenAI Structured Outputs로 분류 (키 없으면 건너뜀)
  classify_replies.py  실행 파일: 분류 → 처리 할 일 → 승인 방식 → 답변 초안
  evaluate.py          정답이 있는 테스트 회신으로 정확도 측정
data/test/
  test_replies.json    테스트 회신 27건 (보낸 사람은 실제 출석자, 본문은 시연용 가짜 값)
  test_replies.csv     같은 내용, 엑셀 확인용
out/                   실행 결과 (GitHub에 올리지 않음)
```
입력 파일에는 `sender_email`, `subject`, `body` 세 열만 있으면 됩니다.

## 규칙과 근거

### 분류 기준 (11/25 팀 결정)
주제가 민감한지가 아니라 **답의 재료가 어디 있는가**로 나눕니다.
- 재료가 상대 회사에 있다 (규모·부서·예산·내부 규정·인사 제도를 되물어야 함) → 영업
- 재료가 우리 기록에 있다 (행사 일정·장소, 링크, 자료, 발행한 글) → AI 초안 → 본부장 승인
- 재료가 아무 데도 없다, 또는 뜻이 애매하다 → 담당자

질문이 아닌 회신(부재중·수신 거부·감사 인사)은 먼저 걸러냅니다. 먼저 걸리는 분류로 정합니다.

| 순서 | 분류 | 처리 |
|---|---|---|
| 1 | AUTO_REPLY 자동 회신 | 답변 불필요, 다시 보내거나 연락하지 않음 |
| 2 | UNSUBSCRIBE 수신 거부 | 동의 N으로 변경 (부분 해지는 사람 확인) |
| 3 | SALES 영업 문의 (견적·미팅·제안·비용·도입, 상대 회사 정보 필요) | 영업에 부서 확인 요청. 내부 목표는 접수 후 3영업일 안에 연락이고, 고객에게는 날짜를 약속하지 않고 "담당자가 확인해 직접 연락드리겠습니다"로 안내 (12/2 결정으로 초안의 "○월 ○일까지 연락" 문구 삭제) |
| 4 | MATERIAL 자료 요청 | 답변에 자료를 첨부해 바로 발송, 소개서는 영업 참고 |
| 5 | STAFF 담당자 확인 (우리 기록에 답 없음·애매) | 부서 확인 요청 후 답변, 길어지면 중간 답변 |
| 6 | FACT 사실 확인 (일정·장소·링크) | 확보된 정보로 초안 → 검토 요청 (정보 없으면 부서 확인 요청) |
| 7 | THANKS_ONLY 감사 인사 | 답변 불필요 |

규칙과 AI 둘 다 판단하지 못하면 **STAFF(담당자)로 보냅니다.** 회신을 놓치지 않는 게 우선입니다.
수신 미동의자에게는 답변에 서비스 소개·다음 행사·뉴스레터 권유를 넣지 말라는 표시가 붙습니다.
대표·임원(경영진 직함, `backend/config/org.json` → `org.is_important`)에게 보내는 답변은 "개별 승인 (대표·임원)", 나머지는 "일괄 승인"으로 표시됩니다.
초안 서명은 맞춤 메일과 같은 "이음러닝 {발신자 이름} 드림"입니다 (이름은 `backend/app/users.py`).

## 결과(3분기)

### 현재 성능 (11/25, AI 키 없이 규칙만)
- 테스트 27건: 26/27 (틀린 1건은 담당자로 넘어감). 규칙을 이 27건을 보고 만들었기 때문에 실제 성능보다 높게 나옵니다.
- 처음 보는 회신 10건: 1/10. 9건 중 8건은 담당자로 넘어갔어요 (놓친 회신 0건). 1건은 영업으로 과하게 보냈습니다.
- 결론: 규칙만으로는 담당자가 볼 회신이 너무 많아요. AI 분류를 켜야 실제로 쓸 수 있습니다.

## 실행

실행 명령은 [backend/README.md](../backend/README.md)를 봐 주세요 (저장소 루트에서 실행).

```
python backend/reply_classifier/classify_replies.py data/test/test_replies.json            # AI 사용 (키가 있으면)
python backend/reply_classifier/classify_replies.py data/test/test_replies.json --no-llm   # 규칙만
python backend/reply_classifier/evaluate.py data/test/test_replies.json --no-llm           # 정확도 (규칙만, 매번 같은 결과)
```
- 기준일: `--today` 가 없으면 `backend/db/conn.py today()` (`.env` 의 `DEMO_TODAY`).
- 결과의 `source` 칸: `rule`(규칙) / `llm`(AI). 문의 표 `classified_by` 로 들어갑니다.
명단이 바뀌면 `backend/data/build_profile.py`로 `profiles.json`만 다시 만들면 돼요.

### API 키
레포 루트 `.env`에 `OPENAI_API_KEY=...` 형태로 넣습니다 (모델은 `OPENAI_MODEL`, 비우면 `gpt-5.4-mini`). 다른 백엔드 코드와 같이 `backend/db/conn.py read_env`로 읽어서, 컴퓨터 환경변수가 있으면 그 값이 먼저입니다. `.env`는 `.gitignore`에 들어 있어요. **절대 커밋하지 마세요.**

## DB로 들여오기 (문의 답변 화면)

분류 결과를 문의 표(`inquiries`, `inquiry_messages`, [data-schema.md](data-schema.md) "문의 표")에 넣어야 문의 답변 화면(`/requests/replies`)에 보입니다. 기준본에는 `build_base`(`build_demo`가 이어서 씀)가 이미 들여놨고([data-management.md](data-management.md)), 다른 DB에는 `python -m backend.inquiry.import_replies`로 한 번 들여옵니다. 이후 처리 흐름은 [inquiry-flow.md](inquiry-flow.md).

```
python -m backend.inquiry.import_replies            # 저장
python -m backend.inquiry.import_replies --dry-run  # 저장하지 않고 결과만 보기
```
- 읽는 파일: `out/reply_results.json`(분류 결과, `--results`) + `data/test/test_replies.json`(회신 원본, `--replies`). **AI를 다시 부르지 않습니다.** 분류를 바꾸려면 `classify_replies.py`를 먼저 다시 돌리세요.
- 쓰는 DB: `DB_PATH`(없으면 `data/processed/ieum.db`). 설정: `backend/inquiry/import_config.json`.
- **같은 회신은 두 번 안 들어갑니다** (`source_reply_id`). 여러 번 돌려도 됩니다. 이미 들어간 문의는 바꾸지 않습니다.
- 고객은 `customers`에서 이메일로 찾습니다. 없는 주소는 건너뜁니다.
- 처음 상태: 자동 회신·감사 인사·수신 거부 → 답변 불필요, 나머지 → 미확인.
- 추천 부서: 영업 문의 → 영업. 담당자 확인·사실 확인은 본문을 `org.json` 부서 `handles` 낱말과 맞춰 봄 (예: 참석 확인서 → 교육). 나머지·못 찾으면 마케팅.
- 확인 항목: 승인 방식(답변하는 분류만) · 담당자 확인 필요 · 분류기 flags.

### 받은 날짜
- **회신 원본에 `received_at`(`YYYY-MM-DD HH:MM`)이 있으면 그 값을 씁니다.** `data/test/test_replies.json` 기본값은 시연 기준일(9/24)에 맞춰 정해 두었습니다: 처리 기록이 없는 상태(들여온 뒤 아무도 손대지 않음)에 맞춰, 미확인 19건은 기한 지남 7(R03·R04·R10·R11·R13·R15·R17)·답변 늦음 1(R19)·기한 전 11이고 (기한 지남 기준을 7 → 5영업일로 바꾼 뒤의 값. 회신 날짜는 아직 다시 잡지 않았고 링크용 DB를 만들 때 맞춤), 나머지 5건(수신 거부·자동 회신·감사 인사)은 들여올 때 답변 불필요가 됩니다. 값이 기준일 뒤이거나 답하는 메일이 나간 날 이전이면 건너뜁니다.
- **값이 비어 있거나 칸이 없으면 들여올 때 정합니다** (E06 R09·R14·R25는 일부러 비워 둠).
  - 기준일(`DEMO_TODAY`) **이전**, 그 회신이 답하는 메일이 **나간 뒤**의 영업일. 기준일 전 15영업일 안에서 고릅니다.
  - 미확인 건은 회신 ID 순서로 **기한 지남 → 답변 늦음 → 기한 전**을 돌려 가며 배정합니다 (기한 규칙은 `org.json` `deadline`). 날짜·시각은 회신 ID로 정해서 다시 돌려도 같습니다.
- 답하는 메일이 나간 날:
  - 감사 메일: `events.thanks_mail_date` (기준일 이하)
  - 맞춤 메일: 화면에서 보낸 기록(`personal_mail_drafts`), 없으면 기존 발송 기록 행사(`event_mail_settings.personal_mail_record_sent`)의 발송 기한 날짜
  - 뉴스레터: DB에 발송 기록이 없어 `import_config.json` `newsletter_sent_dates`(7/30·8/28, `build_demo.py`의 7월호·8월호 발송일과 같음)
- 답하는 메일이 기준일까지 안 나간 회신(기준일 09.24이면 E06 행사 R09·R14·R25: 감사 메일이 아직 안 나감)은 건너뜁니다. 기준일을 바꿔 다시 돌리면 그때 들어갑니다.
- 자동 회신 본문의 복귀 날짜("11월 28일까지 휴가", "until Dec 3")는 받은 날 + 3영업일로 바꿔 넣습니다. 원본 테스트 파일은 그대로입니다.

### 주고받은 내용
받은 문의 앞에, 그 고객에게 이전에 나간 메일을 시간순으로 넣습니다: 감사 메일(`mail_drafts` 감사 메일 제목·본문), 맞춤 메일(`custom_mail_rows` 제목·본문), 뉴스레터(뉴스레터 회신일 때). 답변·중간 답변은 화면에서 보낼 때 추가됩니다 (발송 시뮬레이션).
