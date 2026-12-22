import { getClientId, getClientLabel } from './clientId';

describe('getClientId', () => {
  it('creates a UUID once and persists it', () => {
    const first = getClientId();
    expect(first).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
    expect(localStorage.getItem('oneshelf.client_id')).toBe(first);
    expect(getClientId()).toBe(first);
  });
  it('reuses a stored id', () => {
    localStorage.setItem('oneshelf.client_id', 'stored-id');
    expect(getClientId()).toBe('stored-id');
  });
  it('works over plain http, where crypto.randomUUID is missing', () => {
    localStorage.clear();
    Object.defineProperty(globalThis.crypto, 'randomUUID', { value: undefined, configurable: true });
    try {
      expect(getClientId()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
    } finally {
      delete (globalThis.crypto as { randomUUID?: unknown }).randomUUID;
    }
  });
  it('stays within the 64 character server limit', () => {
    expect(getClientId().length).toBeLessThanOrEqual(64);
  });
});

describe('getClientLabel', () => {
  const ua = (value: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(value);
  afterEach(() => vi.restoreAllMocks());

  it('says Phone for a phone user agent', () => {
    ua('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Mobile Safari/537.36');
    expect(getClientLabel()).toBe('Phone');
  });
  it('says Tablet for an iPad', () => {
    ua('Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148');
    expect(getClientLabel()).toBe('Tablet');
  });
  it('says Desktop otherwise and stays within 40 characters', () => {
    ua('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130 Safari/537.36');
    expect(getClientLabel()).toBe('Desktop');
    expect(getClientLabel().length).toBeLessThanOrEqual(40);
  });
});
