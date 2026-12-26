import { readFileSync } from 'node:fs';
import { DESKTOP } from '../lib/useMediaQuery';

const read = (file: string) => readFileSync(new URL(file, import.meta.url), 'utf8');

/** A window of half a laptop's screen, used with a mouse, has the desktop layout (DESIGN §5.6). The condition is written in
 * CSS and in the script, so both have to say the same: otherwise a page would mix two layouts. */
describe('what counts as a desktop', () => {
  it('is the same in the script and in the styles', () => {
    expect(DESKTOP).toBe('(min-width: 1024px), (min-width: 768px) and (pointer: fine)');
    expect(read('./index.css')).toContain('@media (width >= 64rem), (width >= 48rem) and (pointer: fine)');
    expect(read('./base.css')).toContain(`@media ${DESKTOP}`);
    expect(read('../components/components.css')).toContain(
      '@media not ((width >= 64rem) or ((width >= 48rem) and (pointer: fine)))',
    );
  });
});
