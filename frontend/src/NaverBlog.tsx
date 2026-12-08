import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { CalendarClock, Copy, Download, ExternalLink, FileText, Link2, RefreshCw } from 'lucide-react';
import { api, errorMessage } from './api';

type Connection = { blogId: string | null; seenAt: string | null };
type Post = { id: string; title: string; blogId: string | null; publishAt: string | null;
  state: keyof typeof states; errorCode: string | null; hasImage: boolean };
type Draft = { title: string; body: string; image: string | null; imageType: string | null };

const states = {
  DRAFT: '초안', QUEUED: '예약 등록 대기', RUNNING: '예약 등록 중', RESERVED: '네이버 예약 확인',
  FAILED: '예약 등록 실패', CHECK_REQUIRED: '네이버에서 확인 필요',
};
const errors: Record<string, string> = {
  invalid_blog_id: '네이버 블로그 주소에서 블로그 ID만 입력해 주세요.',
  invalid_naver_draft: '제목 100자, 본문 24,000자 이내로 입력해 주세요.',
  invalid_naver_image: '4MiB 이하 PNG 또는 JPEG 한 장을 선택해 주세요.',
  invalid_naver_schedule: '한국 시간 기준 미래 시각을 10분 단위로 선택해 주세요.',
  duplicate_naver_reservation: '같은 제목과 시각으로 예약된 작업이 이미 있습니다.',
  naver_state_conflict: '실행 중인 작업이나 대기열을 확인해 주세요. 실행기 연결 상태도 확인할 수 있습니다.',
  login_required: '실행기에 연결한 브라우저에서 네이버 로그인을 다시 해 주세요.',
  wrong_blog: '실행기 브라우저에 로그인한 블로그와 Studio에서 선택한 블로그가 다릅니다.',
  editor_changed: '네이버 편집기에서 필요한 입력 영역을 찾을 수 없습니다.',
  editor_not_empty: '글쓰기 화면에 기존 원고가 열려 있어 작업을 중단했습니다.',
  image_upload_failed: '편집기에서 이미지 업로드를 확인하지 못했습니다.',
  schedule_unavailable: '선택한 날짜와 시간이 네이버 예약 화면에 표시되는지 확인해 주세요.',
  schedule_elapsed: '예약 시각이 지났습니다. 새 시간을 지정해 주세요.',
  browser_unavailable: '실행기에서 브라우저를 열 수 없습니다.',
  runner_interrupted: '실행이 중단됐습니다. 재등록 전에 네이버 예약 목록을 확인해 주세요.',
  confirmation_unverified: '네이버가 예약을 받았는지 확인하지 못했습니다. 네이버 예약 목록을 먼저 확인해 주세요.',
};
const date = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' });
const displayDate = (value: string) => date.format(new Date(value));

function readImage(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.onerror = () => reject(new Error('invalid_naver_image'));
    reader.readAsDataURL(file);
  });
}

