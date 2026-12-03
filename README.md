# IeumLearning_PostEvent_AX
코드프레소 FDE Followship 기업 과제 | B2B 기업교육 서비스의 AI 기반 행사 후속 관리 프로세스 개선 및 고객 커뮤니케이션 자동화

행사가 끝난 뒤의 일(감사 메일, 맞춤 메일, 정기 콘텐츠, 고객 문의 처리, 영업 연결)을 한 화면에서 처리하는 도구입니다. 메일은 실제로 보내지 않고 상태만 기록합니다.

## 5분 시작

**1. 설치**
```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd frontend && npm install && cd ..
```

**2. 시연 DB(기준본) 준비**: 기준일 9/24, 행사 E01~E06, 문의 회신 24건에 더해 승인·발송·회신·뉴스레터·설문 분석을 일부 처리해 둔 DB입니다.
- 이미 받은 `ieum_demo_base.db`가 있으면 `data/processed/`에 넣고 3번으로 갑니다. `build_base`·`build_demo`는 필요 없습니다.
- 없으면 가상데이터 엑셀(00~04)로 만듭니다. 엑셀은 GitHub에 없으니 받은 폴더를 `--in`으로 가리킵니다. `OPENAI_API_KEY`가 필요합니다(AI 호출 약 180회, 5~6분).
  ```bash
  python -m backend.db.build_demo --db data/processed/ieum_demo_base.db --in "<가상데이터 폴더>"
  ```
  `--in`을 빼면 `data/raw/`를 읽습니다. 업로드만 한 DB는 `python -m backend.db.build_base`로 따로 만들 수 있습니다.
- 자세한 내용: [docs/data-management.md](docs/data-management.md)

**3. 기준본을 쓰는 DB로 복사하고 기준일 맞추기**
```bash
python backend/db/reset_demo.py
```

**4. 서버와 화면 켜기** (터미널 두 개)
```bash
uvicorn backend.app.main:app --reload   # http://127.0.0.1:8000
cd frontend && npm run dev              # http://localhost:3000
```

시연 중 만든 승인·업로드를 지우고 처음으로 돌리려면 서버를 끄고 3번을 다시 실행합니다. 환경 변수(`.env`)는 [backend/README.md](backend/README.md)에 있습니다. `.env`는 커밋하지 마세요.

## 배포 (Vercel + Railway)

- **백엔드 (Railway)**: 저장소 루트에서 실행. 루트 `requirements.txt`(패키지 목록 본문. `backend/requirements.txt`는 이를 가리키기만 함)·`.python-version`·`railway.json`(시작 명령 `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`, 헬스체크 `/health`)을 씁니다. 볼륨을 `/data`에 붙입니다.
  - 환경변수: `DB_PATH=/data/ieum.db`, `SEED_DB_PATH=deploy/seed.db`, `CORS_ORIGINS=https://<프론트>.vercel.app`(쉼표로 여러 개), `DEMO_TODAY=2026-09-24`, `OPENAI_API_KEY`, `OPENAI_MODEL=gpt-5.4-mini`
  - 첫 실행 때 볼륨에 DB가 없으면 `deploy/seed.db`(시연 기준본, 가상 데이터)를 복사합니다. 이미 있으면 그대로 둡니다. 처음으로 돌리려면 볼륨의 `ieum.db`를 지우고 재시작합니다.
- **프론트 (Vercel)**: Root Directory `frontend`, 환경변수 `NEXT_PUBLIC_API_URL=https://<백엔드>.up.railway.app` (빌드 때 들어가므로 바꾸면 다시 배포).
- API에 로그인이 없습니다. 시연용으로만 씁니다. 설문 응답 가져오기 시뮬레이션은 `data/raw/02_*.xlsx`(GitHub에 없음)가 필요해 배포 환경에선 안내 문구만 나옵니다.

## 폴더 구조

```
frontend/              # 화면 (Next.js)
backend/
├── app/               # API 서버 (화면마다 파일 하나)
├── db/                # 표 정의, 빈 DB, 기준본, 초기화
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
└── tests/
data/
├── raw/               # 원본·가상데이터 엑셀 (E07 테스트 파일만 GitHub에 올림)
├── ref/               # 참고 자료 (KSIC 제11차 분류체계 엑셀)
├── test/              # 테스트 회신·사전 질문 시험지
└── processed/         # DB 파일(ieum.db, ieum_demo_base.db)
docs/                  # 기능·데이터 문서
out/                   # 옛 단독 스크립트 결과 (reply_results.json은 기준본이 읽음)
```

폴더별 역할은 [backend/README.md](backend/README.md)에 있습니다.

## 데이터 주의

참가자 정보가 들어 있어 아래는 GitHub에 올리지 않습니다 (`.gitignore`).
- `data/raw/` 원본 엑셀 (E07 테스트 파일 제외)
- `data/processed/` (DB 파일 포함)
- `out/`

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

## 문서 지도

| 알고 싶은 것 | 문서 |
|---|---|
| 설치·명령·환경 변수·폴더 역할 | [backend/README.md](backend/README.md) |
| 화면 실행·화면 경로 | [frontend/README.md](frontend/README.md) |
| 화면 디자인·용어 규칙 | [frontend/DESIGN_RULES.md](frontend/DESIGN_RULES.md) |
| 업로드·미리보기·등록 이력·기준본·시연 초기화 | [docs/data-management.md](docs/data-management.md) |
| DB 표 구조 | [docs/data-schema.md](docs/data-schema.md) |
| API 주소·응답·상태·홈 집계 규칙 | [docs/api.md](docs/api.md) |
| 감사 메일 | [docs/thank-you-mail.md](docs/thank-you-mail.md) |
| 맞춤 메일 (사전 질문 분류, 초안, 승인·발송, 부서 요청 연결) | [docs/personal-mail.md](docs/personal-mail.md) |
| 맞춤 콘텐츠 | [docs/personal-content.md](docs/personal-content.md) |
| 뉴스레터 | [제목](docs/newsletter-title-generation.md) · [문구](docs/newsletter-copy-generation.md) · [콘텐츠 추천](docs/newsletter-content-recommendation.md) · [키워드](docs/newsletter-keyword-builder.md) |
| 회신 메일 분류 | [docs/reply-classifier.md](docs/reply-classifier.md) |
| 문의 처리 흐름 (답변·부서 요청·부서 회신) | [docs/inquiry-flow.md](docs/inquiry-flow.md) |
| 부서·직무·기한 기준 | [docs/org-standard.md](docs/org-standard.md) |
| 영업 성과 | [docs/sales-performance.md](docs/sales-performance.md) |
| 요구사항 (왜 이렇게 만들었는지) | [docs/requirements.md](docs/requirements.md) |
