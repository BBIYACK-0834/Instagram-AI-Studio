import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Check, CircleAlert, Copy, ExternalLink, Instagram, RefreshCw } from 'lucide-react';
import type { Session } from './api';

const CALLBACK_PATH = '/api/oauth/instagram/callback';

export function instagramSetupState(session: Session, pageOrigin: string) {
  const publicUrl = session.instagramCallbackUrl ? new URL(session.instagramCallbackUrl) : null;
  const callbackUrl = session.instagramCallbackUrl ?? (pageOrigin.startsWith('https://')
    ? pageOrigin + CALLBACK_PATH : null);
  const otherOrigin = publicUrl && publicUrl.origin !== pageOrigin ? publicUrl.origin : null;
  return { callbackUrl, otherOrigin, ready: session.instagramConfigured && publicUrl !== null && !otherOrigin };
}

type SetupProps = {
  session: Session;
  status: string;
  busy: boolean;
  close: () => void;
  check: () => void;
  connect: () => void;
};

export function InstagramSetup({ session, status, busy, close, check, connect }: SetupProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const callbackInput = useRef<HTMLInputElement>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const { callbackUrl, otherOrigin, ready } = instagramSetupState(session, location.origin);
  useEffect(() => { heading.current?.focus(); }, []);

  async function copyCallback() {
    if (!callbackUrl) return;
    try {
      await navigator.clipboard.writeText(callbackUrl);
      setCopyStatus('콜백 주소를 복사했습니다.');
    } catch {
      callbackInput.current?.select();
      setCopyStatus('선택된 주소를 복사해 주세요.');
    }
  }

  return <main className="setup-main">
    <button className="button subtle" type="button" onClick={close}><ArrowLeft size={17} /> 이전 화면</button>
    <div className="setup-heading">
      <span className="setup-mark"><Instagram size={24} /></span>
      <h1 ref={heading} tabIndex={-1}>Instagram 연결 설정</h1>
      <p>Studio 운영자가 Meta 앱을 설정한 뒤, 연결할 Instagram 계정으로 로그인합니다.</p>
    </div>

    {status && <div className="notice setup-error" role="status"><CircleAlert size={18} />{status}</div>}

    <ol className="setup-steps">
      <li className="panel setup-step">
        <span className="step-number" aria-hidden="true">1</span>
        <div className="step-body">
          <h2>Meta 앱 생성 및 테스트 계정 추가</h2>
          <p>Meta 개발자 사이트 오른쪽 위에서 Facebook 계정으로 로그인하세요. 처음 방문했다면 개발자 등록을 마친 뒤 <strong>My Apps → Create App</strong>을 선택하세요.</p>
          <a className="button subtle setup-link" href="https://developers.facebook.com/" target="_blank" rel="noreferrer">Meta 개발자 사이트 열기 <ExternalLink size={15} /></a>
          <p>Meta 앱에서 <strong>Instagram → API setup with Instagram login</strong>을 열고 공개 프로페셔널 계정을 테스트 계정으로 추가하세요. 첫 테스트에는 <strong>@yagi_bbi</strong>를 사용합니다. 초대가 표시되면 Instagram에서 수락하세요.</p>
        </div>
      </li>
      <li className="panel setup-step">
        <span className="step-number" aria-hidden="true">2</span>
        <div className="step-body">
          <h2>콜백 주소 등록 및 서버 설정</h2>
          <p>Meta 앱의 <strong>Business login settings → OAuth Redirect URIs</strong>에 아래 주소를 등록하세요.</p>
          {callbackUrl ? <div className="callback-copy">
            <input key={callbackUrl} ref={callbackInput} readOnly aria-label="OAuth 콜백 주소" value={callbackUrl} />
            <button className="button subtle" type="button" onClick={() => void copyCallback()}><Copy size={16} /> 복사</button>
          </div> : <p className="setup-hint">HTTPS 주소로 Studio를 먼저 열어 주세요. 로컬 실행 중이면 HTTPS 테스트 터널을 사용하세요.</p>}
          <span className={copyStatus ? 'copy-status' : 'visually-hidden'} role="status">{copyStatus}</span>
          <p>Studio 운영자는 서버의 <code>.env</code>에 <code>INSTAGRAM_APP_ID</code>, <code>INSTAGRAM_APP_SECRET</code>, <code>INSTAGRAM_REDIRECT_URI</code>를 넣고, <code>COOKIE_SECURE=true</code>로 설정한 뒤 서비스를 다시 시작합니다.</p>
          <a className="setup-link" href="https://github.com/BBIYACK-0834/Instagram-AI-Studio/blob/integration/sns-naver/README.md" target="_blank" rel="noreferrer">서버 설정 방법 <ExternalLink size={14} /></a>
          <div className="setup-check">
            <p role="status" className={ready ? 'setup-ready' : undefined}>
              {ready ? <Check size={16} /> : <CircleAlert size={16} />}
              {ready ? '서버 설정 확인됨 · Meta 권한은 로그인으로 확인합니다.'
                : otherOrigin ? '현재 주소와 서버에 설정된 콜백의 주소가 다릅니다.'
                : '서버에서 연결에 필요한 설정을 기다리는 중입니다.'}
            </p>
            {otherOrigin && <a className="setup-link" href={otherOrigin + '/?setup=instagram'}>설정된 Studio 주소 열기 <ExternalLink size={14} /></a>}
            <button className="button subtle" type="button" onClick={check} disabled={busy}><RefreshCw size={16} /> 설정 다시 확인</button>
          </div>
        </div>
      </li>
      <li className="panel setup-step">
        <span className="step-number" aria-hidden="true">3</span>
        <div className="step-body">
          <h2>Instagram에서 계정 연결 승인</h2>
          <p>Instagram으로 이동해 대상 계정으로 로그인하고 프로필·미디어 및 인사이트 접근을 승인하세요. 승인하면 Studio 대시보드로 돌아옵니다.</p>
          <button className="button primary setup-link" type="button" disabled={busy || !ready} onClick={connect}><Instagram size={18} /> {session.signedIn ? 'Instagram 계정 추가' : 'Instagram으로 로그인'} <ArrowRight size={16} /></button>
        </div>
      </li>
    </ol>
  </main>;
}
