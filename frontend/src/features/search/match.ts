import type { Listing } from '../../api/types';

/** A title as it is compared: no Arabic marks or tatweel, أإآ as ا, ى as ي, ة as ه, no case, accents or punctuation. */
export function normalise(text: string): string {
  return text
    .normalize('NFKD') // splits أ إ آ ؤ ئ and é into a letter and a mark
    .replace(/[\p{M}ـ]/gu, '')
    .replace(/ة/g, 'ه')
    .replace(/ى/g, 'ي')
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660))
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** Words without the Arabic article, so «بخلاء» finds «البخلاء». */
const words = (text: string) =>
  normalise(text)
    .split(' ')
    .map((w) => (w.length > 3 && w.startsWith('ال') ? w.slice(2) : w));

/** 3 the title is what was typed, 2 starts with it, 1 holds every word of it, 0 not close. */
export type Score = 0 | 1 | 2 | 3;

function scoreTitle(title: string, wanted: string[]): Score {
  const have = words(title);
  const all = have.join(' ');
  const q = wanted.join(' ');
  if (all === q) return 3;
  if (q.length < 2) return 0;
  if (all.startsWith(`${q} `)) return 2;
  return wanted.every((w) => have.some((h) => h.startsWith(w))) ? 1 : 0;
}

export function matchScore(listing: Listing, query: string): Score {
  const wanted = words(query);
  if (!wanted[0]) return 0;
  return Math.max(...[listing.title, ...listing.alt_titles].map((t) => scoreTitle(t, wanted))) as Score;
}
