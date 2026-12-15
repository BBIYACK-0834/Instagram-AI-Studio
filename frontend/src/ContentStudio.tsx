import { useCallback, useEffect, useState } from 'react';
import { CalendarClock, ChartNoAxesCombined, CircleAlert, Copy, ExternalLink, FolderOpen, ImagePlus, Play, Save, Sparkles, Square, TrendingUp } from 'lucide-react';
import { api, errorMessage, instagramLink } from './api';
import type { Account } from './api';

const workImageCount = 10;
const workImageTotalLimitMiB = 40;
const workImageUploadLimitMiB = 20;
const workImageUploadLimit = workImageUploadLimitMiB * 1024 * 1024;
const workImageAccept = '.jpg,.jpeg,.jpe,.jfif,.png,.apng,.webp,.avif,.heic,.heif,.gif,.bmp,.tif,.tiff,' +
  'image/jpeg,image/png,image/apng,image/webp,image/avif,image/heic,image/heif,image/gif,image/bmp,image/tiff';

const sections = [
  ['work', '초안함', Sparkles], ['trends', '트렌드·경쟁 자료', TrendingUp],
  ['library', '보관함', FolderOpen], ['calendar', '게시 일정', CalendarClock],
  ['analysis', '성과·피드백', ChartNoAxesCombined], ['settings', '게시 설정', ImagePlus],
] as const;
type Section = typeof sections[number][0];
type Settings = {
  mode: string; format: string; goal: string; audience: string; categories: string; style: string;
  font: string; color: string; transition: string; reelRatio: string; subtitles: boolean; pageCount: number;
  maxPostsDaily: number; everyHours: number; dailyBudgetCents: number; monthlyBudgetCents: number;
  weights: Record<string, number>; running: boolean; paused: boolean; hasReference: boolean; referenceImage?: string; hasReferenceVideo: boolean; referenceVideo?: string;
};
type Scene = { visual: string; script: string; seconds: number };
type Plan = { title: string; topic: string; hook: string; caption: string; cta: string; hashtags: string[];
  scenes: Scene[]; sources: string[]; claims: string[]; research?: string };
type Evidence = { id: string; title: string; url: string; category: string; kind: string; notes: string };
export type Run = { id: string; source?: string; format: string; mode: string; state: string; title: string | null; error_code: string | null;
  created_at: string; publish_at: string | null; published_at: string | null; media_id: string | null };
type Detail = Run & {
  plan: Plan | null; assets: string[] | null; review: { passed: boolean; issues: string[]; revisePages: number[] } | null;
  feedback: { summary: string; keep: string[]; experiments: string[]; caveats: string[] } | null;
  events: { state: string; detail: string | null; occurred_at: string }[];
  snapshots: { age_hours: number; collected_at: string; metrics: Record<string, { value: number | null; status: string }>;
    evaluation: { score: number | null; comparablePosts: number; configuredWeightCoverage: number } }[];
};
const modes: Record<string, string> = { MANUAL: '수동 · 단계별 승인', SEMI: '반자동 · 게시 전 승인', AUTO: '완전 자동 · 통과 시 게시' };
export const formats: Record<string, string> = { COMIC:'인스타툰', CAROUSEL:'카드뉴스', REEL:'릴스', IMAGE:'단일 이미지', THUMBNAIL:'썸네일' };
export const states: Record<string, string> = {
  WORK_DRAFT:'Work 초안 · 승인 전',
  PLAN:'기획 중', APPROVE_PLAN:'기획 승인 대기', RENDER:'소재 제작 중', APPROVE_MEDIA:'소재 승인 대기',
  REVIEW:'품질 검수 중', REVIEW_REQUIRED:'검토 필요', APPROVE_PUBLISH:'게시 승인 대기', QUEUE_PUBLISH:'예약됨',
  WAIT_CONTAINER:'Instagram 처리 중', SENDING_PUBLISH:'발행 요청 중', CONFIRM_PUBLISHED:'발행 결과 확인 중',
  PUBLISH_UNCERTAIN:'발행 확인 필요', PUBLISHED:'게시됨 · 성과 수집 중', COMPLETE:'완료', CANCELLED:'취소됨', FAILED:'실패',
};
const kinds: Record<string, string> = {
  GOOGLE_KR:'한국 검색 트렌드', REFERENCE:'참고 자료', COMPETITOR:'경쟁 계정', POPULAR_REEL:'참고 릴스', VERIFIED_SOURCE:'확인한 사실 출처',
};
const metricNames: Record<string, string> = {
  shares:'공유율', saved:'저장률', follows:'팔로워 전환율', reach:'도달 성과', retention_rate:'시청 유지율', engagement:'좋아요·댓글 참여율',
};
const faults: Record<string, string> = {
  work_import_required:'ChatGPT Work에서 콘텐츠를 만든 뒤 초안함으로 보내 주세요.',
  invalid_work_image_count:`이미지는 1~${workImageCount}장 사이로 선택해 주세요.`,
  work_images_total_too_large:`전체 이미지 용량을 ${workImageTotalLimitMiB}MiB 이하로 줄여 주세요.`,
  studio_public_origin_required:'임시 링크를 만들려면 Studio의 외부 HTTPS 주소를 설정해 주세요.',
  invalid_work_image:'이미지를 읽을 수 없습니다. JPG, PNG, WebP, AVIF, HEIC/HEIF, GIF, BMP, TIFF 파일인지 확인해 주세요.',
  work_image_too_large:`파일 크기가 ${workImageUploadLimitMiB}MiB를 초과했습니다. ${workImageUploadLimitMiB}MiB 이하의 이미지를 선택해 주세요.`,
  work_image_too_small:'가로·세로 320px 이상인 이미지를 선택해 주세요.',
  work_image_too_many_pixels:'2,000만 픽셀 이하의 이미지를 선택해 주세요.',
  work_image_multiple_frames:'프레임이나 페이지가 하나인 정지 이미지를 선택해 주세요.',
  work_image_jpeg_too_large:'변환된 이미지가 4MiB를 초과했습니다. 해상도가 더 작은 파일로 시도해 주세요.',
  invalid_work_caption:'2,200자 이내의 캡션을 입력해 주세요.',
  publish_time_required:'발행할 날짜와 시간을 선택해 주세요.',
  invalid_publish_time:'지금부터 90일 이내의 미래 시간을 선택해 주세요.',
  invalid_run_state:'작업 상태가 바뀌었습니다. 화면에 표시된 현재 상태를 확인해 주세요.',
  budget_exceeded:'AI 예산이 부족합니다. 브랜드·자동 운영에서 일일·월간 한도를 확인하세요.',
  worker_not_configured:'서버의 STUDIO_WORKER_KEY 설정이 필요합니다.',
  openai_not_configured:'서버의 OPENAI_API_KEY 설정이 필요합니다.',
  openai_request_failed:'OpenAI 요청에 실패했습니다. 키 권한, 모델, 사용 한도를 확인하세요.',
  publishing_disabled:'서버에서 Instagram 발행을 활성화하고 필요 권한으로 계정을 다시 연결하세요.',
  publishing_paused:'게시가 일시 중지되어 있습니다. 게시 설정에서 다시 시작해 주세요.',
  invalid_reference_video:'MP4 원본 영상의 형식 또는 크기를 확인해 주세요.',
  gcs_not_configured:'게시용 Google Cloud Storage 버킷 설정이 필요합니다.',
  gcs_delivery_failed:'GCS 업로드 또는 서명 URL 발급에 실패했습니다.',
  run_already_active:'이 계정에 진행 중인 작업이 있습니다. 보관함에서 확인하세요.',
  weights_must_total_100:'가중치의 합을 100으로 맞춰 주세요.',
  invalid_brand_color:'브랜드 색상을 6자리 HEX로 입력해 주세요.',
  invalid_reference_image:'참조 이미지의 형식 또는 크기를 확인해 주세요.',
  invalid_plan:'제목·캡션 길이 또는 장면 수·노출 시간을 확인해 주세요.',
  trends_unavailable:'한국 검색 트렌드 피드를 불러올 수 없습니다. 참고 자료는 직접 추가할 수 있습니다.',
  publish_result_unknown:'Instagram에서 실제 게시 여부를 확인해 주세요. 중복 발행을 막기 위해 자동 재발행을 보류합니다.',
  publication_link_unavailable:'Instagram 원본 링크를 확인할 수 없습니다.',
  media_caption_mismatch:'게시된 콘텐츠의 캡션이 이 작업과 일치하지 않습니다.',
  container_not_confirmed_unpublished:'Meta가 발행 컨테이너의 실패 또는 만료를 확인한 뒤에만 종료할 수 있습니다.',
  daily_post_limit:'일일 게시 한도에 도달했습니다. 다음 날 다시 확인합니다.',
  invalid_coupang_partner_url:'쿠팡 파트너스에서 발급한 링크(https://link.coupang.com/...)만 연결할 수 있어요.',
  upcoming_card_not_found:'예고 카드를 찾을 수 없어요. 새로고침 후 다시 시도해 주세요.',
  upcoming_replace_not_supported:'정식 장편 연재 계정은 회차를 임의로 교체하지 않아요.',
};
const dateFormat = new Intl.DateTimeFormat('ko-KR', { dateStyle:'short', timeStyle:'short', timeZone:'Asia/Seoul' });
export function date(value?: string | number | null) { return value == null ? '—' : dateFormat.format(new Date(value)); }
export function problem(error: unknown) {
  const code = error instanceof Error ? error.message : String(error);
  return faults[code] ?? errorMessage(error);
}
function jsonBody(body: unknown): RequestInit {
  return { headers:{ 'X-Studio-Request':'1', 'Content-Type':'application/json' }, body:JSON.stringify(body) };
}
const EMPTY_SOURCE = { title:'', url:'', category:'', kind:'REFERENCE', notes:'' };

