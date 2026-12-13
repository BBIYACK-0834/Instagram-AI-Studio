import { StrictMode, useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ArrowDown, ArrowRight, BarChart3, Check, CircleAlert, ExternalLink, Film, Grid2X2,
  FileText, ImageIcon, Instagram, LayoutDashboard, LogOut, Plus, RefreshCw, Settings, Sparkles, X,
} from 'lucide-react';
import { api, errorMessage, instagramLink, mediaLink, nextPage } from './api';
import type { Account, Media, Page, PerformanceReport, Profile, Session } from './api';
import { InstagramSetup, instagramSetupState } from './InstagramSetup';
import { Operations } from './Operations';
import { ContentStudio } from './ContentStudio';
import { NaverBlog } from './NaverBlog';
import './style.css';

const number = new Intl.NumberFormat('ko-KR');
const date = new Intl.DateTimeFormat('ko-KR', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul',
});
const format = (value?: number | null) => typeof value === 'number' ? number.format(value) : '—';
const metrics: Record<string, string> = {
  views: '조회수', reach: '도달 계정', likes: '좋아요', comments: '댓글', shares: '공유', saved: '저장',
  follows: '게시물에서 발생한 팔로우', profile_visits: '프로필 방문',
  ig_reels_avg_watch_time: '평균 시청 시간', retention_rate: '시청 유지율',
};

async function authorize(intent: 'login' | 'link' | 'reconnect', account?: string) {
  const params = new URLSearchParams({ intent });
  if (account) params.set('account', account);
  const { url } = await api<{ url: string }>('/oauth/instagram/start?' + params, { method: 'POST' });
  window.location.assign(url);
}

function Brand() {
  return <div className="brand"><span className="brand-icon"><Sparkles size={18} /></span><span>SNS <strong>자동화 플랫폼</strong></span></div>;
}

function Notice({ children }: { children: React.ReactNode }) {
  return <div className="notice" role="status"><CircleAlert size={18} />{children}</div>;
}

function Login({ ready, status, start, busy, openSetup }: {
  ready: boolean; status: string; start: () => void; busy: boolean; openSetup: () => void;
}) {
  return <div className="landing">
    <header className="landing-header"><Brand /><span>크리에이터 워크스페이스</span></header>
    <main className="landing-main">
      <section className="intro">
        <span className="intro-label"><span /> 인스타그램 · 네이버 블로그</span>
        <h1>콘텐츠 운영을<br /><em>한곳에서.</em></h1>
        <p>Instagram의 발행과 성과를 관리하고, 네이버 블로그의 원고를 준비해 예약하세요.</p>
        <div className="login-actions">
          <button className="button primary login-button" disabled={busy} onClick={ready ? start : openSetup}>
            <Instagram size={20} />{busy ? '연결 중…' : ready ? 'Instagram으로 로그인' : 'Instagram 연결 설정'}<ArrowRight size={17} />
          </button>
          {ready && <button className="button subtle setup-entry" type="button" onClick={openSetup}>연결 설정 안내</button>}
        </div>
        {status && <Notice>{status}</Notice>}
        {ready && <div className="caption"><Check size={15} /> 크리에이터 및 비즈니스 계정 지원</div>}
      </section>
      <div className="login-visual" aria-hidden="true">
        <div className="orbit orbit-one" /><div className="orbit orbit-two" />
        <div className="visual-shine"><Sparkles size={34} /></div>
        <div className="visual-card">
          <div className="visual-title"><span><BarChart3 size={24} /></span><div><b>콘텐츠 인사이트</b><small>내 게시물과 릴스</small></div></div>
          <div className="visual-bars"><i /><i /><i /><i /><i /><i /><i /><i /></div>
        </div>
        <div className="visual-reel"><Film size={27} /></div>
      </div>
    </main>
    <footer className="landing-footer"><span>SNS 자동화 플랫폼</span><span>Instagram · 네이버 블로그</span></footer>
  </div>;
}

