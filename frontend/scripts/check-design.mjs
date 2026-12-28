#!/usr/bin/env node
// DESIGN.md §13 design lint, run by `npm run lint` after Biome. Mechanical half of the anti-slop list (§2):
// the rest is the design review. Every failure names its DESIGN.md rule. Contract file (lead-owned).
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const LTR_PHYSICAL = '(?:ml|mr|pl|pr|left|right|inset-l|inset-r|scroll-ml|scroll-mr|scroll-pl|scroll-pr)';
const COLOR_FN = '(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)';
const CSS_PHYSICAL = '(?:margin|padding|border|scroll-margin|scroll-padding)-(?:left|right)';

/** @type {{rule: string, label: string, hint: string, pattern: RegExp, only?: RegExp, except?: RegExp}[]} */
const RULES = [
  {
    rule: 'DS-ANTI-001',
    label: 'colour literal',
    hint: 'use a token from src/styles/tokens.css (§4, §13)',
    pattern: new RegExp(
      `(?<![\\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\\w-])|(?<![\\w-])${COLOR_FN}\\(`,
    ),
  },
  {
    rule: 'DS-ANTI-012',
    label: 'physical direction',
    hint: 'use logical CSS: ms-/me-/ps-/pe-/start-/end-/text-start/text-end/rounded-s/rounded-e (§7, CLAUDE.md)',
    pattern: new RegExp(
      `(?<![\\w-])-?${LTR_PHYSICAL}-(?=[\\d\\[(/]|auto\\b|px\\b|full\\b)|(?<![\\w-])text-(?:left|right)\\b|(?<![\\w-])(?:rounded|border)-(?:l|r|tl|tr|bl|br)(?![a-z])|(?<![\\w-])(?:left|right)\\s*:|(?<![\\w-])${CSS_PHYSICAL}\\b|(?<![\\w-])(?:text-align|float|clear)\\s*:\\s*(?:left|right)\\b`,
    ),
  },
  {
    rule: 'S-2',
    label: 'backdrop blur / filter',
    hint: 'solid surfaces only; reader chrome is solid ink at 94% opacity (§2 S-2)',
    pattern:
      /backdrop-(?:filter|blur|brightness|contrast|grayscale|hue-rotate|invert|opacity|saturate|sepia)/,
  },
  {
    rule: 'S-1',
    label: 'gradient',
    hint: 'flat colour; colour comes from covers (§2 S-1)',
    pattern:
      /(?<![\w-])bg-(?:gradient|linear|radial|conic)\b|(?:repeating-)?(?:linear|radial|conic)-gradient\(|(?<![\w-])bg-clip-text\b/,
  },
  {
    rule: 'S-11',
    label: 'uppercase / letter-spacing',
    hint: 'hierarchy comes from size and weight; no tracking, no all-caps (§2 S-11, §3.2)',
    pattern: /(?<![\w-])uppercase(?![\w-])|(?<![\w-])tracking-|letter-spacing|text-transform/,
  },
  {
    rule: 'S-3',
    label: 'emoji outside the avatar picker',
    hint: 'use a Lucide icon with a text label; emoji only in src/features/profiles/avatars.ts (§2 S-3)',
    pattern: /\p{Extended_Pictographic}/u,
    only: /\.(?:tsx?)$/,
  },
  {
    rule: 'S-4',
    label: 'shadow utility other than shadow-overlay',
    hint: 'shadows only on overlays (§2 S-4, §5)',
    pattern: /(?<![\w-])(?:drop-)?shadow-(?!overlay\b|none\b)[\w[(]/,
  },
  {
    rule: 'S-16',
    label: 'reading face in the interface',
    hint: 'font-title for titles, the default face for the rest; font-read is for book text and notes (§3.1)',
    pattern: /(?<![\w-])font-read(?![\w-])/,
    except: /^src\/(?:features\/(?:reader|annotations|organise)|app\/dev)\//,
  },
  {
    rule: 'S-5',
    label: 'placeholder text',
    hint: 'real copy and real fixture titles (§2 S-5)',
    pattern: /lorem|ipsum/i,
  },
];

const EMOJI_FILE = 'src/features/profiles/avatars.ts';
const norm = (p) => p.split(sep).join('/');
const isStyles = (f) => f.startsWith('src/styles/');
const isTest = (f) => /\.test\.[cm]?[jt]sx?$/.test(f) || f.startsWith('src/test/');

/** Blank out comments (keeping line/column positions) so prose about a banned thing is not a violation. */
function stripComments(text, file) {
  const blank = (m) => m.replace(/[^\n]/g, ' ');
  let out = text.replace(/\/\*[\s\S]*?\*\//g, blank);
  if (!file.endsWith('.css'))
    out = out.replace(/(^|[\s;,{(])\/\/[^\n]*/g, (m, lead) => lead + blank(m.slice(lead.length)));
  if (file.endsWith('.html')) out = out.replace(/<!--[\s\S]*?-->/g, blank);
  return out;
}

/**
 * @param {string} file path relative to the frontend root, e.g. src/components/Button.tsx
 * @param {string} text
 * @returns {{file: string, line: number, column: number, rule: string, message: string}[]}
 */
export function checkSource(file, text) {
  const name = norm(file);
  const code = stripComments(text, name);
  const found = [];
  for (const { rule, label, hint, pattern, only, except } of RULES) {
    if (rule !== 'S-5' && (isStyles(name) || isTest(name))) continue;
    if (only && !only.test(name)) continue;
    if (except?.test(name)) continue;
    if (rule === 'S-3' && name === EMOJI_FILE) continue;
    // S-5 reads the raw text: placeholder copy hidden in a comment still ships in the source.
    const subject = rule === 'S-5' ? text : code;
    const re = new RegExp(pattern.source, pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`);
    for (const m of subject.matchAll(re)) {
      const before = subject.slice(0, m.index);
      const line = before.split('\n').length;
      const column = m.index - before.lastIndexOf('\n');
      found.push({
        file: name,
        line,
        column,
        rule,
        message: `${label} "${m[0].trim()}" - DESIGN.md ${rule}: ${hint}`,
      });
    }
  }
  return found;
}

function* walk(dir) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) {
      if (entry === 'node_modules' || entry === 'dist') continue;
      yield* walk(path);
    } else if (/\.(?:tsx?|css|html)$/.test(entry)) yield path;
  }
}

export function checkProject(root) {
  const files = [...walk(join(root, 'src')), join(root, 'index.html')];
  return files.flatMap((path) => checkSource(norm(relative(root, path)), readFileSync(path, 'utf8')));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = fileURLToPath(new URL('..', import.meta.url));
  const violations = checkProject(root);
  for (const v of violations) console.error(`${v.file}:${v.line}:${v.column}  ${v.message}`);
  if (violations.length) {
    console.error(`\ncheck-design: ${violations.length} violation(s). See docs/DESIGN.md §2 and §13.`);
    process.exit(1);
  }
  console.log('check-design: ok');
}
