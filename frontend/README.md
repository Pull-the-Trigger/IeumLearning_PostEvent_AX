# frontend

행사 후속 관리 화면입니다 (Next.js). 담당: 수민

## 실행

백엔드 서버(`uvicorn backend.app.main:app --reload`, 순서는 [docs/setup.md](../docs/setup.md))를 먼저 켭니다.

```bash
cd frontend
npm install
npm run dev
```

브라우저에서 http://localhost:3000 을 엽니다. 백엔드 주소를 바꾸려면 `frontend/.env.local`에 `NEXT_PUBLIC_API_URL`을 적습니다(예시는 `.env.example`, 비우면 `http://127.0.0.1:8000`).

| 명령 | 하는 일 |
|---|---|
| `npm run build` | 프로덕션 빌드 (타입 검사 포함) |
| `npm run lint` | ESLint |

## 화면

메뉴 이름과 순서는 `lib/navigation.ts`가 정합니다.

| 메뉴 | 화면 | 경로 |
|---|---|---|
| 홈 | 홈 | `/` |
| 행사 후속 연락 | 감사 메일 | `/follow-up/thank-you` |
| | 맞춤 메일 | `/follow-up/personal-mail` |
| 콘텐츠 발송 | 뉴스레터 | `/broadcast/newsletter` |
| | 맞춤 콘텐츠 | `/broadcast/personal-content` |
| 문의 처리 | 문의 답변 | `/requests/replies` |
| | 부서별 요청함 | `/requests/collaboration` |
| | 부서 회신 모아보기 | `/requests/department-replies` |
| 성과 | 행사 성과 | `/sales/event-performance` (행사 하나: `/sales/event-performance/[eventId]`) |
| 데이터 관리 | 행사 데이터 | `/data/events` |
| | 참가자 데이터 | `/data/people` |
| | 콘텐츠 데이터 | `/data/content` |
| (메뉴 없음) | 참가자용 설문 | `/survey/[token]` (미리보기 `/survey/preview/[token]`) |

그 밖의 `/requests/materials`가 있고, 없는 주소는 준비 중 화면(`app/[...slug]`)이 받습니다.

## 데이터

화면은 백엔드 API를 부릅니다(`lib/*-api.ts`, 주소 목록은 [docs/api.md](../docs/api.md)). `lib/*-data.ts`는 타입과 화면에서 쓰는 계산·예시 값입니다.

## 개발 규칙

- 디자인·용어: [DESIGN_RULES.md](DESIGN_RULES.md)
- 구조·재사용 컴포넌트: [AGENTS.md](AGENTS.md)
