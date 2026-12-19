const ARABIC_INDIC = 0x0660;
const PERSIAN = 0x06f0;

/** Arabic-Indic (٠-٩) and Persian (۰-۹) digits to ASCII; same rule as the server's normalize_pin. */
export function normalizeDigits(input: string): string {
  let out = '';
  for (const ch of input) {
    const code = ch.codePointAt(0) as number;
    if (code >= ARABIC_INDIC && code <= ARABIC_INDIC + 9) out += String(code - ARABIC_INDIC);
    else if (code >= PERSIAN && code <= PERSIAN + 9) out += String(code - PERSIAN);
    else out += ch;
  }
  return out;
}

/** 4-8 ASCII digits after normalising. Keep in step with defaults.PIN_MIN_DIGITS / PIN_MAX_DIGITS. */
export function isValidPin(input: string): boolean {
  return /^\d{4,8}$/.test(normalizeDigits(input));
}
