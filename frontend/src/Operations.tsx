import { useEffect, useRef, useState } from 'react';
import { ChevronRight, RefreshCw } from 'lucide-react';
import { api, type Account } from './api';
import { date, formats, states, type Run } from './ContentStudio';

const groups = { attention: '확인 필요', draft: '승인 대기', queue: '예약·진행 중', done: '게시 완료' };
type Group = keyof typeof groups;
type Summary = {
  supported: boolean; clicks: number; links: number; top?: { title: string; clicks: number };
  affiliateLinks?: number; affiliateClicks?: number; coupangSearchConfigured?: boolean;
};
type Result = { account: Account; runs?: Run[] };

function groupOf(run: Run): Group | undefined {
  if (run.published_at) return 'done';
  if (run.state === 'CANCELLED') return;
  if (['FAILED', 'PUBLISH_UNCERTAIN', 'REVIEW_REQUIRED'].includes(run.state)) return 'attention';
  if (run.state === 'WORK_DRAFT' || run.state.startsWith('APPROVE_')) return 'draft';
  return 'queue';
}

export function Operations({ accounts, open, settings, visible }: {
  visible: boolean; accounts: Account[]; open: (account: string, run: string) => void; settings: () => void;
}) {
  const preference = 'studio.alerts.' + (accounts.find(a => a.primaryAccount)?.id ?? accounts[0]?.id);
  const [enabled, setEnabled] = useState(() => {
    try {
      return 'Notification' in window && Notification.permission === 'granted' && localStorage.getItem(preference) === 'on';
    } catch {
      return false;
    }
  });
  const [warning, setWarning] = useState('');
  const previous = useRef(new Map<string, Set<string>>());
  async function toggleAlerts() {
    setWarning('');
    try {
      if (!enabled && (!('Notification' in window) || await Notification.requestPermission() !== 'granted')) {
        setWarning('이 브라우저에서 사이트 알림을 허용해야 합니다.');
        return;
      }
      localStorage.setItem(preference, enabled ? 'off' : 'on');
      setEnabled(!enabled);
    } catch {
      setWarning('브라우저 알림을 설정할 수 없습니다. 사이트 권한을 확인하세요.');
    }
  }
  const [results, setResults] = useState<Result[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [summaries, setSummaries] = useState<Record<string, Summary | null>>({});
  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    for (const account of accounts) {
      api<Summary>('/accounts/' + account.id + '/studio/link-summary', { signal: controller.signal })
        .catch(() => null)
        .then(summary => {
          if (!controller.signal.aborted) setSummaries(previous => ({ ...previous, [account.id]: summary }));
        });
    }
    return () => controller.abort();
  }, [accounts, refresh, visible]);

  const [busy, setBusy] = useState(true);
  const [group, setGroup] = useState<Group>();
  const [accountId, setAccountId] = useState('');
  const [limit, setLimit] = useState(6);

  useEffect(() => {
    if (!visible && !enabled) return;
    let timer: number;
    const controller = new AbortController();
    const { signal } = controller;
    async function load() {
      setBusy(true);
      const next = await Promise.all(accounts.map(async (account): Promise<Result> => {
        try {
          const runs = await api<Run[]>('/accounts/' + account.id + '/studio/runs', { signal });
          return { account, runs };
        } catch {
          return { account };
        }
      }));
      if (signal.aborted) return;
      setResults(next);
      setBusy(false);
      timer = window.setTimeout(load, 30000);
    }
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [accounts, refresh, visible, enabled]);

  useEffect(() => {
    for (const { account, runs } of results) {
      if (!runs) continue;
      const issues = runs.filter(run => groupOf(run) === 'attention');
      const seen = previous.current.get(account.id);
      const key = (run: Run) => run.id + ':' + run.state;
      previous.current.set(account.id, new Set(issues.map(key)));
      if (!enabled || !seen) continue;
      const added = issues.filter(run => !seen.has(key(run)));
      if (!added.length) continue;
      try {
        const alert = new Notification('@' + account.username + ' · 확인 필요 ' + added.length + '건', {
          body: states[added[0].state] + ' · Studio에서 작업을 확인하세요.',
          tag: 'studio-' + account.id,
        });
        alert.onclick = () => { window.focus(); open(account.id, added[0].id); alert.close(); };
      } catch {
        setEnabled(false);
        setWarning('이 브라우저에서는 알림을 표시할 수 없어요.');
      }
    }
  }, [results, enabled, open]);

  if (!visible) return null;
  if (!accounts.length) return <section className="panel empty operations">
    <button className="button primary" onClick={settings}>첫 Instagram 계정 연결</button>
  </section>;
  const scoped = results.filter(item => !accountId || item.account.id === accountId);
  const entries = scoped.flatMap(({ account, runs }) =>
    (runs ?? []).map(run => ({ account, run, bucket: groupOf(run) })));
  const keys = Object.keys(groups) as Group[];
  const active = group ?? keys.find(key => entries.some(entry => entry.bucket === key)) ?? 'queue';
  const rows = entries.filter(entry => entry.bucket === active);
  const timestamp = (run: Run) => new Date(run.published_at ?? run.publish_at ?? run.created_at).getTime();
  rows.sort((a, b) => active === 'queue' ? timestamp(a.run) - timestamp(b.run) : timestamp(b.run) - timestamp(a.run));
  const missing = scoped.filter(entry => !entry.runs).map(entry => '@' + entry.account.username);
  const expired = accounts.filter(account => account.needsReconnect);
  return <section className="panel operations" aria-label="Instagram 작업 현황">
    <div className="studio-toolbar">
      <h2>Instagram 작업 현황</h2>
      <div className="studio-actions">
        <button className="button subtle" aria-pressed={enabled} onClick={toggleAlerts}>
          {enabled ? '예외 알림 끄기' : '예외 알림 켜기'}
        </button>
        <select aria-label="조회 계정" value={accountId} onChange={event => {
          setAccountId(event.target.value); setGroup(undefined); setLimit(6);
        }}>
          <option value="">전체 계정</option>
          {accounts.map(account => <option key={account.id} value={account.id}>@{account.username}</option>)}
        </select>
        <button className="button subtle" aria-label="현황 새로고침" disabled={busy} onClick={() => setRefresh(refresh + 1)}>
          <RefreshCw size={16} />
        </button>
      </div>
    </div>
    {warning && <p className="notice" role="alert">{warning}</p>}
    {enabled && <p className="operations-note">Studio 탭이 열려 있는 동안 새 실패·발행 미확인·검토 요청만 알립니다.</p>}
    {!!expired.length && <button className="button subtle" onClick={settings}>
      {expired.map(account => '@' + account.username).join(', ')} 재연결하기
    </button>}
    {!!missing.length && <p className="notice" role="alert">{missing.join(', ')} 조회 실패 · 해당 계정은 집계에서 제외했어요.</p>}
    {scoped.some(item => item.runs) ? <>
      <div className="filters">
        {keys.map(key => <button key={key} aria-pressed={active === key}
          onClick={() => { setGroup(key); setLimit(6); }}>
          {groups[key]} <b>{entries.filter(entry => entry.bucket === key).length}</b>
        </button>)}
      </div>
      {!rows.length && <p>이 상태의 작업이 없습니다.</p>}
      {rows.slice(0, limit).map(({ account, run }) =>
        <button className="operation-row" key={run.id} onClick={() => open(account.id, run.id)}>
          <span>@{account.username}</span>
          <strong>{run.title || formats[run.format] || run.format}</strong>
          <span>{run.published_at ? '게시 완료' : states[run.state] ?? run.state}
            <small>{run.published_at ? '게시' : run.publish_at ? '예정' : '생성'} {date(run.published_at ?? run.publish_at ?? run.created_at)}</small>
          </span>
          <ChevronRight size={17} />
        </button>)}
      {rows.length > limit && <button className="button subtle" onClick={() => setLimit(limit + 6)}>더 보기</button>}
      <p className="operations-note">한국 시간 · 계정별 최근 작업 40건과 진행 중인 작업, 미승인 초안 기준</p>
    </> : busy && <p role="status">작업을 불러오는 중…</p>}
    <h3>프로필 링크 성과</h3>
    <div className="channel-grid">
      {accounts.filter(account => !accountId || account.id === accountId).map(account => {
        const summary = summaries[account.id];
        return <div className="link-summary" key={account.id}>
          <strong>@{account.username}</strong>
          {summary === undefined ? <p>조회 중…</p> : !summary ? <p>조회 실패 · 새로고침해 주세요.</p>
            : !summary.supported ? <p>링크 허브 미연결</p> : <>
              <p>링크 {summary.links}개 · 누적 클릭 <b>{summary.clicks.toLocaleString('ko-KR')}회</b></p>
              {summary.affiliateLinks !== undefined && summary.affiliateClicks !== undefined &&
                <p>제휴 링크 {summary.affiliateLinks}개 · 클릭 {summary.affiliateClicks.toLocaleString('ko-KR')}회</p>}
              {summary.top && <small>최다 클릭 · {summary.top.title} ({summary.top.clicks}회)</small>}
            </>}
        </div>;
      })}
    </div>
    {Object.values(summaries).some(s => s?.coupangSearchConfigured !== undefined) &&
      <p className="operations-note">{Object.values(summaries).some(s => s?.coupangSearchConfigured)
        ? '쿠팡 상품 검색 키 설정됨 · 실제 검색 권한은 상품 조회 시 확인합니다.'
        : '쿠팡 상품 검색 키 미설정 · 직접 발급한 파트너스 링크는 사용할 수 있어요.'}</p>}
    <p className="operations-note">제휴 클릭은 전체 클릭에 포함돼요. 현재 등록된 링크 기준이며 주문과 수수료는 제휴사 정산 내역에서 확인하세요.</p>
  </section>;
}
