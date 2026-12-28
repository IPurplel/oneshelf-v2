// DESIGN.md §13 token test [DS-PATTERN-056]: parses tokens.css and checks presence per theme, WCAG contrast
// of every pair listed in §4, the reduced-motion block and the Arabic type sizes.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/styles/tokens.css'), 'utf8').replace(
  /\/\*[\s\S]*?\*\//g,
  '',
);

interface Block {
  selector: string;
  vars: Record<string, string>;
}

/** Tiny brace parser: flattens nested at-rules into "outer > inner" selectors. */
function parse(source: string): Block[] {
  const blocks: Block[] = [];
  const walk = (text: string, prefix: string) => {
    let i = 0;
    while (i < text.length) {
      const open = text.indexOf('{', i);
      if (open === -1) break;
      const selector = text.slice(i, open).trim().replace(/\s+/g, ' ');
      let depth = 1;
      let j = open + 1;
      while (depth > 0 && j < text.length) {
        if (text[j] === '{') depth++;
        else if (text[j] === '}') depth--;
        j++;
      }
      const body = text.slice(open + 1, j - 1);
      const full = prefix ? `${prefix} > ${selector}` : selector;
      if (body.includes('{')) walk(body, full);
      else {
        const vars: Record<string, string> = {};
        for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g))
          vars[m[1] as string] = (m[2] as string).trim();
        blocks.push({ selector: full, vars });
      }
      i = j;
    }
  };
  walk(source, '');
  return blocks;
}

const blocks = parse(css);
const merged = (selector: string): Record<string, string> =>
  Object.assign({}, ...blocks.filter((b) => b.selector === selector).map((b) => b.vars));

const LIGHT = merged('@theme static');
const DARK = merged('[data-theme="dark"]');
const READING = {
  light: LIGHT,
  sepia: merged('[data-reading-theme="sepia"]'),
  dark: merged('[data-reading-theme="dark"]'),
} as const;

const SEMANTIC = [
  'bg',
  'surface',
  'surface-sunk',
  'text',
  'text-muted',
  'border',
  'border-strong',
  'accent',
  'on-accent',
  'focus',
  'success',
  'warning',
  'danger',
  'scrim',
  'progress-track',
].map((n) => `--color-${n}`);
const READING_TOKENS = ['bg', 'text', 'muted', 'link', 'highlight'].map((n) => `--color-reading-${n}`);

function rgb(hex: string): [number, number, number] {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`not a #rrggbb colour: ${hex}`);
  const n = Number.parseInt(m[1] as string, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}
const px = (v: string): number => (v.endsWith('rem') ? Number.parseFloat(v) * 16 : Number.parseFloat(v));

describe('tokens.css presence', () => {
  it.each(SEMANTIC)('%s exists in light and dark', (name) => {
    expect(LIGHT[name], `light ${name}`).toBeTruthy();
    expect(DARK[name], `dark ${name}`).toBeTruthy();
  });

  it.each(READING_TOKENS)('%s exists in all three reading themes', (name) => {
    for (const [theme, vars] of Object.entries(READING)) expect(vars[name], `${theme} ${name}`).toBeTruthy();
  });

  it('defines the reader canvas, chrome and six profile colours', () => {
    for (const n of [
      '--color-reader-canvas',
      '--color-reader-chrome-bg',
      '--color-reader-chrome-text',
      '--color-reader-chrome-muted',
      '--color-reader-chrome-accent',
      '--color-on-profile',
    ]) {
      expect(LIGHT[n], n).toBeTruthy();
    }
    for (const c of ['forest', 'olive', 'clay', 'sky', 'plum', 'sand'])
      expect(LIGHT[`--color-profile-${c}`]).toBeTruthy();
  });

  it('defines spacing, radius, elevation, layers and motion tokens', () => {
    const all = { ...LIGHT, ...merged(':root') };
    for (let i = 1; i <= 8; i++) expect(all[`--space-${i}`], `--space-${i}`).toBeTruthy();
    for (const n of ['cover', 'control', 'sheet', 'round']) expect(all[`--radius-${n}`], n).toBeTruthy();
    expect(all['--elev-overlay']).toBeTruthy();
    expect(DARK['--elev-overlay']).toBeTruthy();
    for (const n of ['sticky', 'nav', 'reader-chrome', 'overlay', 'toast'])
      expect(all[`--layer-${n}`], n).toBeTruthy();
    for (const n of ['fast', 'moderate', 'slow']) expect(all[`--dur-${n}`], n).toBeTruthy();
    for (const n of ['standard', 'enter', 'exit']) expect(all[`--ease-${n}`], n).toBeTruthy();
    expect(all['--font-ui']).toContain('IBM Plex Sans Arabic');
    expect(all['--font-title']).toContain('Kufam');
    expect(all['--font-read']).toContain('Noto Naskh Arabic');
  });
});

