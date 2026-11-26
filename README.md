# Instagram AI Studio

React·TypeScript, Spring Boot·Java 21, FastAPI, PostgreSQL로 구성한 크리에이터용 Instagram 운영 서비스입니다. Phase 1의 첫 테스트 계정은 **@yagi_bbi**입니다.

## 사이트 실행 가이드

아래 순서대로 진행하면 로컬에서 Studio 화면을 열고, HTTPS 주소를 통해 실제 `@yagi_bbi` 계정을 연결할 수 있습니다.

| 목표 | 진행 범위 |
| --- | --- |
| Studio 화면만 열기 | 1~3단계 |
| 실제 Instagram 계정 연결 | 1~7단계 |
| 종료 후 다시 실행 또는 업데이트 | 8단계 |

### 1. 준비 및 코드 내려받기

1. [Git](https://git-scm.com/downloads)과 [Docker Desktop](https://docs.docker.com/desktop/)을 설치합니다. Linux에서는 [Docker Engine과 Compose 플러그인](https://docs.docker.com/compose/install/linux/)을 사용할 수 있습니다.
2. Docker Desktop을 실행합니다. Windows에서 WSL 2 설치 또는 업데이트가 필요하면 [Docker Desktop의 Windows 설치 안내](https://docs.docker.com/desktop/setup/install/windows-install/)에 따라 설정한 뒤 Docker Desktop을 다시 엽니다.
3. Windows에서는 **PowerShell**, macOS와 Linux에서는 **터미널**을 열어 아래 명령을 실행합니다. `docker info`가 `linux`를 출력하면 이 프로젝트의 컨테이너를 실행할 준비가 된 것입니다.

```text
git --version
docker compose version
docker info --format '{{.OSType}}'
git clone --branch phase1/instagram-connect https://github.com/BBIYACK-0834/Instagram-AI-Studio.git
cd Instagram-AI-Studio
```

이미 저장소를 내려받았다면 프로젝트 폴더에서 `git switch phase1/instagram-connect`를 실행합니다. 브랜치가 표시되지 않으면 `git fetch origin`으로 먼저 가져옵니다. 이후 명령은 모두 `compose.yaml`이 있는 프로젝트 루트에서 실행합니다.

### 2. 로컬 환경변수 만들기

**Windows PowerShell**

아래 명령으로 `.env`를 준비하고 DB 비밀번호와 토큰 암호화 키를 생성합니다. 출력된 값 두 줄을 보관한 뒤 메모장에 열린 파일에 붙여 넣습니다.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$dbBytes = New-Object byte[] 24
$keyBytes = New-Object byte[] 32
try {
    $rng.GetBytes($dbBytes)
    $rng.GetBytes($keyBytes)
    'DATABASE_PASSWORD=' + ([BitConverter]::ToString($dbBytes).Replace('-', '').ToLowerInvariant())
    'TOKEN_ENCRYPTION_KEY=' + [Convert]::ToBase64String($keyBytes)
} finally {
    $rng.Dispose()
}
notepad .env
```

**macOS 및 Linux**

```bash
test -f .env || cp .env.example .env
openssl rand -hex 24
openssl rand -base64 32
```

첫 번째 출력은 `DATABASE_PASSWORD`, 두 번째는 `TOKEN_ENCRYPTION_KEY`에 넣습니다. 저장할 파일 이름은 프로젝트 루트의 `.env`입니다. Windows에서 확장자가 숨겨져 있다면 `.env.txt`로 저장되지 않았는지 확인하세요.

| 환경변수 | 첫 로컬 실행 |
| --- | --- |
| `DATABASE_PASSWORD` | 생성한 DB 비밀번호 |
| `TOKEN_ENCRYPTION_KEY` | 생성한 32바이트 Base64 키 |
| `STUDIO_PORT` | 기본값 `8080` |
| `COOKIE_SECURE` | 로컬 HTTP 확인 시 `false` |
| `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_REDIRECT_URI` | 6단계에서 입력 |
| `INSTAGRAM_GRAPH_VERSION` | 기본값 `v25.0` |
| `OPENAI_API_KEY` | Phase 1에서 사용하지 않으므로 비워 둠 |

이미 실행한 프로젝트라면 기존 `DATABASE_PASSWORD`와 `TOKEN_ENCRYPTION_KEY`를 유지하세요. PostgreSQL은 처음 DB를 초기화할 때 비밀번호를 적용하고, 이미 저장된 Instagram 토큰은 당시 암호화 키로 복호화합니다. `.env`는 Git에서 제외됩니다.

### 3. Studio 로컬 실행

```text
docker compose config -q
docker compose up --build -d
docker compose ps
```

첫 실행은 컨테이너 이미지와 빌드 의존성을 내려받습니다. PostgreSQL이 준비되면 Spring Boot가 시작하고 Flyway가 테이블을 생성합니다. `docker compose ps`에서 `db`가 `healthy`이고 `backend`, `frontend`, `ai`가 실행 중인지 확인합니다.

| 확인 대상 | 주소 또는 명령 |
| --- | --- |
| Studio 첫 화면 | [http://localhost:8080](http://localhost:8080) |
| 백엔드 상태 | [http://localhost:8080/api/health](http://localhost:8080/api/health)에서 `{"status":"up"}` 확인 |
| 현재 연결 준비 상태 | [http://localhost:8080/api/session](http://localhost:8080/api/session)에서 처음에는 `instagramConfigured: false` 확인 |
| AI 서버 상태 | 아래 컨테이너 내부 명령의 응답에서 `{"status":"up"}` 확인 |

```text
docker compose exec ai python -c "from urllib.request import urlopen; print(urlopen('http://localhost:8000/health').read().decode())"
```

Studio 화면에 **Instagram 연결 설정** 버튼이 보이면 로컬 실행을 마친 것입니다. `STUDIO_PORT`를 변경했다면 이후의 로컬 주소와 터널 명령도 같은 포트로 바꾸세요.

### 4. Instagram OAuth용 HTTPS 주소 만들기

실제 로그인은 외부에서 접속할 수 있는 HTTPS 주소에서 시작합니다. 이미 Studio용 HTTPS 주소를 운영 중이라면 그 주소를 사용하세요. 처음 테스트할 때는 Cloudflare Quick Tunnel로 로컬 Studio에 임시 주소를 연결할 수 있습니다.

1. [공식 설치 안내](https://developers.cloudflare.com/tunnel/downloads/)에서 운영체제에 맞는 `cloudflared`를 설치합니다. Windows에서는 시스템에 맞는 MSI로 설치한 뒤 새 PowerShell 창을 엽니다. macOS에서 Homebrew를 사용한다면 `brew install cloudflared`로 설치할 수 있습니다.
2. Studio 컨테이너를 켜 둔 채 새 터미널에서 아래 명령을 실행합니다.

```text
cloudflared --version
cloudflared tunnel --url http://127.0.0.1:8080
```

3. 터미널에 표시된 `https://…trycloudflare.com` 주소로 접속합니다. Studio 첫 화면에서 **Instagram 연결 설정**을 누르거나 HTTPS 주소 뒤에 `/?setup=instagram`을 붙입니다.
4. 화면의 **OAuth 콜백 주소**를 복사합니다. 예를 들어 터널 주소가 `https://studio-example.trycloudflare.com`이면 콜백 주소는 `https://studio-example.trycloudflare.com/api/oauth/instagram/callback`입니다. 예시 대신 터미널에 표시된 실제 도메인을 사용하세요.

Quick Tunnel을 켜 둔 동안 임시 주소는 인터넷에서 접근할 수 있습니다. 테스트 중에는 터널 터미널을 열어 두세요. 터널을 새로 시작해 주소가 바뀌면 Meta와 `.env`의 콜백을 모두 갱신해야 합니다. [Cloudflare Quick Tunnel 안내](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

### 5. Meta 개발자 앱 등록

1. Instagram에서 `@yagi_bbi`가 **공개 프로페셔널 계정**인지 확인합니다. 크리에이터 또는 비즈니스 유형을 사용할 수 있습니다.
2. [Meta App Dashboard](https://developers.facebook.com/apps/)에 로그인하고 **Create App**으로 앱을 만듭니다. 사용 사례와 앱 유형을 고르는 화면에서는 공식 앱 설정 절차에 따라 **Other → Business**를 선택합니다.
3. 앱에서 **Instagram** 제품을 추가하고 **API setup with Instagram login**을 엽니다. **Generate access tokens** 영역의 계정 추가 기능으로 `@yagi_bbi`를 등록합니다. 초대가 표시되면 해당 계정으로 수락합니다. 앱이 사용할 토큰은 이후 Studio 로그인에서 자동으로 교환합니다.
4. **Set up Instagram business login → Business login settings → OAuth Redirect URIs**에 4단계에서 복사한 콜백 주소를 등록합니다. 이 프로젝트의 콜백 경로는 `/api/oauth/instagram/callback`이며 끝에 슬래시가 없습니다. 저장한 주소를 다시 열어 정확히 일치하는지 확인합니다.
5. 같은 **Instagram Login 제품 화면**의 **Instagram App ID**와 **Instagram App Secret**을 확인합니다.

- [Meta Instagram 앱 설정 공식 문서](https://developers.facebook.com/documentation/instagram-platform/create-an-instagram-app)
- [Meta Instagram Business Login 공식 문서](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login)

### 6. 서버에 Meta 앱 정보 반영

프로젝트 루트의 `.env`에서 아래 네 항목을 실제 값으로 바꿉니다. DB 비밀번호와 토큰 암호화 키는 2단계에서 설정한 값을 유지합니다.

```dotenv
COOKIE_SECURE=true
INSTAGRAM_APP_ID=YOUR_INSTAGRAM_APP_ID
INSTAGRAM_APP_SECRET=YOUR_INSTAGRAM_APP_SECRET
INSTAGRAM_REDIRECT_URI=https://YOUR_HTTPS_HOST/api/oauth/instagram/callback
```

앱 비밀키는 서버의 `.env`에만 입력합니다. 앱 설정을 반영하려면 다음 명령으로 백엔드와 웹 프록시 컨테이너를 다시 만듭니다.

```text
docker compose config -q
docker compose up -d --force-recreate backend frontend
docker compose ps
```

### 7. 웹에서 @yagi_bbi 연결 및 확인

1. **Meta에 등록한 것과 같은 HTTPS 도메인**의 Studio를 엽니다. 예를 들어 콜백이 `https://내-주소/api/oauth/instagram/callback`이면 로그인 화면도 `https://내-주소/`에서 열어야 합니다.
2. **Instagram 연결 설정 → 설정 다시 확인**을 누릅니다. **서버 설정 확인됨** 상태는 Studio 서버의 설정과 현재 접속 주소가 맞다는 뜻입니다. Meta에 실제로 등록된 주소와 권한은 다음 단계에서 확인됩니다.
3. **Instagram으로 로그인**을 눌러 `@yagi_bbi`로 인증하고 접근을 승인합니다.
4. Studio 대시보드에 돌아오면 `@yagi_bbi` 프로필과 팔로워 수가 표시되는지 확인합니다. 게시물·릴스 목록에서 콘텐츠 하나를 열어 인사이트를 확인합니다. 추가 계정 연결과 재연결은 **계정 설정**에서 진행합니다.

### 8. 종료, 다시 실행, 업데이트

테스트를 마치면 터널 터미널에서 **Ctrl+C**를 누르고 프로젝트 루트에서 아래 명령을 실행합니다. DB와 저장된 계정 정보는 PostgreSQL 볼륨에 유지됩니다. 서버를 다시 실행하면 Studio에 다시 로그인합니다.

```text
docker compose down
```

다시 시작할 때는 `docker compose up -d`를 실행합니다. 새 터널 주소를 쓰면 4~6단계에 따라 콜백을 갱신합니다. 최신 브랜치 코드를 적용하려면 아래 명령을 사용합니다.

```text
git switch phase1/instagram-connect
git pull --ff-only origin phase1/instagram-connect
docker compose up --build -d
```

### 문제가 생겼을 때

| 증상 | 확인할 것 |
| --- | --- |
| Docker 데몬에 연결할 수 없음 | Docker Desktop을 열고 기동이 끝난 뒤 `docker info`를 다시 실행합니다. |
| `DATABASE_PASSWORD` 또는 `TOKEN_ENCRYPTION_KEY` 설정 오류 | 프로젝트 루트에 `.env`가 있는지 확인합니다. 암호화 키는 한 줄의 32바이트 Base64 값이어야 합니다. |
| 8080 포트가 이미 사용 중 | `.env`의 `STUDIO_PORT`를 다른 값으로 바꾸고 `docker compose up -d`를 실행합니다. 브라우저 주소와 터널 명령에도 같은 포트를 씁니다. |
| 사이트 또는 `/api/health`가 안 열림 | `docker compose ps`로 상태를 보고 `docker compose logs --tail=100 db backend frontend`로 로그를 확인합니다. 첫 실행 직후에는 백엔드 초기화가 끝난 뒤 다시 시도합니다. |
| HTTPS 사이트가 안 열림 | 로컬 사이트가 먼저 열리는지 확인한 뒤 터널 프로세스와 현재 터널 URL을 확인합니다. |
| 서버 설정이 준비되지 않았다고 표시 | Instagram 제품의 App ID, App Secret, HTTPS 콜백을 채웠는지 확인하고 6단계의 컨테이너 재생성 명령을 실행합니다. |
| 콜백 주소 불일치 또는 인증 요청 만료 | Meta에 등록한 콜백과 `.env`의 값이 같은지 확인합니다. 같은 HTTPS 도메인과 같은 브라우저에서 로그인 버튼을 다시 누릅니다. |
| Meta가 권한 또는 계정 접근을 거부 | `@yagi_bbi`의 공개 프로페셔널 상태, 앱 테스트 계정 등록 및 초대 수락, 필요한 권한의 접근 수준을 확인합니다. |
| 게시물 일부에만 인사이트가 없음 | Meta가 해당 콘텐츠 유형과 시점에 제공하는 데이터인지 확인합니다. 지표마다 조회 가능 여부가 다릅니다. |

문제가 지속되면 위 로그에서 확인한 오류 문구를 공유하세요. App Secret, 토큰 및 콜백의 인증 코드가 포함된 부분은 제거합니다.

### Meta 권한과 공개 운영

| Meta 권한 | 사용처 |
| --- | --- |
| `instagram_business_basic` | 프로페셔널 계정 인증, 프로필·팔로워 수, 미디어 목록, 장기 토큰 갱신 |
| `instagram_business_manage_insights` | 피드·릴스 인사이트 |
| `instagram_business_content_publishing` | Phase 4 발행 시 추가할 권한 |

앱에 등록한 소유·관리 테스트 계정은 Meta의 Standard Access 범위에서 테스트합니다. 다른 크리에이터의 계정에 제공할 때는 필요한 권한의 Advanced Access와 App Review가 필요합니다. 외부 검수용으로 접속 가능한 환경, 권한별 사용 안내와 데모 영상, 사업자 인증, 개인정보 처리방침, Meta가 요구하는 연결 해제·데이터 삭제 절차를 준비합니다. Phase 1에서 구현된 콜백은 OAuth 로그인 콜백입니다. 외부 공개 전 Meta 연결 해제 알림과 데이터 삭제 요청 처리를 별도로 구현하고 검수해야 합니다.

Graph API 버전은 `INSTAGRAM_GRAPH_VERSION`으로 설정하며 기본값은 `v25.0`입니다. 지원 버전과 지표 변경은 업그레이드 전에 공식 문서에서 확인합니다.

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

## 이후 단계

| 단계 | 범위 |
| --- | --- |
| 2 | 한국 트렌드 데이터 연결, 내 콘텐츠 비교, OpenAI 기획·캡션·출처 검증 |
| 3 | 브랜드와 캐릭터 관리, 이미지 생성, 페이지별 재생성, FFmpeg 릴스 편집, 품질 검수 |
| 4 | GCS·Instagram 게시, 예약과 승인, 발행 결과 확인, 중복 방지 |
| 5 | 1시간·24시간·72시간·7일 성과 스냅샷 및 다음 기획용 AI 피드백 |
| 6 | Redis 작업 큐, 반자동 기본 모드와 완전 자동 운영, 비용 상한, GCP 운영 배포, 외부 사용자 공개 |
