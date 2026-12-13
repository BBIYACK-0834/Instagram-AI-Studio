# SNS 자동화 플랫폼

React·TypeScript, Spring Boot·Java 21, FastAPI, PostgreSQL로 구성한 SNS 운영 서비스입니다. OpenAI API 키(토큰 과금) 없이 본인이 구독 중인 **ChatGPT Work(MCP)** 세션에서 콘텐츠를 만들고, Studio로 넘겨 **인스타그램 자동 발행**과 **네이버 블로그 초안·발행**을 처리합니다.

---

## 쿠팡 파트너스와 계정별 링크 운영

한 명이 여러 Instagram 계정을 관리하는 구성입니다. 현재 예약의 제휴 허용 여부는 각 ChatGPT 작업의 지시문에서 별도로 관리합니다. 서버 키나 계정 목록을 바꿔도 광고가 자동으로 시작되거나 새 예약이 생성되지 않습니다.

### API 승인 전

1. 본인이 직접 발급해 상품을 확인한 파트너스 URL을 **해당 계정에만** `register_profile_link`로 한 번 등록합니다. `is_affiliate=true`를 지정하고 Instagram 프로필에는 `/l/계정명` 주소를 연결합니다. 등록은 즉시 허브에 공개됩니다.
2. `search_coupang_products(account="home.pick_kr", keyword="정리대")`로 조회합니다. 키가 없으면 `configured=false`이고 기존 허브 제목에 검색어가 모두 포함된 후보만 `registeredCandidates`에 반환됩니다. 실시간 가격, 재고, 수수료 귀속은 검증하지 않습니다.
3. 예약에서 제휴를 명시적으로 허용했고 주제와 상품이 일치할 때만 기존 URL·상품명과 `is_affiliate=true`를 담은 `link`, `monetization_type="affiliate"`, 첫 줄 수수료 고지, 마지막 `cta` 슬라이드를 `render_and_save_carousel_draft`에 전달합니다. 별도 릴스에도 고지를 유지합니다. 후보가 없거나 불확실하면 링크와 가격을 빼고 일반 콘텐츠로 진행합니다.
4. 테스트 초안은 반드시 `auto_publish=false`로 지정합니다. 개인용 연결에서 이 옵션을 생략하면 실제 발행 대기열에 들어갈 수 있습니다. 링크 공개와 피드 저장은 별도 작업입니다. 저장 실패 시 허브를 먼저 확인하고 동일한 피드를 중복 전송하지 마세요.

### API 승인 후와 추가 계정

- 운영 서버의 `.env`에만 `COUPANG_ACCESS_KEY`와 `COUPANG_SECRET_KEY`를 설정합니다. 값은 채팅이나 Git에 붙여넣지 않습니다. 키 존재와 실제 권한은 다릅니다. 첫 검색에서 성공 응답과 상품의 `affiliateUrl`을 확인한 후 사용합니다. 검색 오류나 빈 결과일 때 가격이나 URL을 추측하지 않습니다.
- 이미 Instagram에 연결한 생활 상품 계정을 `STUDIO_PRODUCT_ACCOUNTS=shop.one,shop.two`처럼 추가합니다. 기존 세 계정의 분야는 유지합니다. 추가 계정은 `get_writing_guidelines(niche="living_item", account="shop.one")`처럼 대상도 지정합니다. 새 계정의 GPT 예약과 프로필 허브 주소는 별도로 설정합니다.
- 변경한 버전을 배포할 때 기존 Compose 설정을 유지하고 `docker compose up -d --build ai backend frontend`로 반영합니다. 이후 환경 변수만 바꿀 때는 `docker compose up -d ai`로 충분합니다. 연결된 클라이언트에 새 선택지가 안 보이면 MCP 도구 목록을 새로 고칩니다.
- 운영 화면의 제휴 클릭은 전체 클릭에 포함됩니다. 현재 허브 링크의 누적 이동 횟수이며 고유 방문자, 주문, 정산 수수료는 집계하지 않습니다. 허브 파일은 단일 AI 워커용입니다. 여러 워커로 확장하려면 저장소와 잠금을 공유해야 합니다.

## 처음부터 따라하는 왕초보 실행 가이드 (초등학생도 따라하는 A to Z)

컴퓨터 명령어를 처음 써보는 분도 **위에서 아래로 순서대로 복사·붙여넣기**만 하면 끝까지 실행할 수 있도록 모든 클릭 위치를 적었습니다.

> **PowerShell(파워셸) 여는 법 (Windows)**
> 키보드 왼쪽 아래 **윈도우 키(⊞)**를 누르고 `PowerShell`이라고 친 뒤 **Windows PowerShell**을 클릭합니다. ("관리자 권한"이라고 적힌 단계에서는 오른쪽의 **관리자로 실행**을 클릭하세요.)
> 파워셸 창에서 복사한 명령어를 붙여넣을 때는 **마우스 오른쪽 클릭**(또는 `Ctrl + V`) 후 **Enter**를 누르면 됩니다.

---

### 1단계. 필수 프로그램 3개 설치하기 (최초 1회만)

