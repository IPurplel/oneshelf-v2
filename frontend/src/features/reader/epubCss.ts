export interface ReadingColors {
  bg: string;
  text: string;
  muted: string;
  link: string;
}

interface Options {
  scale: number;
  lineHeight: number;
  font: 'serif' | 'sans';
  rtl: boolean;
  /** text column width (profile setting reader_book.measure) */
  measure?: 'normal' | 'wide';
  colors: ReadingColors;
  /** the dark reading theme: transparent pictures are drawn for white paper, so they stand on the text colour */
  dark?: boolean;
  /** computed `--font-read` / `--font-ui` stacks of the parent document */
  fonts: { read: string; ui: string };
  /** @font-face rules copied from the parent: the iframe is a separate document */
  fontFaces: string;
}

/**
 * The reading stylesheet injected into the sandboxed EPUB frame (DESIGN §3.3, Readium CSS as reference,
 * LIB-EBOOK-015). Colours are the parent's reading tokens resolved by the caller; no literals here.
 */
export function buildReadingCss(o: Options): string {
  const size = Math.round((o.rtl ? 20 : 18) * o.scale * 100) / 100;
  const line = Math.round((o.lineHeight + (o.rtl ? 0.3 : 0)) * 100) / 100;
  const family = o.font === 'serif' ? o.fonts.read : o.fonts.ui;
  const wide = o.measure === 'wide';
  const measure = o.rtl ? (wide ? '52em' : '34em') : wide ? '104ch' : '66ch';
  return `${o.fontFaces}
:root{--os-bg:${o.colors.bg};--os-text:${o.colors.text};--os-muted:${o.colors.muted};--os-link:${o.colors.link}}
html{background:var(--os-bg);color:var(--os-text);-webkit-text-size-adjust:100%}
body{box-sizing:border-box;margin:0 auto;padding:24px max(20px,6vw);max-width:${measure};font-family:${family};font-size:${size}px;line-height:${line};text-align:start;overflow-wrap:break-word;background:var(--os-bg);color:var(--os-text)}
p{margin:0;text-indent:1.5em}
h1,h2,h3,h4,h5,h6{line-height:1.3;text-indent:0;margin-block:1.2em .6em}
img,svg,video{max-width:100%;height:auto}
${o.dark ? 'img,svg{background:var(--os-text)}' : ''}
a{color:var(--os-link);text-decoration:underline;text-underline-offset:3px}
blockquote{margin-inline:1.5em;color:var(--os-muted)}
button.os-copy{font:inherit;font-size:.8em;margin-inline-start:.5em;padding:.1em .6em;border:1px solid var(--os-muted);border-radius:6px;background:transparent;color:var(--os-text);cursor:pointer}
::selection{background:var(--os-link);color:var(--os-bg)}
${o.rtl ? '' : 'body{hyphens:auto}'}
`;
}
