# backend

행사 데이터를 DB에 모으고, 메일 초안·문의 처리·성과를 계산해 화면에 주는 Python 서버(FastAPI)와 스크립트입니다.
모든 명령은 **저장소 루트에서** 실행합니다.

## 설치

가상환경(`.venv`, git에는 올라가지 않음)을 만들고 그 안에 설치합니다.

```bash
python -m venv .venv                              # 처음 한 번
source .venv/bin/activate                         # 새 터미널을 열 때마다
python -m pip install -r backend/requirements.txt
which python                                      # .../.venv/bin/python 이 나와야 함
```

- 주의: `~/.zshrc`에 `alias python=...`가 있으면 가상환경을 켜도 다른 python이 실행됩니다. `which python`으로 `.venv` 경로인지 확인하세요.

## 설정 (루트 `.env`, 예시는 `.env.example`)

| 이름 | 뜻 |
|---|---|
| `DB_PATH` | DB 파일 위치. 비우면 `data/processed/ieum.db` |
| `CORS_ORIGINS` | 화면 주소 허용 목록. 비우면 `http://localhost:3000`, `http://127.0.0.1:3000` |
| `DEMO_TODAY` | 시연 기준일(`YYYY-MM-DD`). 비우면 실제 오늘(Asia/Seoul). 날짜만 바뀌고 시·분·초는 실제 현재 시각이며, 기한 지남·예약 시각 검사에 쓰입니다. 형식이 틀리면 서버가 시작되지 않습니다. `/health`의 `today`·`demo`로 확인 |
| `OPENAI_API_KEY` | 없으면 AI 없이 실행됩니다(맞춤 메일은 기본 문장, 제목 생성 API만 실패). `OPENAI_MODEL`·`OPENAI_BASE_URL`은 선택, 제목 생성 기본 모델은 `gpt-5.4-mini` |

다른 코드에서 기준일·현재 시각 쓰기: `from backend.db.conn import today, now`

## 명령

| 하고 싶은 일 | 명령 |
|---|---|
| 업로드만 한 DB 만들기 | `python -m backend.db.build_base --db data/processed/new_base.db --in "<엑셀 폴더>"` (사람이 한 처리는 없는 상태) |
| 시연 DB 만들기(기준본, 일부 처리까지 채운 상태) | `python -m backend.db.build_demo --db data/processed/new_demo.db --in "<엑셀 폴더>"` (`--base <build_base로 만든 DB>`를 주면 업로드 단계를 건너뜀) |
| 시연 DB로 되돌리기 | `python backend/db/reset_demo.py` (서버를 끈 뒤) |
| 서버 켜기 | `uvicorn backend.app.main:app --reload` → http://127.0.0.1:8000 (문서 페이지 `/docs`) |
| 빈 DB 만들기(업로드로 채우는 방식) | `python -m backend.db.init --db data/processed/new.db` → `DB_PATH=data/processed/new.db uvicorn backend.app.main:app` |
| 맞춤 메일 초안 한 번 맞추기 | `python -m backend.custom_mail.generate --db data/processed/ieum.db` (업로드하면 서버가 알아서 하므로 보통 필요 없음) |
| 뉴스레터 키워드 후보 만들기 | `python -m backend.newsletter_keywords --db data/processed/ieum.db --build-simple` (LLM 안 씀. 업로드 뒤 자동으로도 실행됨) |
| 고객 회신을 문의 표로 들여오기 | `python -m backend.inquiry.import_replies` (`reset_demo` 뒤 한 번. `build_base`·`build_demo`는 이미 들여옴) |
| 테스트 | `DB_PATH=<임시 DB 경로> .venv/bin/python -m unittest discover -s backend/tests` (실제 `ieum.db`를 가리키지 않게) |

- `init`은 모든 표를 만들고 지난 호 뉴스레터만 넣습니다. 행사·참가자·설문·발행 글·연락 기록은 화면 업로드로 넣습니다. 이미 데이터가 있는 DB에는 실행을 거부합니다.
- 기준본 = 업로드 + 일부 처리(`build_demo`)한 시연 상태입니다. `build_base`(업로드만)·`build_demo`(채운 상태)·`reset_demo`의 뜻은 [docs/data-management.md](../docs/data-management.md)를 보세요.
- 주소(API)와 응답, 상태·집계 규칙은 [docs/api.md](../docs/api.md)에 있습니다.