#### ① Git 설치 (코드 내려받는 프로그램)
- **Windows**: PowerShell 창을 열고 아래 한 줄을 붙여넣고 Enter를 누릅니다. (설치할까요? 물으면 `Y` 입력 후 Enter)
  ```powershell
  winget install --id Git.Git -e --source winget
  ```
  *(만약 `winget` 오류가 나면 [Git 다운로드 페이지](https://git-scm.com/downloads/win)에서 **64-bit Git for Windows Setup**을 받아 `Next`만 계속 눌러 설치합니다.)*
- **macOS**: 터미널을 열고 `git --version`을 치면 자동 설치 안내가 뜹니다.

#### ② Docker Desktop 설치 및 켜기 (서버를 실행하는 프로그램)
**Windows 기준**
1. [Docker Desktop 공식 다운로드](https://docs.docker.com/desktop/setup/install/windows-install/)에서 파란색 **Download Docker Desktop for Windows - x86_64** 버튼을 눌러 파일을 받고 더블클릭합니다.
2. 설치 화면에서 **Use WSL 2 instead of Hyper-V**에 체크된 그대로 `OK`를 누르고, 끝나면 **컴퓨터를 재부팅**합니다.
3. 만약 "WSL 2 installation is incomplete" 같은 창이 뜨면, PowerShell을 **관리자로 실행**한 뒤 아래 두 줄을 차례대로 입력하고 다시 재부팅합니다.
   ```powershell
   wsl --install
   wsl --update
   ```
4. 바탕화면의 **Docker Desktop(고래 그림)**을 더블클릭해 켭니다.
   - 약관 동의 창이 뜨면 `Accept` 클릭 → 로그인 창이 뜨면 오른쪽 위나 아래의 `Continue without signing in`(로그인 없이 계속) 클릭 → 설문조사는 `Skip`을 누릅니다.
5. Docker Desktop 창 **왼쪽 맨 아래 막대가 초록색(`Engine running`)**으로 바뀔 때까지 1분 정도 기다립니다.
6. PowerShell 창을 새로 열고 아래 3줄을 붙여넣어 확인합니다. 마지막에 `linux`라는 글자가 나오면 성공입니다!
   ```powershell
   docker --version
   docker compose version
   docker info --format '{{.OSType}}'
   ```

**macOS 기준**
1. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/)에서 본인 맥 칩셋(Apple Silicon 또는 Intel)에 맞는 파일을 받아 응용 프로그램으로 옮긴 뒤 실행합니다.
2. 왼쪽 아래가 **초록색(`Engine running`)**이 되면 터미널에서 `docker compose version`으로 확인합니다.

#### ③ cloudflared 설치 (내 컴퓨터 서버를 외부 HTTPS 주소로 연결해 주는 프로그램)
- **Windows**: PowerShell에 아래 한 줄을 붙여넣고 Enter를 누릅니다.
  ```powershell
  winget install --id Cloudflare.cloudflared
  ```
  설치가 끝나면 **지금 열려 있는 PowerShell 창을 X 눌러 닫고, 새 PowerShell 창을 다시 엽니다.** 그다음 아래 명령을 쳐서 버전 숫자가 나오는지 확인합니다.
  ```powershell
  cloudflared --version
  ```
- **macOS**: 터미널에서 `brew install cloudflared` 실행 후 `cloudflared --version`으로 확인합니다.

---

### 2단계. 코드 내려받기 & 비밀키(`.env`) 자동 생성하기

새로 연 PowerShell(또는 터미널) 창에 아래 블록을 **통째로 복사해서 붙여넣고 Enter**를 누릅니다. 바탕화면에 `Instagram-AI-Studio` 폴더를 만들고 비밀키까지 자동으로 세팅합니다.

**Windows PowerShell**
```powershell
cd "$HOME\Desktop"
if (!(Test-Path "Instagram-AI-Studio")) {
    git clone --branch integration/sns-naver https://github.com/BBIYACK-0834/Instagram-AI-Studio.git
}
cd "Instagram-AI-Studio"

if (!(Test-Path .env)) { Copy-Item .env.example .env }
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
function New-Hex($len) {
    $b = New-Object byte[] $len; $rng.GetBytes($b)
    ([BitConverter]::ToString($b).Replace('-', '').ToLowerInvariant())
}
$keyBytes = New-Object byte[] 32; $rng.GetBytes($keyBytes)
$content = Get-Content .env -Raw
$dbPw = New-Hex 24
$encKey = [Convert]::ToBase64String($keyBytes)
$workerKey = New-Hex 24
$mcpToken = New-Hex 24
$rng.Dispose()

$content = $content -replace '(?m)^DATABASE_PASSWORD=.*$', "DATABASE_PASSWORD=$dbPw"
$content = $content -replace '(?m)^TOKEN_ENCRYPTION_KEY=.*$', "TOKEN_ENCRYPTION_KEY=$encKey"
$content = $content -replace '(?m)^STUDIO_WORKER_KEY=.*$', "STUDIO_WORKER_KEY=$workerKey"
$content = $content -replace '(?m)^STUDIO_MCP_PERSONAL_TOKEN=.*$', "STUDIO_MCP_PERSONAL_TOKEN=$mcpToken"
Set-Content -Path .env -Value $content -NoNewline

Write-Host ""
Write-Host "=========================================================="
Write-Host "아래 영어+숫자 한 줄(개인용 Bearer 토큰)을 복사해 메모장에 적어두세요!"
Write-Host $mcpToken
Write-Host "=========================================================="
```

**macOS / Linux**
```bash
cd ~/Desktop
test -d Instagram-AI-Studio || git clone --branch integration/sns-naver https://github.com/BBIYACK-0834/Instagram-AI-Studio.git
cd Instagram-AI-Studio

test -f .env || cp .env.example .env
DB_PW=$(openssl rand -hex 24)
ENC_KEY=$(openssl rand -base64 32)
WORKER_KEY=$(openssl rand -hex 24)
MCP_TOKEN=$(openssl rand -hex 24)

sed -i.bak \
  -e "s|^DATABASE_PASSWORD=.*|DATABASE_PASSWORD=$DB_PW|" \
  -e "s|^TOKEN_ENCRYPTION_KEY=.*|TOKEN_ENCRYPTION_KEY=$ENC_KEY|" \
  -e "s|^STUDIO_WORKER_KEY=.*|STUDIO_WORKER_KEY=$WORKER_KEY|" \
  -e "s|^STUDIO_MCP_PERSONAL_TOKEN=.*|STUDIO_MCP_PERSONAL_TOKEN=$MCP_TOKEN|" \
  .env && rm -f .env.bak

echo "=== 아래 개인용 Bearer 토큰을 복사해 메모장에 적어두세요! ==="
echo "$MCP_TOKEN"
```

---

### 3단계. Studio 서버 켜기

방금 그 PowerShell(터미널) 창에서 이어서 아래 두 줄을 붙여넣고 Enter를 누릅니다. (처음 실행할 때는 프로그램을 조립하느라 **3~5분 정도** 걸립니다. 글자가 멈출 때까지 기다려 주세요.)

```powershell
docker compose up --build -d
docker compose ps
```

1. 표가 출력되면서 `db`, `backend`, `frontend`, `ai` 4줄의 상태(`STATUS`)에 모두 **`Up`**이라고 적혀 있으면 성공입니다.
2. 인터넷 브라우저(크롬/엣지)를 열고 주소창에 `http://localhost:8080/api/health`를 입력합니다.
3. 화면에 `{"status":"up"}` 글자가 보이면 내 컴퓨터에 서버가 완벽하게 켜진 것입니다! (안 뜨면 30초만 기다렸다가 새로고침해 보세요.)

---

### 4단계. 외부 HTTPS 주소 만들기 & 인스타그램 계정 연결하기

#### ① 외부 접속용 HTTPS 주소 켜기 (`cloudflared`)
1. **지금 열려 있는 창은 그대로 두고, PowerShell(터미널) 창을 하나 더 새로 엽니다.** (이제 창이 2개입니다.)
2. **새로 연 2번 창**에 아래 한 줄을 입력하고 Enter를 누릅니다.
   ```powershell
   cloudflared tunnel --url http://127.0.0.1:8080
   ```
3. 5~10초 뒤 네모 박스 안에 **`https://영어단어들.trycloudflare.com`** 형태의 주소가 나타납니다.
   - 이 주소를 마우스로 드래그해 복사한 뒤 메모장에 붙여넣어 두세요.
   - **주의: 이 2번 창은 자동화를 쓰는 동안 절대 닫지 마세요!** (최소화만 해두세요.)

#### ② 인스타그램 프로페셔널 계정 전환 & Meta 앱 번호 3개 받기 (최초 1회)
1. 연결할 인스타그램 계정(예: `@yagi_bbi`)을 스마트폰 인스타 앱에서 **설정 → 계정 유형 및 도구 → 프로페셔널 계정으로 전환**(크리에이터 또는 비즈니스, **공개 계정**)으로 바꿉니다.
2. PC 브라우저에서 [Meta 개발자 사이트](https://developers.facebook.com/) 접속 → 오른쪽 위 **Login** → **내 앱(My Apps) → 앱 만들기(Create App)** 클릭.
3. 앱 이름(예: `SNS 스튜디오`) 입력 → 이용 사례에서 **Instagram에서 메시지 및 콘텐츠 관리** 선택 후 생성합니다.
4. 왼쪽 메뉴 **이용 사례 → 맞춤 설정 → API setup with Unified login** 클릭:
   - **Configure your app → Create new configuration** 클릭 → 권한에서 `instagram_basic`, `instagram_manage_insights`, `instagram_content_publish` 3개가 모두 포함되었는지 확인하고 생성합니다.
   - **Redirect URL** 칸에 아까 복사한 주소 뒤에 `/api/oauth/instagram/callback`을 붙여서 입력하고 저장합니다.
     - 예시: `https://영어단어들.trycloudflare.com/api/oauth/instagram/callback`
   - 화면에 적힌 숫자인 **Configuration ID(구성 ID)**를 메모장에 적어둡니다.
5. 같은 화면의 **Generate access tokens → Add account**에서 내 인스타 계정(`@yagi_bbi`)을 추가합니다.
   - 그다음 PC에서 [인스타그램 웹](https://www.instagram.com/)에 로그인 → **설정 → 웹사이트 권한 → 앱 및 웹사이트 → 테스터 초대**에서 **수락**을 누릅니다.
6. 다시 Meta 개발자 화면 왼쪽 메뉴 **앱 설정 → 기본(Basic)**을 눌러 **앱 ID(App ID)**와 **앱 시크릿 코드(App Secret - 보기 클릭)**를 복사해 메모장에 적어둡니다. (총 3개: 앱 ID, 구성 ID, 앱 시크릿)

#### ③ 메모장으로 `.env` 열어서 번호 3개 넣기
1. 아까 서버를 켰던 **1번 PowerShell 창**으로 돌아가서 아래 명령어로 `.env` 파일을 메모장으로 바로 엽니다.
   - Windows: `notepad .env`
   - macOS: `open -e .env`
2. 메모장이 열리면 아래 항목들을 찾아서 방금 적어둔 내 값으로 바꾼 뒤 **저장(`Ctrl + S`)**하고 메모장을 닫습니다. (`영어단어들.trycloudflare.com`은 내 실제 주소로 바꾸세요!)
   ```dotenv
   COOKIE_SECURE=true
   INSTAGRAM_UNIFIED_APP_ID=여기에_숫자_앱ID_붙여넣기
   INSTAGRAM_UNIFIED_APP_SECRET=여기에_앱시크릿_붙여넣기
   INSTAGRAM_UNIFIED_CONFIG_ID=여기에_숫자_구성ID_붙여넣기
   INSTAGRAM_REDIRECT_URI=https://영어단어들.trycloudflare.com/api/oauth/instagram/callback
   STUDIO_PUBLIC_ORIGIN=https://영어단어들.trycloudflare.com
   STUDIO_PUBLISH_ENABLED=true
   ```
3. **1번 PowerShell 창**에서 아래 한 줄을 쳐서 변경된 설정을 서버에 적용합니다.
   ```powershell
   docker compose up -d
   ```
4. 브라우저 주소창에 `https://영어단어들.trycloudflare.com`을 입력해 접속한 뒤 **Instagram 연결 설정 → Instagram으로 로그인**을 눌러 `@yagi_bbi`를 승인하면 연결 끝!
   - **2번째, 3번째 부계정(살림템·재테크 계정) 추가할 때**: 똑같이 프로페셔널 전환 + Meta 테스터 추가/수락 후, Studio 웹 화면의 **계정 설정 → 계정 추가 연결** 버튼만 누르면 여러 계정이 한 번에 등록됩니다!

---

### 5단계. ChatGPT Work에 내 서버 연결하기 (최초 1회)

1. ChatGPT 웹 화면의 **Plugins(플러그인) → Add custom MCP server** 메뉴를 클릭합니다.
2. 빈칸에 아래 두 가지만 입력하고 저장합니다.
   - **Server URL**: `https://영어단어들.trycloudflare.com/mcp` *(맨 뒤에 `/mcp` 꼭 붙이기!)*
   - **Authentication → Bearer Token**: 2단계에서 메모장에 적어둔 **개인용 Bearer 토큰** 한 줄 붙여넣기
3. 연결이 끝나면 ChatGPT 채팅창에서 이 플러그인을 선택하고 **`@도움말`**이라고 입력해 보세요!
   - 전체 자동화 기능 안내 표가 쫙 출력되면 100% 완벽하게 연결된 것입니다.

---

### 6단계. 매일 15분 돈 버는 실전 사용법 (초간단 3스텝)

#### 스텝 1. 원클릭으로 인스타 + 네이버 블로그 글·그림 동시에 뽑기 (5분)
1. 브라우저에서 내 Studio 주소(`https://영어단어들.trycloudflare.com`) 접속 → 위쪽에서 계정 선택 → **인스타그램 → AI 스튜디오 → 초안함** 클릭.
2. 맨 위 **「수익화 원클릭 프롬프트 생성기」**에서:
   - **분야**: `@yagi_bbi 캐릭터 공감툰` / `살림·자취 꿀템` / `재테크·지원금` 중 선택
   - **네이버 블로그 동시 생성**: `제휴 수익형` 또는 `정보성 SEO` 선택
   - **주제**: 원하는 상품/주제를 적거나, **아예 비워두기**(비워두면 오늘 한국 실시간 트렌드 + 내 계정 고성과 주제로 알아서 기획함)
3. **프롬프트 원클릭 복사** 버튼을 누르고, ChatGPT Work 채팅창에 **붙여넣기(`Ctrl + V`) 후 Enter**만 누릅니다.
4. ChatGPT가 알아서 트렌드 분석 → 과거 성과 분석 → 캐러셀 이미지 생성 → **인스타 초안함 + 네이버 블로그 초안함에 자동 저장**까지 끝내줍니다!

#### 스텝 2. 내 코멘트 1줄 적고 황금 시간대에 인스타 예약 걸기 (5분)
1. Studio **초안함**에서 **초안 새로고침 → 열기**를 누릅니다.
2. 캡션 칸에 적힌 `[내 한 줄 코멘트/실사용 평]` 부분을 지우고 **내 진짜 말투로 1~2줄** 적은 뒤 **캡션 수정 저장**을 누릅니다. (AI 티를 없애고 구매·공유를 폭발시키는 핵심!)
3. 바로 아래 **도달 피크 시간 원클릭 선택**에서 **`출근길 피크 (08:00)` / `점심 피크 (12:20)` / `야간 최고 피크 (20:30)`** 중 하나를 클릭하고 **최종 승인 및 예약**을 누르면 끝! (예약 시각에 서버가 알아서 인스타에 올려줍니다.)

#### 스텝 3. 네이버 블로그 5초 만에 발행하기 (5분)
1. Studio 위쪽 **네이버 블로그** 탭 클릭 → 방금 자동 저장된 글 옆의 **원고 확인 및 발행** 클릭.
2. **네이버 블로그 글쓰기 열기** 클릭 → Studio 화면의 **제목 복사**, **본문 복사**, **이미지 저장** 버튼을 차례대로 눌러 네이버 글쓰기 창에 붙여넣고 발행하면 끝!
   - *수익·저품질 방지 꿀팁*: 네이버 블로그는 **정보성 글 3개 올릴 때 제휴 링크(쿠팡/브랜드커넥트) 글 1개** 비율로 올리면 저품질 없이 검색 상위 노출과 수익이 동시에 쌓입니다.

---

### 컴퓨터 끄기 전 & 다음 날 다시 켤 때 (매일 쓰는 3줄 요약)

**컴퓨터 끌 때** (2번 터널 창은 닫고, 1번 창에서 아래 실행 — 저장된 글과 계정은 절대 안 지워집니다!)
```powershell
cd "$HOME\Desktop\Instagram-AI-Studio"
docker compose stop
```

**다음 날 컴퓨터 켜고 다시 시작할 때**
1. **Docker Desktop(고래 아이콘)**을 켜서 초록불(`Engine running`) 확인
2. **1번 PowerShell 창** 열고 서버 켜기:
   ```powershell
   cd "$HOME\Desktop\Instagram-AI-Studio"
   docker compose up -d
   ```
3. **2번 PowerShell 창** 열고 외부 주소 켜기:
   ```powershell
   cloudflared tunnel --url http://127.0.0.1:8080
   ```
   *(주의: 무료 `cloudflared`는 껐다 켜면 `https://새단어들.trycloudflare.com`으로 주소가 바뀝니다. 주소가 바뀌었을 때는 `notepad .env`의 주소 2줄, Meta Redirect URL, ChatGPT Work의 `/mcp` 주소만 새 주소로 바꿔주고 `docker compose up -d`를 한 번 쳐주면 됩니다. 이게 귀찮아지면 아래 [GCP 단일 서버 실행](#gcp-단일-서버-실행)으로 24시간 고정 주소를 쓰면 됩니다!)*

---

## 사이트 실행 가이드 (상세 레퍼런스)

Studio는 내 PC 또는 GitHub Codespaces에서 실행할 수 있습니다. 각 환경의 HTTPS 주소를 사용해 `@yagi_bbi` 계정을 연결합니다.

| 목표 | 진행 범위 |
| --- | --- |
| Studio 화면만 열기 | 1~3단계 |
| 실제 Instagram 계정 연결 | [Meta 앱에서 Unified Login 설정](#4-unified-login과-테스트-계정-설정) → [Studio에 반영 및 계정 연결](#5-meta-설정을-codespace에-반영하고-계정-연결) |
| Codespaces에서 실행·Instagram 테스트 | [GitHub Codespaces에서 실행하기](#github-codespaces에서-실행하기) |
| Work 이미지·캡션 전송과 예약 | 아래 **ChatGPT Work에서 이미지 초안 보내기** |
| 네이버 블로그 예약 등록 | 아래 **네이버 블로그 Playwright 실행기** |
| 종료 후 다시 실행 또는 업데이트 | 8단계 |

### 1. 준비 및 코드 내려받기

1. [Git](https://git-scm.com/downloads)과 [Docker Desktop](https://docs.docker.com/desktop/)을 설치합니다. Linux에서는 [Docker Engine과 Compose 플러그인](https://docs.docker.com/compose/install/linux/)을 사용할 수 있습니다.
2. Docker Desktop을 실행합니다. Windows에서 WSL 2 설치 또는 업데이트가 필요하면 [Docker Desktop의 Windows 설치 안내](https://docs.docker.com/desktop/setup/install/windows-install/)에 따라 설정한 뒤 Docker Desktop을 다시 엽니다.
3. Windows에서는 **PowerShell**, macOS와 Linux에서는 **터미널**을 열어 아래 명령을 실행합니다. 아래 Docker 엔진 확인 명령이 `linux`를 출력하면 이 프로젝트의 컨테이너를 실행할 준비가 된 것입니다.

```text
git --version
docker compose version
docker info --format '{{.OSType}}'
git clone --branch integration/sns-naver https://github.com/BBIYACK-0834/Instagram-AI-Studio.git
cd Instagram-AI-Studio
```

이미 저장소를 내려받았다면 프로젝트 폴더에서 아래 블록을 실행합니다. 이후 명령은 모두 `compose.yaml`이 있는 프로젝트 루트에서 실행합니다.

```bash
git fetch origin
git switch integration/sns-naver
git pull --ff-only origin integration/sns-naver
```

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
| `INSTAGRAM_UNIFIED_APP_ID`, `INSTAGRAM_UNIFIED_APP_SECRET`, `INSTAGRAM_UNIFIED_CONFIG_ID`, `INSTAGRAM_REDIRECT_URI` | HTTPS 주소와 Meta 구성을 준비한 뒤 입력 |
| `INSTAGRAM_UNIFIED_GRAPH_VERSION` | 기본값 `v27.0` |
| `STUDIO_WORKER_KEY` | Work 초안 전송 또는 Studio 직접 파일 선택을 사용할 때 설정 |

이미 실행한 프로젝트라면 기존 `DATABASE_PASSWORD`와 `TOKEN_ENCRYPTION_KEY`를 유지하세요. PostgreSQL은 처음 DB를 초기화할 때 비밀번호를 적용하고, 이미 저장된 Instagram 토큰은 당시 암호화 키로 복호화합니다. `.env`는 Git에서 제외됩니다.

### 3. Studio 로컬 실행

```text
docker compose config -q
docker compose up --build -d
docker compose ps
```

첫 실행은 컨테이너 이미지와 빌드 의존성을 내려받습니다. PostgreSQL이 준비되면 Spring Boot가 시작하고 Flyway가 테이블을 생성합니다. 위 마지막 명령의 출력에서 `db`가 `healthy`이고 `backend`, `frontend`, `ai`가 실행 중인지 확인합니다.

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

1. [공식 설치 안내](https://developers.cloudflare.com/tunnel/downloads/)에서 운영체제에 맞는 `cloudflared`를 설치합니다. Windows에서는 시스템에 맞는 MSI로 설치한 뒤 새 PowerShell 창을 엽니다. macOS에서 Homebrew를 사용한다면 아래 블록으로 설치합니다.

   ```bash
   brew install cloudflared
   ```
2. Studio 컨테이너를 켜 둔 채 새 터미널에서 아래 명령을 실행합니다.

```text
cloudflared --version
cloudflared tunnel --url http://127.0.0.1:8080
```

3. 터미널에 표시된 `https://…trycloudflare.com` 주소로 접속합니다. Studio 첫 화면에서 **Instagram 연결 설정**을 누르거나 HTTPS 주소 뒤에 `/?setup=instagram`을 붙입니다.
4. 화면의 **OAuth 콜백 주소**를 복사합니다. 예를 들어 터널 주소가 `https://studio-example.trycloudflare.com`이면 콜백 주소는 `https://studio-example.trycloudflare.com/api/oauth/instagram/callback`입니다. 예시 대신 터미널에 표시된 실제 도메인을 사용하세요.

Quick Tunnel을 켜 둔 동안 임시 주소는 인터넷에서 접근할 수 있습니다. 테스트 중에는 터널 터미널을 열어 두세요. 터널을 새로 시작해 주소가 바뀌면 Meta와 `.env`의 콜백을 모두 갱신해야 합니다. [Cloudflare Quick Tunnel 안내](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

### 로컬에서 Unified Login 설정 반영

[Meta 앱 만들기](#3-meta-개발자-앱-만들기)와 [Unified Login 설정](#4-unified-login과-테스트-계정-설정)을 따릅니다. Meta에 등록할 때 위에서 복사한 터널 또는 Studio HTTPS 주소의 콜백을 사용합니다.

macOS·Linux에서는 아래 Codespaces 가이드의 [Meta 설정 반영 블록](#5-meta-설정을-codespace에-반영하고-계정-연결)을 그대로 실행할 수 있습니다. 첫 프롬프트에 Ports 주소 대신 실제 Studio HTTPS 주소를 입력합니다. Windows PowerShell에서는 프로젝트 루트의 `.env`에서 아래 값을 바꿉니다.

```dotenv
COOKIE_SECURE=true
INSTAGRAM_UNIFIED_APP_ID=YOUR_META_APP_ID
INSTAGRAM_UNIFIED_CONFIG_ID=YOUR_META_CONFIGURATION_ID
INSTAGRAM_UNIFIED_APP_SECRET=YOUR_META_APP_SECRET
INSTAGRAM_REDIRECT_URI=https://YOUR_HTTPS_HOST/api/oauth/instagram/callback
```

설정 파일을 저장한 뒤 다음 블록으로 적용하고 [웹에서 계정 연결](#웹에서-yagi_bbi-연결-및-확인)을 진행합니다.

```text
docker compose config -q
docker compose up --build -d
docker compose ps
```

### 기존 Instagram Login 앱 설정

새 Meta 앱은 [Unified Login 설정](#4-unified-login과-테스트-계정-설정)을 사용합니다. 아래는 대시보드에 **API setup with Instagram login** 메뉴가 남아 있는 기존 앱용 절차입니다.

1. Instagram에서 `@yagi_bbi`가 **공개 프로페셔널 계정**인지 확인합니다. 크리에이터 또는 비즈니스 유형을 사용할 수 있습니다.
2. [Meta 개발자 사이트](https://developers.facebook.com/) 오른쪽 위 **Login**에서 Facebook 계정으로 로그인합니다. **내 앱(My Apps)**에서 기존 앱을 엽니다.
3. 앱에서 **Instagram** 제품을 추가하고 **API setup with Instagram login**을 엽니다. **Generate access tokens** 영역의 계정 추가 기능으로 `@yagi_bbi`를 등록합니다. 초대가 표시되면 해당 계정으로 수락합니다. 앱이 사용할 토큰은 이후 Studio 로그인에서 자동으로 교환합니다.
4. **Set up Instagram business login → Business login settings → OAuth Redirect URIs**에 4단계에서 복사한 콜백 주소를 등록합니다. 이 프로젝트의 콜백 경로는 `/api/oauth/instagram/callback`이며 끝에 슬래시가 없습니다. 저장한 주소를 다시 열어 정확히 일치하는지 확인합니다.
5. 같은 **Instagram Login 제품 화면**의 **Instagram App ID**와 **Instagram App Secret**을 확인합니다.

- [Meta Instagram 앱 설정 공식 문서](https://developers.facebook.com/documentation/instagram-platform/create-an-instagram-app)
- [Meta Instagram Business Login 공식 문서](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login)

### 기존 Instagram Login 자격 증명 반영

프로젝트 루트의 `.env`에서 아래 네 항목을 실제 값으로 바꿉니다. DB 비밀번호와 토큰 암호화 키는 처음에 설정한 값을 유지합니다.

```dotenv
COOKIE_SECURE=true
INSTAGRAM_APP_ID=YOUR_INSTAGRAM_APP_ID
INSTAGRAM_APP_SECRET=YOUR_INSTAGRAM_APP_SECRET
INSTAGRAM_REDIRECT_URI=https://YOUR_HTTPS_HOST/api/oauth/instagram/callback
```

앱 비밀키는 서버의 `.env`에만 입력합니다. 기존 Instagram Login을 사용하려면 `INSTAGRAM_UNIFIED_APP_ID`, `INSTAGRAM_UNIFIED_APP_SECRET`, `INSTAGRAM_UNIFIED_CONFIG_ID`는 비워 둡니다. 다음 블록으로 백엔드와 웹 프록시 컨테이너를 다시 만듭니다.

```text
docker compose config -q
docker compose up -d --force-recreate backend frontend
docker compose ps
```

### 웹에서 @yagi_bbi 연결 및 확인

1. **Meta에 등록한 것과 같은 HTTPS 도메인**의 Studio를 엽니다. 예를 들어 콜백이 `https://내-주소/api/oauth/instagram/callback`이면 로그인 화면도 `https://내-주소/`에서 열어야 합니다.
2. **Instagram 연결 설정 → 설정 다시 확인**을 누릅니다. **서버 설정 확인됨** 상태는 Studio 서버의 설정과 현재 접속 주소가 맞다는 뜻입니다. Meta에 실제로 등록된 주소와 권한은 다음 단계에서 확인됩니다.
3. **Instagram으로 로그인**을 누릅니다. Unified Login은 Meta 화면에서 포트폴리오와 `@yagi_bbi` 한 계정을 선택해 접근을 승인합니다. 기존 Instagram Login은 `@yagi_bbi`로 Instagram에 로그인해 승인합니다.
4. Studio 대시보드에 돌아오면 `@yagi_bbi` 프로필과 팔로워 수가 표시되는지 확인합니다. 게시물·릴스 목록에서 콘텐츠 하나를 열어 인사이트를 확인합니다. 추가 계정 연결과 재연결은 **계정 설정**에서 진행합니다.

### 8. 종료, 다시 실행, 업데이트

테스트를 마치면 터널 터미널에서 **Ctrl+C**를 누르고 프로젝트 루트에서 아래 명령을 실행합니다. DB와 저장된 계정 정보는 PostgreSQL 볼륨에 유지됩니다. 서버를 다시 실행하면 Studio에 다시 로그인합니다.

```text
docker compose down
```

다시 시작할 때는 아래 블록을 실행합니다. 새 터널 주소는 기존 설정과 Meta 양쪽에 갱신합니다.

```bash
docker compose up -d
```

최신 브랜치 코드를 적용할 때는 아래 블록을 실행합니다.

```text
git switch integration/sns-naver
git pull --ff-only origin integration/sns-naver
docker compose up --build -d
```

### 문제가 생겼을 때

| 증상 | 확인할 것 |
| --- | --- |
| Docker 데몬에 연결할 수 없음 | Docker Desktop을 열고 기동이 끝난 뒤 위의 Docker 엔진 확인 단계를 다시 실행합니다. |
| `DATABASE_PASSWORD` 또는 `TOKEN_ENCRYPTION_KEY` 설정 오류 | 프로젝트 루트에 `.env`가 있는지 확인합니다. 암호화 키는 한 줄의 32바이트 Base64 값이어야 합니다. |
| 8080 포트가 이미 사용 중 | `.env`의 `STUDIO_PORT`를 다른 값으로 바꾸고 위의 다시 시작 블록을 실행합니다. 브라우저 주소와 터널 명령에도 같은 포트를 씁니다. |
| 사이트 또는 `/api/health`가 안 열림 | [상태와 로그 확인 블록](#6-예약-테스트-문제-확인-종료)을 실행합니다. 첫 실행 직후에는 백엔드 초기화가 끝난 뒤 다시 시도합니다. |
| HTTPS 사이트가 안 열림 | 로컬 사이트가 먼저 열리는지 확인한 뒤 터널 프로세스와 현재 터널 URL을 확인합니다. |
| Meta 앱 대시보드에서 페이지를 찾을 수 없다고 표시 | 화면 오른쪽 위에 **Login**이 보이면 Meta 개발자 사이트에서 먼저 로그인하세요. 처음 이용하는 계정이라면 개발자 등록을 마친 뒤 **My Apps**로 들어갑니다. |
| 서버 설정이 준비되지 않았다고 표시 | 사용 중인 로그인 방식의 App ID, App Secret, HTTPS 콜백을 확인합니다. Unified Login은 Configuration ID도 필요합니다. 설정을 입력한 뒤 해당 실행 블록을 다시 실행합니다. |
| 콜백 주소 불일치 또는 인증 요청 만료 | Meta에 등록한 콜백과 `.env`의 값이 같은지 확인합니다. 같은 HTTPS 도메인과 같은 브라우저에서 로그인 버튼을 다시 누릅니다. |
| Meta가 권한 또는 계정 접근을 거부 | `@yagi_bbi`의 공개 프로페셔널 상태, 앱 테스트 계정 등록 및 초대 수락, 필요한 권한의 접근 수준을 확인합니다. |
| Meta 승인 후 Studio 첫 화면과 `Instagram이 요청을 처리하지 못했습니다` 문구가 표시 | 아래 블록으로 Unified Login 요청 단계와 Meta 오류 번호를 확인합니다. `operation=oauth/access_token`이면 이어지는 앱 자격 증명 확인 블록을 실행합니다. |
| 게시물 일부에만 인사이트가 없음 | Meta가 해당 콘텐츠 유형과 시점에 제공하는 데이터인지 확인합니다. 지표마다 조회 가능 여부가 다릅니다. |

```bash
docker compose logs --since=10m backend | grep -F 'Instagram Unified Login:'
```

#### Meta 앱 자격 증명 확인

아래 블록은 실행 중인 백엔드가 받은 Meta 앱 ID와 앱 시크릿이 짝을 이루는지 확인합니다. 서버 설정을 변경하지 않으며 시크릿과 발급된 앱 토큰을 출력하지 않습니다. [Meta 앱 토큰 문서](https://developers.facebook.com/documentation/facebook-login/guides/access-tokens#apptokens)

```bash
python3 - <<'PY'
import json
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

config = subprocess.run(
    ["docker", "compose", "exec", "-T", "backend", "sh", "-c",
     'printf "%s\\n" "$INSTAGRAM_UNIFIED_APP_ID" "$INSTAGRAM_UNIFIED_APP_SECRET"'],
    capture_output=True, text=True,
)
values = config.stdout.splitlines()
if config.returncode or len(values) != 2 or not all(values):
    raise SystemExit("실행 중인 백엔드에서 Meta 앱 정보를 읽을 수 없습니다.")
app_id, app_secret = values
query = urlencode({"client_id": app_id, "client_secret": app_secret, "grant_type": "client_credentials"})
try:
    with urlopen("https://graph.facebook.com/oauth/access_token?" + query, timeout=12) as response:
        result = json.load(response)
except HTTPError as error:
    try:
        result = json.load(error)
    except ValueError:
        result = {}
    detail = result.get("error") if isinstance(result, dict) else None
    detail = detail if isinstance(detail, dict) else {}
    code = detail.get("code")
    code = code if isinstance(code, int) else "확인 불가"
    if "client secret" in str(detail.get("message", "")).lower():
        print("Meta가 앱 시크릿을 거부했습니다. 앱 설정 → 기본의 값으로 다시 설정하세요.")
    raise SystemExit(f"Meta 앱 확인 실패 (HTTP {error.code}, Meta 코드 {code})") from None
except (URLError, TimeoutError, ValueError):
    raise SystemExit("Meta에서 앱 자격 증명 확인 응답을 받지 못했습니다.") from None

if isinstance(result, dict) and result.get("access_token"):
    print("Meta 앱 ID 및 앱 시크릿 확인 완료")
else:
    raise SystemExit("Meta가 앱 토큰을 반환하지 않았습니다.")
PY
```

문제가 지속되면 위 로그의 실패 단계, 오류 번호, `trace` 값 또는 앱 확인 결과를 공유하세요.

### Meta 권한과 공개 운영

| 기능 | Unified Login | 기존 Instagram Login |
| --- | --- | --- |
| 연결과 프로필・미디어 조회 | `instagram_basic` | `instagram_business_basic` |
| 피드·릴스 인사이트 | `instagram_manage_insights` | `instagram_business_manage_insights` |
| 실제 발행 | `instagram_content_publish` | `instagram_business_content_publishing` |

앱에 등록한 소유·관리 테스트 계정은 Meta의 Standard Access 범위에서 테스트합니다. 다른 크리에이터의 계정에 제공할 때는 필요한 권한의 Advanced Access와 App Review가 필요합니다. 외부 검수용으로 접속 가능한 환경, 권한별 사용 안내와 데모 영상, 사업자 인증, 개인정보 처리방침, Meta가 요구하는 연결 해제·데이터 삭제 절차를 준비합니다. Phase 1에서 구현된 콜백은 OAuth 로그인 콜백입니다. 외부 공개 전 Meta 연결 해제 알림과 데이터 삭제 요청 처리를 별도로 구현하고 검수해야 합니다.

Unified Login의 기본 Graph API 버전은 `INSTAGRAM_UNIFIED_GRAPH_VERSION=v27.0`이고 기존 Instagram Login은 `INSTAGRAM_GRAPH_VERSION=v25.0`입니다. 지원 버전과 지표 변경은 업그레이드 전에 공식 문서에서 확인합니다.

- [Meta Instagram Login API 시작](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/get-started)
- [Meta 미디어 인사이트](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights)
- [Meta Graph API 버전](https://developers.facebook.com/docs/graph-api/changelog/versions/)

### 개발 및 테스트

```bash
(cd backend && mvn test)
(cd frontend && npm ci && npm test && npm run build)
docker compose config -q
```

백엔드 테스트는 로컬 HTTP 대역과 Spring MockMvc를 이용해 Meta 응답 처리, state 재사용 방지, 세션 접근 제어, 토큰 암호화, 결측 지표를 검증합니다. 테스트용 PostgreSQL과 토큰 암호화 키를 설정한 뒤 아래 블록을 실행하면 Flyway 스키마, 계정 간 격리, 연결 해제, 만료·재연결 및 토큰 갱신도 테스트합니다. 실제 Meta 앱 설정을 마친 후 위 계정 연결 절차로 별도의 실계정 검증을 진행하세요.

```bash
(cd backend && STUDIO_DB_TEST=true mvn test)
```

Docker 없이 개발하는 경우 PostgreSQL을 별도로 띄운 후 환경에 `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD`, `TOKEN_ENCRYPTION_KEY`를 설정합니다. 프로젝트 루트에서 첫 번째 블록을 실행하고, 별도의 터미널에서 두 번째 블록을 실행합니다.

```bash
(cd backend && mvn spring-boot:run)
```

```bash
(cd frontend && npm run dev)
```

Vite가 API를 8080 포트의 백엔드로 전달합니다. OAuth를 개발 서버로 시험하는 경우 HTTPS 터널을 Vite 포트에 연결해 콜백과 화면을 같은 호스트로 제공하세요.

## GitHub Codespaces에서 실행하기

처음에는 **Studio 화면 열기 → Meta 앱 연결 → 게시물과 인사이트 읽기** 순서로 진행합니다. 실제 예약 발행은 마지막에 따로 켭니다. 각 Bash 블록은 **Codespaces 터미널**에 통째로 붙여넣을 수 있습니다.

### 1. Codespace를 열고 앱 실행

1. [GitHub 저장소](https://github.com/BBIYACK-0834/Instagram-AI-Studio/tree/integration/sns-naver)에서 **Code → Codespaces → Create codespace on integration/sns-naver**를 누릅니다. 기존 Codespace가 있으면 그곳을 다시 엽니다.
2. VS Code의 **Terminal → New Terminal**을 열고 아래 블록 전체를 한 번 붙여넣습니다. 이 블록은 브랜치를 업데이트하고, `.env`가 없을 때만 테스트용 키를 만들고, Docker Compose를 실행합니다. 기존 비밀번호와 암호화 키는 그대로 사용합니다. [GitHub Codespaces 개발 컨테이너 안내](https://docs.github.com/en/codespaces/setting-up-your-project-for-codespaces/adding-a-dev-container-configuration/introduction-to-dev-containers)

```bash
(
  set -e
  cd "$(git rev-parse --show-toplevel)"
  git fetch origin
  git switch integration/sns-naver
  git pull --ff-only origin integration/sns-naver

  docker info --format '{{.OSType}}'
  docker compose version

  if [ ! -f .env ]; then
    umask 077
    studio_db_password="$(openssl rand -hex 24)"
    studio_token_key="$(openssl rand -base64 32)"
    studio_worker_key="$(openssl rand -hex 24)"
    sed -e "s|^DATABASE_PASSWORD=$|DATABASE_PASSWORD=$studio_db_password|" \
        -e "s|^TOKEN_ENCRYPTION_KEY=$|TOKEN_ENCRYPTION_KEY=$studio_token_key|" \
        -e "s|^STUDIO_WORKER_KEY=$|STUDIO_WORKER_KEY=$studio_worker_key|" \
        -e 's|^COOKIE_SECURE=false$|COOKIE_SECURE=true|' \
        .env.example > .env
  fi

  docker compose config -q
  docker compose up --build -d
  docker compose ps
  curl --retry 15 --retry-delay 2 --retry-connrefused -fsS http://127.0.0.1:8080/api/health
  printf '\n'
)
```

끝에 `{"status":"up"}`이 출력되면 서버가 준비된 상태입니다. `STUDIO_PORT`를 바꾼 환경이라면 아래 단계에서도 그 포트를 사용합니다.

### 2. Studio HTTPS 주소와 콜백 주소 복사

1. VS Code 아래쪽 **Ports** 탭을 엽니다. **8080** 행이 없으면 **Add Port**에서 8080을 추가합니다.
2. **Forwarded Address**의 HTTPS 링크를 브라우저에서 엽니다. Codespaces가 브라우저에 HTTPS를 제공하고 컨테이너 안의 Studio 웹 프록시는 HTTP로 응답하므로 **Ports**의 대상 프로토콜은 **HTTP**로 둡니다.
3. 포트 공개 범위는 본인 브라우저 테스트용 **Private**로 두고, GitHub 로그인을 요구하면 같은 브라우저에서 로그인합니다. Studio 첫 화면의 **Instagram 연결 설정**을 엽니다.
4. 화면에서 **OAuth 콜백 주소**를 복사합니다. 콜백에 예전 주소가 표시되면 Ports의 실제 HTTPS 주소 끝에 `/api/oauth/instagram/callback`을 붙입니다. 예를 들어 Studio 주소가 `https://my-codespace-8080.app.github.dev`면 콜백은 `https://my-codespace-8080.app.github.dev/api/oauth/instagram/callback`입니다. 나중에 Meta와 Studio에 같은 주소를 등록합니다. [GitHub 포트 전달 안내](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace)

### 3. Meta 개발자 앱 만들기

이미 **SNS 스튜디오** 대시보드에 **Instagram에서 메시지 및 콘텐츠 관리**가 보이면 4단계로 갑니다. 방금 만든 앱을 그대로 사용할 수 있습니다.

1. [Meta 개발자 사이트](https://developers.facebook.com/) 오른쪽 위 **Login**을 눌러 앱을 관리할 Facebook 계정으로 로그인합니다. 대시보드 직접 링크에서 페이지를 찾을 수 없다는 화면이 보이면 이 경로로 먼저 로그인합니다.
2. 처음이면 [Meta 개발자 등록](https://developers.facebook.com/documentation/development/register)을 완료합니다. **내 앱(My Apps) → 앱 만들기(Create App)** 또는 등록 직후 보이는 **Create First App**을 선택합니다.
3. 앱 이름은 예를 들어 **SNS 스튜디오**로 정하고, 이용 사례에서 **Instagram에서 메시지 및 콘텐츠 관리(Manage messaging & content on Instagram)**를 선택합니다.
4. Meta가 **비즈니스 포트폴리오**를 물으면 본인이 관리하는 포트폴리오를 선택합니다. 이 화면을 건너뛰었다면 다음 단계에서 연결할 수 있습니다. [Meta Unified Login 설정 안내](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started)

### 4. Unified Login과 테스트 계정 설정

1. Meta 앱의 **대시보드 → 앱 맞춤 설정 및 요건**에서 첫 번째에 보인 **Instagram에서 메시지 및 콘텐츠 관리 맞춤 설정 이용 사례** 오른쪽 화살표를 누릅니다. 왼쪽에서는 **이용 사례 → Instagram에서 메시지 및 콘텐츠 관리 → 맞춤 설정**으로도 갈 수 있습니다.
2. 왼쪽 **API setup with Unified login**을 엽니다. 오른쪽에 포트폴리오 선택 경고가 있으면 **+ 비즈니스 포트폴리오**를 눌러 본인이 관리하는 포트폴리오를 선택하거나 새로 만듭니다. 포트폴리오에서 `@yagi_bbi`를 보려면 그 계정을 관리할 수 있어야 합니다. Unified Login은 Facebook 페이지 연결을 요구하지 않습니다.
3. **Configure your app → Create new configuration**에서 Instagram용 로그인 구성을 만듭니다. **Edit permissions**에서 프로필·게시물 조회용 `instagram_basic`과 성과 조회용 `instagram_manage_insights`를 확인합니다. 실제 발행까지 할 경우 `instagram_content_publish`도 포함합니다. Meta가 필수로 표시하는 권한은 유지하고, 광고 계정·권한은 작업에 필요하지 않으면 제외합니다. **Use this configuration**을 선택합니다.
4. **Redirect URL**에 2단계에서 복사한 전체 콜백 주소를 붙여넣고 저장합니다. 구성 카드의 **Configuration ID(구성 ID)**를 적어 둡니다. 이 값은 **비즈니스용 Facebook 로그인 → 구성(Configurations)**에서도 확인할 수 있습니다.
5. **Generate access tokens → Add account**에서 공개 프로페셔널 계정 `@yagi_bbi`를 **Instagram Tester**로 추가합니다. 초대가 뜨면 Instagram 웹에서 **설정 → 웹사이트 권한 → 앱 및 웹사이트 → 테스터 초대**로 들어가 수락합니다. Studio 연결 단계에서 서버가 토큰을 받습니다.
6. Meta 앱의 **앱 설정 → 기본(Basic)**에서 **Meta App ID**와 **App Secret**을 확인합니다. 앞에서 기록한 **구성 ID**까지 총 세 값이 필요합니다. 처음에는 본인 테스트 계정으로 검증하고, 다른 운영자에게 제공할 때 Meta 검수를 진행합니다. [Meta Unified Login 시작 가이드](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/get-started) · [Meta 권한 안내](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/permissions)

Meta 앱에서 **API setup with Instagram login**이 실제로 보이는 기존 앱은 [기존 Instagram Login 앱 설정](#기존-instagram-login-앱-설정)을 참고하세요.

### 5. Meta 설정을 Codespace에 반영하고 계정 연결

아래 블록을 한 번에 붙여넣고 프롬프트에 값을 입력합니다. 첫 값은 Ports에서 복사한 **Studio 주소**이고, 나머지는 **Meta App ID**, **구성 ID**, **App Secret**입니다. 비밀키는 입력할 때 화면에 표시되지 않습니다. 명령은 HTTPS 콜백을 만들어 서버의 `.env`에 저장하고 Studio를 다시 시작합니다.

```bash
(
  set -e
  cd "$(git rev-parse --show-toplevel)"
  read -r -p 'Studio HTTPS 주소: ' studio_origin
  read -r -p 'Meta App ID: ' studio_meta_app_id
  read -r -p 'Configuration ID: ' studio_meta_config_id
  read -r -s -p 'Meta App Secret: ' studio_meta_secret
  printf '\n'

  STUDIO_SETUP_ORIGIN="$studio_origin" \
  STUDIO_SETUP_APP_ID="$studio_meta_app_id" \
  STUDIO_SETUP_CONFIG_ID="$studio_meta_config_id" \
  STUDIO_SETUP_SECRET="$studio_meta_secret" \
  python3 - <<'PY'
import os
from pathlib import Path
from urllib.parse import urlsplit

origin = os.environ["STUDIO_SETUP_ORIGIN"].strip().rstrip("/")
url = urlsplit(origin)
if (url.scheme != "https" or not url.hostname or url.username or url.password
        or url.path or url.query or url.fragment or not url.netloc.isascii()
        or any(character.isspace() for character in origin)):
    raise SystemExit("Ports의 HTTPS 주소만 입력해 주세요.")

app_id = os.environ["STUDIO_SETUP_APP_ID"].strip()
config_id = os.environ["STUDIO_SETUP_CONFIG_ID"].strip()
secret = os.environ["STUDIO_SETUP_SECRET"].strip()
if not all(value.isascii() and value.isdigit() for value in (app_id, config_id)):
    raise SystemExit("Meta 앱 ID와 구성 ID를 숫자로 입력해 주세요.")
if not secret or not secret.isascii() or not secret.isalnum():
    raise SystemExit("Meta 앱 비밀키를 공백 없이 입력해 주세요.")

settings = {
    "COOKIE_SECURE": "true",
    "INSTAGRAM_REDIRECT_URI": origin + "/api/oauth/instagram/callback",
    "INSTAGRAM_UNIFIED_APP_ID": app_id,
    "INSTAGRAM_UNIFIED_APP_SECRET": secret,
    "INSTAGRAM_UNIFIED_CONFIG_ID": config_id,
}
path = Path(".env")
if not path.is_file():
    raise SystemExit("먼저 Studio 실행 가이드의 .env 생성 단계를 완료해 주세요.")
lines = path.read_text().splitlines()
lines = [line for line in lines if line.partition("=")[0].strip() not in settings]
lines.extend(f"{key}={value}" for key, value in settings.items())
path.write_text("\n".join(lines) + "\n")
print("Meta에 등록할 OAuth 콜백:", settings["INSTAGRAM_REDIRECT_URI"])
PY
  unset studio_meta_secret
  docker compose config -q
  docker compose up --build -d
  docker compose ps
)
```

1. 출력된 콜백 주소가 Meta의 **Redirect URL**과 일치하는지 확인합니다.
2. 같은 Codespaces HTTPS 주소에서 Studio를 열고 **Instagram 연결 설정 → 설정 다시 확인 → Instagram으로 로그인** 순서로 진행합니다.
3. Meta 로그인 화면에서 포트폴리오를 고르고 **`@yagi_bbi` 한 계정**을 선택해 공유를 승인합니다. Studio가 열리면 **인스타그램 → 게시물·성과**에서 목록과 인사이트를 확인합니다.
4. 계정이 Meta 화면에 안 나오면 프로페셔널 계정 유형, 포트폴리오에 대한 접근 권한, 테스터 초대 수락 상태를 확인합니다. 새 Codespace나 다른 포트를 사용할 때는 Meta의 콜백을 갱신하고 이 블록을 다시 실행합니다. [Meta 비즈니스 온보딩 안내](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/business-onboarding)

### 6. 예약 테스트, 문제 확인, 종료

- **게시 없이 먼저 시험하려면** `STUDIO_PUBLISH_ENABLED=false` 상태에서 **인스타그램 → AI 스튜디오 → 초안함**에 이미지 여러 장과 캡션을 첨부하고 저장된 순서를 확인합니다.
- **실제 예약 게시 테스트**는 아래 [자동 발행 설정 후 예약하기](#자동-발행-설정-후-예약하기)에서 Meta 발행 권한과 Studio의 공개 HTTPS 주소를 설정한 뒤 진행합니다. Meta가 가져갈 이미지 링크는 GitHub 로그인 없이 열려야 합니다. 설정 후 가까운 미래 시각으로 게시물 한 건을 승인하고 실행 기록과 Instagram에서 결과를 확인하세요.
- **화면이 열리지 않으면** 아래 상태와 로그를 확인합니다. 내부 헬스 응답이 정상이면 **Ports**에서 웹 포트와 전달 주소를 확인하세요. [GitHub 포트 전달 문제 해결](https://docs.github.com/en/codespaces/troubleshooting/troubleshooting-port-forwarding-for-github-codespaces)

```bash
docker compose ps
curl -fsS http://127.0.0.1:8080/api/health
docker compose logs --tail=100 db backend frontend
```

테스트를 마치면 아래 명령을 실행하고 GitHub의 **Codespaces → Stop codespace**를 선택합니다.

```bash
docker compose stop
```

같은 Codespace에서 다시 시작하는 기본 명령입니다.

```bash
docker compose up -d
```

Codespace가 멈춘 동안에는 Studio가 예약 작업을 실행할 수 없습니다. GitHub 기본 유휴 제한은 30분이고, 한 번의 실행은 최대 12시간입니다. 매일 무인 발행을 운영할 때는 아래 [GCP 단일 서버 실행](#gcp-단일-서버-실행)처럼 항상 실행되는 환경을 사용합니다. [GitHub Codespaces 실행 및 종료 안내](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle)

## Phase 1 기능

| 기능 | 구현 범위 |
| --- | --- |
| Instagram 로그인 | Unified Login과 기존 Instagram Login OAuth, 서버 측 토큰 교환, 일회용 세션 기반 state, 로그인 후 세션 ID 교체 |
| 계정 관리 | 대표 계정으로 Studio 로그인, 추가 계정 연결 및 선택, 연결 상태·만료 표시, 재연결, Studio 연결 해제 |
| 토큰 | AES-256-GCM 암호화 저장. 기존 Instagram Login 토큰은 1시간마다 만료 7일 이내 갱신 시도. Unified Login은 Meta가 반환한 만료 정보를 사용하며, 만료되면 재연결 안내 |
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

1. [Studio 실행 블록](#3-studio-로컬-실행)으로 앱을 다시 시작합니다. Instagram 계정을 연결하면 네이버 블로그 탭을 열 수 있습니다.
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

이 테스트는 로컬의 테스트 편집기에서 제목·본문 입력, 날짜·시각 선택, 예약 결과 확인, 다른 블로그와 날짜 선택 실패 시 중단을 검증합니다. 실제 계정과 스마트에디터의 화면 구성은 별도로 확인해야 합니다. PostgreSQL 연동 테스트는 프로젝트 루트에서 아래 블록으로 실행합니다.

```bash
(cd backend && STUDIO_DB_TEST=true mvn -Dtest=NaverBlogPostgresTest test)
```

## ChatGPT Work에서 게시물과 성과 보기

이 조회 기능은 Studio의 기존 Meta 연결을 사용합니다. 게시물과 릴스의 게시일·원본 링크·이미지 미리보기 링크와 Meta가 반환한 캡션을 확인할 수 있습니다. 선택한 게시물의 현재 인사이트와 Studio에 저장된 성과 기록을 함께 가져옵니다. Meta가 콘텐츠 유형 필드를 제공하지 않으면 Instagram 원본 링크로 피드와 릴스를 구분합니다. [Meta 미디어 필드 안내](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media)

### 맞춤 MCP를 연결할 수 있는 경우

1. 이 버전으로 배포하고 Studio에서 `@yagi_bbi`를 연결합니다. 아래 Work 연결 절차와 같은 `STUDIO_WORKER_KEY`가 백엔드와 Python 워커에 필요합니다. Compose로 운영 중이면 [Studio 실행 블록](#3-studio-로컬-실행)을 다시 실행합니다. 백엔드가 DB 마이그레이션을 적용합니다.
2. Work의 플러그인으로 기존 Studio HTTPS 주소의 `/mcp`를 연결합니다. 이미 연결했다면 도구 목록을 새로고침하고 `list_studio_instagram_media`와 `get_studio_instagram_insights`가 나타나는지 확인합니다.
3. Studio에서 대상 계정을 선택하고 **AI 스튜디오 → 성과·피드백 → Work 조회 코드 발급**을 누릅니다. 코드는 계정 하나에만 적용되고 30분 동안 유효합니다. 다시 발급하거나 **조회 코드 해제**를 누르면 기존 코드가 무효가 됩니다. 코드는 본인의 Work 채팅에서 사용합니다.
4. 플러그인을 선택한 뒤 “이 조회 코드로 @yagi_bbi의 최근 릴스 5개 미리보기 링크를 보여줘”처럼 요청합니다. 다음에는 “두 번째 릴스의 현재 조회수·도달·저장·공유와 24시간 성과를 보여줘”처럼 이어서 물을 수 있습니다.

직접 연결은 Work에서 맞춤 MCP의 읽기 도구를 사용할 수 있는 계정과 권한이 필요합니다. OpenAI 공식 안내에는 Business·Enterprise/Edu의 맞춤 MCP 연결과 Pro의 읽기 연결이 명시되어 있습니다. Plus에서는 아래 파일 경로를 이용하세요. [OpenAI의 맞춤 MCP 지원 범위](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)

### Plus에서 성과 파일로 분석하기

Studio의 **내 콘텐츠**에서 게시물 또는 릴스를 열고 **Work용 성과 파일 내려받기**를 누릅니다. JSON 파일을 Work 채팅에 첨부하고 “현재 조회수·도달·저장·공유와 수집된 시간대별 성과를 요약해 줘”처럼 요청합니다. 게시물끼리 비교하려면 각 파일을 함께 첨부합니다. 파일에는 내려받은 시점의 응답과 실제 저장된 기록이 들어 있습니다. 최신 수치가 필요하면 게시물을 다시 열어 새 파일을 받습니다.

**시간대별 기록**은 Studio에서 발행하고 수집에 성공한 시점에만 존재합니다. 1시간·24시간·72시간·7일 중 기록이 없는 구간은 비워 둡니다. 현재 수치와 과거 기록을 비교할 때 각 기록의 실제 수집 시각을 확인하세요. 두 경로 모두 게시 승인 권한이나 OpenAI API 키 없이 조회할 수 있습니다.

## ChatGPT Work에서 이미지 초안 보내기

ChatGPT Work에서 삐야기 이미지를 만들고 캡션을 확정합니다. 기존 Instagram AI Studio의 **AI 스튜디오 → 초안함**에서 받아 미리보고, 운영자가 최종 승인한 시각에 Studio가 발행합니다. 이 경로에는 별도 OpenAI API 키가 필요 없습니다. Studio는 AI 생성, 검수 및 피드백을 위해 GPT를 호출하지 않습니다. 기존 분석 화면에는 Meta에서 수집한 지표와 Studio가 계산한 점수가 표시됩니다.

### Plus에서 비공개 Work 플러그인 사용하기

삐야기 Studio 연결 앱에서는 Studio 계정을 처음 한 번 허용합니다. 연결이 유지되는 동안 채팅에서 전송 코드를 입력할 필요가 없습니다.

1. 기존 Codespaces의 Studio 저장소에서 아래 명령을 실행합니다. 포트 8080의 HTTPS 주소는 연결 Site의 `STUDIO_ORIGIN`과 같아야 하고 Work 및 Meta가 해당 주소에 접속할 수 있어야 합니다.

    ```bash
    git pull --ff-only origin integration/sns-naver
    docker compose -f compose.yaml -f compose.work-site.yaml up -d --build
    ```

2. Studio에 로그인한 브라우저에서 [삐야기 Studio 연결](https://bbiyagi-studio-work.goodstudy0905.chatgpt.site/connect)을 열고 `@yagi_bbi`를 선택해 **연결 허용**을 누릅니다. 같은 화면에서 연결 해제도 할 수 있습니다. Work에 앱이 표시되지 않으면 **Plugins → Personal → Created by you**에서 **삐야기 Studio 연결**을 설치 또는 연결합니다.
3. Work에서 “이 이미지들을 첨부 순서대로 삐야기 Studio에 초안으로 저장해 줘”라고 요청합니다. 이미지가 자동으로 첨부되지 않으면 파일을 직접 선택합니다. 새 대화에서 다른 앱이 선택되면 `@삐야기 Studio 연결`을 선택할 수 있습니다.
4. 즉시 게시 또는 한국 시간으로 예약을 요청한 다음 Work가 제공한 링크에서 계정·이미지·캡션·시간을 확인하고 최종 승인합니다. 이 앱의 최종 확인 화면은 Studio 브라우저 탭에서 열립니다. “이 초안 게시됐는지 확인하고 이미지 다운로드 링크 줘”라고 요청하면 한국 시간 기준 예약·요청 시각과 실제 게시 결과, 장별 다운로드 링크를 확인합니다.
5. 예약과 발행을 처리할 때 Studio 백엔드가 실행 중이어야 합니다. 일반 서버라면 Site의 `STUDIO_ORIGIN`을 새 HTTPS 주소로 바꾸고 다시 배포합니다. 이미지 초안은 기존 PostgreSQL에 저장하므로 별도 버킷이 필요 없습니다.

### 기존 맞춤 MCP 설정 및 첫 테스트

1. [Codespaces](#github-codespaces에서-실행하기)나 [로컬 PC](#사이트-실행-가이드)에서 Studio를 실행하고 `@yagi_bbi`를 연결합니다. Codespaces의 첫 실행 블록은 `.env`를 처음 만들 때 `STUDIO_WORKER_KEY`도 생성합니다. 해당 값이 비어 있으면 [환경변수 생성 블록](#2-로컬-환경변수-만들기)의 24바이트 난수 예시로 채웁니다. 같은 값이 Compose의 백엔드와 워커에 전달됩니다. 키는 서버에서 관리합니다.
2. 첫 초안 테스트에서는 `STUDIO_PUBLISH_ENABLED=false`로 두고 [Studio 실행 블록](#3-studio-로컬-실행)을 실행합니다. 초안 저장과 로그인 상태의 미리보기는 로컬 주소에서도 쓸 수 있습니다.
3. 맞춤 MCP 쓰기를 사용할 수 있는 ChatGPT 워크스페이스에서는 **Plugins → Add custom MCP server**에서 기존 Studio의 공개 HTTPS 주소 뒤에 `/mcp`를 붙여 연결합니다. 이 서버의 도구 검색은 인증 없이 열려 있으며, 실제 저장에는 Studio가 발급하는 일회용 코드가 필요합니다. Studio 호스팅 주소를 공개 HTTPS로 운영하거나 해당 워크스페이스에서 지원되는 Secure MCP Tunnel을 사용합니다. OpenAI 공식 안내 기준 맞춤 MCP 서버의 쓰기 기능은 Business 및 Enterprise/Edu에서 제공됩니다. Plus에서는 위 비공개 Work 플러그인 또는 아래 직접 파일 선택 경로를 사용하세요. [맞춤 MCP 서버 연결 안내](https://help.openai.com/ko-kr/articles/12584461) · [MCP 연결 테스트 안내](https://developers.openai.com/plugins/deploy/connect-chatgpt)
4. Studio에서 계정 선택이 `@yagi_bbi`인지 확인하고 **Work 전송 코드 발급**을 누릅니다. 코드는 10분 동안 유효하며 초안 한 건에만 쓸 수 있습니다. 새 코드를 만들면 이전 코드는 무효가 됩니다.
5. Work에서 해당 플러그인을 선택하고, 생성 파일이 자동으로 연결되지 않으면 **이미지를 게시 순서에 맞춰 파일로 직접 선택하거나 첨부**합니다. “이 이미지들을 첨부 순서대로 캐러셀 초안으로 저장해 줘”처럼 전체 이미지와 최종 캡션을 함께 보내도록 요청하고 Studio의 일회용 코드를 사용합니다. `save_studio_image_draft` 결과에 초안 ID가 돌아옵니다. 파일을 찾을 수 없으면 만료된 링크를 복사하는 대신 Work에서 완성본을 다시 선택합니다.
6. Studio의 **초안함 → 열기**에서 캡션과 이미지를 확인합니다. 처음에는 **Work 초안 · 승인 전** 상태로 저장되며 게시 일정이 없습니다. 첫 테스트는 여기까지 확인합니다.

MCP 연결 메뉴 또는 쓰기 도구를 사용할 수 없는 경우 Work에서 완성 이미지를 내려받고, Studio의 **초안함 → MCP 연결 없이 직접 파일 선택**에서 이미지와 최종 캡션을 넣어 저장하세요. 파일을 여러 장 선택하면 목록에서 앞으로·뒤로 버튼으로 순서를 조정할 수 있습니다.

지원 형식은 JPG/JPEG(JFIF 포함), PNG, WebP, AVIF, HEIC/HEIF, GIF, BMP, TIFF입니다. 파일의 실제 이미지 형식을 읽으며, 프레임이나 페이지가 하나인 정지 이미지를 사용합니다. MCP 첨부는 장당 12MiB 이하, Studio 직접 선택은 장당 20MiB 및 전체 40MiB 이하입니다. Studio는 4MiB 이하의 JPEG를 저장하고 세로·가로 비율이 발행 범위를 벗어나면 흰 여백을 추가합니다. 캡션은 최대 2,200자입니다. 한 초안에 최대 10장까지 넣을 수 있습니다. 한 장은 단일 이미지 게시물, 두 장부터는 선택한 순서의 캐러셀로 발행합니다. 캐러셀을 만들 때는 같은 비율의 이미지를 사용하면 게시 후 여백이나 잘림을 줄일 수 있습니다.

### Work 채팅에서 최종 승인하기

맞춤 MCP 쓰기와 대화 내 앱 화면을 지원하는 워크스페이스에서 기존 Studio 플러그인의 도구 목록을 새로 고칩니다. 아래 자동 발행 설정도 완료해야 실제 승인 버튼이 활성화됩니다.

1. Studio에서 대상 계정을 확인하고 **Work 게시 승인용 코드 발급**을 누릅니다. 이 코드는 10분 동안 유효하고 초안 한 건에만 적용됩니다. 새 코드를 발급하면 같은 계정의 이전 코드가 무효가 됩니다. 평소에 초안 저장까지만 맡길 때는 **Work 전송 코드 발급**을 사용합니다.
2. Work에서 이미지와 캡션을 보낸 뒤 원하는 게시 시간을 요청합니다. 예를 들어 “이 초안을 내일 저녁 8시 한국 시간에 게시할 수 있게 승인 카드를 열어줘”라고 입력합니다. 즉시 게시를 원하면 “지금 게시 승인 카드를 열어줘”라고 요청합니다.
3. 채팅의 **Instagram 게시 승인** 카드에 표시된 계정, 이미지, 캡션과 시각을 확인합니다. 직접 **최종 승인 및 예약** 또는 **최종 승인 및 바로 게시**를 누릅니다. 카드만 열면 초안은 그대로 유지됩니다. 승인 후에는 Studio 게시 대기열에 등록되며, 실제 Meta 응답은 기존 게시 일정과 실행 기록에 남습니다.

승인 카드는 발급 후 최대 5분 동안 유효합니다. 새 카드를 열면 이전 카드의 승인은 무효가 됩니다. 동일 카드는 한 번만 승인할 수 있습니다. 일반 전송 코드로 게시를 예약할 수 없으며, 카드가 지원되지 않는 호스트에서는 Studio에서 승인합니다. 실제 채팅 호스트의 도구 등록과 카드 렌더링은 연결한 워크스페이스에서 확인하세요.

#### 하루 한 건 반복 운영

ChatGPT 예약 작업은 매일 주제·대본·캡션 초안을 준비하거나 제작을 알리는 데 활용할 수 있습니다. Work에서 최종 발행에는 운영자의 확인이 필요하므로 예약 작업만으로 이미지 생성부터 실계정 발행까지 무인으로 이어지지 않습니다. 승인한 게시물은 Studio에서 날짜를 나눠 예약할 수 있고, 정해진 시점에는 Studio 서버가 처리하므로 ChatGPT 창을 열어둘 필요가 없습니다.

- [ChatGPT 예약 작업](https://help.openai.com/ko-kr/articles/10291617)
- [맞춤 MCP 연결 및 지원 요금제](https://help.openai.com/ko-kr/articles/12584461)

### 자동 발행 설정 후 예약하기

1. Unified Login 구성에 `instagram_content_publish`를 포함합니다. 기존 Instagram Login 앱에서는 `instagram_business_content_publishing`을 준비합니다. Work 초안 이미지는 Studio의 PostgreSQL에 저장합니다. `.env`의 `STUDIO_PUBLIC_ORIGIN`에는 `https://studio.example.com`처럼 경로 없는 공개 HTTPS 주소를 입력하세요. 비워 두면 `INSTAGRAM_REDIRECT_URI`의 HTTPS 주소에서 도메인을 가져옵니다.
2. `.env`에 `STUDIO_PUBLISH_ENABLED=true`를 넣고 서버에 반영합니다. Work에서 전송하거나 직접 첨부한 이미지 게시물에는 GCS가 필요 없습니다.

```bash
docker compose config -q
docker compose up --build -d
```

3. Studio에서 `@yagi_bbi`를 **다시 연결**하고 Meta에서 발행 권한을 승인합니다. Unified Login은 발행 권한을 포함한 구성 ID를 사용해 재연결합니다. 기존 Instagram Login은 Docker에 설정을 반영한 뒤 재연결하면 OAuth 요청에 발행 권한이 포함됩니다.
4. **초안함 → 열기**에서 캡션과 이미지 미리보기를 확인합니다. **지금 게시**를 누르고 확인하면 현재 시각을 기준으로 게시 대기열에 들어갑니다. 예약하려면 일시를 선택하고 **최종 승인 및 예약**을 누릅니다. 예약 시각은 브라우저의 기기 시간으로 입력하고 Studio가 절대 시각으로 저장합니다.
5. **게시 일정**과 **실행 기록**에서 예약 및 발행 상태를 확인합니다. 예약 시간이 되면 Studio가 발행 요청을 처리하고 Meta에서 미디어를 다시 조회해 성공을 기록합니다. 서버가 꺼져 있거나 Meta 처리에 시간이 걸리면 예약 시각보다 늦어질 수 있습니다. 결과가 불확실하면 자동으로 재발행하지 않고 확인 대기로 기록합니다. 예약을 멈추려면 **게시 설정 → 예약 게시 일시 중지**를 누릅니다.

게시 시 Studio가 장별로 2시간짜리 다운로드 링크를 발급해 Meta에 넘깁니다. 먼저 **초안함 → 열기 → 임시 다운로드 링크 만들기**에서 각 페이지의 링크를 발급하고 시크릿 창에서 내려받을 수 있는지 확인하세요. 이 버튼은 게시를 실행하지 않습니다.

과거 AI 워커가 자체 생성한 제작물까지 발행하는 운영 환경에서는 `compose.gcs.yaml`과 기존 GCS 설정을 함께 사용할 수 있습니다.

- [Meta 발행 API](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/)

### 테스트 실행

Python 워커 의존성을 설치한 환경에서는 지원 이미지 형식과 입력 검증을 아래 블록으로 테스트할 수 있습니다.

```bash
(cd ai && python3 -m unittest test_work_image)
```

백엔드의 `WorkDraftPostgresTest`는 테스트 PostgreSQL 환경과 `STUDIO_WORK_TEST_IMAGE`(로컬 이미지 절대 경로)가 있을 때 실행합니다. Python 워커 의존성을 설치한 뒤 프로젝트 루트에서 다음을 실행합니다.

```bash
(cd backend && STUDIO_DB_TEST=true mvn -Dtest=WorkDraftPostgresTest test)
```

테스트는 MCP 도구 검색·전송, 실제 DB 저장, 원본 캡션, 사용자 인증 기반 미리보기, 업로드 전용 코드의 게시 거부, 이전 카드·중복 승인 차단, 게시 대기열 등록을 확인합니다. 로컬 테스트에서는 ChatGPT 첨부 서버의 다운로드 응답과 Instagram 인증을 테스트 입력으로 대체하며 실제 Meta 게시 요청을 보내지 않습니다.

### 성과 수집 및 다음 콘텐츠 피드백

성과 화면에서는 Meta가 제공하는 경우 실제 팔로워 연령대 집계를 확인할 수 있습니다. 해당 집계는 기획 시 목표 타깃과 비교하는 데도 사용합니다.

자동 발행에 성공한 게시물은 게시 후 1시간·24시간·72시간·7일의 지표를 수집합니다. 서버가 중단돼 이미 더 늦은 시점에 도달했다면 놓친 구간을 실행 기록에 표시합니다. 좋아요·댓글·공유·저장·프로필 방문·게시물에 귀속 가능한 팔로우 등은 해당 형식에서 Meta가 반환하는 값만 표시합니다. 지원하지 않는 시청 유지율과 계정 전체 팔로워 변화는 게시물 성과로 추정하지 않습니다.

성과 점수는 자체 평가입니다. 같은 계정의 같은 형식·게시 경과 시간이 비슷한 자료를 지표별로 비교합니다. 공유·저장·팔로우·참여율은 도달 계정 수를 분모로 사용합니다. 비교 표본이 지표별 3개 미만이면 해당 지표의 점수를 내지 않고, 비교 가능한 지표끼리 가중치를 다시 적용합니다. Work에서 다음 콘텐츠를 만들 때 **성과·피드백**에 표시된 실제 지표와 평가를 참고할 수 있습니다.

### GCP 단일 서버 실행

Compute Engine Linux VM에 Docker Engine과 Compose v2를 설치합니다. 고정 외부 IP와 공개 DNS를 연결하고 방화벽에서 웹 포트 80/443을 허용합니다. `STUDIO_DOMAIN`에는 프로토콜·경로를 제외한 도메인만 입력합니다. `COOKIE_SECURE=true`를 설정하고 Meta와 `.env`의 콜백을 해당 도메인의 HTTPS 주소로 등록합니다. Caddy가 공개 HTTPS를 처리하고 PostgreSQL과 AI 워커는 내부 Compose 네트워크에 둡니다.

```bash
docker compose -f compose.yaml -f compose.gcp.yaml config -q
docker compose -f compose.yaml -f compose.gcp.yaml up --build -d
docker compose -f compose.yaml -f compose.gcp.yaml ps
```

운영 시 `.env`, PostgreSQL 및 제작물 볼륨의 저장·백업은 VM 운영자가 관리합니다. DB 작업 대기열과 임대 잠금을 사용해 재시작 후 대기 작업을 복구합니다. 프런트엔드와 로컬 제작물 볼륨, 웹 세션이 같은 VM에 있으므로 수평 확장에는 공유 스토리지 및 공유 세션 구성이 필요합니다. 다른 운영자의 계정을 공개 서비스로 연결하기 전에는 Meta 검수, 공개 개인정보 처리방침, 계정 해지 및 데이터 삭제 절차를 준비하세요. [Compute Engine 인스턴스 안내](https://docs.cloud.google.com/compute/docs/instances/create-start-instance)
