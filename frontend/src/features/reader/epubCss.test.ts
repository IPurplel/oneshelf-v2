import { describe, expect, it } from 'vitest';
import { buildReadingCss } from './epubCss';

const colors = { bg: 'c-bg', text: 'c-text', muted: 'c-muted', link: 'c-link' };
const fonts = { read: 'READ', ui: 'UI' };
const base = { scale: 1, lineHeight: 1.6, font: 'serif' as const, rtl: false, colors, fonts, fontFaces: '' };

describe('buildReadingCss', () => {
  it('takes colours from the reading tokens passed in, never literals', () => {
    const css = buildReadingCss(base);
    expect(css).toContain('--os-bg:c-bg');
    expect(css).toContain('color:var(--os-text)');
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(/i);
  });
  it('Latin: 18px x scale, measure 66ch, line height as set', () => {
    const css = buildReadingCss({ ...base, scale: 1.5 });
    expect(css).toContain('font-size:27px');
    expect(css).toContain('max-width:66ch');
    expect(css).toContain('line-height:1.6');
  });
  it('Arabic: 20px, 34em measure, line height + 0.3 (DESIGN §3.3)', () => {
    const css = buildReadingCss({ ...base, rtl: true });
    expect(css).toContain('font-size:20px');
    expect(css).toContain('max-width:34em');
    expect(css).toContain('line-height:1.9');
  });
  it('serif uses the reading face, sans the interface face', () => {
    expect(buildReadingCss(base)).toContain('font-family:READ');
    expect(buildReadingCss({ ...base, font: 'sans' })).toContain('font-family:UI');
  });
  it('images fit, paragraphs indent, text aligns to start', () => {
    const css = buildReadingCss(base);
    expect(css).toContain('max-width:100%');
    expect(css).toContain('text-indent:1.5em');
    expect(css).toContain('text-align:start');
  });
  it('dark: pictures get a light backing, or black line art on a transparent ground disappears', () => {
    expect(buildReadingCss({ ...base, dark: true })).toContain('img,svg{background:var(--os-text)}');
    expect(buildReadingCss(base)).not.toContain('img,svg{background');
  });
  it('carries the copied font faces', () => {
    expect(buildReadingCss({ ...base, fontFaces: '@font-face{x}' })).toContain('@font-face{x}');
  });
});

describe('buildReadingCss measure', () => {
  it('wide: 52em Arabic, 104ch Latin; normal stays 34em / 66ch', () => {
    expect(buildReadingCss({ ...base, rtl: true, measure: 'wide' })).toContain('max-width:52em');
    expect(buildReadingCss({ ...base, measure: 'wide' })).toContain('max-width:104ch');
    expect(buildReadingCss({ ...base, measure: 'normal' })).toContain('max-width:66ch');
  });
});
