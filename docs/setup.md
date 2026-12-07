# 개발자 가이드 (실행·배포)

이음러닝 행사 후속 관리 시스템을 내 컴퓨터에서 실행하고 배포하는 방법입니다. 서비스 소개는 [루트 README](../README.md)에 있습니다.

모든 명령은 **저장소 루트에서** 실행합니다. 메일은 실제로 보내지 않고 상태만 기록합니다.

## 준비물

- Python 3.13 (`.python-version`)
- Node.js (프론트는 Next.js 16)
- `OPENAI_API_KEY`: 선택입니다. 없어도 실행되지만 AI 문안 생성(뉴스레터 제목·원고 등)은 쓸 수 없습니다.

## 5분 시작

**1. 설치**
```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
cd frontend && npm install && cd ..
```
패키지 목록은 루트 `requirements.txt`에 있습니다. `backend/requirements.txt`는 이 파일을 가리키기만 하므로 어느 쪽으로 설치해도 같습니다.

**2. 설정 파일 만들기**
```bash
cp .env.example .env                    # 백엔드 (DB_PATH·DEMO_TODAY·OPENAI_API_KEY 등)
cp frontend/.env.example frontend/.env.local   # 프론트 (NEXT_PUBLIC_API_URL, 비우면 http://127.0.0.1:8000)
```
값의 뜻은 [backend/README.md](../backend/README.md#설정-루트-env-예시는-envexample)에 있습니다. `.env`는 커밋하지 마세요.

**3. 시연 DB(기준본) 준비**

기준본은 기준일 9/24, 행사 E01~E06, 문의 회신 24건에 더해 승인·발송·회신·뉴스레터·설문 분석을 일부 처리해 둔 DB입니다. 저장소의 `deploy/seed.db`가 이 기준본(가상 데이터)입니다.
```bash
mkdir -p data/processed
cp deploy/seed.db data/processed/ieum_demo_base.db
```

**4. 기준본을 쓰는 DB로 복사하고 기준일 맞추기**
```bash
python backend/db/reset_demo.py   # 기준본 → data/processed/ieum.db, .env의 DEMO_TODAY=2026-09-24
```

**5. 서버와 화면 켜기** (터미널 두 개)
```bash
uvicorn backend.app.main:app --reload   # http://127.0.0.1:8000 (API 문서 /docs, 상태 /health)
cd frontend && npm run dev              # http://localhost:3000
```

시연 중 만든 승인·업로드를 지우고 처음으로 돌리려면 서버를 끄고 4번을 다시 실행합니다.

### 기준본을 처음부터 다시 만들 때

가상데이터 엑셀(00~04)이 필요합니다. 엑셀은 GitHub에 없으니(E07 테스트 명단만 있음) 받은 폴더를 `--in`으로 가리킵니다.

1. 고객 회신 분류 결과를 먼저 만듭니다. `build_base`·`build_demo`가 `out/reply_results.json`을 읽는데, `out/`은 GitHub에 올라가지 않습니다.
   ```bash
   python backend/reply_classifier/classify_replies.py data/test/test_replies.json   # --no-llm: 규칙만 사용
   ```
2. 기준본을 만듭니다. `OPENAI_API_KEY`가 필요합니다(AI 호출 약 180회, 5~6분).
   ```bash
   python -m backend.db.build_demo --db data/processed/ieum_demo_base.db --in "<가상데이터 폴더>"
   ```
   `--in`을 빼면 `data/raw/`를 읽습니다. 업로드만 한 DB는 `python -m backend.db.build_base`로 따로 만들 수 있습니다(`--skip-replies`로 회신 들여오기 생략 가능).

자세한 내용: [data-management.md](data-management.md). 그 밖의 명령(빈 DB 만들기, 테스트 등)은 [backend/README.md](../backend/README.md#명령)에 있습니다.

## 배포 (Vercel + Railway)

- **백엔드 (Railway)**: 저장소 루트에서 빌드합니다.
  - 쓰는 파일: 루트 `requirements.txt`, `.python-version`, `railway.json`
  - `railway.json`에 시작 명령 `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`와 헬스체크 `/health`가 있습니다.
  - 볼륨을 `/data`에 붙입니다.
  - 환경변수: `DB_PATH=/data/ieum.db`, `SEED_DB_PATH=deploy/seed.db`, `CORS_ORIGINS=https://<프론트>.vercel.app`(쉼표로 여러 개), `DEMO_TODAY=2026-09-24`, `OPENAI_API_KEY`, `OPENAI_MODEL=gpt-5.4-mini`
  - 서버가 시작할 때 볼륨에 DB가 없으면 `deploy/seed.db`를 복사합니다(`backend/db/conn.py`의 `seed_if_missing`). DB가 이미 있으면 그대로 두므로 재배포해도 데이터가 유지됩니다. 처음 상태로 돌리려면 볼륨의 `ieum.db`를 지우고 재시작합니다. `SEED_DB_PATH`는 배포에서만 씁니다.
  - `/health`의 `today`·`demo`로 기준일이 맞게 들어갔는지 확인합니다.
- **프론트 (Vercel)**: Root Directory를 `frontend`로 하고, 환경변수 `NEXT_PUBLIC_API_URL=https://<백엔드>.up.railway.app`을 넣습니다. 이 값은 빌드할 때 들어가므로 바꾸면 다시 배포해야 합니다.
- API에 로그인이 없으니 시연용으로만 씁니다.
- 설문 응답 가져오기 시뮬레이션은 `data/raw/02_*.xlsx`가 있어야 합니다. 이 파일은 GitHub에 없어서 배포 환경에서는 안내 문구만 나옵니다.

## 폴더 구조

```
frontend/              # 화면 (Next.js) → frontend/README.md
backend/
├── app/               # API 서버 (화면마다 파일 하나 + main.py)
├── db/                # 표 정의, 빈 DB, 기준본 만들기, 시연 초기화
├── config/            # 부서·직무·기한 기준
├── thanks_mail/       # 감사 메일 문안·설정
├── custom_mail/       # 맞춤 메일 초안 만들기
├── question_analysis/ pre_question/   # 사전 질문 분류
├── inquiry/ reply_classifier/         # 고객 회신 분류·문의 처리 규칙
├── personal_content/  # 맞춤 콘텐츠 외부 글 목록
├── sales/             # 영업 성과 집계
├── survey_analysis/   # 설문 AI 분석
├── newsletter_*.py    # 뉴스레터 키워드·제목·문구·추천
├── data/              # 엑셀 열 이름 사전, 산업군 분류
├── test_data/         # 사전 질문 시험지 생성
└── tests/             # 자동 테스트
data/
├── raw/               # 원본·가상데이터 엑셀 (E07 테스트 명단만 GitHub에 있음)
├── ref/               # 참고 자료 (KSIC 제11차 분류체계 엑셀)
├── test/              # 테스트 회신(test_replies.json 등)·사전 질문 시험지
└── processed/         # DB 파일(ieum.db, ieum_demo_base.db), 옛 스크립트의 CSV
deploy/seed.db         # 배포 첫 실행용 시연 기준본 (가상 데이터)
docs/                  # 기능·데이터 문서
out/                   # 옛 단독 스크립트 결과 (reply_results.json은 build_base·build_demo가 읽음)
requirements.txt  .python-version  railway.json   # 백엔드 패키지·Python 버전·Railway 설정
```

폴더별 역할은 [backend/README.md](../backend/README.md#폴더-역할)에 있습니다.

## 데이터 주의

저장소의 고객 데이터는 모두 시연용 가상 데이터입니다. 그래도 아래는 GitHub에 올리지 않습니다(`.gitignore`).
- `data/raw/` 원본 엑셀 (E07 테스트 명단 제외)
- `data/processed/` (DB 파일 포함)
- `*.db` 파일 (배포용 `deploy/seed.db`만 예외)
- `out/`, `.env`

## 작업 규칙

- **브랜치**
  - `main`: 발표·배포용. PR로만 합칩니다.
  - `develop`: 모두의 최신 코드
  - 개인 브랜치: `nahye`, `somin`, `sumin` (계속 사용합니다)
- **작업 흐름**
  - 개인 브랜치에서 작업하고, 하루 한 번 또는 기능 하나가 끝날 때마다 `develop`으로 PR을 엽니다.
  - `develop`의 최신 내용은 자주 받습니다: `git merge origin/develop`
- **커밋 메시지**: `feat:` 기능 / `fix:` 버그 수정 / `refactor:` 구조 변경 / `docs:` 문서 / `chore:` 설정·정리 (.gitignore, 패키지 목록 등)
- 코드를 바꾼 사람이 같은 PR에서 관련 문서(docs, README, requirements)도 함께 고칩니다.

## 문서 지도 (개발용)

| 알고 싶은 것 | 문서 |
|---|---|
| 백엔드 명령·환경 변수·폴더 역할 | [backend/README.md](../backend/README.md) |
| 화면 실행·화면 경로 | [frontend/README.md](../frontend/README.md) |
| 화면 디자인·용어 규칙 | [frontend/DESIGN_RULES.md](../frontend/DESIGN_RULES.md) |
| 업로드·미리보기·등록 이력·기준본·시연 초기화 | [data-management.md](data-management.md) |
| DB 표 구조 | [data-schema.md](data-schema.md) |
| API 주소·응답·상태·홈 집계 규칙 | [api.md](api.md) |
| 기능별 문서 | [루트 README의 문서 지도](../README.md#더-알아보기) |
