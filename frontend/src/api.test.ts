import { describe, expect, it } from 'vitest';
import { instagramLink, mediaLink, nextPage } from './api';

describe('Instagram API response handling', () => {
  it('merges cursor pages without repeating posts', () => {
    const post = { id: '1', media_type: 'IMAGE' };
    const reel = { id: '2', media_type: 'VIDEO' };
    expect(nextPage([post], [{ ...post, caption: 'updated' }, reel])).toEqual([{ ...post, caption: 'updated' }, reel]);
  });

  it('only renders HTTPS media and genuine Instagram permalinks', () => {
    expect(mediaLink('javascript:alert(1)')).toBeUndefined();
    expect(mediaLink('https://cdn.example/image.png')).toBe('https://cdn.example/image.png');
    expect(instagramLink('https://instagram.com.example/p/1')).toBeUndefined();
    expect(instagramLink('https://www.instagram.com/p/1')).toBe('https://www.instagram.com/p/1');
  });
});
