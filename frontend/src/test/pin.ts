/** Random PINs for tests: no PIN is ever a fixed value, not even in a test (CLAUDE.md, ARCHITECTURE §4.4). */
export function randomPin(digits = 6): string {
  const out: string[] = [];
  const bytes = crypto.getRandomValues(new Uint8Array(digits));
  for (const b of bytes) out.push(String(b % 10));
  return out.join('');
}

/** A PIN of the same length that differs from `pin` in its last digit. */
export function otherPin(pin: string): string {
  const last = Number(pin.slice(-1));
  return pin.slice(0, -1) + String((last + 1) % 10);
}

export const toArabicIndic = (value: string): string =>
  value.replace(/[0-9]/g, (d) => String.fromCharCode(0x0660 + Number(d)));