export function NaverBlog() {
  const [connection, setConnection] = useState<Connection>();
  const [posts, setPosts] = useState<Post[]>([]);
  const [blogId, setBlogId] = useState('');
  const [key, setKey] = useState('');
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [image, setImage] = useState<File>();
  const [fileRevision, setFileRevision] = useState(0);
  const [selected, setSelected] = useState<string>();
  const [preview, setPreview] = useState<Draft>();
  const [time, setTime] = useState('');
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const [current, recent] = await Promise.all([
      api<Connection>('/naver/connection', { signal }), api<Post[]>('/naver/posts', { signal }),
    ]);
    if (!signal?.aborted) { setConnection(current); setPosts(recent); }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const update = () => void refresh(controller.signal).catch(reason => {
      if (!controller.signal.aborted) setError(errorMessage(reason));
    });
    update();
    const timer = window.setInterval(update, 8000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [refresh]);

  async function perform(operation: () => Promise<void>, confirmation = '') {
    setWorking(true); setError(''); setMessage('');
    try { await operation(); await refresh(); setMessage(confirmation); }
    catch (reason) {
      setError(reason instanceof Error ? errors[reason.message] ?? errorMessage(reason) : errorMessage(reason));
    } finally { setWorking(false); }
  }

  function issue(event: FormEvent) {
    event.preventDefault();
    void perform(async () => {
      const result = await api<{key: string}>('/naver/connection', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({blogId: blogId.trim()}),
      });
      setKey(result.key);
    });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void perform(async () => {
      if (image && (image.size > 4 * 1024 * 1024 || !['image/png', 'image/jpeg'].includes(image.type))) {
        throw new Error('invalid_naver_image');
      }
      await api('/naver/posts', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({title, body, image: image ? await readImage(image) : null, imageType: image?.type}),
      });
      setTitle(''); setBody(''); setImage(undefined); setFileRevision(previous => previous + 1);
    }, '원고를 초안함에 저장했습니다.');
  }

  function approve(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    void perform(async () => {
      await api('/naver/posts/' + selected + '/approve', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ publishAt: time + ':00+09:00' }),
      });
      setSelected(undefined); setPreview(undefined); setTime('');
    }, '실행기 대기열에 등록했습니다. 네이버가 예약을 확인하면 상태가 바뀝니다.');
  }

  async function copyText(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      setMessage(label + ' 복사했습니다.');
      setError('');
    } catch {
      setError('클립보드 복사에 실패했습니다. 직접 선택해 복사해 주세요.');
    }
  }

  function downloadPreviewImage(draft: Draft) {
    if (!draft.image || !draft.imageType) return;
    const ext = draft.imageType === 'image/png' ? 'png' : 'jpg';
    const link = document.createElement('a');
    link.href = 'data:' + draft.imageType + ';base64,' + draft.image;
    link.download = 'naver-blog-image.' + ext;
    link.click();
  }

  const selectedPost = posts.find(post => post.id === selected);
  return <div className="studio-stack">
    {error && <p className="notice" role="alert">{error}</p>}
    {message && <p className="naver-status" role="status">{message}</p>}
    <details className="panel studio-panel" open={!connection?.blogId || !!key ? true : undefined}>
      <summary><Link2 size={17} /> Playwright 실행기 연결</summary>
      <p className="naver-muted">{connection?.blogId
        ? '연결 대상 ' + connection.blogId + (connection.seenAt ? ' · 마지막 응답 ' + displayDate(connection.seenAt) : ' · 실행기 응답 대기')
        : '내 컴퓨터의 실행기에 연결 키를 입력합니다. 네이버 로그인은 실행기가 여는 브라우저에서 직접 진행합니다.'}</p>
      <form className="naver-pair" onSubmit={issue}>
        <label>네이버 블로그 ID<input required maxLength={40} pattern="[A-Za-z0-9_\-]{2,40}" placeholder={connection?.blogId ?? '블로그 주소의 ID'}
          value={blogId} onChange={event => setBlogId(event.target.value)} /></label>
        <button className="button subtle" type="submit" disabled={working}>{connection?.blogId ? '연결 키 다시 발급' : '연결 키 발급'}</button>
      </form>
      {key && <div className="naver-key">
        <p>이 키를 로컬 실행기에만 입력하세요. 다시 발급하면 이전 키가 만료됩니다.</p>
        <input aria-label="실행기 연결 키" value={key} readOnly onFocus={event => event.target.select()} />
      </div>}
    </details>
    <form className="panel studio-panel naver-form" onSubmit={save}>
      <h2><FileText size={20} /> 네이버 블로그 원고</h2>
      <label>제목<input value={title} required maxLength={100} onChange={event => setTitle(event.target.value)} /></label>
      <label>본문<textarea value={body} required rows={8} maxLength={24000} onChange={event => setBody(event.target.value)} /></label>
      <label>본문 끝에 첨부할 이미지 · 선택<input key={fileRevision} type="file" accept="image/png,image/jpeg"
        onChange={event => setImage(event.target.files?.[0])} /></label>
      <div><button type="submit" className="button primary" disabled={working}>초안 저장</button></div>
    </form>
    <section className="panel studio-panel naver-form">
      <div className="studio-toolbar">
        <h2><CalendarClock size={20} /> 예약 및 실행 기록</h2>
        <button type="button" className="button subtle" onClick={() => void perform(refresh)} disabled={working}><RefreshCw size={16} /> 새로고침</button>
      </div>
      {!posts.length && <p className="naver-muted">저장한 원고가 여기에 표시됩니다.</p>}
      <ul className="naver-posts">{posts.map(post => <li key={post.id}>
        <div><b>{post.title}</b><p className="naver-muted">{states[post.state]}{post.publishAt && ' · ' + displayDate(post.publishAt) + ' KST'}{post.hasImage && ' · 이미지 1장'}</p>
          {post.errorCode && <p className="naver-muted">{errors[post.errorCode] ?? post.errorCode}</p>}</div>
        {['DRAFT','FAILED'].includes(post.state) && <button className="button subtle" type="button" disabled={working}
          onClick={() => void perform(async () => {
            setPreview(await api<Draft>('/naver/posts/' + post.id));
            setSelected(post.id); setTime('');
          })}>원고 확인 및 발행</button>}
        {post.state === 'QUEUED' && <button className="button subtle" type="button" disabled={working}
          onClick={() => void perform(() => api('/naver/posts/' + post.id + '/cancel', {method:'POST'}))}>대기 취소</button>}
      </li>)}</ul>
      {selectedPost && preview && <form className="naver-approval" onSubmit={approve}>
        <p><b>{preview.title}</b>{connection?.blogId && ' · ' + connection.blogId}</p>
        <div className="naver-preview">
          <p>{preview.body}</p>
          {preview.image && (preview.imageType === 'image/jpeg' || preview.imageType === 'image/png')
            && <img alt="원고에 첨부한 이미지" src={'data:' + preview.imageType + ';base64,' + preview.image} />}
        </div>
        <div className="naver-actions">
          <button type="button" className="button subtle" onClick={() => void copyText(preview.title, '제목을')}>
            <Copy size={15} /> 제목 복사
          </button>
          <button type="button" className="button subtle" onClick={() => void copyText(preview.body, '본문을')}>
            <Copy size={15} /> 본문 복사
          </button>
          {preview.image && (preview.imageType === 'image/jpeg' || preview.imageType === 'image/png') && (
            <button type="button" className="button subtle" onClick={() => downloadPreviewImage(preview)}>
              <Download size={15} /> 이미지 저장
            </button>
          )}
          <a className="button subtle" href="https://blog.naver.com/GoBlogWrite.naver" target="_blank" rel="noreferrer">
            <ExternalLink size={15} /> 네이버 블로그 글쓰기 열기
          </a>
        </div>
        {connection?.blogId ? <>
          <label>예약 시각 · 한국 시간, 10분 단위<input value={time} onChange={event => setTime(event.target.value)}
            type="datetime-local" required step={600} /></label>
          <div className="naver-actions"><button className="button primary" type="submit" disabled={working}>예약 등록 승인</button>
            <button type="button" className="button subtle" onClick={() => { setSelected(undefined); setPreview(undefined); }}>닫기</button></div>
        </> : <div className="naver-actions">
          <p className="naver-muted">실행기 없이 위 버튼으로 복사해 직접 등록하거나, 위에서 Playwright 실행기를 연결해 예약 등록할 수 있습니다.</p>
          <button type="button" className="button subtle" onClick={() => { setSelected(undefined); setPreview(undefined); }}>닫기</button>
        </div>}
      </form>}
    </section>
  </div>;
}
