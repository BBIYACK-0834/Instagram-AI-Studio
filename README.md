# Instagram AI Studio

React·TypeScript, Spring Boot·Java 21, FastAPI, PostgreSQL로 구성한 크리에이터용 Instagram 운영 서비스입니다. Phase 1의 첫 테스트 계정은 **@yagi_bbi**입니다.

## Phase 1 기능

| 기능 | 구현 범위 |
| --- | --- |
| Instagram 로그인 | Instagram Login OAuth, 서버 측 단기·장기 토큰 교환, 일회용 세션 기반 state, 로그인 후 세션 ID 교체 |
| 계정 관리 | 대표 계정으로 Studio 로그인, 추가 계정 연결 및 선택, 연결 상태·만료 표시, 재연결, Studio 연결 해제 |
| 토큰 | AES-256-GCM 암호화 저장, 1시간마다 만료 7일 이내 토큰 갱신 시도, 무효·만료 시 재연결 안내 |
| 내 콘텐츠 | 프로필과 팔로워·팔로잉·게시물 수, 게시물과 릴스 필터, API 커서를 이용한 추가 로딩, 영상 미리보기 |
| 게시물 인사이트 | 피드와 릴스 유형에 따라 Meta에서 조회수·도달·좋아요·댓글·공유·저장 등을 조회. 별도 항목은 Meta의 해당 유형 지원 여부에 따라 조회 |
| AI 서버 | FastAPI 서비스 및 헬스 엔드포인트 |

Studio 연결 해제 시 선택한 계정의 로컬 연결과 저장 토큰을 삭제합니다. Instagram에서 앱 권한도 철회하려면 연결한 Instagram 계정의 앱 및 웹사이트 설정에서 Studio를 제거하세요. 대표 계정 ID는 Studio 로그인 식별자로 유지됩니다. 대표 계정을 다시 사용해 로그인하면 연결이 복구됩니다.

토큰·프로필·미디어 API 호출은 백엔드에서 실행됩니다. 브라우저에는 토큰과 API 요청 원문을 전달하지 않습니다. 사용자별 계정 접근을 서버에서 검사합니다. 웹 세션은 현재 Spring Boot 인스턴스 메모리에 유지되므로 서버 재시작 시 다시 로그인해야 합니다.

인사이트는 `available`(Meta가 숫자를 반환), `unavailable`(해당 요청에 대한 값이 없음), `unsupported`(이 콘텐츠 유형에서 지원하지 않음)으로 분리합니다. 0은 API가 실제로 0을 반환했을 때만 표시합니다. 팔로우 및 프로필 방문은 피드에서 문서상 지원되는 데이터를 요청합니다. 평균 시청 시간은 릴스에서만 요청하며, 시청 유지율은 현재 별도 수치로 표시하지 않습니다. 인사이트 값은 조회 시점의 응답입니다. 게시 후 시간별 스냅샷은 Phase 5에서 추가할 항목입니다.

## 실행

Docker Desktop 또는 Docker Engine와 Compose v2가 필요합니다. 저장소를 클론한 후 프로젝트 루트에서 실행합니다.

```bash
cp .env.example .env
openssl rand -hex 24
openssl rand -base64 32
```

위 두 출력을 각각 `DATABASE_PASSWORD`, `TOKEN_ENCRYPTION_KEY`에 넣습니다. 기존 데이터베이스를 사용할 때는 그 데이터베이스의 암호를 그대로 사용하세요. 저장된 토큰을 복호화하려면 운영 환경에서 동일한 암호화 키를 유지해야 합니다. Secret Manager 같은 서버 비밀 저장소를 사용하고 소스 또는 프런트엔드 변수에 비밀값을 넣지 마세요.

```bash
docker compose up --build -d
docker compose ps
curl -fsS http://localhost:8080/api/health
docker compose exec ai python -c "from urllib.request import urlopen; print(urlopen('http://localhost:8000/health').read().decode())"
```

