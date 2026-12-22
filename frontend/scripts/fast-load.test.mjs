import { readFileSync } from 'node:fs';
import { earlyScript, SCREENS, screenFiles } from './fast-load';

const chunk = (fileName, module, imports = [], isEntry = false) => ({
  fileName,
  isEntry,
  facadeModuleId: module && `/app/src${module}`,
  imports,
});
const screens = SCREENS.map(([, module], i) => chunk(`assets/s${i}.js`, module, ['assets/index.js']));

const run = (script, path) => {
  const links = [];
  const calls = [];
  const window = {};
  new Function('window', 'location', 'document', 'fetch', script)(
    window,
    { pathname: path },
    { createElement: () => ({}), head: { append: (l) => links.push(l) } },
    (url) => {
      calls.push(url);
      return Promise.resolve('session');
    },
  );
  return { links, calls, window };
};

describe('fast-load', () => {
  it('names the screen, what it imports at any depth, and never the entry', () => {
    const [home, ...others] = screens;
    const files = screenFiles([
      chunk('assets/index.js', '/main.tsx', [], true),
      { ...home, imports: ['assets/index.js', 'assets/a.js'] },
      ...others,
      chunk('assets/a.js', null, ['assets/b.js', 'assets/a.js']),
      chunk('assets/b.js', null, ['assets/a.js']),
    ]);
    expect(files[0]).toEqual(['^/$', ['assets/s0.js', 'assets/a.js', 'assets/b.js']]);
  });

  it('fails the build when a screen was moved', () => {
    expect(() => screenFiles(screens.slice(1))).toThrow(/HomeScreen/);
  });

  it('every listed screen is a route of the app', () => {
    const routes = readFileSync('src/app/routes.tsx', 'utf8');
    for (const [, module] of SCREENS) expect(routes).toContain(`..${module.replace('.tsx', '')}'`);
  });

  it('starts the session and only the files of the screen being opened', () => {
    const script = earlyScript([
      ['^/$', ['assets/home.js']],
      ['^/works/[^/]+$', ['assets/work.js']],
    ]);
    const { links, calls, window } = run(script, '/works/w1');
    expect(calls).toEqual(['/api/session']);
    expect(window.__session).toBeInstanceOf(Promise);
    expect(links).toEqual([{ rel: 'modulepreload', href: '/assets/work.js' }]);
  });
});
