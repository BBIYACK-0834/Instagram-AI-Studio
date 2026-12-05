export type Account = {
  id: string; username: string; expiresAt: string | null; needsReconnect: boolean; primaryAccount: boolean;
};
export type Session = {
  signedIn: boolean; instagramConfigured: boolean; instagramCallbackUrl: string | null;
  instagramLoginMode?: 'instagram' | 'unified'; accounts: Account[];
};
export type Profile = {
  username: string; name?: string; followers_count?: number; follows_count?: number;
  media_count?: number; profile_picture_url?: string;
};
export type Media = {
  id: string; caption?: string; media_type: string; media_product_type?: string;
  media_url?: string; thumbnail_url?: string; permalink?: string; timestamp?: string;
};
export type Page = { items: Media[]; nextCursor: string | null };
export type Insights = Record<string, {
  value: number | null; status: 'available' | 'unavailable' | 'unsupported';
}>;
export type PerformanceReport = {
  mediaId: string; fetchedAt: string | null; currentMetrics: Insights | null; currentError: string | null;
  studioPublished: boolean; snapshots: { ageHours: number; collectedAt: string; metrics: Insights }[];
};

const messages: Record<string, string> = {
  meta_not_configured: '서버에 Meta 앱 정보와 HTTPS 콜백 주소를 설정해 주세요.',
  meta_oauth_credentials_invalid: 'Meta가 앱 시크릿을 거부했습니다. Meta 앱 설정 → 기본에서 앱 ID와 앱 시크릿을 함께 확인해 주세요.',
  meta_oauth_redirect_invalid: 'Meta가 로그인 콜백 주소를 거부했습니다. Meta의 Redirect URL과 Studio의 OAuth 콜백 주소가 같은지 확인해 주세요.',
  oauth_denied: 'Instagram 연결이 취소되었거나 권한이 거부되었습니다.',
  oauth_state_invalid: '로그인 요청이 만료되었거나 현재 브라우저에서 시작한 요청이 아닙니다. 다시 시작해 주세요.',
  instagram_permission_missing: 'Meta 앱의 권한이나 계정에 부여된 접근 수준을 확인해 주세요.',
  instagram_reconnect_required: 'Instagram 인증이 만료되었거나 취소되었습니다. 계정을 다시 연결해 주세요.',
  instagram_rate_limited: 'Instagram API 요청 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.',
  wrong_instagram_account: '다시 연결하려는 Instagram 계정으로 로그인해 주세요.',
  instagram_no_shared_account: 'Meta에서 비즈니스 포트폴리오와 연결할 Instagram 프로페셔널 계정을 선택해 주세요.',
  instagram_share_one_account: 'Meta의 계정 선택 화면에서 연결할 Instagram 계정 한 개만 선택해 주세요.',
  instagram_already_connected: '이 Instagram 계정은 다른 Studio 사용자에게 연결되어 있습니다.',
  use_primary_instagram: 'Studio에 처음 연결한 대표 Instagram 계정으로 로그인해 주세요.',
  instagram_unreachable: 'Instagram 응답을 받지 못했습니다. 잠시 후 다시 시도해 주세요.',
  instagram_request_failed: 'Instagram이 요청을 처리하지 못했습니다. 앱 설정을 확인한 후 다시 시도해 주세요.',
  media_not_owned: '선택한 Instagram 계정이 작성한 콘텐츠의 인사이트만 조회할 수 있습니다.',
  media_type_unsupported: '이 콘텐츠 유형은 인사이트 조회를 지원하지 않습니다.',
  login_required: 'Studio 세션이 만료되었습니다. 다시 로그인해 주세요.',
};

export function errorMessage(error: unknown): string {
  const code = error instanceof Error ? error.message : String(error);
  return messages[code] ?? '요청을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, {
    ...options,
    credentials: 'same-origin',
    headers: { 'X-Studio-Request': '1', ...options?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error ?? 'studio_error');
  }
  return response.status === 204 ? undefined as T : response.json();
}

export function nextPage(previous: Media[], incoming: Media[]): Media[] {
  const items = new Map(previous.map(item => [item.id, item]));
  incoming.forEach(item => items.set(item.id, item));
  return [...items.values()];
}

export function mediaLink(url: string | undefined): string | undefined {
  if (!url) return undefined;
  try {
    return new URL(url).protocol === 'https:' ? url : undefined;
  } catch {
    return undefined;
  }
}

export function instagramLink(url: string | undefined): string | undefined {
  if (!url) return undefined;
  const href = mediaLink(url);
  if (!href) return undefined;
  const host = new URL(href).hostname;
  return ['instagram.com', 'www.instagram.com'].includes(host) ? href : undefined;
}