export function ContentStudio({ account, initialRun }: { account: Account; initialRun?: string }) {
  const root = '/accounts/' + account.id + '/studio';
  const [section, setSection] = useState<Section>('work');
  const [settings, setSettings] = useState<Settings>();
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<string | undefined>(initialRun);
  const [detail, setDetail] = useState<Detail>();
  const [audience, setAudience] = useState<Record<string,number>>();
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [workCode, setWorkCode] = useState<{code:string;expiresAt:string}>();
  const [readCode, setReadCode] = useState<{code:string;expiresAt:string}>();
  const [selectedImages, setSelectedImages] = useState<File[]>([]);
  const [draftCaption, setDraftCaption] = useState('');
  const [sources, setSources] = useState<Evidence[]>([]);
  const [newSource, setNewSource] = useState(EMPTY_SOURCE);
  const [evidenceKind, setEvidenceKind] = useState('ALL');
  const [hasMore, setHasMore] = useState(false);
  const [moreTarget, setMoreTarget] = useState<HTMLButtonElement | null>(null);

  const refresh = useCallback(async () => {
    const [next, lastRuns] = await Promise.all([api<Settings>(root + '/settings'), api<Run[]>(root + '/runs')]);
    setSettings(next); setRuns(lastRuns);
  }, [root]);

  const loadSources = useCallback(async (offset: number) => {
    const entries = await api<Evidence[]>(root + '/evidence?offset=' + offset);
    setSources(previous => offset ? [...previous, ...entries.slice(0,20)] : entries.slice(0,20));
    setHasMore(entries.length > 20);
  }, [root]);

  useEffect(() => {
    let active = true;
    refresh().catch(ex => { if (active) setError(problem(ex)); }).finally(() => { if (active) setLoading(false); });
    const ticker = window.setInterval(() => {
      api<Run[]>(root + '/runs').then(value => { if (active) setRuns(value); }).catch(() => {});
    }, 6000);
    return () => { active = false; clearInterval(ticker); };
  }, [refresh, root]);

  useEffect(() => {
    if (section === 'trends') void loadSources(0).catch(ex => setError(problem(ex)));
  }, [section, loadSources]);

  useEffect(() => {
    if (!moreTarget || !hasMore || section !== 'trends') return;
    let requested = false;
    const observer = new IntersectionObserver(([entry]) => {
      if (!requested && entry.isIntersecting) {
        requested = true;
        void loadSources(sources.length).catch(ex => setError(problem(ex)));
      }
    });
    observer.observe(moreTarget);
    return () => observer.disconnect();
  }, [moreTarget, hasMore, section, sources.length, loadSources]);

  useEffect(() => {
    if (!selected) return;
    let current = true;
    const fetchDetail = () => api<Detail>(root + '/runs/' + selected)
      .then(result => { if (current) setDetail(result); }).catch(ex => { if (current) setError(problem(ex)); });
    void fetchDetail();
    const ticker = window.setInterval(fetchDetail, 5000);
    return () => { current = false; clearInterval(ticker); };
  }, [selected, root]);

  async function perform(task: () => Promise<void>, message = '', reportError: (message:string) => void = setError) {
    setWorking(true); setError(''); setNotice('');
    try { await task(); setNotice(message); } catch (ex) { reportError(problem(ex)); } finally { setWorking(false); }
  }

  function select(id?: string) {
    if (id !== selected) setDetail(undefined);
    setSelected(id);
    setSection('work');
  }
  async function action(id: string, name: string, body: object) {
    await api<void>(root + '/runs/' + id + '/actions/' + name, { method:'POST', ...jsonBody(body) });
    setDetail(await api<Detail>(root + '/runs/' + id));
    await refresh();
  }

  if (loading) return <p role="status" className="panel empty">AI 스튜디오를 불러오는 중…</p>;
  return <section className="content-studio">
    <div className="studio-tabs filters" aria-label="콘텐츠 자동 운영">
      {sections.map(([key,label,Icon]) => <button key={key} type="button" aria-pressed={section === key}
        onClick={() => { setSection(key); setError(''); setNotice(''); }}><Icon size={17} />{label}</button>)}
    </div>
    <div aria-live="polite">{error && <p className="notice"><CircleAlert size={17} />{error}</p>}{notice && <p className="studio-message">{notice}</p>}</div>
    {!settings && <button className="button subtle" disabled={working} onClick={() => void perform(refresh)}>다시 불러오기</button>}
    {settings && section === 'work' && <>
      {selected && <div className="studio-actions">
        <button className="button subtle" disabled={working} onClick={() => select()}>← 초안 목록</button>
        <span>@{account.username}</span>
      </div>}
      {!selected && <>
      <MonetizationPromptBuilder username={account.username} notify={msg => { setNotice(msg); setError(''); }} />
      <section className="panel studio-panel">
        <div className="studio-toolbar">
          <div><h2>Work 초안함 · @{account.username}</h2><p>개인용 Bearer 토큰을 연결했다면 코드 발급 없이 Work에서 바로 초안이 들어옵니다.</p></div>
          <button type="button" className="button subtle" disabled={working} onClick={() => void perform(refresh)}>초안 새로고침</button>
        </div>
        <div className="studio-actions">
          <button type="button" className="button primary" disabled={working} onClick={() => void perform(async () => {
            setWorkCode(await api(root + '/work-code', { method:'POST' }));
          })}>Work 전송 코드 발급</button>
          <button type="button" className="button subtle" disabled={working} onClick={() => void perform(async () => {
            setWorkCode(await api(root + '/work-code?allowPublish=true', { method:'POST' }));
          }, 'Work에서 최종 승인할 수 있는 코드입니다. 본인의 Work 채팅에서만 사용하세요.')}>Work 게시 승인용 코드 발급</button>
          {workCode && <button type="button" className="button subtle" onClick={() => void perform(async () => {
            await navigator.clipboard.writeText(workCode.code);
          }, '코드를 복사했습니다.')}>코드 복사</button>}
        </div>
        {workCode && <p><code>{workCode.code}</code> · {date(workCode.expiresAt)} 만료 · 초안 한 건에 사용</p>}
        <details>
          <summary>MCP 연결 없이 직접 파일 선택</summary>
          <form className="studio-form" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            void perform(async () => {
              if (!selectedImages.length || selectedImages.length > workImageCount) throw new Error('invalid_work_image_count');
              if (selectedImages.some(file => file.size > workImageUploadLimit)) throw new Error('work_image_too_large');
              if (selectedImages.reduce((total, file) => total + file.size, 0) > workImageTotalLimitMiB * 1024 * 1024) {
                throw new Error('work_images_total_too_large');
              }
              const images = await Promise.all(selectedImages.map(file => new Promise<string>((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
                reader.onerror = () => reject(new Error('invalid_work_image'));
                reader.readAsDataURL(file);
              })));
              const saved = await api<{draftId:string}>(root + '/work-drafts', {
                method:'POST', ...jsonBody({images, caption:draftCaption}),
              });
              form.reset(); setSelectedImages([]); setDraftCaption(''); select(saved.draftId); await refresh();
            }, '이미지와 캡션을 초안에 저장했습니다.');
          }}>
            <label className="span-all">Work 이미지 · 최대 {workImageCount}장
              <input type="file" required multiple accept={workImageAccept} disabled={working}
                onChange={event => setSelectedImages(Array.from(event.target.files ?? []))} />
              <small>장당 {workImageUploadLimitMiB}MiB, 전체 {workImageTotalLimitMiB}MiB 이하 · 목록 순서대로 게시</small>
            </label>
            {!!selectedImages.length && <ol className="scene-list span-all">{selectedImages.map((file, index) =>
              <li key={index}>{file.name} <span className="studio-actions">{[-1, 1].map(direction => {
                const destination = index + direction;
                return <button key={direction} type="button" className="button subtle"
                  aria-label={`${index + 1}번 이미지 ${direction < 0 ? '앞으로' : '뒤로'}`}
                  disabled={working || destination < 0 || destination >= selectedImages.length}
                  onClick={() => setSelectedImages(previous => {
                    const ordered = [...previous];
                    [ordered[index], ordered[destination]] = [ordered[destination], ordered[index]];
                    return ordered;
                  })}>{direction < 0 ? '앞으로' : '뒤로'}</button>;
              })}</span></li>)}</ol>}
            <label className="span-all">캡션<textarea required maxLength={2200} value={draftCaption} onChange={event => setDraftCaption(event.target.value)} /></label>
            <button className="button subtle" disabled={working || !selectedImages.length || selectedImages.length > workImageCount}>초안 저장</button>
          </form>
        </details>
      </section>
      </>}
      {selected && (!detail ? <p className="panel empty">작업을 불러오는 중…</p>
        : <RunView key={detail.id + ':' + detail.state + ':' + JSON.stringify(detail.plan)} root={root} run={detail}
            working={working} act={(name, body = {}, reportError) => void perform(() => action(detail.id, name, body), '', reportError)} />)}
      {!selected && <RunList runs={runs.filter(run => run.state === 'WORK_DRAFT')} select={select} empty="아직 받은 초안이 없습니다." />}
    </>}
    {settings && section === 'settings' && <SettingsEditor key={account.id} settings={settings} working={working} username={account.username}
      save={input => void perform(async () => {
        setSettings(await api<Settings>(root + '/settings', { method:'PUT', ...jsonBody(input) }));
      }, '운영 설정을 저장했습니다.')}
      running={enabled => void perform(async () => {
        await api<void>(root + '/running?enabled=' + enabled, { method:'POST' }); await refresh();
      }, enabled ? '예정된 게시를 재개했습니다.' : '예정된 게시를 일시 중지했습니다.')} />}
    {section === 'trends' && <div className="studio-stack">
      <div className="panel studio-panel">
        <div className="studio-toolbar"><div><h2>트렌드·경쟁 자료</h2><p>한국 검색 트렌드와 직접 등록한 레퍼런스를 콘텐츠 기획에 반영합니다.</p></div>
          <button className="button subtle" disabled={working} onClick={() => void perform(async () => {
            await api(root + '/evidence/import', { method:'POST' }); await loadSources(0);
          }, '한국 검색 트렌드를 업데이트했습니다.')}>한국 검색 트렌드 가져오기</button></div>
        <form className="studio-form" onSubmit={event => { event.preventDefault(); void perform(async () => {
          await api(root + '/evidence', { method:'POST', ...jsonBody(newSource) });
          setNewSource(EMPTY_SOURCE); await loadSources(0);
        }, '참고 자료를 추가했습니다.'); }}>
          <label>제목<input required maxLength={160} value={newSource.title} onChange={event => setNewSource({...newSource,title:event.target.value})}/></label>
          <label>출처 주소<input type="url" required value={newSource.url} placeholder="https://" maxLength={1800} onChange={event => setNewSource({...newSource,url:event.target.value})}/></label>
          <label>카테고리<input maxLength={100} value={newSource.category} onChange={event => setNewSource({...newSource,category:event.target.value})}/></label>
          <label>자료 유형<select value={newSource.kind} onChange={event => setNewSource({...newSource,kind:event.target.value})}>{Object.entries(kinds).filter(([key]) => key !== 'GOOGLE_KR').map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <label className="span-all">관찰한 포인트·팩트·직접 확인한 수치<textarea maxLength={1600} value={newSource.notes} onChange={event => setNewSource({...newSource,notes:event.target.value})}/></label>
          <button className="button primary" disabled={working}>자료 추가</button>
        </form>
      </div>
      <div className="panel studio-panel">
        <label className="studio-field">자료 유형<select value={evidenceKind} onChange={event => setEvidenceKind(event.target.value)}>
          <option value="ALL">전체</option>{Object.entries(kinds).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <ul className="studio-list">{sources.filter(item => evidenceKind === 'ALL' || item.kind === evidenceKind).map(item =>
          <li key={item.id}><div><a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
            <p>{kinds[item.kind]}{item.category && ' · ' + item.category}</p>{item.notes && <p>{item.notes}</p>}</div>
            <button className="button subtle" type="button" disabled={working} onClick={() => void perform(async () => {
              await api(root + '/evidence/' + item.id, { method:'DELETE' }); await loadSources(0);
            })}>삭제</button></li>)}</ul>
        {hasMore && <button ref={setMoreTarget} className="button subtle" disabled={working} onClick={() => void perform(() => loadSources(sources.length))}>더 불러오기</button>}
      </div>
    </div>}
    {section === 'library' && <RunList runs={runs} select={select} />}
    {section === 'calendar' && <Calendar runs={runs} select={select} />}
    {section === 'analysis' && <div className="studio-stack">
      <section className="panel studio-panel">
        <div className="studio-toolbar">
          <div><h2>Work에서 게시물 성과 조회</h2><p>이 계정의 게시물과 성과를 읽는 코드입니다. 발급 후 30분 동안 사용할 수 있습니다.</p></div>
          <button className="button subtle" disabled={working} onClick={() => void perform(async () => {
            setReadCode(await api(root + '/work-read-code', { method:'POST' }));
          })}>Work 조회 코드 발급</button>
          <button className="button subtle" disabled={working} onClick={() => void perform(async () => {
            await api(root + '/work-read-code', { method:'DELETE' });
            setReadCode(undefined);
          }, 'Work 조회 코드를 해제했습니다.')}>조회 코드 해제</button>
        </div>
        {readCode && <p>본인의 Work 채팅에서 사용하세요. <code>{readCode.code}</code>
          {' · '}만료 {new Date(readCode.expiresAt).toLocaleString('ko-KR', { timeZone:'Asia/Seoul' })} (한국 시간)</p>}
      </section>
      <section className="panel studio-panel">
        <div className="studio-toolbar"><div><h2>팔로워 연령대</h2><p>Instagram이 제공한 연령대별 팔로워 집계입니다.</p></div>
          <button className="button subtle" disabled={working} onClick={() => void perform(async () => {
            setAudience(await api<Record<string,number>>(root + '/audience'));
          })}>팔로워 연령 조회</button></div>
        {audience && (Object.keys(audience).length ? <dl className="studio-list">{Object.entries(audience).map(([age, count]) =>
          <div className="audience-row" key={age}><dt>{age}세</dt><meter min={0} max={Math.max(1,...Object.values(audience))} value={count} aria-label={age + '세'} /><dd>{count}명</dd></div>
        )}</dl> : <p>Instagram에서 제공한 연령대별 데이터가 없습니다.</p>)}
      </section>
      <RunList runs={runs.filter(run => run.published_at)} select={select}
        empty="성과를 수집할 게시물이 생기면 이곳에서 확인할 수 있습니다." />
    </div>}
  </section>;
}

function Calendar({ runs, select }: { runs:Run[]; select:(id:string)=>void }) {
  const day = new Intl.DateTimeFormat('sv-SE', { dateStyle:'short', timeZone:'Asia/Seoul' });
  const groups = new Map<string,Run[]>();
  const scheduled = runs.filter(run => run.published_at || (run.publish_at && run.state !== 'CANCELLED'));
  for (const run of scheduled.sort((a,b) => Number(new Date(a.published_at ?? a.publish_at!)) - Number(new Date(b.published_at ?? b.publish_at!)))) {
    const key = day.format(new Date(run.published_at ?? run.publish_at!));
    groups.set(key, [...(groups.get(key) ?? []),run]);
  }
  return <div className="studio-stack">
    {!groups.size && <p className="panel studio-panel">현재 예약하거나 발행한 콘텐츠가 없습니다.</p>}
    {[...groups].map(([key,items]) => <section key={key}><h3>{key} (KST)</h3><RunList runs={items} select={select} /></section>)}
  </div>;
}

function RunList({ runs, select, empty = '아직 작업이 없습니다.' }: { runs: Run[]; select: (id:string) => void; empty?:string }) {
  return <div className="panel studio-panel">
    {!runs.length ? <p>{empty}</p> : <ul className="studio-list">{runs.map(run => <li key={run.id}>
      <div><strong>{run.title ?? formats[run.format] + ' 작업'}</strong>
        <p>{run.published_at ? '게시 완료' : states[run.state] ?? run.state} · {date(run.published_at ?? run.publish_at ?? run.created_at)}</p></div>
      <button type="button" className="button subtle" onClick={() => select(run.id)}>열기</button>
    </li>)}</ul>}
  </div>;
}

function SettingsEditor({ settings, working, username, save, running }: {
  settings: Settings; working:boolean; username:string; save:(input:Settings)=>void; running:(enabled:boolean)=>void;
}) {
  const [form, setForm] = useState(settings);
  const [assetError, setAssetError] = useState('');
  const update = <K extends keyof Settings,>(key:K, value:Settings[K]) => setForm(previous => ({...previous,[key]:value}));

  function reference(file?: File, video = false) {
    if (!file) return;
    const types = video ? ['video/mp4'] : ['image/png','image/jpeg','image/webp'];
    if (file.size > (video ? 3_000_000 : 1_000_000) || !types.includes(file.type)) {
      setAssetError(video ? '3MB 이하 MP4 파일을 선택해 주세요.' : 'PNG, JPEG, WebP 파일을 1MB 이하로 선택해 주세요.'); return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      update(video ? 'referenceVideo' : 'referenceImage', String(reader.result).split(',')[1]);
      setAssetError('');
    };
    reader.onerror = () => setAssetError('참조 이미지를 읽지 못했습니다.');
    reader.readAsDataURL(file);
  }

  return <div className="studio-stack">
    <section className="panel studio-panel studio-toolbar">
      <div><h2>예약 게시</h2><p>{settings.paused ? '예약 게시 일시 중지' : '예약 게시 활성'}</p></div>
      <div className="studio-actions">
        <button className="button primary" disabled={working || !settings.paused} onClick={() => running(true)}><Play size={15} /> 예약 게시 재개</button>
        <button className="button subtle" disabled={working || settings.paused} onClick={() => running(false)}><Square size={15} /> 예약 게시 일시 중지</button>
      </div>
    </section>
    <form className="panel studio-panel studio-form" onSubmit={event => { event.preventDefault(); save(form); }}>
      <h2 className="span-all">콘텐츠 설정</h2>
      <label>운영 모드<select value={form.mode} onChange={event => update('mode',event.target.value)}>
        {Object.entries(modes).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>콘텐츠 형식<select value={form.format} onChange={event => update('format',event.target.value)}>
        {Object.entries(formats).map(([key,label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>운영 목표<input maxLength={350} value={form.goal} onChange={event => update('goal',event.target.value)} /></label>
      <label>타깃<input maxLength={350} value={form.audience} onChange={event => update('audience',event.target.value)} /></label>
      <label className="span-all">콘텐츠 카테고리<input maxLength={350} value={form.categories} onChange={event => update('categories',event.target.value)} /></label>
      <label className="span-all">캐릭터, 그림체, 제작 규칙<textarea rows={4} maxLength={3500} value={form.style} onChange={event => update('style',event.target.value)} /></label>
      {username.toLowerCase() === 'yagi_bbi' && <button type="button" className="button subtle" onClick={() => setForm(previous => ({
        ...previous, audience:'대학생과 사회초년생', categories:'진로, 취업, 대학생활, 아르바이트',
        style:'동그란 연노란 병아리, 정수리 오른쪽 두 가닥 깃털, 작은 검정 세로 타원 눈 두 개, 주황색 웃는 부리, 굵은 검정 윤곽선, 연보라색 상의와 아이보리 앞치마. B급 개그와 짧은 첫 컷 훅. 돈다발, 반짝이, 페이지 번호 금지. 상세 정보가 있는 경우 캡션에서 안내.',
      }))}>삐야기 설정 채우기</button>}
      <label>브랜드 색상<input type="color" value={form.color} onChange={event => update('color',event.target.value)} /></label>
      <label>글꼴<select value={form.font} onChange={event => update('font',event.target.value)}><option value="NOTO">Noto Sans</option><option value="SERIF">Noto Serif</option></select></label>
      <label>캐릭터 참조 이미지<input type="file" accept="image/png,image/jpeg,image/webp" onChange={event => reference(event.target.files?.[0])} /></label>
      {(form.referenceImage || (form.referenceImage === undefined && settings.hasReference)) && <button type="button" className="button subtle" onClick={() => update('referenceImage','')}>참조 이미지 지우기</button>}
      {assetError && <p className="notice span-all">{assetError}</p>}
      <label>릴스 비율<select value={form.reelRatio} onChange={event => update('reelRatio',event.target.value)}>
        <option>9:16</option><option>4:5</option><option>1:1</option></select></label>
      <label>릴스 도입부 영상 (MP4 3MB 이하)<input type="file" accept="video/mp4" onChange={event => reference(event.target.files?.[0], true)} /></label>
      {(form.referenceVideo || (form.referenceVideo === undefined && settings.hasReferenceVideo)) && <button type="button" className="button subtle" onClick={() => update('referenceVideo','')}>도입부 영상 지우기</button>}
      <label>릴스 전환 효과<select value={form.transition} onChange={event => update('transition',event.target.value)}><option value="CUT">컷 전환</option><option value="FADE">페이드</option></select></label>
      <label className="checkbox"><input type="checkbox" checked={form.subtitles} onChange={event => update('subtitles',event.target.checked)} /> 페이지 대사·릴스 자막 표시</label>
      <label>하루 최대 게시물<input type="number" min={1} max={25} required value={form.maxPostsDaily}
        onChange={event => update('maxPostsDaily',Number(event.target.value))} /></label>
      <h3 className="span-all">성과 평가 가중치</h3>
      {Object.entries(metricNames).map(([key,label]) => <label key={key}>{label}<input type="number" min={0} max={100} required
        value={form.weights[key]} onChange={event => update('weights',{...form.weights,[key]:Number(event.target.value)})} /></label>)}
      <button className="button primary" disabled={working}><Save size={16} /> 설정 저장</button>
    </form>
  </div>;
}

function WorkDownloadLinks({ url }: { url:string }) {
  const [links, setLinks] = useState<{ file:string; url:string; expiresAt:string }[]>([]);
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);
  async function generate() {
    setLoading(true);
    setStatus('');
    try {
      setLinks(await api(url, { method:'POST' }));
    } catch (error) {
      setStatus(problem(error));
    } finally {
      setLoading(false);
    }
  }
  return <div>
    <button type="button" className="button subtle" disabled={loading} onClick={() => void generate()}>임시 다운로드 링크 만들기</button>
    {!!links.length && <>
      <p>발급 후 2시간 동안 링크를 받은 사람이 이미지를 열 수 있어요.</p>
      <ol className="scene-list">{links.map((link, index) => <li key={link.file}>
        <a href={link.url} target="_blank" rel="noreferrer">{index + 1}번 이미지 다운로드</a>{' '}
        <button type="button" className="button subtle" onClick={async () => {
          try {
            await navigator.clipboard.writeText(link.url);
            setStatus(`${index + 1}번 이미지 링크를 복사했습니다.`);
          } catch {
            setStatus('링크를 열어 주소를 복사해 주세요.');
          }
        }}>링크 복사</button>
      </li>)}</ol>
    </>}
    {status && <p role="status">{status}</p>}
  </div>;
}

function PublicationSummary({ root, run, publishNow, status }: { root:string; run:Detail; publishNow:boolean; status:string }) {
  const [permalink, setPermalink] = useState<string>();
  const [linkError, setLinkError] = useState('');
  const url = root + '/runs/' + run.id + '/published-link';
  const publishedAt = run.published_at;

  useEffect(() => {
    if (!publishedAt) return;
    const controller = new AbortController();
    api<{permalink:string}>(url, {signal:controller.signal}).then(result => {
      const link = instagramLink(result.permalink);
      if (!link) throw new Error('publication_link_unavailable');
      setPermalink(link);
    }).catch(error => {
      if (!controller.signal.aborted) setLinkError(problem(error));
    });
    return () => controller.abort();
  }, [publishedAt, url]);

  return <section className="panel studio-panel" aria-labelledby="publication-heading">
    <h3 id="publication-heading">Instagram 게시 결과</h3>
    <p role="status"><strong>{publishedAt ? '게시 완료' : status}</strong></p>
    {run.publish_at && <p>{publishNow ? '즉시 게시 요청 시각' : '예약 게시 시각'} <time dateTime={run.publish_at}>{date(run.publish_at)}</time> (한국 시간)</p>}
    {publishedAt && <p>실제 게시 시각 <time dateTime={publishedAt}>{date(publishedAt)}</time> (한국 시간)</p>}
    {permalink && <div className="studio-actions">
      <a className="button subtle" href={permalink} target="_blank" rel="noreferrer">Instagram에서 게시물 보기 <ExternalLink size={16} aria-hidden="true" /></a>
    </div>}
    {linkError && <p className="notice" role="status">{linkError}</p>}
  </section>;
}

function nextPrimeSlot(hour: number, minute: number): string {
  const target = new Date();
  target.setSeconds(0, 0);
  target.setHours(hour, minute, 0, 0);
  if (target.getTime() <= Date.now() + 5 * 60 * 1000) {
    target.setDate(target.getDate() + 1);
  }
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${target.getFullYear()}-${pad(target.getMonth() + 1)}-${pad(target.getDate())}T${pad(target.getHours())}:${pad(target.getMinutes())}`;
}

function MonetizationPromptBuilder({ username, notify }: { username: string; notify: (msg: string) => void }) {
  const [niche, setNiche] = useState<'character_toon' | 'living_item' | 'finance_tip'>(
    username === 'yagi_bbi' ? 'character_toon' : username === 'don.zip_kr' ? 'finance_tip' : 'living_item'
  );
  const [naverMode, setNaverMode] = useState<'affiliate' | 'info' | 'sponsored'>('affiliate');
  const [topic, setTopic] = useState('');
  const [autoPublish, setAutoPublish] = useState(['home.pick_kr', 'don.zip_kr', 'yagi_bbi'].includes(username));
  const [alsoNaver, setAlsoNaver] = useState(true);

  const prompt = [
    `대상 인스타그램 계정: @${username}`,
    `선택 분야(niche): ${niche}`,
    `발행 채널: ${alsoNaver ? `인스타그램 + 네이버 블로그(${naverMode} 모드)` : '인스타그램 단독'}`,
    topic.trim() ? `지정 주제/상품: ${topic.trim()}` : '주제: 실시간 한국 트렌드와 과거 고성과 포맷을 결합해 가장 조회수·저장·공유가 잘 터질 주제로 자동 선정',
    '',
    '다음 순서대로 Studio MCP 도구를 호출해 실행해 줘:',
    `1. get_account_growth_brief(account="${username}")를 호출해 기존 게시물 성과(저장·공유 상위 패턴)와 최근 다룬 주제를 확인해서 중복을 피해 줘.`,
    '2. get_korean_trends()를 호출해 오늘 한국에서 관심이 집중된 키워드 중 우리 분야에 자연스럽게 녹일 수 있는 요소가 있는지 확인해 줘.',
    `3. get_writing_guidelines(niche="${niche}", channel="${alsoNaver ? 'both' : 'instagram'}", naver_mode="${naverMode}")를 호출해 2026 알고리즘 최적화 규칙을 정확히 적용해 줘.`,
    '4. 첫 장에서 스크롤을 멈추게 하는 강력한 후킹과 슬라이드별 정보 밀도를 높인 캐러셀 이미지(4~7장, 4:5 비율)를 순서대로 생성해 줘.',
    autoPublish
      ? `5. 완성된 캡션과 이미지로 save_studio_image_draft(account="${username}", auto_publish=true, ...)를 호출해 줘. 빈칸이나 임시 문구는 남기지 말고 피드와 릴스의 실제 등록 상태를 알려 줘.`
      : `5. save_studio_image_draft(account="${username}", auto_publish=false, ...)로 초안함에만 저장해 줘.`,
    ...(alsoNaver ? ['6. 같은 주제를 검색 유입에 최적화된 네이버 블로그 원고로 확장 작성해서 save_naver_blog_draft(...)로 네이버 블로그 초안함에도 함께 저장해 줘.'] : []),
  ].join('\n');

  return <section className="panel studio-panel">
    <div className="studio-toolbar">
      <div><h2>수익화 원클릭 프롬프트 생성기 · @{username}</h2>
        <p>ChatGPT Work에 붙여넣어 콘텐츠를 만들고 선택한 방식으로 전송하세요.</p></div>
      <button type="button" className="button primary" onClick={() => {
        void navigator.clipboard.writeText(prompt).then(() => notify('ChatGPT Work 실행 프롬프트를 복사했습니다. Work 채팅창에 그대로 붙여넣으세요.'));
      }}><Copy size={16} /> 프롬프트 원클릭 복사</button>
    </div>
    <div className="studio-form">
      <label className="checkbox span-all"><input type="checkbox" checked={autoPublish}
        onChange={event => setAutoPublish(event.target.checked)} /> @{username}에 검수 없이 자동 게시 요청</label>
      <label>콘텐츠 분야
        <select value={niche} onChange={e => setNiche(e.target.value as typeof niche)}>
          <option value="character_toon">캐릭터 공감툰</option>
          <option value="living_item">살림·자취 꿀템 (쿠팡/브랜드커넥트 제휴 전환형)</option>
          <option value="finance_tip">재테크·지원금·직장인 꿀팁</option>
        </select>
      </label>
      <label>네이버 블로그 동시 생성
        <select value={alsoNaver ? naverMode : 'none'} onChange={e => {
          if (e.target.value === 'none') setAlsoNaver(false);
          else { setAlsoNaver(true); setNaverMode(e.target.value as typeof naverMode); }
        }}>
          <option value="affiliate">동시 생성 · 제휴 수익형 (대가성 문구 포함)</option>
          <option value="info">동시 생성 · 정보성 SEO (신뢰·검색 노출 쌓기용)</option>
          <option value="sponsored">동시 생성 · 협찬/체험단 원고</option>
          <option value="none">인스타그램만 생성</option>
        </select>
      </label>
      <label className="span-all">오늘 다룰 주제 또는 제휴 상품명 (비워 두면 실시간 트렌드 + 과거 고성과 주제로 자동 기획)
        <input value={topic} maxLength={200} placeholder="예: 다이소 3천 원 주방 꿀템 4가지 / 청년 월세 지원금 / 월요일 출근 공감"
          onChange={e => setTopic(e.target.value)} />
      </label>
    </div>
  </section>;
}

function RunView({ root, run, working, act }: {
  root:string; run:Detail; working:boolean; act:(name:string,body?:object,reportError?:(message:string)=>void)=>void;
}) {
  const [edited, setEdited] = useState(run.plan);
  const [workCaption, setWorkCaption] = useState(run.plan?.caption ?? '');
  const [schedule, setSchedule] = useState('');
  const [publishError, setPublishError] = useState('');
  const [mediaId, setMediaId] = useState('');
  const [acknowledged, setAcknowledged] = useState(false);
  const [pages, setPages] = useState<number[]>([]);
  const canRevise = ['APPROVE_MEDIA','REVIEW_REQUIRED','APPROVE_PUBLISH'].includes(run.state);
  const canCancel = !run.media_id && ['WORK_DRAFT','PLAN','APPROVE_PLAN','RENDER','APPROVE_MEDIA','REVIEW','REVIEW_REQUIRED','APPROVE_PUBLISH','QUEUE_PUBLISH','WAIT_CONTAINER','FAILED'].includes(run.state);
  const workDraft = run.state === 'WORK_DRAFT';
  const canPublish = workDraft || ['APPROVE_PUBLISH','REVIEW_REQUIRED'].includes(run.state);
  const publishNow = run.events.some(event => event.detail === 'publish_now_requested');
  const status = publishNow && run.state === 'QUEUE_PUBLISH' ? '즉시 게시 대기' : states[run.state] ?? run.state;
  const revising = (index:number) => setPages(previous => previous.includes(index) ? previous.filter(page => page !== index) : [...previous,index]);
  return <article className="studio-stack">
    <div className="panel studio-panel studio-toolbar">
      <div><h2>{run.plan?.title ?? formats[run.format]}</h2><p>{status}</p>
        {run.error_code && <p className="notice" role="status">{faults[run.error_code] ?? run.error_code}</p>}</div>
      <div className="studio-actions">
        {run.state === 'FAILED' && <button type="button" className="button primary" disabled={working} onClick={() => act('retry')}>재시도</button>}
        {canCancel && <button type="button" className="button subtle" disabled={working} onClick={() => act('cancel')}>작업 취소</button>}
      </div>
    </div>
    {run.source === 'WORK' && run.plan && <section className="panel studio-panel">
      <h3>캡션 확인 및 내 한 줄 코멘트 추가</h3>
      {workDraft ? <div className="studio-form">
        <label className="span-all">AI 티를 없애고 전환율을 높이기 위해 [내 한 줄 코멘트/실사용 평]이나 프로필 링크 안내를 다듬어 저장하세요.
          <textarea rows={7} maxLength={2200} value={workCaption} onChange={e => setWorkCaption(e.target.value)} />
        </label>
        <div className="studio-actions">
          <button type="button" className="button subtle" disabled={working || !workCaption.trim() || workCaption === run.plan.caption}
            onClick={() => act('update-caption', { caption: workCaption })}><Save size={16} /> 캡션 수정 저장</button>
        </div>
      </div> : <p>{run.plan.caption}</p>}
    </section>}
    {run.source !== 'WORK' && run.plan && <section className="panel studio-panel">
      <h3>기획안</h3>
      {run.state === 'APPROVE_PLAN' && edited ? <form className="studio-form" onSubmit={event => {
        event.preventDefault(); act('approve-plan',{plan:edited});
      }}>
        {([['title','제목'],['topic','주제'],['hook','훅'],['cta','CTA']] as const).map(([key,label]) => <label key={key}>{label}
          <input value={edited[key]} onChange={event => setEdited({...edited,[key]:event.target.value})}/></label>)}
        <label className="span-all">캡션<textarea value={edited.caption} onChange={event => setEdited({...edited,caption:event.target.value})}/></label>
        <label className="span-all">해시태그<input value={edited.hashtags.join(' ')} onChange={event => setEdited({...edited,hashtags:event.target.value.split(' ')})} /></label>
        {edited.scenes.map((scene,index) => <fieldset key={index} className="span-all">
          <legend>장면 {index+1}</legend>
          {([['visual','그림 지시'],['script','대사']] as const).map(([key,label]) => <label key={key}>{label}<textarea value={scene[key]} onChange={event =>
            setEdited({...edited,scenes:edited.scenes.map((item,i) => i === index ? {...item,[key]:event.target.value} : item)})}/></label>)}
          <label>노출 시간(초)<input type="number" min={2} max={12} value={scene.seconds} onChange={event =>
            setEdited({...edited,scenes:edited.scenes.map((item,i) => i === index ? {...item,seconds:Number(event.target.value)} : item)})}/></label>
        </fieldset>)}
        <button className="button primary" disabled={working}>기획 승인 및 제작</button>
      </form> : <><p><strong>{run.plan.hook}</strong></p><p>{run.plan.caption}</p><p>{run.plan.cta}</p><p>{run.plan.hashtags.join(' ')}</p>
        <ol className="scene-list">{run.plan.scenes.map((scene,index) => <li key={index}>{scene.script} <small>{scene.seconds}초</small></li>)}</ol></>}
      {run.plan.research && <><h4>기획 근거</h4><p>{run.plan.research}</p></>}
      {!!run.plan.sources.length && <><h4>참고 출처</h4><ul>{run.plan.sources.map((source,index) => <li key={index}>{source}</li>)}</ul></>}
    </section>}
    {!!run.assets?.length && <section className="panel studio-panel">
      <h3>{run.source === 'WORK' ? (run.format === 'REEL' ? '릴스 영상 미리보기' : '이미지 미리보기') : '제작 결과'}</h3>
      <div className="studio-assets">{run.assets.map(file => {
        const url = root + '/runs/' + run.id + '/assets/' + file;
        const page = Number(file.match(/^page-(\d+)\.jpg$/)?.[1]);
        return <div key={file}><div className={'studio-preview' + (file.endsWith('.mp4') ? ' studio-reel' : '')}>
          {file.endsWith('.mp4') ? <video src={'/api'+url} controls playsInline preload="metadata" />
            : <img src={'/api'+url} alt={file} loading="lazy" />}
        </div><div className="studio-actions">
          <a href={'/api'+url} download={file}>다운로드</a>
          {canRevise && page > 0 && <label className="checkbox"><input type="checkbox" checked={pages.includes(page)} onChange={() => revising(page)} />재생성</label>}
        </div></div>;
      })}</div>
      {run.source === 'WORK' && <WorkDownloadLinks url={root + '/runs/' + run.id + '/download-links'} />}
      <div className="studio-actions">
        {canRevise && <button type="button" className="button subtle" disabled={working || !pages.length} onClick={() => act('revise',{pages})}>선택한 페이지 재생성</button>}
        {run.state === 'APPROVE_MEDIA' && <button type="button" className="button primary" disabled={working} onClick={() => act('approve-media')}>소재 승인 및 검수</button>}
      </div>
    </section>}
    {run.review && <section className="panel studio-panel"><h3>품질 검수 · {run.review.passed ? '통과' : '검토 필요'}</h3>
      <ul>{run.review.issues.map((issue,index) => <li key={index}>{issue}</li>)}</ul>
      {!!run.review.revisePages.length && <p>추천 수정 페이지 {run.review.revisePages.join(', ')}</p>}
    </section>}
    {canPublish && <form className="panel studio-panel studio-form" onSubmit={event => {
      event.preventDefault();
      const publishAt = schedule ? new Date(schedule) : null;
      const now = Date.now();
      if (publishAt && (!Number.isFinite(publishAt.getTime()) || publishAt.getTime() > now + 90 * 24 * 60 * 60 * 1000)) {
        setPublishError(faults.invalid_publish_time);
        return;
      }
      if (publishAt && (workDraft ? publishAt.getTime() <= now : publishAt.getTime() < now - 60000)) {
        setPublishError('선택한 예약 시간이 지났습니다. 현재 시간보다 뒤로 다시 선택해 주세요.');
        return;
      }
      setPublishError('');
      act('approve-publish', {publishAt:publishAt?.toISOString() ?? null, acknowledgeReview:acknowledged}, setPublishError);
    }}>
      <h3 className="span-all">{run.format === 'THUMBNAIL' ? '다운로드용 썸네일 확정' : 'Instagram 발행 승인'}</h3>
      {run.format !== 'THUMBNAIL' && <>
        <label>예약 일시 (내 기기 시간)
          <input type="datetime-local" required={workDraft} value={schedule} disabled={working}
            aria-describedby={publishError ? 'publish-error' : undefined}
            onChange={event => { setSchedule(event.target.value); setPublishError(''); }} />
        </label>
        <div className="studio-actions span-all">
          <small>도달 피크 시간 원클릭 선택:</small>
          <button type="button" className="button subtle" onClick={() => setSchedule(nextPrimeSlot(8, 0))}>출근길 피크 (08:00)</button>
          <button type="button" className="button subtle" onClick={() => setSchedule(nextPrimeSlot(12, 20))}>점심 피크 (12:20)</button>
          <button type="button" className="button subtle" onClick={() => setSchedule(nextPrimeSlot(20, 30))}>야간 최고 피크 (20:30)</button>
        </div>
      </>}
      {run.state === 'REVIEW_REQUIRED' && <label className="checkbox span-all"><input type="checkbox" checked={acknowledged}
        onChange={event => setAcknowledged(event.target.checked)} />검수 결과를 직접 확인했습니다.</label>}
      {publishError && <p id="publish-error" className="notice span-all" role="alert">{publishError}</p>}
      <button className="button primary" disabled={working || (workDraft && !schedule) || (run.state === 'REVIEW_REQUIRED' && !acknowledged)}>
        {run.format === 'THUMBNAIL' ? '제작 완료' : (workDraft || schedule) ? '최종 승인 및 예약' : '지금 게시 승인'}
      </button>
      {workDraft && <button type="button" className="button subtle" disabled={working} onClick={() => {
        if (!window.confirm('이 초안을 연결된 Instagram 계정에 지금 게시할까요?')) return;
        setPublishError('');
        act('publish-now', {}, setPublishError);
      }}>지금 게시</button>}
    </form>}
    {(run.publish_at || run.published_at || run.state === 'QUEUE_PUBLISH') &&
      <PublicationSummary root={root} run={run} publishNow={publishNow} status={status} />}
    {run.state === 'PUBLISH_UNCERTAIN' && <form className="panel studio-panel studio-form" onSubmit={event => {
      event.preventDefault(); act('reconcile',{mediaId});
    }}><label>실제로 게시된 Instagram 미디어 ID<input required inputMode="numeric" pattern="[0-9]+" value={mediaId} onChange={event => setMediaId(event.target.value)} /></label>
      <button className="button subtle" disabled={working}>게시 결과 확인</button>
      <button type="button" className="button subtle" disabled={working} onClick={() => act('dismiss-unpublished')}>Meta 실패·만료 확인 후 종료</button></form>}
    {!!run.snapshots.length && <section className="panel studio-panel"><h3>게시 후 성과</h3>
      <div className="studio-snapshots">{run.snapshots.map(snapshot => <div key={snapshot.age_hours}><h4>{snapshot.age_hours === 168 ? '7일' : snapshot.age_hours + '시간'}</h4>
        <p>{date(snapshot.collected_at)} · 비교 표본 {snapshot.evaluation.comparablePosts}개</p>
        <p>평가 {snapshot.evaluation.score ?? '표본 부족'} · 가중치 적용 {snapshot.evaluation.configuredWeightCoverage}%</p>
        <dl>{Object.entries(snapshot.metrics).map(([key,metric]) => <div key={key}><dt>{metricNames[key] ?? key}</dt>
          <dd>{metric.status === 'available' ? metric.value : metric.status === 'unsupported' ? '미지원' : '값 없음'}</dd></div>)}</dl>
      </div>)}</div>
    </section>}
    {run.feedback && <section className="panel studio-panel"><h3>다음 콘텐츠 피드백</h3><p>{run.feedback.summary}</p>
      {([['keep','유지할 점'],['experiments','다음 실험'],['caveats','해석 범위']] as const).map(([key,label]) => <div key={key}>
        <h4>{label}</h4><ul>{run.feedback?.[key].map((item,index) => <li key={index}>{item}</li>)}</ul></div>)}
    </section>}
    <details className="panel studio-panel"><summary>실행 기록</summary>
      {!!run.events.length && <p>상태가 바뀐 시각 (한국 시간)</p>}
      <ul className="studio-list">{run.events.map((event,index) =>
        <li key={index}><span>{event.detail === 'publish_now_requested' ? '즉시 게시 요청' :
          (states[event.state] ?? event.state) + (event.detail ? ' · ' + event.detail : '')}</span>
          <time dateTime={event.occurred_at}>{date(event.occurred_at)}</time></li>)}</ul>
    </details>
  </article>;
}
