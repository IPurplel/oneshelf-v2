import { uuid } from './uuid';

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe('uuid', () => {
  afterEach(() => {
    delete (globalThis.crypto as { randomUUID?: unknown }).randomUUID;
  });

  it('returns a v4 UUID', () => {
    expect(uuid()).toMatch(UUID_V4);
  });

  it('works on plain http over the LAN, where crypto.randomUUID is missing', () => {
    // Browsers expose randomUUID only in secure contexts (https or localhost); the
    // home server is served over http://192.168.x.x, so it is undefined there.
    Object.defineProperty(globalThis.crypto, 'randomUUID', { value: undefined, configurable: true });
    const a = uuid();
    const b = uuid();
    expect(a).toMatch(UUID_V4);
    expect(a).not.toBe(b);
  });
});