## 폴더 역할

| 폴더 | 하는 일 | 문서 |
|---|---|---|
| `app/` | API 서버. 화면마다 파일 하나(`thanks.py`, `personal_mail.py`, `inquiries.py`, `sales.py`, `dashboard.py` …)와 `main.py`(앱·조회 API) | [docs/api.md](../docs/api.md) |
| `db/` | 표 정의(`schema.sql`), 빈 DB(`init.py`), 업로드만 한 DB(`build_base.py`)·채운 기준본(`build_demo.py`)·초기화(`reset_demo.py`), 공통 함수(`conn.py`, `event_data.py`, `live_inputs.py`) | [docs/data-schema.md](../docs/data-schema.md), [docs/data-management.md](../docs/data-management.md) |
| `config/` | 부서 5개·직무 7개·기한 규칙(`org.json`, 읽는 함수 `org.py`) | [docs/org-standard.md](../docs/org-standard.md) |
| `thanks_mail/` | 감사 메일 문안·설정(`template.txt`, `signature.txt`, `config.json`) | [docs/thank-you-mail.md](../docs/thank-you-mail.md) |
| `custom_mail/` | 맞춤 메일 초안 만들기(`generate.py`, `build_mails.py`, `mail_writer.py`) | [docs/personal-mail.md](../docs/personal-mail.md) |
| `question_analysis/`, `pre_question/` | 사전 질문 분류 | [docs/personal-mail.md](../docs/personal-mail.md) |
| `survey_analysis/` | 설문 희망 주제·긍정 평가 AI 분석 | [docs/api.md](../docs/api.md) |
| `inquiry/`, `reply_classifier/` | 고객 회신 분류, 문의 표로 들여오기, 부서 요청 규칙 | [docs/reply-classifier.md](../docs/reply-classifier.md), [docs/inquiry-flow.md](../docs/inquiry-flow.md) |
| `personal_content/` | 맞춤 콘텐츠 외부 글 목록(`content_notes.json`, `sources.json`) | [docs/personal-content.md](../docs/personal-content.md) |
| `sales/` | 영업 성과 집계, 영업 근거 | [docs/sales-performance.md](../docs/sales-performance.md) |
| `newsletter_*.py` | 뉴스레터 키워드·제목·문구·콘텐츠 추천 | `docs/newsletter-*.md` |
| `data/` | 원본 엑셀 열 이름·값 사전(`mapping.json`), 산업군 분류 | [docs/data-schema.md](../docs/data-schema.md) |
| `test_data/`, `tests/` | 사전 질문 시험지 생성, 자동 테스트 | — |

## 옛 단독 스크립트 (화면·DB 흐름 이전 방식)

지금 흐름은 위의 `init`/`build_base` → 화면 업로드입니다. 아래는 엑셀을 CSV로 바꾸고 `out/`에 파일을 만들던 옛 방식으로, 일부 스크립트가 아직 남아 있습니다. 새로 쓰지 않습니다.

```bash
python backend/data/build_profile.py [--no-classify] [--make-test]   # data/raw 엑셀 → data/processed/*.csv·profiles.json
python backend/data/make_ksic.py                                     # KSIC 엑셀이 바뀌었을 때만
python backend/db/load.py                                            # CSV → SQLite (DB를 비우고 다시 넣음)
python backend/thanks_mail/build_thanks.py                           # 감사 메일 검토용 out/thanks_mails.csv
python backend/pre_question/plan_followups.py                        # out/followup_plan.csv
python backend/custom_mail/build_mails.py [--as-of today] [--include-drafts]   # out/custom_mails.csv
python backend/reply_classifier/classify_replies.py data/test/test_replies.json [--no-llm]   # out/reply_results.json (build_base가 읽음)
python backend/reply_classifier/evaluate.py data/test/test_replies.json --no-llm              # 분류 정확도(규칙만)
python backend/pre_question/evaluate_pre.py data/test/pre_question_tests.json                 # 사전 질문 분류 채점
python backend/test_data/make_pre_question_tests.py                                           # 사전 질문 시험지 생성 (덮어씀)
python backend/personal_content/fetch_external.py [--dry-run]        # 외부 글 RSS → content_notes.json 초안(켜진 출처 없음)
```
