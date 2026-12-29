// DESIGN §3.1 / plan §5.6: first-load interface fonts <= 350 KB, WOFF2 only, arabic + latin subsets only, no CDN.
import { readFileSync, statSync } from 'node:fs';
import { resolve } from 'node:path';

const root = process.cwd();
const css = readFileSync(resolve(root, 'src/styles/fonts.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const faces = [...css.matchAll(/@font-face\s*{([^}]*)}/g)].map((m) => {
  const body = m[1] as string;
  return {
    family: /font-family:\s*"([^"]+)"/.exec(body)?.[1] as string,
    display: /font-display:\s*(\w+)/.exec(body)?.[1],
    url: /url\("([^"]+)"\)/.exec(body)?.[1] as string,
    format: /format\("([^"]+)"\)/.exec(body)?.[1],
  };
});
const sizeOf = (url: string) => statSync(resolve(root, 'src/styles', url)).size;

describe('fonts.css', () => {
  it('declares the four families of DESIGN §3.1', () => {
    expect(new Set(faces.map((f) => f.family))).toEqual(
      new Set(['IBM Plex Sans Arabic', 'Kufam', 'Noto Naskh Arabic', 'Literata']),
    );
  });
  it('is WOFF2 only, font-display: swap, local files, arabic and latin subsets only', () => {
    for (const f of faces) {
      expect(f.url).toMatch(/\.woff2$/);
      expect(f.url).not.toMatch(/^https?:/);
      expect(f.format).toMatch(/^woff2/);
      expect(f.display).toBe('swap');
      expect(f.url).toMatch(/-(arabic|latin)-/);
      expect(f.url).not.toMatch(/latin-ext|math|symbols/);
    }
    expect(css).not.toMatch(/https?:\/\//);
  });
  it('every referenced font file exists', () => {
    for (const f of faces) expect(sizeOf(f.url), f.url).toBeGreaterThan(1000);
  });
  it('interface and title faces stay within the 350 KB first-load budget', () => {
    const ui = faces.filter((f) => /^(IBM Plex|Kufam)/.test(f.family));
    const total = ui.reduce((sum, f) => sum + sizeOf(f.url), 0);
    expect(total).toBeLessThanOrEqual(350 * 1024);
  });
});
