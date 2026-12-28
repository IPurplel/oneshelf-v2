import { render, screen } from '@testing-library/react';
import { Menu } from 'lucide-react';
import { describe, expect, it } from 'vitest';
import { ChromeIconButton } from './ChromeControls';
import { Scrubber } from './Scrubber';

describe('touch targets (DESIGN §7.1)', () => {
  it('chrome icon buttons are 44 px, 48 px on coarse pointers and 56 px from 640 px on coarse pointers', () => {
    render(<ChromeIconButton label="x" icon={Menu} />);
    const cls = screen.getByRole('button', { name: 'x' }).className;
    expect(cls).toContain('size-11');
    expect(cls).toContain('pointer-coarse:size-12');
    expect(cls).toContain('pointer-coarse:sm:size-14');
  });

  it('the scrubber hit area is at least 44 px tall while the drawn track stays thin', () => {
    const { container } = render(
      <Scrubber value={1} count={5} dir="ltr" label="Page" valueText="2 of 5" onChange={() => {}} />,
    );
    const root = container.querySelector('.reader-scrubber') as HTMLElement;
    expect(root.className).toContain('h-11');
    expect(root.className).toContain('pointer-coarse:h-12');
    expect(container.querySelector('.h-1')).not.toBeNull();
  });
});

describe('the reading line as the scrubber (DESIGN §1)', () => {
  it.each([0, 4])('keeps the ribbon as its thumb at page index %i, the two ends included', (value) => {
    const { container } = render(
      <Scrubber value={value} count={5} dir="rtl" label="Page" valueText="" onChange={() => {}} />,
    );
    const line = container.querySelector('.os-place') as HTMLElement;
    expect(line.querySelector('.os-ribbon')).not.toBeNull();
    expect(line.style.getPropertyValue('--at')).toBe(String(value / 4));
  });
});
