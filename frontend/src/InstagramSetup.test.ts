import { describe, expect, it } from 'vitest';
import { instagramSetupState } from './InstagramSetup';
import type { Session } from './api';

const empty: Session = { signedIn: false, instagramConfigured: false, instagramCallbackUrl: null, accounts: [] };
const callback = 'https://studio.example/api/oauth/instagram/callback';

describe('Instagram setup status', () => {
  it('suggests a callback on HTTPS and withholds an HTTP callback', () => {
    expect(instagramSetupState(empty, 'https://studio.example'))
      .toEqual({ callbackUrl: callback, otherOrigin: null, ready: false });
    expect(instagramSetupState(empty, 'http://localhost:8080').callbackUrl).toBeNull();
  });

  it('uses the configured callback and only enables OAuth on its origin after server setup', () => {
    const partial = { ...empty, instagramCallbackUrl: callback };
    expect(instagramSetupState(partial, 'https://studio.example').ready).toBe(false);
    const configured = { ...partial, instagramConfigured: true };
    expect(instagramSetupState(configured, 'https://studio.example').ready).toBe(true);
    expect(instagramSetupState(configured, 'https://preview.example'))
      .toEqual({ callbackUrl: callback, otherOrigin: 'https://studio.example', ready: false });
  });
});