[http://localhost:8080](http://localhost:8080)에서 화면을 확인합니다. `backend/src/main/resources/db/migration/`의 Flyway 마이그레이션이 처음 시작할 때 사용자와 연동 계정 테이블을 만듭니다. PostgreSQL은 named volume에 저장됩니다. Compose는 Studio 웹 포트만 로컬에 공개합니다.

### 실제 @yagi_bbi 연결

Studio 첫 화면의 **Instagram 연결 설정**을 누르거나 `/?setup=instagram`을 열면 Meta 앱 등록, 콜백 주소 복사, 서버 설정 확인, Instagram 로그인 순서로 진행할 수 있습니다. 운영자가 서버 설정을 마친 뒤 화면의 **설정 다시 확인**을 누르세요. 화면은 서버에 설정된 콜백과 현재 접속 주소를 비교합니다. 실제 Meta 등록과 권한은 로그인 과정에서 확인됩니다.


1. Instagram에서 `@yagi_bbi`가 공개 프로페셔널 계정(크리에이터 또는 비즈니스)인지 확인합니다.
2. [Meta App Dashboard](https://developers.facebook.com/apps/)에서 Instagram 앱을 만들고 **Instagram → API setup with Instagram login**을 엽니다. 개발 테스트에는 관리하는 계정을 앱의 Instagram 테스트 계정으로 추가합니다. Dashboard가 초대 수락을 요구하면 Instagram에서 수락합니다.
3. 로컬 Compose의 `127.0.0.1:8080`으로 연결되는 HTTPS 테스트 터널 또는 공개 HTTPS 호스트를 준비합니다. **Set up Instagram business login → Business login settings → OAuth Redirect URIs**에 `https://<테스트호스트>/api/oauth/instagram/callback`을 등록합니다. 브라우저에서도 같은 HTTPS 호스트의 루트에서 로그인해야 세션 쿠키를 콜백에서 확인할 수 있습니다. 등록 값과 환경변수의 경로 및 끝 슬래시를 일치시킵니다. 앱은 끝 슬래시가 없는 위 경로를 사용합니다.
4. `.env`에 해당 제품 화면의 **Instagram App ID**, **Instagram App Secret**, 등록한 URL을 각각 `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_REDIRECT_URI`로 입력하고 `COOKIE_SECURE=true`로 설정합니다. 서버 변경 후 `docker compose up -d --force-recreate backend frontend`를 실행합니다. 프록시는 요청을 같은 사이트의 루트와 `/api/`로 전달하고 OAuth 콜백 쿼리 문자열을 로그에 남기지 않도록 구성합니다.
5. 브라우저에서 HTTPS Studio를 열어 **Instagram으로 로그인**을 누르고 `@yagi_bbi`로 승인합니다. 프로필과 팔로워 수, 게시물·릴스, 개별 인사이트를 순서대로 확인합니다. 계정 설정에서 추가 연결, 재연결, 해제를 확인할 수 있습니다.

| Meta 권한 | 사용처 |
| --- | --- |
| `instagram_business_basic` | 프로페셔널 계정 인증, 프로필·팔로워 수, 미디어 목록, 장기 토큰 갱신 |
| `instagram_business_manage_insights` | 피드·릴스 인사이트 |
| `instagram_business_content_publishing` | Phase 4 발행 시 추가할 권한 |

앱에 등록한 소유·관리 테스트 계정은 Meta의 Standard Access 범위에서 테스트합니다. 다른 크리에이터의 계정에 제공할 때는 필요한 권한의 Advanced Access와 App Review가 필요합니다. 외부 검수용으로 접속 가능한 환경, 권한별 사용 안내와 데모 영상, 사업자 인증, 개인정보 처리방침, Meta가 요구하는 연결 해제·데이터 삭제 절차를 준비합니다. Phase 1에서 구현된 콜백은 OAuth 로그인 콜백입니다. 외부 공개 전 Meta 연결 해제 알림과 데이터 삭제 요청 처리를 별도로 구현하고 검수해야 합니다.

Graph API 버전은 `INSTAGRAM_GRAPH_VERSION`으로 설정하며 기본값은 `v25.0`입니다. 지원 버전과 지표 변경은 업그레이드 전에 공식 문서에서 확인합니다.

- [Meta Instagram 앱 설정](https://developers.facebook.com/documentation/instagram-platform/create-an-instagram-app)
- [Meta Business Login for Instagram](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login)
- [Meta Instagram Login API 시작](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started)
- [Meta 미디어 인사이트](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights)
- [Meta Graph API 버전](https://developers.facebook.com/docs/graph-api/changelog/versions/)
- [OpenAI API 빠른 시작](https://developers.openai.com/api/docs/quickstart)

### OpenAI API

OpenAI API는 Phase 2의 기획·분석부터 연결합니다. 그때 OpenAI API 프로젝트에서 키를 발급하고 실행 서버에 `OPENAI_API_KEY`로 주입합니다. Phase 1 실행에는 OpenAI 키나 API 결제가 필요하지 않습니다.

### 개발 및 테스트

```bash
(cd backend && mvn test)
(cd frontend && npm ci && npm test && npm run build)
docker compose config -q
```

백엔드 테스트는 로컬 HTTP 대역과 Spring MockMvc를 이용해 Meta 응답 처리, state 재사용 방지, 세션 접근 제어, 토큰 암호화, 결측 지표를 검증합니다. 테스트용 PostgreSQL과 토큰 암호화 키를 설정하고 `STUDIO_DB_TEST=true mvn test`를 실행하면 Flyway 스키마, 계정 간 격리, 연결 해제, 만료·재연결 및 토큰 갱신도 테스트합니다. 실제 Meta 앱 설정을 마친 후 위 계정 연결 절차로 별도의 실계정 검증을 진행하세요.

Docker 없이 개발하는 경우 PostgreSQL을 별도로 띄운 후 환경에 `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD`, `TOKEN_ENCRYPTION_KEY`를 설정하고 `backend/`에서 `mvn spring-boot:run`을 실행합니다. `frontend/`에서 `npm run dev`를 실행하면 Vite가 API를 8080 포트의 백엔드로 전달합니다. OAuth를 개발 서버로 시험하는 경우 HTTPS 터널을 Vite 포트에 연결해 콜백과 화면을 같은 호스트로 제공하세요.

## 이후 단계

| 단계 | 범위 |
| --- | --- |
| 2 | 한국 트렌드 데이터 연결, 내 콘텐츠 비교, OpenAI 기획·캡션·출처 검증 |
| 3 | 브랜드와 캐릭터 관리, 이미지 생성, 페이지별 재생성, FFmpeg 릴스 편집, 품질 검수 |
| 4 | GCS·Instagram 게시, 예약과 승인, 발행 결과 확인, 중복 방지 |
| 5 | 1시간·24시간·72시간·7일 성과 스냅샷 및 다음 기획용 AI 피드백 |
| 6 | Redis 작업 큐, 반자동 기본 모드와 완전 자동 운영, 비용 상한, GCP 운영 배포, 외부 사용자 공개 |
