# SNS 자동화 플랫폼

React·TypeScript, Spring Boot·Java 21, FastAPI, PostgreSQL로 구성한 SNS 운영 서비스입니다. 인스타그램과 네이버 블로그는 별도 채널이며 처음 연결할 Instagram 계정은 **@yagi_bbi**입니다.

## 사이트 실행 가이드

Studio는 내 PC 또는 GitHub Codespaces에서 실행할 수 있습니다. 각 환경의 HTTPS 주소를 사용해 `@yagi_bbi` 계정을 연결합니다.

| 목표 | 진행 범위 |
| --- | --- |
| Studio 화면만 열기 | 1~3단계 |
| 실제 Instagram 계정 연결 | 1~7단계 |
| Codespaces에서 실행·Instagram 테스트 | [GitHub Codespaces에서 실행하기](#github-codespaces에서-실행하기) |
| Work 이미지·캡션 전송과 예약 | 아래 **ChatGPT Work에서 이미지 초안 보내기** |
| 네이버 블로그 예약 등록 | 아래 **네이버 블로그 Playwright 실행기** |
| 종료 후 다시 실행 또는 업데이트 | 8단계 |

### 1. 준비 및 코드 내려받기

1. [Git](https://git-scm.com/downloads)과 [Docker Desktop](https://docs.docker.com/desktop/)을 설치합니다. Linux에서는 [Docker Engine과 Compose 플러그인](https://docs.docker.com/compose/install/linux/)을 사용할 수 있습니다.
2. Docker Desktop을 실행합니다. Windows에서 WSL 2 설치 또는 업데이트가 필요하면 [Docker Desktop의 Windows 설치 안내](https://docs.docker.com/desktop/setup/install/windows-install/)에 따라 설정한 뒤 Docker Desktop을 다시 엽니다.
3. Windows에서는 **PowerShell**, macOS와 Linux에서는 **터미널**을 열어 아래 명령을 실행합니다. `docker info`가 `linux`를 출력하면 이 프로젝트의 컨테이너를 실행할 준비가 된 것입니다.

```text
git --version
docker compose version
docker info --format '{{.OSType}}'
git clone --branch integration/sns-naver https://github.com/BBIYACK-0834/Instagram-AI-Studio.git
cd Instagram-AI-Studio
```

이미 저장소를 내려받았다면 프로젝트 폴더에서 `git fetch origin` 후 `git switch integration/sns-naver`를 실행합니다. 이후 명령은 모두 `compose.yaml`이 있는 프로젝트 루트에서 실행합니다.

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
| `STUDIO_WORKER_KEY` | Work 초안 전송 또는 Studio 직접 파일 선택을 사용할 때 설정 |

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
2. [Meta 개발자 사이트](https://developers.facebook.com/) 오른쪽 위 **Login**에서 Facebook 계정으로 로그인합니다. 처음이면 [Meta 개발자 등록](https://developers.facebook.com/documentation/development/register)을 마칩니다. **My Apps → Create App**으로 앱을 만들고 사용 사례와 앱 유형을 고르는 화면에서는 **Other → Business**를 선택합니다. 등록을 마치자마자 **Create First App**이 보이면 그 버튼으로 시작할 수 있습니다.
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
git switch integration/sns-naver
git pull --ff-only origin integration/sns-naver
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
| Meta 앱 대시보드에서 페이지를 찾을 수 없다고 표시 | 화면 오른쪽 위에 **Login**이 보이면 Meta 개발자 사이트에서 먼저 로그인하세요. 처음 이용하는 계정이라면 개발자 등록을 마친 뒤 **My Apps**로 들어갑니다. |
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
| `instagram_business_content_publishing` | 실제 발행 시 부여할 권한 |

앱에 등록한 소유·관리 테스트 계정은 Meta의 Standard Access 범위에서 테스트합니다. 다른 크리에이터의 계정에 제공할 때는 필요한 권한의 Advanced Access와 App Review가 필요합니다. 외부 검수용으로 접속 가능한 환경, 권한별 사용 안내와 데모 영상, 사업자 인증, 개인정보 처리방침, Meta가 요구하는 연결 해제·데이터 삭제 절차를 준비합니다. Phase 1에서 구현된 콜백은 OAuth 로그인 콜백입니다. 외부 공개 전 Meta 연결 해제 알림과 데이터 삭제 요청 처리를 별도로 구현하고 검수해야 합니다.

Graph API 버전은 `INSTAGRAM_GRAPH_VERSION`으로 설정하며 기본값은 `v25.0`입니다. 지원 버전과 지표 변경은 업그레이드 전에 공식 문서에서 확인합니다.

- [Meta Instagram Login API 시작](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started)
- [Meta 미디어 인사이트](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights)
- [Meta Graph API 버전](https://developers.facebook.com/docs/graph-api/changelog/versions/)

### 개발 및 테스트

```bash
(cd backend && mvn test)
(cd frontend && npm ci && npm test && npm run build)
docker compose config -q
```

백엔드 테스트는 로컬 HTTP 대역과 Spring MockMvc를 이용해 Meta 응답 처리, state 재사용 방지, 세션 접근 제어, 토큰 암호화, 결측 지표를 검증합니다. 테스트용 PostgreSQL과 토큰 암호화 키를 설정하고 `STUDIO_DB_TEST=true mvn test`를 실행하면 Flyway 스키마, 계정 간 격리, 연결 해제, 만료·재연결 및 토큰 갱신도 테스트합니다. 실제 Meta 앱 설정을 마친 후 위 계정 연결 절차로 별도의 실계정 검증을 진행하세요.

Docker 없이 개발하는 경우 PostgreSQL을 별도로 띄운 후 환경에 `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD`, `TOKEN_ENCRYPTION_KEY`를 설정하고 `backend/`에서 `mvn spring-boot:run`을 실행합니다. `frontend/`에서 `npm run dev`를 실행하면 Vite가 API를 8080 포트의 백엔드로 전달합니다. OAuth를 개발 서버로 시험하는 경우 HTTPS 터널을 Vite 포트에 연결해 콜백과 화면을 같은 호스트로 제공하세요.

## GitHub Codespaces에서 실행하기

아래 명령은 **Codespaces 터미널**에서 실행합니다. 내 PC에서는 브라우저로 접속하면 됩니다.

### 1. Codespace 열기

1. [GitHub 저장소](https://github.com/BBIYACK-0834/Instagram-AI-Studio)에서 `integration/sns-naver` 브랜치를 선택합니다.
2. **Code → Codespaces → Create codespace on integration/sns-naver**를 선택합니다. 이미 Codespace가 있다면 터미널에서 `git fetch origin`, `git switch integration/sns-naver`, `git pull --ff-only origin integration/sns-naver` 순서로 최신 코드를 받습니다.
3. VS Code의 **Terminal → New Terminal**을 열고 `ls compose.yaml .env.example`, `docker info`, `docker compose version`을 실행합니다. `compose.yaml`이 있는 저장소 루트에서 두 Docker 명령이 성공하면 다음 단계로 진행합니다. [GitHub Codespaces 개발 컨테이너 안내](https://docs.github.com/en/codespaces/setting-up-your-project-for-codespaces/adding-a-dev-container-configuration/introduction-to-dev-containers)

### 2. 환경변수 준비 및 실행

처음 한 번만 아래 명령으로 `.env`를 만듭니다. DB 비밀번호, 암호화 키, 초안 첨부에 쓰는 워커 키는 파일에 직접 기록됩니다. 기존 `.env`는 다시 사용합니다.

```bash
if [ ! -f .env ]; then
  umask 077
  db_password="$(openssl rand -hex 24)" &&
  token_key="$(openssl rand -base64 32)" &&
  worker_key="$(openssl rand -hex 24)" &&
  sed -e "s|^DATABASE_PASSWORD=$|DATABASE_PASSWORD=$db_password|" \
      -e "s|^TOKEN_ENCRYPTION_KEY=$|TOKEN_ENCRYPTION_KEY=$token_key|" \
      -e "s|^STUDIO_WORKER_KEY=$|STUDIO_WORKER_KEY=$worker_key|" \
      -e 's|^COOKIE_SECURE=false$|COOKIE_SECURE=true|' \
      .env.example > .env
  unset db_password token_key worker_key
fi

docker compose config -q && docker compose up --build -d && docker compose ps
```

DB가 `healthy`로 표시되고 백엔드가 준비되면 `curl -fsS http://127.0.0.1:8080/api/health`가 `{"status":"up"}`을 반환합니다. 화면과 초안을 확인하는 동안에는 `STUDIO_PUBLISH_ENABLED=false`를 사용합니다.

### 3. 8080 포트 열기

1. VS Code 하단 **Ports** 탭에서 **Add Port**를 눌러 `8080`을 추가합니다. 이미 목록에 있으면 해당 행을 사용합니다. `STUDIO_PORT`를 변경했다면 그 값을 쓰세요.
2. **Forwarded Address**의 HTTPS 주소를 **Open in Browser**로 엽니다. 예를 들어 `https://내-코드스페이스-8080.app.github.dev` 형태입니다. 브라우저 주소 뒤에 `/api/health`를 붙여 헬스 응답도 확인합니다.
3. 본인 브라우저에서 시험할 때 포트 공개 범위는 기본값 **Private**로 둡니다. GitHub 로그인을 요구하면 같은 브라우저에서 인증합니다. 외부 ChatGPT MCP 서버가 직접 접속해야 하는 경우에는 접근 가능한 HTTPS 주소가 필요합니다. [GitHub 포트 전달 및 공개 범위](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace)

Compose의 웹 프록시는 내부에서 HTTP로 응답하고 Codespaces가 브라우저에 HTTPS 주소를 제공합니다. **Ports**의 대상 서비스 프로토콜은 기본 **HTTP**를 사용합니다.

### 4. @yagi_bbi 로그인 및 조회 테스트

1. HTTPS 주소에서 **Instagram 연결 설정**을 엽니다. **OAuth 콜백 주소**에 다른 환경 주소가 보이면 Codespaces 주소에 `/api/oauth/instagram/callback`을 직접 붙입니다. 이 주소를 Meta 앱의 **OAuth Redirect URIs**에 등록합니다. Meta 앱 생성과 테스트 계정 등록은 위의 [Meta 개발자 앱 등록](#5-meta-개발자-앱-등록)을 따릅니다.
2. Codespaces의 프로젝트 루트에서 `.env`를 열고 아래 값으로 교체합니다. 예시 도메인 대신 **Ports** 탭에서 확인한 실제 웹 주소를 넣습니다.

```dotenv
COOKIE_SECURE=true
INSTAGRAM_APP_ID=YOUR_INSTAGRAM_APP_ID
INSTAGRAM_APP_SECRET=YOUR_INSTAGRAM_APP_SECRET
INSTAGRAM_REDIRECT_URI=https://YOUR_CODESPACE-8080.app.github.dev/api/oauth/instagram/callback
```

3. `docker compose up -d --force-recreate backend frontend`를 실행합니다. 같은 HTTPS 주소를 새로고침하고 **Instagram으로 로그인**을 눌러 `@yagi_bbi` 연결, 게시물·릴스 목록, 인사이트 조회를 확인합니다.
4. 새 Codespace를 만들거나 전달 포트가 바뀌면 콜백 주소도 바뀔 수 있습니다. Meta 설정과 `.env`를 같은 새 주소로 갱신하고 백엔드를 다시 시작하세요.

### 5. 예약 발행 테스트와 종료

- **초안 확인**은 발행을 끈 채 **인스타그램 → AI 스튜디오 → 초안함**에서 Work의 이미지 한 장과 캡션을 첨부해 검증할 수 있습니다.
- **실제 게시 테스트**에는 [자동 발행 설정 후 예약하기](#자동-발행-설정-후-예약하기)의 Meta 발행 권한과 GCS 설정이 필요합니다. `STUDIO_GCS_KEY_FILE`은 Codespaces 안에 둔 JSON 키 파일의 절대 경로로 지정하고, 저장소에는 추가하지 않습니다. 설정한 뒤 `docker compose -f compose.yaml -f compose.gcs.yaml up --build -d`로 시작하고 `@yagi_bbi`를 재연결합니다. 운영자가 승인한 테스트 게시물 한 건을 가까운 미래에 예약한 뒤 실행 기록과 Instagram에서 결과를 확인합니다.
- **다시 열기**는 기존 Codespace에서 `docker compose up -d`로 실행합니다. GCS를 사용 중이면 시작할 때도 같은 Compose 조합을 사용합니다. **종료**할 때는 `docker compose stop`을 실행하고 GitHub Codespaces 메뉴에서 해당 Codespace를 중지합니다.

Codespace가 멈춘 동안에는 Studio가 예약 작업을 실행할 수 없습니다. GitHub 기본 유휴 제한은 30분이고, 한 번의 실행은 최대 12시간입니다. 매일 무인 발행을 운영할 때는 아래 [GCP 단일 서버 실행](#gcp-단일-서버-실행)처럼 항상 실행되는 환경을 사용합니다. [GitHub Codespaces 실행 및 종료 안내](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle)

**화면이 열리지 않으면** Codespaces 터미널에서 `docker compose ps`와 `curl -fsS http://127.0.0.1:8080/api/health`를 확인합니다. 내부 응답이 정상이면 **Ports** 탭의 대상 포트와 전달 주소를 확인하세요. 내부 응답도 실패하면 `docker compose logs --tail=100 db backend frontend`로 컨테이너 상태를 확인합니다. [GitHub 포트 전달 문제 해결](https://docs.github.com/en/codespaces/troubleshooting/troubleshooting-port-forwarding-for-github-codespaces)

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

인사이트는 `available`(Meta가 숫자를 반환), `unavailable`(해당 요청에 대한 값이 없음), `unsupported`(이 콘텐츠 유형에서 지원하지 않음)으로 분리합니다. 0은 API가 실제로 0을 반환했을 때만 표시합니다. 팔로우 및 프로필 방문은 피드에서 문서상 지원되는 데이터를 요청합니다. 평균 시청 시간은 릴스에서만 요청하며, 시청 유지율은 현재 별도 수치로 표시하지 않습니다. 인사이트 값은 조회 시점의 응답입니다. AI 스튜디오에서 발행한 콘텐츠의 시간별 스냅샷은 **성과·피드백**에서 확인합니다.

## 네이버 블로그 Playwright 실행기

기존 사이트의 **네이버 블로그** 탭에 완성된 제목·본문과 선택 이미지(PNG 또는 JPEG, 4MiB 이하) 한 장을 저장합니다. 한국 시간으로 예약을 지정하고 승인하면 로컬 실행기가 원고를 받아 SmartEditor ONE의 예약 화면을 조작합니다. 지원 범위는 블로그 한 개, 일반 텍스트 원고, 예약 등록입니다. 실제 공개 시각에는 네이버가 게시합니다.

네이버는 공개 글쓰기 API를 종료했고 사전 허락 없는 자동화 게시를 제한합니다. 네이버로부터 자동 제출 허락을 받은 경우 아래 운영 명령의 `--authorized`를 사용하세요. 설치 검증에는 마지막에 있는 로컬 테스트를 사용합니다. [블로그 글쓰기 API 종료](https://developers.naver.com/notice/article/7527) · [네이버 이용약관](https://policy.naver.com/rules/service.html) · [예약 글 도움말](https://help.naver.com/service/5593/contents/15428?lang=ko&osType=PC)

### 설치와 계정 연결

1. 앱을 최신 브랜치에서 `docker compose up --build -d`로 다시 시작합니다. 기존 Instagram 로그인으로 플랫폼에 로그인하면 네이버 블로그 탭을 열 수 있습니다.
2. 본인 PC에 Python 3.10 이상을 설치합니다. 프로젝트 폴더의 PowerShell에서 다음을 실행합니다. macOS와 Linux에서는 `py` 대신 `python3`를 사용합니다.

```powershell
py -m pip install -r tools/naver-runner/requirements.txt
py -m playwright install chromium
py tools/naver-runner/runner.py login
```

3. Playwright가 연 창에서 네이버에 직접 로그인합니다. 대상 블로그 글쓰기 화면이 열린 것을 확인하고 터미널에서 Enter를 누릅니다. 이 프로그램이 쓰는 브라우저 프로필은 본인 PC의 사용자 홈 아래 `.sns-naver-playwright`에 저장됩니다.
4. 앱의 **네이버 블로그 → Playwright 실행기 연결**에서 블로그 주소에 들어 있는 ID를 입력한 뒤 키를 발급합니다. 키는 다음 터미널 입력에 사용합니다. 브라우저 프로필과 키는 개인 PC에서 관리하며 서버나 Git 저장소에 올리지 않습니다.

### 승인한 원고 자동 등록

PowerShell에서 사이트 주소와 비밀 키를 입력합니다. 로컬 실행이면 기본 주소는 `http://localhost:8080`입니다. 서버에 배포한 앱에는 HTTPS 주소를 사용합니다.

```powershell
$env:SNS_STUDIO_URL = Read-Host '플랫폼 주소'
$keyInput = Read-Host -AsSecureString '실행기 연결 키'
$env:SNS_NAVER_RUNNER_KEY = [System.Net.NetworkCredential]::new('', $keyInput).Password
Remove-Variable keyInput
py tools/naver-runner/runner.py run --authorized
```

macOS/Linux의 Bash에서는 다음과 같이 실행합니다.

```bash
read -r -p '플랫폼 주소: ' SNS_STUDIO_URL
read -r -s -p '실행기 연결 키: ' SNS_NAVER_RUNNER_KEY
export SNS_STUDIO_URL SNS_NAVER_RUNNER_KEY
python3 tools/naver-runner/runner.py run --authorized
```

1. 네이버 블로그 탭에서 **초안 저장 → 원고 확인 및 예약 → 예약 등록 승인**을 선택합니다. 예약 시각은 한국 시간 기준 미래 시각으로, 10분 단위로 입력합니다.
2. 실행기가 작업을 가져옵니다. 다른 블로그로 로그인돼 있거나 예약 날짜·시각이 화면에 제대로 표시되지 않으면 예약 버튼을 누르기 전에 중단합니다. 로그인 만료 시에는 실행기를 종료하고 위 `login` 명령을 다시 실행합니다.
3. 등록 확인 문구가 표시되면 사이트에 **네이버 예약 확인**으로 기록합니다. 확인 문구를 읽지 못하면 **네이버에서 확인 필요**로 표시하며 다시 제출하지 않습니다. 네이버 예약 목록에서 글 제목과 시간을 확인하세요. 이 기록은 예약 등록 상태이며 공개 게시 완료 여부는 네이버에서 확인합니다.

실행기는 로컬 브라우저와 같은 PC에서 켜져 있어야 새 승인 건을 처리할 수 있습니다. 네이버가 이미 등록한 예약은 실행기를 끈 뒤에도 네이버가 게시합니다. 기존 Instagram의 Meta API 예약과 Work 연결은 인스타그램 탭 안에서 이용할 수 있습니다.

### 실계정 없이 테스트

```powershell
py tools/naver-runner/test_runner.py -v
```

이 테스트는 로컬의 테스트 편집기에서 제목·본문 입력, 날짜·시각 선택, 예약 결과 확인, 다른 블로그와 날짜 선택 실패 시 중단을 검증합니다. 실제 계정과 스마트에디터의 화면 구성은 별도로 확인해야 합니다. PostgreSQL 연동 테스트는 `STUDIO_DB_TEST=true`를 설정하고 백엔드 폴더에서 `mvn -Dtest=NaverBlogPostgresTest test`로 실행합니다.

## ChatGPT Work에서 게시물과 성과 보기

이 조회 기능은 Studio의 기존 Meta 연결을 사용합니다. 게시물과 릴스의 게시일·원본 링크·이미지 미리보기 링크와 Meta가 반환한 캡션을 확인할 수 있습니다. 선택한 게시물의 현재 인사이트와 Studio에 저장된 성과 기록을 함께 가져옵니다. Meta가 콘텐츠 유형 필드를 제공하지 않으면 Instagram 원본 링크로 피드와 릴스를 구분합니다. [Meta 미디어 필드 안내](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media)

### 맞춤 MCP를 연결할 수 있는 경우

1. 이 버전으로 배포하고 Studio에서 `@yagi_bbi`를 연결합니다. 아래 Work 연결 절차와 같은 `STUDIO_WORKER_KEY`가 백엔드와 Python 워커에 필요합니다. Compose로 운영 중이면 `docker compose up --build -d`를 실행합니다. 백엔드가 DB 마이그레이션을 적용합니다.
2. Work의 플러그인으로 기존 Studio HTTPS 주소의 `/mcp`를 연결합니다. 이미 연결했다면 도구 목록을 새로고침하고 `list_studio_instagram_media`와 `get_studio_instagram_insights`가 나타나는지 확인합니다.
3. Studio에서 대상 계정을 선택하고 **AI 스튜디오 → 성과·피드백 → Work 조회 코드 발급**을 누릅니다. 코드는 계정 하나에만 적용되고 30분 동안 유효합니다. 다시 발급하거나 **조회 코드 해제**를 누르면 기존 코드가 무효가 됩니다. 코드는 본인의 Work 채팅에서 사용합니다.
4. 플러그인을 선택한 뒤 “이 조회 코드로 @yagi_bbi의 최근 릴스 5개 미리보기 링크를 보여줘”처럼 요청합니다. 다음에는 “두 번째 릴스의 현재 조회수·도달·저장·공유와 24시간 성과를 보여줘”처럼 이어서 물을 수 있습니다.

직접 연결은 Work에서 맞춤 MCP의 읽기 도구를 사용할 수 있는 계정과 권한이 필요합니다. OpenAI 공식 안내에는 Business·Enterprise/Edu의 맞춤 MCP 연결과 Pro의 읽기 연결이 명시되어 있습니다. Plus에서는 아래 파일 경로를 이용하세요. [OpenAI의 맞춤 MCP 지원 범위](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)

### Plus에서 성과 파일로 분석하기

Studio의 **내 콘텐츠**에서 게시물 또는 릴스를 열고 **Work용 성과 파일 내려받기**를 누릅니다. JSON 파일을 Work 채팅에 첨부하고 “현재 조회수·도달·저장·공유와 수집된 시간대별 성과를 요약해 줘”처럼 요청합니다. 게시물끼리 비교하려면 각 파일을 함께 첨부합니다. 파일에는 내려받은 시점의 응답과 실제 저장된 기록이 들어 있습니다. 최신 수치가 필요하면 게시물을 다시 열어 새 파일을 받습니다.

**시간대별 기록**은 Studio에서 발행하고 수집에 성공한 시점에만 존재합니다. 1시간·24시간·72시간·7일 중 기록이 없는 구간은 비워 둡니다. 현재 수치와 과거 기록을 비교할 때 각 기록의 실제 수집 시각을 확인하세요. 두 경로 모두 게시 승인 권한이나 OpenAI API 키 없이 조회할 수 있습니다.

## ChatGPT Work에서 이미지 초안 보내기

ChatGPT Work에서 삐야기 이미지를 만들고 캡션을 확정합니다. 기존 Instagram AI Studio의 **AI 스튜디오 → 초안함**에서 받아 미리보고, 운영자가 최종 승인한 시각에 Studio가 발행합니다. 이 경로에는 별도 OpenAI API 키가 필요 없습니다. Studio는 AI 생성, 검수 및 피드백을 위해 GPT를 호출하지 않습니다. 기존 분석 화면에는 Meta에서 수집한 지표와 Studio가 계산한 점수가 표시됩니다.

### 설정 및 첫 테스트

1. 사이트 실행 가이드 1~7단계를 따라 Studio를 실행하고 `@yagi_bbi`를 연결합니다. `.env`에 충분히 긴 임의의 `STUDIO_WORKER_KEY`를 넣습니다. macOS/Linux에서는 `openssl rand -hex 24`, Windows에서는 2단계의 24바이트 난수 생성 예시를 사용합니다. 같은 값이 Compose의 백엔드와 워커에 전달됩니다. 키는 서버에서 관리합니다.
2. 첫 초안 테스트에서는 `STUDIO_PUBLISH_ENABLED=false`로 두고 `docker compose up --build -d`를 실행합니다. GCS 자격 증명은 초안 저장과 미리보기에 필요하지 않습니다.
3. 맞춤 MCP 쓰기를 사용할 수 있는 ChatGPT 워크스페이스에서는 **Plugins → Add custom MCP server**에서 기존 Studio의 공개 HTTPS 주소 뒤에 `/mcp`를 붙여 연결합니다. 이 서버의 도구 검색은 인증 없이 열려 있으며, 실제 저장에는 Studio가 발급하는 일회용 코드가 필요합니다. Studio 호스팅 주소를 공개 HTTPS로 운영하거나 해당 워크스페이스에서 지원되는 Secure MCP Tunnel을 사용합니다. OpenAI 공식 안내 기준 맞춤 MCP 서버의 쓰기 기능은 Business 및 Enterprise/Edu에서 제공되므로 Plus에서는 아래 직접 파일 선택 경로를 사용하세요. [맞춤 MCP 서버 연결 안내](https://help.openai.com/ko-kr/articles/12584461) · [MCP 연결 테스트 안내](https://developers.openai.com/plugins/deploy/connect-chatgpt)
4. Studio에서 계정 선택이 `@yagi_bbi`인지 확인하고 **Work 전송 코드 발급**을 누릅니다. 코드는 10분 동안 유효하며 초안 한 건에만 쓸 수 있습니다. 새 코드를 만들면 이전 코드는 무효가 됩니다.
5. Work에서 해당 플러그인을 선택하고, 생성 파일이 자동으로 연결되지 않으면 **이미지 한 장을 파일로 직접 선택하거나 첨부**합니다. 그 파일과 최종 캡션을 함께 보내도록 요청하고 Studio의 일회용 코드를 사용합니다. `save_studio_image_draft` 결과에 초안 ID가 돌아옵니다. 파일을 찾을 수 없으면 만료된 링크를 복사하는 대신 Work에서 완성본을 다시 선택합니다.
6. Studio의 **초안함 → 열기**에서 캡션과 이미지를 확인합니다. 처음에는 **Work 초안 · 승인 전** 상태로 저장되며 게시 일정이 없습니다. 첫 테스트는 여기까지 확인합니다.

MCP 연결 메뉴 또는 쓰기 도구를 사용할 수 없는 경우 Work에서 완성 이미지를 내려받고, Studio의 **초안함 → MCP 연결 없이 직접 파일 선택**에서 이미지 한 장과 최종 캡션을 넣어 저장하세요. 이 경로도 동일한 초안과 미리보기를 사용합니다.

지원 형식은 정지 PNG, JPEG, WebP입니다. MCP 첨부는 12MiB 이하, Studio에서 직접 선택하는 파일은 4MiB 이하입니다. Studio는 이미지를 JPEG로 변환하고 세로·가로 비율이 발행 범위를 벗어나면 흰 여백을 추가합니다. 캡션은 최대 2,200자입니다. 첫 연동은 이미지 한 장이며, Work에서 캐러셀·릴스 전송은 다음 확장 범위입니다.

### Work 채팅에서 최종 승인하기

맞춤 MCP 쓰기와 대화 내 앱 화면을 지원하는 워크스페이스에서 기존 Studio 플러그인의 도구 목록을 새로 고칩니다. 아래 자동 발행 설정도 완료해야 실제 승인 버튼이 활성화됩니다.

1. Studio에서 대상 계정을 확인하고 **Work 게시 승인용 코드 발급**을 누릅니다. 이 코드는 10분 동안 유효하고 초안 한 건에만 적용됩니다. 새 코드를 발급하면 같은 계정의 이전 코드가 무효가 됩니다. 평소에 초안 저장까지만 맡길 때는 **Work 전송 코드 발급**을 사용합니다.
2. Work에서 이미지와 캡션을 보낸 뒤 원하는 게시 시간을 요청합니다. 예를 들어 “이 초안을 내일 저녁 8시 한국 시간에 게시할 수 있게 승인 카드를 열어줘”라고 입력합니다. 즉시 게시를 원하면 “지금 게시 승인 카드를 열어줘”라고 요청합니다.
3. 채팅의 **Instagram 게시 승인** 카드에 표시된 계정, 이미지, 캡션과 시각을 확인합니다. 직접 **최종 승인 및 예약** 또는 **최종 승인 및 바로 게시**를 누릅니다. 카드만 열면 초안은 그대로 유지됩니다. 승인 후에는 Studio 게시 대기열에 등록되며, 실제 Meta 응답은 기존 게시 일정과 실행 기록에 남습니다.

승인 카드는 발급 후 최대 5분 동안 유효합니다. 새 카드를 열면 이전 카드의 승인은 무효가 됩니다. 동일 카드는 한 번만 승인할 수 있습니다. 일반 전송 코드로 게시를 예약할 수 없으며, 카드가 지원되지 않는 호스트에서는 Studio에서 승인합니다. 실제 채팅 호스트의 도구 등록과 카드 렌더링은 연결한 워크스페이스에서 확인하세요.

#### 하루 한 건 반복 운영

ChatGPT 예약 작업은 매일 주제·대본·캡션 초안을 준비하거나 제작을 알리는 데 활용할 수 있습니다. 이 앱의 Work 연동은 유효한 승인용 코드와 직접 클릭을 전제로 하므로 예약 작업만으로 이미지 생성부터 실계정 발행까지 무인으로 이어지지 않습니다. 승인한 게시물은 Studio에서 날짜를 나눠 예약할 수 있고, 정해진 시점에는 Studio 서버가 처리하므로 ChatGPT 창을 열어둘 필요가 없습니다.

- [ChatGPT 예약 작업](https://help.openai.com/ko-kr/articles/10291617)
- [맞춤 MCP 연결 및 지원 요금제](https://help.openai.com/ko-kr/articles/12584461)

### 자동 발행 설정 후 예약하기

1. Meta 앱에서 `instagram_business_content_publishing`을 준비합니다. Google Cloud Storage 비공개 버킷과 대상 객체를 업로드·읽을 수 있는 발행용 서비스 계정을 준비합니다. 서버의 `.env`에 `STUDIO_GCS_BUCKET`과 서비스 계정 JSON 파일의 절대 경로 `STUDIO_GCS_KEY_FILE`을 넣습니다. Compose의 AI 워커가 읽을 수 있도록 파일 권한을 설정합니다.
2. `.env`에 `STUDIO_PUBLISH_ENABLED=true`를 넣고 아래 명령으로 반영합니다. 이후에도 이 Compose 조합으로 시작과 업데이트를 실행합니다.

```bash
docker compose -f compose.yaml -f compose.gcs.yaml config -q
docker compose -f compose.yaml -f compose.gcs.yaml up --build -d
```

3. Studio에서 `@yagi_bbi`를 **다시 연결**하고 Meta에서 발행 권한을 승인합니다. 설정을 Docker에 반영한 다음 재연결해야 새 권한이 OAuth 요청에 포함됩니다.
4. **초안함 → 열기**에서 캡션과 이미지 미리보기를 확인한 뒤 예약 일시를 선택하고 **최종 승인 및 예약**을 누릅니다. 시각은 브라우저의 기기 시간으로 입력하고 Studio가 절대 시각으로 저장합니다.
5. **게시 일정**과 **실행 기록**에서 예약 및 발행 상태를 확인합니다. 예약 시간이 되면 Studio가 발행 요청을 처리하고 Meta에서 미디어를 다시 조회해 성공을 기록합니다. 서버가 꺼져 있거나 Meta 처리에 시간이 걸리면 예약 시각보다 늦어질 수 있습니다. 결과가 불확실하면 자동으로 재발행하지 않고 확인 대기로 기록합니다. 예약을 멈추려면 **게시 설정 → 예약 게시 일시 중지**를 누릅니다.

- [Meta 발행 API](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/)
- [Google Cloud Storage 서명 URL](https://docs.cloud.google.com/storage/docs/access-control/signed-urls)

### 테스트 실행

백엔드의 `WorkDraftPostgresTest`는 테스트 PostgreSQL 환경과 `STUDIO_WORK_TEST_IMAGE`(로컬 이미지 절대 경로)가 있을 때 실행합니다. Python 워커 의존성을 설치하고 백엔드 폴더에서 `STUDIO_DB_TEST=true mvn -Dtest=WorkDraftPostgresTest test`를 실행합니다. 테스트는 MCP 도구 검색·전송, 실제 DB 저장, 원본 캡션, 사용자 인증 기반 미리보기, 업로드 전용 코드의 게시 거부, 이전 카드·중복 승인 차단, 게시 대기열 등록을 확인합니다. 로컬 테스트에서는 ChatGPT 첨부 서버의 다운로드 응답과 Instagram 인증을 테스트 입력으로 대체하며 실제 Meta 게시 요청을 보내지 않습니다.

### 성과 수집 및 다음 콘텐츠 피드백

성과 화면에서는 Meta가 제공하는 경우 실제 팔로워 연령대 집계를 확인할 수 있습니다. 해당 집계는 기획 시 목표 타깃과 비교하는 데도 사용합니다.

자동 발행에 성공한 게시물은 게시 후 1시간·24시간·72시간·7일의 지표를 수집합니다. 서버가 중단돼 이미 더 늦은 시점에 도달했다면 놓친 구간을 실행 기록에 표시합니다. 좋아요·댓글·공유·저장·프로필 방문·게시물에 귀속 가능한 팔로우 등은 해당 형식에서 Meta가 반환하는 값만 표시합니다. 지원하지 않는 시청 유지율과 계정 전체 팔로워 변화는 게시물 성과로 추정하지 않습니다.

성과 점수는 자체 평가입니다. 같은 계정의 같은 형식·게시 경과 시간이 비슷한 자료를 지표별로 비교합니다. 공유·저장·팔로우·참여율은 도달 계정 수를 분모로 사용합니다. 비교 표본이 지표별 3개 미만이면 해당 지표의 점수를 내지 않고, 비교 가능한 지표끼리 가중치를 다시 적용합니다. Work에서 다음 콘텐츠를 만들 때 **성과·피드백**에 표시된 실제 지표와 평가를 참고할 수 있습니다.

### GCP 단일 서버 실행

Compute Engine Linux VM에 Docker Engine과 Compose v2를 설치합니다. 고정 외부 IP와 공개 DNS를 연결하고 방화벽에서 웹 포트 80/443을 허용합니다. `STUDIO_DOMAIN`에는 프로토콜·경로를 제외한 도메인만 입력합니다. `COOKIE_SECURE=true`를 설정하고 Meta와 `.env`의 콜백을 해당 도메인의 HTTPS 주소로 등록합니다. Caddy가 공개 HTTPS를 처리하고 PostgreSQL과 AI 워커는 내부 Compose 네트워크에 둡니다.

```bash
docker compose -f compose.yaml -f compose.gcs.yaml -f compose.gcp.yaml config -q
docker compose -f compose.yaml -f compose.gcs.yaml -f compose.gcp.yaml up --build -d
docker compose -f compose.yaml -f compose.gcs.yaml -f compose.gcp.yaml ps
```

운영 시 `.env`, 서명용 자격 증명, PostgreSQL 및 제작물 볼륨의 저장·백업은 VM 운영자가 관리합니다. DB 작업 대기열과 임대 잠금을 사용해 재시작 후 대기 작업을 복구합니다. 프런트엔드와 로컬 제작물 볼륨, 웹 세션이 같은 VM에 있으므로 수평 확장에는 공유 스토리지 및 공유 세션 구성이 필요합니다. 다른 운영자의 계정을 공개 서비스로 연결하기 전에는 Meta 검수, 공개 개인정보 처리방침, 계정 해지 및 데이터 삭제 절차를 준비하세요. [Compute Engine 인스턴스 안내](https://docs.cloud.google.com/compute/docs/instances/create-start-instance)
