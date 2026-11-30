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
| 3 | SALES 영업 문의 (견적·미팅·제안·비용·도입, 상대 회사 정보 필요) | 영업에 부서 확인 요청 + 정기 발송 중단 + 접수 후 영업일 3일 안에 연락 (초안에 "○월 ○일까지 연락") |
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
- 기준일: `--today` 가 없으면 `backend/db/conn.py today()` (`.env` 의 `DEMO_TODAY`). 초안의 "○월 ○일까지 연락"은 기준일 + 영업일 3일 (주말·`org.json` holidays 제외).
- 결과의 `source` 칸: `rule`(규칙) / `llm`(AI). 문의 표 `classified_by` 로 들어갑니다.
명단이 바뀌면 `backend/data/build_profile.py`로 `profiles.json`만 다시 만들면 돼요.

### API 키
레포 루트 `.env`에 `OPENAI_API_KEY=...` 형태로 넣습니다 (모델은 `OPENAI_MODEL`, 비우면 `gpt-5.4-mini`). 다른 백엔드 코드와 같이 `backend/db/conn.py read_env`로 읽어서, 컴퓨터 환경변수가 있으면 그 값이 먼저입니다. `.env`는 `.gitignore`에 들어 있어요. **절대 커밋하지 마세요.**
