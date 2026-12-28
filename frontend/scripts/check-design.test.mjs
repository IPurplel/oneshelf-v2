// Self-test for check-design.mjs: every banned pattern must fail with its DESIGN.md rule number,
// and a clean fixture must pass. Fixtures are inline so the real src/ tree is never involved.
import { describe, expect, it } from 'vitest';
import { checkSource } from './check-design.mjs';

const tsx = 'src/features/home/Example.tsx';
const css = 'src/features/home/example.css';
const rules = (file, text) => checkSource(file, text).map((v) => v.rule);

const BANNED = [
  // [description, file, text, expected rule]
  ['the reading face on an interface title', tsx, '<h2 className="font-read text-title-2" />', 'S-16'],
  ['hex colour in a component', tsx, "const c = '#ff0000';", 'DS-ANTI-001'],
  ['short hex colour', tsx, 'const c = "#fff";', 'DS-ANTI-001'],
  ['hex colour in css', css, '.a { color: #1f1a14; }', 'DS-ANTI-001'],
  ['rgb() literal', tsx, "const c = 'rgb(0 0 0 / 50%)';", 'DS-ANTI-001'],
  ['rgba() literal', css, '.a { color: rgba(0,0,0,.5); }', 'DS-ANTI-001'],
  ['hsl() literal', css, '.a { color: hsl(10 20% 30%); }', 'DS-ANTI-001'],
  ['css left:', css, '.a { position: absolute; left: 0; }', 'DS-ANTI-012'],
  ['css right:', css, '.a { right: 4px; }', 'DS-ANTI-012'],
  ['css margin-left', css, '.a { margin-left: 4px; }', 'DS-ANTI-012'],
  ['css padding-right', css, '.a { padding-right: 4px; }', 'DS-ANTI-012'],
  ['css text-align: left', css, '.a { text-align: left; }', 'DS-ANTI-012'],
  ['tailwind ml-', tsx, '<div className="ml-4" />', 'DS-ANTI-012'],
  ['tailwind mr- with variant', tsx, '<div className="md:mr-2" />', 'DS-ANTI-012'],
  ['tailwind pl-', tsx, '<div className="pl-3" />', 'DS-ANTI-012'],
  ['tailwind pr-', tsx, '<div className="pr-3" />', 'DS-ANTI-012'],
  ['tailwind left-', tsx, '<div className="absolute left-0" />', 'DS-ANTI-012'],
  ['tailwind right-', tsx, '<div className="absolute right-0" />', 'DS-ANTI-012'],
  ['tailwind text-left', tsx, '<p className="text-left" />', 'DS-ANTI-012'],
  ['tailwind text-right', tsx, '<p className="text-right" />', 'DS-ANTI-012'],
  ['tailwind rounded-l', tsx, '<p className="rounded-l-sheet" />', 'DS-ANTI-012'],
  ['tailwind rounded-r', tsx, '<p className="rounded-r" />', 'DS-ANTI-012'],
  ['tailwind border-l', tsx, '<p className="border-l" />', 'DS-ANTI-012'],
  ['backdrop-filter css', css, '.a { backdrop-filter: blur(4px); }', 'S-2'],
  ['backdrop-blur utility', tsx, '<div className="backdrop-blur-sm" />', 'S-2'],
  ['linear-gradient()', css, '.a { background: linear-gradient(red, blue); }', 'S-1'],
  ['radial-gradient()', css, '.a { background: radial-gradient(red, blue); }', 'S-1'],
  ['bg-gradient utility', tsx, '<div className="bg-gradient-to-r" />', 'S-1'],
  ['bg-linear utility (Tailwind 4)', tsx, '<div className="bg-linear-to-r" />', 'S-1'],
  ['gradient text', tsx, '<h1 className="bg-clip-text" />', 'S-1'],
  ['uppercase', tsx, '<span className="uppercase" />', 'S-11'],
  ['tracking utility', tsx, '<span className="tracking-wide" />', 'S-11'],
  ['letter-spacing', css, '.a { letter-spacing: 0.1em; }', 'S-11'],
  ['text-transform', css, '.a { text-transform: uppercase; }', 'S-11'],
  ['emoji in a component', tsx, "const x = 'Add ✨';", 'S-3'],
  ['emoji in a ts file', 'src/lib/x.ts', "export const icon = '📚';", 'S-3'],
  ['shadow-md', tsx, '<div className="shadow-md" />', 'S-4'],
  ['shadow-lg with variant', tsx, '<div className="hover:shadow-lg" />', 'S-4'],
  ['lorem', tsx, "const t = 'Lorem ipsum dolor';", 'S-5'],
  ['ipsum in css', css, '/* ipsum */', 'S-5'],
];

describe('check-design: every banned pattern fails with its rule number', () => {
  it.each(BANNED)('%s', (_name, file, text, rule) => {
    expect(rules(file, text)).toContain(rule);
  });

  it('prints the rule number in the message', () => {
    const [v] = checkSource(tsx, "const c = '#ff0000';");
    expect(v.rule).toBe('DS-ANTI-001');
    expect(v.line).toBe(1);
    expect(v.message).toMatch(/DESIGN\.md/);
  });
});

describe('check-design: clean code passes', () => {
  it('accepts a token-only component', () => {
    const text = `
      // no uppercase, no #hex here: comments are ignored
      export function A() {
        return <div className="ms-4 pe-2 text-start rounded-control bg-surface shadow-overlay text-text-muted">
          <span className="border-border border-s">ok</span>
          <a href="#main">skip</a>
        </div>;
      }`;
    expect(checkSource(tsx, text)).toEqual([]);
  });

  it('accepts var() colours and logical css', () => {
    expect(
      checkSource(
        css,
        '.a { color: var(--color-text); margin-inline-start: var(--space-2); inset-inline-end: 0; }',
      ),
    ).toEqual([]);
  });

  it('accepts shadow-none and the profile avatar emoji file', () => {
    expect(checkSource(tsx, '<div className="shadow-none" />')).toEqual([]);
    expect(checkSource('src/features/profiles/avatars.ts', "export const A = ['🌿'];")).toEqual([]);
  });

  it('does not mistake words for classes (left-hand, uppercase in prose strings are allowed only in comments)', () => {
    expect(checkSource(tsx, 'const t = "The Left Hand of Darkness";')).toEqual([]);
  });

  it("allows the reading face where there is book text or a reader's own note", () => {
    const text = '<p className="font-read" />';
    for (const area of ['reader', 'annotations', 'organise'])
      expect(rules(`src/features/${area}/Example.tsx`, text)).toEqual([]);
  });
  it('exempts src/styles from everything except lorem, and tests from everything except lorem', () => {
    expect(checkSource('src/styles/tokens.css', ':root { --a: #fff; }')).toEqual([]);
    expect(checkSource('src/components/Button.test.tsx', "const c = '#fff';")).toEqual([]);
    expect(rules('src/styles/tokens.css', '/* lorem */')).toContain('S-5');
    expect(rules('src/test/fixtures.ts', "const x = 'lorem';")).toContain('S-5');
  });
});