describe('contrast (WCAG 2.x)', () => {
  const themes = { light: LIGHT, dark: DARK } as const;
  for (const [name, t] of Object.entries(themes)) {
    const v = (k: string) => t[`--color-${k}`] as string;
    it(`${name}: text on every surface is >= 4.5`, () => {
      for (const bg of ['bg', 'surface', 'surface-sunk', 'fill', 'fill-strong']) {
        expect(contrast(v('text'), v(bg)), `text/${bg}`).toBeGreaterThanOrEqual(4.5);
        expect(contrast(v('text-muted'), v(bg)), `muted/${bg}`).toBeGreaterThanOrEqual(4.5);
        expect(contrast(v('accent'), v(bg)), `accent/${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    });
    it(`${name}: on-accent, status colours and boundaries`, () => {
      expect(contrast(v('on-accent'), v('accent'))).toBeGreaterThanOrEqual(4.5);
      for (const s of ['success', 'warning', 'danger'])
        expect(contrast(v(s), v('bg')), s).toBeGreaterThanOrEqual(4.5);
      expect(contrast(v('border-strong'), v('bg'))).toBeGreaterThanOrEqual(3);
      expect(contrast(v('border-strong'), v('surface'))).toBeGreaterThanOrEqual(3);
      expect(contrast(v('focus'), v('bg'))).toBeGreaterThanOrEqual(3);
      expect(contrast(v('accent'), v('bg'))).toBeGreaterThanOrEqual(3);
    });
  }

  it('matches the ratios documented in DESIGN.md §4.1 (to 0.05)', () => {
    expect(contrast(LIGHT['--color-text'] as string, LIGHT['--color-bg'] as string)).toBeCloseTo(14.09, 1);
    expect(contrast(DARK['--color-text'] as string, DARK['--color-bg'] as string)).toBeCloseTo(14.33, 1);
    expect(contrast(LIGHT['--color-accent'] as string, LIGHT['--color-bg'] as string)).toBeCloseTo(6.38, 1);
  });

  for (const [name, t] of Object.entries(READING)) {
    it(`reading theme ${name}: text, muted and link on the page >= 4.5`, () => {
      const bg = t['--color-reading-bg'] as string;
      for (const k of ['text', 'muted', 'link']) {
        expect(contrast(t[`--color-reading-${k}`] as string, bg), k).toBeGreaterThanOrEqual(4.5);
      }
    });
  }

  // phase 5 (DESIGN §4.2): one highlight style; text and links stay readable on it, and the mark is never colour
  // alone (the reader adds an underline in --color-reading-muted).
  for (const [name, t] of Object.entries(READING)) {
    it(`reading theme ${name}: text and link on the highlight >= 4.5`, () => {
      const mark = t['--color-reading-highlight'] as string;
      for (const k of ['text', 'link']) {
        expect(contrast(t[`--color-reading-${k}`] as string, mark), k).toBeGreaterThanOrEqual(4.5);
      }
    });
  }

  it('reader chrome text, muted and accent on the chrome >= 4.5', () => {
    const bg = LIGHT['--color-reader-chrome-bg'] as string;
    for (const k of ['text', 'muted', 'accent']) {
      expect(contrast(LIGHT[`--color-reader-chrome-${k}`] as string, bg), k).toBeGreaterThanOrEqual(4.5);
    }
  });

  // The stage and its text take their hue from any cover, at fixed lightnesses and capped chromas: check every hue at the
  // cap, as the browser computes it (OKLCH to linear sRGB, clipped).
  const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  const oklch = (l: number, c: number, degrees: number): number => {
    const h = (degrees * Math.PI) / 180;
    const [a, b] = [c * Math.cos(h), c * Math.sin(h)];
    const L = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const M = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const S = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
    const clip = (v: number) => Math.min(1, Math.max(0, v));
    return (
      0.2126 * clip(4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S) +
      0.7152 * clip(-1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S) +
      0.0722 * clip(-0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S)
    );
  };
  it.each([
    ['light', LIGHT],
    ['dark', DARK],
  ] as const)('stage text is readable on every cover colour (%s)', (_name, t) => {
    for (const [k, part] of [
      ['on-stage', 'ink'],
      ['on-stage-muted', 'muted'],
    ]) {
      expect(contrast(t[`--color-${k}`] as string, t['--color-stage'] as string), k).toBeGreaterThanOrEqual(
        7,
      );
      for (let hue = 0; hue < 360; hue += 10) {
        const ground = oklch(Number(t['--stage-lightness']), Number(t['--stage-chroma']), hue);
        const text = oklch(Number(t[`--stage-${part}-lightness`]), Number(t[`--stage-${part}-chroma`]), hue);
        expect(ratio(text, ground), `${k} at ${hue}`).toBeGreaterThanOrEqual(5.5);
      }
    }
  });

  it('profile colours carry the avatar text at >= 4.5', () => {
    for (const c of ['forest', 'olive', 'clay', 'sky', 'plum', 'sand']) {
      expect(
        contrast(LIGHT['--color-on-profile'] as string, LIGHT[`--color-profile-${c}`] as string),
        c,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe('motion and type', () => {
  it('reduced motion sets every --dur-* to <= 0.01ms', () => {
    const reduced = blocks.filter((b) => b.selector.startsWith('@media (prefers-reduced-motion: reduce)'));
    expect(reduced.length).toBeGreaterThan(0);
    const vars = Object.assign({}, ...reduced.map((b) => b.vars)) as Record<string, string>;
    const all = Object.keys({ ...LIGHT, ...merged(':root') }).filter((k) => k.startsWith('--dur-'));
    expect(all.length).toBeGreaterThanOrEqual(3);
    for (const k of all) {
      expect(vars[k], `${k} in reduced block`).toBeDefined();
      expect(Number.parseFloat(vars[k] as string)).toBeLessThanOrEqual(0.01);
    }
  });

  it('Arabic sizes are >= the Latin sizes and >= 13px', () => {
    const ar = merged(':lang(ar)');
    const sizes = Object.keys(LIGHT).filter((k) => /^--text-[a-z0-9-]+$/.test(k) && !k.includes('--line'));
    expect(sizes.length).toBe(8);
    for (const k of sizes) {
      expect(ar[k], `ar ${k}`).toBeDefined();
      expect(px(ar[k] as string), k).toBeGreaterThanOrEqual(px(LIGHT[k] as string));
      expect(px(ar[k] as string), k).toBeGreaterThanOrEqual(13);
    }
    for (const k of sizes) {
      expect(ar[`${k}--line-height`], `ar lh ${k}`).toBeDefined();
      expect(px(ar[`${k}--line-height`] as string)).toBeGreaterThanOrEqual(
        px(LIGHT[`${k}--line-height`] as string),
      );
    }
  });
});
