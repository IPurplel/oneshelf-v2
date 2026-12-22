import { gzipSync } from 'node:zlib';
import type { Plugin } from 'vite';

/** Screens people open directly (a bookmark, a reload, the home-screen icon), by path. */
export const SCREENS: [path: string, module: string][] = [
  ['^/$', '/features/home/HomeScreen.tsx'],
  ['^/search$', '/features/search/SearchScreen.tsx'],
  ['^/discover$', '/features/discover/DiscoverScreen.tsx'],
  ['^/shelf$', '/features/shelf/ShelfScreen.tsx'],
  ['^/works/[^/]+$', '/features/work/WorkScreen.tsx'],
  ['^/read/', '/features/reader/ReaderRoute.tsx'],
];

export interface Chunk {
  fileName: string;
  isEntry: boolean;
  facadeModuleId: string | null;
  imports: string[];
}

/** For each path, the files its screen needs besides the entry chunk. */
export function screenFiles(chunks: Chunk[]): [string, string[]][] {
  const byName = new Map(chunks.map((c) => [c.fileName, c]));
  return SCREENS.map(([path, module]) => {
    const screen = chunks.find((c) => c.facadeModuleId?.endsWith(module));
    if (!screen) throw new Error(`fast-load: no chunk for ${module}; update SCREENS with routes.tsx`);
    const files = new Set<string>();
    const add = (chunk: Chunk | undefined) => {
      if (!chunk || chunk.isEntry || files.has(chunk.fileName)) return;
      files.add(chunk.fileName);
      for (const name of chunk.imports) add(byName.get(name));
    };
    add(screen);
    return [path, [...files]];
  });
}

/** Runs in <head>: the session and the screen's code are on their way while the main bundle still downloads. */
export function earlyScript(screens: [string, string[]][]): string {
  return `(()=>{try{
window.__session=fetch('/api/session',{credentials:'same-origin',headers:{accept:'application/json'}});
window.__session.catch(()=>{});
for(const [path,files] of ${JSON.stringify(screens)})if(new RegExp(path).test(location.pathname))for(const file of files){
const link=document.createElement('link');link.rel='modulepreload';link.href='/'+file;document.head.append(link)}
}catch(e){}})()`;
}

const TEXT = /\.(?:js|css|svg|json)$/;
const MIN_BYTES = 1024;

/**
 * Faster first load (ARCHITECTURE §8.6a). Without it the browser finds each thing only after the one before it:
 * main bundle, then the session, then the screen's chunk. Also writes a .gz beside every text file, which the
 * server sends as is (browsers accept brotli only over https, and OneShelf is plain http on the home network).
 */
export function fastLoad(): Plugin {
  return {
    name: 'oneshelf-fast-load',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(html, { bundle }) {
        const chunks = Object.values(bundle ?? {}).filter((f) => f.type === 'chunk');
        const script = `<script>${earlyScript(screenFiles(chunks))}</script>`;
        return html.replace('<link', () => `${script}\n    <link`); // before the stylesheet: it would hold it back
      },
    },
    generateBundle: {
      order: 'post',
      handler(_options, bundle) {
        for (const file of Object.values(bundle)) {
          if (!TEXT.test(file.fileName)) continue;
          const source = Buffer.from(file.type === 'chunk' ? file.code : file.source);
          if (source.length < MIN_BYTES) continue;
          this.emitFile({
            type: 'asset',
            fileName: `${file.fileName}.gz`,
            source: gzipSync(source, { level: 9 }),
          });
        }
      },
    },
  };
}
