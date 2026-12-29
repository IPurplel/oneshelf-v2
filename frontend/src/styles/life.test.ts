import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(__dirname, 'life.css'), 'utf8');
const rule = (selector: string) => {
  const start = css.indexOf(`${selector} {`);
  return css.slice(start, css.indexOf('}', start));
};

describe('life.css contract', () => {
  it('.os-press keeps the colour transitions (A3)', () => {
    const r = rule('.os-press');
    expect(r).toMatch(/transition-property:[^;]*transform/);
    for (const p of ['color', 'background-color', 'border-color']) expect(r).toContain(p);
  });

  it('.os-tint falls back to the page colour, not black, without --cover-tint (A5)', () => {
    expect(rule('.os-tint')).toContain('background-color: var(--color-bg)');
    expect(rule('.os-tint')).not.toContain('0 0 0');
    expect(css).toContain('.os-tint[style*="--cover-tint"]');
  });

  it('the fallback entrance is fade only (A4)', () => {
    const r = rule('.os-enter-fade');
    expect(r).toContain('os-fade-in');
    expect(r).not.toContain('rise');
  });

  it('the ribbon is one shape, coloured only by the accent token', () => {
    expect(rule('.os-ribbon')).toContain('clip-path');
    expect(css).toMatch(
      /\.os-ribbon,\s*\.os-ribbon-side \{\s*display: block;\s*background: var\(--color-accent\)/,
    );
  });

  it('a clamped title is clipped inside its column', () => {
    const base = readFileSync(resolve(__dirname, 'base.css'), 'utf8');
    expect(base).toContain('match-parent');
    expect(base).not.toContain('overflow: visible');
  });
});
