/** `reader:open` on route enter, `reader:first-page` when the first page paints (P6 reads these on a real phone). */
let measured = false;

export function markOpen(): void {
  measured = false;
  try {
    performance.mark('reader:open');
  } catch {
    // performance API unavailable
  }
}

/** Milliseconds from open to the first page; reported once per open. */
export function measureFirstPage(): number | null {
  if (measured) return null;
  measured = true;
  try {
    const entry = performance.measure('reader:first-page', 'reader:open');
    return Math.round(entry.duration);
  } catch {
    return null;
  }
}

export const debugEnabled = (): boolean => localStorage.getItem('oneshelf.debug') === '1';