function Preview({ media, full = false }: { media: Media; full?: boolean }) {
  const [broken, setBroken] = useState(false);
  const video = media.media_type === 'VIDEO';
  const videoUrl = mediaLink(media.media_url);
  const imageUrl = mediaLink(video ? media.thumbnail_url : media.media_url);
  return <div className={'preview ' + (full ? 'full-preview' : '') + (media.media_product_type === 'REELS' ? ' reel' : '')}>
    {full && video && videoUrl && !broken ? <video src={videoUrl} poster={imageUrl} controls playsInline preload="metadata" onError={() => setBroken(true)} />
      : imageUrl && !broken ? <img alt="" src={imageUrl} loading={full ? 'eager' : 'lazy'} onError={() => setBroken(true)} />
      : <div className="preview-placeholder">{video ? <Film size={32} /> : <ImageIcon size={32} />}</div>}
    {!full && (video || media.media_type === 'CAROUSEL_ALBUM') && <span className="preview-icon">{video ? <Film size={17} /> : <Grid2X2 size={17} />}</span>}
  </div>;
}

function InsightDialog({ media, account, close }: { media: Media; account: Account; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [report, setReport] = useState<PerformanceReport>();
  const [failure, setFailure] = useState('');
  useEffect(() => {
    dialog.current?.showModal();
    return () => { dialog.current?.close(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    api<PerformanceReport>('/accounts/' + account.id + '/studio/media/' + media.id + '/performance', { signal: controller.signal })
      .then(setReport).catch(error => { if (!controller.signal.aborted) setFailure(errorMessage(error)); });
    return () => controller.abort();
  }, [account.id, media.id]);
  const permalink = instagramLink(media.permalink);
  const insights = report?.currentMetrics;
  function downloadPerformance(value: PerformanceReport) {
    const data = { account: '@' + account.username, caption: media.caption, publishedAt: media.timestamp,
      mediaType: media.media_type, productType: media.media_product_type, permalink, ...value };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type:'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'instagram-performance-' + media.id + '.json';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <dialog ref={dialog} onCancel={event => { event.preventDefault(); close(); }} aria-labelledby="insight-title">
    <div className="dialog-header"><h2 id="insight-title">콘텐츠 인사이트</h2><button type="button" className="icon-button" aria-label="닫기" onClick={close}><X size={22} /></button></div>
    <div className="dialog-layout">
      <Preview key={media.id} media={media} full />
      <div className="dialog-info">
        <div className="dialog-meta"><b>@{account.username}</b>{permalink && <a href={permalink} target="_blank" rel="noreferrer">Instagram에서 보기 <ExternalLink size={14} /></a>}</div>
        {media.caption && <p className="dialog-caption">{media.caption}</p>}
        {failure && <Notice>{failure}</Notice>}
        {!failure && !report && <p role="status">인사이트를 불러오는 중…</p>}
        {report?.currentError && <Notice>{errorMessage(report.currentError)}</Notice>}
        {insights && <dl className="metric-list">{Object.entries(metrics).map(([key, label]) => {
          const metric = insights[key];
          return <div key={key}><dt>{label}</dt><dd>{metric?.status === 'available'
            ? key === 'ig_reels_avg_watch_time' ? number.format((metric.value ?? 0) / 1000) + '초' : format(metric.value)
            : <span>{metric?.status === 'unsupported' ? '지원 안 함' : '데이터 없음'}</span>}</dd></div>;
        })}</dl>}
        {report && <button className="button subtle" type="button" onClick={() => downloadPerformance(report)}>
          Work용 성과 파일 내려받기
        </button>}
      </div>
    </div>
  </dialog>;
}

function AccountContent({ account, reconnect, refreshSession }: {
  account: Account; reconnect: () => void; refreshSession: () => Promise<void>;
}) {
  const [profile, setProfile] = useState<Profile>();
  const [media, setMedia] = useState<Media[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(!account.needsReconnect);
  const [moreLoading, setMoreLoading] = useState(false);
  const [failure, setFailure] = useState('');
  const [moreFailure, setMoreFailure] = useState('');
  const [profileFailure, setProfileFailure] = useState('');
  const [retry, setRetry] = useState(0);
  const [filter, setFilter] = useState<'all' | 'feed' | 'reels'>('all');
  const [selected, setSelected] = useState<Media>();
  const endpoint = '/accounts/' + account.id;

  useEffect(() => {
    if (account.needsReconnect) return;
    const controller = new AbortController();
    setLoading(true);
    setFailure('');
    setProfileFailure('');
    setMoreFailure('');
    const options = { signal: controller.signal };
    const handleError = (error: unknown, setError: (text: string) => void) => {
      if (controller.signal.aborted) return;
      setError(errorMessage(error));
      if (error instanceof Error && error.message === 'instagram_reconnect_required') void refreshSession();
    };
    api<Profile>(endpoint + '/profile', options).then(setProfile).catch(error => handleError(error, setProfileFailure));
    api<Page>(endpoint + '/media', options).then(page => {
      setMedia(page.items); setCursor(page.nextCursor);
    }).catch(error => handleError(error, setFailure)).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [endpoint, retry, account.needsReconnect, refreshSession]);

  async function loadMore() {
    if (!cursor || moreLoading) return;
    setMoreLoading(true);
    setMoreFailure('');
    try {
      const page = await api<Page>(endpoint + '/media?after=' + encodeURIComponent(cursor));
      setMedia(current => nextPage(current, page.items));
      setCursor(page.nextCursor === cursor ? null : page.nextCursor);
    } catch (error) {
      setMoreFailure(errorMessage(error));
      if (error instanceof Error && error.message === 'instagram_reconnect_required') void refreshSession();
    } finally {
      setMoreLoading(false);
    }
  }

  const visible = media.filter(item => filter === 'all' || (filter === 'reels'
    ? item.media_product_type === 'REELS' : item.media_product_type !== 'REELS'));
  const avatar = mediaLink(profile?.profile_picture_url);
  if (account.needsReconnect) return <div className="panel empty"><Notice>이 계정의 Instagram 인증을 다시 연결해 주세요.</Notice><button className="button primary" onClick={reconnect}><RefreshCw size={16} /> 다시 연결</button></div>;
  return <>
    <section className="panel profile">
      <div className="profile-identity">
        {avatar ? <img src={avatar} alt="" /> : <div className="avatar-placeholder"><Instagram size={28} /></div>}
        <div><h2>@{profile?.username ?? account.username}</h2>{profile?.name && <p>{profile.name}</p>}</div>
      </div>
      <dl className="profile-stats">
        <div><dt>팔로워</dt><dd>{format(profile?.followers_count)}</dd></div>
        <div><dt>팔로잉</dt><dd>{format(profile?.follows_count)}</dd></div>
        <div><dt>게시물</dt><dd>{format(profile?.media_count)}</dd></div>
      </dl>
      <div className="connected"><span /> 연결됨</div>
      {profileFailure && <Notice>{profileFailure}</Notice>}
    </section>
    <section className="content-section" aria-labelledby="content-title">
      <div className="section-heading"><div><h2 id="content-title">내 콘텐츠</h2><p>콘텐츠를 선택해 게시물별 인사이트를 확인하세요.</p></div>
        <button className="button subtle" type="button" disabled={loading || moreLoading} onClick={() => setRetry(value => value + 1)}><RefreshCw size={16} /> 새로고침</button></div>
      <div className="filters" aria-label="콘텐츠 유형">
        {([['all', '전체', Grid2X2], ['feed', '게시물', ImageIcon], ['reels', '릴스', Film]] as const).map(([id, label, Icon]) =>
          <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}><Icon size={15} />{label}</button>)}
      </div>
      {failure && <Notice>{failure}</Notice>}
      {loading && <p className="panel empty" role="status">Instagram 콘텐츠를 불러오는 중…</p>}
      {!failure && !loading && visible.length === 0 && <p className="panel empty">{cursor ? '현재 페이지까지 해당 유형의 콘텐츠가 없습니다.' : '표시할 콘텐츠가 없습니다.'}</p>}
      {!failure && !loading && <div className="media-grid">{visible.map(item => <button key={item.id} type="button" className="media-card" onClick={() => setSelected(item)}>
        <Preview key={item.id} media={item} />
        <span className="media-caption">{item.caption || (item.media_product_type === 'REELS' ? '릴스' : '게시물')}</span>
      </button>)}</div>}
      {!failure && !loading && cursor && <div className="load-more">
        {moreFailure && <Notice>{moreFailure}</Notice>}
        <button className="button subtle" type="button" disabled={moreLoading} onClick={loadMore}><ArrowDown size={16} />{moreLoading ? '불러오는 중…' : '더 불러오기'}</button>
      </div>}
    </section>
    {selected && <InsightDialog key={selected.id} media={selected} account={account} close={() => setSelected(undefined)} />}
  </>;
}

function App() {
  const [session, setSession] = useState<Session>();
  const [status, setStatus] = useState(() => {
    const outcome = new URLSearchParams(location.search).get('instagram');
    return !outcome || outcome === 'connected' ? '' : errorMessage(outcome);
  });
  const [busy, setBusy] = useState(false);
  const [initialRun, setInitialRun] = useState<string>();
  const [selectedId, setSelectedId] = useState('');
  const [view, setView] = useState<'overview' | 'settings' | 'instagram' | 'naver'>('overview');
  const [instagramView, setInstagramView] = useState<'media' | 'studio'>('media');
  useEffect(() => {
    if (view !== 'instagram' || instagramView !== 'studio') setInitialRun(undefined);
  }, [view, instagramView]);
  const [setupOpen, setSetupOpen] = useState(() => new URLSearchParams(location.search).get('setup') === 'instagram');
  const [confirm, setConfirm] = useState<Account>();
  const refreshSession = useCallback(async () => {
    try {
      setSession(await api<Session>('/session'));
    } catch (error) {
      setStatus(errorMessage(error));
    }
  }, []);

  useEffect(() => {
    if (new URLSearchParams(location.search).has('instagram')) history.replaceState(null, '', '/');
    void refreshSession();
  }, [refreshSession]);

  async function perform(work: () => Promise<void>) {
    setBusy(true);
    setStatus('');
    try { await work(); } catch (error) { setStatus(errorMessage(error)); } finally { setBusy(false); }
  }
  const start = (intent: 'login' | 'link' | 'reconnect', id?: string) => void perform(() => authorize(intent, id));
  if (!session) return <main className="loading-shell"><Brand /><p role="status">{status || 'Studio를 불러오는 중…'}</p>
    {status && <button className="button subtle" onClick={() => { setStatus(''); void refreshSession(); }}>다시 시도</button>}</main>;
  const { ready } = instagramSetupState(session, location.origin);
  const openSetup = () => {
    history.replaceState(null, '', '/?setup=instagram');
    setSetupOpen(true);
  };
  const closeSetup = () => {
    history.replaceState(null, '', '/');
    setSetupOpen(false);
  };
  if (setupOpen) return <div className="landing setup-landing">
    <header className="landing-header"><Brand /></header>
    <InstagramSetup session={session} status={status} busy={busy} close={closeSetup}
      check={() => void perform(refreshSession)} connect={() => start(session.signedIn ? 'link' : 'login')} />
  </div>;
  if (!session.signedIn) return <Login ready={ready} status={status} busy={busy} start={() => start('login')} openSetup={openSetup} />;
  const current = session.accounts.find(account => account.id === selectedId) ?? session.accounts[0];
  return <div className="dashboard">
    <aside className="sidebar"><Brand />
      <nav aria-label="채널 메뉴">
        <button aria-current={view === 'overview' ? 'page' : undefined} onClick={() => setView('overview')}><LayoutDashboard size={19} /> 대시보드</button>
        <button aria-current={view === 'instagram' ? 'page' : undefined} onClick={() => setView('instagram')}><Instagram size={19} /> 인스타그램</button>
        <button aria-current={view === 'naver' ? 'page' : undefined} onClick={() => setView('naver')}><FileText size={19} /> 네이버 블로그</button>
        <button aria-current={view === 'settings' ? 'page' : undefined} onClick={() => setView('settings')}><Settings size={19} /> 계정 설정</button>
      </nav>
      <button className="logout" disabled={busy} onClick={() => void perform(async () => {
        await api<void>('/logout', { method: 'POST' }); setView('overview'); setSelectedId(''); await refreshSession();
      })}><LogOut size={18} /> 로그아웃</button>
    </aside>
    <main className="workspace">
      <header className="workspace-header">
        <div><h1>{{ overview: '대시보드', instagram: '인스타그램', naver: '네이버 블로그', settings: '계정 설정' }[view]}</h1>
          <p>{{ overview: '연결한 계정의 게시 일정과 처리할 작업을 확인하세요.', instagram: 'Instagram 게시물과 제작·발행 작업을 관리하세요.',
            naver: '원고를 저장하고 네이버 예약 등록을 관리하세요.', settings: '연결된 Instagram 계정과 인증 상태를 관리하세요.' }[view]}</p></div>
        {view === 'instagram' && current && <label className="account-picker"><Instagram size={17} />
          <select aria-label="Instagram 계정" value={current.id} onChange={event => { setInitialRun(undefined); setSelectedId(event.target.value); }}>
            {session.accounts.map(account => <option key={account.id} value={account.id}>@{account.username}</option>)}
          </select></label>}
        {view === 'settings' && <button className="button primary" disabled={busy} onClick={ready ? () => start('link') : openSetup}><Plus size={18} /> {ready ? '계정 연결' : 'Instagram 연결 설정'}</button>}
      </header>
      {status && <Notice>{status}</Notice>}
      {!ready && view === 'instagram' && <Notice>Instagram 연결 설정에서 서버와 접속 주소를 확인해 주세요.</Notice>}
      <Operations visible={view === 'overview'} key={session.accounts.map(account => account.id).join(',')} accounts={session.accounts} settings={() => setView('settings')}
        open={(accountId, runId) => {
          setSelectedId(accountId);
          setInitialRun(runId);
          setInstagramView('studio');
          setView('instagram');
        }} />
      {view === 'overview' && <div className="channel-grid">
        <button className="panel channel-card" onClick={() => setView('instagram')}><Instagram size={26} /><b>인스타그램</b><span>{current ? '@' + current.username : '계정 연결'} · 콘텐츠·성과·예약</span></button>
        <button className="panel channel-card" onClick={() => setView('naver')}><FileText size={26} /><b>네이버 블로그</b><span>원고·예약 등록·실행 기록</span></button>
      </div>}
      {view === 'naver' && <NaverBlog />}
      {view === 'instagram' && <div className="filters" aria-label="인스타그램 메뉴">
        <button aria-pressed={instagramView === 'media'} onClick={() => setInstagramView('media')}>게시물·성과</button>
        <button aria-pressed={instagramView === 'studio'} onClick={() => setInstagramView('studio')}>AI 스튜디오</button>
      </div>}
      {view === 'instagram' && instagramView === 'media' && (current
        ? <AccountContent key={current.id + ':' + current.needsReconnect + ':' + current.expiresAt} account={current} refreshSession={refreshSession} reconnect={ready ? () => start('reconnect', current.id) : openSetup} />
        : <div className="panel empty"><h2>연결된 계정이 없습니다</h2><button className="button primary" disabled={busy} onClick={ready ? () => start('link') : openSetup}><Plus size={18} /> {ready ? '계정 연결' : 'Instagram 연결 설정'}</button></div>)}
      {view === 'instagram' && instagramView === 'studio' && (current ? <ContentStudio initialRun={initialRun} key={current.id + ':' + (initialRun ?? '')} account={current} /> : <p className="panel empty">계정 설정에서 Instagram 계정을 먼저 연결해 주세요.</p>)}
      {view === 'settings' && <section className="panel accounts-list" aria-label="연결된 계정">
        {!session.accounts.length && <p>연결된 계정이 없습니다.</p>}
        {session.accounts.map(account => <div className="account-row" key={account.id}>
          <span className="avatar-placeholder"><Instagram size={23} /></span>
          <div className="account-detail"><h2>@{account.username} {account.primaryAccount && <small>대표 계정</small>}</h2><p>{account.needsReconnect ? '재연결 필요'
            : account.expiresAt ? '토큰 만료 예정 · ' + date.format(new Date(account.expiresAt)) + ' KST' : '연결됨 · Meta 만료일 정보 없음'}</p></div>
          <div className="account-actions"><button className="button subtle" disabled={busy || !ready} onClick={() => start('reconnect', account.id)}>다시 연결</button>
            <button className="button subtle" disabled={busy} onClick={() => setConfirm(account)}>연결 해제</button></div>
        </div>)}
        {confirm && <div className="confirm" role="group" aria-label="연결 해제 확인"><p>@{confirm.username} 계정의 연결을 해제할까요?</p>
          <button className="button subtle" disabled={busy} onClick={() => setConfirm(undefined)}>취소</button>
          <button className="button primary" disabled={busy} onClick={() => void perform(async () => {
            await api<void>('/accounts/' + confirm.id, { method: 'DELETE' }); setConfirm(undefined); await refreshSession();
          })}>연결 해제</button></div>}
      </section>}
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
